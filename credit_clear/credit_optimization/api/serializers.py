from rest_framework import serializers

from credit_clear.credit_optimization.models import BillNegotiationResult
from credit_clear.credit_optimization.models import CancellationRequest
from credit_clear.credit_optimization.models import BureauDispute
from credit_clear.credit_optimization.models import CreditBuildingProduct
from credit_clear.credit_optimization.models import FraudAlert
from credit_clear.credit_optimization.models import NegotiationOffer
from credit_clear.credit_optimization.models import OptimizationCase
from credit_clear.credit_optimization.models import SettlementAgreement


class DisputeCenterItemSerializer(serializers.Serializer):
    """
    Normalized row for the Hub → Dispute Center tabs (All / Conflicts / Fraud).
    Backed by either a BureauDispute or a FraudAlert.
    """

    id = serializers.IntegerField()
    type = serializers.ChoiceField(choices=["conflict", "fraud"])
    title = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    status = serializers.CharField()
    status_label = serializers.CharField(
        help_text="UI badge text — e.g. 'In progress' / 'Submitted' / 'Resolved'",
    )
    bureau = serializers.CharField(allow_null=True)
    severity = serializers.CharField(allow_null=True)
    occurred_at = serializers.DateTimeField(allow_null=True)


class DisputeCenterResponseSerializer(serializers.Serializer):
    tab = serializers.ChoiceField(choices=["all", "conflicts", "fraud"])
    active_count = serializers.IntegerField()
    resolved_count = serializers.IntegerField()
    items = DisputeCenterItemSerializer(many=True)


class ReportDisputeOrFraudSerializer(serializers.Serializer):
    """Body for POST /credit-optimization/dispute-center/report/."""

    type = serializers.ChoiceField(
        choices=["conflict", "fraud"],
        help_text="conflict → creates a BureauDispute; fraud → creates a FraudAlert",
    )
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(allow_blank=True, required=False, default="")
    bureau = serializers.ChoiceField(
        choices=BureauDispute.Bureau.choices,
        required=False,
        help_text="Required when type=conflict",
    )
    severity = serializers.ChoiceField(
        choices=FraudAlert.AlertSeverity.choices,
        required=False,
        help_text="Defaults to medium when type=fraud",
    )
    affected_account = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default="",
    )

    def validate(self, attrs):
        if attrs["type"] == "conflict" and not attrs.get("bureau"):
            raise serializers.ValidationError(
                {"bureau": "Required when reporting a conflict / dispute."},
            )
        return attrs


# --------------------------------------------------------------------------- #
#  OPTIMIZATION CASES                                                          #
# --------------------------------------------------------------------------- #


class OptimizationCaseListSerializer(serializers.ModelSerializer):
    class Meta:
        model = OptimizationCase
        fields = [
            "id",
            "case_type",
            "title",
            "status",
            "target_amount",
            "achieved_amount",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class OptimizationCaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = OptimizationCase
        fields = [
            "id",
            "case_type",
            "title",
            "description",
            "status",
            "target_amount",
            "achieved_amount",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "achieved_amount", "created_at", "updated_at"]


# --------------------------------------------------------------------------- #
#  BUREAU DISPUTES                                                             #
# --------------------------------------------------------------------------- #


class BureauDisputeListSerializer(serializers.ModelSerializer):
    class Meta:
        model = BureauDispute
        fields = [
            "id",
            "case",
            "bureau",
            "account_name",
            "status",
            "submitted_at",
            "responded_at",
        ]
        read_only_fields = fields


class BureauDisputeSerializer(serializers.ModelSerializer):
    class Meta:
        model = BureauDispute
        fields = [
            "id",
            "case",
            "bureau",
            "dispute_reason",
            "account_name",
            "account_number_masked",
            "dispute_letter",
            "evidence_urls",
            "bureau_reference_number",
            "cfpb_complaint_id",
            "status",
            "bureau_response",
            "resolution_details",
            "submitted_at",
            "responded_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "bureau_reference_number", "cfpb_complaint_id",
            "bureau_response", "resolution_details",
            "submitted_at", "responded_at", "updated_at",
        ]


# --------------------------------------------------------------------------- #
#  NEGOTIATION OFFERS                                                          #
# --------------------------------------------------------------------------- #


class NegotiationOfferListSerializer(serializers.ModelSerializer):
    creditor_name = serializers.CharField(
        source="creditor.name", read_only=True, default=None,
    )

    class Meta:
        model = NegotiationOffer
        fields = [
            "id",
            "case",
            "creditor",
            "creditor_name",
            "offer_type",
            "original_balance",
            "offered_amount",
            "final_agreed_amount",
            "savings",
            "status",
            "deadline",
            "created_at",
        ]
        read_only_fields = fields


class NegotiationOfferSerializer(serializers.ModelSerializer):
    creditor_name = serializers.CharField(
        source="creditor.name", read_only=True, default=None,
    )

    class Meta:
        model = NegotiationOffer
        fields = [
            "id",
            "case",
            "creditor",
            "creditor_name",
            "offer_type",
            "original_balance",
            "offered_amount",
            "counter_amount",
            "final_agreed_amount",
            "savings",
            "proposed_monthly_payment",
            "proposed_term_months",
            "proposed_interest_rate",
            "status",
            "communication_log",
            "deadline",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "counter_amount", "final_agreed_amount",
            "savings", "communication_log", "created_at", "updated_at",
        ]


# --------------------------------------------------------------------------- #
#  SETTLEMENT AGREEMENTS                                                       #
# --------------------------------------------------------------------------- #


class SettlementAgreementSerializer(serializers.ModelSerializer):
    class Meta:
        model = SettlementAgreement
        fields = [
            "id",
            "offer",
            "agreed_amount",
            "monthly_payment",
            "total_months",
            "first_payment_date",
            "agreement_document_url",
            "status",
            "amount_paid",
            "next_payment_date",
            "completed_at",
            "created_at",
        ]
        read_only_fields = [
            "id", "amount_paid", "completed_at", "created_at",
        ]


# --------------------------------------------------------------------------- #
#  CREDIT BUILDING PRODUCTS                                                    #
# --------------------------------------------------------------------------- #


class CreditBuildingProductListSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditBuildingProduct
        fields = [
            "id",
            "case",
            "product_type",
            "provider_name",
            "product_name",
            "enrollment_status",
            "estimated_score_impact",
            "created_at",
        ]
        read_only_fields = fields


class CreditBuildingProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditBuildingProduct
        fields = [
            "id",
            "case",
            "product_type",
            "provider_name",
            "product_name",
            "credit_limit",
            "deposit_required",
            "monthly_fee",
            "annual_fee",
            "interest_rate",
            "reports_to_bureaus",
            "enrollment_status",
            "applied_at",
            "approved_at",
            "estimated_score_impact",
            "referral_url",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "applied_at", "approved_at", "created_at", "updated_at",
        ]


# --------------------------------------------------------------------------- #
#  FRAUD ALERTS                                                                #
# --------------------------------------------------------------------------- #


class FraudAlertListSerializer(serializers.ModelSerializer):
    class Meta:
        model = FraudAlert
        fields = [
            "id",
            "alert_type",
            "severity",
            "title",
            "status",
            "auto_dispute_filed",
            "detected_at",
        ]
        read_only_fields = fields


class FraudAlertSerializer(serializers.ModelSerializer):
    class Meta:
        model = FraudAlert
        fields = [
            "id",
            "case",
            "alert_type",
            "severity",
            "title",
            "description",
            "source",
            "affected_account",
            "exposed_data_types",
            "status",
            "auto_dispute_filed",
            "dispute_reference",
            "detected_at",
            "resolved_at",
        ]
        read_only_fields = [
            "id", "auto_dispute_filed", "dispute_reference",
            "detected_at", "resolved_at",
        ]


# --------------------------------------------------------------------------- #
#  BILL NEGOTIATION RESULTS                                                    #
# --------------------------------------------------------------------------- #


class BillNegotiationResultListSerializer(serializers.ModelSerializer):
    class Meta:
        model = BillNegotiationResult
        fields = [
            "id",
            "case",
            "bill_type",
            "provider_name",
            "original_amount",
            "negotiated_amount",
            "monthly_savings",
            "total_savings",
            "status",
            "created_at",
        ]
        read_only_fields = fields


class BillNegotiationResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = BillNegotiationResult
        fields = [
            "id",
            "case",
            "creditor",
            "bill_type",
            "provider_name",
            "original_amount",
            "negotiated_amount",
            "original_interest_rate",
            "negotiated_interest_rate",
            "monthly_savings",
            "total_savings",
            "subscription_cancelled",
            "status",
            "negotiation_notes",
            "completed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "monthly_savings", "total_savings",
            "completed_at", "created_at", "updated_at",
        ]


# --------------------------------------------------------------------------- #
#  DASHBOARD                                                                   #
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
#  CANCELLATION REQUESTS                                                       #
# --------------------------------------------------------------------------- #


class CancellationRequestListSerializer(serializers.ModelSerializer):
    class Meta:
        model = CancellationRequest
        fields = [
            "id",
            "subscription",
            "provider_name",
            "cancel_reason",
            "monthly_amount",
            "annual_savings",
            "status",
            "requested_at",
            "completed_at",
        ]
        read_only_fields = fields


class CancellationRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = CancellationRequest
        fields = [
            "id",
            "subscription",
            "provider_name",
            "account_identifier",
            "cancel_reason",
            "cancel_reason_detail",
            "monthly_amount",
            "annual_savings",
            "status",
            "assigned_agent",
            "agent_notes",
            "confirmation_number",
            "confirmation_document_url",
            "effective_date",
            "requested_at",
            "completed_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "annual_savings", "status", "assigned_agent",
            "agent_notes", "confirmation_number",
            "confirmation_document_url", "effective_date",
            "requested_at", "completed_at", "updated_at",
        ]


class CancellationRequestCreateSerializer(serializers.Serializer):
    subscription_id = serializers.IntegerField(required=False, allow_null=True)
    provider_name = serializers.CharField(max_length=255)
    account_identifier = serializers.CharField(max_length=255, required=False, default="")
    cancel_reason = serializers.ChoiceField(choices=CancellationRequest.CancelReason.choices)
    cancel_reason_detail = serializers.CharField(required=False, default="", allow_blank=True)
    monthly_amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, default=0)


class OptimizationDashboardSerializer(serializers.Serializer):
    total_cases = serializers.IntegerField()
    open_cases = serializers.IntegerField()
    completed_cases = serializers.IntegerField()
    active_disputes = serializers.IntegerField()
    pending_offers = serializers.IntegerField()
    total_savings = serializers.DecimalField(max_digits=12, decimal_places=2)
    open_fraud_alerts = serializers.IntegerField()
