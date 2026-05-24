from rest_framework import serializers

from credit_clear.analytics.models import EventLog
from credit_clear.analytics.models import ModelPerformanceMetric


class EventLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventLog
        fields = [
            "id",
            "event_name",
            "event_source",
            "metadata",
            "occurred_at",
        ]
        read_only_fields = ["id", "occurred_at"]


class EventLogCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventLog
        fields = ["event_name", "event_source", "metadata"]


class ModelPerformanceMetricSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelPerformanceMetric
        fields = [
            "id",
            "metric_name",
            "model_version",
            "metric_value",
            "evaluated_at",
            "context",
        ]
        read_only_fields = fields


class EventSummarySerializer(serializers.Serializer):
    event_name = serializers.CharField()
    count = serializers.IntegerField()
    last_occurred_at = serializers.DateTimeField()
