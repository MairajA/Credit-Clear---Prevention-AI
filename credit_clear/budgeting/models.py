from django.conf import settings
from django.db import models


class Budget(models.Model):
    """
    Category-based budget with a spending limit for a given period.
    """

    class Period(models.TextChoices):
        WEEKLY = "weekly", "Weekly"
        BIWEEKLY = "biweekly", "Bi-Weekly"
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        ANNUAL = "annual", "Annual"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="budgets",
    )
    name = models.CharField(max_length=255)
    category = models.CharField(
        max_length=100,
        db_index=True,
        help_text="Transaction category this budget tracks (e.g. 'Food & Drink', 'Shopping')",
    )
    amount_limit = models.DecimalField(max_digits=14, decimal_places=2)
    period = models.CharField(
        max_length=20,
        choices=Period.choices,
        default=Period.MONTHLY,
    )
    is_active = models.BooleanField(default=True, db_index=True)
    alert_at_percent = models.PositiveSmallIntegerField(
        default=80,
        help_text="Trigger alert when spend reaches this percentage of limit",
    )
    rollover_enabled = models.BooleanField(
        default=False,
        help_text="Carry unspent amount to next period",
    )
    icon = models.CharField(max_length=50, blank=True)
    color = models.CharField(max_length=7, blank=True, help_text="Hex color e.g. #FF5733")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["user", "category"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "category", "period"],
                condition=models.Q(is_active=True),
                name="unique_active_budget_per_category_period",
            ),
        ]


class BudgetPeriodSnapshot(models.Model):
    """
    Pre-computed spending snapshot for a budget in a specific period.
    Recalculated on demand or via scheduled task.
    """

    budget = models.ForeignKey(
        Budget,
        on_delete=models.CASCADE,
        related_name="snapshots",
    )
    period_start = models.DateField()
    period_end = models.DateField()
    amount_spent = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    transaction_count = models.PositiveIntegerField(default=0)
    rollover_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        help_text="Unspent amount carried over from previous period",
    )
    alert_triggered = models.BooleanField(default=False)
    evaluated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("budget", "period_start")]
        indexes = [
            models.Index(fields=["budget", "period_start"]),
        ]

    @property
    def effective_limit(self):
        return self.budget.amount_limit + self.rollover_amount

    @property
    def amount_remaining(self):
        return self.effective_limit - self.amount_spent

    @property
    def percent_used(self):
        limit = self.effective_limit
        if limit <= 0:
            return 100
        return round(float(self.amount_spent / limit * 100), 1)
