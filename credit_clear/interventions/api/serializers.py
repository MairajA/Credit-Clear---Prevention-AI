from rest_framework import serializers

from credit_clear.interventions.models import Creditor
from credit_clear.interventions.models import CreditorCommunicationLog
from credit_clear.interventions.models import Intervention


class CreditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Creditor
        fields = [
            "id",
            "name",
            "slug",
            "supported_strategies",
            "contact_phone",
            "contact_email",
            "website",
            "supports_auto_negotiation",
            "avg_response_time_hours",
            "success_rate",
        ]
        read_only_fields = fields


class CreditorCommunicationLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditorCommunicationLog
        fields = [
            "id",
            "request_id",
            "endpoint",
            "http_status",
            "request_body",
            "response_body",
            "latency_ms",
            "created_at",
        ]
        read_only_fields = fields


class InterventionSerializer(serializers.ModelSerializer):
    creditor_name = serializers.CharField(
        source="creditor.name", read_only=True, default=None,
    )
    communications = CreditorCommunicationLogSerializer(many=True, read_only=True)

    class Meta:
        model = Intervention
        fields = [
            "id",
            "risk_alert",
            "creditor",
            "creditor_name",
            "strategy",
            "reason",
            "status",
            "creditor_reference",
            "requested_payload",
            "response_payload",
            "executed_at",
            "created_at",
            "communications",
        ]
        read_only_fields = [
            "id", "status", "creditor_reference",
            "response_payload", "executed_at", "created_at", "communications",
        ]


class InterventionListSerializer(serializers.ModelSerializer):
    creditor_name = serializers.CharField(
        source="creditor.name", read_only=True, default=None,
    )

    class Meta:
        model = Intervention
        fields = [
            "id",
            "creditor",
            "creditor_name",
            "strategy",
            "status",
            "executed_at",
            "created_at",
        ]
        read_only_fields = fields
