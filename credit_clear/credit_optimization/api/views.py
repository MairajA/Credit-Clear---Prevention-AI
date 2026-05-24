from __future__ import annotations

import logging

from django.db.models import Q
from django.db.models import Sum
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework.views import APIView

from credit_clear.credit_optimization.models import BillNegotiationResult
from credit_clear.credit_optimization.models import BureauDispute
from credit_clear.credit_optimization.models import CancellationRequest
from credit_clear.credit_optimization.models import CreditBuildingProduct
from credit_clear.credit_optimization.models import FraudAlert
from credit_clear.credit_optimization.models import NegotiationOffer
from credit_clear.credit_optimization.models import OptimizationCase
from credit_clear.credit_optimization.models import SettlementAgreement
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import BillNegotiationResultListSerializer
from .serializers import BillNegotiationResultSerializer
from .serializers import CancellationRequestCreateSerializer
from .serializers import CancellationRequestListSerializer
from .serializers import CancellationRequestSerializer
from .serializers import BureauDisputeListSerializer
from .serializers import BureauDisputeSerializer
from .serializers import CreditBuildingProductListSerializer
from .serializers import CreditBuildingProductSerializer
from .serializers import FraudAlertListSerializer
from .serializers import FraudAlertSerializer
from .serializers import NegotiationOfferListSerializer
from .serializers import NegotiationOfferSerializer
from .serializers import OptimizationCaseListSerializer
from .serializers import OptimizationCaseSerializer
from .serializers import OptimizationDashboardSerializer
from .serializers import SettlementAgreementSerializer

logger = logging.getLogger(__name__)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  OPTIMIZATION CASES                                                      ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class OptimizationCaseListView(APIView):
    """
    GET  /api/v1/credit-optimization/cases/
    POST /api/v1/credit-optimization/cases/

    Query params (GET): case_type, status
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = OptimizationCase.objects.filter(user=user).order_by("-created_at")

        case_type = request.query_params.get("case_type")
        if case_type:
            qs = qs.filter(case_type=case_type)

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        serializer = OptimizationCaseListSerializer(qs[:100], many=True)
        return success(serializer.data)

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = OptimizationCaseSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save(user=user)
        return created(serializer.data)


class OptimizationCaseDetailView(APIView):
    """
    GET /api/v1/credit-optimization/cases/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            case = OptimizationCase.objects.get(pk=pk, user=user)
        except OptimizationCase.DoesNotExist:
            return not_found("Optimization case not found.")

        serializer = OptimizationCaseSerializer(case)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  BUREAU DISPUTES                                                         ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class BureauDisputeListView(APIView):
    """
    GET  /api/v1/credit-optimization/disputes/
    POST /api/v1/credit-optimization/disputes/

    Query params (GET): bureau, status
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            BureauDispute.objects
            .filter(case__user=user)
            .select_related("case")
            .order_by("-updated_at")
        )

        bureau = request.query_params.get("bureau")
        if bureau:
            qs = qs.filter(bureau=bureau)

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        serializer = BureauDisputeListSerializer(qs[:100], many=True)
        return success(serializer.data)

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = BureauDisputeSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        # Verify the case belongs to the user
        case_id = serializer.validated_data.get("case")
        if case_id and case_id.user_id != user.id:
            return not_found("Optimization case not found.")

        serializer.save()
        return created(serializer.data)


class BureauDisputeDetailView(APIView):
    """
    GET /api/v1/credit-optimization/disputes/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            dispute = BureauDispute.objects.select_related("case").get(pk=pk, case__user=user)
        except BureauDispute.DoesNotExist:
            return not_found("Bureau dispute not found.")

        serializer = BureauDisputeSerializer(dispute)
        return success(serializer.data)


class BureauDisputeSubmitView(APIView):
    """
    PATCH /api/v1/credit-optimization/disputes/{id}/submit/
    Submit a draft dispute to the bureau.
    """

    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            dispute = BureauDispute.objects.get(pk=pk, case__user=user)
        except BureauDispute.DoesNotExist:
            return not_found("Bureau dispute not found.")

        if dispute.status != BureauDispute.DisputeStatus.DRAFT:
            from credit_clear.utils.response import error, CONFLICT
            return error(
                f"Dispute is already '{dispute.status}' and cannot be submitted.",
                code=CONFLICT,
                status=409,
            )

        dispute.status = BureauDispute.DisputeStatus.SUBMITTED
        dispute.submitted_at = timezone.now()
        dispute.save(update_fields=["status", "submitted_at"])

        serializer = BureauDisputeSerializer(dispute)
        return success(serializer.data)


class BureauDisputeEscalateView(APIView):
    """
    PATCH /api/v1/credit-optimization/disputes/{id}/escalate/
    Escalate a dispute to CFPB.
    """

    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            dispute = BureauDispute.objects.get(pk=pk, case__user=user)
        except BureauDispute.DoesNotExist:
            return not_found("Bureau dispute not found.")

        if dispute.status not in (
            BureauDispute.DisputeStatus.SUBMITTED,
            BureauDispute.DisputeStatus.RESPONDED,
        ):
            from credit_clear.utils.response import error, CONFLICT
            return error(
                "Dispute must be submitted or responded before escalation.",
                code=CONFLICT,
                status=409,
            )

        dispute.status = BureauDispute.DisputeStatus.ESCALATED
        dispute.save(update_fields=["status"])

        serializer = BureauDisputeSerializer(dispute)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  NEGOTIATION OFFERS                                                      ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class NegotiationOfferListView(APIView):
    """
    GET  /api/v1/credit-optimization/offers/
    POST /api/v1/credit-optimization/offers/

    Query params (GET): offer_type, status
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            NegotiationOffer.objects
            .filter(case__user=user)
            .select_related("creditor")
            .order_by("-created_at")
        )

        offer_type = request.query_params.get("offer_type")
        if offer_type:
            qs = qs.filter(offer_type=offer_type)

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        serializer = NegotiationOfferListSerializer(qs[:100], many=True)
        return success(serializer.data)

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = NegotiationOfferSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        case = serializer.validated_data.get("case")
        if case and case.user_id != user.id:
            return not_found("Optimization case not found.")

        serializer.save()
        return created(serializer.data)


class NegotiationOfferDetailView(APIView):
    """
    GET /api/v1/credit-optimization/offers/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            offer = (
                NegotiationOffer.objects
                .select_related("creditor", "case")
                .get(pk=pk, case__user=user)
            )
        except NegotiationOffer.DoesNotExist:
            return not_found("Negotiation offer not found.")

        serializer = NegotiationOfferSerializer(offer)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  SETTLEMENT AGREEMENTS                                                   ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class SettlementAgreementListView(APIView):
    """
    GET /api/v1/credit-optimization/settlements/

    Query params: status
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            SettlementAgreement.objects
            .filter(offer__case__user=user)
            .select_related("offer")
            .order_by("-created_at")
        )

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        serializer = SettlementAgreementSerializer(qs[:100], many=True)
        return success(serializer.data)


class SettlementAgreementDetailView(APIView):
    """
    GET /api/v1/credit-optimization/settlements/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            agreement = (
                SettlementAgreement.objects
                .select_related("offer")
                .get(pk=pk, offer__case__user=user)
            )
        except SettlementAgreement.DoesNotExist:
            return not_found("Settlement agreement not found.")

        serializer = SettlementAgreementSerializer(agreement)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  CREDIT BUILDING PRODUCTS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class CreditBuildingProductListView(APIView):
    """
    GET /api/v1/credit-optimization/building-products/

    Query params: product_type, enrollment_status
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            CreditBuildingProduct.objects
            .filter(case__user=user)
            .order_by("-created_at")
        )

        product_type = request.query_params.get("product_type")
        if product_type:
            qs = qs.filter(product_type=product_type)

        enrollment_status = request.query_params.get("enrollment_status")
        if enrollment_status:
            qs = qs.filter(enrollment_status=enrollment_status)

        serializer = CreditBuildingProductListSerializer(qs[:100], many=True)
        return success(serializer.data)


class CreditBuildingProductDetailView(APIView):
    """
    GET /api/v1/credit-optimization/building-products/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            product = CreditBuildingProduct.objects.get(pk=pk, case__user=user)
        except CreditBuildingProduct.DoesNotExist:
            return not_found("Credit building product not found.")

        serializer = CreditBuildingProductSerializer(product)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class CreditBuildingProductApplyView(APIView):
    """
    PATCH /api/v1/credit-optimization/building-products/{id}/apply/
    Mark a recommended product as applied.
    """

    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            product = CreditBuildingProduct.objects.get(pk=pk, case__user=user)
        except CreditBuildingProduct.DoesNotExist:
            return not_found("Credit building product not found.")

        if product.enrollment_status != CreditBuildingProduct.EnrollmentStatus.RECOMMENDED:
            from credit_clear.utils.response import error, CONFLICT
            return error(
                f"Product is already '{product.enrollment_status}'.",
                code=CONFLICT,
                status=409,
            )

        product.enrollment_status = CreditBuildingProduct.EnrollmentStatus.APPLIED
        product.applied_at = timezone.now()
        product.save(update_fields=["enrollment_status", "applied_at"])

        serializer = CreditBuildingProductSerializer(product)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  FRAUD ALERTS                                                            ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class FraudAlertListView(APIView):
    """
    GET /api/v1/credit-optimization/fraud-alerts/

    Query params: alert_type, severity, status
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = FraudAlert.objects.filter(user=user).order_by("-detected_at")

        alert_type = request.query_params.get("alert_type")
        if alert_type:
            qs = qs.filter(alert_type=alert_type)

        severity = request.query_params.get("severity")
        if severity:
            qs = qs.filter(severity=severity)

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        serializer = FraudAlertListSerializer(qs[:100], many=True)
        return success(serializer.data)


class FraudAlertDetailView(APIView):
    """
    GET /api/v1/credit-optimization/fraud-alerts/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            alert = FraudAlert.objects.get(pk=pk, user=user)
        except FraudAlert.DoesNotExist:
            return not_found("Fraud alert not found.")

        serializer = FraudAlertSerializer(alert)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class FraudAlertUpdateStatusView(APIView):
    """
    PATCH /api/v1/credit-optimization/fraud-alerts/{id}/status/
    Update fraud alert status.

    Body: { "status": "investigating" | "disputed" | "resolved" | "false_positive" }
    """

    ALLOWED_TRANSITIONS = {
        FraudAlert.AlertStatus.OPEN: {
            FraudAlert.AlertStatus.INVESTIGATING,
            FraudAlert.AlertStatus.RESOLVED,
            FraudAlert.AlertStatus.FALSE_POSITIVE,
        },
        FraudAlert.AlertStatus.INVESTIGATING: {
            FraudAlert.AlertStatus.DISPUTED,
            FraudAlert.AlertStatus.RESOLVED,
            FraudAlert.AlertStatus.FALSE_POSITIVE,
        },
        FraudAlert.AlertStatus.DISPUTED: {
            FraudAlert.AlertStatus.RESOLVED,
        },
    }

    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            alert = FraudAlert.objects.get(pk=pk, user=user)
        except FraudAlert.DoesNotExist:
            return not_found("Fraud alert not found.")

        new_status = request.data.get("status")
        if not new_status:
            return validation_error({"status": ["This field is required."]})

        allowed = self.ALLOWED_TRANSITIONS.get(alert.status, set())
        if new_status not in allowed:
            from credit_clear.utils.response import error, CONFLICT
            return error(
                f"Cannot transition from '{alert.status}' to '{new_status}'.",
                code=CONFLICT,
                status=409,
            )

        alert.status = new_status
        update_fields = ["status"]
        if new_status in (FraudAlert.AlertStatus.RESOLVED, FraudAlert.AlertStatus.FALSE_POSITIVE):
            alert.resolved_at = timezone.now()
            update_fields.append("resolved_at")
        alert.save(update_fields=update_fields)

        serializer = FraudAlertSerializer(alert)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  BILL NEGOTIATION RESULTS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class BillNegotiationResultListView(APIView):
    """
    GET /api/v1/credit-optimization/bill-negotiations/

    Query params: bill_type, status
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            BillNegotiationResult.objects
            .filter(case__user=user)
            .select_related("creditor")
            .order_by("-created_at")
        )

        bill_type = request.query_params.get("bill_type")
        if bill_type:
            qs = qs.filter(bill_type=bill_type)

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        serializer = BillNegotiationResultListSerializer(qs[:100], many=True)
        return success(serializer.data)


class BillNegotiationResultDetailView(APIView):
    """
    GET /api/v1/credit-optimization/bill-negotiations/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            result = (
                BillNegotiationResult.objects
                .select_related("creditor", "case")
                .get(pk=pk, case__user=user)
            )
        except BillNegotiationResult.DoesNotExist:
            return not_found("Bill negotiation result not found.")

        serializer = BillNegotiationResultSerializer(result)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  CANCELLATION CONCIERGE                                                  ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class CancellationRequestListView(APIView):
    """
    GET  /api/v1/credit-optimization/cancellations/
    POST /api/v1/credit-optimization/cancellations/

    Query params (GET): status
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = CancellationRequest.objects.filter(user=user).order_by("-requested_at")

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        serializer = CancellationRequestListSerializer(qs[:100], many=True)
        return success(serializer.data)

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = CancellationRequestCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data

        # Validate subscription ownership if provided
        subscription_id = data.get("subscription_id")
        subscription = None
        if subscription_id:
            from credit_clear.accounts.models import DetectedSubscription
            try:
                subscription = DetectedSubscription.objects.get(
                    pk=subscription_id, user=user,
                )
            except DetectedSubscription.DoesNotExist:
                return not_found("Subscription not found.")

        monthly_amount = data.get("monthly_amount", 0)
        if subscription and not monthly_amount:
            monthly_amount = subscription.amount

        # Calculate annual savings based on subscription frequency
        annual_savings = monthly_amount * 12
        if subscription:
            annual_savings = subscription.annual_cost

        cancellation = CancellationRequest.objects.create(
            user=user,
            subscription=subscription,
            provider_name=data["provider_name"],
            account_identifier=data.get("account_identifier", ""),
            cancel_reason=data["cancel_reason"],
            cancel_reason_detail=data.get("cancel_reason_detail", ""),
            monthly_amount=monthly_amount,
            annual_savings=annual_savings,
        )

        result = CancellationRequestSerializer(cancellation)
        return created(result.data)


class CancellationRequestDetailView(APIView):
    """
    GET /api/v1/credit-optimization/cancellations/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            cancellation = CancellationRequest.objects.get(pk=pk, user=user)
        except CancellationRequest.DoesNotExist:
            return not_found("Cancellation request not found.")

        serializer = CancellationRequestSerializer(cancellation)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class CancellationRequestWithdrawView(APIView):
    """
    PATCH /api/v1/credit-optimization/cancellations/{id}/withdraw/
    User withdraws (cancels) their cancellation request.
    """

    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            cancellation = CancellationRequest.objects.get(pk=pk, user=user)
        except CancellationRequest.DoesNotExist:
            return not_found("Cancellation request not found.")

        terminal = {
            CancellationRequest.Status.CANCELLED,
            CancellationRequest.Status.FAILED,
            CancellationRequest.Status.WITHDRAWN,
        }
        if cancellation.status in terminal:
            from credit_clear.utils.response import error, CONFLICT
            return error(
                f"Request is already '{cancellation.status}' and cannot be withdrawn.",
                code=CONFLICT,
                status=409,
            )

        cancellation.status = CancellationRequest.Status.WITHDRAWN
        cancellation.save(update_fields=["status"])

        serializer = CancellationRequestSerializer(cancellation)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  DASHBOARD                                                               ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class OptimizationDashboardView(APIView):
    """
    GET /api/v1/credit-optimization/dashboard/
    Aggregated credit optimization overview.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        cases = OptimizationCase.objects.filter(user=user)
        total = cases.count()
        open_count = cases.filter(
            status__in=[OptimizationCase.Status.OPEN, OptimizationCase.Status.IN_PROGRESS],
        ).count()
        completed_count = cases.filter(status=OptimizationCase.Status.COMPLETED).count()

        active_disputes = BureauDispute.objects.filter(
            case__user=user,
            status__in=[
                BureauDispute.DisputeStatus.DRAFT,
                BureauDispute.DisputeStatus.SUBMITTED,
            ],
        ).count()

        pending_offers = NegotiationOffer.objects.filter(
            case__user=user,
            status__in=[
                NegotiationOffer.OfferStatus.DRAFT,
                NegotiationOffer.OfferStatus.SENT,
                NegotiationOffer.OfferStatus.COUNTER_RECEIVED,
            ],
        ).count()

        total_savings = (
            NegotiationOffer.objects
            .filter(case__user=user, status=NegotiationOffer.OfferStatus.ACCEPTED)
            .aggregate(total=Sum("savings"))["total"]
        ) or 0

        bill_savings = (
            BillNegotiationResult.objects
            .filter(case__user=user, status=BillNegotiationResult.NegotiationStatus.SUCCESS)
            .aggregate(total=Sum("total_savings"))["total"]
        ) or 0

        open_fraud = FraudAlert.objects.filter(
            user=user,
            status__in=[FraudAlert.AlertStatus.OPEN, FraudAlert.AlertStatus.INVESTIGATING],
        ).count()

        data = {
            "total_cases": total,
            "open_cases": open_count,
            "completed_cases": completed_count,
            "active_disputes": active_disputes,
            "pending_offers": pending_offers,
            "total_savings": total_savings + bill_savings,
            "open_fraud_alerts": open_fraud,
        }
        serializer = OptimizationDashboardSerializer(data)
        return success(serializer.data)
