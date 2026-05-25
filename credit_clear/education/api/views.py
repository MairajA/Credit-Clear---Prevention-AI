from __future__ import annotations

import logging

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.education.models import EducationContent
from credit_clear.education.models import UserEducationProgress
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import EducationContentListSerializer
from .serializers import EducationContentSerializer
from .serializers import UserEducationProgressSerializer

logger = logging.getLogger(__name__)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  CONTENT                                                                 ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class ContentListView(APIView):
    @extend_schema(
        tags=["Education — Content"],
        summary="List published education content with the user's progress",
        parameters=[OpenApiParameter(name="content_type", required=False, type=str)],
        responses={200: EducationContentListSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = EducationContent.objects.filter(is_published=True).order_by("-created_at")

        content_type = request.query_params.get("content_type")
        if content_type:
            qs = qs.filter(content_type=content_type)

        # Attach user progress
        progress_map = {}
        if user:
            for p in UserEducationProgress.objects.filter(user=user, content__in=qs):
                progress_map[p.content_id] = p

        items = list(qs[:100])
        for item in items:
            item._user_progress = progress_map.get(item.id)

        serializer = EducationContentListSerializer(items, many=True)
        return success(serializer.data)


class ContentDetailView(APIView):
    @extend_schema(
        tags=["Education — Content"],
        summary="Get full content by slug",
        responses={200: EducationContentSerializer},
    )
    def get(self, request, slug: str):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            content = EducationContent.objects.get(slug=slug, is_published=True)
        except EducationContent.DoesNotExist:
            return not_found("Education content not found.")

        serializer = EducationContentSerializer(content)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  PROGRESS                                                                ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class ProgressListView(APIView):
    @extend_schema(
        tags=["Education — Progress"],
        summary="List the user's education progress",
        parameters=[OpenApiParameter(name="completed", required=False, type=bool)],
        responses={200: UserEducationProgressSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            UserEducationProgress.objects
            .filter(user=user)
            .select_related("content")
            .order_by("-last_viewed_at")
        )

        completed = request.query_params.get("completed")
        if completed == "true":
            qs = qs.filter(completed=True)
        elif completed == "false":
            qs = qs.filter(completed=False)

        serializer = UserEducationProgressSerializer(qs[:100], many=True)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class ProgressUpdateView(APIView):
    @extend_schema(
        tags=["Education — Progress"],
        summary="Create or update progress for a content item",
        request=UserEducationProgressSerializer,
        responses={200: UserEducationProgressSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        content_id = request.data.get("content")
        if not content_id:
            return validation_error({"content": ["This field is required."]})

        try:
            content = EducationContent.objects.get(pk=content_id, is_published=True)
        except EducationContent.DoesNotExist:
            return not_found("Education content not found.")

        completion_percent = request.data.get("completion_percent", 0)
        try:
            completion_percent = int(completion_percent)
            completion_percent = max(0, min(100, completion_percent))
        except (TypeError, ValueError):
            return validation_error({"completion_percent": ["Must be an integer 0-100."]})

        progress, _ = UserEducationProgress.objects.get_or_create(
            user=user,
            content=content,
        )
        progress.completion_percent = max(progress.completion_percent, completion_percent)
        progress.completed = progress.completion_percent >= 100
        progress.save(update_fields=["completion_percent", "completed", "last_viewed_at"])

        serializer = UserEducationProgressSerializer(progress)
        return success(serializer.data)
