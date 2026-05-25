"""DRF serializers for the widgets / Home-screen aggregation endpoints."""

from __future__ import annotations

from rest_framework import serializers


class UpcomingPaymentItemSerializer(serializers.Serializer):
    """One row in the Home 'Upcoming Payments' tabbed list."""

    item_id = serializers.IntegerField()
    kind = serializers.ChoiceField(
        choices=["bill", "rent", "subscription"],
        help_text="Which tab this row belongs to",
    )
    creditor_name = serializers.CharField()
    amount_due = serializers.DecimalField(max_digits=14, decimal_places=2)
    due_date = serializers.DateField()
    risk_percent = serializers.IntegerField(
        help_text="Missed-payment probability for the row's account (0-100)",
    )
    risk_bucket = serializers.ChoiceField(choices=["low", "medium", "high"])
    account_id = serializers.IntegerField(allow_null=True)
    account_name = serializers.CharField(allow_null=True)
    auto_pay_enabled = serializers.BooleanField(default=False)


class UpcomingPaymentsResponseSerializer(serializers.Serializer):
    tab = serializers.ChoiceField(choices=["all", "rents", "bills", "subscriptions"])
    window_days = serializers.IntegerField()
    items = UpcomingPaymentItemSerializer(many=True)


class HomeAlertSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    message = serializers.CharField()
    probability = serializers.FloatField()
    triggered_at = serializers.DateTimeField()


class HomeInterventionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    strategy = serializers.CharField()
    status = serializers.CharField()
    creditor_name = serializers.CharField(allow_null=True)
    created_at = serializers.DateTimeField()


class HomeBillSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    creditor_name = serializers.CharField()
    amount_due = serializers.CharField()
    due_date = serializers.DateField()
    auto_pay = serializers.BooleanField()


class HomeDashboardSerializer(serializers.Serializer):
    """Response shape for GET /widgets/home/."""

    credit_score = serializers.DictField(allow_null=True)
    payment_risk = serializers.DictField(allow_null=True)
    open_alerts = HomeAlertSerializer(many=True)
    open_alerts_count = serializers.IntegerField()
    active_interventions = HomeInterventionSerializer(many=True)
    recovery_plan = serializers.DictField(allow_null=True)
    upcoming_bills = HomeBillSerializer(many=True)
    total_balance = serializers.CharField()
    monthly_spend = serializers.CharField()
    unread_notifications = serializers.IntegerField()
    accounts_linked = serializers.IntegerField()


class AccountTypeBreakdownSerializer(serializers.Serializer):
    """Donut-chart segment on Activity → Financial Overview."""

    bills = serializers.DecimalField(max_digits=14, decimal_places=2)
    cards = serializers.DecimalField(max_digits=14, decimal_places=2)
    loans = serializers.DecimalField(max_digits=14, decimal_places=2)
    others = serializers.DecimalField(max_digits=14, decimal_places=2)
    total = serializers.DecimalField(max_digits=14, decimal_places=2)


class FinancialOverviewResponseSerializer(serializers.Serializer):
    """GET /widgets/financial-overview/ — Activity screen header."""

    period = serializers.CharField(help_text="YYYY-MM-01 (first day of selected month)")
    month_label = serializers.CharField(help_text="Human label, e.g. 'April'")
    health_percent = serializers.FloatField(help_text="Donut centre %")
    total_income = serializers.DecimalField(max_digits=14, decimal_places=2)
    total_spending = serializers.DecimalField(max_digits=14, decimal_places=2)
    spending_mom_change_percent = serializers.FloatField(
        help_text="Month-over-month spending change (Transactions tab '+12%')",
    )
    net_saved = serializers.DecimalField(max_digits=14, decimal_places=2)
    savings_rating = serializers.ChoiceField(
        choices=["Excellent", "Good", "Fair", "Poor"],
        help_text="Qualitative label for the 'Saved' card (Transactions tab)",
    )
    on_time_rate = serializers.FloatField()
    bills_count = serializers.IntegerField()
    breakdown_by_account_type = AccountTypeBreakdownSerializer()
