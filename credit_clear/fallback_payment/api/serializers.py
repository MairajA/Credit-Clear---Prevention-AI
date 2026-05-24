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
