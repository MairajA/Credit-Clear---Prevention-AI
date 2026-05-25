from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import OpenApiResponse
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.ai_engine.services import generate_recovery_plan
from credit_clear.risk_monitoring.models import CreditScore
from credit_clear.risk_monitoring.models import RiskAlert
from credit_clear.risk_monitoring.models import RiskScoreSnapshot
from credit_clear.risk_monitoring.services import compute_credit_score_forecast
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import CONFLICT
from credit_clear.utils.response import created
from credit_clear.utils.response import error
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import CreditScoreCreateSerializer
from .serializers import CreditScoreForecastSerializer
from .serializers import CreditScoreSerializer
from .serializers import CreditScoreSummarySerializer
from .serializers import RiskAlertSerializer
from .serializers import RiskDashboardSerializer
from .serializers import RiskScoreSnapshotSerializer

logger = logging.getLogger(__name__)


# Probability buckets used for the "3 High Risk / 2 Medium / 2 Safe" pill
# on the Home screen. Threshold values are deliberately conservative.
_HIGH_RISK_THRESHOLD = 60
_MEDIUM_RISK_THRESHOLD = 30
_LOW_RISK_THRESHOLD = 10


def _bucket_for(probability: float) -> str:
    if probability >= _HIGH_RISK_THRESHOLD:
        return "high_risk"
    if probability >= _MEDIUM_RISK_THRESHOLD:
        return "medium_risk"
    if probability >= _LOW_RISK_THRESHOLD:
        return "low_risk"
    return "safe"


# ═══════════════════════════════════════════════════════════════════════════
# RISK SCORES
# ═══════════════════════════════════════════════════════════════════════════


class RiskScoreListView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Scores"],
        summary="Risk score history (powers the 30-day prediction chart)",
        parameters=[
            OpenApiParameter(name="account", required=False, type=int),
            OpenApiParameter(name="days", required=False, type=int, description="History window in days"),
        ],
        responses={200: RiskScoreSnapshotSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        days = int(request.query_params.get("days", 30))
        since = timezone.now() - timedelta(days=days)

        qs = (
            RiskScoreSnapshot.objects
            .filter(user=user, evaluated_at__gte=since)
            .select_related("account")
            .order_by("-evaluated_at")
        )
        account_id = request.query_params.get("account")
        if account_id:
            qs = qs.filter(account_id=account_id)
        return success(RiskScoreSnapshotSerializer(qs[:100], many=True).data)


class RiskScoreLatestView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Scores"],
        summary="Most recent risk score snapshot",
        responses={200: RiskScoreSnapshotSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        score = (
            RiskScoreSnapshot.objects
            .filter(user=user)
            .select_related("account")
            .order_by("-evaluated_at")
            .first()
        )
        if not score:
            return not_found("No risk score available yet.")
        return success(RiskScoreSnapshotSerializer(score).data)


class RiskScoreDetailView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Scores"],
        summary="Single risk score snapshot",
        responses={200: RiskScoreSnapshotSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            score = RiskScoreSnapshot.objects.select_related("account").get(pk=pk, user=user)
        except RiskScoreSnapshot.DoesNotExist:
            return not_found("Risk score snapshot not found.")
        return success(RiskScoreSnapshotSerializer(score).data)


# ═══════════════════════════════════════════════════════════════════════════
# RISK ALERTS — Screen: Home alert card with 'Handle for me' / 'I'll handle it'
# ═══════════════════════════════════════════════════════════════════════════


class RiskAlertListView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Alerts"],
        summary="List risk alerts",
        parameters=[
            OpenApiParameter(name="status", required=False, type=str, description="open | acknowledged | resolved"),
        ],
        responses={200: RiskAlertSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            RiskAlert.objects
            .filter(user=user)
            .select_related("risk_score")
            .order_by("-triggered_at")
        )
        alert_status = request.query_params.get("status")
        if alert_status:
            qs = qs.filter(status=alert_status)
        return success(RiskAlertSerializer(qs[:50], many=True).data)


class RiskAlertDetailView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Alerts"],
        summary="Single risk alert",
        responses={200: RiskAlertSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            alert = RiskAlert.objects.select_related("risk_score").get(pk=pk, user=user)
        except RiskAlert.DoesNotExist:
            return not_found("Risk alert not found.")
        return success(RiskAlertSerializer(alert).data)


@method_decorator(csrf_exempt, name="dispatch")
class RiskAlertAcknowledgeView(APIView):
    """Screen: Home alert — 'I'll handle it' button."""

    @extend_schema(
        tags=["Risk Monitoring — Alerts"],
        summary="Acknowledge an open alert (user will handle it themselves)",
        request=None,
        responses={200: RiskAlertSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            alert = RiskAlert.objects.select_related("risk_score").get(pk=pk, user=user)
        except RiskAlert.DoesNotExist:
            return not_found("Risk alert not found.")

        if alert.status != RiskAlert.AlertStatus.OPEN:
            return error(f"Alert is already {alert.status}.", code=CONFLICT, status=409)

        alert.status = RiskAlert.AlertStatus.ACKNOWLEDGED
        alert.save(update_fields=["status"])
        return success(RiskAlertSerializer(alert).data)


@method_decorator(csrf_exempt, name="dispatch")
class RiskAlertHandleView(APIView):
    """
    Screen: Home alert — 'Handle for me' button.

    Triggers a recovery plan generation tied to this alert's at-risk payment.
    Returns the new plan, which the frontend then walks through Authorize →
    Activate. Acknowledges the alert atomically so it disappears from Home.
    """

    @extend_schema(
        tags=["Risk Monitoring — Alerts"],
        summary="Hand the alert to the AI (generates and returns a recovery plan)",
        request=None,
        responses={201: OpenApiResponse(description="alert (acknowledged) + plan (generated)")},
    )
    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            alert = (
                RiskAlert.objects
                .select_related("risk_score__account")
                .get(pk=pk, user=user)
            )
        except RiskAlert.DoesNotExist:
            return not_found("Risk alert not found.")

        if alert.status != RiskAlert.AlertStatus.OPEN:
            return error(f"Alert is already {alert.status}.", code=CONFLICT, status=409)

        plan = generate_recovery_plan(user=user, alert=alert)

        alert.status = RiskAlert.AlertStatus.ACKNOWLEDGED
        alert.save(update_fields=["status"])

        from credit_clear.ai_engine.api.serializers import RecoveryPlanSerializer
        return created({
            "alert": RiskAlertSerializer(alert).data,
            "plan": RecoveryPlanSerializer(plan).data,
        })


# ═══════════════════════════════════════════════════════════════════════════
# RISK DASHBOARD — Screen: Home 'Overall Risk Status' pill
# ═══════════════════════════════════════════════════════════════════════════


class RiskDashboardView(APIView):
    """Aggregated risk overview including severity breakdown by account."""

    @extend_schema(
        tags=["Risk Monitoring — Dashboard"],
        summary="Risk dashboard with severity breakdown (High / Medium / Low / Safe)",
        responses={200: RiskDashboardSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        latest_score = (
            RiskScoreSnapshot.objects
            .filter(user=user)
            .select_related("account")
            .order_by("-evaluated_at")
            .first()
        )

        trend = "stable"
        if latest_score:
            previous = (
                RiskScoreSnapshot.objects
                .filter(user=user, evaluated_at__lt=latest_score.evaluated_at)
                .order_by("-evaluated_at")
                .first()
            )
            if previous:
                diff = latest_score.missed_payment_probability - previous.missed_payment_probability
                if diff > 5:
                    trend = "declining"
                elif diff < -5:
                    trend = "improving"

        open_count = RiskAlert.objects.filter(user=user, status=RiskAlert.AlertStatus.OPEN).count()
        resolved_count = RiskAlert.objects.filter(user=user, status=RiskAlert.AlertStatus.RESOLVED).count()

        highest_risk = None
        if latest_score and latest_score.account:
            highest_risk = {
                "account_id": latest_score.account.id,
                "display_name": latest_score.account.display_name,
                "probability": float(latest_score.missed_payment_probability),
            }

        # Severity breakdown — pick the most recent score per linked account
        # so a user with N accounts gets N buckets summed up.
        latest_per_account = (
            RiskScoreSnapshot.objects
            .filter(user=user, account__isnull=False)
            .order_by("account_id", "-evaluated_at")
            .distinct("account_id")
        )
        buckets = {"high_risk": 0, "medium_risk": 0, "low_risk": 0, "safe": 0}
        for snapshot in latest_per_account:
            buckets[_bucket_for(float(snapshot.missed_payment_probability))] += 1

        data = {
            "current_score": float(latest_score.missed_payment_probability) if latest_score else None,
            "score_trend": trend,
            "open_alerts_count": open_count,
            "resolved_alerts_count": resolved_count,
            "highest_risk_account": highest_risk,
            "severity_breakdown": buckets,
            "last_evaluated_at": latest_score.evaluated_at if latest_score else None,
        }
        return success(RiskDashboardSerializer(data).data)


# ═══════════════════════════════════════════════════════════════════════════
# CREDIT SCORE
# ═══════════════════════════════════════════════════════════════════════════


class CreditScoreListView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Credit Score"],
        summary="Credit score history",
        parameters=[
            OpenApiParameter(name="source", required=False, type=str),
            OpenApiParameter(name="days", required=False, type=int),
        ],
        responses={200: CreditScoreSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        days = int(request.query_params.get("days", 365))
        since = timezone.now() - timedelta(days=days)
        qs = CreditScore.objects.filter(user=user, fetched_at__gte=since)
        source = request.query_params.get("source")
        if source:
            qs = qs.filter(source=source)
        return success(CreditScoreSerializer(qs[:100], many=True).data)


class CreditScoreLatestView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Credit Score"],
        summary="Latest credit score",
        responses={200: CreditScoreSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        score = CreditScore.objects.filter(user=user).first()
        if not score:
            return not_found("No credit score available yet.")
        return success(CreditScoreSerializer(score).data)


@method_decorator(csrf_exempt, name="dispatch")
class CreditScoreCreateView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Credit Score"],
        summary="Record a new credit score",
        request=CreditScoreCreateSerializer,
        responses={201: CreditScoreSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = CreditScoreCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        score_val = serializer.validated_data["score"]
        source = serializer.validated_data["source"]
        factors = serializer.validated_data.get("factors", [])

        previous = CreditScore.objects.filter(user=user, source=source).first()
        score_change = score_val - previous.score if previous else 0

        credit_score = CreditScore.objects.create(
            user=user,
            score=score_val,
            source=source,
            rating=CreditScore.compute_rating(score_val),
            score_change=score_change,
            factors=factors,
        )
        return created(CreditScoreSerializer(credit_score).data)


class CreditScoreForecastView(APIView):
    """
    30 / 60 / 90 day credit score projection — drives the Co-Pilot chat's
    '90 Day Score Forecast' card. Computed from real DB state (disputes
    in review, active recovery plans, current utilization).

    Returns 404 when the user has no baseline CreditScore yet.
    """

    @extend_schema(
        tags=["Risk Monitoring — Credit Score"],
        summary="Forecast credit score over next 90 days (real computation, no mock)",
        responses={200: CreditScoreForecastSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        forecast = compute_credit_score_forecast(user)
        if forecast is None:
            return not_found(
                "No credit score on file. Pull a credit report first to enable forecasting.",
            )
        return success(CreditScoreForecastSerializer(forecast).data)


class CreditScoreSummaryView(APIView):
    @extend_schema(
        tags=["Risk Monitoring — Credit Score"],
        summary="Score summary + 30-day trend + history (Home screen gauge)",
        responses={200: CreditScoreSummarySerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        latest = CreditScore.objects.filter(user=user).first()

        change_30d = 0
        trend = "stable"
        if latest:
            thirty_ago = latest.fetched_at - timedelta(days=30)
            previous = (
                CreditScore.objects
                .filter(user=user, source=latest.source, fetched_at__lte=thirty_ago)
                .first()
            )
            if previous:
                change_30d = latest.score - previous.score
                if change_30d > 5:
                    trend = "improving"
                elif change_30d < -5:
                    trend = "declining"

        history = CreditScore.objects.filter(user=user)[:12]
        data = {
            "latest_score": latest.score if latest else None,
            "rating": latest.rating if latest else None,
            "source": latest.source if latest else None,
            "change_30d": change_30d,
            "trend": trend,
            "history": CreditScoreSerializer(history, many=True).data,
        }
        return success(CreditScoreSummarySerializer(data).data)
