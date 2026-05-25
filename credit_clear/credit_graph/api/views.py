from __future__ import annotations

import logging

from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.credit_graph.models import CreditEdge
from credit_clear.credit_graph.models import CreditNode
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success

from .serializers import CreditEdgeSerializer
from .serializers import CreditGraphSerializer
from .serializers import CreditNodeSerializer

logger = logging.getLogger(__name__)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  FULL GRAPH                                                              ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class CreditGraphView(APIView):
    @extend_schema(
        tags=["Credit Graph"],
        summary="Full credit graph (nodes + edges + summary)",
        responses={200: CreditGraphSerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        nodes = (
            CreditNode.objects
            .filter(user=user)
            .select_related("linked_account")
            .order_by("node_type", "title")
        )
        edges = (
            CreditEdge.objects
            .filter(user=user)
            .select_related("source", "target")
        )

        # Summary counts by node type
        type_counts = {}
        for node in nodes:
            type_counts[node.node_type] = type_counts.get(node.node_type, 0) + 1

        data = {
            "nodes": CreditNodeSerializer(nodes, many=True).data,
            "edges": CreditEdgeSerializer(edges, many=True).data,
            "summary": {
                "total_nodes": nodes.count(),
                "total_edges": edges.count(),
                "node_types": type_counts,
            },
        }
        serializer = CreditGraphSerializer(data)
        return success(serializer.data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  NODES                                                                   ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class CreditNodeListView(APIView):
    @extend_schema(
        tags=["Credit Graph — Nodes"],
        summary="List graph nodes",
        parameters=[OpenApiParameter(name="node_type", required=False, type=str)],
        responses={200: CreditNodeSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            CreditNode.objects
            .filter(user=user)
            .select_related("linked_account")
            .order_by("node_type", "title")
        )

        node_type = request.query_params.get("node_type")
        if node_type:
            qs = qs.filter(node_type=node_type)

        serializer = CreditNodeSerializer(qs[:200], many=True)
        return success(serializer.data)


class CreditNodeDetailView(APIView):
    @extend_schema(
        tags=["Credit Graph — Nodes"],
        summary="Get a node with all its connected edges",
        responses={200: CreditNodeSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            node = (
                CreditNode.objects
                .select_related("linked_account")
                .get(pk=pk, user=user)
            )
        except CreditNode.DoesNotExist:
            return not_found("Credit node not found.")

        edges = (
            CreditEdge.objects
            .filter(user=user)
            .filter(Q(source=node) | Q(target=node))
            .select_related("source", "target")
        )

        data = CreditNodeSerializer(node).data
        data["edges"] = CreditEdgeSerializer(edges, many=True).data
        return success(data)


# ╔══════════════════════════════════════════════════════════════════════════╗
# ║  EDGES                                                                   ║
# ╚══════════════════════════════════════════════════════════════════════════╝


class CreditEdgeListView(APIView):
    @extend_schema(
        tags=["Credit Graph — Edges"],
        summary="List graph edges",
        parameters=[OpenApiParameter(name="relation_type", required=False, type=str)],
        responses={200: CreditEdgeSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            CreditEdge.objects
            .filter(user=user)
            .select_related("source", "target")
        )

        relation_type = request.query_params.get("relation_type")
        if relation_type:
            qs = qs.filter(relation_type=relation_type)

        serializer = CreditEdgeSerializer(qs[:200], many=True)
        return success(serializer.data)
