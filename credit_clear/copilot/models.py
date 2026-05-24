from django.conf import settings
from django.db import models


class Conversation(models.Model):
    """
    A chat conversation between the user and Clara (AI Co-Pilot).
    Each user has one active conversation at a time.
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="copilot_conversations",
    )
    title = models.CharField(max_length=255, default="Clara")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status"]),
        ]
        ordering = ["-updated_at"]


class Message(models.Model):
    """
    A single message in a copilot conversation.
    Supports text, inline action cards, and structured data attachments.
    """

    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"
        SYSTEM = "system", "System"

    class ContentType(models.TextChoices):
        TEXT = "text", "Text"
        ACTION_CARD = "action_card", "Action Card"
        SCORE_FORECAST = "score_forecast", "Score Forecast"
        OPTIONS_LIST = "options_list", "Options List"
        ALERT_CARD = "alert_card", "Alert Card"

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(max_length=10, choices=Role.choices, db_index=True)
    content_type = models.CharField(
        max_length=20,
        choices=ContentType.choices,
        default=ContentType.TEXT,
    )
    body = models.TextField(help_text="Plain text content of the message")
    structured_data = models.JSONField(
        default=dict,
        blank=True,
        help_text="Structured payload for action cards, forecasts, options, etc.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["conversation", "created_at"]),
        ]
        ordering = ["created_at"]


class QuickReply(models.Model):
    """
    Suggested quick-reply buttons shown below the chat.
    Can be global defaults or contextually generated per conversation.
    """

    text = models.CharField(max_length=255)
    intent = models.CharField(
        max_length=100,
        blank=True,
        help_text="Machine-readable intent (e.g. 'show_bills', 'dispute_status')",
    )
    is_default = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Show as default quick reply for all users",
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order"]
