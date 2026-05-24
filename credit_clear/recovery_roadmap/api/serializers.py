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
    action_count = serializers.IntegerField(read_only=True)
    completed_action_count = serializers.IntegerField(read_only=True)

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
            "action_count",
            "completed_action_count",
        ]
        read_only_fields = fields


class RoadmapMilestoneSerializer(serializers.ModelSerializer):
    actions = RoadmapActionSerializer(many=True, read_only=True)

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
            "actions",
        ]
        read_only_fields = ["id", "started_at", "completed_at"]


class RoadmapProgressSerializer(serializers.Serializer):
    total_milestones = serializers.IntegerField()
    completed_milestones = serializers.IntegerField()
    total_actions = serializers.IntegerField()
    completed_actions = serializers.IntegerField()
    current_month_index = serializers.IntegerField(allow_null=True)
    estimated_total_score_impact = serializers.IntegerField()
