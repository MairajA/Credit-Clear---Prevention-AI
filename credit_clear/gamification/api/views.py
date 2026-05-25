from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.gamification.models import Badge
from credit_clear.gamification.models import UserPointsBalance
from credit_clear.gamification.models import UserReward
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import CONFLICT
from credit_clear.utils.response import created
from credit_clear.utils.response import error
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import BadgeSerializer
from .serializers import BadgeWithStatusSerializer
from .serializers import GamificationDashboardSerializer
from .serializers import LeaderboardEntrySerializer
from .serializers import RedeemCashbackRequestSerializer
from .serializers import RedeemCashbackResponseSerializer
from .serializers import RewardsSummarySerializer
from .serializers import UserPointsBalanceSerializer
from .serializers import UserRewardSerializer

logger = logging.getLogger(__name__)


# 100 points = $1. Same conversion used by HubSummaryView so the two
# screens never disagree on what the user can cash out.
POINTS_PER_DOLLAR = 100


# ═══════════════════════════════════════════════════════════════════════════
# BALANCE / REWARDS HISTORY / DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════


class PointsBalanceView(APIView):
    @extend_schema(
        tags=["Gamification"],
        summary="Current points balance, level, streak",
        responses={200: UserPointsBalanceSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err
        balance, _ = UserPointsBalance.objects.get_or_create(user=user)
        return success(UserPointsBalanceSerializer(balance).data)


class RewardListView(APIView):
    @extend_schema(
        tags=["Gamification"],
        summary="Reward history (positive earns + negative redemptions)",
        parameters=[OpenApiParameter(name="source", required=False, type=str)],
        responses={200: UserRewardSerializer(many=True)},
    )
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
        return success(UserRewardSerializer(qs[:100], many=True).data)


# ═══════════════════════════════════════════════════════════════════════════
# BADGES — Hub → Rewards screen list of earned + locked
# ═══════════════════════════════════════════════════════════════════════════


class BadgeListView(APIView):
    @extend_schema(
        tags=["Gamification — Badges"],
        summary="List all active badges (catalog)",
        responses={200: BadgeSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        badges = Badge.objects.filter(is_active=True)
        return success(BadgeSerializer(badges, many=True).data)


class EarnedBadgeListView(APIView):
    @extend_schema(
        tags=["Gamification — Badges"],
        summary="Badges the user has earned",
        responses={200: BadgeSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        earned_ids = (
            UserReward.objects
            .filter(user=user, badge__isnull=False)
            .values_list("badge_id", flat=True)
            .distinct()
        )
        badges = Badge.objects.filter(id__in=earned_ids, is_active=True)
        return success(BadgeSerializer(badges, many=True).data)


# ═══════════════════════════════════════════════════════════════════════════
# REWARDS SUMMARY — Screen: Hub → Rewards
# ═══════════════════════════════════════════════════════════════════════════


class RewardsSummaryView(APIView):
    """
    Drives the Rewards screen — total points, redeemable cashback, badge
    counts (earned / in progress / locked), and the full badge catalog with
    each badge's earned/locked state.
    """

    @extend_schema(
        tags=["Gamification"],
        summary="Rewards screen payload (points + cashback + badge catalog with status)",
        responses={200: RewardsSummarySerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        balance, _ = UserPointsBalance.objects.get_or_create(user=user)
        total_points = balance.total_points

        earned_lookup: dict[int, object] = {}
        for r in (
            UserReward.objects
            .filter(user=user, badge__isnull=False)
            .order_by("badge_id", "-awarded_at")
            .distinct("badge_id")
        ):
            earned_lookup[r.badge_id] = r.awarded_at

        # Annotate every active badge with earned/locked. "In progress" is
        # treated as badges whose points_reward the user has at least 50% of.
        badges = Badge.objects.filter(is_active=True).order_by("points_reward")
        rows = []
        in_progress = 0
        for b in badges:
            is_earned = b.id in earned_lookup
            rows.append({
                "id": b.id,
                "key": b.key,
                "title": b.title,
                "description": b.description,
                "points_reward": b.points_reward,
                "is_earned": is_earned,
                "earned_at": earned_lookup.get(b.id),
            })
            if not is_earned and b.points_reward > 0 and total_points >= b.points_reward * 0.5:
                in_progress += 1

        earned_count = len(earned_lookup)
        locked_count = max(0, badges.count() - earned_count - in_progress)

        return success(RewardsSummarySerializer({
            "total_points": total_points,
            "redeemable_cashback": round(total_points / POINTS_PER_DOLLAR, 2),
            "points_per_dollar": POINTS_PER_DOLLAR,
            "badges_earned_count": earned_count,
            "badges_in_progress_count": in_progress,
            "badges_locked_count": locked_count,
            "badges": rows,
        }).data)


# ═══════════════════════════════════════════════════════════════════════════
# REDEEM CASHBACK — Screen: Hub → Rewards → "Redeem $10 Cashback"
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class RedeemCashbackView(APIView):
    """
    Convert `amount_dollars × POINTS_PER_DOLLAR` from the user's balance
    into cashback. The redemption is logged as a negative `UserReward` so
    the rewards history reflects it.
    """

    @extend_schema(
        tags=["Gamification"],
        summary="Redeem cashback (deducts points + records redemption in history)",
        request=RedeemCashbackRequestSerializer,
        responses={201: RedeemCashbackResponseSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = RedeemCashbackRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        amount = serializer.validated_data["amount_dollars"]
        points_needed = int(amount * POINTS_PER_DOLLAR)

        with transaction.atomic():
            balance, _ = UserPointsBalance.objects.select_for_update().get_or_create(user=user)
            if balance.total_points < points_needed:
                return error(
                    f"Not enough points. {points_needed} required, {balance.total_points} available.",
                    code=CONFLICT,
                    status=409,
                )

            balance.total_points -= points_needed
            balance.save(update_fields=["total_points", "updated_at"])

            UserReward.objects.create(
                user=user,
                badge=None,
                points_delta=-points_needed,
                source="",  # source choices don't include redemption — keep blank
                reason=f"Cashback redeemed: ${amount}",
            )

        # TODO(integration): trigger the payout via Stripe / Plaid Transfer here.
        logger.info("Cashback redeemed: user=%s amount=$%s points=%s", user.id, amount, points_needed)

        return created(RedeemCashbackResponseSerializer({
            "redeemed_amount": amount,
            "points_spent": points_needed,
            "points_remaining": balance.total_points,
            "redeemed_at": timezone.now(),
        }).data)


# ═══════════════════════════════════════════════════════════════════════════
# LEADERBOARD / DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════


class LeaderboardView(APIView):
    @extend_schema(
        tags=["Gamification"],
        summary="Top users by points",
        responses={200: LeaderboardEntrySerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        top = (
            UserPointsBalance.objects
            .select_related("user")
            .order_by("-total_points")[:20]
        )
        entries = [
            {
                "rank": rank,
                "user_id": b.user_id,
                "user_name": b.user.name or "Anonymous",
                "total_points": b.total_points,
                "level": b.level,
            }
            for rank, b in enumerate(top, start=1)
        ]
        return success(LeaderboardEntrySerializer(entries, many=True).data)


class GamificationDashboardView(APIView):
    @extend_schema(
        tags=["Gamification"],
        summary="Aggregated gamification overview",
        responses={200: GamificationDashboardSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        balance, _ = UserPointsBalance.objects.get_or_create(user=user)
        earned_ids = (
            UserReward.objects
            .filter(user=user, badge__isnull=False)
            .values_list("badge_id", flat=True)
            .distinct()
        )
        earned_badges = Badge.objects.filter(id__in=earned_ids, is_active=True)
        recent_rewards = (
            UserReward.objects
            .filter(user=user)
            .select_related("badge")
            .order_by("-awarded_at")[:10]
        )

        return success(GamificationDashboardSerializer({
            "balance": UserPointsBalanceSerializer(balance).data,
            "earned_badges": BadgeSerializer(earned_badges, many=True).data,
            "recent_rewards": UserRewardSerializer(recent_rewards, many=True).data,
        }).data)
