from django.conf import settings
from django.db import models

from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import PaymentDue
from credit_clear.risk_monitoring.models import RiskAlert


class CreditReportPull(models.Model):
    class Bureau(models.TextChoices):
        EXPERIAN = "experian", "Experian"
        EQUIFAX = "equifax", "Equifax"
        TRANSUNION = "transunion", "TransUnion"

    class PullStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="credit_report_pulls")
    bureau = models.CharField(max_length=20, choices=Bureau.choices, db_index=True)
    status = models.CharField(max_length=20, choices=PullStatus.choices, default=PullStatus.PENDING, db_index=True)
    raw_report = models.JSONField(default=dict, blank=True)
    score_at_pull = models.PositiveSmallIntegerField(null=True, blank=True)
    total_accounts = models.PositiveIntegerField(default=0)
    total_debt = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    open_collections = models.PositiveIntegerField(default=0)
    derogatory_marks = models.PositiveIntegerField(default=0)
    hard_inquiries = models.PositiveIntegerField(default=0)
    credit_utilization = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    oldest_account_date = models.DateField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    pulled_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["user", "bureau", "pulled_at"])]


class CreditAnalysis(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="credit_analyses")
    report_pull = models.ForeignKey(CreditReportPull, on_delete=models.SET_NULL, null=True, blank=True, related_name="analyses")
    bureau_source = models.CharField(max_length=50)
    credit_score = models.PositiveSmallIntegerField(null=True, blank=True)
    risk_summary = models.TextField(blank=True)
    detected_errors = models.JSONField(default=list, blank=True)
    improvement_opportunities = models.JSONField(default=list, blank=True)
    estimated_score_gain = models.PositiveSmallIntegerField(default=0)
    model_version = models.CharField(max_length=50, db_index=True)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["user", "generated_at"])]


class RecoveryPlan(models.Model):
    class PlanStatus(models.TextChoices):
        GENERATING = "generating", "Generating"
        DRAFT = "draft", "Draft"
        PENDING_AUTH = "pending_auth", "Pending Authorization"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        ARCHIVED = "archived", "Archived"

    class Strategy(models.TextChoices):
        """Top-level strategy a generated plan follows. Drives which step template runs."""
        PAYMENT_EXTENSION = "payment_extension", "Payment Extension"
        DUE_DATE_CHANGE = "due_date_change", "Due Date Change"
        INSTALLMENT = "installment", "Installment Conversion"
        SETTLEMENT = "settlement", "Settlement"
        DISPUTE = "dispute", "Bureau Dispute"
        FULL_RECOVERY = "full_recovery", "90-Day Full Recovery"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recovery_plans")
    analysis = models.ForeignKey(CreditAnalysis, on_delete=models.SET_NULL, null=True, blank=True)
    duration_days = models.PositiveIntegerField(default=90)
    status = models.CharField(max_length=20, choices=PlanStatus.choices, default=PlanStatus.GENERATING, db_index=True)
    strategy = models.CharField(
        max_length=30,
        choices=Strategy.choices,
        default=Strategy.FULL_RECOVERY,
        db_index=True,
        help_text="Drives the step template used to populate plan steps",
    )
    plan_data = models.JSONField(default=dict, blank=True)
    risk_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Missed-payment probability computed from the latest RiskScoreSnapshot",
    )
    recommendations = models.JSONField(
        default=list,
        blank=True,
        help_text="Structured list of recommendation dicts with title, description, priority",
    )

    # The trigger that generated this plan. Populated when a plan is created from
    # a risk alert (Home screen 'Handle for me') or a specific payment.
    triggering_alert = models.ForeignKey(
        RiskAlert,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recovery_plans",
    )
    target_account = models.ForeignKey(
        LinkedAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recovery_plans",
        help_text="Account this plan is protecting (Amex Gold **3041 etc.)",
    )
    target_payment_due = models.ForeignKey(
        PaymentDue,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recovery_plans",
        help_text="Specific payment this plan is intervening on, if any",
    )

    # Headline metadata for the 'Authorize AI Plan' screen.
    ai_action_label = models.CharField(
        max_length=120,
        blank=True,
        help_text="Short summary of the AI action — e.g. 'Request extension / Grace'",
    )
    estimated_score_impact = models.SmallIntegerField(
        default=0,
        help_text="Projected credit score change if plan succeeds (e.g. +24)",
    )
    estimated_timeline_minutes = models.PositiveSmallIntegerField(
        default=0,
        help_text="Expected time to first creditor response (e.g. 15)",
    )

    authorized = models.BooleanField(
        default=False,
        help_text="Whether user has authorized AI to act on their behalf",
    )
    authorized_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    declined_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Set when the user picks 'I'll handle it myself' instead of confirming the plan",
    )
    generated_by_model = models.CharField(max_length=50)
    progress_percent = models.PositiveSmallIntegerField(
        default=0,
        help_text="Generation progress 0-100 for polling",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class InterventionPlanStep(models.Model):
    """
    Ordered step within a RecoveryPlan — drives the 'HOW WE'LL PROTECT YOU'
    section of the AI Intervention Plan screen. Each step has a tag rendered
    as a colored chip in the UI (AI Automated / Auto Resolved / BNPL Backup).
    """

    class ActionTag(models.TextChoices):
        AI_AUTOMATED = "ai_automated", "AI Automated"
        AUTO_RESOLVED = "auto_resolved", "Auto Resolved"
        BNPL_BACKUP = "bnpl_backup", "BNPL Backup"
        MANUAL = "manual", "Manual"
        INFO = "info", "Info Only"

    class StepStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    plan = models.ForeignKey(RecoveryPlan, on_delete=models.CASCADE, related_name="steps")
    order = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=255)
    description = models.TextField()
    action_tag = models.CharField(
        max_length=20,
        choices=ActionTag.choices,
        default=ActionTag.INFO,
    )
    status = models.CharField(
        max_length=20,
        choices=StepStatus.choices,
        default=StepStatus.PENDING,
        db_index=True,
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    result_message = models.TextField(blank=True)

    class Meta:
        ordering = ["order"]
        unique_together = [("plan", "order")]
