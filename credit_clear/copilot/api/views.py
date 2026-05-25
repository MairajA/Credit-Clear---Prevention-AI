from __future__ import annotations

import logging

from django.db.models import Count
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import OpenApiResponse
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.copilot.models import Conversation
from credit_clear.copilot.models import Message
from credit_clear.copilot.models import QuickReply
from credit_clear.copilot.services import handle_user_message
from credit_clear.copilot.services import opening_greeting
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import ConversationDetailSerializer
from .serializers import ConversationListSerializer
from .serializers import MessageSerializer
from .serializers import QuickReplySerializer
from .serializers import SendMessageResponseSerializer
from .serializers import SendMessageSerializer

logger = logging.getLogger(__name__)


@method_decorator(csrf_exempt, name="dispatch")
class ConversationListView(APIView):
    @extend_schema(
        tags=["Copilot — Conversations"],
        summary="List conversations",
        parameters=[OpenApiParameter(name="status", required=False, type=str)],
        responses={200: ConversationListSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            Conversation.objects
            .filter(user=user)
            .annotate(message_count=Count("messages"))
            .order_by("-updated_at")
        )
        status = request.query_params.get("status")
        if status:
            qs = qs.filter(status=status)

        return success(ConversationListSerializer(qs[:20], many=True).data)

    @extend_schema(
        tags=["Copilot — Conversations"],
        summary="Start a new conversation (greets the user with today's attention items)",
        request=None,
        responses={201: ConversationDetailSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        conversation = Conversation.objects.create(user=user)
        Message.objects.create(
            conversation=conversation,
            role=Message.Role.ASSISTANT,
            content_type=Message.ContentType.TEXT,
            body=opening_greeting(user),
        )
        return created(ConversationDetailSerializer(conversation).data)


class ConversationDetailView(APIView):
    @extend_schema(
        tags=["Copilot — Conversations"],
        summary="Get a conversation with all messages",
        responses={200: ConversationDetailSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            conversation = (
                Conversation.objects
                .prefetch_related("messages")
                .get(pk=pk, user=user)
            )
        except Conversation.DoesNotExist:
            return not_found("Conversation not found.")
        return success(ConversationDetailSerializer(conversation).data)


class ActiveConversationView(APIView):
    """
    Single endpoint the frontend uses to open the AI Co-Pilot screen.
    Creates a new conversation with today's greeting if none is open.
    """

    @extend_schema(
        tags=["Copilot — Conversations"],
        summary="Get / create the active conversation",
        responses={200: ConversationDetailSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        conversation = (
            Conversation.objects
            .filter(user=user, status=Conversation.Status.ACTIVE)
            .prefetch_related("messages")
            .first()
        )

        if not conversation:
            conversation = Conversation.objects.create(user=user)
            Message.objects.create(
                conversation=conversation,
                role=Message.Role.ASSISTANT,
                content_type=Message.ContentType.TEXT,
                body=opening_greeting(user),
            )

        return success(ConversationDetailSerializer(conversation).data)


@method_decorator(csrf_exempt, name="dispatch")
class SendMessageView(APIView):
    """
    Send a typed message OR a structured action (intent + payload from a
    chat button). Returns the user message + the assistant's response.
    """

    @extend_schema(
        tags=["Copilot — Messages"],
        summary="Send a message and receive Clara's response",
        request=SendMessageSerializer,
        responses={201: SendMessageResponseSerializer},
    )
    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            conversation = Conversation.objects.get(
                pk=pk, user=user, status=Conversation.Status.ACTIVE,
            )
        except Conversation.DoesNotExist:
            return not_found("Conversation not found.")

        serializer = SendMessageSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        body = serializer.validated_data.get("body", "")
        intent = serializer.validated_data.get("intent", "")
        payload = serializer.validated_data.get("payload", {}) or {}

        # Display body for the user bubble — for structured-button intents
        # without typed text, synthesize a readable summary so the chat log
        # remains meaningful.
        user_body = body or _synth_user_body(intent, payload)

        user_msg = Message.objects.create(
            conversation=conversation,
            role=Message.Role.USER,
            content_type=Message.ContentType.TEXT,
            body=user_body,
        )

        assistant_msg = handle_user_message(
            conversation=conversation,
            user_body=user_body,
            intent=intent,
            payload=payload,
            user=user,
        )
        conversation.save(update_fields=["updated_at"])

        return created(SendMessageResponseSerializer({
            "user_message": MessageSerializer(user_msg).data,
            "assistant_message": MessageSerializer(assistant_msg).data,
        }).data)


def _synth_user_body(intent: str, payload: dict) -> str:
    if intent == "handle_alert":
        return "Yes, handle it for me."
    if intent == "acknowledge_alert":
        return "I'll handle it myself."
    if intent == "select_option":
        strategy = payload.get("strategy")
        if strategy:
            return f"Go with option: {strategy.replace('_', ' ')}"
        return "Go with the recommended option."
    if intent == "show_options":
        return "Yes, what are my options?"
    if intent == "score_forecast":
        return "What will my score be in 90 days if everything goes well?"
    if intent == "show_bills":
        return "Show me my bills this week."
    if intent == "dispute_status":
        return "How are my disputes going?"
    return ""


class MessageHistoryView(APIView):
    @extend_schema(
        tags=["Copilot — Messages"],
        summary="Paginated message history",
        parameters=[
            OpenApiParameter(name="before", required=False, type=int, description="Message ID cursor"),
            OpenApiParameter(name="limit", required=False, type=int, description="Default 50, max 100"),
        ],
        responses={200: MessageSerializer(many=True)},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            Conversation.objects.get(pk=pk, user=user)
        except Conversation.DoesNotExist:
            return not_found("Conversation not found.")

        limit = min(int(request.query_params.get("limit", 50)), 100)
        qs = Message.objects.filter(conversation_id=pk).order_by("-created_at")
        before = request.query_params.get("before")
        if before:
            qs = qs.filter(pk__lt=int(before))
        messages = list(qs[:limit])
        messages.reverse()
        return success(MessageSerializer(messages, many=True).data)


class QuickReplyListView(APIView):
    """
    Returns the chips shown below the chat input.

    Falls back to a deterministic set of contextual suggestions when no
    DB-managed `QuickReply` defaults exist. Suggestions are derived from
    real user state (overdue counts, score availability).
    """

    @extend_schema(
        tags=["Copilot — Quick Replies"],
        summary="Contextual quick-reply suggestions",
        responses={200: QuickReplySerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        defaults = QuickReply.objects.filter(is_default=True)
        if defaults.exists():
            return success(QuickReplySerializer(defaults, many=True).data)

        from credit_clear.accounts.models import PaymentDue
        from credit_clear.risk_monitoring.models import CreditScore

        suggestions = [
            {"id": 0, "text": "Show my bills this week", "intent": "show_bills"},
            {"id": 0, "text": "How are my disputes going?", "intent": "dispute_status"},
        ]

        overdue_count = PaymentDue.objects.filter(
            account__user=user,
            status__in=[PaymentDue.DueStatus.OVERDUE, PaymentDue.DueStatus.MISSED],
        ).count()
        if overdue_count > 0:
            suggestions.insert(0, {
                "id": 0,
                "text": f"I have {overdue_count} overdue bill{'s' if overdue_count > 1 else ''}",
                "intent": "overdue_bills",
            })

        if CreditScore.objects.filter(user=user).exists():
            suggestions.append({
                "id": 0,
                "text": "What will my score be in 90 days?",
                "intent": "score_forecast",
            })

        return success(suggestions)


@method_decorator(csrf_exempt, name="dispatch")
class ConversationArchiveView(APIView):
    @extend_schema(
        tags=["Copilot — Conversations"],
        summary="Archive a conversation",
        request=None,
        responses={200: OpenApiResponse(description="detail: 'Conversation archived.'")},
    )
    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            conversation = Conversation.objects.get(pk=pk, user=user)
        except Conversation.DoesNotExist:
            return not_found("Conversation not found.")

        conversation.status = Conversation.Status.ARCHIVED
        conversation.save(update_fields=["status", "updated_at"])
        return success({"detail": "Conversation archived."})
