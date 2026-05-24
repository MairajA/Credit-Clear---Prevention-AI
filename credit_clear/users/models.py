from typing import ClassVar

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import BooleanField
from django.db.models import CharField
from django.db.models import DateTimeField
from django.db.models import EmailField
from django.db.models import ForeignKey
from django.db.models import Index
from django.db.models import Model
from django.db.models import TextChoices
from django.db.models import CASCADE
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from .managers import UserManager


class User(AbstractUser):
    """
    Default custom user model for Credit Clear.
    If adding fields that need to be filled at user signup,
    check forms.SignupForm and forms.SocialSignupForms accordingly.
    """

    # First and last name do not cover name patterns around the globe
    name = CharField(_("Name of User"), blank=True, max_length=255)

    class Role(TextChoices):
        CONSUMER = "consumer", _("Consumer")
        SUPPORT_AGENT = "support_agent", _("Support Agent")
        RISK_ANALYST = "risk_analyst", _("Risk Analyst")
        ADMIN = "admin", _("Admin")

    class OnboardingStep(TextChoices):
        REGISTERED = "registered", _("Registered")
        PHONE_VERIFIED = "phone_verified", _("Phone Verified")
        ACCOUNTS_CONNECTED = "accounts_connected", _("Accounts Connected")
        CARDS_CONFIRMED = "cards_confirmed", _("Cards Confirmed")
        BILLS_ADDED = "bills_added", _("Bills Added")
        ANALYSIS_COMPLETE = "analysis_complete", _("Analysis Complete")
        COMPLETED = "completed", _("Completed")

    first_name = None  # type: ignore[assignment]
    last_name = None  # type: ignore[assignment]
    email = EmailField(_("email address"), unique=True)
    username = None  # type: ignore[assignment]
    role = CharField(max_length=32, choices=Role.choices, default=Role.CONSUMER, db_index=True)

    # Phone verification
    phone_number = CharField(_("phone number"), max_length=20, blank=True)
    phone_country_code = CharField(_("country code"), max_length=5, blank=True, default="+1")
    phone_verified_at = DateTimeField(null=True, blank=True)

    # Consent tracking
    terms_accepted_at = DateTimeField(null=True, blank=True)
    privacy_accepted_at = DateTimeField(null=True, blank=True)
    marketing_consent = BooleanField(default=False)

    # Verification
    email_verified_at = DateTimeField(null=True, blank=True)

    # Onboarding progress
    onboarding_step = CharField(
        max_length=32,
        choices=OnboardingStep.choices,
        default=OnboardingStep.REGISTERED,
        db_index=True,
    )
    onboarding_completed_at = DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects: ClassVar[UserManager] = UserManager()

    @property
    def is_phone_verified(self) -> bool:
        return self.phone_verified_at is not None

    @property
    def is_email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def is_onboarding_complete(self) -> bool:
        return self.onboarding_completed_at is not None

    def get_absolute_url(self) -> str:
        """Get URL for user's detail view.

        Returns:
            str: URL for user detail.

        """
        return reverse("users:detail", kwargs={"pk": self.id})


class SharedAccess(Model):
    """
    Shared account access — allows couples or family members to share
    a financial view with configurable permissions.
    """

    class Status(TextChoices):
        PENDING = "pending", _("Pending")
        ACCEPTED = "accepted", _("Accepted")
        DECLINED = "declined", _("Declined")
        REVOKED = "revoked", _("Revoked")

    class Permission(TextChoices):
        VIEW_ONLY = "view_only", _("View Only")
        VIEW_COMMENT = "view_comment", _("View & Comment")
        FULL_ACCESS = "full_access", _("Full Access")

    owner = ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="shared_access_sent",
        help_text="User who initiated the share",
    )
    partner = ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="shared_access_received",
        help_text="User who receives shared access",
    )
    partner_email = EmailField(
        help_text="Email used for the invitation (before partner is resolved)",
    )
    nickname = CharField(max_length=100, blank=True)
    permission = CharField(
        max_length=20,
        choices=Permission.choices,
        default=Permission.VIEW_ONLY,
    )
    status = CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    share_budgets = BooleanField(default=True)
    share_savings = BooleanField(default=True)
    share_accounts = BooleanField(default=True)
    share_credit_score = BooleanField(default=False)
    invited_at = DateTimeField(auto_now_add=True)
    accepted_at = DateTimeField(null=True, blank=True)
    revoked_at = DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            Index(fields=["owner", "status"]),
            Index(fields=["partner", "status"]),
        ]
        unique_together = [("owner", "partner_email")]


class UserAppSettings(Model):
    """
    Per-user app preferences — push notifications, biometrics,
    dark mode, AI automation level, etc.
    Matches the Settings screen in the Hub.
    """

    class AIAutomationLevel(TextChoices):
        OFF = "off", _("Off")
        ASK_FIRST = "ask_first", _("Ask First")
        SEMI_AUTO = "semi_auto", _("Semi-Auto")
        FULL_AUTO = "full_auto", _("Full Auto")

    class PaymentAlertScope(TextChoices):
        NONE = "none", _("None")
        PRIMARY = "primary", _("Primary Account Only")
        ALL = "all", _("All Connected Accounts")

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="app_settings",
    )
    push_notifications = BooleanField(default=True)
    email_notifications = BooleanField(default=True)
    biometric_auth = BooleanField(
        default=False,
        help_text="Face ID / Touch ID enabled",
    )
    dark_mode = BooleanField(default=False)
    privacy_mode = BooleanField(
        default=False,
        help_text="Hide balances on home screen",
    )
    ai_automation_level = CharField(
        max_length=20,
        choices=AIAutomationLevel.choices,
        default=AIAutomationLevel.ASK_FIRST,
    )
    payment_alert_scope = CharField(
        max_length=20,
        choices=PaymentAlertScope.choices,
        default=PaymentAlertScope.ALL,
    )
    updated_at = DateTimeField(auto_now=True)
