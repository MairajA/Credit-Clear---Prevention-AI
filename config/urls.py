from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include
from django.urls import path
from django.views import defaults as default_views
from django.views.generic import TemplateView
from drf_spectacular.views import SpectacularAPIView
from drf_spectacular.views import SpectacularRedocView
from drf_spectacular.views import SpectacularSwaggerView

urlpatterns = [
    path("", TemplateView.as_view(template_name="pages/home.html"), name="home"),
    path(
        "about/",
        TemplateView.as_view(template_name="pages/about.html"),
        name="about",
    ),
    # Django Admin, use {% url 'admin:index' %}
    path(settings.ADMIN_URL, admin.site.urls),
    # User management
    path("users/", include("credit_clear.users.urls", namespace="users")),
    path("accounts/", include("allauth.urls")),
    path("api/v1/auth/", include("credit_clear.users.api.urls", namespace="users_api")),
    path("api/v1/accounts/", include("credit_clear.accounts.api.urls", namespace="accounts_api")),
    path("api/v1/ai-engine/", include("credit_clear.ai_engine.api.urls", namespace="ai_engine_api")),
    path("api/v1/risk-monitoring/", include("credit_clear.risk_monitoring.api.urls", namespace="risk_monitoring_api")),
    path("api/v1/score-simulator/", include("credit_clear.score_simulator.api.urls", namespace="score_simulator_api")),
    path("api/v1/interventions/", include("credit_clear.interventions.api.urls", namespace="interventions_api")),
    path("api/v1/credit-optimization/", include("credit_clear.credit_optimization.api.urls", namespace="credit_optimization_api")),
    path("api/v1/recovery-roadmap/", include("credit_clear.recovery_roadmap.api.urls", namespace="recovery_roadmap_api")),
    path("api/v1/fallback-payments/", include("credit_clear.fallback_payment.api.urls", namespace="fallback_payment_api")),
    path("api/v1/credit-graph/", include("credit_clear.credit_graph.api.urls", namespace="credit_graph_api")),
    path("api/v1/gamification/", include("credit_clear.gamification.api.urls", namespace="gamification_api")),
    path("api/v1/education/", include("credit_clear.education.api.urls", namespace="education_api")),
    path("api/v1/notifications/", include("credit_clear.notifications.api.urls", namespace="notifications_api")),
    path("api/v1/analytics/", include("credit_clear.analytics.api.urls", namespace="analytics_api")),
    path("api/v1/budgeting/", include("credit_clear.budgeting.api.urls", namespace="budgeting_api")),
    path("api/v1/savings/", include("credit_clear.savings.api.urls", namespace="savings_api")),
    path("api/v1/concierge/", include("credit_clear.concierge.api.urls", namespace="concierge_api")),
    path("api/v1/widgets/", include("credit_clear.widgets.api.urls", namespace="widgets_api")),
    path("api/v1/copilot/", include("credit_clear.copilot.api.urls", namespace="copilot_api")),
    path("api/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="api-schema"), name="api-redoc"),
    # Your stuff: custom urls includes go here
    # ...
    # Media files
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]


if settings.DEBUG:
    # This allows the error pages to be debugged during development, just visit
    # these url in browser to see how these error pages look like.
    urlpatterns += [
        path(
            "400/",
            default_views.bad_request,
            kwargs={"exception": Exception("Bad Request!")},
        ),
        path(
            "403/",
            default_views.permission_denied,
            kwargs={"exception": Exception("Permission Denied")},
        ),
        path(
            "404/",
            default_views.page_not_found,
            kwargs={"exception": Exception("Page not Found")},
        ),
        path("500/", default_views.server_error),
    ]
    if "debug_toolbar" in settings.INSTALLED_APPS:
        import debug_toolbar

        urlpatterns = [
            path("__debug__/", include(debug_toolbar.urls)),
            *urlpatterns,
        ]
