from __future__ import annotations

import logging

from django.db.models import Count
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework.views import APIView

from credit_clear.concierge.models import ConciergeTicket
from credit_clear.concierge.models import TicketMessage
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import ConciergeTicketCreateSerializer
from .serializers import ConciergeTicketListSerializer
from .serializers import ConciergeTicketSerializer
from .serializers import TicketMessageCreateSerializer
from .serializers import TicketMessageSerializer

logger = logging.getLogger(__name__)


@method_decorator(csrf_exempt, name="dispatch")
class TicketListView(APIView):
    """
    GET  /api/v1/concierge/
    POST /api/v1/concierge/

    Query params (GET): status, category, priority
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            ConciergeTicket.objects
            .filter(user=user)
            .annotate(message_count=Count("messages"))
            .order_by("-created_at")
        )

        status = request.query_params.get("status")
        if status:
            qs = qs.filter(status=status)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)

        priority = request.query_params.get("priority")
        if priority:
            qs = qs.filter(priority=priority)

        serializer = ConciergeTicketListSerializer(qs[:50], many=True)
        return success(serializer.data)

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ConciergeTicketCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        ticket = ConciergeTicket.objects.create(
            user=user,
            **serializer.validated_data,
        )

        # Auto-create initial system message
        TicketMessage.objects.create(
            ticket=ticket,
            sender_type=TicketMessage.SenderType.SYSTEM,
            body=f"Ticket created: {ticket.subject}",
        )

        return created(ConciergeTicketSerializer(ticket).data)


class TicketDetailView(APIView):
    """
    GET /api/v1/concierge/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            ticket = (
                ConciergeTicket.objects
                .prefetch_related("messages__sender")
                .select_related("assigned_agent")
                .get(pk=pk, user=user)
            )
        except ConciergeTicket.DoesNotExist:
            return not_found("Ticket not found.")

        # Filter out internal messages for the user
        ticket._prefetched_objects_cache["messages"] = [
            m for m in ticket.messages.all() if not m.is_internal
        ]

        return success(ConciergeTicketSerializer(ticket).data)


@method_decorator(csrf_exempt, name="dispatch")
class TicketMessageListView(APIView):
    """
    GET  /api/v1/concierge/{ticket_id}/messages/
    POST /api/v1/concierge/{ticket_id}/messages/
    """

    def get(self, request, ticket_id: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            ConciergeTicket.objects.get(pk=ticket_id, user=user)
        except ConciergeTicket.DoesNotExist:
            return not_found("Ticket not found.")

        messages = (
            TicketMessage.objects
            .filter(ticket_id=ticket_id, is_internal=False)
            .select_related("sender")
            .order_by("created_at")
        )
        serializer = TicketMessageSerializer(messages, many=True)
        return success(serializer.data)

    def post(self, request, ticket_id: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            ticket = ConciergeTicket.objects.get(pk=ticket_id, user=user)
        except ConciergeTicket.DoesNotExist:
            return not_found("Ticket not found.")

        if ticket.status in (
            ConciergeTicket.Status.RESOLVED,
            ConciergeTicket.Status.CLOSED,
        ):
            return validation_error({"ticket": "Ticket is closed."})

        serializer = TicketMessageCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        msg = TicketMessage.objects.create(
            ticket=ticket,
            sender=user,
            sender_type=TicketMessage.SenderType.USER,
            body=serializer.validated_data["body"],
            attachment_url=serializer.validated_data.get("attachment_url", ""),
        )

        # If ticket was waiting on user, move back to in_progress
        if ticket.status == ConciergeTicket.Status.WAITING_ON_USER:
            ticket.status = ConciergeTicket.Status.IN_PROGRESS
            ticket.save(update_fields=["status", "updated_at"])

        return created(TicketMessageSerializer(msg).data)


@method_decorator(csrf_exempt, name="dispatch")
class TicketCloseView(APIView):
    """
    POST /api/v1/concierge/{id}/close/
    User closes their own ticket.
    """

    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            ticket = ConciergeTicket.objects.get(pk=pk, user=user)
        except ConciergeTicket.DoesNotExist:
            return not_found("Ticket not found.")

        if ticket.status == ConciergeTicket.Status.CLOSED:
            return validation_error({"status": "Ticket is already closed."})

        ticket.status = ConciergeTicket.Status.CLOSED
        ticket.save(update_fields=["status", "updated_at"])

        TicketMessage.objects.create(
            ticket=ticket,
            sender_type=TicketMessage.SenderType.SYSTEM,
            body="Ticket closed by user.",
        )

        return success({"detail": "Ticket closed."})


class TicketSummaryView(APIView):
    """
    GET /api/v1/concierge/summary/
    Overview of user's concierge tickets.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        tickets = ConciergeTicket.objects.filter(user=user)
        open_statuses = [
            ConciergeTicket.Status.OPEN,
            ConciergeTicket.Status.ASSIGNED,
            ConciergeTicket.Status.IN_PROGRESS,
            ConciergeTicket.Status.WAITING_ON_USER,
            ConciergeTicket.Status.WAITING_ON_PROVIDER,
        ]

        from django.db.models import Sum
        from decimal import Decimal

        resolved = tickets.filter(status=ConciergeTicket.Status.RESOLVED)
        savings = resolved.aggregate(
            total_savings=Sum("actual_savings"),
        )

        data = {
            "total_tickets": tickets.count(),
            "open_tickets": tickets.filter(status__in=open_statuses).count(),
            "resolved_tickets": resolved.count(),
            "total_savings": savings["total_savings"] or Decimal("0"),
        }

        return success(data)
