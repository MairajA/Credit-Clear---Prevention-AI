from __future__ import annotations

import logging
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone

from credit_clear.users.api.otp import generate_otp
from credit_clear.users.api.otp import verify_otp
from credit_clear.users.api.tokens import create_token_pair

User = get_user_model()
logger = logging.getLogger(__name__)

# Short-lived signed token returned after OTP verify, used by the confirm step.
PASSWORD_RESET_TOKEN_SALT = "credit_clear.password_reset.v1"
PASSWORD_RESET_TOKEN_TTL = timedelta(minutes=5)


# ═══════════════════════════════════════════════════════════════════════════
# Registration / Tokens
# ═══════════════════════════════════════════════════════════════════════════


def register_user(*, email: str, password: str, name: str, marketing_consent: bool) -> User:
    """Create a new consumer account and stamp consent timestamps."""
    now = timezone.now()
    return User.objects.create_user(
        email=email,
        password=password,
        name=name,
        role=User.Role.CONSUMER,
        terms_accepted_at=now,
        privacy_accepted_at=now,
        marketing_consent=marketing_consent,
    )


def issue_token_pair_for_user(user: User) -> dict[str, str | int]:
    return create_token_pair(user.id)


# ═══════════════════════════════════════════════════════════════════════════
# Identifier resolution (email vs phone)
# ═══════════════════════════════════════════════════════════════════════════


EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^\+?\d{7,16}$")


def detect_identifier_type(identifier: str) -> str:
    """Return 'email', 'phone', or 'unknown' for the given login identifier."""
    value = identifier.strip()
    if EMAIL_PATTERN.match(value):
        return "email"
    digits_only = "".join(c for c in value if c.isdigit() or c == "+")
    if PHONE_PATTERN.match(digits_only):
        return "phone"
    return "unknown"


def find_user_by_identifier(identifier: str) -> User | None:
    """
    Look up a user by either email or phone number (with country code).
    Returns None when no match — callers must NOT leak this distinction
    to the client (forgot-password should always respond success).
    """
    kind = detect_identifier_type(identifier)
    value = identifier.strip()

    if kind == "email":
        try:
            return User.objects.get(email=value.lower())
        except User.DoesNotExist:
            return None

    if kind == "phone":
        digits_only = "".join(c for c in value if c.isdigit())
        # Match against (phone_country_code + phone_number) — try a few splits.
        candidates = User.objects.exclude(phone_number="").only(
            "id", "phone_country_code", "phone_number",
        )
        for user in candidates:
            cc_digits = "".join(c for c in (user.phone_country_code or "") if c.isdigit())
            full = f"{cc_digits}{user.phone_number}"
            if full and full == digits_only:
                return user
        return None

    return None


# ═══════════════════════════════════════════════════════════════════════════
# OTP-based password reset
# ═══════════════════════════════════════════════════════════════════════════


def request_password_reset_otp(identifier: str) -> bool:
    """
    Generate and send an OTP for password reset.

    Returns True when an OTP was dispatched (user exists + not on cooldown),
    False otherwise. The caller MUST always respond with a generic success
    message regardless of the boolean — no user enumeration.
    """
    user = find_user_by_identifier(identifier)
    if user is None:
        return False

    kind = detect_identifier_type(identifier)
    # Normalize the identifier we hash the OTP against so verify lines up.
    normalized = _normalize_identifier(identifier, kind)

    code = generate_otp("password_reset", normalized)
    if code is None:
        # cooldown active — don't error, just no-op
        return False

    if kind == "email":
        _dispatch_email_otp(user.email, code)
    else:
        _dispatch_sms_otp(f"{user.phone_country_code}{user.phone_number}", code)
    return True


def verify_password_reset_otp(identifier: str, code: str) -> str | None:
    """
    Verify the OTP. On success returns a signed reset_token (5 min TTL)
    that the confirm step uses to set the new password. On failure returns
    None.
    """
    kind = detect_identifier_type(identifier)
    normalized = _normalize_identifier(identifier, kind)

    if not verify_otp("password_reset", normalized, code):
        return None

    user = find_user_by_identifier(identifier)
    if user is None:
        return None

    payload = {
        "sub": str(user.id),
        "exp": int((timezone.now() + PASSWORD_RESET_TOKEN_TTL).timestamp()),
    }
    return signing.dumps(payload, salt=PASSWORD_RESET_TOKEN_SALT, compress=True)


def confirm_password_reset(reset_token: str, new_password: str) -> bool:
    """Validate the reset_token and set the new password."""
    try:
        payload = signing.loads(reset_token, salt=PASSWORD_RESET_TOKEN_SALT)
    except signing.BadSignature:
        return False

    exp = payload.get("exp")
    if not isinstance(exp, int) or exp <= int(timezone.now().timestamp()):
        return False

    try:
        user = User.objects.get(pk=int(payload["sub"]))
    except (User.DoesNotExist, KeyError, ValueError):
        return False

    user.set_password(new_password)
    user.save(update_fields=["password"])
    return True


# ═══════════════════════════════════════════════════════════════════════════
# Helpers (internal)
# ═══════════════════════════════════════════════════════════════════════════


def _normalize_identifier(identifier: str, kind: str) -> str:
    if kind == "email":
        return identifier.strip().lower()
    # phone — digits only with leading + if present
    raw = identifier.strip()
    sign = "+" if raw.startswith("+") else ""
    digits = "".join(c for c in raw if c.isdigit())
    return f"{sign}{digits}"


def _dispatch_email_otp(email: str, code: str) -> None:
    """Send the OTP via email. Falls back to logging in dev."""
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "no-reply@credit-clear.app")
    subject = "Credit Clear — password reset code"
    body = (
        f"Your Credit Clear password reset code is: {code}\n\n"
        f"This code expires in 5 minutes. If you did not request a reset, ignore this email."
    )
    try:
        send_mail(subject, body, from_email, [email], fail_silently=True)
    except Exception:  # noqa: BLE001
        logger.exception("Failed to send password reset email to %s", email)
    logger.info("Password reset OTP for %s: %s", email, code)


def _dispatch_sms_otp(phone: str, code: str) -> None:
    """Send the OTP via SMS. Currently logs only — Twilio integration TODO."""
    # TODO(integration): wire Twilio here once TWILIO_* env vars are set.
    logger.info("Password reset OTP (SMS) for %s: %s", phone, code)
