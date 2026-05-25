from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.accounts.models import LinkedAccount
from credit_clear.fallback_payment.models import FallbackPayment
from credit_clear.fallback_payment.models import RepaymentSchedule
from credit_clear.interventions.models import Intervention
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import CONFLICT
from credit_clear.utils.response import created
from credit_clear.utils.response import error
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import BNPLActivateRequestSerializer
from .serializers import BNPLPreviewRequestSerializer
from .serializers import BNPLPreviewResponseSerializer
from .serializers import FallbackPaymentListSerializer
from .serializers import FallbackPaymentSerializer
from .serializers import FallbackPaymentSummarySerializer
from .serializers import RepaymentScheduleSerializer

logger = logging.getLogger(__name__)


def _compute_installments(
    *, amount: Decimal, count: int, start_date, interval_days: int,
) -> list[dict]:
    """Split `amount` into `count` equal installments, rounding the last row."""
    base = (amount / count).quantize(Decimal("0.01"))
    items = []
    accumulated = Decimal("0")
    for i in range(1, count + 1):
        due = start_date + timedelta(days=interval_days * (i - 1))
        if i == count:
            # Make sure the totals reconcile to the cent.
            row_amount = (amount - accumulated).quantize(Decimal("0.01"))
        else:
            row_amount = base
            accumulated += base
        items.append({
            "installment_number": i,
            "due_date": due,
            "amount_due": row_amount,
        })
    return items


# ═══════════════════════════════════════════════════════════════════════════
# LIST / DETAIL / SUMMARY / SCHEDULE
# ═══════════════════════════════════════════════════════════════════════════


class FallbackPaymentListView(APIView):
    @extend_schema(
        tags=["Fallback Payment"],
        summary="List fallback (BNPL / direct-pay / installment) payments",
        parameters=[
            OpenApiParameter(name="status", required=False, type=str),
            OpenApiParameter(name="payment_method", required=False, type=str),
        ],
        responses={200: FallbackPaymentListSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            FallbackPayment.objects
            .filter(user=user)
            .select_related("intervention")
            .order_by("-created_at")
        )
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        method = request.query_params.get("payment_method")
        if method:
            qs = qs.filter(payment_method=method)
        return success(FallbackPaymentListSerializer(qs[:100], many=True).data)


class FallbackPaymentDetailView(APIView):
    @extend_schema(
        tags=["Fallback Payment"],
        summary="Get a fallback payment with its repayment schedule",
        responses={200: FallbackPaymentSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            payment = (
                FallbackPayment.objects
                .prefetch_related("repayment_schedules")
                .get(pk=pk, user=user)
            )
        except FallbackPayment.DoesNotExist:
            return not_found("Fallback payment not found.")
        return success(FallbackPaymentSerializer(payment).data)


class RepaymentScheduleListView(APIView):
    @extend_schema(
        tags=["Fallback Payment"],
        summary="List repayment installments for a fallback payment",
        responses={200: RepaymentScheduleSerializer(many=True)},
    )
    def get(self, request, payment_id: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            FallbackPayment.objects.get(pk=payment_id, user=user)
        except FallbackPayment.DoesNotExist:
            return not_found("Fallback payment not found.")

        schedules = (
            RepaymentSchedule.objects
            .filter(fallback_payment_id=payment_id)
            .order_by("installment_number")
        )
        return success(RepaymentScheduleSerializer(schedules, many=True).data)


class FallbackPaymentSummaryView(APIView):
    @extend_schema(
        tags=["Fallback Payment"],
        summary="Aggregated fallback payment overview",
        responses={200: FallbackPaymentSummarySerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        payments = FallbackPayment.objects.filter(user=user)
        total_count = payments.count()
        total_amount = payments.aggregate(total=Sum("amount"))["total"] or Decimal("0")
        total_repayable = payments.aggregate(total=Sum("total_repayable"))["total"] or Decimal("0")
        active_count = payments.filter(status=FallbackPayment.Status.INITIATED).count()
        total_paid = (
            RepaymentSchedule.objects
            .filter(fallback_payment__user=user)
            .aggregate(total=Sum("amount_paid"))["total"]
        ) or Decimal("0")

        upcoming = (
            RepaymentSchedule.objects
            .filter(
                fallback_payment__user=user,
                status=RepaymentSchedule.ScheduleStatus.ACTIVE,
                due_date__lte=timezone.now().date() + timedelta(days=30),
            )
            .order_by("due_date")[:10]
        )

        return success(FallbackPaymentSummarySerializer({
            "total_payments": total_count,
            "total_amount": total_amount,
            "total_repayable": total_repayable,
            "total_paid": total_paid,
            "active_count": active_count,
            "upcoming_installments": RepaymentScheduleSerializer(upcoming, many=True).data,
        }).data)


# ═══════════════════════════════════════════════════════════════════════════
# BNPL PREVIEW + ACTIVATE — Screen: Authorize AI Plan (BNPL Repayment Plan)
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class BNPLPreviewView(APIView):
    """
    Preview installments for the 'BNPL Repayment Plan' block on the Authorize
    AI Plan screen. Does NOT create a FallbackPayment.
    """

    @extend_schema(
        tags=["Fallback Payment — BNPL"],
        summary="Preview BNPL installments (no charge, no FallbackPayment created)",
        request=BNPLPreviewRequestSerializer,
        responses={200: BNPLPreviewResponseSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = BNPLPreviewRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data
        start = data.get("start_date") or timezone.now().date()
        installments = _compute_installments(
            amount=data["amount"],
            count=data["installments"],
            start_date=start,
            interval_days=data["interval_days"],
        )

        # Primary funding account = LinkedAccount marked is_primary, bank type.
        primary = (
            LinkedAccount.objects
            .filter(
                user=user,
                account_type=LinkedAccount.AccountType.BANK,
                is_primary=True,
                status=LinkedAccount.LinkStatus.ACTIVE,
            )
            .first()
        )

        return success(BNPLPreviewResponseSerializer({
            "total_covered": data["amount"],
            "service_fee": Decimal("0.00"),
            "interest_rate": Decimal("0.00"),
            "installments": installments,
            "funding_account_id": primary.id if primary else None,
            "funding_account_name": primary.display_name if primary else None,
            "cancellable_before_first_charge": True,
        }).data)


@method_decorator(csrf_exempt, name="dispatch")
class BNPLActivateView(APIView):
    """
    Activate BNPL on a specific Intervention — creates FallbackPayment and
    materializes the RepaymentSchedule. Returns the new FallbackPayment.
    """

    @extend_schema(
        tags=["Fallback Payment — BNPL"],
        summary="Activate BNPL for an intervention (creates FallbackPayment + schedule)",
        request=BNPLActivateRequestSerializer,
        responses={201: FallbackPaymentSerializer},
    )
    def post(self, request, intervention_id: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            intervention = Intervention.objects.get(pk=intervention_id, user=user)
        except Intervention.DoesNotExist:
            return not_found("Intervention not found.")

        if hasattr(intervention, "fallback_payment"):
            return error(
                "Intervention already has an active fallback payment.",
                code=CONFLICT,
                status=409,
            )

        serializer = BNPLActivateRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)
        data = serializer.validated_data

        funding_account_id = data.get("funding_account_id")
        if funding_account_id and not LinkedAccount.objects.filter(
            pk=funding_account_id, user=user,
        ).exists():
            return not_found("Funding account not found.")

        start = data.get("start_date") or timezone.now().date()
        installments = _compute_installments(
            amount=data["amount"],
            count=data["installments"],
            start_date=start,
            interval_days=data["interval_days"],
        )

        with transaction.atomic():
            payment = FallbackPayment.objects.create(
                user=user,
                intervention=intervention,
                payment_method=FallbackPayment.PaymentMethod.BNPL,
                amount=data["amount"],
                total_installments=data["installments"],
                bnpl_provider=data.get("bnpl_provider", "credit_clear_bnpl"),
                repayment_start_date=start,
                total_repayable=data["amount"],
                status=FallbackPayment.Status.INITIATED,
            )
            RepaymentSchedule.objects.bulk_create([
                RepaymentSchedule(
                    fallback_payment=payment,
                    installment_number=row["installment_number"],
                    due_date=row["due_date"],
                    amount_due=row["amount_due"],
                    status=RepaymentSchedule.ScheduleStatus.ACTIVE,
                )
                for row in installments
            ])

        # TODO(integration): hit the BNPL provider API here (Affirm / Klarna / internal).
        logger.info("BNPL activated: intervention=%s payment=%s", intervention.id, payment.id)
        payment.refresh_from_db()
        return created(FallbackPaymentSerializer(payment).data)
