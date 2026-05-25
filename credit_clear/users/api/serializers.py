"""
DRF serializers for the auth + user APIs.

These replace the old forms.py — drf-spectacular reads them to build the
Swagger schema, so every POST/PATCH body shows up in /api/docs/ with the
correct field types, required flags, and example values.
"""

from __future__ import annotations

from django.contrib.auth import authenticate
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from credit_clear.users.models import SharedAccess
from credit_clear.users.models import UserAppSettings

User = get_user_model()


# ═══════════════════════════════════════════════════════════════════════════
# AUTH — Register / Login / Logout / Refresh
# ═══════════════════════════════════════════════════════════════════════════


class RegisterSerializer(serializers.Serializer):
    """Signup body — Screen: Basic Signup."""

    name = serializers.CharField(max_length=255, help_text="Full name (e.g. Joe Wallace)")
    email = serializers.EmailField(help_text="Account email — must be unique")
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        style={"input_type": "password"},
        help_text="Min 8 chars, passes Django password validators",
    )
    confirm_password = serializers.CharField(
        write_only=True,
        style={"input_type": "password"},
        help_text="Must match password",
    )
    terms_accepted = serializers.BooleanField(
        help_text="UI checkbox: agreed to terms & privacy policy (sets both timestamps)",
    )
    marketing_consent = serializers.BooleanField(required=False, default=False)

    def validate_email(self, value: str) -> str:
        normalized = value.strip().lower()
        if User.objects.filter(email=normalized).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return normalized

    def validate_terms_accepted(self, value: bool) -> bool:
        if not value:
            raise serializers.ValidationError("You must accept the terms and privacy policy.")
        return value

    def validate(self, attrs: dict) -> dict:
        if attrs.get("password") != attrs.get("confirm_password"):
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        try:
            validate_password(attrs["password"])
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs


class LoginSerializer(serializers.Serializer):
    """Login body — Screen: Login."""

    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True,
        style={"input_type": "password"},
    )

    def validate(self, attrs: dict) -> dict:
        user = authenticate(username=attrs["email"], password=attrs["password"])
        if user is None:
            raise serializers.ValidationError("Invalid credentials.")
        if not user.is_active:
            raise serializers.ValidationError("This account is inactive.")
        attrs["user"] = user
        return attrs


class RefreshTokenSerializer(serializers.Serializer):
    refresh_token = serializers.CharField(help_text="Refresh token returned from login/register")


class LogoutSerializer(serializers.Serializer):
    refresh_token = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Optional — if provided, the refresh token is revoked",
    )


# ═══════════════════════════════════════════════════════════════════════════
# AUTH — Phone Verification
# ═══════════════════════════════════════════════════════════════════════════


class PhoneSubmitSerializer(serializers.Serializer):
    """Phone submit body — Screen: Phone Number signup."""

    phone_country_code = serializers.CharField(
        max_length=5,
        help_text="E.g. +1, +44, +92",
    )
    phone_number = serializers.CharField(
        max_length=20,
        help_text="Phone number without country code — digits only after normalization",
    )

    def validate_phone_number(self, value: str) -> str:
        digits_only = "".join(c for c in value.strip() if c.isdigit())
        if not (7 <= len(digits_only) <= 15):
            raise serializers.ValidationError("Enter a valid phone number (7-15 digits).")
        return digits_only


class OTPVerifySerializer(serializers.Serializer):
    """Phone OTP verification body — Screen: Phone Number Verification."""

    code = serializers.RegexField(
        regex=r"^\d{4}$",
        help_text="4-digit numeric code",
    )


class OTPResendSerializer(serializers.Serializer):
    """Resend OTP body."""

    purpose = serializers.ChoiceField(
        choices=[
            ("phone_verify", "Phone Verification"),
            ("email_verify", "Email Verification"),
            ("password_reset", "Password Reset"),
        ],
        help_text="Which flow to resend the OTP for",
    )


# ═══════════════════════════════════════════════════════════════════════════
# AUTH — Password Management (Change + Forgot-Password OTP flow)
# ═══════════════════════════════════════════════════════════════════════════


class PasswordChangeSerializer(serializers.Serializer):
    """Authenticated password change."""

    current_password = serializers.CharField(write_only=True, style={"input_type": "password"})
    new_password = serializers.CharField(
        write_only=True,
        min_length=8,
        style={"input_type": "password"},
    )

    def validate_new_password(self, value: str) -> str:
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value


class PasswordResetRequestSerializer(serializers.Serializer):
    """
    Forgot Password — Screen: Forgot Password.

    Accepts EITHER an email address OR a phone number (with country code).
    Frontend sends whatever the user typed in the single input field.
    """

    identifier = serializers.CharField(
        help_text="Email address (user@example.com) OR phone number with country code (+15551234567)",
    )

    def validate_identifier(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Enter an email or phone number.")
        return cleaned


class PasswordResetVerifySerializer(serializers.Serializer):
    """
    Forgot Password OTP verify — Screen: Verify Email (4-digit OTP).

    Returns a short-lived reset_token used in the confirm step.
    """

    identifier = serializers.CharField(help_text="Same email/phone used in the request step")
    code = serializers.RegexField(
        regex=r"^\d{4}$",
        help_text="4-digit OTP code received via email/SMS",
    )


class PasswordResetConfirmSerializer(serializers.Serializer):
    """Set new password using the reset_token from the verify step."""

    reset_token = serializers.CharField(
        help_text="Signed token returned by /password/reset/verify/ (5 min TTL)",
    )
    new_password = serializers.CharField(
        write_only=True,
        min_length=8,
        style={"input_type": "password"},
    )

    def validate_new_password(self, value: str) -> str:
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value


# ═══════════════════════════════════════════════════════════════════════════
# PROFILE — /me/ + onboarding
# ═══════════════════════════════════════════════════════════════════════════


class UserSerializer(serializers.ModelSerializer):
    """Response shape for the authenticated user."""

    is_phone_verified = serializers.BooleanField(read_only=True)
    is_email_verified = serializers.BooleanField(read_only=True)
    is_onboarding_complete = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "name",
            "role",
            "phone_number",
            "phone_country_code",
            "phone_verified_at",
            "email_verified_at",
            "marketing_consent",
            "terms_accepted_at",
            "privacy_accepted_at",
            "onboarding_step",
            "onboarding_completed_at",
            "is_phone_verified",
            "is_email_verified",
            "is_onboarding_complete",
        ]
        read_only_fields = fields


class ProfileUpdateSerializer(serializers.Serializer):
    """PATCH /me/ body — partial profile update."""

    name = serializers.CharField(max_length=255, required=False)
    phone_country_code = serializers.CharField(max_length=5, required=False)
    phone_number = serializers.CharField(max_length=20, required=False)
    marketing_consent = serializers.BooleanField(required=False)


class OnboardingAdvanceSerializer(serializers.Serializer):
    """Advance the onboarding state machine."""

    step = serializers.ChoiceField(
        choices=User.OnboardingStep.choices,
        required=False,
        help_text="Optional explicit target step. Omit to auto-advance to the next step.",
    )


class TokenPairSerializer(serializers.Serializer):
    """Response shape for issued tokens."""

    access_token = serializers.CharField()
    refresh_token = serializers.CharField()
    token_type = serializers.CharField(default="Bearer")
    expires_in = serializers.IntegerField(help_text="Access token TTL in seconds")


# ═══════════════════════════════════════════════════════════════════════════
# SHARED ACCESS (couples / joint accounts) — already in use
# ═══════════════════════════════════════════════════════════════════════════


class SharedAccessListSerializer(serializers.ModelSerializer):
    owner_email = serializers.EmailField(source="owner.email", read_only=True)
    owner_name = serializers.CharField(source="owner.name", read_only=True)

    class Meta:
        model = SharedAccess
        fields = [
            "id",
            "owner",
            "owner_email",
            "owner_name",
            "partner_email",
            "nickname",
            "permission",
            "status",
            "share_budgets",
            "share_savings",
            "share_accounts",
            "share_credit_score",
            "invited_at",
            "accepted_at",
        ]
        read_only_fields = fields


class SharedAccessSerializer(serializers.ModelSerializer):
    owner_email = serializers.EmailField(source="owner.email", read_only=True)
    owner_name = serializers.CharField(source="owner.name", read_only=True)

    class Meta:
        model = SharedAccess
        fields = [
            "id",
            "owner",
            "owner_email",
            "owner_name",
            "partner",
            "partner_email",
            "nickname",
            "permission",
            "status",
            "share_budgets",
            "share_savings",
            "share_accounts",
            "share_credit_score",
            "invited_at",
            "accepted_at",
            "revoked_at",
        ]
        read_only_fields = [
            "id",
            "owner",
            "partner",
            "status",
            "invited_at",
            "accepted_at",
            "revoked_at",
        ]


class SharedAccessInviteSerializer(serializers.Serializer):
    partner_email = serializers.EmailField()
    nickname = serializers.CharField(max_length=100, required=False, default="")
    permission = serializers.ChoiceField(
        choices=SharedAccess.Permission.choices,
        default=SharedAccess.Permission.VIEW_ONLY,
    )
    share_budgets = serializers.BooleanField(default=True)
    share_savings = serializers.BooleanField(default=True)
    share_accounts = serializers.BooleanField(default=True)
    share_credit_score = serializers.BooleanField(default=False)


# ═══════════════════════════════════════════════════════════════════════════
# APP SETTINGS
# ═══════════════════════════════════════════════════════════════════════════


class UserAppSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserAppSettings
        fields = [
            "push_notifications",
            "email_notifications",
            "biometric_auth",
            "dark_mode",
            "privacy_mode",
            "ai_automation_level",
            "payment_alert_scope",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]
