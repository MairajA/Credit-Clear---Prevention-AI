from django.conf import settings
from django.db import models


class SavingsGoal(models.Model):
    """
    A user-defined savings target with deadline and progress tracking.
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="savings_goals",
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    target_amount = models.DecimalField(max_digits=14, decimal_places=2)
    current_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    deadline = models.DateField(null=True, blank=True)
    icon = models.CharField(max_length=50, blank=True)
    color = models.CharField(max_length=7, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    linked_account = models.ForeignKey(
        "accounts.LinkedAccount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Bank account where savings are held",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status"]),
        ]

    @property
    def percent_complete(self):
        if self.target_amount <= 0:
            return 100
        return round(float(self.current_amount / self.target_amount * 100), 1)

    @property
    def amount_remaining(self):
        return max(self.target_amount - self.current_amount, 0)


class AutoSaveRule(models.Model):
    """
    Automated savings rule — defines how money flows into a savings goal.
    """

    class RuleType(models.TextChoices):
        ROUND_UP = "round_up", "Round Up"
        FIXED_RECURRING = "fixed_recurring", "Fixed Recurring"
        PERCENTAGE_OF_INCOME = "percentage_of_income", "Percentage of Income"
        SPARE_CHANGE = "spare_change", "Spare Change"

    class Frequency(models.TextChoices):
        PER_TRANSACTION = "per_transaction", "Per Transaction"
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"
        BIWEEKLY = "biweekly", "Bi-Weekly"
        MONTHLY = "monthly", "Monthly"

    goal = models.ForeignKey(
        SavingsGoal,
        on_delete=models.CASCADE,
        related_name="auto_save_rules",
    )
    rule_type = models.CharField(max_length=30, choices=RuleType.choices, db_index=True)
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        help_text="Fixed amount (for FIXED_RECURRING) or round-up multiplier",
    )
    percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        help_text="Percentage (for PERCENTAGE_OF_INCOME)",
    )
    frequency = models.CharField(
        max_length=20,
        choices=Frequency.choices,
        default=Frequency.MONTHLY,
    )
    round_up_to = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=1,
        help_text="Round up to nearest X dollars (for ROUND_UP type)",
    )
    max_per_day = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Safety cap: max auto-save per day",
    )
    is_enabled = models.BooleanField(default=True, db_index=True)
    source_account = models.ForeignKey(
        "accounts.LinkedAccount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Account to pull savings from",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["goal", "is_enabled"]),
        ]


class SavingsTransaction(models.Model):
    """
    Record of each deposit/withdrawal against a savings goal.
    """

    class TransactionType(models.TextChoices):
        DEPOSIT = "deposit", "Deposit"
        WITHDRAWAL = "withdrawal", "Withdrawal"
        AUTO_SAVE = "auto_save", "Auto Save"
        ROUND_UP = "round_up", "Round Up"
        INTEREST = "interest", "Interest"

    goal = models.ForeignKey(
        SavingsGoal,
        on_delete=models.CASCADE,
        related_name="transactions",
    )
    auto_save_rule = models.ForeignKey(
        AutoSaveRule,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    transaction_type = models.CharField(
        max_length=20,
        choices=TransactionType.choices,
        db_index=True,
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    balance_after = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["goal", "created_at"]),
        ]
