from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import OpenApiResponse
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.accounts.models import DetectedSubscription
from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import PaymentDue
from credit_clear.accounts.models import Transaction
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import success

from .serializers import FinancialOverviewResponseSerializer
from .serializers import HomeDashboardSerializer
from .serializers import UpcomingPaymentsResponseSerializer

logger = logging.getLogger(__name__)


def _risk_bucket(probability: float) -> str:
    """Mirrors the buckets used by risk_monitoring dashboard."""
    if probability >= 60:
        return "high"
    if probability >= 30:
        return "medium"
    return "low"


def _latest_risk_for_account(account_id: int | None) -> float:
    """Return missed-payment probability (0-100) for an account, 0 if unknown."""
    if account_id is None:
        return 0.0
    from credit_clear.risk_monitoring.models import RiskScoreSnapshot
    snap = (
        RiskScoreSnapshot.objects
        .filter(account_id=account_id)
        .order_by("-evaluated_at")
        .first()
    )
    return float(snap.missed_payment_probability) if snap else 0.0


# ═══════════════════════════════════════════════════════════════════════════
# QUICK WIDGETS
# ═══════════════════════════════════════════════════════════════════════════


class QuickBalanceWidget(APIView):
    @extend_schema(
        tags=["Widgets"],
        summary="Compact balance overview",
        responses={200: OpenApiResponse(description="total_balance + total_available + account_count + updated_at")},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        accounts = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        )
        total_balance = Decimal("0")
        total_available = Decimal("0")
        for acct in accounts:
            total_balance += acct.balance
            total_available += acct.available_balance

        return success({
            "total_balance": str(total_balance),
            "total_available": str(total_available),
            "account_count": accounts.count(),
            "updated_at": timezone.now().isoformat(),
        })


class UpcomingBillsWidget(APIView):
    @extend_schema(
        tags=["Widgets"],
        summary="Next 5 upcoming bills",
        responses={200: OpenApiResponse(description="bills[] + total_due + count")},
    )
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
            "total_due": str(sum(b.amount_due for b in bills)),
            "count": len(items),
        })


class MonthlySpendWidget(APIView):
    @extend_schema(
        tags=["Widgets"],
        summary="Current-month spending summary",
        responses={200: OpenApiResponse(description="total_spent + last_month_total + daily_average + projected_total + days_elapsed + days_in_month")},
    )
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
            .aggregate(total_spent=Sum("amount"))
        )
        total_spent = spending["total_spent"] or Decimal("0")

        last_month_end = month_start - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        last_month_total = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment"],
                transaction_date__gte=last_month_start,
                transaction_date__lte=last_month_end,
                status="posted",
            )
            .aggregate(total_spent=Sum("amount"))["total_spent"]
        ) or Decimal("0")

        days_in_month = (month_start.replace(
            month=month_start.month % 12 + 1, day=1,
        ) - month_start).days
        daily_average = round(total_spent / today.day, 2) if today.day > 0 else Decimal("0")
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
    @extend_schema(
        tags=["Widgets"],
        summary="Latest credit score for widget",
        responses={200: OpenApiResponse(description="score + rating + change + source + updated_at")},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.risk_monitoring.models import CreditScore
        latest = CreditScore.objects.filter(user=user).order_by("-fetched_at").first()
        if not latest:
            return success({"score": None, "rating": None, "change": None, "updated_at": None})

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
    @extend_schema(
        tags=["Widgets"],
        summary="All-in-one mobile widget payload",
        responses={200: OpenApiResponse(description="total_balance + upcoming_bills_7d + monthly_spend + credit_score + credit_rating + snapshot_at")},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.risk_monitoring.models import CreditScore

        accounts = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        )
        total_balance = sum(a.balance for a in accounts) if accounts.exists() else Decimal("0")

        today = timezone.now().date()
        upcoming_count = PaymentDue.objects.filter(
            account__user=user,
            status=PaymentDue.DueStatus.UPCOMING,
            due_date__gte=today,
            due_date__lte=today + timedelta(days=7),
        ).count()

        month_start = today.replace(day=1)
        monthly_spend = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment"],
                transaction_date__gte=month_start,
                status="posted",
            )
            .aggregate(total=Sum("amount"))["total"]
        ) or Decimal("0")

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


# ═══════════════════════════════════════════════════════════════════════════
# HOME DASHBOARD (heavy aggregation endpoint)
# ═══════════════════════════════════════════════════════════════════════════


class HomeDashboardView(APIView):
    """Single payload for the Home screen."""

    @extend_schema(
        tags=["Widgets — Home"],
        summary="Unified Home screen payload",
        responses={200: HomeDashboardSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.ai_engine.models import RecoveryPlan
        from credit_clear.interventions.models import Intervention
        from credit_clear.notifications.models import Notification
        from credit_clear.risk_monitoring.models import CreditScore
        from credit_clear.risk_monitoring.models import RiskAlert
        from credit_clear.risk_monitoring.models import RiskScoreSnapshot

        today = timezone.now().date()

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

        month_start = today.replace(day=1)
        monthly_spend = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment"],
                transaction_date__gte=month_start,
                status="posted",
            )
            .aggregate(total=Sum("amount"))["total"]
        ) or Decimal("0")

        unread_notifs = Notification.objects.filter(
            user=user, channel="in_app", status__in=["queued", "sent"],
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


# ═══════════════════════════════════════════════════════════════════════════
# UPCOMING PAYMENTS (tabbed list — Screen: Home 'Upcoming Payments')
# ═══════════════════════════════════════════════════════════════════════════


class UpcomingPaymentsView(APIView):
    """
    Aggregated upcoming payments for the Home screen's tabbed section.

    `tab` chooses what to include:
      - all (default) → bills + rents + subscriptions
      - bills → PaymentDue rows where creditor is not a rent biller
      - rents → PaymentDue rows tagged as rent (matches 'rent' in creditor_name)
      - subscriptions → DetectedSubscription rows
    """

    @extend_schema(
        tags=["Widgets — Home"],
        summary="Tabbed upcoming payments (Rents/Bills/Subscriptions) with risk %",
        parameters=[
            OpenApiParameter(
                name="tab",
                required=False,
                type=str,
                description="all | rents | bills | subscriptions (default 'all')",
            ),
            OpenApiParameter(
                name="window_days",
                required=False,
                type=int,
                description="Look-ahead window in days (default 21, max 60)",
            ),
        ],
        responses={200: UpcomingPaymentsResponseSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        tab = request.query_params.get("tab", "all").lower()
        if tab not in {"all", "rents", "bills", "subscriptions"}:
            tab = "all"
        window_days = min(int(request.query_params.get("window_days", 21)), 60)

        today = timezone.now().date()
        horizon = today + timedelta(days=window_days)

        items: list[dict] = []

        if tab in ("all", "bills", "rents"):
            dues = (
                PaymentDue.objects
                .filter(
                    account__user=user,
                    status=PaymentDue.DueStatus.UPCOMING,
                    due_date__gte=today,
                    due_date__lte=horizon,
                )
                .select_related("account")
                .order_by("due_date")
            )
            for due in dues:
                is_rent = "rent" in due.creditor_name.lower()
                kind = "rent" if is_rent else "bill"
                if tab == "bills" and is_rent:
                    continue
                if tab == "rents" and not is_rent:
                    continue
                prob = _latest_risk_for_account(due.account_id)
                items.append({
                    "item_id": due.pk,
                    "kind": kind,
                    "creditor_name": due.creditor_name,
                    "amount_due": due.amount_due,
                    "due_date": due.due_date,
                    "risk_percent": int(round(prob)),
                    "risk_bucket": _risk_bucket(prob),
                    "account_id": due.account_id,
                    "account_name": due.account.display_name if due.account_id else None,
                    "auto_pay_enabled": due.auto_pay_enabled,
                })

        if tab in ("all", "subscriptions"):
            subs = (
                DetectedSubscription.objects
                .filter(
                    user=user,
                    status__in=[
                        DetectedSubscription.Status.ACTIVE,
                        DetectedSubscription.Status.DETECTED,
                    ],
                    next_charge_date__isnull=False,
                    next_charge_date__gte=today,
                    next_charge_date__lte=horizon,
                )
                .select_related("account")
                .order_by("next_charge_date")
            )
            for sub in subs:
                prob = _latest_risk_for_account(sub.account_id)
                items.append({
                    "item_id": sub.pk,
                    "kind": "subscription",
                    "creditor_name": sub.merchant_name,
                    "amount_due": sub.amount,
                    "due_date": sub.next_charge_date,
                    "risk_percent": int(round(prob)),
                    "risk_bucket": _risk_bucket(prob),
                    "account_id": sub.account_id,
                    "account_name": sub.account.display_name if sub.account_id else None,
                    "auto_pay_enabled": False,
                })

        items.sort(key=lambda x: x["due_date"])

        return success(UpcomingPaymentsResponseSerializer({
            "tab": tab,
            "window_days": window_days,
            "items": items,
        }).data)


# ═══════════════════════════════════════════════════════════════════════════
# ACTIVITY FEED (unchanged — just decorated)
# ═══════════════════════════════════════════════════════════════════════════


class ActivityFeedView(APIView):
    @extend_schema(
        tags=["Widgets — Activity"],
        summary="Unified activity timeline (notifications + interventions + score changes + alerts)",
        responses={200: OpenApiResponse(description="items[] (mixed type/category) + count")},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.interventions.models import Intervention
        from credit_clear.notifications.models import Notification
        from credit_clear.risk_monitoring.models import CreditScore
        from credit_clear.risk_monitoring.models import RiskAlert

        limit = min(int(request.query_params.get("limit", 30)), 50)
        cutoff = timezone.now() - timedelta(days=30)
        feed: list[dict] = []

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

        feed.sort(key=lambda x: x["timestamp"], reverse=True)
        feed = feed[:limit]
        return success({"items": feed, "count": len(feed)})


def _parse_month_param(value: str | None) -> tuple:
    """Return (month_start, month_end) date pair for a YYYY-MM string.
    Falls back to the current calendar month when value is None/invalid.
    """
    today = timezone.now().date()
    default_start = today.replace(day=1)
    if not value:
        end = today
        return default_start, end

    try:
        year_str, month_str = value.split("-")
        year, month = int(year_str), int(month_str)
        if not (1 <= month <= 12):
            return default_start, today
    except (ValueError, AttributeError):
        return default_start, today

    from calendar import monthrange
    start = today.replace(year=year, month=month, day=1)
    last_day = monthrange(year, month)[1]
    end = start.replace(day=last_day)
    return start, end


def _savings_rating(income: Decimal, saved: Decimal) -> str:
    """Map savings ratio → qualitative label shown on the Transactions tab."""
    if income <= 0:
        return "Fair" if saved >= 0 else "Poor"
    ratio = float(saved / income)
    if ratio >= 0.30:
        return "Excellent"
    if ratio >= 0.15:
        return "Good"
    if ratio >= 0:
        return "Fair"
    return "Poor"


_MONTH_NAMES = [
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


class FinancialOverviewView(APIView):
    """
    Activity screen header. Backs the 77% donut + Bills/Cards/Loans/Others
    breakdown and the Spent / Income / Saved cards on the Transactions tab.
    """

    @extend_schema(
        tags=["Widgets — Activity"],
        summary="Financial overview with month picker + account-type donut breakdown",
        parameters=[
            OpenApiParameter(
                name="month",
                required=False,
                type=str,
                description="YYYY-MM (e.g. 2026-04). Defaults to current month.",
            ),
        ],
        responses={200: FinancialOverviewResponseSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        month_param = request.query_params.get("month")
        month_start, month_end = _parse_month_param(month_param)

        # Income / spending within the selected month
        in_month = {
            "account__user": user,
            "transaction_date__gte": month_start,
            "transaction_date__lte": month_end,
            "status": "posted",
        }
        total_income = (
            Transaction.objects.filter(
                **in_month,
                transaction_type__in=["credit", "transfer"],
            ).aggregate(total=Sum("amount"))["total"]
        ) or Decimal("0")
        total_spending = (
            Transaction.objects.filter(
                **in_month,
                transaction_type__in=["debit", "payment", "fee"],
            ).aggregate(total=Sum("amount"))["total"]
        ) or Decimal("0")
        net_saved = total_income - total_spending

        # Previous-month spending for the '+12%' MoM badge
        prev_end = month_start - timedelta(days=1)
        prev_start = prev_end.replace(day=1)
        prev_spending = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=["debit", "payment", "fee"],
                transaction_date__gte=prev_start,
                transaction_date__lte=prev_end,
                status="posted",
            )
            .aggregate(total=Sum("amount"))["total"]
        ) or Decimal("0")
        if prev_spending > 0:
            mom_change = round(float((total_spending - prev_spending) / prev_spending * 100), 1)
        else:
            mom_change = 0.0

        # Donut centre %: income utilisation
        health_percent = 100.0
        if total_income > 0:
            utilization = float(total_spending / total_income * 100)
            health_percent = round(max(0, 100 - utilization), 1)

        # On-time payment rate
        total_dues = PaymentDue.objects.filter(account__user=user).count()
        paid_on_time = PaymentDue.objects.filter(
            account__user=user, status=PaymentDue.DueStatus.PAID,
        ).count()
        on_time_rate = round(paid_on_time / total_dues * 100, 1) if total_dues > 0 else 100.0

        # Donut breakdown: sum of upcoming dues per account type
        upcoming_dues = (
            PaymentDue.objects
            .filter(
                account__user=user,
                status=PaymentDue.DueStatus.UPCOMING,
                due_date__gte=month_start,
                due_date__lte=month_end,
            )
            .select_related("account")
        )
        breakdown = {
            "bills": Decimal("0"),
            "cards": Decimal("0"),
            "loans": Decimal("0"),
            "others": Decimal("0"),
        }
        for due in upcoming_dues:
            atype = due.account.account_type
            if atype == LinkedAccount.AccountType.CARD:
                breakdown["cards"] += due.amount_due
            elif atype == LinkedAccount.AccountType.LOAN:
                breakdown["loans"] += due.amount_due
            elif atype == LinkedAccount.AccountType.BILLER:
                breakdown["bills"] += due.amount_due
            else:
                breakdown["others"] += due.amount_due
        breakdown["total"] = (
            breakdown["bills"] + breakdown["cards"] + breakdown["loans"] + breakdown["others"]
        )

        return success(FinancialOverviewResponseSerializer({
            "period": month_start.isoformat(),
            "month_label": _MONTH_NAMES[month_start.month],
            "health_percent": health_percent,
            "total_income": total_income,
            "total_spending": total_spending,
            "spending_mom_change_percent": mom_change,
            "net_saved": net_saved,
            "savings_rating": _savings_rating(total_income, net_saved),
            "on_time_rate": on_time_rate,
            "bills_count": total_dues,
            "breakdown_by_account_type": breakdown,
        }).data)


class CreditFactorsView(APIView):
    @extend_schema(
        tags=["Widgets — Activity"],
        summary="Credit factors breakdown",
        responses={200: OpenApiResponse(description="utilization + on-time + avg_account_age + inquiries + derogatory_marks + cards[]")},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.ai_engine.models import CreditReportPull

        card_accounts = LinkedAccount.objects.filter(
            user=user,
            account_type=LinkedAccount.AccountType.CARD,
            status=LinkedAccount.LinkStatus.ACTIVE,
        )
        cards_data = []
        total_balance = Decimal("0")
        total_limit = Decimal("0")

        for card in card_accounts:
            limit = card.credit_limit or Decimal("0")
            cards_data.append({
                "account_id": card.pk,
                "display_name": card.display_name,
                "masked_number": card.masked_number,
                "balance": str(card.balance),
                "credit_limit": str(limit),
                "utilization": (
                    round(float(card.balance / limit * 100), 1) if limit > 0 else 0.0
                ),
            })
            total_balance += card.balance
            total_limit += limit

        total_utilization = (
            round(float(total_balance / total_limit * 100), 1) if total_limit > 0 else 0.0
        )

        total_payments = PaymentDue.objects.filter(account__user=user).count()
        missed_payments = PaymentDue.objects.filter(
            account__user=user,
            status__in=[PaymentDue.DueStatus.MISSED, PaymentDue.DueStatus.OVERDUE],
        ).count()
        on_time_count = total_payments - missed_payments

        latest_pull = (
            CreditReportPull.objects
            .filter(user=user, status="success")
            .order_by("-pulled_at")
            .first()
        )
        avg_account_age_years = None
        oldest_account_date = None
        if latest_pull and latest_pull.oldest_account_date:
            age_days = (timezone.now().date() - latest_pull.oldest_account_date).days
            avg_account_age_years = round(age_days / 365.25, 1)
            oldest_account_date = latest_pull.oldest_account_date.isoformat()

        hard_inquiries = latest_pull.hard_inquiries if latest_pull else 0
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


# Cashback conversion rate. 100 points → $1 cashback.
# Keep this in one place so the redeem endpoint stays in sync.
POINTS_PER_DOLLAR = 100


class HubSummaryView(APIView):
    @extend_schema(
        tags=["Widgets — Hub"],
        summary="Hub profile summary (Joe wallace card + score/protection/saved/links/disputes/rewards)",
        responses={200: OpenApiResponse(description="user_name + credit_score + protection_percent + savings_rating + redeemable_cashback + linked_accounts + active_disputes")},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from credit_clear.ai_engine.models import RecoveryPlan
        from credit_clear.credit_optimization.models import BillNegotiationResult
        from credit_clear.credit_optimization.models import BureauDispute
        from credit_clear.gamification.models import UserPointsBalance
        from credit_clear.risk_monitoring.models import CreditScore

        # ── Credit score + percent change vs the previous reading ─────────
        latest_score = CreditScore.objects.filter(user=user).first()
        score_change_percent: float | None = None
        if latest_score and latest_score.score_change and latest_score.score - latest_score.score_change > 0:
            previous = latest_score.score - latest_score.score_change
            score_change_percent = round(latest_score.score_change / previous * 100, 1)

        # ── On-time rate (for the lifetime, used by the badge logic too) ──
        total_dues = PaymentDue.objects.filter(account__user=user).count()
        paid_on_time = PaymentDue.objects.filter(
            account__user=user, status=PaymentDue.DueStatus.PAID,
        ).count()
        on_time_rate = round(paid_on_time / total_dues * 100, 1) if total_dues > 0 else 100.0

        # ── Protection %: share of upcoming bills covered by auto-pay or
        # an active AI intervention. 100% means nothing is at risk. ────────
        today = timezone.now().date()
        upcoming_qs = PaymentDue.objects.filter(
            account__user=user,
            status=PaymentDue.DueStatus.UPCOMING,
            due_date__gte=today,
        )
        upcoming_total = upcoming_qs.count()
        if upcoming_total == 0:
            protection_percent = 100.0
        else:
            covered_by_auto_pay = upcoming_qs.filter(auto_pay_enabled=True).count()
            active_plans = RecoveryPlan.objects.filter(
                user=user, status=RecoveryPlan.PlanStatus.ACTIVE,
            )
            covered_due_ids = set(active_plans.values_list("target_payment_due_id", flat=True))
            covered_account_ids = set(active_plans.values_list("target_account_id", flat=True))
            ai_covered = upcoming_qs.exclude(auto_pay_enabled=True).filter(
                Q(pk__in=covered_due_ids) | Q(account_id__in=covered_account_ids),
            ).count()
            protection_percent = round((covered_by_auto_pay + ai_covered) / upcoming_total * 100, 1)

        # ── Total saved + qualitative label ───────────────────────────────
        total_saved = (
            BillNegotiationResult.objects
            .filter(user=user, status="accepted")
            .aggregate(total=Sum("annual_savings"))["total"]
        ) or Decimal("0")

        savings_rating = _saved_rating_for_hub(total_saved)

        # ── Points + redeemable cashback ──────────────────────────────────
        try:
            points = UserPointsBalance.objects.get(user=user)
            reward_points = points.total_points
        except UserPointsBalance.DoesNotExist:
            reward_points = 0
        redeemable_cashback = round(reward_points / POINTS_PER_DOLLAR, 2)

        linked_count = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        ).count()
        active_disputes = BureauDispute.objects.filter(
            case__user=user, status__in=["draft", "submitted", "in_review"],
        ).count()

        return success({
            "user_name": user.name,
            "email": user.email,
            "member_since": user.date_joined.strftime("%Y"),
            "credit_score": latest_score.score if latest_score else None,
            "credit_rating": latest_score.rating if latest_score else None,
            "credit_score_change_percent": score_change_percent,
            "protection_percent": protection_percent,
            "on_time_rate": on_time_rate,
            "total_saved": str(total_saved),
            "savings_rating": savings_rating,
            "reward_points": reward_points,
            "redeemable_cashback": redeemable_cashback,
            "linked_accounts": linked_count,
            "active_disputes": active_disputes,
        })


def _saved_rating_for_hub(saved: Decimal) -> str:
    """Map the lifetime saved amount to the Hub's 'Good'/'Great' chip."""
    amt = float(saved)
    if amt >= 1500:
        return "Excellent"
    if amt >= 500:
        return "Good"
    if amt >= 100:
        return "Fair"
    return "Just starting"
