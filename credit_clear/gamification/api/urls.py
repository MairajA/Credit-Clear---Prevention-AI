from django.urls import path

from .views import BadgeListView
from .views import EarnedBadgeListView
from .views import GamificationDashboardView
from .views import LeaderboardView
from .views import PointsBalanceView
from .views import RedeemCashbackView
from .views import RewardListView
from .views import RewardsSummaryView

app_name = "gamification_api"

urlpatterns = [
    # Dashboard
    path("dashboard/", GamificationDashboardView.as_view(), name="dashboard"),
    # Balance
    path("balance/", PointsBalanceView.as_view(), name="balance"),
    # Rewards
    path("rewards/", RewardListView.as_view(), name="reward_list"),
    path("rewards/summary/", RewardsSummaryView.as_view(), name="rewards_summary"),
    path("rewards/redeem/", RedeemCashbackView.as_view(), name="redeem_cashback"),
    # Badges
    path("badges/", BadgeListView.as_view(), name="badge_list"),
    path("badges/earned/", EarnedBadgeListView.as_view(), name="earned_badge_list"),
    # Leaderboard
    path("leaderboard/", LeaderboardView.as_view(), name="leaderboard"),
]
