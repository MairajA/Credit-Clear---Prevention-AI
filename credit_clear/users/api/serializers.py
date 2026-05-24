from rest_framework import serializers

from credit_clear.users.models import SharedAccess
from credit_clear.users.models import UserAppSettings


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
