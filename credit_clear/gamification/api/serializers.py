from rest_framework import serializers

from credit_clear.gamification.models import Badge
from credit_clear.gamification.models import UserPointsBalance
from credit_clear.gamification.models import UserReward


class BadgeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Badge
        fields = ["id", "key", "title", "description", "points_reward"]
        read_only_fields = fields


class UserPointsBalanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserPointsBalance
        fields = [
            "total_points",
            "level",
            "streak_days",
            "longest_streak",
            "last_activity_at",
            "updated_at",
        ]
        read_only_fields = fields


class UserRewardSerializer(serializers.ModelSerializer):
    badge_title = serializers.CharField(
        source="badge.title", read_only=True, default=None,
    )

    class Meta:
        model = UserReward
        fields = [
            "id",
            "badge",
            "badge_title",
            "points_delta",
            "source",
            "reason",
            "awarded_at",
        ]
        read_only_fields = fields


class LeaderboardEntrySerializer(serializers.Serializer):
    rank = serializers.IntegerField()
    user_id = serializers.IntegerField()
    user_name = serializers.CharField()
    total_points = serializers.IntegerField()
    level = serializers.IntegerField()


class GamificationDashboardSerializer(serializers.Serializer):
    balance = UserPointsBalanceSerializer()
    earned_badges = BadgeSerializer(many=True)
    recent_rewards = UserRewardSerializer(many=True)
