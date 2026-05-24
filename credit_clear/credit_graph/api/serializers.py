from rest_framework import serializers

from credit_clear.credit_graph.models import CreditEdge
from credit_clear.credit_graph.models import CreditNode


class CreditNodeSerializer(serializers.ModelSerializer):
    account_display_name = serializers.CharField(
        source="linked_account.display_name", read_only=True, default=None,
    )

    class Meta:
        model = CreditNode
        fields = [
            "id",
            "node_type",
            "linked_account",
            "account_display_name",
            "external_id",
            "title",
            "attributes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class CreditEdgeSerializer(serializers.ModelSerializer):
    source_title = serializers.CharField(source="source.title", read_only=True)
    target_title = serializers.CharField(source="target.title", read_only=True)

    class Meta:
        model = CreditEdge
        fields = [
            "id",
            "source",
            "source_title",
            "target",
            "target_title",
            "relation_type",
            "weight",
            "metadata",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class CreditGraphSerializer(serializers.Serializer):
    nodes = CreditNodeSerializer(many=True)
    edges = CreditEdgeSerializer(many=True)
    summary = serializers.DictField()
