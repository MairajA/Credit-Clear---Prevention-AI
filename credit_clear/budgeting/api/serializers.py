from rest_framework import serializers

from credit_clear.budgeting.models import Budget
from credit_clear.budgeting.models import BudgetPeriodSnapshot


class BudgetSerializer(serializers.ModelSerializer):
    class Meta:
        model = Budget
        fields = [
            "id",
            "name",
            "category",
            "amount_limit",
            "period",
            "is_active",
            "alert_at_percent",
            "rollover_enabled",
            "icon",
            "color",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class BudgetPeriodSnapshotSerializer(serializers.ModelSerializer):
    effective_limit = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True,
    )
    amount_remaining = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True,
    )
    percent_used = serializers.FloatField(read_only=True)

    class Meta:
        model = BudgetPeriodSnapshot
        fields = [
            "id",
            "budget",
            "period_start",
            "period_end",
            "amount_spent",
            "transaction_count",
            "rollover_amount",
            "effective_limit",
            "amount_remaining",
            "percent_used",
            "alert_triggered",
            "evaluated_at",
        ]
        read_only_fields = fields


class BudgetWithSnapshotSerializer(serializers.Serializer):
    budget = BudgetSerializer()
    current_period = BudgetPeriodSnapshotSerializer(allow_null=True)


class BudgetSummarySerializer(serializers.Serializer):
    total_budgets = serializers.IntegerField()
    total_limit = serializers.DecimalField(max_digits=14, decimal_places=2)
    total_spent = serializers.DecimalField(max_digits=14, decimal_places=2)
    total_remaining = serializers.DecimalField(max_digits=14, decimal_places=2)
    over_budget_count = serializers.IntegerField()
    near_limit_count = serializers.IntegerField()


class BudgetEvaluationResultSerializer(serializers.Serializer):
    budget_id = serializers.IntegerField()
    name = serializers.CharField()
    category = serializers.CharField()
    period = serializers.CharField()
    amount_limit = serializers.DecimalField(max_digits=14, decimal_places=2)
    amount_spent = serializers.DecimalField(max_digits=14, decimal_places=2)
    amount_remaining = serializers.DecimalField(max_digits=14, decimal_places=2)
    percent_used = serializers.FloatField()
    transaction_count = serializers.IntegerField()
    alert_triggered = serializers.BooleanField()
    period_start = serializers.CharField()
    period_end = serializers.CharField()
