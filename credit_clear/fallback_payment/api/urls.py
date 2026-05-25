from django.urls import path

from .views import BNPLActivateView
from .views import BNPLPreviewView
from .views import FallbackPaymentDetailView
from .views import FallbackPaymentListView
from .views import FallbackPaymentSummaryView
from .views import RepaymentScheduleListView

app_name = "fallback_payment_api"

urlpatterns = [
    path("", FallbackPaymentListView.as_view(), name="payment_list"),
    path("summary/", FallbackPaymentSummaryView.as_view(), name="payment_summary"),
    # BNPL preview/activate live before the <pk> URL to avoid greedy matches.
    path("bnpl/preview/", BNPLPreviewView.as_view(), name="bnpl_preview"),
    path("bnpl/<int:intervention_id>/activate/", BNPLActivateView.as_view(), name="bnpl_activate"),
    path("<int:pk>/", FallbackPaymentDetailView.as_view(), name="payment_detail"),
    path("<int:payment_id>/schedule/", RepaymentScheduleListView.as_view(), name="repayment_schedule"),
]
