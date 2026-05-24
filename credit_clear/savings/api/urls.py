from django.urls import path

from .views import AutoSaveRuleDetailView
from .views import AutoSaveRuleListView
from .views import SavingsGoalDetailView
from .views import SavingsGoalListView
from .views import SavingsSummaryView
from .views import SavingsTransactionListView

app_name = "savings_api"

urlpatterns = [
    path("goals/", SavingsGoalListView.as_view(), name="goal_list"),
    path("goals/<int:pk>/", SavingsGoalDetailView.as_view(), name="goal_detail"),
    path(
        "goals/<int:goal_id>/transactions/",
        SavingsTransactionListView.as_view(),
        name="goal_transactions",
    ),
    path(
        "goals/<int:goal_id>/rules/",
        AutoSaveRuleListView.as_view(),
        name="goal_rules",
    ),
    path("rules/<int:pk>/", AutoSaveRuleDetailView.as_view(), name="rule_detail"),
    path("summary/", SavingsSummaryView.as_view(), name="savings_summary"),
]
