from django.urls import path

from credit_clear.users.api.views import AppSettingsView
from credit_clear.users.api.views import LoginView
from credit_clear.users.api.views import LogoutView
from credit_clear.users.api.views import MeView
from credit_clear.users.api.views import OTPResendView
from credit_clear.users.api.views import OnboardingAdvanceView
from credit_clear.users.api.views import OnboardingStatusView
from credit_clear.users.api.views import PasswordChangeApiView
from credit_clear.users.api.views import PasswordResetConfirmView
from credit_clear.users.api.views import PasswordResetRequestView
from credit_clear.users.api.views import PasswordResetVerifyView
from credit_clear.users.api.views import PhoneSubmitView
from credit_clear.users.api.views import PhoneVerifyView
from credit_clear.users.api.views import RefreshTokenView
from credit_clear.users.api.views import RegisterView
from credit_clear.users.api.views import SharedAccessAcceptView
from credit_clear.users.api.views import SharedAccessDeclineView
from credit_clear.users.api.views import SharedAccessDetailView
from credit_clear.users.api.views import SharedAccessListView
from credit_clear.users.api.views import SharedAccessRevokeView

app_name = "users_api"

urlpatterns = [
    # Auth
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("token/refresh/", RefreshTokenView.as_view(), name="token_refresh"),
    # Profile
    path("me/", MeView.as_view(), name="me"),
    # Phone verification
    path("phone/submit/", PhoneSubmitView.as_view(), name="phone_submit"),
    path("phone/verify/", PhoneVerifyView.as_view(), name="phone_verify"),
    # OTP resend
    path("otp/resend/", OTPResendView.as_view(), name="otp_resend"),
    # Onboarding progress
    path("onboarding/status/", OnboardingStatusView.as_view(), name="onboarding_status"),
    path("onboarding/advance/", OnboardingAdvanceView.as_view(), name="onboarding_advance"),
    # Password — change + OTP-based forgot-password flow
    path("password/change/", PasswordChangeApiView.as_view(), name="password_change"),
    path("password/reset/request/", PasswordResetRequestView.as_view(), name="password_reset_request"),
    path("password/reset/verify/", PasswordResetVerifyView.as_view(), name="password_reset_verify"),
    path("password/reset/confirm/", PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    # Shared Access / Couples
    path("shared/", SharedAccessListView.as_view(), name="shared_list"),
    path("shared/<int:pk>/", SharedAccessDetailView.as_view(), name="shared_detail"),
    path("shared/<int:pk>/accept/", SharedAccessAcceptView.as_view(), name="shared_accept"),
    path("shared/<int:pk>/decline/", SharedAccessDeclineView.as_view(), name="shared_decline"),
    path("shared/<int:pk>/revoke/", SharedAccessRevokeView.as_view(), name="shared_revoke"),
    # App Settings
    path("settings/", AppSettingsView.as_view(), name="app_settings"),
]
