from __future__ import annotations

import logging

from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import OpenApiResponse
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.accounts.models import LinkedAccount
from credit_clear.notifications.models import BalanceAlertRule
from credit_clear.notifications.models import Notification
from credit_clear.notifications.models import NotificationPreference
from credit_clear.notifications.models import OverdraftForecast
from credit_clear.notifications.services import evaluate_balance_alerts
from credit_clear.notifications.services import generate_overdraft_forecast
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import no_content
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import BalanceAlertEvaluationSerializer
from .serializers import BalanceAlertRuleSerializer
from .serializers import NotificationListSerializer
from .serializers import NotificationPreferenceSerializer
from .serializers import NotificationSerializer
from .serializers import OverdraftForecastSerializer
from .serializers import OverdraftForecastSummarySerializer
from .serializers import UnreadCountSerializer

logger = logging.getLogger(__name__)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  NOTIFICATIONS                                                           ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class NotificationListView(APIView):
    """List notifications. category matches Notifications-screen tabs (alert/ai_action/bill/subscription)."""

    @extend_schema(
        tags=["Notifications"],
        summary="List notifications (filterable by tab)",
        parameters=[
            OpenApiParameter(name="channel", required=False, type=str),
            OpenApiParameter(name="status", required=False, type=str),
            OpenApiParameter(
                name="category",
                required=False,
                type=str,
                description="UI tab — alert / ai_action / bill / subscription / score_change / intervention / system",
            ),
        ],
        responses={200: NotificationListSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = Notification.objects.filter(user=user).order_by("-created_at")

        channel = request.query_params.get("channel")
        if channel:
            qs = qs.filter(channel=channel)

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)

        serializer = NotificationListSerializer(qs[:100], many=True)
        return success(serializer.data)


class NotificationDetailView(APIView):
    """Single notification with full payload + deep-link metadata."""

    @extend_schema(
        tags=["Notifications"],
        summary="Get a single notification",
        responses={200: NotificationSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            notification = Notification.objects.get(pk=pk, user=user)
        except Notification.DoesNotExist:
            return not_found("Notification not found.")

        serializer = NotificationSerializer(notification)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class NotificationMarkReadView(APIView):
    @extend_schema(
        tags=["Notifications"],
        summary="Mark a notification as read",
        request=None,
        responses={200: NotificationSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            notification = Notification.objects.get(pk=pk, user=user)
        except Notification.DoesNotExist:
            return not_found("Notification not found.")

        if notification.status != Notification.Status.READ:
            notification.status = Notification.Status.READ
            notification.save(update_fields=["status"])

        serializer = NotificationSerializer(notification)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class NotificationMarkAllReadView(APIView):
    @extend_schema(
        tags=["Notifications"],
        summary="Mark all sent notifications as read (Notifications screen badge)",
        request=None,
        responses={200: OpenApiResponse(description="marked_read: integer count")},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        updated = (
            Notification.objects
            .filter(user=user, status=Notification.Status.SENT)
            .update(status=Notification.Status.READ)
        )

        return success({"marked_read": updated})


class UnreadCountView(APIView):
    @extend_schema(
        tags=["Notifications"],
        summary="Unread notification count (bell icon badge)",
        responses={200: UnreadCountSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        count = Notification.objects.filter(
            user=user, status=Notification.Status.SENT,
        ).count()

        serializer = UnreadCountSerializer({"unread_count": count})
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  PREFERENCES                                                             ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class PreferenceListView(APIView):
    @extend_schema(
        tags=["Notifications — Preferences"],
        summary="List notification preferences for all channels",
        responses={200: NotificationPreferenceSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        # Ensure preferences exist for all channels
        for channel in Notification.Channel.values:
            NotificationPreference.objects.get_or_create(
                user=user, channel=channel,
            )

        prefs = NotificationPreference.objects.filter(user=user).order_by("channel")
        serializer = NotificationPreferenceSerializer(prefs, many=True)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class PreferenceUpdateView(APIView):
    @extend_schema(
        tags=["Notifications — Preferences"],
        summary="Update preferences for a specific channel",
        request=NotificationPreferenceSerializer,
        responses={200: NotificationPreferenceSerializer},
    )
    def patch(self, request, channel: str):
        user, err = bearer_auth(request)
        if err:
            return err

        valid_channels = {c.value for c in Notification.Channel}
        if channel not in valid_channels:
            return not_found(f"Invalid channel. Must be one of: {', '.join(valid_channels)}")

        pref, _ = NotificationPreference.objects.get_or_create(
            user=user, channel=channel,
        )

        serializer = NotificationPreferenceSerializer(pref, data=request.data, partial=True)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save()
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  BALANCE ALERT RULES                                                     ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class BalanceAlertRuleListView(APIView):
    @extend_schema(
        tags=["Notifications — Balance Alerts"],
        summary="List balance alert rules",
        parameters=[
            OpenApiParameter(name="alert_type", required=False, type=str),
            OpenApiParameter(name="is_enabled", required=False, type=bool),
        ],
        responses={200: BalanceAlertRuleSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            BalanceAlertRule.objects
            .filter(user=user)
            .select_related("account")
            .order_by("-created_at")
        )

        alert_type = request.query_params.get("alert_type")
        if alert_type:
            qs = qs.filter(alert_type=alert_type)

        is_enabled = request.query_params.get("is_enabled")
        if is_enabled == "true":
            qs = qs.filter(is_enabled=True)
        elif is_enabled == "false":
            qs = qs.filter(is_enabled=False)

        serializer = BalanceAlertRuleSerializer(qs, many=True)
        return success(serializer.data)

    @extend_schema(
        tags=["Notifications — Balance Alerts"],
        summary="Create a balance alert rule",
        request=BalanceAlertRuleSerializer,
        responses={201: BalanceAlertRuleSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = BalanceAlertRuleSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        # Validate account ownership
        account = serializer.validated_data.get("account")
        if account and account.user_id != user.id:
            return not_found("Linked account not found.")

        serializer.save(user=user)
        return created(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class BalanceAlertRuleDetailView(APIView):
    @extend_schema(
        tags=["Notifications — Balance Alerts"],
        summary="Get a balance alert rule",
        responses={200: BalanceAlertRuleSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            rule = (
                BalanceAlertRule.objects
                .select_related("account")
                .get(pk=pk, user=user)
            )
        except BalanceAlertRule.DoesNotExist:
            return not_found("Balance alert rule not found.")

        serializer = BalanceAlertRuleSerializer(rule)
        return success(serializer.data)

    @extend_schema(
        tags=["Notifications — Balance Alerts"],
        summary="Update a balance alert rule",
        request=BalanceAlertRuleSerializer,
        responses={200: BalanceAlertRuleSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            rule = BalanceAlertRule.objects.get(pk=pk, user=user)
        except BalanceAlertRule.DoesNotExist:
            return not_found("Balance alert rule not found.")

        serializer = BalanceAlertRuleSerializer(rule, data=request.data, partial=True)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save()
        return success(serializer.data)

    @extend_schema(
        tags=["Notifications — Balance Alerts"],
        summary="Delete a balance alert rule",
        responses={204: None},
    )
    def delete(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            rule = BalanceAlertRule.objects.get(pk=pk, user=user)
        except BalanceAlertRule.DoesNotExist:
            return not_found("Balance alert rule not found.")

        rule.delete()
        return no_content()


@method_decorator(csrf_exempt, name="dispatch")
class BalanceAlertEvaluateView(APIView):
    @extend_schema(
        tags=["Notifications — Balance Alerts"],
        summary="Trigger evaluation of all enabled balance alert rules",
        request=None,
        responses={200: BalanceAlertEvaluationSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        stats = evaluate_balance_alerts(user)
        serializer = BalanceAlertEvaluationSerializer(stats)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  OVERDRAFT FORECAST                                                      ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class OverdraftForecastView(APIView):
    @extend_schema(
        tags=["Notifications — Overdraft"],
        summary="Generate an overdraft risk forecast (1-30 day window)",
        request=None,
        responses={200: OverdraftForecastSummarySerializer(many=True)},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        days = min(int(request.data.get("days", 7)), 30)
        forecasts = generate_overdraft_forecast(user, forecast_days=days)

        serializer = OverdraftForecastSummarySerializer(forecasts, many=True)
        return success(serializer.data)


class OverdraftForecastHistoryView(APIView):
    @extend_schema(
        tags=["Notifications — Overdraft"],
        summary="Recent overdraft forecasts",
        parameters=[
            OpenApiParameter(name="risk_level", required=False, type=str),
            OpenApiParameter(name="account", required=False, type=int),
        ],
        responses={200: OverdraftForecastSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            OverdraftForecast.objects
            .filter(user=user)
            .select_related("account")
            .order_by("-evaluated_at")
        )

        risk_level = request.query_params.get("risk_level")
        if risk_level:
            qs = qs.filter(risk_level=risk_level)

        account_id = request.query_params.get("account")
        if account_id:
            qs = qs.filter(account_id=account_id)

        serializer = OverdraftForecastSerializer(qs[:50], many=True)
        return success(serializer.data)
