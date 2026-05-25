from rest_framework import serializers

from credit_clear.recovery_roadmap.models import RoadmapAction
from credit_clear.recovery_roadmap.models import RoadmapMilestone


class RoadmapActionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RoadmapAction
        fields = [
            "id",
            "milestone",
            "action_type",
            "title",
            "description",
            "order",
            "status",
            "estimated_score_impact",
            "target_date",
            "completed_at",
            "linked_case_id",
        ]
        read_only_fields = ["id", "completed_at"]


class RoadmapMilestoneListSerializer(serializers.ModelSerializer):
    """
    Used by the 90-Days Plan tabs. `start_date` / `end_date` are derived
    from the parent RecoveryPlan + month_index (each month = 30 days).
    """

    action_count = serializers.IntegerField(read_only=True)
    completed_action_count = serializers.IntegerField(read_only=True)
    total_score_impact = serializers.SerializerMethodField()
    progress_label = serializers.SerializerMethodField(
        help_text="'1/3' style label shown on each month card",
    )
    start_date = serializers.SerializerMethodField()
    end_date = serializers.SerializerMethodField()

    class Meta:
        model = RoadmapMilestone
        fields = [
            "id",
            "recovery_plan",
            "month_index",
            "title",
            "status",
            "started_at",
            "completed_at",
            "start_date",
            "end_date",
            "action_count",
            "completed_action_count",
            "total_score_impact",
            "progress_label",
        ]
        read_only_fields = fields

    def get_total_score_impact(self, obj: RoadmapMilestone) -> int:
        return sum(a.estimated_score_impact or 0 for a in obj.actions.all())

    def get_progress_label(self, obj: RoadmapMilestone) -> str:
        total = getattr(obj, "action_count", None)
        done = getattr(obj, "completed_action_count", None)
        if total is None:
            total = obj.actions.count()
        if done is None:
            done = obj.actions.filter(status=RoadmapAction.ActionStatus.COMPLETED).count()
        return f"{done}/{total}"

    def get_start_date(self, obj: RoadmapMilestone) -> str | None:
        d = _milestone_window(obj)[0]
        return d.isoformat() if d else None

    def get_end_date(self, obj: RoadmapMilestone) -> str | None:
        d = _milestone_window(obj)[1]
        return d.isoformat() if d else None


def _milestone_window(milestone: RoadmapMilestone):
    """Return (start_date, end_date) for the month a milestone covers."""
    from datetime import timedelta
    plan = milestone.recovery_plan
    plan_start = plan.created_at.date() if plan else milestone.started_at
    if plan_start is None:
        return None, None
    start = plan_start + timedelta(days=30 * (milestone.month_index - 1))
    end = plan_start + timedelta(days=30 * milestone.month_index)
    return start, end


class RoadmapMilestoneSerializer(serializers.ModelSerializer):
    actions = RoadmapActionSerializer(many=True, read_only=True)
    total_score_impact = serializers.SerializerMethodField()
    start_date = serializers.SerializerMethodField()
    end_date = serializers.SerializerMethodField()

    class Meta:
        model = RoadmapMilestone
        fields = [
            "id",
            "recovery_plan",
            "month_index",
            "title",
            "details",
            "status",
            "started_at",
            "completed_at",
            "start_date",
            "end_date",
            "total_score_impact",
            "actions",
        ]
        read_only_fields = [
            "id", "started_at", "completed_at",
            "start_date", "end_date", "total_score_impact",
        ]

    def get_total_score_impact(self, obj: RoadmapMilestone) -> int:
        return sum(a.estimated_score_impact or 0 for a in obj.actions.all())

    def get_start_date(self, obj: RoadmapMilestone) -> str | None:
        d = _milestone_window(obj)[0]
        return d.isoformat() if d else None

    def get_end_date(self, obj: RoadmapMilestone) -> str | None:
        d = _milestone_window(obj)[1]
        return d.isoformat() if d else None


class RoadmapProgressSerializer(serializers.Serializer):
    total_milestones = serializers.IntegerField()
    completed_milestones = serializers.IntegerField()
    total_actions = serializers.IntegerField()
    completed_actions = serializers.IntegerField()
    current_month_index = serializers.IntegerField(allow_null=True)
    estimated_total_score_impact = serializers.IntegerField()
    # NEW: projected total for the 90-Days Plan header gauge.
    projected_total_score_gain = serializers.IntegerField(
        help_text="Sum of estimated_score_impact across ALL actions (+350 banner)",
    )
