from django.urls import path

from .views import ActivityFeedView
from .views import CreditFactorsView
from .views import DashboardWidget
from .views import FinancialOverviewView
from .views import HomeDashboardView
from .views import HubSummaryView
from .views import MonthlySpendWidget
from .views import QuickBalanceWidget
from .views import ScoreSnapshotWidget
from .views import UpcomingBillsWidget
from .views import UpcomingPaymentsView

app_name = "widgets_api"

urlpatterns = [
    path("balance/", QuickBalanceWidget.as_view(), name="balance"),
    path("upcoming-bills/", UpcomingBillsWidget.as_view(), name="upcoming_bills"),
    path("upcoming-payments/", UpcomingPaymentsView.as_view(), name="upcoming_payments"),
    path("monthly-spend/", MonthlySpendWidget.as_view(), name="monthly_spend"),
    path("score/", ScoreSnapshotWidget.as_view(), name="score"),
    path("dashboard/", DashboardWidget.as_view(), name="dashboard"),
    path("home/", HomeDashboardView.as_view(), name="home"),
    path("activity/", ActivityFeedView.as_view(), name="activity"),
    path("financial-overview/", FinancialOverviewView.as_view(), name="financial_overview"),
    path("credit-factors/", CreditFactorsView.as_view(), name="credit_factors"),
    path("hub/", HubSummaryView.as_view(), name="hub"),
]
