from django.urls import path

from .views import BudgetDetailView
from .views import BudgetEvaluateView
from .views import BudgetHistoryView
from .views import BudgetListView
from .views import BudgetSummaryView

app_name = "budgeting_api"

urlpatterns = [
    path("", BudgetListView.as_view(), name="budget_list"),
    path("summary/", BudgetSummaryView.as_view(), name="budget_summary"),
    path("evaluate/", BudgetEvaluateView.as_view(), name="budget_evaluate"),
    path("<int:pk>/", BudgetDetailView.as_view(), name="budget_detail"),
    path("<int:pk>/history/", BudgetHistoryView.as_view(), name="budget_history"),
]
