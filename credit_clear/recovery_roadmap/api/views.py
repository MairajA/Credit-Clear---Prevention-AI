from __future__ import annotations

import logging

from django.db.models import Count
from django.db.models import Q
from django.db.models import Sum
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.recovery_roadmap.models import RoadmapAction
from credit_clear.recovery_roadmap.models import RoadmapMilestone
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import RoadmapActionSerializer
from .serializers import RoadmapMilestoneListSerializer
from .serializers import RoadmapMilestoneSerializer
from .serializers import RoadmapProgressSerializer

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
# MILESTONES — Screen: 90 Days Plan tabs (Month 1 / Month 2 / Month 3)
# ═══════════════════════════════════════════════════════════════════════════


class MilestoneListView(APIView):
    @extend_schema(
        tags=["Recovery Roadmap — Milestones"],
        summary="List milestones with date range + progress + score impact (90 Days Plan tabs)",
        parameters=[OpenApiParameter(name="status", required=False, type=str)],
        responses={200: RoadmapMilestoneListSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            RoadmapMilestone.objects
            .filter(user=user)
            .select_related("recovery_plan")
            .prefetch_related("actions")
            .annotate(
                action_count=Count("actions"),
                completed_action_count=Count(
                    "actions",
                    filter=Q(actions__status=RoadmapAction.ActionStatus.COMPLETED),
                ),
            )
            .order_by("month_index")
        )

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        return success(RoadmapMilestoneListSerializer(qs, many=True).data)


class MilestoneDetailView(APIView):
    @extend_schema(
        tags=["Recovery Roadmap — Milestones"],
        summary="Milestone with all its actions",
        responses={200: RoadmapMilestoneSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            milestone = (
                RoadmapMilestone.objects
                .select_related("recovery_plan")
                .prefetch_related("actions")
                .get(pk=pk, user=user)
            )
        except RoadmapMilestone.DoesNotExist:
            return not_found("Milestone not found.")
        return success(RoadmapMilestoneSerializer(milestone).data)


# ═══════════════════════════════════════════════════════════════════════════
# ACTIONS — individual recovery actions inside a milestone
# ═══════════════════════════════════════════════════════════════════════════


class ActionListView(APIView):
    @extend_schema(
        tags=["Recovery Roadmap — Actions"],
        summary="List actions across milestones",
        parameters=[
            OpenApiParameter(name="action_type", required=False, type=str),
            OpenApiParameter(name="status", required=False, type=str),
        ],
        responses={200: RoadmapActionSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            RoadmapAction.objects
            .filter(milestone__user=user)
            .select_related("milestone")
            .order_by("milestone__month_index", "order")
        )

        action_type = request.query_params.get("action_type")
        if action_type:
            qs = qs.filter(action_type=action_type)

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        return success(RoadmapActionSerializer(qs[:200], many=True).data)


class ActionDetailView(APIView):
    @extend_schema(
        tags=["Recovery Roadmap — Actions"],
        summary="Single action",
        responses={200: RoadmapActionSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            action = RoadmapAction.objects.get(pk=pk, milestone__user=user)
        except RoadmapAction.DoesNotExist:
            return not_found("Roadmap action not found.")
        return success(RoadmapActionSerializer(action).data)


@method_decorator(csrf_exempt, name="dispatch")
class ActionUpdateStatusView(APIView):
    @extend_schema(
        tags=["Recovery Roadmap — Actions"],
        summary="Update action status (pending / in_progress / completed / skipped)",
        request=RoadmapActionSerializer,
        responses={200: RoadmapActionSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            action = RoadmapAction.objects.get(pk=pk, milestone__user=user)
        except RoadmapAction.DoesNotExist:
            return not_found("Roadmap action not found.")

        new_status = request.data.get("status")
        valid_statuses = {s.value for s in RoadmapAction.ActionStatus}
        if new_status not in valid_statuses:
            return validation_error({"status": [f"Must be one of: {', '.join(valid_statuses)}"]})

        action.status = new_status
        update_fields = ["status"]

        if new_status == RoadmapAction.ActionStatus.COMPLETED:
            action.completed_at = timezone.now()
            update_fields.append("completed_at")

        action.save(update_fields=update_fields)

        # Auto-activate the milestone when its first action starts.
        milestone = action.milestone
        if (
            new_status == RoadmapAction.ActionStatus.IN_PROGRESS
            and milestone.status == RoadmapMilestone.Status.PENDING
        ):
            milestone.status = RoadmapMilestone.Status.ACTIVE
            milestone.started_at = timezone.now()
            milestone.save(update_fields=["status", "started_at"])

        # Auto-complete the milestone when every action is done / skipped.
        if new_status in (RoadmapAction.ActionStatus.COMPLETED, RoadmapAction.ActionStatus.SKIPPED):
            remaining = milestone.actions.exclude(
                status__in=[RoadmapAction.ActionStatus.COMPLETED, RoadmapAction.ActionStatus.SKIPPED],
            ).exists()
            if not remaining:
                milestone.status = RoadmapMilestone.Status.COMPLETED
                milestone.completed_at = timezone.now()
                milestone.save(update_fields=["status", "completed_at"])

        return success(RoadmapActionSerializer(action).data)


# ═══════════════════════════════════════════════════════════════════════════
# PROGRESS — Screen: 90 Days Plan header ("+350" banner)
# ═══════════════════════════════════════════════════════════════════════════


class RoadmapProgressView(APIView):
    """
    Overall roadmap progress, including the projected total score gain that
    feeds the '+350' banner on the 90 Days Plan screen.
    """

    @extend_schema(
        tags=["Recovery Roadmap"],
        summary="Overall progress + projected total score gain (+350 banner)",
        responses={200: RoadmapProgressSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        milestones = RoadmapMilestone.objects.filter(user=user)
        total_milestones = milestones.count()
        completed_milestones = milestones.filter(status=RoadmapMilestone.Status.COMPLETED).count()

        actions = RoadmapAction.objects.filter(milestone__user=user)
        total_actions = actions.count()
        completed_actions = actions.filter(status=RoadmapAction.ActionStatus.COMPLETED).count()

        active_milestone = milestones.filter(status=RoadmapMilestone.Status.ACTIVE).first()
        current_month_index = active_milestone.month_index if active_milestone else None

        completed_impact = (
            actions.filter(status=RoadmapAction.ActionStatus.COMPLETED)
            .aggregate(total=Sum("estimated_score_impact"))["total"]
        ) or 0
        projected_total = (
            actions.aggregate(total=Sum("estimated_score_impact"))["total"]
        ) or 0

        return success(RoadmapProgressSerializer({
            "total_milestones": total_milestones,
            "completed_milestones": completed_milestones,
            "total_actions": total_actions,
            "completed_actions": completed_actions,
            "current_month_index": current_month_index,
            "estimated_total_score_impact": completed_impact,
            "projected_total_score_gain": projected_total,
        }).data)
