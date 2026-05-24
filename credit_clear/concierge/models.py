from django.conf import settings
from django.db import models


class ConciergeTicket(models.Model):
    """
    Human concierge ticket — user requests help from a human agent
    for tasks like bill negotiation, cancellations, or credit disputes.
    """

    class Category(models.TextChoices):
        BILL_NEGOTIATION = "bill_negotiation", "Bill Negotiation"
        CANCELLATION = "cancellation", "Cancellation"
        CREDIT_DISPUTE = "credit_dispute", "Credit Dispute"
        DEBT_SETTLEMENT = "debt_settlement", "Debt Settlement"
        ACCOUNT_ISSUE = "account_issue", "Account Issue"
        GENERAL = "general", "General"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ASSIGNED = "assigned", "Assigned"
        IN_PROGRESS = "in_progress", "In Progress"
        WAITING_ON_USER = "waiting_on_user", "Waiting on User"
        WAITING_ON_PROVIDER = "waiting_on_provider", "Waiting on Provider"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="concierge_tickets",
    )
    assigned_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tickets",
    )
    category = models.CharField(
        max_length=30,
        choices=Category.choices,
        default=Category.GENERAL,
        db_index=True,
    )
    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.NORMAL,
        db_index=True,
    )
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    subject = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    provider_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Name of the company/provider the ticket relates to",
    )
    account_identifier = models.CharField(
        max_length=255,
        blank=True,
        help_text="Account or reference number for the provider",
    )
    estimated_savings = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    actual_savings = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    resolution_note = models.TextField(blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["assigned_agent", "status"]),
            models.Index(fields=["status", "priority"]),
        ]
        ordering = ["-created_at"]


class TicketMessage(models.Model):
    """
    Message thread on a concierge ticket (user or agent messages).
    """

    class SenderType(models.TextChoices):
        USER = "user", "User"
        AGENT = "agent", "Agent"
        SYSTEM = "system", "System"

    ticket = models.ForeignKey(
        ConciergeTicket,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    sender_type = models.CharField(
        max_length=10,
        choices=SenderType.choices,
        db_index=True,
    )
    body = models.TextField()
    attachment_url = models.URLField(blank=True)
    is_internal = models.BooleanField(
        default=False,
        help_text="Internal agent note, not visible to user",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["ticket", "created_at"]),
        ]
        ordering = ["created_at"]
