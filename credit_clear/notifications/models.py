from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Channel(models.TextChoices):
        IN_APP = "in_app", "In App"
        EMAIL = "email", "Email"
        SMS = "sms", "SMS"
        PUSH = "push", "Push"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        READ = "read", "Read"

    class Category(models.TextChoices):
        ALERT = "alert", "Alert"
        AI_ACTION = "ai_action", "AI Action"
        BILL = "bill", "Bill"
        SUBSCRIPTION = "subscription", "Subscription"
        SCORE_CHANGE = "score_change", "Score Change"
        INTERVENTION = "intervention", "Intervention"
        SYSTEM = "system", "System"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    channel = models.CharField(max_length=20, choices=Channel.choices, db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED, db_index=True)
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.SYSTEM,
        db_index=True,
        help_text="Notification type for tab filtering (Alerts, AI Actions, Bills, etc.)",
    )
    title = models.CharField(max_length=255)
    message = models.TextField()
    payload = models.JSONField(default=dict, blank=True)
    action_type = models.CharField(
        max_length=50,
        blank=True,
        help_text="Deep-link action type (e.g. 'open_payment', 'view_intervention', 'view_score')",
    )
    action_url = models.CharField(
        max_length=500,
        blank=True,
        help_text="Deep-link URL or route for 'Take Action Now' button",
    )
    scheduled_for = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status", "created_at"]),
            models.Index(fields=["user", "category", "created_at"]),
        ]


class BalanceAlertRule(models.Model):
    """
    User-defined balance threshold rules.
    When a linked account's balance drops below the threshold,
    a notification is triggered.
    """

    class AlertType(models.TextChoices):
        LOW_BALANCE = "low_balance", "Low Balance"
        HIGH_BALANCE = "high_balance", "High Balance"
        OVERDRAFT_RISK = "overdraft_risk", "Overdraft Risk"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="balance_alert_rules",
    )
    account = models.ForeignKey(
        "accounts.LinkedAccount",
        on_delete=models.CASCADE,
        related_name="balance_alert_rules",
    )
    alert_type = models.CharField(
        max_length=20,
        choices=AlertType.choices,
        default=AlertType.LOW_BALANCE,
    )
    threshold_amount = models.DecimalField(max_digits=14, decimal_places=2)
    is_enabled = models.BooleanField(default=True)
    last_triggered_at = models.DateTimeField(null=True, blank=True)
    trigger_count = models.PositiveIntegerField(default=0)
    cooldown_hours = models.PositiveSmallIntegerField(
        default=24,
        help_text="Minimum hours between repeated alerts for same rule",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("user", "account", "alert_type")]
        indexes = [
            models.Index(fields=["user", "is_enabled"]),
        ]


class OverdraftForecast(models.Model):
    """
    Predicted overdraft risk for a user account based on
    upcoming bills vs available balance.
    """

    class RiskLevel(models.TextChoices):
        SAFE = "safe", "Safe"
        LOW = "low", "Low Risk"
        MEDIUM = "medium", "Medium Risk"
        HIGH = "high", "High Risk"
        CRITICAL = "critical", "Critical"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="overdraft_forecasts",
    )
    account = models.ForeignKey(
        "accounts.LinkedAccount",
        on_delete=models.CASCADE,
        related_name="overdraft_forecasts",
    )
    current_balance = models.DecimalField(max_digits=14, decimal_places=2)
    upcoming_bills_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    projected_balance = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        help_text="Balance after all upcoming bills in the forecast window",
    )
    forecast_days = models.PositiveSmallIntegerField(default=7)
    risk_level = models.CharField(
        max_length=10,
        choices=RiskLevel.choices,
        default=RiskLevel.SAFE,
    )
    bills_at_risk = models.JSONField(
        default=list,
        blank=True,
        help_text="List of bill dicts that may not clear",
    )
    evaluated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "evaluated_at"]),
            models.Index(fields=["risk_level", "evaluated_at"]),
        ]


class NotificationPreference(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_preferences")
    channel = models.CharField(max_length=20, choices=Notification.Channel.choices)
    risk_alerts = models.BooleanField(default=True)
    intervention_updates = models.BooleanField(default=True)
    payment_reminders = models.BooleanField(default=True)
    score_changes = models.BooleanField(default=True)
    fraud_alerts = models.BooleanField(default=True)
    marketing = models.BooleanField(default=False)
    weekly_summary = models.BooleanField(default=True)
    quiet_hours_start = models.TimeField(null=True, blank=True)
    quiet_hours_end = models.TimeField(null=True, blank=True)
    is_enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("user", "channel")]
