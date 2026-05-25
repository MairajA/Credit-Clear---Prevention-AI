from django.conf import settings
from django.db import models
from django.db.models import Q


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class FinancialInstitution(TimeStampedModel):
    name = models.CharField(max_length=255)
    provider_key = models.CharField(max_length=100, unique=True)
    website = models.URLField(blank=True)
    logo_url = models.URLField(blank=True)
    products = models.JSONField(
        default=list,
        blank=True,
        help_text='e.g. ["Checking", "Savings", "Credit"] — shown under the name in the bank picker',
    )
    is_popular = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Surfaced in the POPULAR BANKS section of the bank picker",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_popular", "name"]


class LinkedAccount(TimeStampedModel):
    class AccountType(models.TextChoices):
        BANK = "bank", "Bank"
        CARD = "card", "Card"
        LOAN = "loan", "Loan"
        BILLER = "biller", "Biller"
        INVESTMENT = "investment", "Investment"

    class LinkStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        FAILED = "failed", "Failed"
        DISCONNECTED = "disconnected", "Disconnected"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="linked_accounts",
    )
    institution = models.ForeignKey(
        FinancialInstitution,
        on_delete=models.PROTECT,
        related_name="accounts",
    )
    account_type = models.CharField(max_length=20, choices=AccountType.choices)
    external_account_id = models.CharField(max_length=255, db_index=True)
    display_name = models.CharField(max_length=255)
    masked_number = models.CharField(max_length=8, blank=True)
    currency = models.CharField(max_length=8, default="USD")
    balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    available_balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    credit_limit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        help_text="Card-specific — total credit line (0 for non-card accounts)",
    )
    available_credit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        help_text="Card-specific — available credit (credit_limit - current_balance)",
    )
    is_primary = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Marks the user's primary bank/card — shown with a badge in the UI",
    )
    status = models.CharField(max_length=20, choices=LinkStatus.choices, default=LinkStatus.PENDING, db_index=True)
    oauth_access_expires_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = [("user", "external_account_id")]
        indexes = [
            models.Index(fields=["user", "account_type"]),
            models.Index(fields=["status", "updated_at"]),
            models.Index(fields=["user", "is_primary"]),
        ]


class Transaction(TimeStampedModel):
    class TransactionType(models.TextChoices):
        DEBIT = "debit", "Debit"
        CREDIT = "credit", "Credit"
        PAYMENT = "payment", "Payment"
        FEE = "fee", "Fee"
        INTEREST = "interest", "Interest"
        TRANSFER = "transfer", "Transfer"

    class TransactionStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        POSTED = "posted", "Posted"
        CANCELLED = "cancelled", "Cancelled"

    account = models.ForeignKey(LinkedAccount, on_delete=models.CASCADE, related_name="transactions")
    external_transaction_id = models.CharField(max_length=255, db_index=True)
    transaction_type = models.CharField(max_length=20, choices=TransactionType.choices, db_index=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=8, default="USD")
    description = models.CharField(max_length=500, blank=True)
    merchant_name = models.CharField(max_length=255, blank=True)
    category = models.CharField(max_length=100, blank=True, db_index=True)
    status = models.CharField(max_length=20, choices=TransactionStatus.choices, default=TransactionStatus.POSTED, db_index=True)
    transaction_date = models.DateField(db_index=True)
    posted_date = models.DateField(null=True, blank=True)
    is_recurring = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = [("account", "external_transaction_id")]
        indexes = [
            models.Index(fields=["account", "transaction_date"]),
            models.Index(fields=["account", "transaction_type", "transaction_date"]),
        ]


class DetectedSubscription(TimeStampedModel):
    """
    A recurring charge auto-detected from transaction patterns or manually added.
    Tracks subscription lifecycle: detected -> active -> cancelled.
    """

    class Status(models.TextChoices):
        DETECTED = "detected", "Detected"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    class Frequency(models.TextChoices):
        WEEKLY = "weekly", "Weekly"
        BIWEEKLY = "biweekly", "Bi-Weekly"
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        SEMI_ANNUAL = "semi_annual", "Semi-Annual"
        ANNUAL = "annual", "Annual"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    account = models.ForeignKey(
        LinkedAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subscriptions",
    )
    merchant_name = models.CharField(max_length=255, db_index=True)
    normalized_name = models.CharField(
        max_length=255,
        blank=True,
        db_index=True,
        help_text="Cleaned merchant name for dedup (e.g. 'NETFLIX' from 'NETFLIX.COM*12345')",
    )
    category = models.CharField(max_length=100, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=8, default="USD")
    frequency = models.CharField(max_length=20, choices=Frequency.choices, default=Frequency.MONTHLY)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DETECTED, db_index=True)
    next_charge_date = models.DateField(null=True, blank=True)
    last_charge_date = models.DateField(null=True, blank=True)
    first_detected_date = models.DateField(null=True, blank=True)
    charge_count = models.PositiveIntegerField(
        default=0,
        help_text="Number of matching transactions found",
    )
    annual_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        help_text="Projected annual cost based on frequency and amount",
    )
    confidence_score = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=0,
        help_text="Detection confidence 0.00-1.00",
    )
    is_manual = models.BooleanField(default=False)
    logo_url = models.URLField(blank=True)
    notes = models.TextField(blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["user", "merchant_name"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "normalized_name"],
                condition=Q(status__in=["detected", "active", "paused"]),
                name="unique_active_subscription_per_merchant",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.normalized_name and self.merchant_name:
            self.normalized_name = self.merchant_name.upper().split("*")[0].strip()
        # Calculate annual cost from frequency
        multiplier = {
            self.Frequency.WEEKLY: 52,
            self.Frequency.BIWEEKLY: 26,
            self.Frequency.MONTHLY: 12,
            self.Frequency.QUARTERLY: 4,
            self.Frequency.SEMI_ANNUAL: 2,
            self.Frequency.ANNUAL: 1,
        }
        self.annual_cost = self.amount * multiplier.get(self.frequency, 12)
        super().save(*args, **kwargs)


class NetWorthSnapshot(models.Model):
    """
    Point-in-time snapshot of a user's net worth (assets minus liabilities).
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="net_worth_snapshots",
    )
    snapshot_date = models.DateField(db_index=True)
    total_assets = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_liabilities = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    net_worth = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    breakdown = models.JSONField(
        default=dict,
        blank=True,
        help_text="Per-account breakdown: {account_id: {name, type, balance}}",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "snapshot_date")]
        indexes = [
            models.Index(fields=["user", "snapshot_date"]),
        ]
        ordering = ["-snapshot_date"]


class PaymentDue(TimeStampedModel):
    class DueStatus(models.TextChoices):
        UPCOMING = "upcoming", "Upcoming"
        PAID = "paid", "Paid"
        OVERDUE = "overdue", "Overdue"
        MISSED = "missed", "Missed"

    account = models.ForeignKey(LinkedAccount, on_delete=models.CASCADE, related_name="payment_dues")
    creditor_name = models.CharField(max_length=255)
    amount_due = models.DecimalField(max_digits=14, decimal_places=2)
    minimum_due = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    due_date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=DueStatus.choices, default=DueStatus.UPCOMING, db_index=True)
    auto_pay_enabled = models.BooleanField(default=False)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["account", "due_date"]),
            models.Index(fields=["status", "due_date"]),
        ]
