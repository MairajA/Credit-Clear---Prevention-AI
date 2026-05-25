from __future__ import annotations

import logging
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from credit_clear.savings.models import AutoSaveRule
from credit_clear.savings.models import SavingsGoal
from credit_clear.savings.models import SavingsTransaction
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import no_content
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import AutoSaveRuleSerializer
from .serializers import SavingsGoalListSerializer
from .serializers import SavingsGoalSerializer
from .serializers import SavingsSummarySerializer
from .serializers import SavingsTransactionCreateSerializer
from .serializers import SavingsTransactionSerializer

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Savings Goals
# ---------------------------------------------------------------------------


@method_decorator(csrf_exempt, name="dispatch")
class SavingsGoalListView(APIView):
    @extend_schema(
        tags=["Savings — Goals"],
        summary="List savings goals",
        parameters=[OpenApiParameter(name="status", required=False, type=str)],
        responses={200: SavingsGoalListSerializer(many=True)},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = SavingsGoal.objects.filter(user=user).order_by("-created_at")

        status = request.query_params.get("status")
        if status:
            qs = qs.filter(status=status)

        serializer = SavingsGoalListSerializer(qs[:50], many=True)
        return success(serializer.data)

    @extend_schema(
        tags=["Savings — Goals"],
        summary="Create a new savings goal",
        request=SavingsGoalSerializer,
        responses={201: SavingsGoalSerializer},
    )
    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = SavingsGoalSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save(user=user)
        return created(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class SavingsGoalDetailView(APIView):
    @extend_schema(
        tags=["Savings — Goals"],
        summary="Get a savings goal",
        responses={200: SavingsGoalSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            goal = (
                SavingsGoal.objects
                .select_related("linked_account")
                .get(pk=pk, user=user)
            )
        except SavingsGoal.DoesNotExist:
            return not_found("Savings goal not found.")

        serializer = SavingsGoalSerializer(goal)
        return success(serializer.data)

    @extend_schema(
        tags=["Savings — Goals"],
        summary="Update a savings goal",
        request=SavingsGoalSerializer,
        responses={200: SavingsGoalSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            goal = SavingsGoal.objects.get(pk=pk, user=user)
        except SavingsGoal.DoesNotExist:
            return not_found("Savings goal not found.")

        serializer = SavingsGoalSerializer(goal, data=request.data, partial=True)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save()
        return success(serializer.data)

    @extend_schema(
        tags=["Savings — Goals"],
        summary="Cancel a savings goal",
        responses={204: None},
    )
    def delete(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            goal = SavingsGoal.objects.get(pk=pk, user=user)
        except SavingsGoal.DoesNotExist:
            return not_found("Savings goal not found.")

        goal.status = SavingsGoal.Status.CANCELLED
        goal.save(update_fields=["status", "updated_at"])
        return no_content()


# ---------------------------------------------------------------------------
# Transactions (deposit / withdraw against a goal)
# ---------------------------------------------------------------------------


@method_decorator(csrf_exempt, name="dispatch")
class SavingsTransactionListView(APIView):
    @extend_schema(
        tags=["Savings — Transactions"],
        summary="List deposit/withdrawal transactions for a goal",
        responses={200: SavingsTransactionSerializer(many=True)},
    )
    def get(self, request, goal_id: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            SavingsGoal.objects.get(pk=goal_id, user=user)
        except SavingsGoal.DoesNotExist:
            return not_found("Savings goal not found.")

        qs = (
            SavingsTransaction.objects
            .filter(goal_id=goal_id)
            .order_by("-created_at")[:50]
        )
        serializer = SavingsTransactionSerializer(qs, many=True)
        return success(serializer.data)

    @extend_schema(
        tags=["Savings — Transactions"],
        summary="Record a deposit / withdrawal against a goal",
        request=SavingsTransactionCreateSerializer,
        responses={201: SavingsTransactionSerializer},
    )
    def post(self, request, goal_id: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            goal = SavingsGoal.objects.get(pk=goal_id, user=user)
        except SavingsGoal.DoesNotExist:
            return not_found("Savings goal not found.")

        if goal.status != SavingsGoal.Status.ACTIVE:
            return validation_error({"goal": "Goal is not active."})

        serializer = SavingsTransactionCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        tx_type = serializer.validated_data["transaction_type"]
        amount = serializer.validated_data["amount"]
        note = serializer.validated_data.get("note", "")

        if tx_type == SavingsTransaction.TransactionType.WITHDRAWAL:
            if amount > goal.current_amount:
                return validation_error(
                    {"amount": "Withdrawal exceeds current balance."},
                )
            goal.current_amount -= amount
        else:
            goal.current_amount += amount

        balance_after = goal.current_amount

        # Check if goal is now completed
        if goal.current_amount >= goal.target_amount:
            goal.status = SavingsGoal.Status.COMPLETED
            goal.completed_at = timezone.now()

        goal.save(update_fields=["current_amount", "status", "completed_at", "updated_at"])

        txn = SavingsTransaction.objects.create(
            goal=goal,
            transaction_type=tx_type,
            amount=amount,
            balance_after=balance_after,
            note=note,
        )

        return created(SavingsTransactionSerializer(txn).data)


# ---------------------------------------------------------------------------
# Auto-Save Rules
# ---------------------------------------------------------------------------


@method_decorator(csrf_exempt, name="dispatch")
class AutoSaveRuleListView(APIView):
    @extend_schema(
        tags=["Savings — Auto-Save Rules"],
        summary="List auto-save rules for a goal",
        responses={200: AutoSaveRuleSerializer(many=True)},
    )
    def get(self, request, goal_id: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            SavingsGoal.objects.get(pk=goal_id, user=user)
        except SavingsGoal.DoesNotExist:
            return not_found("Savings goal not found.")

        qs = AutoSaveRule.objects.filter(goal_id=goal_id).order_by("-created_at")
        serializer = AutoSaveRuleSerializer(qs, many=True)
        return success(serializer.data)

    @extend_schema(
        tags=["Savings — Auto-Save Rules"],
        summary="Create an auto-save rule",
        request=AutoSaveRuleSerializer,
        responses={201: AutoSaveRuleSerializer},
    )
    def post(self, request, goal_id: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            SavingsGoal.objects.get(pk=goal_id, user=user)
        except SavingsGoal.DoesNotExist:
            return not_found("Savings goal not found.")

        data = request.data.copy()
        data["goal"] = goal_id

        serializer = AutoSaveRuleSerializer(data=data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save()
        return created(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class AutoSaveRuleDetailView(APIView):
    @extend_schema(
        tags=["Savings — Auto-Save Rules"],
        summary="Get an auto-save rule",
        responses={200: AutoSaveRuleSerializer},
    )
    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            rule = (
                AutoSaveRule.objects
                .select_related("goal")
                .get(pk=pk, goal__user=user)
            )
        except AutoSaveRule.DoesNotExist:
            return not_found("Auto-save rule not found.")

        serializer = AutoSaveRuleSerializer(rule)
        return success(serializer.data)

    @extend_schema(
        tags=["Savings — Auto-Save Rules"],
        summary="Update an auto-save rule",
        request=AutoSaveRuleSerializer,
        responses={200: AutoSaveRuleSerializer},
    )
    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            rule = AutoSaveRule.objects.get(pk=pk, goal__user=user)
        except AutoSaveRule.DoesNotExist:
            return not_found("Auto-save rule not found.")

        serializer = AutoSaveRuleSerializer(rule, data=request.data, partial=True)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save()
        return success(serializer.data)

    @extend_schema(
        tags=["Savings — Auto-Save Rules"],
        summary="Delete an auto-save rule",
        responses={204: None},
    )
    def delete(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            rule = AutoSaveRule.objects.get(pk=pk, goal__user=user)
        except AutoSaveRule.DoesNotExist:
            return not_found("Auto-save rule not found.")

        rule.delete()
        return no_content()


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


class SavingsSummaryView(APIView):
    @extend_schema(
        tags=["Savings"],
        summary="Aggregated savings overview (totals + percent + rule count)",
        responses={200: SavingsSummarySerializer},
    )
    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        goals = SavingsGoal.objects.filter(user=user)
        active_goals = goals.filter(status=SavingsGoal.Status.ACTIVE)

        agg = goals.aggregate(
            total_saved=Sum("current_amount"),
            total_target=Sum("target_amount"),
        )
        total_saved = agg["total_saved"] or Decimal("0")
        total_target = agg["total_target"] or Decimal("0")

        overall_percent = (
            round(float(total_saved / total_target * 100), 1)
            if total_target > 0
            else 0.0
        )

        rules_active = AutoSaveRule.objects.filter(
            goal__user=user, is_enabled=True,
        ).count()

        data = {
            "total_goals": goals.count(),
            "active_goals": active_goals.count(),
            "total_saved": total_saved,
            "total_target": total_target,
            "overall_percent": overall_percent,
            "auto_save_rules_active": rules_active,
        }
        serializer = SavingsSummarySerializer(data)
        return success(serializer.data)
