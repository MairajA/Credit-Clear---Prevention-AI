from rest_framework import serializers

from credit_clear.copilot.models import Conversation
from credit_clear.copilot.models import Message
from credit_clear.copilot.models import QuickReply
from credit_clear.copilot.services import AGENT_NAME
from credit_clear.copilot.services import AGENT_ROLE


class MessageSerializer(serializers.ModelSerializer):
    """
    Chat message. `structured_data` shape depends on `content_type`:

        text             → {}  (free-form text only)
        alert_card       → {title, severity, probability, description,
                            actions: [{label, intent, payload}]}
        options_list     → {recommended: int, options: [{number, strategy,
                            title, intent, payload}]}
        action_card      → {plan_id, strategy, actions: [...]}
        score_forecast   → {current, month_1, month_2, day_90, assumptions,
                            factors: [{factor, score_delta, explanation}]}
    """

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
    agent_name = serializers.SerializerMethodField()
    agent_role = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = [
            "id",
            "title",
            "status",
            "agent_name",
            "agent_role",
            "message_count",
            "last_message",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_last_message(self, obj) -> dict | None:
        msg = obj.messages.order_by("-created_at").first()
        if msg:
            return {
                "role": msg.role,
                "body": msg.body[:120],
                "content_type": msg.content_type,
                "created_at": msg.created_at.isoformat(),
            }
        return None

    def get_agent_name(self, _obj) -> str:
        return AGENT_NAME

    def get_agent_role(self, _obj) -> str:
        return AGENT_ROLE


class ConversationDetailSerializer(serializers.ModelSerializer):
    messages = MessageSerializer(many=True, read_only=True)
    agent_name = serializers.SerializerMethodField(
        help_text="Display name of the bot — e.g. 'Clara'",
    )
    agent_role = serializers.SerializerMethodField(
        help_text="Subtitle shown under the bot name — e.g. 'AI Co-pilot'",
    )

    class Meta:
        model = Conversation
        fields = [
            "id",
            "title",
            "status",
            "agent_name",
            "agent_role",
            "messages",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_agent_name(self, _obj) -> str:
        return AGENT_NAME

    def get_agent_role(self, _obj) -> str:
        return AGENT_ROLE


class SendMessageSerializer(serializers.Serializer):
    """
    Body for POST /copilot/conversations/{id}/send/.

    `body` is the typed text. `intent` + `payload` are filled when the user
    clicks a structured button inside a previous assistant message (e.g.
    'Handle for me' on an alert card, or option 1 in the options list).
    """

    body = serializers.CharField(
        max_length=2000,
        allow_blank=True,
        help_text="Free-text user message. Can be empty when only an intent is sent.",
    )
    intent = serializers.CharField(
        max_length=100,
        required=False,
        default="",
        help_text="Machine-readable action (handle_alert / acknowledge_alert / show_options / select_option / show_bills / dispute_status / score_forecast)",
    )
    payload = serializers.JSONField(
        required=False,
        default=dict,
        help_text="Action payload — e.g. {'alert_id': 7} or {'strategy': 'payment_extension'}",
    )

    def validate(self, attrs):
        if not (attrs.get("body") or attrs.get("intent")):
            raise serializers.ValidationError("Either 'body' or 'intent' must be provided.")
        return attrs


class SendMessageResponseSerializer(serializers.Serializer):
    user_message = MessageSerializer()
    assistant_message = MessageSerializer()


class QuickReplySerializer(serializers.ModelSerializer):
    class Meta:
        model = QuickReply
        fields = ["id", "text", "intent"]
        read_only_fields = fields
