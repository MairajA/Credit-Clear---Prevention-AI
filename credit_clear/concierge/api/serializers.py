from rest_framework import serializers

from credit_clear.concierge.models import ConciergeTicket
from credit_clear.concierge.models import TicketMessage


class TicketMessageSerializer(serializers.ModelSerializer):
    sender_email = serializers.EmailField(source="sender.email", read_only=True, default=None)

    class Meta:
        model = TicketMessage
        fields = [
            "id",
            "ticket",
            "sender",
            "sender_email",
            "sender_type",
            "body",
            "attachment_url",
            "is_internal",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "ticket",
            "sender",
            "sender_type",
            "is_internal",
            "created_at",
        ]


class ConciergeTicketListSerializer(serializers.ModelSerializer):
    message_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = ConciergeTicket
        fields = [
            "id",
            "category",
            "priority",
            "status",
            "subject",
            "provider_name",
            "estimated_savings",
            "actual_savings",
            "message_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ConciergeTicketSerializer(serializers.ModelSerializer):
    messages = TicketMessageSerializer(many=True, read_only=True)
    assigned_agent_email = serializers.EmailField(
        source="assigned_agent.email", read_only=True, default=None,
    )

    class Meta:
        model = ConciergeTicket
        fields = [
            "id",
            "category",
            "priority",
            "status",
            "subject",
            "description",
            "provider_name",
            "account_identifier",
            "estimated_savings",
            "actual_savings",
            "resolution_note",
            "assigned_agent",
            "assigned_agent_email",
            "resolved_at",
            "created_at",
            "updated_at",
            "messages",
        ]
        read_only_fields = [
            "id",
            "status",
            "assigned_agent",
            "actual_savings",
            "resolution_note",
            "resolved_at",
            "created_at",
            "updated_at",
        ]


class ConciergeTicketCreateSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=ConciergeTicket.Category.choices)
    priority = serializers.ChoiceField(
        choices=ConciergeTicket.Priority.choices,
        default=ConciergeTicket.Priority.NORMAL,
    )
    subject = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, default="")
    provider_name = serializers.CharField(max_length=255, required=False, default="")
    account_identifier = serializers.CharField(max_length=255, required=False, default="")
    estimated_savings = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, allow_null=True,
    )


class TicketMessageCreateSerializer(serializers.Serializer):
    body = serializers.CharField()
    attachment_url = serializers.URLField(required=False, default="")
