from django.urls import path

from .views import BalanceAlertEvaluateView
from .views import BalanceAlertRuleDetailView
from .views import BalanceAlertRuleListView
from .views import NotificationDetailView
from .views import NotificationListView
from .views import NotificationMarkAllReadView
from .views import NotificationMarkReadView
from .views import OverdraftForecastHistoryView
from .views import OverdraftForecastView
from .views import PreferenceListView
from .views import PreferenceUpdateView
from .views import UnreadCountView

app_name = "notifications_api"

urlpatterns = [
    # Notifications
    path("", NotificationListView.as_view(), name="notification_list"),
    path("unread-count/", UnreadCountView.as_view(), name="unread_count"),
    path("read-all/", NotificationMarkAllReadView.as_view(), name="mark_all_read"),
    path("<int:pk>/", NotificationDetailView.as_view(), name="notification_detail"),
    path("<int:pk>/read/", NotificationMarkReadView.as_view(), name="mark_read"),
    # Preferences
    path("preferences/", PreferenceListView.as_view(), name="preference_list"),
    path("preferences/<str:channel>/", PreferenceUpdateView.as_view(), name="preference_update"),
    # Balance Alerts
    path("balance-alerts/", BalanceAlertRuleListView.as_view(), name="balance_alert_list"),
    path("balance-alerts/evaluate/", BalanceAlertEvaluateView.as_view(), name="balance_alert_evaluate"),
    path("balance-alerts/<int:pk>/", BalanceAlertRuleDetailView.as_view(), name="balance_alert_detail"),
    # Overdraft Forecast
    path("overdraft-forecast/", OverdraftForecastView.as_view(), name="overdraft_forecast"),
    path("overdraft-forecast/history/", OverdraftForecastHistoryView.as_view(), name="overdraft_forecast_history"),
]
