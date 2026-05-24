from django.urls import path

from .views import EventLogListView
from .views import EventSummaryView
from .views import ModelPerformanceMetricListView

app_name = "analytics_api"

urlpatterns = [
    # Events
    path("events/", EventLogListView.as_view(), name="event_list"),
    path("events/summary/", EventSummaryView.as_view(), name="event_summary"),
    # Model Metrics
    path("model-metrics/", ModelPerformanceMetricListView.as_view(), name="model_metric_list"),
]
