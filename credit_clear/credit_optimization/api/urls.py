from django.urls import path

from .views import BillNegotiationResultDetailView
from .views import BillNegotiationResultListView
from .views import CancellationRequestDetailView
from .views import CancellationRequestListView
from .views import CancellationRequestWithdrawView
from .views import BureauDisputeDetailView
from .views import BureauDisputeEscalateView
from .views import BureauDisputeListView
from .views import BureauDisputeSubmitView
from .views import CreditBuildingProductApplyView
from .views import DisputeCenterView
from .views import ReportDisputeOrFraudView
from .views import CreditBuildingProductDetailView
from .views import CreditBuildingProductListView
from .views import FraudAlertDetailView
from .views import FraudAlertListView
from .views import FraudAlertUpdateStatusView
from .views import NegotiationOfferDetailView
from .views import NegotiationOfferListView
from .views import OptimizationCaseDetailView
from .views import OptimizationCaseListView
from .views import OptimizationDashboardView
from .views import SettlementAgreementDetailView
from .views import SettlementAgreementListView

app_name = "credit_optimization_api"

urlpatterns = [
    # Dashboard
    path("dashboard/", OptimizationDashboardView.as_view(), name="dashboard"),
    # Dispute Center — combined dispute + fraud feed for the Hub screen
    path("dispute-center/", DisputeCenterView.as_view(), name="dispute_center"),
    path("dispute-center/report/", ReportDisputeOrFraudView.as_view(), name="dispute_center_report"),
    # Optimization Cases
    path("cases/", OptimizationCaseListView.as_view(), name="case_list"),
    path("cases/<int:pk>/", OptimizationCaseDetailView.as_view(), name="case_detail"),
    # Bureau Disputes
    path("disputes/", BureauDisputeListView.as_view(), name="dispute_list"),
    path("disputes/<int:pk>/", BureauDisputeDetailView.as_view(), name="dispute_detail"),
    path("disputes/<int:pk>/submit/", BureauDisputeSubmitView.as_view(), name="dispute_submit"),
    path("disputes/<int:pk>/escalate/", BureauDisputeEscalateView.as_view(), name="dispute_escalate"),
    # Negotiation Offers
    path("offers/", NegotiationOfferListView.as_view(), name="offer_list"),
    path("offers/<int:pk>/", NegotiationOfferDetailView.as_view(), name="offer_detail"),
    # Settlement Agreements
    path("settlements/", SettlementAgreementListView.as_view(), name="settlement_list"),
    path("settlements/<int:pk>/", SettlementAgreementDetailView.as_view(), name="settlement_detail"),
    # Credit Building Products
    path("building-products/", CreditBuildingProductListView.as_view(), name="building_product_list"),
    path("building-products/<int:pk>/", CreditBuildingProductDetailView.as_view(), name="building_product_detail"),
    path("building-products/<int:pk>/apply/", CreditBuildingProductApplyView.as_view(), name="building_product_apply"),
    # Fraud Alerts
    path("fraud-alerts/", FraudAlertListView.as_view(), name="fraud_alert_list"),
    path("fraud-alerts/<int:pk>/", FraudAlertDetailView.as_view(), name="fraud_alert_detail"),
    path("fraud-alerts/<int:pk>/status/", FraudAlertUpdateStatusView.as_view(), name="fraud_alert_status"),
    # Bill Negotiations
    path("bill-negotiations/", BillNegotiationResultListView.as_view(), name="bill_negotiation_list"),
    path("bill-negotiations/<int:pk>/", BillNegotiationResultDetailView.as_view(), name="bill_negotiation_detail"),
    # Cancellation Concierge
    path("cancellations/", CancellationRequestListView.as_view(), name="cancellation_list"),
    path("cancellations/<int:pk>/", CancellationRequestDetailView.as_view(), name="cancellation_detail"),
    path("cancellations/<int:pk>/withdraw/", CancellationRequestWithdrawView.as_view(), name="cancellation_withdraw"),
]
