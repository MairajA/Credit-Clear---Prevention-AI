from django.urls import path

from .views import CreditorDetailView
from .views import CreditorListView
from .views import InterventionCancelView
from .views import InterventionDetailView
from .views import InterventionListView

app_name = "interventions_api"

urlpatterns = [
    # Creditors
    path("creditors/", CreditorListView.as_view(), name="creditor_list"),
    path("creditors/<int:pk>/", CreditorDetailView.as_view(), name="creditor_detail"),
    # Interventions
    path("", InterventionListView.as_view(), name="intervention_list"),
    path("<int:pk>/", InterventionDetailView.as_view(), name="intervention_detail"),
    path("<int:pk>/cancel/", InterventionCancelView.as_view(), name="intervention_cancel"),
]
