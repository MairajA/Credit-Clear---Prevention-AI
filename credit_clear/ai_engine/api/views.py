from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import PaymentDue
from credit_clear.ai_engine.models import CreditAnalysis
from credit_clear.ai_engine.models import CreditReportPull
from credit_clear.ai_engine.models import RecoveryPlan
from credit_clear.ai_engine.services import generate_recovery_plan
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import CONFLICT
from credit_clear.utils.response import created
from credit_clear.utils.response import error
from credit_clear.utils.response import not_found
from credit_clear.utils.response import rate_limited
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import CreditAnalysisSerializer
from .serializers import CreditReportPullDetailSerializer
from .serializers import CreditReportPullRequestSerializer
from .serializers import CreditReportPullSerializer
from .serializers import RecoveryPlanGenerateSerializer
from .serializers import RecoveryPlanProgressSerializer
from .serializers import RecoveryPlanSerializer
from .serializers import RecoveryPlanUpdateSerializer

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
# CREDIT REPORT PULLS
# ═══════════════════════════════════════════════════════════════════════════


class ReportPullListView(APIView):
    @extend_schema(
        tags=["AI Engine — Report Pulls"],
        summary="List credit report pulls",
        parameters=[
            OpenApiParameter(name="bureau", required=False, type=str),
            OpenApiParameter(name="status", required=False, type=str),
        ],
        responses={200: CreditReportPullSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = CreditReportPull.objects.filter(user=user).order_by("-pulled_at")
        bureau = request.query_params.get("bureau")
        if bureau:
            qs = qs.filter(bureau=bureau)
        pull_status = request.query_params.get("status")
        if pull_status:
            qs = qs.filter(status=pull_status)

        return success(CreditReportPullSerializer(qs[:50], many=True).data)


class ReportPullDetailView(APIView):
    @extend_schema(
        tags=["AI Engine — Report Pulls"],
        summary="Get one credit report pull (incl. raw_report)",
        responses={200: CreditReportPullDetailSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            pull = CreditReportPull.objects.get(pk=pk, user=user)
        except CreditReportPull.DoesNotExist:
            return not_found("Credit report pull not found.")
        return success(CreditReportPullDetailSerializer(pull).data)


@method_decorator(csrf_exempt, name="dispatch")
class ReportPullCreateView(APIView):
    @extend_schema(
        tags=["AI Engine — Report Pulls"],
        summary="Initiate a credit report pull (rate-limited 3/day per bureau)",
        request=CreditReportPullRequestSerializer,
        responses={201: CreditReportPullSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = CreditReportPullRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        bureau = serializer.validated_data["bureau"]

        today_start = timezone.now() - timedelta(days=1)
        recent_count = CreditReportPull.objects.filter(
            user=user, bureau=bureau, pulled_at__gte=today_start,
        ).count()
        if recent_count >= 3:
            return rate_limited("Maximum 3 bureau pulls per day. Please try again tomorrow.")

        pull = CreditReportPull.objects.create(
            user=user,
            bureau=bureau,
            status=CreditReportPull.PullStatus.PENDING,
        )
        # TODO(integration): dispatch Celery task to call the bureau API.
        logger.info("Credit report pull initiated: user=%s bureau=%s pull_id=%s", user.id, bureau, pull.id)
        return created(CreditReportPullSerializer(pull).data)


# ═══════════════════════════════════════════════════════════════════════════
# CREDIT ANALYSIS
# ═══════════════════════════════════════════════════════════════════════════


class AnalysisListView(APIView):
    @extend_schema(
        tags=["AI Engine — Analysis"],
        summary="List credit analyses",
        responses={200: CreditAnalysisSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            CreditAnalysis.objects
            .filter(user=user)
            .select_related("report_pull")
            .order_by("-generated_at")
        )
        bureau = request.query_params.get("bureau_source")
        if bureau:
            qs = qs.filter(bureau_source=bureau)
        return success(CreditAnalysisSerializer(qs[:50], many=True).data)


class AnalysisDetailView(APIView):
    @extend_schema(
        tags=["AI Engine — Analysis"],
        summary="Get a single credit analysis",
        responses={200: CreditAnalysisSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            analysis = CreditAnalysis.objects.select_related("report_pull").get(pk=pk, user=user)
        except CreditAnalysis.DoesNotExist:
            return not_found("Credit analysis not found.")
        return success(CreditAnalysisSerializer(analysis).data)


class AnalysisLatestView(APIView):
    @extend_schema(
        tags=["AI Engine — Analysis"],
        summary="Latest credit analysis",
        responses={200: CreditAnalysisSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        analysis = (
            CreditAnalysis.objects
            .filter(user=user)
            .select_related("report_pull")
            .order_by("-generated_at")
            .first()
        )
        if not analysis:
            return not_found("No credit analysis found. Initiate a credit report pull first.")
        return success(CreditAnalysisSerializer(analysis).data)


# ═══════════════════════════════════════════════════════════════════════════
# RECOVERY PLAN — Screens: AI Intervention / Authorize / Activated
# ═══════════════════════════════════════════════════════════════════════════


class RecoveryPlanListView(APIView):
    @extend_schema(
        tags=["AI Engine — Recovery Plans"],
        summary="List recovery plans",
        responses={200: RecoveryPlanSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            RecoveryPlan.objects
            .filter(user=user)
            .select_related("analysis", "target_account", "target_payment_due")
            .prefetch_related("steps")
            .order_by("-created_at")
        )
        plan_status = request.query_params.get("status")
        if plan_status:
            qs = qs.filter(status=plan_status)
        return success(RecoveryPlanSerializer(qs[:20], many=True).data)


class RecoveryPlanDetailView(APIView):
    @extend_schema(
        tags=["AI Engine — Recovery Plans"],
        summary="Get a recovery plan",
        responses={200: RecoveryPlanSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            plan = (
                RecoveryPlan.objects
                .select_related("analysis", "target_account", "target_payment_due")
                .prefetch_related("steps")
                .get(pk=pk, user=user)
            )
        except RecoveryPlan.DoesNotExist:
            return not_found("Recovery plan not found.")
        return success(RecoveryPlanSerializer(plan).data)

    @extend_schema(
        tags=["AI Engine — Recovery Plans"],
        summary="Update plan status",
        request=RecoveryPlanUpdateSerializer,
        responses={200: RecoveryPlanSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            plan = RecoveryPlan.objects.get(pk=pk, user=user)
        except RecoveryPlan.DoesNotExist:
            return not_found("Recovery plan not found.")

        serializer = RecoveryPlanUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        plan.status = serializer.validated_data["status"]
        plan.save(update_fields=["status", "updated_at"])
        return success(RecoveryPlanSerializer(plan).data)


@method_decorator(csrf_exempt, name="dispatch")
class RecoveryPlanGenerateView(APIView):
    """
    Generate a recovery plan. All values computed from real DB state — no
    hardcoded risk percentages or fake step copy. See ai_engine/services.py.
    """

    @extend_schema(
        tags=["AI Engine — Recovery Plans"],
        summary="Generate a recovery plan (real data — no mock placeholders)",
        request=RecoveryPlanGenerateSerializer,
        responses={201: RecoveryPlanSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = RecoveryPlanGenerateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)
        data = serializer.validated_data

        analysis = None
        if data.get("analysis_id"):
            try:
                analysis = CreditAnalysis.objects.get(pk=data["analysis_id"], user=user)
            except CreditAnalysis.DoesNotExist:
                return not_found("Credit analysis not found.")
        else:
            analysis = (
                CreditAnalysis.objects
                .filter(user=user)
                .order_by("-generated_at")
                .first()
            )

        alert = None
        if data.get("alert_id"):
            from credit_clear.risk_monitoring.models import RiskAlert
            try:
                alert = RiskAlert.objects.select_related("risk_score__account").get(
                    pk=data["alert_id"], user=user,
                )
            except RiskAlert.DoesNotExist:
                return not_found("Risk alert not found.")

        target_account = None
        if data.get("target_account_id"):
            try:
                target_account = LinkedAccount.objects.get(pk=data["target_account_id"], user=user)
            except LinkedAccount.DoesNotExist:
                return not_found("Target account not found.")

        target_payment_due = None
        if data.get("target_payment_due_id"):
            try:
                target_payment_due = PaymentDue.objects.select_related("account").get(
                    pk=data["target_payment_due_id"], account__user=user,
                )
            except PaymentDue.DoesNotExist:
                return not_found("Target payment due not found.")

        plan = generate_recovery_plan(
            user=user,
            analysis=analysis,
            alert=alert,
            target_account=target_account,
            target_payment_due=target_payment_due,
        )
        logger.info("Recovery plan generated: user=%s plan_id=%s strategy=%s", user.id, plan.id, plan.strategy)
        return created(RecoveryPlanSerializer(plan).data)


@method_decorator(csrf_exempt, name="dispatch")
class RecoveryPlanAuthorizeView(APIView):
    """Screen: 'Authorize AI Plan' confirm button."""

    @extend_schema(
        tags=["AI Engine — Recovery Plans"],
        summary="Authorize the AI to act on this plan",
        request=None,
        responses={200: RecoveryPlanSerializer},
    )
    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            plan = RecoveryPlan.objects.get(pk=pk, user=user)
        except RecoveryPlan.DoesNotExist:
            return not_found("Recovery plan not found.")

        if plan.authorized:
            return error("Plan is already authorized.", code=CONFLICT, status=409)

        if plan.status not in (RecoveryPlan.PlanStatus.DRAFT, RecoveryPlan.PlanStatus.PENDING_AUTH):
            return validation_error({"status": f"Cannot authorize a plan in '{plan.status}' status."})

        plan.authorized = True
        plan.authorized_at = timezone.now()
        plan.save(update_fields=["authorized", "authorized_at", "updated_at"])
        return success(RecoveryPlanSerializer(plan).data)


@method_decorator(csrf_exempt, name="dispatch")
class RecoveryPlanActivateView(APIView):
    """Screen: 'AI Intervention Plan Activated'."""

    @extend_schema(
        tags=["AI Engine — Recovery Plans"],
        summary="Activate an authorized plan (AI starts working)",
        request=None,
        responses={200: RecoveryPlanSerializer},
    )
    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            plan = RecoveryPlan.objects.get(pk=pk, user=user)
        except RecoveryPlan.DoesNotExist:
            return not_found("Recovery plan not found.")

        if not plan.authorized:
            return validation_error({"plan": "Plan must be authorized before activation."})

        if plan.status == RecoveryPlan.PlanStatus.ACTIVE:
            return error("Plan is already active.", code=CONFLICT, status=409)

        plan.status = RecoveryPlan.PlanStatus.ACTIVE
        plan.activated_at = timezone.now()
        plan.save(update_fields=["status", "activated_at", "updated_at"])
        # TODO(integration): dispatch Celery task to start step execution.
        return success(RecoveryPlanSerializer(plan).data)


@method_decorator(csrf_exempt, name="dispatch")
class RecoveryPlanDeclineView(APIView):
    """Screen: AI Intervention Plan — 'I'll Handle it myself' button."""

    @extend_schema(
        tags=["AI Engine — Recovery Plans"],
        summary="Decline a plan (user chooses to handle it themselves)",
        request=None,
        responses={200: RecoveryPlanSerializer},
    )
    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            plan = RecoveryPlan.objects.get(pk=pk, user=user)
        except RecoveryPlan.DoesNotExist:
            return not_found("Recovery plan not found.")

        if plan.status in (RecoveryPlan.PlanStatus.ACTIVE, RecoveryPlan.PlanStatus.COMPLETED):
            return error(
                f"Cannot decline a plan in '{plan.status}' status.",
                code=CONFLICT,
                status=409,
            )

        plan.status = RecoveryPlan.PlanStatus.ARCHIVED
        plan.declined_at = timezone.now()
        plan.save(update_fields=["status", "declined_at", "updated_at"])
        return success(RecoveryPlanSerializer(plan).data)


class RecoveryPlanProgressView(APIView):
    """Screen: 'Analyzing Data, Generating Plan' loading indicator."""

    @extend_schema(
        tags=["AI Engine — Recovery Plans"],
        summary="Poll generation progress for the loading screen",
        responses={200: RecoveryPlanProgressSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            plan = RecoveryPlan.objects.get(pk=pk, user=user)
        except RecoveryPlan.DoesNotExist:
            return not_found("Recovery plan not found.")

        data = {
            "plan_id": plan.pk,
            "status": plan.status,
            "progress_percent": plan.progress_percent,
            "is_ready": plan.status != RecoveryPlan.PlanStatus.GENERATING,
        }
        return success(RecoveryPlanProgressSerializer(data).data)
