"""
Auth + user API views.

Every view uses a DRF serializer for input validation (so drf-spectacular
emits the request body schema into Swagger) and the shared response
wrapper (success / error / created / validation_error / ...) so the
frontend can rely on a single response shape across the whole API.
"""

from __future__ import annotations

import logging

from django.contrib.auth import get_user_model
from django.contrib.auth import login
from django.contrib.auth import logout
from django.contrib.auth import update_session_auth_hash
from django.db.models import Q
from django.http import HttpRequest
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiResponse
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.users.api.otp import generate_otp
from credit_clear.users.api.otp import verify_otp
from credit_clear.users.api.serializers import LoginSerializer
from credit_clear.users.api.serializers import LogoutSerializer
from credit_clear.users.api.serializers import OTPResendSerializer
from credit_clear.users.api.serializers import OTPVerifySerializer
from credit_clear.users.api.serializers import OnboardingAdvanceSerializer
from credit_clear.users.api.serializers import PasswordChangeSerializer
from credit_clear.users.api.serializers import PasswordResetConfirmSerializer
from credit_clear.users.api.serializers import PasswordResetRequestSerializer
from credit_clear.users.api.serializers import PasswordResetVerifySerializer
from credit_clear.users.api.serializers import PhoneSubmitSerializer
from credit_clear.users.api.serializers import ProfileUpdateSerializer
from credit_clear.users.api.serializers import RefreshTokenSerializer
from credit_clear.users.api.serializers import RegisterSerializer
from credit_clear.users.api.serializers import SharedAccessInviteSerializer
from credit_clear.users.api.serializers import SharedAccessListSerializer
from credit_clear.users.api.serializers import SharedAccessSerializer
from credit_clear.users.api.serializers import TokenPairSerializer
from credit_clear.users.api.serializers import UserAppSettingsSerializer
from credit_clear.users.api.serializers import UserSerializer
from credit_clear.users.api.services import confirm_password_reset
from credit_clear.users.api.services import issue_token_pair_for_user
from credit_clear.users.api.services import register_user
from credit_clear.users.api.services import request_password_reset_otp
from credit_clear.users.api.services import verify_password_reset_otp
from credit_clear.users.api.tokens import TokenError
from credit_clear.users.api.tokens import decode_refresh_token
from credit_clear.users.api.tokens import revoke_refresh_token
from credit_clear.users.models import SharedAccess
from credit_clear.users.models import UserAppSettings
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import AUTH_ERROR
from credit_clear.utils.response import VALIDATION_ERROR
from credit_clear.utils.response import DetailResponseSerializer
from credit_clear.utils.response import auth_error
from credit_clear.utils.response import conflict
from credit_clear.utils.response import created
from credit_clear.utils.response import error
from credit_clear.utils.response import not_found
from credit_clear.utils.response import rate_limited
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

User = get_user_model()
logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════


def _serialize_user(user: User) -> dict:
    return UserSerializer(user).data


def _json_body(request: HttpRequest) -> dict:
    """
    Legacy JSON body parser — kept for back-compat with apps that still
    pre-parse the body before handing it to a serializer. New code should
    use `request.data` directly with DRF serializers.
    """
    import json
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return {}


# ═══════════════════════════════════════════════════════════════════════════
# REGISTER / LOGIN / LOGOUT / REFRESH
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class RegisterView(APIView):
    """Screen: Basic Signup — name, email, password, confirm_password, terms."""

    authentication_classes: list = []
    permission_classes: list = []

    @extend_schema(
        tags=["Auth"],
        summary="Register a new user",
        request=RegisterSerializer,
        responses={201: OpenApiResponse(description="User + token pair")},
    )
    def post(self, request: HttpRequest):
        serializer = RegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data
        user = register_user(
            email=data["email"],
            password=data["password"],
            name=data["name"],
            marketing_consent=data.get("marketing_consent", False),
        )
        login(request, user)
        tokens = issue_token_pair_for_user(user)
        return created({"user": _serialize_user(user), "tokens": tokens})


@method_decorator(csrf_exempt, name="dispatch")
class LoginView(APIView):
    """Screen: Login — email + password."""

    authentication_classes: list = []
    permission_classes: list = []

    @extend_schema(
        tags=["Auth"],
        summary="Login with email and password",
        request=LoginSerializer,
        responses={200: OpenApiResponse(description="User + token pair")},
    )
    def post(self, request: HttpRequest):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                "Invalid credentials.",
                code=AUTH_ERROR,
                status=401,
                errors=serializer.errors,
            )
        user = serializer.validated_data["user"]
        login(request, user)
        tokens = issue_token_pair_for_user(user)
        return success({"user": _serialize_user(user), "tokens": tokens})


@method_decorator(csrf_exempt, name="dispatch")
class RefreshTokenView(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    @extend_schema(
        tags=["Auth"],
        summary="Exchange a refresh token for a new access/refresh pair",
        request=RefreshTokenSerializer,
        responses={200: TokenPairSerializer},
    )
    def post(self, request: HttpRequest):
        serializer = RefreshTokenSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)
        try:
            payload = decode_refresh_token(serializer.validated_data["refresh_token"])
        except TokenError as exc:
            return auth_error(str(exc))

        revoke_refresh_token(payload)
        user_id = payload.get("sub")
        if user_id is None:
            return auth_error("Invalid refresh token payload.")
        try:
            user = User.objects.get(pk=int(user_id), is_active=True)
        except (User.DoesNotExist, ValueError):
            return auth_error("User not found.")
        return success({"tokens": issue_token_pair_for_user(user)})


@method_decorator(csrf_exempt, name="dispatch")
class LogoutView(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    @extend_schema(
        tags=["Auth"],
        summary="Logout (optionally revoke the refresh token)",
        request=LogoutSerializer,
        responses={200: OpenApiResponse(description="Logged out")},
    )
    def post(self, request: HttpRequest):
        serializer = LogoutSerializer(data=request.data)
        if serializer.is_valid():
            refresh_token = serializer.validated_data.get("refresh_token")
            if refresh_token:
                try:
                    payload = decode_refresh_token(refresh_token)
                    revoke_refresh_token(payload)
                except TokenError:
                    pass
        logout(request)
        return success({"detail": "Logged out successfully."})


# ═══════════════════════════════════════════════════════════════════════════
# PHONE VERIFICATION
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class PhoneSubmitView(APIView):
    """Screen: Signup phone number — saves phone & dispatches OTP."""

    @extend_schema(
        tags=["Auth — Phone"],
        summary="Save phone number and send 4-digit OTP",
        request=PhoneSubmitSerializer,
        responses={200: OpenApiResponse(description="OTP dispatched")},
    )
    def post(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = PhoneSubmitSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        data = serializer.validated_data
        user.phone_number = data["phone_number"]
        user.phone_country_code = data["phone_country_code"]
        user.save(update_fields=["phone_number", "phone_country_code"])

        full_phone = f"{user.phone_country_code}{user.phone_number}"
        code = generate_otp("phone_verify", full_phone)
        if code is None:
            return rate_limited("Please wait before requesting a new code.")

        # TODO(integration): send via Twilio once TWILIO_* env vars are wired.
        logger.info("Phone OTP for %s: %s", full_phone, code)

        return success({"detail": "Verification code sent.", "phone_number": user.phone_number})


@method_decorator(csrf_exempt, name="dispatch")
class PhoneVerifyView(APIView):
    """Screen: Phone Number Verification — 4-digit OTP entry."""

    @extend_schema(
        tags=["Auth — Phone"],
        summary="Verify the 4-digit phone OTP",
        request=OTPVerifySerializer,
        responses={200: UserSerializer},
    )
    def post(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = OTPVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        if not user.phone_number:
            return error(
                "No phone number on file. Submit phone number first.",
                code=VALIDATION_ERROR,
                status=400,
            )

        full_phone = f"{user.phone_country_code}{user.phone_number}"
        if not verify_otp("phone_verify", full_phone, serializer.validated_data["code"]):
            return error(
                "Invalid or expired verification code.",
                code=VALIDATION_ERROR,
                status=400,
            )

        user.phone_verified_at = timezone.now()
        if user.onboarding_step == User.OnboardingStep.REGISTERED:
            user.onboarding_step = User.OnboardingStep.PHONE_VERIFIED
        user.save(update_fields=["phone_verified_at", "onboarding_step"])

        return success({"detail": "Phone verified successfully.", "user": _serialize_user(user)})


@method_decorator(csrf_exempt, name="dispatch")
class OTPResendView(APIView):
    """Resend OTP for phone / email / password reset flows."""

    @extend_schema(
        tags=["Auth — Phone"],
        summary="Resend an OTP",
        request=OTPResendSerializer,
        responses={200: OpenApiResponse(description="OTP dispatched")},
    )
    def post(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = OTPResendSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        purpose = serializer.validated_data["purpose"]
        if purpose == "phone_verify":
            if not user.phone_number:
                return error("No phone number on file.", code=VALIDATION_ERROR, status=400)
            identifier = f"{user.phone_country_code}{user.phone_number}"
        else:
            identifier = user.email

        code = generate_otp(purpose, identifier)
        if code is None:
            return rate_limited("Please wait before requesting a new code.")

        logger.info("OTP resend [%s] for %s: %s", purpose, identifier, code)
        return success({"detail": "Verification code sent."})


# ═══════════════════════════════════════════════════════════════════════════
# PROFILE — /me/
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class MeView(APIView):
    """Screen: Welcome / Profile — fetch + partial update."""

    @extend_schema(tags=["Profile"], summary="Get authenticated user", responses={200: UserSerializer})
    def get(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err
        return success(_serialize_user(user))

    @extend_schema(
        tags=["Profile"],
        summary="Partial update of the authenticated user",
        request=ProfileUpdateSerializer,
        responses={200: UserSerializer},
    )
    def patch(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = ProfileUpdateSerializer(data=request.data, partial=True)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        update_fields: list[str] = []
        for field, value in serializer.validated_data.items():
            if value is None or value == "":
                continue
            setattr(user, field, value)
            update_fields.append(field)

        if update_fields:
            user.save(update_fields=update_fields)

        return success(_serialize_user(user))


# ═══════════════════════════════════════════════════════════════════════════
# ONBOARDING
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class OnboardingStatusView(APIView):
    @extend_schema(
        tags=["Onboarding"],
        summary="Get onboarding progress",
        responses={200: OpenApiResponse(description="Onboarding step + per-step boolean map")},
    )
    def get(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err
        return success({
            "onboarding_step": user.onboarding_step,
            "is_complete": user.is_onboarding_complete,
            "steps": {
                "registered": True,
                "phone_verified": user.is_phone_verified,
                "accounts_connected": user.onboarding_step in (
                    User.OnboardingStep.ACCOUNTS_CONNECTED,
                    User.OnboardingStep.CARDS_CONFIRMED,
                    User.OnboardingStep.BILLS_ADDED,
                    User.OnboardingStep.ANALYSIS_COMPLETE,
                    User.OnboardingStep.COMPLETED,
                ),
                "cards_confirmed": user.onboarding_step in (
                    User.OnboardingStep.CARDS_CONFIRMED,
                    User.OnboardingStep.BILLS_ADDED,
                    User.OnboardingStep.ANALYSIS_COMPLETE,
                    User.OnboardingStep.COMPLETED,
                ),
                "bills_added": user.onboarding_step in (
                    User.OnboardingStep.BILLS_ADDED,
                    User.OnboardingStep.ANALYSIS_COMPLETE,
                    User.OnboardingStep.COMPLETED,
                ),
                "analysis_complete": user.onboarding_step in (
                    User.OnboardingStep.ANALYSIS_COMPLETE,
                    User.OnboardingStep.COMPLETED,
                ),
                "completed": user.onboarding_step == User.OnboardingStep.COMPLETED,
            },
        })


@method_decorator(csrf_exempt, name="dispatch")
class OnboardingAdvanceView(APIView):
    """Advance the onboarding state machine."""

    STEP_ORDER = [
        User.OnboardingStep.REGISTERED,
        User.OnboardingStep.PHONE_VERIFIED,
        User.OnboardingStep.ACCOUNTS_CONNECTED,
        User.OnboardingStep.CARDS_CONFIRMED,
        User.OnboardingStep.BILLS_ADDED,
        User.OnboardingStep.ANALYSIS_COMPLETE,
        User.OnboardingStep.COMPLETED,
    ]

    @extend_schema(
        tags=["Onboarding"],
        summary="Advance to next (or explicit) onboarding step",
        request=OnboardingAdvanceSerializer,
        responses={200: OpenApiResponse(description="New onboarding_step + is_complete flag")},
    )
    def post(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = OnboardingAdvanceSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        target_step = serializer.validated_data.get("step")
        if target_step:
            user.onboarding_step = target_step
        else:
            try:
                current_idx = self.STEP_ORDER.index(user.onboarding_step)
            except ValueError:
                current_idx = 0
            next_idx = min(current_idx + 1, len(self.STEP_ORDER) - 1)
            user.onboarding_step = self.STEP_ORDER[next_idx]

        update_fields = ["onboarding_step"]
        if user.onboarding_step == User.OnboardingStep.COMPLETED:
            user.onboarding_completed_at = timezone.now()
            update_fields.append("onboarding_completed_at")

        user.save(update_fields=update_fields)
        return success({
            "onboarding_step": user.onboarding_step,
            "is_complete": user.is_onboarding_complete,
        })


# ═══════════════════════════════════════════════════════════════════════════
# PASSWORD — Change + Forgot (OTP flow)
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class PasswordChangeApiView(APIView):
    @extend_schema(
        tags=["Password"],
        summary="Authenticated password change",
        request=PasswordChangeSerializer,
        responses={200: DetailResponseSerializer},
    )
    def post(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = PasswordChangeSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        if not user.check_password(serializer.validated_data["current_password"]):
            return error("Current password is incorrect.", code=VALIDATION_ERROR, status=400)

        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)
        return success({"detail": "Password changed successfully."})


@method_decorator(csrf_exempt, name="dispatch")
class PasswordResetRequestView(APIView):
    """
    Screen: Forgot Password — accepts email OR phone number.

    Always returns success to avoid user enumeration.
    """

    authentication_classes: list = []
    permission_classes: list = []

    @extend_schema(
        tags=["Password"],
        summary="Request a password reset OTP (email or phone)",
        request=PasswordResetRequestSerializer,
        responses={200: DetailResponseSerializer},
    )
    def post(self, request: HttpRequest):
        serializer = PasswordResetRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        request_password_reset_otp(serializer.validated_data["identifier"])

        return success({
            "detail": "If an account matches, a reset code has been sent.",
        })


@method_decorator(csrf_exempt, name="dispatch")
class PasswordResetVerifyView(APIView):
    """
    Screen: Verify Email (4-digit OTP).

    On success returns a short-lived reset_token used by the confirm step.
    """

    authentication_classes: list = []
    permission_classes: list = []

    @extend_schema(
        tags=["Password"],
        summary="Verify the password reset OTP",
        request=PasswordResetVerifySerializer,
        responses={
            200: OpenApiResponse(description="Returns reset_token (5 min TTL)"),
        },
    )
    def post(self, request: HttpRequest):
        serializer = PasswordResetVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        reset_token = verify_password_reset_otp(
            identifier=serializer.validated_data["identifier"],
            code=serializer.validated_data["code"],
        )
        if not reset_token:
            return error(
                "Invalid or expired verification code.",
                code=VALIDATION_ERROR,
                status=400,
            )
        return success({"reset_token": reset_token, "expires_in": 300})


@method_decorator(csrf_exempt, name="dispatch")
class PasswordResetConfirmView(APIView):
    """Set new password using the reset_token from the verify step."""

    authentication_classes: list = []
    permission_classes: list = []

    @extend_schema(
        tags=["Password"],
        summary="Confirm password reset using reset_token",
        request=PasswordResetConfirmSerializer,
        responses={200: DetailResponseSerializer},
    )
    def post(self, request: HttpRequest):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        ok = confirm_password_reset(
            reset_token=serializer.validated_data["reset_token"],
            new_password=serializer.validated_data["new_password"],
        )
        if not ok:
            return error(
                "Invalid or expired reset token.",
                code=VALIDATION_ERROR,
                status=400,
            )
        return success({"detail": "Password reset successful."})


# ═══════════════════════════════════════════════════════════════════════════
# SHARED ACCESS / COUPLES
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class SharedAccessListView(APIView):
    @extend_schema(
        tags=["Shared Access"],
        summary="List sent & received shares",
        operation_id="auth_shared_list",
        responses={200: SharedAccessListSerializer(many=True)},
    )
    def get(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            SharedAccess.objects
            .filter(Q(owner=user) | Q(partner=user))
            .select_related("owner")
            .order_by("-invited_at")
        )

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        return success(SharedAccessListSerializer(qs[:50], many=True).data)

    @extend_schema(
        tags=["Shared Access"],
        summary="Invite a partner to share access",
        request=SharedAccessInviteSerializer,
        responses={201: SharedAccessSerializer},
    )
    def post(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = SharedAccessInviteSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        partner_email = serializer.validated_data["partner_email"]
        if partner_email == user.email:
            return validation_error({"partner_email": "Cannot share with yourself."})

        exists = SharedAccess.objects.filter(
            owner=user,
            partner_email=partner_email,
            status__in=[SharedAccess.Status.PENDING, SharedAccess.Status.ACCEPTED],
        ).exists()
        if exists:
            return conflict("An active invitation already exists for this email.")

        try:
            partner_user = User.objects.get(email=partner_email)
        except User.DoesNotExist:
            partner_user = None

        shared = SharedAccess.objects.create(
            owner=user,
            partner=partner_user,
            partner_email=partner_email,
            nickname=serializer.validated_data.get("nickname", ""),
            permission=serializer.validated_data["permission"],
            share_budgets=serializer.validated_data["share_budgets"],
            share_savings=serializer.validated_data["share_savings"],
            share_accounts=serializer.validated_data["share_accounts"],
            share_credit_score=serializer.validated_data["share_credit_score"],
        )
        return created(SharedAccessSerializer(shared).data)


@method_decorator(csrf_exempt, name="dispatch")
class SharedAccessDetailView(APIView):
    @extend_schema(
        tags=["Shared Access"],
        summary="Retrieve a single share",
        operation_id="auth_shared_retrieve",
        responses={200: SharedAccessSerializer},
    )
    def get(self, request: HttpRequest, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            shared = SharedAccess.objects.select_related("owner").get(pk=pk)
        except SharedAccess.DoesNotExist:
            return not_found("Shared access not found.")

        if shared.owner != user and shared.partner != user:
            return not_found("Shared access not found.")

        return success(SharedAccessSerializer(shared).data)

    @extend_schema(
        tags=["Shared Access"],
        summary="Update share permissions (owner only)",
        request=SharedAccessSerializer,
        responses={200: SharedAccessSerializer},
    )
    def patch(self, request: HttpRequest, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            shared = SharedAccess.objects.get(pk=pk, owner=user)
        except SharedAccess.DoesNotExist:
            return not_found("Shared access not found.")

        serializer = SharedAccessSerializer(shared, data=request.data, partial=True)
        if not serializer.is_valid():
            return validation_error(serializer.errors)
        serializer.save()
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class SharedAccessAcceptView(APIView):
    @extend_schema(
        tags=["Shared Access"],
        summary="Partner accepts the invitation",
        request=None,
        responses={200: SharedAccessSerializer},
    )
    def post(self, request: HttpRequest, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            shared = SharedAccess.objects.get(pk=pk, partner=user)
        except SharedAccess.DoesNotExist:
            try:
                shared = SharedAccess.objects.get(pk=pk, partner_email=user.email)
            except SharedAccess.DoesNotExist:
                return not_found("Invitation not found.")

        if shared.status != SharedAccess.Status.PENDING:
            return validation_error({"status": "Invitation is no longer pending."})

        shared.status = SharedAccess.Status.ACCEPTED
        shared.partner = user
        shared.accepted_at = timezone.now()
        shared.save(update_fields=["status", "partner", "accepted_at"])
        return success(SharedAccessSerializer(shared).data)


@method_decorator(csrf_exempt, name="dispatch")
class SharedAccessDeclineView(APIView):
    @extend_schema(
        tags=["Shared Access"],
        summary="Partner declines the invitation",
        request=None,
        responses={200: DetailResponseSerializer},
    )
    def post(self, request: HttpRequest, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            shared = SharedAccess.objects.get(pk=pk, partner_email=user.email)
        except SharedAccess.DoesNotExist:
            return not_found("Invitation not found.")

        if shared.status != SharedAccess.Status.PENDING:
            return validation_error({"status": "Invitation is no longer pending."})

        shared.status = SharedAccess.Status.DECLINED
        shared.save(update_fields=["status"])
        return success({"detail": "Invitation declined."})


@method_decorator(csrf_exempt, name="dispatch")
class SharedAccessRevokeView(APIView):
    @extend_schema(
        tags=["Shared Access"],
        summary="Owner revokes access",
        request=None,
        responses={200: DetailResponseSerializer},
    )
    def post(self, request: HttpRequest, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            shared = SharedAccess.objects.get(pk=pk, owner=user)
        except SharedAccess.DoesNotExist:
            return not_found("Shared access not found.")

        if shared.status in (SharedAccess.Status.DECLINED, SharedAccess.Status.REVOKED):
            return validation_error({"status": "Already inactive."})

        shared.status = SharedAccess.Status.REVOKED
        shared.revoked_at = timezone.now()
        shared.save(update_fields=["status", "revoked_at"])
        return success({"detail": "Access revoked."})


# ═══════════════════════════════════════════════════════════════════════════
# APP SETTINGS
# ═══════════════════════════════════════════════════════════════════════════


@method_decorator(csrf_exempt, name="dispatch")
class AppSettingsView(APIView):
    @extend_schema(tags=["App Settings"], summary="Get app settings", responses={200: UserAppSettingsSerializer})
    def get(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err
        settings_obj, _ = UserAppSettings.objects.get_or_create(user=user)
        return success(UserAppSettingsSerializer(settings_obj).data)

    @extend_schema(
        tags=["App Settings"],
        summary="Update app settings",
        request=UserAppSettingsSerializer,
        responses={200: UserAppSettingsSerializer},
    )
    def patch(self, request: HttpRequest):
        user, err = bearer_auth(request)
        if err:
            return err
        settings_obj, _ = UserAppSettings.objects.get_or_create(user=user)
        serializer = UserAppSettingsSerializer(settings_obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return validation_error(serializer.errors)
        serializer.save()
        return success(serializer.data)
