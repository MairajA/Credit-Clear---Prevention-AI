from __future__ import annotations

import logging

from rest_framework.views import APIView

from credit_clear.gamification.models import Badge
from credit_clear.gamification.models import UserPointsBalance
from credit_clear.gamification.models import UserReward
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import success

from .serializers import BadgeSerializer
from .serializers import GamificationDashboardSerializer
from .serializers import LeaderboardEntrySerializer
from .serializers import UserPointsBalanceSerializer
from .serializers import UserRewardSerializer

logger = logging.getLogger(__name__)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  BALANCE                                                                 ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class PointsBalanceView(APIView):
    """
    GET /api/v1/gamification/balance/
    Get user's current points balance, level, and streak.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        balance, _ = UserPointsBalance.objects.get_or_create(user=user)
        serializer = UserPointsBalanceSerializer(balance)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  REWARDS                                                                 ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class RewardListView(APIView):
    """
    GET /api/v1/gamification/rewards/
    List user's reward history.

    Query params: source
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            UserReward.objects
            .filter(user=user)
            .select_related("badge")
            .order_by("-awarded_at")
        )

        source = request.query_params.get("source")
        if source:
            qs = qs.filter(source=source)

        serializer = UserRewardSerializer(qs[:100], many=True)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  BADGES                                                                  ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class BadgeListView(APIView):
    """
    GET /api/v1/gamification/badges/
    List all available badges.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        badges = Badge.objects.filter(is_active=True)
        serializer = BadgeSerializer(badges, many=True)
        return success(serializer.data)


class EarnedBadgeListView(APIView):
    """
    GET /api/v1/gamification/badges/earned/
    List badges the user has earned.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        earned_badge_ids = (
            UserReward.objects
            .filter(user=user, badge__isnull=False)
            .values_list("badge_id", flat=True)
            .distinct()
        )
        badges = Badge.objects.filter(id__in=earned_badge_ids, is_active=True)
        serializer = BadgeSerializer(badges, many=True)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  LEADERBOARD                                                             ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class LeaderboardView(APIView):
    """
    GET /api/v1/gamification/leaderboard/
    Top users by points.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        top = (
            UserPointsBalance.objects
            .select_related("user")
            .order_by("-total_points")[:20]
        )

        entries = []
        for rank, balance in enumerate(top, start=1):
            entries.append({
                "rank": rank,
                "user_id": balance.user_id,
                "user_name": balance.user.name or "Anonymous",
                "total_points": balance.total_points,
                "level": balance.level,
            })

        serializer = LeaderboardEntrySerializer(entries, many=True)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  DASHBOARD                                                               ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class GamificationDashboardView(APIView):
    """
    GET /api/v1/gamification/dashboard/
    Aggregated gamification overview.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        balance, _ = UserPointsBalance.objects.get_or_create(user=user)

        earned_badge_ids = (
            UserReward.objects
            .filter(user=user, badge__isnull=False)
            .values_list("badge_id", flat=True)
            .distinct()
        )
        earned_badges = Badge.objects.filter(id__in=earned_badge_ids, is_active=True)

        recent_rewards = (
            UserReward.objects
            .filter(user=user)
            .select_related("badge")
            .order_by("-awarded_at")[:10]
        )

        data = {
            "balance": UserPointsBalanceSerializer(balance).data,
            "earned_badges": BadgeSerializer(earned_badges, many=True).data,
            "recent_rewards": UserRewardSerializer(recent_rewards, many=True).data,
        }
        serializer = GamificationDashboardSerializer(data)
        return success(serializer.data)
