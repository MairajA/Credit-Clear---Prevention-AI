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
        fields = ["id", "name", "provider_key", "website", "is_active"]
        read_only_fields = fields


class InstitutionSearchSerializer(serializers.Serializer):
    q = serializers.CharField(max_length=100, required=False, help_text="Search query for bank name")


# ---------------------------------------------------------------------------
# Linked Account
# ---------------------------------------------------------------------------

class LinkedAccountSerializer(serializers.ModelSerializer):
    institution_name = serializers.CharField(source="institution.name", read_only=True)

    class Meta:
        model = LinkedAccount
        fields = [
            "id",
            "institution",
            "institution_name",
            "account_type",
            "display_name",
            "masked_number",
            "currency",
            "balance",
            "available_balance",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "institution_name", "balance", "available_balance",
            "status", "created_at", "updated_at",
        ]


class LinkedAccountCreateSerializer(serializers.Serializer):
    """Initiate account linking via Plaid."""

    institution_id = serializers.IntegerField(help_text="ID of the FinancialInstitution to link")


class PlaidLinkTokenSerializer(serializers.Serializer):
    """Response for Plaid Link token generation."""

    link_token = serializers.CharField()
    expiration = serializers.DateTimeField()


class PlaidPublicTokenSerializer(serializers.Serializer):
    """Exchange Plaid public token after Link completes."""

    public_token = serializers.CharField()
    institution_id = serializers.IntegerField()


class ManualAccountSerializer(serializers.Serializer):
    """Manually add a card."""

    institution_id = serializers.IntegerField()
    account_type = serializers.ChoiceField(choices=LinkedAccount.AccountType.choices)
    display_name = serializers.CharField(max_length=255)
    masked_number = serializers.CharField(max_length=8, required=False, allow_blank=True)
    balance = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)


class ManualBillSerializer(serializers.Serializer):
    """Add a bill or loan — Vehicle Loans, Student Loan, etc."""

    class BillCategory(serializers.ChoiceField):
        pass

    category = serializers.ChoiceField(choices=[
        ("vehicle_loan", "Vehicle Loans"),
        ("student_loan", "Student Loan"),
        ("mortgage", "Mortgage"),
        ("phone_utilities", "Phone & Utilities"),
        ("medical", "Medical Bills"),
    ])
    creditor_name = serializers.CharField(max_length=255)
    amount_due = serializers.DecimalField(max_digits=14, decimal_places=2)
    due_date = serializers.DateField()
    is_recurring = serializers.BooleanField(default=True)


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
    account_display_name = serializers.CharField(source="account.display_name", read_only=True)
    account_masked_number = serializers.CharField(source="account.masked_number", read_only=True)

    class Meta:
        model = PaymentDue
        fields = [
            "id",
            "account",
            "account_display_name",
            "account_masked_number",
            "creditor_name",
            "amount_due",
            "minimum_due",
            "due_date",
            "status",
            "auto_pay_enabled",
            "paid_at",
            "created_at",
        ]
        read_only_fields = fields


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


class ScanResultSerializer(serializers.Serializer):
    payments_at_risk = serializers.IntegerField()
    credit_errors_detected = serializers.IntegerField()
    estimated_score_boost_min = serializers.IntegerField()
    estimated_score_boost_max = serializers.IntegerField()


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
