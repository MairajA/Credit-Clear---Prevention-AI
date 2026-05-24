from django.urls import path

from .views import TicketCloseView
from .views import TicketDetailView
from .views import TicketListView
from .views import TicketMessageListView
from .views import TicketSummaryView

app_name = "concierge_api"

urlpatterns = [
    path("", TicketListView.as_view(), name="ticket_list"),
    path("summary/", TicketSummaryView.as_view(), name="ticket_summary"),
    path("<int:pk>/", TicketDetailView.as_view(), name="ticket_detail"),
    path("<int:pk>/close/", TicketCloseView.as_view(), name="ticket_close"),
    path(
        "<int:ticket_id>/messages/",
        TicketMessageListView.as_view(),
        name="ticket_messages",
    ),
]
