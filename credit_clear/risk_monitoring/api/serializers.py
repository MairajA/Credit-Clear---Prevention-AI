from rest_framework import serializers

from credit_clear.risk_monitoring.models import CreditScore
from credit_clear.risk_monitoring.models import RiskAlert
from credit_clear.risk_monitoring.models import RiskScoreSnapshot


class CreditScoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditScore
        fields = [
            "id",
            "score",
            "source",
            "rating",
            "score_change",
            "factors",
            "fetched_at",
        ]
        read_only_fields = fields


class CreditScoreCreateSerializer(serializers.Serializer):
    score = serializers.IntegerField(min_value=300, max_value=850)
    source = serializers.ChoiceField(choices=CreditScore.Source.choices)
    factors = serializers.ListField(
        child=serializers.CharField(max_length=255),
        required=False,
        default=list,
    )


class CreditScoreSummarySerializer(serializers.Serializer):
    latest_score = serializers.IntegerField(allow_null=True)
    rating = serializers.CharField(allow_null=True)
    source = serializers.CharField(allow_null=True)
    change_30d = serializers.IntegerField()
    trend = serializers.CharField()  # improving | stable | declining
    history = CreditScoreSerializer(many=True)


class RiskScoreSnapshotSerializer(serializers.ModelSerializer):
    account_display_name = serializers.CharField(
        source="account.display_name", read_only=True, default=None,
    )

    class Meta:
        model = RiskScoreSnapshot
        fields = [
            "id",
            "account",
            "account_display_name",
            "missed_payment_probability",
            "threshold",
            "score_factors",
            "evaluated_at",
        ]
        read_only_fields = fields


class RiskAlertSerializer(serializers.ModelSerializer):
    risk_score_id = serializers.IntegerField(source="risk_score.id", read_only=True)
    missed_payment_probability = serializers.DecimalField(
        source="risk_score.missed_payment_probability",
        max_digits=5, decimal_places=2, read_only=True,
    )

    class Meta:
        model = RiskAlert
        fields = [
            "id",
            "risk_score_id",
            "missed_payment_probability",
            "title",
            "message",
            "status",
            "triggered_at",
            "resolved_at",
        ]
        read_only_fields = fields


class RiskDashboardSerializer(serializers.Serializer):
    current_score = serializers.DecimalField(max_digits=5, decimal_places=2, allow_null=True)
    score_trend = serializers.CharField()  # "improving" | "stable" | "declining"
    open_alerts_count = serializers.IntegerField()
    resolved_alerts_count = serializers.IntegerField()
    highest_risk_account = serializers.DictField(allow_null=True)
    last_evaluated_at = serializers.DateTimeField(allow_null=True)
