"""
Balance alert and overdraft prevention service.

Evaluates user accounts against their alert rules and
generates overdraft forecasts by comparing available
balance against upcoming bills.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import PaymentDue
from credit_clear.notifications.models import BalanceAlertRule
from credit_clear.notifications.models import Notification
from credit_clear.notifications.models import OverdraftForecast

logger = logging.getLogger(__name__)


def evaluate_balance_alerts(user) -> dict:
    """
    Check all enabled balance alert rules for the user.
    Creates notifications for triggered rules (respecting cooldown).

    Returns: {"checked": int, "triggered": int, "skipped_cooldown": int}
    """
    rules = (
        BalanceAlertRule.objects
        .filter(user=user, is_enabled=True)
        .select_related("account")
    )

    stats = {"checked": 0, "triggered": 0, "skipped_cooldown": 0}
    now = timezone.now()

    for rule in rules:
        stats["checked"] += 1
        account = rule.account

        if account.status != LinkedAccount.LinkStatus.ACTIVE:
            continue

        # Check cooldown
        if rule.last_triggered_at:
            cooldown_until = rule.last_triggered_at + timedelta(hours=rule.cooldown_hours)
            if now < cooldown_until:
                stats["skipped_cooldown"] += 1
                continue

        triggered = False

        if rule.alert_type == BalanceAlertRule.AlertType.LOW_BALANCE:
            triggered = account.available_balance < rule.threshold_amount

        elif rule.alert_type == BalanceAlertRule.AlertType.HIGH_BALANCE:
            triggered = account.available_balance > rule.threshold_amount

        elif rule.alert_type == BalanceAlertRule.AlertType.OVERDRAFT_RISK:
            # Check if upcoming bills within 7 days will push balance below threshold
            upcoming_total = _upcoming_bills_total(account, days=7)
            projected = account.available_balance - upcoming_total
            triggered = projected < rule.threshold_amount

        if triggered:
            _create_balance_notification(user, rule, account)
            rule.last_triggered_at = now
            rule.trigger_count += 1
            rule.save(update_fields=["last_triggered_at", "trigger_count"])
            stats["triggered"] += 1

    return stats


def generate_overdraft_forecast(user, forecast_days: int = 7) -> list[dict]:
    """
    For each active bank account, project the balance after
    subtracting upcoming bills within the forecast window.

    Returns list of forecast summaries.
    """
    accounts = LinkedAccount.objects.filter(
        user=user,
        account_type__in=[
            LinkedAccount.AccountType.BANK,
            LinkedAccount.AccountType.CARD,
        ],
        status=LinkedAccount.LinkStatus.ACTIVE,
    )

    forecasts = []

    for account in accounts:
        current_balance = account.available_balance
        upcoming_total = Decimal("0")
        bills_at_risk = []

        upcoming_bills = (
            PaymentDue.objects
            .filter(
                account__user=user,
                status__in=[PaymentDue.DueStatus.UPCOMING, PaymentDue.DueStatus.OVERDUE],
                due_date__lte=timezone.now().date() + timedelta(days=forecast_days),
            )
            .order_by("due_date")
        )

        running_balance = current_balance
        for bill in upcoming_bills:
            running_balance -= bill.amount_due
            upcoming_total += bill.amount_due
            if running_balance < 0:
                bills_at_risk.append({
                    "id": bill.id,
                    "creditor_name": bill.creditor_name,
                    "amount_due": str(bill.amount_due),
                    "due_date": str(bill.due_date),
                    "projected_balance_after": str(running_balance),
                })

        projected = current_balance - upcoming_total

        # Determine risk level
        if projected >= current_balance * Decimal("0.3"):
            risk_level = OverdraftForecast.RiskLevel.SAFE
        elif projected >= 0:
            risk_level = OverdraftForecast.RiskLevel.LOW
        elif projected >= -current_balance * Decimal("0.1"):
            risk_level = OverdraftForecast.RiskLevel.MEDIUM
        elif projected >= -current_balance * Decimal("0.5"):
            risk_level = OverdraftForecast.RiskLevel.HIGH
        else:
            risk_level = OverdraftForecast.RiskLevel.CRITICAL

        forecast = OverdraftForecast.objects.create(
            user=user,
            account=account,
            current_balance=current_balance,
            upcoming_bills_total=upcoming_total,
            projected_balance=projected,
            forecast_days=forecast_days,
            risk_level=risk_level,
            bills_at_risk=bills_at_risk,
        )

        forecasts.append({
            "id": forecast.id,
            "account_id": account.id,
            "account_name": account.display_name,
            "current_balance": current_balance,
            "upcoming_bills_total": upcoming_total,
            "projected_balance": projected,
            "risk_level": risk_level,
            "bills_at_risk_count": len(bills_at_risk),
        })

    return forecasts


def _upcoming_bills_total(account, days: int = 7) -> Decimal:
    """Sum of upcoming bills for a specific account within N days."""
    cutoff = timezone.now().date() + timedelta(days=days)
    total = (
        PaymentDue.objects
        .filter(
            account=account,
            status__in=[PaymentDue.DueStatus.UPCOMING, PaymentDue.DueStatus.OVERDUE],
            due_date__lte=cutoff,
        )
        .aggregate(total=Sum("amount_due"))["total"]
    )
    return total or Decimal("0")


def _create_balance_notification(user, rule, account):
    """Create an in-app notification for a triggered balance alert."""
    type_labels = {
        BalanceAlertRule.AlertType.LOW_BALANCE: "Low Balance Alert",
        BalanceAlertRule.AlertType.HIGH_BALANCE: "High Balance Alert",
        BalanceAlertRule.AlertType.OVERDRAFT_RISK: "Overdraft Risk Alert",
    }

    title = type_labels.get(rule.alert_type, "Balance Alert")

    if rule.alert_type == BalanceAlertRule.AlertType.LOW_BALANCE:
        message = (
            f"Your {account.display_name} balance (${account.available_balance:,.2f}) "
            f"has dropped below your ${rule.threshold_amount:,.2f} threshold."
        )
    elif rule.alert_type == BalanceAlertRule.AlertType.OVERDRAFT_RISK:
        message = (
            f"Your {account.display_name} may not cover upcoming bills. "
            f"Current balance: ${account.available_balance:,.2f}."
        )
    else:
        message = (
            f"Your {account.display_name} balance has reached "
            f"${account.available_balance:,.2f}."
        )

    Notification.objects.create(
        user=user,
        channel=Notification.Channel.IN_APP,
        title=title,
        message=message,
        payload={
            "alert_rule_id": rule.id,
            "account_id": account.id,
            "balance": str(account.available_balance),
            "threshold": str(rule.threshold_amount),
            "alert_type": rule.alert_type,
        },
        status=Notification.Status.SENT,
        sent_at=timezone.now(),
    )
