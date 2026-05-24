"""
Budget evaluation service.

Computes actual spending against budget limits by querying
transactions for the current period.
"""

from __future__ import annotations

import logging
from datetime import date
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count
from django.db.models import Sum
from django.utils import timezone

from credit_clear.accounts.models import Transaction
from credit_clear.budgeting.models import Budget
from credit_clear.budgeting.models import BudgetPeriodSnapshot

logger = logging.getLogger(__name__)


def _current_period_range(budget: Budget, ref_date: date | None = None) -> tuple[date, date]:
    """Return (start, end) dates for the budget's current period."""
    today = ref_date or timezone.now().date()

    if budget.period == Budget.Period.WEEKLY:
        start = today - timedelta(days=today.weekday())  # Monday
        end = start + timedelta(days=6)
    elif budget.period == Budget.Period.BIWEEKLY:
        # Align to epoch Monday (Jan 5, 2026 is a Monday)
        epoch = date(2026, 1, 5)
        days_since = (today - epoch).days
        period_start_offset = (days_since // 14) * 14
        start = epoch + timedelta(days=period_start_offset)
        end = start + timedelta(days=13)
    elif budget.period == Budget.Period.MONTHLY:
        start = today.replace(day=1)
        if today.month == 12:
            end = date(today.year + 1, 1, 1) - timedelta(days=1)
        else:
            end = date(today.year, today.month + 1, 1) - timedelta(days=1)
    elif budget.period == Budget.Period.QUARTERLY:
        quarter_month = ((today.month - 1) // 3) * 3 + 1
        start = date(today.year, quarter_month, 1)
        end_month = quarter_month + 2
        if end_month == 12:
            end = date(today.year, 12, 31)
        else:
            end = date(today.year, end_month + 1, 1) - timedelta(days=1)
    elif budget.period == Budget.Period.ANNUAL:
        start = date(today.year, 1, 1)
        end = date(today.year, 12, 31)
    else:
        start = today.replace(day=1)
        end = today

    return start, end


def evaluate_budget(budget: Budget) -> BudgetPeriodSnapshot:
    """
    Compute actual spending for a budget's current period.
    Creates or updates the BudgetPeriodSnapshot.
    """
    period_start, period_end = _current_period_range(budget)

    spending = (
        Transaction.objects
        .filter(
            account__user=budget.user,
            category__iexact=budget.category,
            transaction_type__in=[
                Transaction.TransactionType.DEBIT,
                Transaction.TransactionType.PAYMENT,
                Transaction.TransactionType.FEE,
            ],
            status=Transaction.TransactionStatus.POSTED,
            transaction_date__gte=period_start,
            transaction_date__lte=period_end,
        )
        .aggregate(
            total=Sum("amount"),
            count=Count("id"),
        )
    )

    amount_spent = spending["total"] or Decimal("0")
    txn_count = spending["count"] or 0

    # Calculate rollover from previous period
    rollover = Decimal("0")
    if budget.rollover_enabled:
        prev_snapshot = (
            BudgetPeriodSnapshot.objects
            .filter(budget=budget, period_start__lt=period_start)
            .order_by("-period_start")
            .first()
        )
        if prev_snapshot:
            unspent = prev_snapshot.budget.amount_limit - prev_snapshot.amount_spent
            rollover = max(unspent, Decimal("0"))

    snapshot, _ = BudgetPeriodSnapshot.objects.update_or_create(
        budget=budget,
        period_start=period_start,
        defaults={
            "period_end": period_end,
            "amount_spent": amount_spent,
            "transaction_count": txn_count,
            "rollover_amount": rollover,
        },
    )

    # Check alert threshold
    effective_limit = budget.amount_limit + rollover
    if effective_limit > 0:
        percent = float(amount_spent / effective_limit * 100)
        if percent >= budget.alert_at_percent and not snapshot.alert_triggered:
            snapshot.alert_triggered = True
            snapshot.save(update_fields=["alert_triggered"])

    return snapshot


def evaluate_all_budgets(user) -> list[dict]:
    """Evaluate all active budgets for a user. Returns summary list."""
    budgets = Budget.objects.filter(user=user, is_active=True)
    results = []

    for budget in budgets:
        snapshot = evaluate_budget(budget)
        results.append({
            "budget_id": budget.id,
            "name": budget.name,
            "category": budget.category,
            "period": budget.period,
            "amount_limit": budget.amount_limit,
            "amount_spent": snapshot.amount_spent,
            "amount_remaining": snapshot.amount_remaining,
            "percent_used": snapshot.percent_used,
            "transaction_count": snapshot.transaction_count,
            "alert_triggered": snapshot.alert_triggered,
            "period_start": str(snapshot.period_start),
            "period_end": str(snapshot.period_end),
        })

    return results
