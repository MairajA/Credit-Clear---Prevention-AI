from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count
from django.db.models import Max
from django.db.models import Q
from django.db.models import Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import OpenApiResponse
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.accounts.models import DetectedSubscription
from credit_clear.accounts.models import FinancialInstitution
from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import NetWorthSnapshot
from credit_clear.accounts.models import PaymentDue
from credit_clear.accounts.models import Transaction
from credit_clear.accounts.services import detect_subscriptions
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import DetailResponseSerializer
from credit_clear.utils.response import created
from credit_clear.utils.response import error
from credit_clear.utils.response import no_content
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import BILL_CATEGORY_CHOICES
from .serializers import AnalysisStatusSerializer
from .serializers import BillCategorySerializer
from .serializers import ConfirmCardsSerializer
from .serializers import ConfirmLinkedAccountsSerializer
from .serializers import DetectedSubscriptionListSerializer
from .serializers import DetectedSubscriptionSerializer
from .serializers import FinancialInstitutionSerializer
from .serializers import LinkedAccountCreateSerializer
from .serializers import LinkedAccountSerializer
from .serializers import ManualAccountSerializer
from .serializers import ManualBillSerializer
from .serializers import ManualSubscriptionSerializer
from .serializers import MerchantSpendingSerializer
from .serializers import NetWorthSnapshotSerializer
from .serializers import NetWorthSummarySerializer
from .serializers import PaymentDueSerializer
from .serializers import PlaidPublicTokenSerializer
from .serializers import ScanResultSerializer
from .serializers import SpendingByCategorySerializer
from .serializers import SpendingInsightsSerializer
from .serializers import SpendingTrendSerializer
from .serializers import SubscriptionDetectionResultSerializer
from .serializers import SubscriptionSummarySerializer
from .serializers import TransactionSerializer

logger = logging.getLogger(__name__)


# Bill categories shown on the "Any loans or regular bills?" screen.
# Single source of truth — also drives the ManualBillSerializer choices.
BILL_CATEGORIES_META = [
    {
        "key": "vehicle_loan",
        "label": "Vehicle Loans",
        "sample_creditors": ["Toyota Financial", "Ford Credit", "Honda Financial"],
        "icon": "car",
    },
    {
        "key": "student_loan",
        "label": "Student Loan",
        "sample_creditors": ["Navient", "Nelnet", "FedLoans", "Sallie Mae"],
        "icon": "graduation-cap",
    },
    {
        "key": "mortgage",
        "label": "Mortgage",
        "sample_creditors": ["Wells Fargo", "Rocket Mortgage", "Chase Home Lending"],
        "icon": "home",
    },
    {
        "key": "phone_utilities",
        "label": "Phone & Utilities",
        "sample_creditors": ["AT&T", "Verizon", "Comcast", "T-Mobile"],
        "icon": "wifi",
    },
    {
        "key": "medical",
        "label": "Medical bills",
        "sample_creditors": ["Hospital", "Clinic", "Lab"],
        "icon": "stethoscope",
    },
]


# ═══════════════════════════════════════════════════════════════════════════
# INSTITUTIONS — Screen: Connect Bank
# ═══════════════════════════════════════════════════════════════════════════


class InstitutionListView(APIView):
    """Search financial institutions; supports a popular-banks filter."""

    @extend_schema(
        tags=["Accounts — Institutions"],
        summary="Search/list financial institutions",
        parameters=[
            OpenApiParameter(name="q", required=False, type=str, description="Search by bank name"),
            OpenApiParameter(name="popular", required=False, type=bool, description="Filter to popular banks"),
        ],
        responses={200: FinancialInstitutionSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = FinancialInstitution.objects.filter(is_active=True)
        query = request.query_params.get("q", "").strip()
        if query:
            qs = qs.filter(name__icontains=query)

        popular_param = request.query_params.get("popular")
        if popular_param and popular_param.lower() in ("true", "1", "yes"):
            qs = qs.filter(is_popular=True)

        return success(FinancialInstitutionSerializer(qs[:50], many=True).data)


# ═══════════════════════════════════════════════════════════════════════════
# ACCOUNT LINKING (Plaid flow) — Screens: Connect Bank → Sign in to Chase → Connected
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class AccountLinkInitiateView(APIView):
    @extend_schema(
        tags=["Accounts — Linking"],
        summary="Generate a Plaid link_token for the frontend",
        request=LinkedAccountCreateSerializer,
        responses={200: OpenApiResponse(description="link_token + expiration + institution_id")},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = LinkedAccountCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        institution_id = serializer.validated_data["institution_id"]
        try:
            FinancialInstitution.objects.get(pk=institution_id, is_active=True)
        except FinancialInstitution.DoesNotExist:
            return not_found("Institution not found.")

        # TODO(integration): call Plaid /link/token/create.
        return success({
            "link_token": "link-sandbox-placeholder-token",
            "expiration": (timezone.now() + timedelta(hours=4)).isoformat(),
            "institution_id": institution_id,
        })


@method_decorator(csrf_exempt, name="dispatch")
class AccountLinkCompleteView(APIView):
    """
    Exchange the Plaid public_token. Returns **all** accounts the user just
    connected (e.g. Checking + Savings + any cards) so the frontend can show
    the "We found N accounts" screen and ask the user which to monitor.
    """

    @extend_schema(
        tags=["Accounts — Linking"],
        summary="Exchange Plaid public_token; returns the list of discovered accounts",
        request=PlaidPublicTokenSerializer,
        responses={201: LinkedAccountSerializer(many=True)},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = PlaidPublicTokenSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        public_token = serializer.validated_data["public_token"]
        institution_id = serializer.validated_data["institution_id"]

        try:
            institution = FinancialInstitution.objects.get(pk=institution_id, is_active=True)
        except FinancialInstitution.DoesNotExist:
            return not_found("Institution not found.")

        # TODO(integration): exchange public_token via Plaid /item/public_token/exchange,
        # then /accounts/get to discover what the user has at this institution.
        # For now we mock a typical Chase response: 1 checking, 1 savings.
        discovered = _mock_discovered_accounts_for(institution)

        token_suffix = public_token[-8:] if len(public_token) >= 8 else public_token
        accounts: list[LinkedAccount] = []
        with transaction.atomic():
            for idx, mock in enumerate(discovered):
                acct, _was_created = LinkedAccount.objects.update_or_create(
                    user=user,
                    external_account_id=f"plaid_{token_suffix}_{idx}",
                    defaults={
                        "institution": institution,
                        "account_type": mock["account_type"],
                        "display_name": mock["display_name"],
                        "masked_number": mock["masked_number"],
                        "balance": mock["balance"],
                        "available_balance": mock["available_balance"],
                        "credit_limit": mock.get("credit_limit", 0),
                        "available_credit": mock.get("available_credit", 0),
                        "status": LinkedAccount.LinkStatus.ACTIVE,
                    },
                )
                accounts.append(acct)

        if user.onboarding_step in (
            user.OnboardingStep.REGISTERED,
            user.OnboardingStep.PHONE_VERIFIED,
        ):
            user.onboarding_step = user.OnboardingStep.ACCOUNTS_CONNECTED
            user.save(update_fields=["onboarding_step"])

        return created({
            "detail": f"{institution.name} connected successfully.",
            "institution": FinancialInstitutionSerializer(institution).data,
            "accounts": LinkedAccountSerializer(accounts, many=True).data,
            "discovered_count": len(accounts),
        })


def _mock_discovered_accounts_for(institution: FinancialInstitution) -> list[dict]:
    """Mock Plaid /accounts/get response — replaced when Plaid is wired."""
    return [
        {
            "account_type": LinkedAccount.AccountType.BANK,
            "display_name": f"{institution.name} Checking",
            "masked_number": "4521",
            "balance": Decimal("2340.55"),
            "available_balance": Decimal("2340.55"),
        },
        {
            "account_type": LinkedAccount.AccountType.BANK,
            "display_name": f"{institution.name} Savings",
            "masked_number": "8834",
            "balance": Decimal("8120.00"),
            "available_balance": Decimal("8120.00"),
        },
    ]


# ═══════════════════════════════════════════════════════════════════════════
# LINKED ACCOUNTS — Screen: List of Connected Banks
# ═══════════════════════════════════════════════════════════════════════════


class LinkedAccountListView(APIView):
    @extend_schema(
        tags=["Accounts — Linked"],
        summary="List the user's linked accounts",
        parameters=[
            OpenApiParameter(name="account_type", required=False, type=str, description="bank/card/loan/biller/investment"),
            OpenApiParameter(name="status", required=False, type=str),
            OpenApiParameter(name="is_primary", required=False, type=bool, description="Filter to primary accounts (Credits tab card)"),
        ],
        responses={200: LinkedAccountSerializer(many=True)},
    )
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

        is_primary = request.query_params.get("is_primary")
        if is_primary and is_primary.lower() in ("true", "1", "yes"):
            qs = qs.filter(is_primary=True)
        elif is_primary and is_primary.lower() in ("false", "0", "no"):
            qs = qs.filter(is_primary=False)

        qs = qs.order_by("-is_primary", "-updated_at")
        return success(LinkedAccountSerializer(qs, many=True).data)


class LinkedAccountDetailView(APIView):
    @extend_schema(
        tags=["Accounts — Linked"],
        summary="Retrieve a single linked account",
        responses={200: LinkedAccountSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            account = LinkedAccount.objects.select_related("institution").get(pk=pk, user=user)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        return success(LinkedAccountSerializer(account).data)

    @extend_schema(
        tags=["Accounts — Linked"],
        summary="Disconnect a linked account",
        responses={204: None},
    )
    def delete(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err
        try:
            account = LinkedAccount.objects.get(pk=pk, user=user)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        account.status = LinkedAccount.LinkStatus.DISCONNECTED
        account.is_primary = False
        account.save(update_fields=["status", "is_primary"])
        return no_content()


@method_decorator(csrf_exempt, name="dispatch")
class ManualAccountCreateView(APIView):
    @extend_schema(
        tags=["Accounts — Linked"],
        summary="Manually add an account (card / bank / etc.)",
        request=ManualAccountSerializer,
        responses={201: LinkedAccountSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ManualAccountSerializer(data=request.data)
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
        return created(LinkedAccountSerializer(account).data)


@method_decorator(csrf_exempt, name="dispatch")
class AccountRefreshView(APIView):
    @extend_schema(
        tags=["Accounts — Linked"],
        summary="Force a refresh/sync from Plaid",
        request=None,
        responses={200: DetailResponseSerializer},
    )
    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            account = LinkedAccount.objects.get(pk=pk, user=user, status=LinkedAccount.LinkStatus.ACTIVE)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        # TODO(integration): dispatch Celery task to call Plaid /transactions/sync.
        logger.info("Account refresh requested for account %s", account.id)
        return success({"detail": "Account sync initiated."})


class AccountLinkStatusView(APIView):
    """Screen: 'Waiting for Verification' — frontend polls this until is_verified=true."""

    @extend_schema(
        tags=["Accounts — Linked"],
        summary="Poll the linking/verification status of an account",
        responses={200: OpenApiResponse(description="account_id + status + is_verified + display_name + account_type + updated_at")},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            account = LinkedAccount.objects.select_related("institution").get(pk=pk, user=user)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        return success({
            "account_id": account.pk,
            "institution_name": account.institution.name,
            "status": account.status,
            "is_verified": account.status == LinkedAccount.LinkStatus.ACTIVE,
            "display_name": account.display_name,
            "account_type": account.account_type,
            "updated_at": account.updated_at.isoformat(),
        })


@method_decorator(csrf_exempt, name="dispatch")
class LinkedAccountConfirmView(APIView):
    """
    Screen: List of Connected Banks → 'Confirm & Continue'.

    Caller passes the IDs they kept selected (and optionally one to mark as
    primary). All other accounts of the same `account_type` are disconnected.
    """

    @extend_schema(
        tags=["Accounts — Linked"],
        summary="Confirm which accounts to monitor (sets primary, disconnects unselected)",
        request=ConfirmLinkedAccountsSerializer,
        responses={200: LinkedAccountSerializer(many=True)},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ConfirmLinkedAccountsSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data
        account_type = data["account_type"]
        account_ids = data["account_ids"]
        primary_id = data.get("primary_account_id")

        if primary_id and primary_id not in account_ids:
            return validation_error({
                "primary_account_id": "Primary account must be one of the selected account_ids.",
            })

        owned_ids = set(
            LinkedAccount.objects
            .filter(user=user, account_type=account_type, pk__in=account_ids)
            .values_list("pk", flat=True),
        )
        if owned_ids != set(account_ids):
            return validation_error({
                "account_ids": "One or more account_ids do not belong to this user / account_type.",
            })

        with transaction.atomic():
            # Disconnect all OTHER accounts of the same type.
            LinkedAccount.objects.filter(
                user=user, account_type=account_type,
            ).exclude(pk__in=account_ids).update(
                status=LinkedAccount.LinkStatus.DISCONNECTED,
                is_primary=False,
            )

            # Set primary (if provided), clear primary on other accounts of same type.
            if primary_id:
                LinkedAccount.objects.filter(
                    user=user, account_type=account_type,
                ).update(is_primary=False)
                LinkedAccount.objects.filter(pk=primary_id, user=user).update(is_primary=True)

        kept = LinkedAccount.objects.filter(pk__in=account_ids).select_related("institution")
        return success({
            "detail": "Accounts confirmed.",
            "accounts": LinkedAccountSerializer(kept, many=True).data,
        })


@method_decorator(csrf_exempt, name="dispatch")
class SetPrimaryAccountView(APIView):
    """Mark a single account as primary (and unset primary on its siblings of the same type)."""

    @extend_schema(
        tags=["Accounts — Linked"],
        summary="Set a single account as primary",
        request=None,
        responses={200: LinkedAccountSerializer},
    )
    def post(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            account = LinkedAccount.objects.get(pk=pk, user=user)
        except LinkedAccount.DoesNotExist:
            return not_found("Account not found.")

        with transaction.atomic():
            LinkedAccount.objects.filter(
                user=user, account_type=account.account_type,
            ).update(is_primary=False)
            account.is_primary = True
            account.save(update_fields=["is_primary"])

        return success(LinkedAccountSerializer(account).data)


# ═══════════════════════════════════════════════════════════════════════════
# CARDS CONFIRMATION — Screen: Detected Cards
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class ConfirmCardsView(APIView):
    """Confirm which detected cards to monitor; advances onboarding."""

    @extend_schema(
        tags=["Accounts — Cards"],
        summary="Confirm which detected cards to monitor",
        request=ConfirmCardsSerializer,
        responses={200: DetailResponseSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ConfirmCardsSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        card_ids = serializer.validated_data["card_ids"]
        primary_card_id = serializer.validated_data.get("primary_card_id")

        if primary_card_id and primary_card_id not in card_ids:
            return validation_error({
                "primary_card_id": "Primary card must be one of card_ids.",
            })

        with transaction.atomic():
            if card_ids:
                LinkedAccount.objects.filter(
                    user=user, account_type=LinkedAccount.AccountType.CARD,
                ).exclude(pk__in=card_ids).update(
                    status=LinkedAccount.LinkStatus.DISCONNECTED,
                    is_primary=False,
                )

            if primary_card_id:
                LinkedAccount.objects.filter(
                    user=user, account_type=LinkedAccount.AccountType.CARD,
                ).update(is_primary=False)
                LinkedAccount.objects.filter(
                    pk=primary_card_id, user=user,
                ).update(is_primary=True)

            if user.onboarding_step == user.OnboardingStep.ACCOUNTS_CONNECTED:
                user.onboarding_step = user.OnboardingStep.CARDS_CONFIRMED
                user.save(update_fields=["onboarding_step"])

        return success({"detail": "Cards confirmed.", "onboarding_step": user.onboarding_step})


# ═══════════════════════════════════════════════════════════════════════════
# BILLS / LOANS — Screen: Adding Loans or Bills
# ═══════════════════════════════════════════════════════════════════════════


class BillCategoriesView(APIView):
    """List the 5 bill categories shown on the 'Any loans or regular bills?' screen."""

    @extend_schema(
        tags=["Accounts — Bills"],
        summary="List bill categories with sample creditors",
        responses={200: BillCategorySerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err
        return success(BillCategorySerializer(BILL_CATEGORIES_META, many=True).data)


@method_decorator(csrf_exempt, name="dispatch")
class AddBillView(APIView):
    @extend_schema(
        tags=["Accounts — Bills"],
        summary="Add a manual bill / loan",
        request=ManualBillSerializer,
        responses={201: LinkedAccountSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ManualBillSerializer(data=request.data)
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
    @extend_schema(
        tags=["Accounts — Bills"],
        summary="Skip the bills step during onboarding",
        request=None,
        responses={200: DetailResponseSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        if user.onboarding_step == user.OnboardingStep.CARDS_CONFIRMED:
            user.onboarding_step = user.OnboardingStep.BILLS_ADDED
            user.save(update_fields=["onboarding_step"])

        return success({"detail": "Bills step skipped.", "onboarding_step": user.onboarding_step})


# ═══════════════════════════════════════════════════════════════════════════
# TRANSACTIONS
# ═══════════════════════════════════════════════════════════════════════════


class TransactionListView(APIView):
    @extend_schema(
        tags=["Accounts — Transactions"],
        summary="List the user's transactions",
        parameters=[
            OpenApiParameter(name="account", required=False, type=int),
            OpenApiParameter(name="type", required=False, type=str),
        ],
        responses={200: TransactionSerializer(many=True)},
    )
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
        return success(TransactionSerializer(qs.order_by("-transaction_date")[:100], many=True).data)


# ═══════════════════════════════════════════════════════════════════════════
# PAYMENT DUES
# ═══════════════════════════════════════════════════════════════════════════


def _active_plan_context(user) -> dict:
    """Build serializer context that lets PaymentDueSerializer.get_status_label
    answer 'AI in Action' without N+1 queries."""
    from credit_clear.ai_engine.models import RecoveryPlan
    active_qs = RecoveryPlan.objects.filter(
        user=user, status=RecoveryPlan.PlanStatus.ACTIVE,
    )
    return {
        "active_plan_due_ids": set(active_qs.values_list("target_payment_due_id", flat=True)),
        "active_plan_account_ids": set(active_qs.values_list("target_account_id", flat=True)),
    }


class PaymentDueListView(APIView):
    @extend_schema(
        tags=["Accounts — Payment Dues"],
        summary="List payment dues with computed status_label and utilization (Activity → Bills)",
        parameters=[
            OpenApiParameter(name="status", required=False, type=str),
        ],
        responses={200: PaymentDueSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = PaymentDue.objects.filter(account__user=user).select_related("account")
        due_status = request.query_params.get("status")
        if due_status:
            qs = qs.filter(status=due_status)
        return success(
            PaymentDueSerializer(
                qs.order_by("due_date"),
                many=True,
                context=_active_plan_context(user),
            ).data,
        )


class PaymentDueOverdueView(APIView):
    @extend_schema(
        tags=["Accounts — Payment Dues"],
        summary="List overdue/missed dues",
        responses={200: PaymentDueSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            PaymentDue.objects
            .filter(
                account__user=user,
                status__in=[PaymentDue.DueStatus.OVERDUE, PaymentDue.DueStatus.MISSED],
            )
            .select_related("account")
            .order_by("due_date")
        )
        return success(
            PaymentDueSerializer(qs, many=True, context=_active_plan_context(user)).data,
        )


# ═══════════════════════════════════════════════════════════════════════════
# ANALYSIS STATUS — Screen: Analyzing… picture
# ═══════════════════════════════════════════════════════════════════════════


class AnalysisStatusView(APIView):
    """6 checklist items shown on the 'Building your credit picture' screen."""

    @extend_schema(
        tags=["Accounts — Analysis"],
        summary="Get analysis progress (checklist for the Analyzing screen)",
        responses={200: AnalysisStatusSerializer},
    )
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

        from credit_clear.recovery_roadmap.models import RoadmapMilestone
        from credit_clear.risk_monitoring.models import RiskScoreSnapshot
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
        return success(AnalysisStatusSerializer(data).data)


# ═══════════════════════════════════════════════════════════════════════════
# SCAN RESULTS — Screen: You're protected
# ═══════════════════════════════════════════════════════════════════════════


class ScanResultsView(APIView):
    """Structured 'You're protected' results with item details, not just counts."""

    @extend_schema(
        tags=["Accounts — Analysis"],
        summary="Detailed scan results (Payments at risk / Credit errors / Score boost)",
        responses={200: ScanResultSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        three_days_out = timezone.now().date() + timedelta(days=3)

        at_risk_qs = (
            PaymentDue.objects
            .filter(
                account__user=user,
                status__in=[PaymentDue.DueStatus.UPCOMING, PaymentDue.DueStatus.OVERDUE],
                due_date__lte=three_days_out,
            )
            .select_related("account")
            .order_by("due_date")
        )

        today = timezone.now().date()
        payments_at_risk_items = []
        for due in at_risk_qs:
            payments_at_risk_items.append({
                "account_id": due.account_id,
                "account_name": due.account.display_name,
                "creditor_name": due.creditor_name,
                "amount_due": due.amount_due,
                "due_date": due.due_date,
                "days_until_due": (due.due_date - today).days,
                "reason": (
                    "overdue" if due.status == PaymentDue.DueStatus.OVERDUE
                    else "low balance detected"
                ),
            })

        # Credit errors: pull the latest CreditAnalysis if it exists.
        credit_errors = 0
        bureaus_breakdown: list[dict] = []
        estimated_min = 0
        estimated_max = 0
        try:
            from credit_clear.ai_engine.models import CreditAnalysis
            latest = (
                CreditAnalysis.objects
                .filter(user=user)
                .order_by("-generated_at")
                .first()
            )
            if latest and latest.improvement_opportunities:
                opps = latest.improvement_opportunities if isinstance(latest.improvement_opportunities, list) else []
                credit_errors = len(opps)
                # Try to bucket opportunities by bureau, falling back to a flat shape.
                per_bureau: dict[str, int] = {}
                for opp in opps:
                    bureau = (opp.get("bureau") if isinstance(opp, dict) else None) or "Unknown"
                    per_bureau[bureau] = per_bureau.get(bureau, 0) + 1
                bureaus_breakdown = [
                    {"bureau": k, "error_count": v} for k, v in per_bureau.items()
                ]
                estimated_min = latest.estimated_score_gain or 0
                estimated_max = int(estimated_min * 1.4) if estimated_min else 0
        except Exception:  # noqa: BLE001
            logger.exception("Scan results: unable to load CreditAnalysis details")

        data = {
            "payments_at_risk": at_risk_qs.count(),
            "payments_at_risk_items": payments_at_risk_items,
            "credit_errors_detected": credit_errors,
            "credit_errors_bureaus": bureaus_breakdown,
            "estimated_score_boost_min": estimated_min,
            "estimated_score_boost_max": estimated_max,
            "score_boost_factors": ["disputes", "utilization", "payment history"],
        }
        return success(ScanResultSerializer(data).data)


# ═══════════════════════════════════════════════════════════════════════════
# SPENDING ANALYTICS (unchanged behavior, just added @extend_schema)
# ═══════════════════════════════════════════════════════════════════════════


class SpendingByCategoryView(APIView):
    @extend_schema(
        tags=["Accounts — Spending"],
        summary="Spending breakdown by category",
        parameters=[
            OpenApiParameter(name="months", required=False, type=int, description="Look-back window (max 12)"),
            OpenApiParameter(name="account", required=False, type=int),
        ],
        responses={200: SpendingByCategorySerializer(many=True)},
    )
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
            .annotate(total_amount=Sum("amount"), transaction_count=Count("id"))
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
        return success(SpendingByCategorySerializer(result, many=True).data)


class SpendingTrendsView(APIView):
    @extend_schema(
        tags=["Accounts — Spending"],
        summary="Monthly spending vs income trends",
        parameters=[
            OpenApiParameter(name="months", required=False, type=int, description="Look-back window (max 24)"),
            OpenApiParameter(name="account", required=False, type=int),
        ],
        responses={200: SpendingTrendSerializer(many=True)},
    )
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
        income_types = [Transaction.TransactionType.CREDIT]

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
        return success(SpendingTrendSerializer(result, many=True).data)


class MerchantSpendingView(APIView):
    @extend_schema(
        tags=["Accounts — Spending"],
        summary="Top merchants by spending",
        responses={200: MerchantSpendingSerializer(many=True)},
    )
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
                is_recurring=Max("is_recurring"),
            )
            .order_by("-total_amount")[:limit]
        )

        result = [
            {
                "merchant_name": row["merchant_name"],
                "total_amount": row["total_amount"] or 0,
                "transaction_count": row["transaction_count"],
                "last_transaction_date": row["last_transaction_date"],
                "is_recurring": bool(row["is_recurring"]),
            }
            for row in merchants
        ]
        return success(MerchantSpendingSerializer(result, many=True).data)


class SpendingInsightsView(APIView):
    @extend_schema(
        tags=["Accounts — Spending"],
        summary="Spending insights — this month vs last month",
        responses={200: SpendingInsightsSerializer},
    )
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
            mom_change = round(((this_month_total - last_month_total) / last_month_total) * 100, 2)
        else:
            mom_change = 0

        top_cat_row = (
            this_month_qs.values("category")
            .annotate(total=Sum("amount"))
            .order_by("-total")
            .first()
        )
        top_category = (top_cat_row["category"] or "Uncategorized") if top_cat_row else None

        top_merchant_row = (
            this_month_qs.exclude(merchant_name="")
            .values("merchant_name")
            .annotate(total=Sum("amount"))
            .order_by("-total")
            .first()
        )
        top_merchant = top_merchant_row["merchant_name"] if top_merchant_row else None

        recurring_spend = (
            this_month_qs.filter(is_recurring=True).aggregate(t=Sum("amount"))["t"]
        ) or 0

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

        return success(SpendingInsightsSerializer({
            "total_spent_this_month": this_month_total,
            "total_spent_last_month": last_month_total,
            "month_over_month_change": mom_change,
            "top_category": top_category,
            "top_merchant": top_merchant,
            "recurring_spend": recurring_spend,
            "categories": categories,
        }).data)


# ═══════════════════════════════════════════════════════════════════════════
# SUBSCRIPTIONS
# ═══════════════════════════════════════════════════════════════════════════


class SubscriptionListView(APIView):
    @extend_schema(
        tags=["Accounts — Subscriptions"],
        summary="List detected/tracked subscriptions",
        responses={200: DetectedSubscriptionListSerializer(many=True)},
    )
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
        return success(DetectedSubscriptionListSerializer(qs[:100], many=True).data)


class SubscriptionDetailView(APIView):
    @extend_schema(
        tags=["Accounts — Subscriptions"],
        summary="Retrieve one subscription",
        responses={200: DetectedSubscriptionSerializer},
    )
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
        return success(DetectedSubscriptionSerializer(sub).data)


@method_decorator(csrf_exempt, name="dispatch")
class SubscriptionConfirmView(APIView):
    @extend_schema(
        tags=["Accounts — Subscriptions"],
        summary="Confirm a detected subscription",
        request=None,
        responses={200: DetectedSubscriptionSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            sub = DetectedSubscription.objects.get(pk=pk, user=user)
        except DetectedSubscription.DoesNotExist:
            return not_found("Subscription not found.")

        if sub.status != DetectedSubscription.Status.DETECTED:
            from credit_clear.utils.response import CONFLICT
            return error(f"Subscription is already '{sub.status}'.", code=CONFLICT, status=409)

        sub.status = DetectedSubscription.Status.ACTIVE
        sub.save(update_fields=["status"])
        return success(DetectedSubscriptionSerializer(sub).data)


@method_decorator(csrf_exempt, name="dispatch")
class SubscriptionDismissView(APIView):
    @extend_schema(
        tags=["Accounts — Subscriptions"],
        summary="Dismiss a detected subscription",
        request=None,
        responses={200: DetectedSubscriptionSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            sub = DetectedSubscription.objects.get(pk=pk, user=user)
        except DetectedSubscription.DoesNotExist:
            return not_found("Subscription not found.")

        if sub.status != DetectedSubscription.Status.DETECTED:
            from credit_clear.utils.response import CONFLICT
            return error("Only detected subscriptions can be dismissed.", code=CONFLICT, status=409)

        sub.status = DetectedSubscription.Status.EXPIRED
        sub.save(update_fields=["status"])
        return success(DetectedSubscriptionSerializer(sub).data)


@method_decorator(csrf_exempt, name="dispatch")
class SubscriptionCreateManualView(APIView):
    @extend_schema(
        tags=["Accounts — Subscriptions"],
        summary="Manually add a subscription",
        request=ManualSubscriptionSerializer,
        responses={201: DetectedSubscriptionSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ManualSubscriptionSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data
        account_id = data.get("account")
        if account_id and not LinkedAccount.objects.filter(pk=account_id, user=user).exists():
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
            confidence_score=Decimal("1.00"),
        )
        return created(DetectedSubscriptionSerializer(sub).data)


@method_decorator(csrf_exempt, name="dispatch")
class SubscriptionDetectView(APIView):
    @extend_schema(
        tags=["Accounts — Subscriptions"],
        summary="Trigger subscription detection scan",
        request=None,
        responses={200: SubscriptionDetectionResultSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        stats = detect_subscriptions(user)
        return success(SubscriptionDetectionResultSerializer(stats).data)


class SubscriptionSummaryView(APIView):
    @extend_schema(
        tags=["Accounts — Subscriptions"],
        summary="Subscription cost overview",
        responses={200: SubscriptionSummarySerializer},
    )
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

        return success(SubscriptionSummarySerializer({
            "total_active": active.count(),
            "total_detected": detected.count(),
            "monthly_cost": monthly_cost,
            "annual_cost": total_annual,
            "recently_detected": DetectedSubscriptionListSerializer(
                recently_detected, many=True,
            ).data,
        }).data)


# ═══════════════════════════════════════════════════════════════════════════
# NET WORTH
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class NetWorthSnapshotCreateView(APIView):
    @extend_schema(
        tags=["Accounts — Net Worth"],
        summary="Take a net worth snapshot from currently linked accounts",
        request=None,
        responses={201: NetWorthSnapshotSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        accounts = LinkedAccount.objects.filter(
            user=user, status=LinkedAccount.LinkStatus.ACTIVE,
        )
        asset_types = {
            LinkedAccount.AccountType.BANK,
            LinkedAccount.AccountType.INVESTMENT,
        }

        total_assets = Decimal("0")
        total_liabilities = Decimal("0")
        breakdown: dict = {}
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
        snapshot, _ = NetWorthSnapshot.objects.update_or_create(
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
    @extend_schema(
        tags=["Accounts — Net Worth"],
        summary="Net worth snapshots history",
        responses={200: NetWorthSnapshotSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        months = min(int(request.query_params.get("months", 12)), 60)
        cutoff = timezone.now().date() - timedelta(days=months * 30)
        snapshots = (
            NetWorthSnapshot.objects
            .filter(user=user, snapshot_date__gte=cutoff)
            .order_by("snapshot_date")
        )
        return success(NetWorthSnapshotSerializer(snapshots, many=True).data)


class NetWorthSummaryView(APIView):
    @extend_schema(
        tags=["Accounts — Net Worth"],
        summary="Current net worth + 30-day change",
        responses={200: NetWorthSummarySerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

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
            if previous_nw != 0 else 0.0
        )

        return success(NetWorthSummarySerializer({
            "current_net_worth": latest.net_worth,
            "total_assets": latest.total_assets,
            "total_liabilities": latest.total_liabilities,
            "change_30d": change_30d,
            "change_percent_30d": change_pct,
            "breakdown": latest.breakdown,
        }).data)
