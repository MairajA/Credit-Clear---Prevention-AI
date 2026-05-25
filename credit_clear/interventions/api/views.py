from __future__ import annotations

import logging

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.interventions.models import Creditor
from credit_clear.interventions.models import Intervention
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import CreditorSerializer
from .serializers import InterventionListSerializer
from .serializers import InterventionSerializer

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
#  CREDITORS                                                                   #
# --------------------------------------------------------------------------- #


class CreditorListView(APIView):
    @extend_schema(
        tags=["Interventions — Creditors"],
        summary="List supported creditors",
        parameters=[OpenApiParameter(name="q", required=False, type=str, description="Search by name")],
        responses={200: CreditorSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = Creditor.objects.filter(is_active=True)
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(name__icontains=q)

        serializer = CreditorSerializer(qs[:100], many=True)
        return success(serializer.data)


class CreditorDetailView(APIView):
    @extend_schema(
        tags=["Interventions — Creditors"],
        summary="Get a single creditor",
        responses={200: CreditorSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            creditor = Creditor.objects.get(pk=pk, is_active=True)
        except Creditor.DoesNotExist:
            return not_found("Creditor not found.")

        serializer = CreditorSerializer(creditor)
        return success(serializer.data)


# --------------------------------------------------------------------------- #
#  INTERVENTIONS                                                               #
# --------------------------------------------------------------------------- #


@method_decorator(csrf_exempt, name="dispatch")
class InterventionListView(APIView):
    @extend_schema(
        tags=["Interventions"],
        summary="List the user's interventions (Home AI Guardian list)",
        parameters=[
            OpenApiParameter(name="strategy", required=False, type=str),
            OpenApiParameter(name="status", required=False, type=str),
        ],
        responses={200: InterventionListSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = (
            Intervention.objects
            .filter(user=user)
            .select_related("creditor")
            .order_by("-created_at")
        )

        strategy = request.query_params.get("strategy")
        if strategy:
            qs = qs.filter(strategy=strategy)

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        serializer = InterventionListSerializer(qs[:100], many=True)
        return success(serializer.data)

    @extend_schema(
        tags=["Interventions"],
        summary="Create an intervention",
        request=InterventionSerializer,
        responses={201: InterventionSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = InterventionSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save(user=user)
        return created(serializer.data)


class InterventionDetailView(APIView):
    @extend_schema(
        tags=["Interventions"],
        summary="Single intervention with creditor communications",
        responses={200: InterventionSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            intervention = (
                Intervention.objects
                .select_related("creditor")
                .prefetch_related("communications")
                .get(pk=pk, user=user)
            )
        except Intervention.DoesNotExist:
            return not_found("Intervention not found.")

        serializer = InterventionSerializer(intervention)
        return success(serializer.data)


class InterventionCancelView(APIView):
    @extend_schema(
        tags=["Interventions"],
        summary="Cancel a pending intervention",
        request=None,
        responses={200: InterventionListSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            intervention = Intervention.objects.get(pk=pk, user=user)
        except Intervention.DoesNotExist:
            return not_found("Intervention not found.")

        if intervention.status != Intervention.Status.PENDING:
            from credit_clear.utils.response import error, CONFLICT
            return error(
                f"Cannot cancel intervention with status '{intervention.status}'.",
                code=CONFLICT,
                status=409,
            )

        intervention.status = Intervention.Status.FAILED
        intervention.save(update_fields=["status"])

        serializer = InterventionListSerializer(intervention)
        return success(serializer.data)
