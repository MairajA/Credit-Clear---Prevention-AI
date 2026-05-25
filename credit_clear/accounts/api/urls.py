from django.urls import path

from .views import AccountLinkCompleteView
from .views import AccountLinkInitiateView
from .views import AccountLinkStatusView
from .views import AccountRefreshView
from .views import AddBillView
from .views import AnalysisStatusView
from .views import BillCategoriesView
from .views import ConfirmCardsView
from .views import InstitutionListView
from .views import LinkedAccountConfirmView
from .views import LinkedAccountDetailView
from .views import LinkedAccountListView
from .views import ManualAccountCreateView
from .views import MerchantSpendingView
from .views import NetWorthHistoryView
from .views import NetWorthSnapshotCreateView
from .views import NetWorthSummaryView
from .views import PaymentDueListView
from .views import PaymentDueOverdueView
from .views import ScanResultsView
from .views import SetPrimaryAccountView
from .views import SkipBillsView
from .views import SpendingByCategoryView
from .views import SpendingInsightsView
from .views import SpendingTrendsView
from .views import SubscriptionConfirmView
from .views import SubscriptionCreateManualView
from .views import SubscriptionDetailView
from .views import SubscriptionDetectView
from .views import SubscriptionDismissView
from .views import SubscriptionListView
from .views import SubscriptionSummaryView
from .views import TransactionListView

app_name = "accounts_api"

urlpatterns = [
    # Institutions
    path("institutions/", InstitutionListView.as_view(), name="institution_list"),
    # Account linking (Plaid)
    path("link/initiate/", AccountLinkInitiateView.as_view(), name="link_initiate"),
    path("link/complete/", AccountLinkCompleteView.as_view(), name="link_complete"),
    # Linked accounts
    path("linked/", LinkedAccountListView.as_view(), name="linked_list"),
    path("linked/manual/", ManualAccountCreateView.as_view(), name="manual_create"),
    path("linked/confirm/", LinkedAccountConfirmView.as_view(), name="linked_confirm"),
    path("linked/<int:pk>/", LinkedAccountDetailView.as_view(), name="linked_detail"),
    path("linked/<int:pk>/refresh/", AccountRefreshView.as_view(), name="linked_refresh"),
    path("linked/<int:pk>/status/", AccountLinkStatusView.as_view(), name="linked_status"),
    path("linked/<int:pk>/set-primary/", SetPrimaryAccountView.as_view(), name="linked_set_primary"),
    # Cards confirmation
    path("cards/confirm/", ConfirmCardsView.as_view(), name="cards_confirm"),
    # Bills
    path("bills/categories/", BillCategoriesView.as_view(), name="bills_categories"),
    path("bills/add/", AddBillView.as_view(), name="bills_add"),
    path("bills/skip/", SkipBillsView.as_view(), name="bills_skip"),
    # Transactions
    path("transactions/", TransactionListView.as_view(), name="transaction_list"),
    # Payment dues
    path("payment-dues/", PaymentDueListView.as_view(), name="payment_due_list"),
    path("payment-dues/overdue/", PaymentDueOverdueView.as_view(), name="payment_due_overdue"),
    # Analysis & scan
    path("analysis/status/", AnalysisStatusView.as_view(), name="analysis_status"),
    path("scan-results/", ScanResultsView.as_view(), name="scan_results"),
    # Spending analytics
    path("spending/by-category/", SpendingByCategoryView.as_view(), name="spending_by_category"),
    path("spending/trends/", SpendingTrendsView.as_view(), name="spending_trends"),
    path("spending/by-merchant/", MerchantSpendingView.as_view(), name="spending_by_merchant"),
    path("spending/insights/", SpendingInsightsView.as_view(), name="spending_insights"),
    # Subscriptions
    path("subscriptions/", SubscriptionListView.as_view(), name="subscription_list"),
    path("subscriptions/summary/", SubscriptionSummaryView.as_view(), name="subscription_summary"),
    path("subscriptions/detect/", SubscriptionDetectView.as_view(), name="subscription_detect"),
    path("subscriptions/manual/", SubscriptionCreateManualView.as_view(), name="subscription_manual"),
    path("subscriptions/<int:pk>/", SubscriptionDetailView.as_view(), name="subscription_detail"),
    path("subscriptions/<int:pk>/confirm/", SubscriptionConfirmView.as_view(), name="subscription_confirm"),
    path("subscriptions/<int:pk>/dismiss/", SubscriptionDismissView.as_view(), name="subscription_dismiss"),
    # Net Worth
    path("net-worth/snapshot/", NetWorthSnapshotCreateView.as_view(), name="net_worth_snapshot"),
    path("net-worth/history/", NetWorthHistoryView.as_view(), name="net_worth_history"),
    path("net-worth/summary/", NetWorthSummaryView.as_view(), name="net_worth_summary"),
]
