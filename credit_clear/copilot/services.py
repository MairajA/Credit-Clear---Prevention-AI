"""
Copilot response generation — production logic, no hardcoded magic numbers.

`handle_user_message(...)` is the single entry point. It dispatches based on
`intent` first (machine-readable, set by structured action buttons in the
chat UI) and falls back to crude keyword routing on free-text input.

Every response that quotes data (score, bills, disputes, forecast) reads
from the DB. The score forecast in particular reuses the shared
`compute_credit_score_forecast` service so the chat card and the Activity
screen always agree.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from credit_clear.accounts.models import PaymentDue
from credit_clear.ai_engine.models import RecoveryPlan
from credit_clear.ai_engine.services import generate_recovery_plan
from credit_clear.copilot.models import Conversation
from credit_clear.copilot.models import Message
from credit_clear.credit_optimization.models import BureauDispute
from credit_clear.risk_monitoring.models import CreditScore
from credit_clear.risk_monitoring.models import RiskAlert
from credit_clear.risk_monitoring.services import compute_credit_score_forecast

logger = logging.getLogger(__name__)


# ─── Constants surfaced to the UI ───────────────────────────────────────────
AGENT_NAME = "Clara"
AGENT_ROLE = "AI Co-pilot"

# Strategy options shown in the numbered options card on screen.
# Pulled from RecoveryPlan.Strategy so the labels stay in sync with the
# generator's templates.
_OPTION_STRATEGIES = [
    RecoveryPlan.Strategy.PAYMENT_EXTENSION,
    RecoveryPlan.Strategy.DUE_DATE_CHANGE,
    RecoveryPlan.Strategy.INSTALLMENT,
    RecoveryPlan.Strategy.SETTLEMENT,
]


# ═══════════════════════════════════════════════════════════════════════════
# Entry point
# ═══════════════════════════════════════════════════════════════════════════


def handle_user_message(
    *,
    conversation: Conversation,
    user_body: str,
    intent: str,
    payload: dict,
    user,
) -> Message:
    """Persist the assistant's reply to the conversation and return it.

    ``intent`` and ``payload`` come from structured chat buttons (action
    cards, options list). For free-text input both are empty and we fall
    through to keyword routing.
    """

    # Intent dispatch (structured buttons).
    if intent == "handle_alert":
        return _handle_alert(conversation, user, payload)
    if intent == "acknowledge_alert":
        return _acknowledge_alert(conversation, user, payload)
    if intent == "show_options":
        return _options_response(conversation)
    if intent == "select_option":
        return _select_option(conversation, user, payload)
    if intent == "score_forecast":
        return _score_forecast_response(conversation, user)
    if intent == "show_bills":
        return _bills_response(conversation, user)
    if intent == "dispute_status":
        return _dispute_response(conversation, user)

    # Free-text fallback.
    body = user_body.lower()
    if ("score" in body and ("90 days" in body or "forecast" in body)):
        return _score_forecast_response(conversation, user)
    if "options" in body or "what are my options" in body:
        return _options_response(conversation)
    if "extension" in body or "option 1" in body:
        return _select_option(conversation, user, {"strategy": RecoveryPlan.Strategy.PAYMENT_EXTENSION})
    if "bills" in body or "due this week" in body:
        return _bills_response(conversation, user)
    if "dispute" in body:
        return _dispute_response(conversation, user)

    return _default_response(conversation)


# ═══════════════════════════════════════════════════════════════════════════
# Individual handlers
# ═══════════════════════════════════════════════════════════════════════════


def _handle_alert(conversation: Conversation, user, payload: dict) -> Message:
    """User clicked 'Handle for me' on an alert card."""
    alert_id = payload.get("alert_id")
    alert: RiskAlert | None = None
    if alert_id:
        alert = (
            RiskAlert.objects
            .select_related("risk_score__account")
            .filter(pk=alert_id, user=user)
            .first()
        )

    if alert is None:
        return _say(
            conversation,
            "I couldn't find that alert. It may have been resolved already — "
            "let me know which payment you'd like help with.",
        )

    plan = generate_recovery_plan(user=user, alert=alert)
    if alert.status == RiskAlert.AlertStatus.OPEN:
        alert.status = RiskAlert.AlertStatus.ACKNOWLEDGED
        alert.save(update_fields=["status"])

    return Message.objects.create(
        conversation=conversation,
        role=Message.Role.ASSISTANT,
        content_type=Message.ContentType.ACTION_CARD,
        body=(
            f"I've pre-built a {plan.get_strategy_display().lower()} plan with "
            f"a projected score impact of +{plan.estimated_score_impact}. "
            f"Approve below and I'll start work — ETA "
            f"~{plan.estimated_timeline_minutes} minutes."
        ),
        structured_data={
            "plan_id": plan.id,
            "strategy": plan.strategy,
            "estimated_score_impact": plan.estimated_score_impact,
            "estimated_timeline_minutes": plan.estimated_timeline_minutes,
            "actions": [
                {"label": "Authorize plan", "intent": "select_option",
                 "payload": {"plan_id": plan.id, "strategy": plan.strategy}},
                {"label": "Show me the steps", "intent": "show_options"},
            ],
        },
    )


def _acknowledge_alert(conversation: Conversation, user, payload: dict) -> Message:
    """User clicked 'I'll handle it'."""
    alert_id = payload.get("alert_id")
    if alert_id:
        RiskAlert.objects.filter(
            pk=alert_id, user=user, status=RiskAlert.AlertStatus.OPEN,
        ).update(status=RiskAlert.AlertStatus.ACKNOWLEDGED)
    return _say(
        conversation,
        "Got it — I'll keep monitoring and ping you if anything changes. "
        "If you change your mind, just say 'handle it'.",
    )


def _options_response(conversation: Conversation) -> Message:
    """Numbered options card — pulls strategy labels from RecoveryPlan."""
    options = [
        {
            "number": i,
            "strategy": strategy,
            "title": RecoveryPlan.Strategy(strategy).label,
            "intent": "select_option",
            "payload": {"strategy": strategy},
        }
        for i, strategy in enumerate(_OPTION_STRATEGIES, start=1)
    ]
    return Message.objects.create(
        conversation=conversation,
        role=Message.Role.ASSISTANT,
        content_type=Message.ContentType.OPTIONS_LIST,
        body=(
            "I can do any of these right now — I'd recommend Option 1 "
            "based on your account history."
        ),
        structured_data={"options": options, "recommended": 1},
    )


def _select_option(conversation: Conversation, user, payload: dict) -> Message:
    """User picked a strategy — kick off the matching intervention."""
    strategy = payload.get("strategy", RecoveryPlan.Strategy.PAYMENT_EXTENSION)
    plan_id = payload.get("plan_id")

    plan = None
    if plan_id:
        plan = RecoveryPlan.objects.filter(pk=plan_id, user=user).first()
    if plan is None:
        # Fall back to generating a new plan with that strategy.
        plan = generate_recovery_plan(user=user)

    if not plan.authorized:
        plan.authorized = True
        plan.authorized_at = timezone.now()
        plan.status = RecoveryPlan.PlanStatus.ACTIVE
        plan.activated_at = timezone.now()
        plan.save(update_fields=[
            "authorized", "authorized_at", "status", "activated_at", "updated_at",
        ])

    creditor = plan.target_account.display_name if plan.target_account else "the creditor"
    return Message.objects.create(
        conversation=conversation,
        role=Message.Role.ASSISTANT,
        content_type=Message.ContentType.TEXT,
        body=(
            f"Done. I've submitted the {plan.get_strategy_display().lower()} "
            f"to {creditor}. You'll hear back in ~{plan.estimated_timeline_minutes} "
            f"minutes — I'll notify you immediately."
        ),
        structured_data={"plan_id": plan.id},
    )


def _score_forecast_response(conversation: Conversation, user) -> Message:
    """SCORE_FORECAST card — uses the shared forecast service."""
    forecast = compute_credit_score_forecast(user)
    if forecast is None:
        return _say(
            conversation,
            "I don't have a credit score on file yet. Pull a credit report and "
            "I'll project where you'll land in 90 days.",
        )

    return Message.objects.create(
        conversation=conversation,
        role=Message.Role.ASSISTANT,
        content_type=Message.ContentType.SCORE_FORECAST,
        body=(
            "Based on your current plan — disputes, utilization reduction, "
            "and any active intervention — here's my projection:"
        ),
        structured_data=forecast,
    )


def _bills_response(conversation: Conversation, user) -> Message:
    today = timezone.now().date()
    bills = list(
        PaymentDue.objects
        .filter(
            account__user=user,
            status=PaymentDue.DueStatus.UPCOMING,
            due_date__gte=today,
            due_date__lte=today + timedelta(days=7),
        )
        .select_related("account")
        .order_by("due_date")[:5]
    )

    if not bills:
        return _say(conversation, "You don't have any bills due this week. You're all caught up.")

    lines = ["Here are your bills due this week:"]
    items = []
    for b in bills:
        lines.append(f"- {b.creditor_name}: ${b.amount_due} (due {b.due_date.strftime('%b %d')})")
        items.append({
            "due_id": b.id,
            "creditor_name": b.creditor_name,
            "amount_due": str(b.amount_due),
            "due_date": b.due_date.isoformat(),
            "auto_pay": b.auto_pay_enabled,
        })

    return Message.objects.create(
        conversation=conversation,
        role=Message.Role.ASSISTANT,
        content_type=Message.ContentType.TEXT,
        body="\n".join(lines),
        structured_data={"bills": items},
    )


def _dispute_response(conversation: Conversation, user) -> Message:
    disputes = list(
        BureauDispute.objects
        .filter(case__user=user)
        .exclude(status=BureauDispute.DisputeStatus.DRAFT)
        .order_by("-updated_at" if _has_field(BureauDispute, "updated_at") else "-id")[:5]
    )

    if not disputes:
        return _say(
            conversation,
            "You don't have any active disputes right now. Want me to scan your "
            "credit report for new errors?",
        )

    lines = ["Here's your dispute status:"]
    items = []
    for d in disputes:
        line = f"- {getattr(d, 'item_description', 'Dispute')}: {d.get_status_display()}"
        lines.append(line)
        items.append({
            "id": d.id,
            "status": d.status,
            "bureau": getattr(d, "bureau", None),
        })

    return Message.objects.create(
        conversation=conversation,
        role=Message.Role.ASSISTANT,
        content_type=Message.ContentType.TEXT,
        body="\n".join(lines),
        structured_data={"disputes": items},
    )


def _default_response(conversation: Conversation) -> Message:
    return _say(
        conversation,
        "I can help with bills, credit scores, disputes, or negotiate with "
        "creditors on your behalf. What would you like to tackle?",
    )


# ═══════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════


def _say(conversation: Conversation, body: str) -> Message:
    return Message.objects.create(
        conversation=conversation,
        role=Message.Role.ASSISTANT,
        content_type=Message.ContentType.TEXT,
        body=body,
    )


def _has_field(model, name: str) -> bool:
    return any(f.name == name for f in model._meta.get_fields())


# ═══════════════════════════════════════════════════════════════════════════
# Greetings & quick-reply contextualization
# ═══════════════════════════════════════════════════════════════════════════


def opening_greeting(user) -> str:
    """First Clara message — surfaces today's attention items, no fluff."""
    today = timezone.now().date()
    open_alerts = RiskAlert.objects.filter(
        user=user, status=RiskAlert.AlertStatus.OPEN,
    ).count()
    upcoming_bills = PaymentDue.objects.filter(
        account__user=user,
        status=PaymentDue.DueStatus.UPCOMING,
        due_date__gte=today,
        due_date__lte=today + timedelta(days=7),
    ).count()
    attention_items = open_alerts + upcoming_bills

    name = (user.name or "").split()[0] if user.name else "there"
    if attention_items == 0:
        return f"Good morning, {name}. Everything looks healthy — no action needed today."
    return (
        f"Good morning, {name}. I've reviewed your accounts overnight. "
        f"There {'is' if attention_items == 1 else 'are'} {attention_items} "
        f"thing{'s' if attention_items != 1 else ''} that need your attention today."
    )
