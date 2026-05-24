from __future__ import annotations

import logging

from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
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
    """
    GET /api/v1/notifications/
    List user notifications.

    Query params: channel, status, category
    category matches the UI tabs: alert, ai_action, bill, subscription, score_change, intervention, system
    """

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
    """
    GET /api/v1/notifications/{id}/
    """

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
    """
    PATCH /api/v1/notifications/{id}/read/
    Mark a notification as read.
    """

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
    """
    POST /api/v1/notifications/read-all/
    Mark all sent notifications as read.
    """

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
    """
    GET /api/v1/notifications/unread-count/
    Get count of unread (sent but not read) notifications.
    """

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
    """
    GET /api/v1/notifications/preferences/
    List notification preferences for all channels.
    """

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
    """
    PATCH /api/v1/notifications/preferences/{channel}/
    Update preferences for a specific channel.

    Body: any subset of preference fields.
    """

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
    """
    GET  /api/v1/notifications/balance-alerts/
    POST /api/v1/notifications/balance-alerts/

    Query params (GET): alert_type, is_enabled (true/false)
    """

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
    """
    GET    /api/v1/notifications/balance-alerts/{id}/
    PATCH  /api/v1/notifications/balance-alerts/{id}/
    DELETE /api/v1/notifications/balance-alerts/{id}/
    """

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
    """
    POST /api/v1/notifications/balance-alerts/evaluate/
    Manually trigger balance alert evaluation for the user.
    """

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
    """
    POST /api/v1/notifications/overdraft-forecast/
    Generate a fresh overdraft risk forecast.

    Query params: days (forecast window, default 7, max 30)
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        days = min(int(request.data.get("days", 7)), 30)
        forecasts = generate_overdraft_forecast(user, forecast_days=days)

        serializer = OverdraftForecastSummarySerializer(forecasts, many=True)
        return success(serializer.data)


class OverdraftForecastHistoryView(APIView):
    """
    GET /api/v1/notifications/overdraft-forecast/history/
    Recent overdraft forecasts.

    Query params: risk_level, account
    """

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
