from rest_framework import serializers

from credit_clear.ai_engine.models import CreditAnalysis
from credit_clear.ai_engine.models import CreditReportPull
from credit_clear.ai_engine.models import InterventionPlanStep
from credit_clear.ai_engine.models import RecoveryPlan


# ═══════════════════════════════════════════════════════════════════════════
# Credit Report Pull
# ═══════════════════════════════════════════════════════════════════════════

class CreditReportPullSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditReportPull
        fields = [
            "id",
            "bureau",
            "status",
            "score_at_pull",
            "total_accounts",
            "total_debt",
            "open_collections",
            "derogatory_marks",
            "hard_inquiries",
            "credit_utilization",
            "oldest_account_date",
            "error_message",
            "pulled_at",
        ]
        read_only_fields = fields


class CreditReportPullDetailSerializer(CreditReportPullSerializer):
    class Meta(CreditReportPullSerializer.Meta):
        fields = [*CreditReportPullSerializer.Meta.fields, "raw_report"]


class CreditReportPullRequestSerializer(serializers.Serializer):
    bureau = serializers.ChoiceField(
        choices=CreditReportPull.Bureau.choices,
        help_text="Which bureau to pull (experian / equifax / transunion)",
    )


# ═══════════════════════════════════════════════════════════════════════════
# Credit Analysis
# ═══════════════════════════════════════════════════════════════════════════

class CreditAnalysisSerializer(serializers.ModelSerializer):
    report_pull_id = serializers.IntegerField(source="report_pull.id", read_only=True, default=None)

    class Meta:
        model = CreditAnalysis
        fields = [
            "id",
            "report_pull_id",
            "bureau_source",
            "credit_score",
            "risk_summary",
            "detected_errors",
            "improvement_opportunities",
            "estimated_score_gain",
            "model_version",
            "generated_at",
        ]
        read_only_fields = fields


# ═══════════════════════════════════════════════════════════════════════════
# Recovery Plan + Steps
# ═══════════════════════════════════════════════════════════════════════════

class InterventionPlanStepSerializer(serializers.ModelSerializer):
    """One step in the 'HOW WE'LL PROTECT YOU' section of the AI plan."""

    class Meta:
        model = InterventionPlanStep
        fields = [
            "id",
            "order",
            "title",
            "description",
            "action_tag",
            "status",
            "started_at",
            "completed_at",
            "result_message",
        ]
        read_only_fields = fields


class RecoveryPlanSerializer(serializers.ModelSerializer):
    analysis_id = serializers.IntegerField(source="analysis.id", read_only=True, default=None)
    target_account_id = serializers.IntegerField(source="target_account.id", read_only=True, default=None)
    target_account_name = serializers.CharField(source="target_account.display_name", read_only=True, default=None)
    target_payment_due_id = serializers.IntegerField(source="target_payment_due.id", read_only=True, default=None)
    triggering_alert_id = serializers.IntegerField(source="triggering_alert.id", read_only=True, default=None)
    steps = InterventionPlanStepSerializer(many=True, read_only=True)

    class Meta:
        model = RecoveryPlan
        fields = [
            "id",
            "analysis_id",
            "strategy",
            "duration_days",
            "status",
            "risk_percent",
            "ai_action_label",
            "estimated_score_impact",
            "estimated_timeline_minutes",
            "target_account_id",
            "target_account_name",
            "target_payment_due_id",
            "triggering_alert_id",
            "plan_data",
            "recommendations",
            "steps",
            "authorized",
            "authorized_at",
            "activated_at",
            "declined_at",
            "progress_percent",
            "generated_by_model",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class RecoveryPlanProgressSerializer(serializers.Serializer):
    plan_id = serializers.IntegerField()
    status = serializers.CharField()
    progress_percent = serializers.IntegerField()
    is_ready = serializers.BooleanField()


class RecoveryPlanGenerateSerializer(serializers.Serializer):
    """POST body for /recovery-plans/generate/."""

    analysis_id = serializers.IntegerField(
        required=False,
        help_text="Optional — CreditAnalysis to base the plan on. Defaults to latest.",
    )
    alert_id = serializers.IntegerField(
        required=False,
        help_text="Optional — RiskAlert that triggered the plan (Home 'Handle for me' button)",
    )
    target_account_id = serializers.IntegerField(
        required=False,
        help_text="Optional — explicit account to protect (skips alert resolution)",
    )
    target_payment_due_id = serializers.IntegerField(
        required=False,
        help_text="Optional — explicit at-risk payment",
    )


class RecoveryPlanUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=RecoveryPlan.PlanStatus.choices)
