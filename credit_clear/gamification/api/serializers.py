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


class BadgeWithStatusSerializer(serializers.ModelSerializer):
    """Badge row with the user's earned/locked state — Hub → Rewards screen."""

    is_earned = serializers.BooleanField(read_only=True)
    earned_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = Badge
        fields = ["id", "key", "title", "description", "points_reward", "is_earned", "earned_at"]
        read_only_fields = fields


class RewardsSummarySerializer(serializers.Serializer):
    """GET /gamification/rewards/summary/ — drives the Rewards screen header."""

    total_points = serializers.IntegerField()
    redeemable_cashback = serializers.DecimalField(max_digits=10, decimal_places=2)
    points_per_dollar = serializers.IntegerField()
    badges_earned_count = serializers.IntegerField()
    badges_in_progress_count = serializers.IntegerField()
    badges_locked_count = serializers.IntegerField()
    badges = BadgeWithStatusSerializer(many=True)


class RedeemCashbackRequestSerializer(serializers.Serializer):
    """POST /gamification/rewards/redeem/."""

    amount_dollars = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=1,
        help_text="Cashback amount to redeem in dollars (e.g. 10.00 for $10).",
    )


class RedeemCashbackResponseSerializer(serializers.Serializer):
    redeemed_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    points_spent = serializers.IntegerField()
    points_remaining = serializers.IntegerField()
    redeemed_at = serializers.DateTimeField()
