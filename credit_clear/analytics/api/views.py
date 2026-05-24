from __future__ import annotations

import logging
from datetime import timedelta

from django.db.models import Count
from django.db.models import Max
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework.views import APIView

from credit_clear.analytics.models import EventLog
from credit_clear.analytics.models import ModelPerformanceMetric
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import EventLogCreateSerializer
from .serializers import EventLogSerializer
from .serializers import EventSummarySerializer
from .serializers import ModelPerformanceMetricSerializer

logger = logging.getLogger(__name__)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  EVENT LOGS                                                              ║
# ╚══════════════════════════════════════════════════════════════════════════╝


@method_decorator(csrf_exempt, name="dispatch")
class EventLogListView(APIView):
    """
    GET  /api/v1/analytics/events/
    POST /api/v1/analytics/events/

    Query params (GET): event_name, event_source, days (default 30)
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        days = int(request.query_params.get("days", 30))
        since = timezone.now() - timedelta(days=days)

        qs = EventLog.objects.filter(user=user, occurred_at__gte=since).order_by("-occurred_at")

        event_name = request.query_params.get("event_name")
        if event_name:
            qs = qs.filter(event_name=event_name)

        event_source = request.query_params.get("event_source")
        if event_source:
            qs = qs.filter(event_source=event_source)

        serializer = EventLogSerializer(qs[:200], many=True)
        return success(serializer.data)

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = EventLogCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save(user=user)
        return created(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  EVENT SUMMARY                                                           ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class EventSummaryView(APIView):
    """
    GET /api/v1/analytics/events/summary/
    Aggregated event counts grouped by event_name.

    Query params: days (default 30)
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        days = int(request.query_params.get("days", 30))
        since = timezone.now() - timedelta(days=days)

        summary = (
            EventLog.objects
            .filter(user=user, occurred_at__gte=since)
            .values("event_name")
            .annotate(count=Count("id"), last_occurred_at=Max("occurred_at"))
            .order_by("-count")
        )

        serializer = EventSummarySerializer(summary, many=True)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  MODEL PERFORMANCE METRICS                                               ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class ModelPerformanceMetricListView(APIView):
    """
    GET /api/v1/analytics/model-metrics/
    List ML model performance metrics.

    Query params: metric_name, model_version, days (default 90)
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        days = int(request.query_params.get("days", 90))
        since = timezone.now() - timedelta(days=days)

        qs = ModelPerformanceMetric.objects.filter(evaluated_at__gte=since).order_by("-evaluated_at")

        metric_name = request.query_params.get("metric_name")
        if metric_name:
            qs = qs.filter(metric_name=metric_name)

        model_version = request.query_params.get("model_version")
        if model_version:
            qs = qs.filter(model_version=model_version)

        serializer = ModelPerformanceMetricSerializer(qs[:200], many=True)
        return success(serializer.data)
