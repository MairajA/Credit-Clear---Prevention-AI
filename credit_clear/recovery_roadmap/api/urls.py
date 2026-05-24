from django.urls import path

from .views import ActionDetailView
from .views import ActionListView
from .views import ActionUpdateStatusView
from .views import MilestoneDetailView
from .views import MilestoneListView
from .views import RoadmapProgressView

app_name = "recovery_roadmap_api"

urlpatterns = [
    # Progress
    path("progress/", RoadmapProgressView.as_view(), name="progress"),
    # Milestones
    path("milestones/", MilestoneListView.as_view(), name="milestone_list"),
    path("milestones/<int:pk>/", MilestoneDetailView.as_view(), name="milestone_detail"),
    # Actions
    path("actions/", ActionListView.as_view(), name="action_list"),
    path("actions/<int:pk>/", ActionDetailView.as_view(), name="action_detail"),
    path("actions/<int:pk>/status/", ActionUpdateStatusView.as_view(), name="action_status"),
]
