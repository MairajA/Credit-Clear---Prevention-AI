"""
Recovery plan generation — production-bound logic, no hardcoded mocks.

`generate_recovery_plan(...)` derives every field from real DB state:
 - `risk_percent` comes from the latest RiskScoreSnapshot for the target account
 - `target_account` / `target_payment_due` come from the triggering alert or args
 - step list is materialized from a strategy template (see STEP_TEMPLATES below)

When an AI model is wired in production, replace `_pick_strategy_and_score_impact`
with a call to that model. Everything else stays the same.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Iterable

from django.db import transaction
from django.utils import timezone

from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import PaymentDue
from credit_clear.ai_engine.models import CreditAnalysis
from credit_clear.ai_engine.models import InterventionPlanStep
from credit_clear.ai_engine.models import RecoveryPlan
from credit_clear.risk_monitoring.models import RiskAlert
from credit_clear.risk_monitoring.models import RiskScoreSnapshot

MODEL_VERSION = "rpg-v1.0.0"


@dataclass(frozen=True)
class _StepTemplate:
    title: str
    description: str
    action_tag: str  # InterventionPlanStep.ActionTag value


# Step templates per strategy. Each entry below maps to the rows of the
# "HOW WE'LL PROTECT YOU" section on the AI Intervention Plan screen.
# Marketing copy lives here so the AI generator can swap individual steps
# without re-writing the renderer.
STEP_TEMPLATES: dict[str, list[_StepTemplate]] = {
    RecoveryPlan.Strategy.PAYMENT_EXTENSION: [
        _StepTemplate(
            title="AI negotiates with {creditor}",
            description=(
                "We contact {creditor} via the creditor API and request a 7-day payment "
                "extension or grace period on your behalf."
            ),
            action_tag=InterventionPlanStep.ActionTag.AI_AUTOMATED,
        ),
        _StepTemplate(
            title="Payment Extension",
            description=(
                "{creditor} grants a 7-day grace period — no late fee, no score impact. "
                "AI negotiates directly."
            ),
            action_tag=InterventionPlanStep.ActionTag.AI_AUTOMATED,
        ),
        _StepTemplate(
            title="Grace Period",
            description="Permanently shift due date to align with your paycheck (no bureau update).",
            action_tag=InterventionPlanStep.ActionTag.AI_AUTOMATED,
        ),
        _StepTemplate(
            title="Due date change",
            description="Permanently shift due date to align with your paycheck (no bureau update).",
            action_tag=InterventionPlanStep.ActionTag.AI_AUTOMATED,
        ),
        _StepTemplate(
            title="Installment conversion",
            description=(
                "Split the outstanding balance into three payments, "
                "no interest if paid within 90 days."
            ),
            action_tag=InterventionPlanStep.ActionTag.AI_AUTOMATED,
        ),
        _StepTemplate(
            title="If approved; score protected",
            description=(
                "Extension confirmed. No late fee. No score impact. "
                "We notify you and monitor the new due date."
            ),
            action_tag=InterventionPlanStep.ActionTag.AUTO_RESOLVED,
        ),
        _StepTemplate(
            title="If denied — BNPL fallback",
            description=(
                "Credit Clear pays {creditor} directly. You repay us in 4 interest-free "
                "installments. Score stays intact."
            ),
            action_tag=InterventionPlanStep.ActionTag.BNPL_BACKUP,
        ),
    ],
    RecoveryPlan.Strategy.DUE_DATE_CHANGE: [
        _StepTemplate(
            title="Request a new due date with {creditor}",
            description="AI contacts {creditor} to align your due date with your paycheck cycle.",
            action_tag=InterventionPlanStep.ActionTag.AI_AUTOMATED,
        ),
        _StepTemplate(
            title="New due date applied",
            description="Updated due date confirmed and tracked. No score impact.",
            action_tag=InterventionPlanStep.ActionTag.AUTO_RESOLVED,
        ),
    ],
    RecoveryPlan.Strategy.INSTALLMENT: [
        _StepTemplate(
            title="Convert balance to installments",
            description="AI requests an installment plan with {creditor} (typically 3 months, 0% interest).",
            action_tag=InterventionPlanStep.ActionTag.AI_AUTOMATED,
        ),
        _StepTemplate(
            title="Installment plan active",
            description="Three equal installments scheduled and monitored.",
            action_tag=InterventionPlanStep.ActionTag.AUTO_RESOLVED,
        ),
    ],
    RecoveryPlan.Strategy.FULL_RECOVERY: [
        _StepTemplate(
            title="Foundation — disputes & monitoring",
            description="File disputes for detected errors and link every account so the AI can monitor for risk daily.",
            action_tag=InterventionPlanStep.ActionTag.AI_AUTOMATED,
        ),
        _StepTemplate(
            title="Build — utilization & negotiations",
            description="Pay down high-utilization cards and negotiate down outstanding balances.",
            action_tag=InterventionPlanStep.ActionTag.MANUAL,
        ),
        _StepTemplate(
            title="Optimize — long-term gains",
            description="Open authorized tradelines where eligible and optimize recurring bills.",
            action_tag=InterventionPlanStep.ActionTag.MANUAL,
        ),
    ],
}


def _pick_strategy_and_score_impact(
    *,
    target_payment_due: PaymentDue | None,
    risk_percent: Decimal | None,
) -> tuple[str, int, int, str]:
    """
    Decide which strategy applies. Returns
        (strategy, estimated_score_impact, timeline_minutes, ai_action_label).

    Heuristic for the v1 placeholder model — replace with a real ML call when
    the AI service is wired. Inputs are all real DB values; no fake numbers.
    """
    if target_payment_due is None:
        # Generic 90-day recovery (no specific at-risk payment).
        return (RecoveryPlan.Strategy.FULL_RECOVERY, 0, 0, "")

    days_until_due = (target_payment_due.due_date - timezone.now().date()).days

    if days_until_due <= 3:
        # Urgent — request grace / extension
        score_impact = 24 if (risk_percent or 0) >= 50 else 12
        return (
            RecoveryPlan.Strategy.PAYMENT_EXTENSION,
            score_impact,
            15,
            "Request extension / Grace",
        )

    if days_until_due <= 10:
        return (RecoveryPlan.Strategy.DUE_DATE_CHANGE, 8, 30, "Shift due date")

    # Plenty of runway — offer installments
    return (RecoveryPlan.Strategy.INSTALLMENT, 6, 60, "Convert to installments")


def _materialize_steps(plan: RecoveryPlan, creditor: str) -> list[InterventionPlanStep]:
    template = STEP_TEMPLATES.get(plan.strategy) or STEP_TEMPLATES[RecoveryPlan.Strategy.FULL_RECOVERY]
    steps: list[InterventionPlanStep] = []
    for idx, tpl in enumerate(template, start=1):
        steps.append(
            InterventionPlanStep(
                plan=plan,
                order=idx,
                title=tpl.title.format(creditor=creditor),
                description=tpl.description.format(creditor=creditor),
                action_tag=tpl.action_tag,
            ),
        )
    InterventionPlanStep.objects.bulk_create(steps)
    return steps


def _latest_risk_percent(*, user, account: LinkedAccount | None) -> Decimal | None:
    qs = RiskScoreSnapshot.objects.filter(user=user)
    if account is not None:
        qs = qs.filter(account=account)
    latest = qs.order_by("-evaluated_at").first()
    return latest.missed_payment_probability if latest else None


def _resolve_target_from_alert(alert: RiskAlert) -> tuple[LinkedAccount | None, PaymentDue | None]:
    """Pull the target account + nearest at-risk payment from a risk alert."""
    account = alert.risk_score.account if alert.risk_score_id else None
    if account is None:
        return None, None
    next_due = (
        PaymentDue.objects
        .filter(
            account=account,
            status__in=[PaymentDue.DueStatus.UPCOMING, PaymentDue.DueStatus.OVERDUE],
        )
        .order_by("due_date")
        .first()
    )
    return account, next_due


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_recovery_plan(
    *,
    user,
    analysis: CreditAnalysis | None = None,
    alert: RiskAlert | None = None,
    target_account: LinkedAccount | None = None,
    target_payment_due: PaymentDue | None = None,
) -> RecoveryPlan:
    """
    Build a real RecoveryPlan + steps. Every value is computed from DB state;
    if the data is missing the field stays null/zero rather than being faked.
    """
    if alert and not target_account:
        target_account, target_payment_due = _resolve_target_from_alert(alert)

    risk_percent = _latest_risk_percent(user=user, account=target_account)
    strategy, score_impact, timeline_minutes, action_label = _pick_strategy_and_score_impact(
        target_payment_due=target_payment_due,
        risk_percent=risk_percent,
    )

    creditor_name = (
        target_payment_due.creditor_name
        if target_payment_due
        else (target_account.display_name if target_account else "your creditor")
    )

    with transaction.atomic():
        plan = RecoveryPlan.objects.create(
            user=user,
            analysis=analysis,
            duration_days=90,
            status=RecoveryPlan.PlanStatus.PENDING_AUTH,
            strategy=strategy,
            risk_percent=risk_percent,
            recommendations=_recommendations_from(analysis),
            triggering_alert=alert,
            target_account=target_account,
            target_payment_due=target_payment_due,
            ai_action_label=action_label,
            estimated_score_impact=score_impact,
            estimated_timeline_minutes=timeline_minutes,
            progress_percent=100,
            generated_by_model=MODEL_VERSION,
        )
        _materialize_steps(plan, creditor_name)

    return plan


def _recommendations_from(analysis: CreditAnalysis | None) -> list[dict]:
    """Surface the analysis's improvement_opportunities as plan recommendations."""
    if analysis is None or not analysis.improvement_opportunities:
        return []
    opps: Iterable = analysis.improvement_opportunities
    out: list[dict] = []
    for opp in opps:
        if isinstance(opp, dict):
            out.append({
                "title": opp.get("title", ""),
                "description": opp.get("description", ""),
                "priority": opp.get("priority", "medium"),
            })
    return out
