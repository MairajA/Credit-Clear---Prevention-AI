from rest_framework import serializers

from credit_clear.education.models import EducationContent
from credit_clear.education.models import UserEducationProgress


class EducationContentListSerializer(serializers.ModelSerializer):
    user_progress = serializers.SerializerMethodField()

    class Meta:
        model = EducationContent
        fields = [
            "id",
            "title",
            "slug",
            "content_type",
            "summary",
            "media_url",
            "created_at",
            "user_progress",
        ]
        read_only_fields = fields

    def get_user_progress(self, obj) -> dict | None:
        progress = getattr(obj, "_user_progress", None)
        if progress is None:
            return None
        return {
            "completion_percent": progress.completion_percent,
            "completed": progress.completed,
        }


class EducationContentSerializer(serializers.ModelSerializer):
    class Meta:
        model = EducationContent
        fields = [
            "id",
            "title",
            "slug",
            "content_type",
            "summary",
            "body",
            "media_url",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class UserEducationProgressSerializer(serializers.ModelSerializer):
    content_title = serializers.CharField(source="content.title", read_only=True)
    content_type = serializers.CharField(source="content.content_type", read_only=True)

    class Meta:
        model = UserEducationProgress
        fields = [
            "id",
            "content",
            "content_title",
            "content_type",
            "completion_percent",
            "completed",
            "last_viewed_at",
        ]
        read_only_fields = ["id", "content_title", "content_type", "last_viewed_at"]
