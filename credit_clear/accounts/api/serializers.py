from rest_framework import serializers

from credit_clear.accounts.models import DetectedSubscription
from credit_clear.accounts.models import FinancialInstitution
from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import NetWorthSnapshot
from credit_clear.accounts.models import PaymentDue
from credit_clear.accounts.models import Transaction


# ---------------------------------------------------------------------------
# Financial Institution
# ---------------------------------------------------------------------------

class FinancialInstitutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinancialInstitution
        fields = [
            "id",
            "name",
            "provider_key",
            "website",
            "logo_url",
            "products",
            "is_popular",
            "is_active",
        ]
        read_only_fields = fields


class InstitutionSearchSerializer(serializers.Serializer):
    q = serializers.CharField(max_length=100, required=False, help_text="Search query for bank name")
    popular = serializers.BooleanField(required=False, help_text="Filter to popular banks only")


# ---------------------------------------------------------------------------
# Linked Account
# ---------------------------------------------------------------------------

class LinkedAccountSerializer(serializers.ModelSerializer):
    institution_name = serializers.CharField(source="institution.name", read_only=True)
    institution_logo = serializers.CharField(source="institution.logo_url", read_only=True)

    class Meta:
        model = LinkedAccount
        fields = [
            "id",
            "institution",
            "institution_name",
            "institution_logo",
            "account_type",
            "display_name",
            "masked_number",
            "currency",
            "balance",
            "available_balance",
            "credit_limit",
            "available_credit",
            "is_primary",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "institution_name", "institution_logo",
            "balance", "available_balance", "credit_limit", "available_credit",
            "status", "created_at", "updated_at",
        ]


class LinkedAccountCreateSerializer(serializers.Serializer):
    """Initiate account linking via Plaid."""

    institution_id = serializers.IntegerField(help_text="ID of the FinancialInstitution to link")


class ConfirmLinkedAccountsSerializer(serializers.Serializer):
    """
    Confirm which discovered bank/loan accounts to monitor — Screen: List of Connected Banks.

    Pass the IDs the user kept selected and optionally mark one as primary. All other
    accounts of the same account_type owned by the user are marked DISCONNECTED.
    """

    account_type = serializers.ChoiceField(
        choices=LinkedAccount.AccountType.choices,
        help_text="Restrict the keep/disconnect sweep to accounts of this type",
    )
    account_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        min_length=1,
        help_text="IDs of accounts the user kept selected",
    )
    primary_account_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Optional — mark this account as the primary one (must be in account_ids)",
    )


class SetPrimarySerializer(serializers.Serializer):
    """Empty body — endpoint is identified by the URL parameter."""


class PlaidLinkTokenSerializer(serializers.Serializer):
    """Response for Plaid Link token generation."""

    link_token = serializers.CharField()
    expiration = serializers.DateTimeField()


class PlaidPublicTokenSerializer(serializers.Serializer):
    """Exchange Plaid public token after Link completes."""

    public_token = serializers.CharField(help_text="Public token returned by Plaid Link in the frontend")
    institution_id = serializers.IntegerField(help_text="ID of the institution the user just linked")


class ConfirmCardsSerializer(serializers.Serializer):
    """Confirm which detected cards to monitor — Screen: Detected Cards."""

    card_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        help_text="IDs of cards to keep monitoring. Others are marked DISCONNECTED.",
    )
    primary_card_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Optional — mark this card as primary",
    )


class ManualAccountSerializer(serializers.Serializer):
    """Manually add a card."""

    institution_id = serializers.IntegerField()
    account_type = serializers.ChoiceField(choices=LinkedAccount.AccountType.choices)
    display_name = serializers.CharField(max_length=255)
    masked_number = serializers.CharField(max_length=8, required=False, allow_blank=True)
    balance = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)


BILL_CATEGORY_CHOICES = [
    ("vehicle_loan", "Vehicle Loans"),
    ("student_loan", "Student Loan"),
    ("mortgage", "Mortgage"),
    ("phone_utilities", "Phone & Utilities"),
    ("medical", "Medical Bills"),
]


class ManualBillSerializer(serializers.Serializer):
    """Add a bill or loan — Vehicle Loans, Student Loan, etc."""

    category = serializers.ChoiceField(choices=BILL_CATEGORY_CHOICES)
    creditor_name = serializers.CharField(max_length=255)
    amount_due = serializers.DecimalField(max_digits=14, decimal_places=2)
    due_date = serializers.DateField()
    is_recurring = serializers.BooleanField(default=True)


class BillCategorySerializer(serializers.Serializer):
    """One entry in the bill-categories picker — Screen: Loans or regular bills."""

    key = serializers.CharField(help_text="e.g. 'vehicle_loan' — value sent back when adding a bill")
    label = serializers.CharField(help_text="Human label, e.g. 'Vehicle Loans'")
    sample_creditors = serializers.ListField(
        child=serializers.CharField(),
        help_text="Sample creditors shown under the label for context",
    )
    icon = serializers.CharField(required=False, help_text="Icon hint for the frontend")


# ---------------------------------------------------------------------------
# Transaction
# ---------------------------------------------------------------------------

class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = [
            "id",
            "account",
            "transaction_type",
            "amount",
            "currency",
            "description",
            "merchant_name",
            "category",
            "status",
            "transaction_date",
            "posted_date",
            "is_recurring",
            "created_at",
        ]
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Payment Due
# ---------------------------------------------------------------------------

class PaymentDueSerializer(serializers.ModelSerializer):
    """
    Payment-due row used on the Activity → Bills list.

    Computed display fields:
      - status_label: "AI in Action" / "Auto Pay" / "On Track" / "Late" / "Paid"
      - account_utilization_percent: balance/credit_limit for card accounts (null otherwise)
      - days_until_due: integer (negative when overdue)

    `active_plan_account_ids` and `active_plan_due_ids` can be passed via
    serializer context to avoid N+1 queries when serializing a list.
    """

    account_display_name = serializers.CharField(source="account.display_name", read_only=True)
    account_masked_number = serializers.CharField(source="account.masked_number", read_only=True)
    account_type = serializers.CharField(source="account.account_type", read_only=True)
    status_label = serializers.SerializerMethodField()
    account_utilization_percent = serializers.SerializerMethodField()
    days_until_due = serializers.SerializerMethodField()

    class Meta:
        model = PaymentDue
        fields = [
            "id",
            "account",
            "account_display_name",
            "account_masked_number",
            "account_type",
            "creditor_name",
            "amount_due",
            "minimum_due",
            "due_date",
            "days_until_due",
            "status",
            "status_label",
            "account_utilization_percent",
            "auto_pay_enabled",
            "paid_at",
            "created_at",
        ]
        read_only_fields = fields

    def get_status_label(self, obj: PaymentDue) -> str:
        if obj.status == PaymentDue.DueStatus.PAID:
            return "Paid"

        active_due_ids = self.context.get("active_plan_due_ids")
        active_account_ids = self.context.get("active_plan_account_ids")
        if active_due_ids is None or active_account_ids is None:
            # No context — compute on the fly. Acceptable for single-instance use.
            from credit_clear.ai_engine.models import RecoveryPlan
            active_qs = RecoveryPlan.objects.filter(
                user=obj.account.user_id,
                status=RecoveryPlan.PlanStatus.ACTIVE,
            )
            active_due_ids = set(active_qs.values_list("target_payment_due_id", flat=True))
            active_account_ids = set(active_qs.values_list("target_account_id", flat=True))

        if obj.pk in active_due_ids or obj.account_id in active_account_ids:
            return "AI in Action"
        if obj.auto_pay_enabled:
            return "Auto Pay"
        if obj.status in (PaymentDue.DueStatus.OVERDUE, PaymentDue.DueStatus.MISSED):
            return "Late"
        return "On Track"

    def get_account_utilization_percent(self, obj: PaymentDue) -> float | None:
        account = obj.account
        if account.account_type != LinkedAccount.AccountType.CARD:
            return None
        limit = account.credit_limit or 0
        if not limit:
            return None
        return round(float(account.balance / limit * 100), 1)

    def get_days_until_due(self, obj: PaymentDue) -> int:
        from django.utils import timezone as _tz
        return (obj.due_date - _tz.now().date()).days


# ---------------------------------------------------------------------------
# Analysis progress + Scan results
# ---------------------------------------------------------------------------

class AnalysisStatusSerializer(serializers.Serializer):
    bank_accounts_linked = serializers.BooleanField()
    credit_cards_synced = serializers.BooleanField()
    payment_due_dates_mapped = serializers.BooleanField()
    transactions_analyzed = serializers.BooleanField()
    risk_score_calculated = serializers.BooleanField()
    recovery_plan_generated = serializers.BooleanField()
    is_complete = serializers.BooleanField()


class PaymentAtRiskItemSerializer(serializers.Serializer):
    """One detail row for the 'Payments at risk' card on the Scanned screen."""

    account_id = serializers.IntegerField()
    account_name = serializers.CharField(help_text="e.g. 'Amex Gold'")
    creditor_name = serializers.CharField()
    amount_due = serializers.DecimalField(max_digits=14, decimal_places=2)
    due_date = serializers.DateField()
    days_until_due = serializers.IntegerField()
    reason = serializers.CharField(help_text="e.g. 'low balance detected'")


class CreditErrorBureauSerializer(serializers.Serializer):
    bureau = serializers.CharField(help_text="Equifax, Experian, or TransUnion")
    error_count = serializers.IntegerField()


class ScanResultSerializer(serializers.Serializer):
    """Response shape for GET /scan-results/ — Screen: 'You're protected'."""

    payments_at_risk = serializers.IntegerField(help_text="Count of payments at risk in next 3 days")
    payments_at_risk_items = PaymentAtRiskItemSerializer(many=True)
    credit_errors_detected = serializers.IntegerField()
    credit_errors_bureaus = CreditErrorBureauSerializer(many=True)
    estimated_score_boost_min = serializers.IntegerField()
    estimated_score_boost_max = serializers.IntegerField()
    score_boost_factors = serializers.ListField(
        child=serializers.CharField(),
        help_text="e.g. ['disputes', 'utilization', 'payment history']",
    )


# ---------------------------------------------------------------------------
# Spending Analytics
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Subscriptions
# ---------------------------------------------------------------------------

class DetectedSubscriptionListSerializer(serializers.ModelSerializer):
    account_display_name = serializers.CharField(
        source="account.display_name", read_only=True, default=None,
    )

    class Meta:
        model = DetectedSubscription
        fields = [
            "id",
            "merchant_name",
            "category",
            "amount",
            "currency",
            "frequency",
            "status",
            "next_charge_date",
            "last_charge_date",
            "annual_cost",
            "confidence_score",
            "account",
            "account_display_name",
            "logo_url",
        ]
        read_only_fields = fields


class DetectedSubscriptionSerializer(serializers.ModelSerializer):
    account_display_name = serializers.CharField(
        source="account.display_name", read_only=True, default=None,
    )

    class Meta:
        model = DetectedSubscription
        fields = [
            "id",
            "merchant_name",
            "normalized_name",
            "category",
            "amount",
            "currency",
            "frequency",
            "status",
            "next_charge_date",
            "last_charge_date",
            "first_detected_date",
            "charge_count",
            "annual_cost",
            "confidence_score",
            "is_manual",
            "account",
            "account_display_name",
            "logo_url",
            "notes",
            "cancelled_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "normalized_name", "first_detected_date",
            "charge_count", "annual_cost", "confidence_score",
            "cancelled_at", "created_at", "updated_at",
        ]


class ManualSubscriptionSerializer(serializers.Serializer):
    merchant_name = serializers.CharField(max_length=255)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    frequency = serializers.ChoiceField(choices=DetectedSubscription.Frequency.choices)
    category = serializers.CharField(max_length=100, required=False, default="")
    next_charge_date = serializers.DateField(required=False, allow_null=True)
    account = serializers.IntegerField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, default="", allow_blank=True)


class SubscriptionSummarySerializer(serializers.Serializer):
    total_active = serializers.IntegerField()
    total_detected = serializers.IntegerField()
    monthly_cost = serializers.DecimalField(max_digits=14, decimal_places=2)
    annual_cost = serializers.DecimalField(max_digits=14, decimal_places=2)
    recently_detected = DetectedSubscriptionListSerializer(many=True)


class SubscriptionDetectionResultSerializer(serializers.Serializer):
    created = serializers.IntegerField()
    updated = serializers.IntegerField()
    skipped = serializers.IntegerField()


# ---------------------------------------------------------------------------
# Spending Analytics
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Net Worth
# ---------------------------------------------------------------------------

class NetWorthSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = NetWorthSnapshot
        fields = [
            "id",
            "snapshot_date",
            "total_assets",
            "total_liabilities",
            "net_worth",
            "breakdown",
            "created_at",
        ]
        read_only_fields = fields


class NetWorthSummarySerializer(serializers.Serializer):
    current_net_worth = serializers.DecimalField(max_digits=14, decimal_places=2)
    total_assets = serializers.DecimalField(max_digits=14, decimal_places=2)
    total_liabilities = serializers.DecimalField(max_digits=14, decimal_places=2)
    change_30d = serializers.DecimalField(max_digits=14, decimal_places=2)
    change_percent_30d = serializers.FloatField()
    breakdown = serializers.DictField()


class SpendingByCategorySerializer(serializers.Serializer):
    category = serializers.CharField()
    total_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    transaction_count = serializers.IntegerField()
    percentage = serializers.DecimalField(max_digits=5, decimal_places=2)


class SpendingTrendSerializer(serializers.Serializer):
    period = serializers.CharField()  # "2026-01", "2026-02", etc.
    total_spent = serializers.DecimalField(max_digits=14, decimal_places=2)
    total_income = serializers.DecimalField(max_digits=14, decimal_places=2)
    net = serializers.DecimalField(max_digits=14, decimal_places=2)
    transaction_count = serializers.IntegerField()


class MerchantSpendingSerializer(serializers.Serializer):
    merchant_name = serializers.CharField()
    total_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    transaction_count = serializers.IntegerField()
    last_transaction_date = serializers.DateField()
    is_recurring = serializers.BooleanField()


class SpendingInsightsSerializer(serializers.Serializer):
    total_spent_this_month = serializers.DecimalField(max_digits=14, decimal_places=2)
    total_spent_last_month = serializers.DecimalField(max_digits=14, decimal_places=2)
    month_over_month_change = serializers.DecimalField(max_digits=7, decimal_places=2)
    top_category = serializers.CharField(allow_null=True)
    top_merchant = serializers.CharField(allow_null=True)
    recurring_spend = serializers.DecimalField(max_digits=14, decimal_places=2)
    categories = SpendingByCategorySerializer(many=True)
