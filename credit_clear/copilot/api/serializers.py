from rest_framework import serializers

from credit_clear.copilot.models import Conversation
from credit_clear.copilot.models import Message
from credit_clear.copilot.models import QuickReply


class MessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Message
        fields = [
            "id",
            "conversation",
            "role",
            "content_type",
            "body",
            "structured_data",
            "created_at",
        ]
        read_only_fields = ["id", "conversation", "role", "created_at"]


class ConversationListSerializer(serializers.ModelSerializer):
    last_message = serializers.SerializerMethodField()
    message_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Conversation
        fields = [
            "id",
            "title",
            "status",
            "message_count",
            "last_message",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_last_message(self, obj):
        msg = obj.messages.order_by("-created_at").first()
        if msg:
            return {
                "role": msg.role,
                "body": msg.body[:120],
                "created_at": msg.created_at.isoformat(),
            }
        return None


class ConversationDetailSerializer(serializers.ModelSerializer):
    messages = MessageSerializer(many=True, read_only=True)

    class Meta:
        model = Conversation
        fields = [
            "id",
            "title",
            "status",
            "messages",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class SendMessageSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=2000)
    intent = serializers.CharField(max_length=100, required=False, default="")


class QuickReplySerializer(serializers.ModelSerializer):
    class Meta:
        model = QuickReply
        fields = ["id", "text", "intent"]
        read_only_fields = fields
