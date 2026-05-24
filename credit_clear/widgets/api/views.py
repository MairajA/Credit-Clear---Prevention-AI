from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from rest_framework.views import APIView

from django.db.models import Count, Q

from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import PaymentDue
from credit_clear.accounts.models import Transaction
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import success

logger = logging.getLogger(__name__)


class QuickBalanceWidget(APIView):
    """
    GET /api/v1/widgets/balance/
    Compact balance overview for home-screen widget.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        accounts = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        )

        total_balance = Decimal("0")
        total_available = Decimal("0")
        account_count = 0

        for acct in accounts:
            total_balance += acct.balance
            total_available += acct.available_balance
            account_count += 1

        return success({
            "total_balance": str(total_balance),
            "total_available": str(total_available),
            "account_count": account_count,
            "updated_at": timezone.now().isoformat(),
        })


class UpcomingBillsWidget(APIView):
    """
    GET /api/v1/widgets/upcoming-bills/
    Next 5 upcoming bills for widget display.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        today = timezone.now().date()
        bills = (
            PaymentDue.objects
            .filter(
                account__user=user,
                status=PaymentDue.DueStatus.UPCOMING,
                due_date__gte=today,
            )
            .select_related("account")
            .order_by("due_date")[:5]
        )

        total_due = sum(b.amount_due for b in bills)
        items = [
            {
                "creditor_name": b.creditor_name,
                "amount_due": str(b.amount_due),
                "due_date": b.due_date.isoformat(),
                "auto_pay": b.auto_pay_enabled,
            }
            for b in bills
        ]

        return success({
            "bills": items,
            "total_due": str(total_due),
            "count": len(items),
        })


class MonthlySpendWidget(APIView):
    """
    GET /api/v1/widgets/monthly-spend/
    Current month spending summary for widget.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        today = timezone.now().date()
        month_start = today.replace(day=1)

        spending = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment"],
                transaction_date__gte=month_start,
                transaction_date__lte=today,
                status="posted",
            )
            .aggregate(
                total_spent=Sum("amount"),
            )
        )

        total_spent = spending["total_spent"] or Decimal("0")

        # Compare with last month
        last_month_end = month_start - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        last_month_spending = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment"],
                transaction_date__gte=last_month_start,
                transaction_date__lte=last_month_end,
                status="posted",
            )
            .aggregate(total_spent=Sum("amount"))
        )
        last_month_total = last_month_spending["total_spent"] or Decimal("0")

        days_in_month = (month_start.replace(month=month_start.month % 12 + 1, day=1) - month_start).days
        daily_average = (
            round(total_spent / today.day, 2) if today.day > 0 else Decimal("0")
        )
        projected = round(daily_average * days_in_month, 2)

        return success({
            "total_spent": str(total_spent),
            "last_month_total": str(last_month_total),
            "daily_average": str(daily_average),
            "projected_total": str(projected),
            "days_elapsed": today.day,
            "days_in_month": days_in_month,
        })


class ScoreSnapshotWidget(APIView):
    """
    GET /api/v1/widgets/score/
    Latest credit score for widget display.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.risk_monitoring.models import CreditScore

        latest = (
            CreditScore.objects
            .filter(user=user)
            .order_by("-fetched_at")
            .first()
        )

        if not latest:
            return success({
                "score": None,
                "rating": None,
                "change": None,
                "updated_at": None,
            })

        # Get previous score for change calculation
        previous = (
            CreditScore.objects
            .filter(user=user)
            .order_by("-fetched_at")[1:2]
            .first()
        )

        change = (latest.score - previous.score) if previous else None

        return success({
            "score": latest.score,
            "rating": latest.rating,
            "change": change,
            "source": latest.source,
            "updated_at": latest.fetched_at.isoformat(),
        })


class DashboardWidget(APIView):
    """
    GET /api/v1/widgets/dashboard/
    All-in-one compact dashboard payload for mobile widget.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from decimal import Decimal
        from credit_clear.risk_monitoring.models import CreditScore

        # Balance
        accounts = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        )
        total_balance = sum(a.balance for a in accounts) if accounts.exists() else Decimal("0")

        # Upcoming bills
        today = timezone.now().date()
        upcoming_count = PaymentDue.objects.filter(
            account__user=user,
            status=PaymentDue.DueStatus.UPCOMING,
            due_date__gte=today,
            due_date__lte=today + timedelta(days=7),
        ).count()

        # Monthly spend
        month_start = today.replace(day=1)
        spend_agg = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment"],
                transaction_date__gte=month_start,
                status="posted",
            )
            .aggregate(total=Sum("amount"))
        )
        monthly_spend = spend_agg["total"] or Decimal("0")

        # Credit score
        latest_score = (
            CreditScore.objects
            .filter(user=user)
            .order_by("-fetched_at")
            .values("score", "rating")
            .first()
        )

        return success({
            "total_balance": str(total_balance),
            "upcoming_bills_7d": upcoming_count,
            "monthly_spend": str(monthly_spend),
            "credit_score": latest_score.get("score") if latest_score else None,
            "credit_rating": latest_score.get("rating") if latest_score else None,
            "snapshot_at": timezone.now().isoformat(),
        })


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  HOME DASHBOARD                                                          ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class HomeDashboardView(APIView):
    """
    GET /api/v1/widgets/home/
    Unified Home screen payload: credit score, payment risk, upcoming bills,
    active interventions, recent alerts, and quick stats.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.risk_monitoring.models import CreditScore
        from credit_clear.risk_monitoring.models import RiskAlert
        from credit_clear.risk_monitoring.models import RiskScoreSnapshot
        from credit_clear.interventions.models import Intervention
        from credit_clear.ai_engine.models import RecoveryPlan
        from credit_clear.notifications.models import Notification

        today = timezone.now().date()

        # --- Credit Score ---
        latest_score = CreditScore.objects.filter(user=user).first()
        credit_score_data = None
        if latest_score:
            credit_score_data = {
                "score": latest_score.score,
                "rating": latest_score.rating,
                "change": latest_score.score_change,
                "source": latest_score.source,
                "updated_at": latest_score.fetched_at.isoformat(),
            }

        # --- Payment Risk ---
        latest_risk = (
            RiskScoreSnapshot.objects
            .filter(user=user)
            .select_related("account")
            .order_by("-evaluated_at")
            .first()
        )
        payment_risk_data = None
        if latest_risk:
            payment_risk_data = {
                "missed_payment_probability": float(latest_risk.missed_payment_probability),
                "threshold": float(latest_risk.threshold),
                "account_name": latest_risk.account.display_name if latest_risk.account else None,
                "evaluated_at": latest_risk.evaluated_at.isoformat(),
            }

        # --- Open Alerts (top 5) ---
        open_alerts = (
            RiskAlert.objects
            .filter(user=user, status=RiskAlert.AlertStatus.OPEN)
            .select_related("risk_score")
            .order_by("-triggered_at")[:5]
        )
        alerts_data = [
            {
                "id": a.pk,
                "title": a.title,
                "message": a.message,
                "probability": float(a.risk_score.missed_payment_probability),
                "triggered_at": a.triggered_at.isoformat(),
            }
            for a in open_alerts
        ]

        # --- Active Interventions ---
        active_interventions = (
            Intervention.objects
            .filter(user=user, status__in=["pending", "approved"])
            .select_related("creditor")
            .order_by("-created_at")[:5]
        )
        interventions_data = [
            {
                "id": i.pk,
                "strategy": i.strategy,
                "status": i.status,
                "creditor_name": i.creditor.name if i.creditor else None,
                "created_at": i.created_at.isoformat(),
            }
            for i in active_interventions
        ]

        # --- Active Recovery Plan ---
        active_plan = (
            RecoveryPlan.objects
            .filter(user=user, status=RecoveryPlan.PlanStatus.ACTIVE)
            .order_by("-created_at")
            .first()
        )
        plan_data = None
        if active_plan:
            plan_data = {
                "id": active_plan.pk,
                "duration_days": active_plan.duration_days,
                "risk_percent": float(active_plan.risk_percent) if active_plan.risk_percent else None,
                "authorized": active_plan.authorized,
                "created_at": active_plan.created_at.isoformat(),
            }

        # --- Upcoming Bills (next 7 days) ---
        upcoming_bills = (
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
        bills_data = [
            {
                "id": b.pk,
                "creditor_name": b.creditor_name,
                "amount_due": str(b.amount_due),
                "due_date": b.due_date.isoformat(),
                "auto_pay": b.auto_pay_enabled,
            }
            for b in upcoming_bills
        ]

        # --- Quick Stats ---
        month_start = today.replace(day=1)
        spend_agg = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment"],
                transaction_date__gte=month_start,
                status="posted",
            )
            .aggregate(total=Sum("amount"))
        )
        monthly_spend = spend_agg["total"] or Decimal("0")

        unread_notifs = Notification.objects.filter(
            user=user,
            channel="in_app",
            status__in=["queued", "sent"],
        ).count()

        accounts = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        )
        total_balance = sum(a.balance for a in accounts) if accounts.exists() else Decimal("0")

        return success({
            "credit_score": credit_score_data,
            "payment_risk": payment_risk_data,
            "open_alerts": alerts_data,
            "open_alerts_count": len(alerts_data),
            "active_interventions": interventions_data,
            "recovery_plan": plan_data,
            "upcoming_bills": bills_data,
            "total_balance": str(total_balance),
            "monthly_spend": str(monthly_spend),
            "unread_notifications": unread_notifs,
            "accounts_linked": accounts.count(),
        })


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  ACTIVITY FEED                                                           ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class ActivityFeedView(APIView):
    """
    GET /api/v1/widgets/activity/
    Unified activity timeline combining notifications, interventions,
    score changes, and billing events. Powers the Activity tab.

    Query params: limit (default 30)
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.notifications.models import Notification
        from credit_clear.interventions.models import Intervention
        from credit_clear.risk_monitoring.models import CreditScore
        from credit_clear.risk_monitoring.models import RiskAlert

        limit = min(int(request.query_params.get("limit", 30)), 50)
        cutoff = timezone.now() - timedelta(days=30)
        feed = []

        # Notifications (in_app)
        notifications = (
            Notification.objects
            .filter(user=user, channel="in_app", created_at__gte=cutoff)
            .order_by("-created_at")[:limit]
        )
        for n in notifications:
            feed.append({
                "type": "notification",
                "category": n.category,
                "id": n.pk,
                "title": n.title,
                "message": n.message,
                "action_type": n.action_type,
                "action_url": n.action_url,
                "is_read": n.status == "read",
                "timestamp": n.created_at.isoformat(),
            })

        # Interventions
        interventions = (
            Intervention.objects
            .filter(user=user, created_at__gte=cutoff)
            .select_related("creditor")
            .order_by("-created_at")[:limit]
        )
        for i in interventions:
            feed.append({
                "type": "intervention",
                "category": "ai_action",
                "id": i.pk,
                "title": f"{i.get_strategy_display()} — {i.creditor.name if i.creditor else 'Unknown'}",
                "message": f"Status: {i.status}",
                "action_type": "view_intervention",
                "action_url": f"/interventions/{i.pk}/",
                "is_read": i.status not in ("pending", "approved"),
                "timestamp": i.created_at.isoformat(),
            })

        # Credit score changes
        score_changes = (
            CreditScore.objects
            .filter(user=user, fetched_at__gte=cutoff)
            .exclude(score_change=0)
            .order_by("-fetched_at")[:limit]
        )
        for s in score_changes:
            direction = "increased" if s.score_change > 0 else "decreased"
            feed.append({
                "type": "score_change",
                "category": "score_change",
                "id": s.pk,
                "title": f"Credit Score {direction} {abs(s.score_change):+d} to {s.score}",
                "message": f"Source: {s.get_source_display()}",
                "action_type": "view_score",
                "action_url": "/risk-monitoring/credit-scores/",
                "is_read": True,
                "timestamp": s.fetched_at.isoformat(),
            })

        # Risk alerts
        alerts = (
            RiskAlert.objects
            .filter(user=user, triggered_at__gte=cutoff)
            .order_by("-triggered_at")[:limit]
        )
        for a in alerts:
            feed.append({
                "type": "risk_alert",
                "category": "alert",
                "id": a.pk,
                "title": a.title,
                "message": a.message,
                "action_type": "view_alert",
                "action_url": f"/risk-monitoring/alerts/{a.pk}/",
                "is_read": a.status != "open",
                "timestamp": a.triggered_at.isoformat(),
            })

        # Sort by timestamp descending, trim to limit
        feed.sort(key=lambda x: x["timestamp"], reverse=True)
        feed = feed[:limit]

        return success({
            "items": feed,
            "count": len(feed),
        })


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  FINANCIAL OVERVIEW                                                      ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class FinancialOverviewView(APIView):
    """
    GET /api/v1/widgets/financial-overview/
    Financial health summary for the Activity screen header.
    Returns health score %, income, spending, savings stats.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        today = timezone.now().date()
        month_start = today.replace(day=1)

        # Income this month (credits)
        income_agg = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["credit", "transfer"],
                transaction_date__gte=month_start,
                status="posted",
            )
            .aggregate(total=Sum("amount"))
        )
        total_income = income_agg["total"] or Decimal("0")

        # Spending this month (debits + payments)
        spend_agg = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment", "fee"],
                transaction_date__gte=month_start,
                status="posted",
            )
            .aggregate(total=Sum("amount"))
        )
        total_spending = spend_agg["total"] or Decimal("0")

        net_saved = total_income - total_spending

        # Budget utilization as health %
        # If they have budgets, use budget utilization; otherwise use income vs spending ratio
        health_percent = 100.0
        if total_income > 0:
            utilization = float(total_spending / total_income * 100)
            health_percent = round(max(0, 100 - utilization), 1)

        # On-time payment rate
        total_dues = PaymentDue.objects.filter(account__user=user).count()
        paid_on_time = PaymentDue.objects.filter(
            account__user=user,
            status=PaymentDue.DueStatus.PAID,
        ).count()
        on_time_rate = (
            round(paid_on_time / total_dues * 100, 1) if total_dues > 0 else 100.0
        )

        return success({
            "health_percent": health_percent,
            "total_income": str(total_income),
            "total_spending": str(total_spending),
            "net_saved": str(net_saved),
            "on_time_rate": on_time_rate,
            "bills_count": total_dues,
            "period": month_start.isoformat(),
        })


class CreditFactorsView(APIView):
    """
    GET /api/v1/widgets/credit-factors/
    Credit factors breakdown for the Activity > Credits tab.
    Shows utilization, on-time payments, avg account age, etc.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.ai_engine.models import CreditReportPull

        # --- Total Utilization ---
        card_accounts = LinkedAccount.objects.filter(
            user=user,
            account_type=LinkedAccount.AccountType.CARD,
            status=LinkedAccount.LinkStatus.ACTIVE,
        )
        cards_data = []
        total_balance = Decimal("0")
        total_limit = Decimal("0")

        for card in card_accounts:
            limit = card.metadata.get("credit_limit", 0) if card.metadata else 0
            limit = Decimal(str(limit))
            cards_data.append({
                "account_id": card.pk,
                "display_name": card.display_name,
                "masked_number": card.masked_number,
                "balance": str(card.balance),
                "credit_limit": str(limit),
                "utilization": (
                    round(float(card.balance / limit * 100), 1)
                    if limit > 0 else 0.0
                ),
            })
            total_balance += card.balance
            total_limit += limit

        total_utilization = (
            round(float(total_balance / total_limit * 100), 1)
            if total_limit > 0 else 0.0
        )

        # --- On-time Payments ---
        total_payments = PaymentDue.objects.filter(account__user=user).count()
        missed_payments = PaymentDue.objects.filter(
            account__user=user,
            status__in=[PaymentDue.DueStatus.MISSED, PaymentDue.DueStatus.OVERDUE],
        ).count()
        on_time_count = total_payments - missed_payments

        # --- Average Account Age ---
        latest_pull = (
            CreditReportPull.objects
            .filter(user=user, status="success")
            .order_by("-pulled_at")
            .first()
        )
        avg_account_age_years = None
        oldest_account_date = None
        if latest_pull and latest_pull.oldest_account_date:
            from django.utils import timezone as tz
            age_days = (tz.now().date() - latest_pull.oldest_account_date).days
            avg_account_age_years = round(age_days / 365.25, 1)
            oldest_account_date = latest_pull.oldest_account_date.isoformat()

        # --- Hard Inquiries ---
        hard_inquiries = latest_pull.hard_inquiries if latest_pull else 0

        # --- Derogatory Marks ---
        derogatory_marks = latest_pull.derogatory_marks if latest_pull else 0

        return success({
            "total_utilization": total_utilization,
            "total_balance": str(total_balance),
            "total_credit_limit": str(total_limit),
            "cards": cards_data,
            "on_time_payments": on_time_count,
            "missed_payments": missed_payments,
            "total_payments": total_payments,
            "avg_account_age_years": avg_account_age_years,
            "oldest_account_date": oldest_account_date,
            "hard_inquiries": hard_inquiries,
            "derogatory_marks": derogatory_marks,
        })


class HubSummaryView(APIView):
    """
    GET /api/v1/widgets/hub/
    Hub profile summary: score, on-time rate, total saved, key stats.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.risk_monitoring.models import CreditScore
        from credit_clear.gamification.models import UserPointsBalance
        from credit_clear.credit_optimization.models import BureauDispute

        # Credit score
        latest_score = CreditScore.objects.filter(user=user).first()

        # On-time rate
        total_dues = PaymentDue.objects.filter(account__user=user).count()
        paid_on_time = PaymentDue.objects.filter(
            account__user=user, status=PaymentDue.DueStatus.PAID,
        ).count()
        on_time_rate = (
            round(paid_on_time / total_dues * 100, 1) if total_dues > 0 else 100.0
        )

        # Total saved (from bill negotiations + interventions)
        from credit_clear.credit_optimization.models import BillNegotiationResult
        savings_agg = (
            BillNegotiationResult.objects
            .filter(user=user, status="accepted")
            .aggregate(total=Sum("annual_savings"))
        )
        total_saved = savings_agg["total"] or Decimal("0")

        # Rewards points
        try:
            points = UserPointsBalance.objects.get(user=user)
            reward_points = points.total_points
        except UserPointsBalance.DoesNotExist:
            reward_points = 0

        # Linked accounts count
        linked_count = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        ).count()

        # Active disputes
        active_disputes = BureauDispute.objects.filter(
            case__user=user,
            status__in=["draft", "submitted", "in_review"],
        ).count()

        return success({
            "user_name": user.name,
            "email": user.email,
            "member_since": user.date_joined.strftime("%Y"),
            "credit_score": latest_score.score if latest_score else None,
            "credit_rating": latest_score.rating if latest_score else None,
            "on_time_rate": on_time_rate,
            "total_saved": str(total_saved),
            "reward_points": reward_points,
            "linked_accounts": linked_count,
            "active_disputes": active_disputes,
        })
