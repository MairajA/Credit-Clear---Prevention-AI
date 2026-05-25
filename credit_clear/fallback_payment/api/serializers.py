from rest_framework import serializers

from credit_clear.fallback_payment.models import FallbackPayment
from credit_clear.fallback_payment.models import RepaymentSchedule


class RepaymentScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = RepaymentSchedule
        fields = [
            "id",
            "installment_number",
            "due_date",
            "amount_due",
            "amount_paid",
            "status",
            "paid_at",
        ]
        read_only_fields = fields


class FallbackPaymentListSerializer(serializers.ModelSerializer):
    class Meta:
        model = FallbackPayment
        fields = [
            "id",
            "intervention",
            "payment_method",
            "amount",
            "currency",
            "status",
            "total_installments",
            "bnpl_provider",
            "created_at",
        ]
        read_only_fields = fields


class FallbackPaymentSerializer(serializers.ModelSerializer):
    repayment_schedules = RepaymentScheduleSerializer(many=True, read_only=True)

    class Meta:
        model = FallbackPayment
        fields = [
            "id",
            "intervention",
            "payment_method",
            "amount",
            "currency",
            "interest_rate",
            "total_installments",
            "bnpl_provider",
            "bnpl_reference",
            "repayment_start_date",
            "total_repayable",
            "payment_provider_reference",
            "status",
            "created_at",
            "settled_at",
            "repayment_schedules",
        ]
        read_only_fields = [
            "id", "bnpl_reference", "payment_provider_reference",
            "status", "created_at", "settled_at",
        ]


class FallbackPaymentSummarySerializer(serializers.Serializer):
    total_payments = serializers.IntegerField()
    total_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_repayable = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_paid = serializers.DecimalField(max_digits=12, decimal_places=2)
    active_count = serializers.IntegerField()
    upcoming_installments = RepaymentScheduleSerializer(many=True)


class BNPLPreviewRequestSerializer(serializers.Serializer):
    """Preview BNPL installments without creating a FallbackPayment."""

    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=0.01,
        help_text="Total amount to spread across installments (e.g. 487.00)",
    )
    installments = serializers.IntegerField(
        min_value=2,
        max_value=12,
        default=4,
        help_text="Number of installments (2-12). UI default = 4 (Pay-in-4).",
    )
    start_date = serializers.DateField(
        required=False,
        help_text="First installment date — defaults to today",
    )
    interval_days = serializers.IntegerField(
        min_value=7,
        max_value=60,
        default=14,
        help_text="Days between installments. Pay-in-4 uses 14.",
    )


class BNPLPreviewInstallmentSerializer(serializers.Serializer):
    installment_number = serializers.IntegerField()
    due_date = serializers.DateField()
    amount_due = serializers.DecimalField(max_digits=12, decimal_places=2)


class BNPLPreviewResponseSerializer(serializers.Serializer):
    total_covered = serializers.DecimalField(max_digits=12, decimal_places=2)
    service_fee = serializers.DecimalField(max_digits=12, decimal_places=2)
    interest_rate = serializers.DecimalField(max_digits=5, decimal_places=2)
    installments = BNPLPreviewInstallmentSerializer(many=True)
    funding_account_id = serializers.IntegerField(allow_null=True)
    funding_account_name = serializers.CharField(allow_null=True)
    cancellable_before_first_charge = serializers.BooleanField()


class BNPLActivateRequestSerializer(serializers.Serializer):
    """Body for POST /fallback-payments/{intervention_id}/activate-bnpl/."""

    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0.01)
    installments = serializers.IntegerField(min_value=2, max_value=12, default=4)
    start_date = serializers.DateField(required=False)
    interval_days = serializers.IntegerField(min_value=7, max_value=60, default=14)
    funding_account_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="LinkedAccount to deduct installments from (Chase ***4521 etc.)",
    )
    bnpl_provider = serializers.CharField(required=False, default="credit_clear_bnpl")
