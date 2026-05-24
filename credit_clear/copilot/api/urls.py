from django.urls import path

from .views import ActiveConversationView
from .views import ConversationArchiveView
from .views import ConversationDetailView
from .views import ConversationListView
from .views import MessageHistoryView
from .views import QuickReplyListView
from .views import SendMessageView

app_name = "copilot_api"

urlpatterns = [
    path("conversations/", ConversationListView.as_view(), name="conversation_list"),
    path("conversations/<int:pk>/", ConversationDetailView.as_view(), name="conversation_detail"),
    path(
        "conversations/<int:pk>/send/",
        SendMessageView.as_view(),
        name="send_message",
    ),
    path(
        "conversations/<int:pk>/messages/",
        MessageHistoryView.as_view(),
        name="message_history",
    ),
    path(
        "conversations/<int:pk>/archive/",
        ConversationArchiveView.as_view(),
        name="conversation_archive",
    ),
    path("active/", ActiveConversationView.as_view(), name="active_conversation"),
    path("quick-replies/", QuickReplyListView.as_view(), name="quick_replies"),
]
