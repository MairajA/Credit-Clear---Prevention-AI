from __future__ import annotations

import logging
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone
from rest_framework.views import APIView

from credit_clear.fallback_payment.models import FallbackPayment
from credit_clear.fallback_payment.models import RepaymentSchedule
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success

from .serializers import FallbackPaymentListSerializer
from .serializers import FallbackPaymentSerializer
from .serializers import FallbackPaymentSummarySerializer
from .serializers import RepaymentScheduleSerializer

logger = logging.getLogger(__name__)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  FALLBACK PAYMENTS                                                       ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class FallbackPaymentListView(APIView):
    """
    GET /api/v1/fallback-payments/

    Query params: status, payment_method
    """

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

        serializer = FallbackPaymentListSerializer(qs[:100], many=True)
        return success(serializer.data)


class FallbackPaymentDetailView(APIView):
    """
    GET /api/v1/fallback-payments/{id}/
    """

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

        serializer = FallbackPaymentSerializer(payment)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  REPAYMENT SCHEDULE                                                      ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class RepaymentScheduleListView(APIView):
    """
    GET /api/v1/fallback-payments/{payment_id}/schedule/
    List repayment installments for a specific payment.
    """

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
        serializer = RepaymentScheduleSerializer(schedules, many=True)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  SUMMARY                                                                 ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class FallbackPaymentSummaryView(APIView):
    """
    GET /api/v1/fallback-payments/summary/
    Aggregated fallback payment overview.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        payments = FallbackPayment.objects.filter(user=user)
        total_count = payments.count()
        total_amount = payments.aggregate(total=Sum("amount"))["total"] or 0
        total_repayable = payments.aggregate(total=Sum("total_repayable"))["total"] or 0

        active_count = payments.filter(status=FallbackPayment.Status.INITIATED).count()

        total_paid = (
            RepaymentSchedule.objects
            .filter(fallback_payment__user=user)
            .aggregate(total=Sum("amount_paid"))["total"]
        ) or 0

        upcoming = (
            RepaymentSchedule.objects
            .filter(
                fallback_payment__user=user,
                status=RepaymentSchedule.ScheduleStatus.ACTIVE,
                due_date__lte=timezone.now().date() + timedelta(days=30),
            )
            .order_by("due_date")[:10]
        )

        data = {
            "total_payments": total_count,
            "total_amount": total_amount,
            "total_repayable": total_repayable,
            "total_paid": total_paid,
            "active_count": active_count,
            "upcoming_installments": RepaymentScheduleSerializer(upcoming, many=True).data,
        }
        serializer = FallbackPaymentSummarySerializer(data)
        return success(serializer.data)
