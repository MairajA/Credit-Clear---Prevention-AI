"""
Credit-score forecast service.

`compute_credit_score_forecast(user)` projects the user's score at 30/60/90
days using *only* values pulled from the database:

  * baseline       : latest CreditScore.score for the user
  * dispute_gain   : sum of `estimated_score_impact` over disputes that are
                     in submitted / responded / escalated state — these are
                     likely to resolve within the forecast window
  * plan_gain      : sum of `estimated_score_impact` from currently ACTIVE
                     RecoveryPlans (the AI's own projection per plan)
  * util_gain      : projected gain from bringing card utilization below 30%
                     (only if total card utilization currently exceeds 30%)

Gains are phased — 30% lands in month 1, 70% by month 2, 100% by day 90.
Returning `None` when no baseline CreditScore exists is intentional; the
caller should render an empty state instead of fabricating numbers.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TypedDict

from credit_clear.accounts.models import LinkedAccount
from credit_clear.ai_engine.models import RecoveryPlan
from credit_clear.credit_optimization.models import BureauDispute
from credit_clear.risk_monitoring.models import CreditScore

# Coefficient: rough score points gained per 1% utilization reduction.
# 1.5 is a published industry approximation — replace with a fitted model
# once enough historical (utilization → score change) pairs are collected.
_UTIL_POINTS_PER_PERCENT = 1.5
_UTIL_TARGET_PERCENT = 30


class ScoreForecastFactor(TypedDict):
    factor: str
    score_delta: int
    explanation: str


class ScoreForecast(TypedDict):
    current: int
    month_1: int
    month_2: int
    day_90: int
    assumptions: str
    factors: list[ScoreForecastFactor]


def compute_credit_score_forecast(user) -> ScoreForecast | None:
    latest = CreditScore.objects.filter(user=user).first()
    if latest is None:
        return None
    current = latest.score

    factors: list[ScoreForecastFactor] = []

    # ── 1. Disputes likely to resolve ─────────────────────────────────────
    in_flight_disputes = BureauDispute.objects.filter(
        case__user=user,
        status__in=[
            BureauDispute.DisputeStatus.SUBMITTED,
            BureauDispute.DisputeStatus.RESPONDED,
            BureauDispute.DisputeStatus.ESCALATED,
        ],
    )
    dispute_gain = 0
    for d in in_flight_disputes:
        dispute_gain += d.estimated_score_impact or 0
    if dispute_gain:
        factors.append({
            "factor": "disputes_resolution",
            "score_delta": dispute_gain,
            "explanation": (
                f"{in_flight_disputes.count()} dispute(s) in review — "
                f"projected combined gain when resolved."
            ),
        })

    # ── 2. Active recovery-plan score impact ──────────────────────────────
    active_plans = RecoveryPlan.objects.filter(
        user=user, status=RecoveryPlan.PlanStatus.ACTIVE,
    )
    plan_gain = sum((p.estimated_score_impact or 0) for p in active_plans)
    if plan_gain:
        factors.append({
            "factor": "recovery_plans",
            "score_delta": plan_gain,
            "explanation": f"{active_plans.count()} active intervention plan(s).",
        })

    # ── 3. Card utilization improvement ───────────────────────────────────
    cards = LinkedAccount.objects.filter(
        user=user,
        account_type=LinkedAccount.AccountType.CARD,
        status=LinkedAccount.LinkStatus.ACTIVE,
    )
    total_balance = Decimal("0")
    total_limit = Decimal("0")
    for c in cards:
        total_balance += c.balance
        total_limit += c.credit_limit or Decimal("0")

    util_gain = 0
    current_util_pct: float | None = None
    if total_limit > 0:
        current_util_pct = float(total_balance / total_limit * 100)
        if current_util_pct > _UTIL_TARGET_PERCENT:
            util_gain = int(round((current_util_pct - _UTIL_TARGET_PERCENT) * _UTIL_POINTS_PER_PERCENT))
            factors.append({
                "factor": "utilization_reduction",
                "score_delta": util_gain,
                "explanation": (
                    f"Current utilization {current_util_pct:.0f}% — "
                    f"projected gain when reduced below {_UTIL_TARGET_PERCENT}%."
                ),
            })

    # ── Phased projection ─────────────────────────────────────────────────
    month_1 = int(round(current + dispute_gain * 0.30 + plan_gain * 0.50 + util_gain * 0.25))
    month_2 = int(round(current + dispute_gain * 0.70 + plan_gain * 0.85 + util_gain * 0.60))
    day_90 = int(round(current + dispute_gain + plan_gain + util_gain))

    assumption_parts: list[str] = []
    if dispute_gain:
        assumption_parts.append("disputes resolved")
    if util_gain:
        assumption_parts.append(f"utilization below {_UTIL_TARGET_PERCENT}%")
    if plan_gain:
        assumption_parts.append("intervention plans complete")

    assumptions = (
        "Forecast assumes " + " + ".join(assumption_parts) + "."
        if assumption_parts
        else "Forecast reflects current trajectory — no active improvements detected."
    )

    return {
        "current": current,
        "month_1": month_1,
        "month_2": month_2,
        "day_90": day_90,
        "assumptions": assumptions,
        "factors": factors,
    }
