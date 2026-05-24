from __future__ import annotations

import logging

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework.views import APIView

from credit_clear.budgeting.models import Budget
from credit_clear.budgeting.models import BudgetPeriodSnapshot
from credit_clear.budgeting.services import evaluate_all_budgets
from credit_clear.budgeting.services import evaluate_budget
from credit_clear.utils.auth import bearer_auth
from credit_clear.utils.response import created
from credit_clear.utils.response import no_content
from credit_clear.utils.response import not_found
from credit_clear.utils.response import success
from credit_clear.utils.response import validation_error

from .serializers import BudgetEvaluationResultSerializer
from .serializers import BudgetPeriodSnapshotSerializer
from .serializers import BudgetSerializer
from .serializers import BudgetSummarySerializer
from .serializers import BudgetWithSnapshotSerializer

logger = logging.getLogger(__name__)


@method_decorator(csrf_exempt, name="dispatch")
class BudgetListView(APIView):
    """
    GET  /api/v1/budgeting/
    POST /api/v1/budgeting/

    Query params (GET): is_active, period, category
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        qs = Budget.objects.filter(user=user).order_by("-created_at")

        is_active = request.query_params.get("is_active")
        if is_active == "true":
            qs = qs.filter(is_active=True)
        elif is_active == "false":
            qs = qs.filter(is_active=False)

        period = request.query_params.get("period")
        if period:
            qs = qs.filter(period=period)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category__iexact=category)

        serializer = BudgetSerializer(qs[:50], many=True)
        return success(serializer.data)

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        serializer = BudgetSerializer(data=request.data)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save(user=user)
        return created(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class BudgetDetailView(APIView):
    """
    GET    /api/v1/budgeting/{id}/
    PATCH  /api/v1/budgeting/{id}/
    DELETE /api/v1/budgeting/{id}/

    GET returns budget with current period snapshot.
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            budget = Budget.objects.get(pk=pk, user=user)
        except Budget.DoesNotExist:
            return not_found("Budget not found.")

        # Evaluate current period
        snapshot = evaluate_budget(budget)

        data = {
            "budget": BudgetSerializer(budget).data,
            "current_period": BudgetPeriodSnapshotSerializer(snapshot).data,
        }
        serializer = BudgetWithSnapshotSerializer(data)
        return success(serializer.data)

    def patch(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            budget = Budget.objects.get(pk=pk, user=user)
        except Budget.DoesNotExist:
            return not_found("Budget not found.")

        serializer = BudgetSerializer(budget, data=request.data, partial=True)
        if not serializer.is_valid():
            return validation_error(serializer.errors)

        serializer.save()
        return success(serializer.data)

    def delete(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            budget = Budget.objects.get(pk=pk, user=user)
        except Budget.DoesNotExist:
            return not_found("Budget not found.")

        budget.is_active = False
        budget.save(update_fields=["is_active"])
        return no_content()


class BudgetHistoryView(APIView):
    """
    GET /api/v1/budgeting/{id}/history/
    Get past period snapshots for a budget.
    """

    def get(self, request, pk: int):
        user, err = bearer_auth(request)
        if err:
            return err

        try:
            Budget.objects.get(pk=pk, user=user)
        except Budget.DoesNotExist:
            return not_found("Budget not found.")

        snapshots = (
            BudgetPeriodSnapshot.objects
            .filter(budget_id=pk)
            .order_by("-period_start")[:12]
        )

        serializer = BudgetPeriodSnapshotSerializer(snapshots, many=True)
        return success(serializer.data)


@method_decorator(csrf_exempt, name="dispatch")
class BudgetEvaluateView(APIView):
    """
    POST /api/v1/budgeting/evaluate/
    Evaluate all active budgets and return current status.
    """

    def post(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        results = evaluate_all_budgets(user)
        serializer = BudgetEvaluationResultSerializer(results, many=True)
        return success(serializer.data)


class BudgetSummaryView(APIView):
    """
    GET /api/v1/budgeting/summary/
    Aggregated budget overview for the current period.
    """

    def get(self, request):
        user, err = bearer_auth(request)
        if err:
            return err

        results = evaluate_all_budgets(user)

        total_limit = sum(r["amount_limit"] for r in results)
        total_spent = sum(r["amount_spent"] for r in results)
        total_remaining = sum(r["amount_remaining"] for r in results)
        over_budget = sum(1 for r in results if r["percent_used"] >= 100)
        near_limit = sum(1 for r in results if 80 <= r["percent_used"] < 100)

        data = {
            "total_budgets": len(results),
            "total_limit": total_limit,
            "total_spent": total_spent,
            "total_remaining": total_remaining,
            "over_budget_count": over_budget,
            "near_limit_count": near_limit,
        }
        serializer = BudgetSummarySerializer(data)
        return success(serializer.data)
