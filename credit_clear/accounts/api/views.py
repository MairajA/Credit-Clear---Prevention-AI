from __future__ import annotations

import logging

from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework.views import APIView

from datetime import timedelta

from django.db.models import Count
from django.db.models import Max
from django.db.models import Q
from django.db.models import Sum
from django.db.models.functions import TruncMonth

from credit_clear.accounts.models import DetectedSubscription
from credit_clear.accounts.models import FinancialInstitution
from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import NetWorthSnapshot
from credit_clear.accounts.models import PaymentDue
from credit_clear.accounts.models import Transaction
from credit_clear.users.api.views import _json_body
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import no_content
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from credit_clear.accounts.services import detect_subscriptions

from .serializers import AnalysisStatusSerializer
from .serializers import DetectedSubscriptionListSerializer
from .serializers import DetectedSubscriptionSerializer
from .serializers import ManualSubscriptionSerializer
from .serializers import SubscriptionDetectionResultSerializer
from .serializers import SubscriptionSummarySerializer
from .serializers import FinancialInstitutionSerializer
from .serializers import LinkedAccountCreateSerializer
from .serializers import LinkedAccountSerializer
from .serializers import ManualAccountSerializer
from .serializers import ManualBillSerializer
from .serializers import MerchantSpendingSerializer
from .serializers import PaymentDueSerializer
from .serializers import ScanResultSerializer
from .serializers import SpendingByCategorySerializer
from .serializers import SpendingInsightsSerializer
from .serializers import NetWorthSnapshotSerializer
from .serializers import NetWorthSummarySerializer
from .serializers import SpendingTrendSerializer
from .serializers import TransactionSerializer

logger = logging.getLogger(__name__)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  FINANCIAL INSTITUTIONS                                                  ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class InstitutionListView(APIView):
    """
    GET /api/v1/accounts/institutions/
    GET /api/v1/accounts/institutions/?q=chase

    Search supported financial institutions.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = FinancialInstitution.objects.filter(is_active=True)
        query = request.query_params.get("q", "").strip()
        if query:
            qs = qs.filter(name__icontains=query)
        qs = qs[:50]

        serializer = FinancialInstitutionSerializer(qs, many=True)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  ACCOUNT LINKING (Plaid flow)                                           ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class AccountLinkInitiateView(APIView):
    """
    POST /api/v1/accounts/link/initiate/
    Generate a Plaid link_token for the frontend.

    Request: { "institution_id": 1 }
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = LinkedAccountCreateSerializer(data=_json_body(request))
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        institution_id = serializer.validated_data["institution_id"]
        try:
            FinancialInstitution.objects.get(pk=institution_id, is_active=True)
        except FinancialInstitution.DoesNotExist:
            return not_found("Institution not found.")

        # In production: call Plaid API to generate link_token
        return success({
            "link_token": "link-sandbox-placeholder-token",
            "expiration": (timezone.now() + timezone.timedelta(hours=4)).isoformat(),
            "institution_id": institution_id,
        })


@method_decorator(csrf_exempt, name="dispatch")
class AccountLinkCompleteView(APIView):
    """
    POST /api/v1/accounts/link/complete/
    Exchange Plaid public_token after user completes Link.

    Request: { "public_token": "...", "institution_id": 1 }
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        body = _json_body(request)
        public_token = body.get("public_token")
        institution_id = body.get("institution_id")

        if not public_token or not institution_id:
            return validation_error({"public_token": ["Required."], "institution_id": ["Required."]})

        try:
            institution = FinancialInstitution.objects.get(pk=institution_id, is_active=True)
        except FinancialInstitution.DoesNotExist:
            return not_found("Institution not found.")

        # In production: exchange public_token via Plaid
        account = LinkedAccount.objects.create(
            user=user,
            institution=institution,
            account_type=LinkedAccount.AccountType.BANK,
            external_account_id=f"plaid_{public_token[:12]}",
            display_name=f"{institution.name} Account",
            masked_number="",
            status=LinkedAccount.LinkStatus.ACTIVE,
        )

        if user.onboarding_step in (
            user.OnboardingStep.REGISTERED,
            user.OnboardingStep.PHONE_VERIFIED,
        ):
            user.onboarding_step = user.OnboardingStep.ACCOUNTS_CONNECTED
            user.save(update_fields=["onboarding_step"])

        serializer = LinkedAccountSerializer(account)
        return created({
            "detail": f"{institution.name} connected successfully.",
            "account": serializer.data,
        })


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  LINKED ACCOUNTS                                                        ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class LinkedAccountListView(APIView):
    """
    GET /api/v1/accounts/linked/
    GET /api/v1/accounts/linked/?account_type=card
    GET /api/v1/accounts/linked/?status=active
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = LinkedAccount.objects.filter(user=user).select_related("institution")

        account_type = request.query_params.get("account_type")
        if account_type:
            qs = qs.filter(account_type=account_type)

        acct_status = request.query_params.get("status")
        if acct_status:
            qs = qs.filter(status=acct_status)

        serializer = LinkedAccountSerializer(qs, many=True)
        return success(serializer.data)


class LinkedAccountDetailView(APIView):
    """
    GET    /api/v1/accounts/linked/{id}/
    DELETE /api/v1/accounts/linked/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            account = LinkedAccount.objects.select_related("institution").get(pk=pk, user=user)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        serializer = LinkedAccountSerializer(account)
        return success(serializer.data)

    def delete(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err
        try:
            account = LinkedAccount.objects.get(pk=pk, user=user)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        account.status = LinkedAccount.LinkStatus.DISCONNECTED
        account.save(update_fields=["status"])
        return no_content()


@method_decorator(csrf_exempt, name="dispatch")
class ManualAccountCreateView(APIView):
    """
    POST /api/v1/accounts/linked/manual/
    Manually add a card.
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ManualAccountSerializer(data=_json_body(request))
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data
        try:
            institution = FinancialInstitution.objects.get(pk=data["institution_id"], is_active=True)
        except FinancialInstitution.DoesNotExist:
            return not_found("Institution not found.")

        account = LinkedAccount.objects.create(
            user=user,
            institution=institution,
            account_type=data["account_type"],
            external_account_id=f"manual_{user.id}_{timezone.now().timestamp():.0f}",
            display_name=data["display_name"],
            masked_number=data.get("masked_number", ""),
            balance=data.get("balance", 0),
            status=LinkedAccount.LinkStatus.ACTIVE,
        )
        result = LinkedAccountSerializer(account)
        return created(result.data)


@method_decorator(csrf_exempt, name="dispatch")
class AccountRefreshView(APIView):
    """
    POST /api/v1/accounts/linked/{id}/refresh/
    Force re-sync account data from Plaid.
    """

    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            account = LinkedAccount.objects.get(pk=pk, user=user, status=LinkedAccount.LinkStatus.ACTIVE)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        # In production: trigger Celery task
        logger.info("Account refresh requested for account %s", account.id)
        return success({"detail": "Account sync initiated."})


class AccountLinkStatusView(APIView):
    """
    GET /api/v1/accounts/linked/{id}/status/
    Poll the linking/verification status of an account.
    Used by the "Waiting for Verification" screen.
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            account = LinkedAccount.objects.select_related("institution").get(pk=pk, user=user)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        data = {
            "account_id": account.pk,
            "institution_name": account.institution.name,
            "status": account.status,
            "is_verified": account.status == LinkedAccount.LinkStatus.ACTIVE,
            "display_name": account.display_name,
            "account_type": account.account_type,
            "updated_at": account.updated_at.isoformat(),
        }
        return success(data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  CARDS CONFIRMATION                                                      ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class ConfirmCardsView(APIView):
    """
    POST /api/v1/accounts/cards/confirm/
    Confirm which detected cards to monitor.

    Request: { "card_ids": [1, 2, 3] }
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        body = _json_body(request)
        card_ids = body.get("card_ids", [])

        if card_ids:
            LinkedAccount.objects.filter(
                user=user, account_type=LinkedAccount.AccountType.CARD,
            ).exclude(pk__in=card_ids).update(status=LinkedAccount.LinkStatus.DISCONNECTED)

        if user.onboarding_step == user.OnboardingStep.ACCOUNTS_CONNECTED:
            user.onboarding_step = user.OnboardingStep.CARDS_CONFIRMED
            user.save(update_fields=["onboarding_step"])

        return success({"detail": "Cards confirmed.", "onboarding_step": user.onboarding_step})


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  BILLS / LOANS                                                          ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class AddBillView(APIView):
    """
    POST /api/v1/accounts/bills/add/
    Add a manual bill/loan (Vehicle Loan, Student Loan, Mortgage, etc.).
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ManualBillSerializer(data=_json_body(request))
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data
        institution, _ = FinancialInstitution.objects.get_or_create(
            provider_key=f"manual_{data['category']}",
            defaults={"name": data["creditor_name"], "is_active": True},
        )

        account = LinkedAccount.objects.create(
            user=user,
            institution=institution,
            account_type=LinkedAccount.AccountType.BILLER,
            external_account_id=f"bill_{user.id}_{data['category']}_{timezone.now().timestamp():.0f}",
            display_name=data["creditor_name"],
            status=LinkedAccount.LinkStatus.ACTIVE,
        )

        PaymentDue.objects.create(
            account=account,
            creditor_name=data["creditor_name"],
            amount_due=data["amount_due"],
            due_date=data["due_date"],
            status=PaymentDue.DueStatus.UPCOMING,
        )

        return created({
            "detail": f"{data['creditor_name']} added.",
            "account": LinkedAccountSerializer(account).data,
        })


@method_decorator(csrf_exempt, name="dispatch")
class SkipBillsView(APIView):
    """POST /api/v1/accounts/bills/skip/ — Skip the bills step during onboarding."""

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        if user.onboarding_step == user.OnboardingStep.CARDS_CONFIRMED:
            user.onboarding_step = user.OnboardingStep.BILLS_ADDED
            user.save(update_fields=["onboarding_step"])

        return success({"detail": "Bills step skipped.", "onboarding_step": user.onboarding_step})


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  TRANSACTIONS                                                           ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class TransactionListView(APIView):
    """
    GET /api/v1/accounts/transactions/
    GET /api/v1/accounts/transactions/?account=1
    GET /api/v1/accounts/transactions/?type=debit
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = Transaction.objects.filter(account__user=user).select_related("account")

        account_id = request.query_params.get("account")
        if account_id:
            qs = qs.filter(account_id=account_id)

        txn_type = request.query_params.get("type")
        if txn_type:
            qs = qs.filter(transaction_type=txn_type)

        qs = qs.order_by("-transaction_date")[:100]

        serializer = TransactionSerializer(qs, many=True)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  PAYMENT DUES                                                           ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class PaymentDueListView(APIView):
    """
    GET /api/v1/accounts/payment-dues/
    GET /api/v1/accounts/payment-dues/?status=upcoming
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = PaymentDue.objects.filter(account__user=user).select_related("account")
        due_status = request.query_params.get("status")
        if due_status:
            qs = qs.filter(status=due_status)
        qs = qs.order_by("due_date")

        serializer = PaymentDueSerializer(qs, many=True)
        return success(serializer.data)


class PaymentDueOverdueView(APIView):
    """GET /api/v1/accounts/payment-dues/overdue/"""

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = PaymentDue.objects.filter(
            account__user=user,
            status__in=[PaymentDue.DueStatus.OVERDUE, PaymentDue.DueStatus.MISSED],
        ).select_related("account").order_by("due_date")

        serializer = PaymentDueSerializer(qs, many=True)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  ANALYSIS STATUS & SCAN RESULTS                                         ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class AnalysisStatusView(APIView):
    """
    GET /api/v1/accounts/analysis/status/
    Credit picture analysis progress.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        has_bank = LinkedAccount.objects.filter(
            user=user, account_type=LinkedAccount.AccountType.BANK,
            status=LinkedAccount.LinkStatus.ACTIVE,
        ).exists()
        has_card = LinkedAccount.objects.filter(
            user=user, account_type=LinkedAccount.AccountType.CARD,
            status=LinkedAccount.LinkStatus.ACTIVE,
        ).exists()
        has_dues = PaymentDue.objects.filter(account__user=user).exists()
        has_transactions = Transaction.objects.filter(account__user=user).exists()

        from credit_clear.risk_monitoring.models import RiskScoreSnapshot
        from credit_clear.recovery_roadmap.models import RoadmapMilestone
        has_risk_score = RiskScoreSnapshot.objects.filter(user=user).exists()
        has_roadmap = RoadmapMilestone.objects.filter(user=user).exists()

        is_complete = all([has_bank, has_dues, has_risk_score, has_roadmap])

        data = {
            "bank_accounts_linked": has_bank,
            "credit_cards_synced": has_card,
            "payment_due_dates_mapped": has_dues,
            "transactions_analyzed": has_transactions,
            "risk_score_calculated": has_risk_score,
            "recovery_plan_generated": has_roadmap,
            "is_complete": is_complete,
        }
        serializer = AnalysisStatusSerializer(data)
        return success(serializer.data)


class ScanResultsView(APIView):
    """
    GET /api/v1/accounts/scan-results/
    Risk summary scan results.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        three_days = timezone.now().date() + timedelta(days=3)
        payments_at_risk = PaymentDue.objects.filter(
            account__user=user,
            status__in=[PaymentDue.DueStatus.UPCOMING, PaymentDue.DueStatus.OVERDUE],
            due_date__lte=three_days,
        ).count()

        credit_errors = 0
        estimated_min = 0
        estimated_max = 0
        try:
            from credit_clear.ai_engine.models import CreditAnalysis
            latest = CreditAnalysis.objects.filter(user=user).order_by("-generated_at").first()
            if latest and latest.improvement_opportunities:
                credit_errors = len(latest.improvement_opportunities) if isinstance(latest.improvement_opportunities, list) else 0
                estimated_min = latest.estimated_score_gain or 0
                estimated_max = int(estimated_min * 1.4) if estimated_min else 0
        except Exception:
            pass

        data = {
            "payments_at_risk": payments_at_risk,
            "credit_errors_detected": credit_errors,
            "estimated_score_boost_min": estimated_min,
            "estimated_score_boost_max": estimated_max,
        }
        serializer = ScanResultSerializer(data)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  SPENDING ANALYTICS                                                      ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class SpendingByCategoryView(APIView):
    """
    GET /api/v1/accounts/spending/by-category/
    Spending breakdown by category for a given period.

    Query params:
        months: number of months to look back (default 1)
        account: filter by account ID
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        months = min(int(request.query_params.get("months", 1)), 12)
        since = timezone.now().date() - timedelta(days=months * 30)

        qs = Transaction.objects.filter(
            account__user=user,
            transaction_type__in=[
                Transaction.TransactionType.DEBIT,
                Transaction.TransactionType.PAYMENT,
                Transaction.TransactionType.FEE,
            ],
            transaction_date__gte=since,
            status=Transaction.TransactionStatus.POSTED,
        )

        account_id = request.query_params.get("account")
        if account_id:
            qs = qs.filter(account_id=account_id)

        breakdown = (
            qs.values("category")
            .annotate(
                total_amount=Sum("amount"),
                transaction_count=Count("id"),
            )
            .order_by("-total_amount")
        )

        grand_total = sum(row["total_amount"] for row in breakdown if row["total_amount"])

        result = []
        for row in breakdown:
            cat = row["category"] or "Uncategorized"
            total = row["total_amount"] or 0
            pct = (total / grand_total * 100) if grand_total else 0
            result.append({
                "category": cat,
                "total_amount": total,
                "transaction_count": row["transaction_count"],
                "percentage": round(pct, 2),
            })

        serializer = SpendingByCategorySerializer(result, many=True)
        return success(serializer.data)


class SpendingTrendsView(APIView):
    """
    GET /api/v1/accounts/spending/trends/
    Monthly spending and income trends.

    Query params:
        months: number of months (default 6, max 24)
        account: filter by account ID
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        months = min(int(request.query_params.get("months", 6)), 24)
        since = timezone.now().date() - timedelta(days=months * 30)

        base_qs = Transaction.objects.filter(
            account__user=user,
            transaction_date__gte=since,
            status=Transaction.TransactionStatus.POSTED,
        )

        account_id = request.query_params.get("account")
        if account_id:
            base_qs = base_qs.filter(account_id=account_id)

        spending_types = [
            Transaction.TransactionType.DEBIT,
            Transaction.TransactionType.PAYMENT,
            Transaction.TransactionType.FEE,
        ]
        income_types = [
            Transaction.TransactionType.CREDIT,
        ]

        monthly_data = (
            base_qs
            .annotate(month=TruncMonth("transaction_date"))
            .values("month")
            .annotate(
                total_spent=Sum("amount", filter=Q(transaction_type__in=spending_types)),
                total_income=Sum("amount", filter=Q(transaction_type__in=income_types)),
                transaction_count=Count("id"),
            )
            .order_by("month")
        )

        result = []
        for row in monthly_data:
            spent = row["total_spent"] or 0
            income = row["total_income"] or 0
            result.append({
                "period": row["month"].strftime("%Y-%m"),
                "total_spent": spent,
                "total_income": income,
                "net": income - spent,
                "transaction_count": row["transaction_count"],
            })

        serializer = SpendingTrendSerializer(result, many=True)
        return success(serializer.data)


class MerchantSpendingView(APIView):
    """
    GET /api/v1/accounts/spending/by-merchant/
    Top merchants by spending.

    Query params:
        months: look-back period (default 3, max 12)
        limit: number of merchants (default 20, max 50)
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        months = min(int(request.query_params.get("months", 3)), 12)
        limit = min(int(request.query_params.get("limit", 20)), 50)
        since = timezone.now().date() - timedelta(days=months * 30)

        merchants = (
            Transaction.objects
            .filter(
                account__user=user,
                transaction_type__in=[
                    Transaction.TransactionType.DEBIT,
                    Transaction.TransactionType.PAYMENT,
                ],
                transaction_date__gte=since,
                status=Transaction.TransactionStatus.POSTED,
            )
            .exclude(merchant_name="")
            .values("merchant_name")
            .annotate(
                total_amount=Sum("amount"),
                transaction_count=Count("id"),
                last_transaction_date=Max("transaction_date"),
                is_recurring=Max("is_recurring"),  # True if any txn is recurring
            )
            .order_by("-total_amount")[:limit]
        )

        result = []
        for row in merchants:
            result.append({
                "merchant_name": row["merchant_name"],
                "total_amount": row["total_amount"] or 0,
                "transaction_count": row["transaction_count"],
                "last_transaction_date": row["last_transaction_date"],
                "is_recurring": bool(row["is_recurring"]),
            })

        serializer = MerchantSpendingSerializer(result, many=True)
        return success(serializer.data)


class SpendingInsightsView(APIView):
    """
    GET /api/v1/accounts/spending/insights/
    High-level spending insights comparing this month vs last month.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        today = timezone.now().date()
        this_month_start = today.replace(day=1)
        last_month_end = this_month_start - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)

        spending_types = [
            Transaction.TransactionType.DEBIT,
            Transaction.TransactionType.PAYMENT,
            Transaction.TransactionType.FEE,
        ]

        base_qs = Transaction.objects.filter(
            account__user=user,
            transaction_type__in=spending_types,
            status=Transaction.TransactionStatus.POSTED,
        )

        this_month_qs = base_qs.filter(transaction_date__gte=this_month_start)
        last_month_qs = base_qs.filter(
            transaction_date__gte=last_month_start,
            transaction_date__lte=last_month_end,
        )

        this_month_total = this_month_qs.aggregate(t=Sum("amount"))["t"] or 0
        last_month_total = last_month_qs.aggregate(t=Sum("amount"))["t"] or 0

        if last_month_total:
            mom_change = round(
                ((this_month_total - last_month_total) / last_month_total) * 100, 2,
            )
        else:
            mom_change = 0

        # Top category this month
        top_cat_row = (
            this_month_qs.values("category")
            .annotate(total=Sum("amount"))
            .order_by("-total")
            .first()
        )
        top_category = (top_cat_row["category"] or "Uncategorized") if top_cat_row else None

        # Top merchant this month
        top_merchant_row = (
            this_month_qs.exclude(merchant_name="")
            .values("merchant_name")
            .annotate(total=Sum("amount"))
            .order_by("-total")
            .first()
        )
        top_merchant = top_merchant_row["merchant_name"] if top_merchant_row else None

        # Recurring spend this month
        recurring_spend = (
            this_month_qs.filter(is_recurring=True)
            .aggregate(t=Sum("amount"))["t"]
        ) or 0

        # Category breakdown for this month
        breakdown = (
            this_month_qs.values("category")
            .annotate(total_amount=Sum("amount"), transaction_count=Count("id"))
            .order_by("-total_amount")
        )

        categories = []
        for row in breakdown:
            cat = row["category"] or "Uncategorized"
            total = row["total_amount"] or 0
            pct = (total / this_month_total * 100) if this_month_total else 0
            categories.append({
                "category": cat,
                "total_amount": total,
                "transaction_count": row["transaction_count"],
                "percentage": round(pct, 2),
            })

        data = {
            "total_spent_this_month": this_month_total,
            "total_spent_last_month": last_month_total,
            "month_over_month_change": mom_change,
            "top_category": top_category,
            "top_merchant": top_merchant,
            "recurring_spend": recurring_spend,
            "categories": categories,
        }
        serializer = SpendingInsightsSerializer(data)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  SUBSCRIPTIONS                                                           ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class SubscriptionListView(APIView):
    """
    GET /api/v1/accounts/subscriptions/
    List detected and tracked subscriptions.

    Query params: status, frequency
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            DetectedSubscription.objects
            .filter(user=user)
            .select_related("account")
            .order_by("-amount")
        )

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        frequency = request.query_params.get("frequency")
        if frequency:
            qs = qs.filter(frequency=frequency)

        serializer = DetectedSubscriptionListSerializer(qs[:100], many=True)
        return success(serializer.data)


class SubscriptionDetailView(APIView):
    """
    GET /api/v1/accounts/subscriptions/{id}/
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            sub = (
                DetectedSubscription.objects
                .select_related("account")
                .get(pk=pk, user=user)
            )
        except DetectedSubscription.DoesNotExist:
            return not_found("Subscription not found.")

        serializer = DetectedSubscriptionSerializer(sub)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class SubscriptionConfirmView(APIView):
    """
    PATCH /api/v1/accounts/subscriptions/{id}/confirm/
    Confirm a detected subscription as active (user acknowledges it).
    """

    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            sub = DetectedSubscription.objects.get(pk=pk, user=user)
        except DetectedSubscription.DoesNotExist:
            return not_found("Subscription not found.")

        if sub.status != DetectedSubscription.Status.DETECTED:
            from credit_clear.utils.response import error, CONFLICT
            return error(
                f"Subscription is already '{sub.status}'.",
                code=CONFLICT,
                status=409,
            )

        sub.status = DetectedSubscription.Status.ACTIVE
        sub.save(update_fields=["status"])

        serializer = DetectedSubscriptionSerializer(sub)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class SubscriptionDismissView(APIView):
    """
    PATCH /api/v1/accounts/subscriptions/{id}/dismiss/
    Dismiss a detected subscription (false positive).
    """

    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            sub = DetectedSubscription.objects.get(pk=pk, user=user)
        except DetectedSubscription.DoesNotExist:
            return not_found("Subscription not found.")

        if sub.status != DetectedSubscription.Status.DETECTED:
            from credit_clear.utils.response import error, CONFLICT
            return error(
                f"Only detected subscriptions can be dismissed.",
                code=CONFLICT,
                status=409,
            )

        sub.status = DetectedSubscription.Status.EXPIRED
        sub.save(update_fields=["status"])

        serializer = DetectedSubscriptionSerializer(sub)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class SubscriptionCreateManualView(APIView):
    """
    POST /api/v1/accounts/subscriptions/manual/
    Manually add a subscription the user wants to track.
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ManualSubscriptionSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data

        # Validate account ownership if provided
        account_id = data.get("account")
        if account_id:
            if not LinkedAccount.objects.filter(pk=account_id, user=user).exists():
                return not_found("Linked account not found.")

        sub = DetectedSubscription.objects.create(
            user=user,
            merchant_name=data["merchant_name"],
            amount=data["amount"],
            frequency=data["frequency"],
            category=data.get("category", ""),
            next_charge_date=data.get("next_charge_date"),
            account_id=account_id,
            notes=data.get("notes", ""),
            status=DetectedSubscription.Status.ACTIVE,
            is_manual=True,
            confidence_score=1.00,
        )

        result = DetectedSubscriptionSerializer(sub)
        return created(result.data)


@method_decorator(csrf_exempt, name="dispatch")
class SubscriptionDetectView(APIView):
    """
    POST /api/v1/accounts/subscriptions/detect/
    Trigger subscription detection scan across user's transactions.
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        stats = detect_subscriptions(user)

        serializer = SubscriptionDetectionResultSerializer(stats)
        return success(serializer.data)


class SubscriptionSummaryView(APIView):
    """
    GET /api/v1/accounts/subscriptions/summary/
    Overview of subscription costs.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        subs = DetectedSubscription.objects.filter(user=user).select_related("account")

        active = subs.filter(status=DetectedSubscription.Status.ACTIVE)
        detected = subs.filter(status=DetectedSubscription.Status.DETECTED)

        total_annual = active.aggregate(t=Sum("annual_cost"))["t"] or 0
        monthly_cost = round(total_annual / 12, 2) if total_annual else 0

        recently_detected = detected.order_by("-created_at")[:5]

        data = {
            "total_active": active.count(),
            "total_detected": detected.count(),
            "monthly_cost": monthly_cost,
            "annual_cost": total_annual,
            "recently_detected": DetectedSubscriptionListSerializer(
                recently_detected, many=True,
            ).data,
        }
        serializer = SubscriptionSummarySerializer(data)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  NET WORTH                                                               ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class NetWorthSnapshotCreateView(APIView):
    """
    POST /api/v1/accounts/net-worth/snapshot/
    Take a point-in-time snapshot of the user's net worth from linked accounts.
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from decimal import Decimal

        accounts = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        )

        asset_types = {
            LinkedAccount.AccountType.BANK,
            LinkedAccount.AccountType.INVESTMENT,
        }

        total_assets = Decimal("0")
        total_liabilities = Decimal("0")
        breakdown = {}

        for acct in accounts:
            entry = {
                "name": acct.display_name,
                "type": acct.account_type,
                "balance": str(acct.balance),
            }
            breakdown[str(acct.pk)] = entry

            if acct.account_type in asset_types:
                total_assets += acct.balance
            else:
                total_liabilities += abs(acct.balance)

        today = timezone.now().date()
        snapshot, _created = NetWorthSnapshot.objects.update_or_create(
            user=user,
            snapshot_date=today,
            defaults={
                "total_assets": total_assets,
                "total_liabilities": total_liabilities,
                "net_worth": total_assets - total_liabilities,
                "breakdown": breakdown,
            },
        )

        return created(NetWorthSnapshotSerializer(snapshot).data)


class NetWorthHistoryView(APIView):
    """
    GET /api/v1/accounts/net-worth/history/
    Query params: months (default 12)
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        months = int(request.query_params.get("months", 12))
        months = min(months, 60)

        cutoff = timezone.now().date() - timedelta(days=months * 30)
        snapshots = (
            NetWorthSnapshot.objects
            .filter(user=user, snapshot_date__gte=cutoff)
            .order_by("snapshot_date")
        )
        serializer = NetWorthSnapshotSerializer(snapshots, many=True)
        return success(serializer.data)


class NetWorthSummaryView(APIView):
    """
    GET /api/v1/accounts/net-worth/summary/
    Current net worth with 30-day change.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        from decimal import Decimal

        latest = (
            NetWorthSnapshot.objects
            .filter(user=user)
            .order_by("-snapshot_date")
            .first()
        )

        if not latest:
            return not_found("No net worth snapshots found. Create one first.")

        thirty_days_ago = latest.snapshot_date - timedelta(days=30)
        previous = (
            NetWorthSnapshot.objects
            .filter(user=user, snapshot_date__lte=thirty_days_ago)
            .order_by("-snapshot_date")
            .first()
        )

        previous_nw = previous.net_worth if previous else latest.net_worth
        change_30d = latest.net_worth - previous_nw
        change_pct = (
            round(float(change_30d / abs(previous_nw) * 100), 2)
            if previous_nw != 0
            else 0.0
        )

        data = {
            "current_net_worth": latest.net_worth,
            "total_assets": latest.total_assets,
            "total_liabilities": latest.total_liabilities,
            "change_30d": change_30d,
            "change_percent_30d": change_pct,
            "breakdown": latest.breakdown,
        }
        serializer = NetWorthSummarySerializer(data)
        return success(serializer.data)
