from django.urls import path

from .views import ContentDetailView
from .views import ContentListView
from .views import ProgressListView
from .views import ProgressUpdateView

app_name = "education_api"

urlpatterns = [
    # Content
    path("content/", ContentListView.as_view(), name="content_list"),
    path("content/<slug:slug>/", ContentDetailView.as_view(), name="content_detail"),
    # Progress
    path("progress/", ProgressListView.as_view(), name="progress_list"),
    path("progress/update/", ProgressUpdateView.as_view(), name="progress_update"),
]
