from django.urls import path

from .views import CreditEdgeListView
from .views import CreditGraphView
from .views import CreditNodeDetailView
from .views import CreditNodeListView

app_name = "credit_graph_api"

urlpatterns = [
    # Full graph
    path("", CreditGraphView.as_view(), name="graph"),
    # Nodes
    path("nodes/", CreditNodeListView.as_view(), name="node_list"),
    path("nodes/<int:pk>/", CreditNodeDetailView.as_view(), name="node_detail"),
    # Edges
    path("edges/", CreditEdgeListView.as_view(), name="edge_list"),
]
