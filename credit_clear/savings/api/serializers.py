from rest_framework import serializers

from credit_clear.savings.models import AutoSaveRule
from credit_clear.savings.models import SavingsGoal
from credit_clear.savings.models import SavingsTransaction


class SavingsGoalListSerializer(serializers.ModelSerializer):
    percent_complete = serializers.FloatField(read_only=True)
    amount_remaining = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True,
    )

    class Meta:
        model = SavingsGoal
        fields = [
            "id",
            "name",
            "target_amount",
            "current_amount",
            "deadline",
            "icon",
            "color",
            "status",
            "percent_complete",
            "amount_remaining",
            "created_at",
        ]


class SavingsGoalSerializer(serializers.ModelSerializer):
    percent_complete = serializers.FloatField(read_only=True)
    amount_remaining = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True,
    )

    class Meta:
        model = SavingsGoal
        fields = [
            "id",
            "name",
            "description",
            "target_amount",
            "current_amount",
            "deadline",
            "icon",
            "color",
            "status",
            "linked_account",
            "completed_at",
            "percent_complete",
            "amount_remaining",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "current_amount",
            "completed_at",
            "created_at",
            "updated_at",
        ]


class AutoSaveRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = AutoSaveRule
        fields = [
            "id",
            "goal",
            "rule_type",
            "amount",
            "percentage",
            "frequency",
            "round_up_to",
            "max_per_day",
            "is_enabled",
            "source_account",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class SavingsTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavingsTransaction
        fields = [
            "id",
            "goal",
            "auto_save_rule",
            "transaction_type",
            "amount",
            "balance_after",
            "note",
            "created_at",
        ]
        read_only_fields = ["id", "balance_after", "created_at"]


class SavingsTransactionCreateSerializer(serializers.Serializer):
    transaction_type = serializers.ChoiceField(
        choices=[
            SavingsTransaction.TransactionType.DEPOSIT,
            SavingsTransaction.TransactionType.WITHDRAWAL,
        ],
    )
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0.01)
    note = serializers.CharField(max_length=255, required=False, default="")


class SavingsSummarySerializer(serializers.Serializer):
    total_goals = serializers.IntegerField()
    active_goals = serializers.IntegerField()
    total_saved = serializers.DecimalField(max_digits=14, decimal_places=2)
    total_target = serializers.DecimalField(max_digits=14, decimal_places=2)
    overall_percent = serializers.FloatField()
    auto_save_rules_active = serializers.IntegerField()
