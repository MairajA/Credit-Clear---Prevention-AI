from rest_framework import serializers

from credit_clear.notifications.models import BalanceAlertRule
from credit_clear.notifications.models import Notification
from credit_clear.notifications.models import NotificationPreference
from credit_clear.notifications.models import OverdraftForecast


class NotificationListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "channel",
            "category",
            "status",
            "title",
            "message",
            "action_type",
            "action_url",
            "sent_at",
            "created_at",
        ]
        read_only_fields = fields


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "channel",
            "category",
            "status",
            "title",
            "message",
            "payload",
            "action_type",
            "action_url",
            "scheduled_for",
            "sent_at",
            "created_at",
        ]
        read_only_fields = fields


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = [
            "id",
            "channel",
            "risk_alerts",
            "intervention_updates",
            "payment_reminders",
            "score_changes",
            "fraud_alerts",
            "marketing",
            "weekly_summary",
            "quiet_hours_start",
            "quiet_hours_end",
            "is_enabled",
            "updated_at",
        ]
        read_only_fields = ["id", "channel", "updated_at"]


class UnreadCountSerializer(serializers.Serializer):
    unread_count = serializers.IntegerField()


# ---------------------------------------------------------------------------
# Balance Alert Rules
# ---------------------------------------------------------------------------

class BalanceAlertRuleSerializer(serializers.ModelSerializer):
    account_display_name = serializers.CharField(
        source="account.display_name", read_only=True, default=None,
    )

    class Meta:
        model = BalanceAlertRule
        fields = [
            "id",
            "account",
            "account_display_name",
            "alert_type",
            "threshold_amount",
            "is_enabled",
            "cooldown_hours",
            "last_triggered_at",
            "trigger_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "account_display_name", "last_triggered_at",
            "trigger_count", "created_at", "updated_at",
        ]


class BalanceAlertEvaluationSerializer(serializers.Serializer):
    checked = serializers.IntegerField()
    triggered = serializers.IntegerField()
    skipped_cooldown = serializers.IntegerField()


# ---------------------------------------------------------------------------
# Overdraft Forecast
# ---------------------------------------------------------------------------

class OverdraftForecastSerializer(serializers.ModelSerializer):
    account_display_name = serializers.CharField(
        source="account.display_name", read_only=True, default=None,
    )

    class Meta:
        model = OverdraftForecast
        fields = [
            "id",
            "account",
            "account_display_name",
            "current_balance",
            "upcoming_bills_total",
            "projected_balance",
            "forecast_days",
            "risk_level",
            "bills_at_risk",
            "evaluated_at",
        ]
        read_only_fields = fields


class OverdraftForecastSummarySerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    account_name = serializers.CharField()
    current_balance = serializers.DecimalField(max_digits=14, decimal_places=2)
    upcoming_bills_total = serializers.DecimalField(max_digits=14, decimal_places=2)
    projected_balance = serializers.DecimalField(max_digits=14, decimal_places=2)
    risk_level = serializers.CharField()
    bills_at_risk_count = serializers.IntegerField()
