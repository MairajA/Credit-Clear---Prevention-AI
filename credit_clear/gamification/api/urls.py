from django.urls import path

from .views import BadgeListView
from .views import EarnedBadgeListView
from .views import GamificationDashboardView
from .views import LeaderboardView
from .views import PointsBalanceView
from .views import RewardListView

app_name = "gamification_api"

urlpatterns = [
    # Dashboard
    path("dashboard/", GamificationDashboardView.as_view(), name="dashboard"),
    # Balance
    path("balance/", PointsBalanceView.as_view(), name="balance"),
    # Rewards
    path("rewards/", RewardListView.as_view(), name="reward_list"),
    # Badges
    path("badges/", BadgeListView.as_view(), name="badge_list"),
    path("badges/earned/", EarnedBadgeListView.as_view(), name="earned_badge_list"),
    # Leaderboard
    path("leaderboard/", LeaderboardView.as_view(), name="leaderboard"),
]
