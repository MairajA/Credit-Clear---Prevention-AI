"""
Module-level re-exports of TextChoices.choices lists used in serializers.

drf-spectacular's `ENUM_NAME_OVERRIDES` setting resolves values via
`importlib.import_module` — it can't reach nested class attributes like
`LinkedAccount.LinkStatus.choices`. Re-exporting them here as top-level
names gives `ENUM_NAME_OVERRIDES` a path it can actually import.
"""
from __future__ import annotations

from credit_clear.accounts.models import DetectedSubscription
from credit_clear.accounts.models import LinkedAccount
from credit_clear.accounts.models import PaymentDue
from credit_clear.accounts.models import Transaction
from credit_clear.ai_engine.models import CreditReportPull
from credit_clear.ai_engine.models import InterventionPlanStep
from credit_clear.ai_engine.models import RecoveryPlan
from credit_clear.concierge.models import ConciergeTicket
from credit_clear.copilot.models import Conversation
from credit_clear.copilot.models import Message as CopilotMessage
from credit_clear.credit_optimization.models import BillNegotiationResult
from credit_clear.credit_optimization.models import BureauDispute
from credit_clear.credit_optimization.models import CancellationRequest
from credit_clear.credit_optimization.models import FraudAlert
from credit_clear.credit_optimization.models import NegotiationOffer
from credit_clear.credit_optimization.models import OptimizationCase
from credit_clear.education.models import EducationContent
from credit_clear.fallback_payment.models import FallbackPayment
from credit_clear.interventions.models import Intervention
from credit_clear.notifications.models import BalanceAlertRule
from credit_clear.notifications.models import Notification
from credit_clear.recovery_roadmap.models import RoadmapAction
from credit_clear.recovery_roadmap.models import RoadmapMilestone
from credit_clear.risk_monitoring.models import CreditScore
from credit_clear.risk_monitoring.models import RiskAlert
from credit_clear.savings.models import SavingsGoal
from credit_clear.users.models import SharedAccess
from credit_clear.users.models import User

# ── Status enums ────────────────────────────────────────────────────────────
ACCOUNT_LINK_STATUS = LinkedAccount.LinkStatus.choices
TRANSACTION_STATUS = Transaction.TransactionStatus.choices
DETECTED_SUBSCRIPTION_STATUS = DetectedSubscription.Status.choices
PAYMENT_DUE_STATUS = PaymentDue.DueStatus.choices
INTERVENTION_STATUS = Intervention.Status.choices
RISK_ALERT_STATUS = RiskAlert.AlertStatus.choices
RECOVERY_PLAN_STATUS = RecoveryPlan.PlanStatus.choices
PLAN_STEP_STATUS = InterventionPlanStep.StepStatus.choices
ROADMAP_MILESTONE_STATUS = RoadmapMilestone.Status.choices
ROADMAP_ACTION_STATUS = RoadmapAction.ActionStatus.choices
BUREAU_DISPUTE_STATUS = BureauDispute.DisputeStatus.choices
FRAUD_ALERT_STATUS = FraudAlert.AlertStatus.choices
OPTIMIZATION_CASE_STATUS = OptimizationCase.Status.choices
NEGOTIATION_OFFER_STATUS = NegotiationOffer.OfferStatus.choices
NOTIFICATION_STATUS = Notification.Status.choices
SHARED_ACCESS_STATUS = SharedAccess.Status.choices
CONVERSATION_STATUS = Conversation.Status.choices
CANCELLATION_REQUEST_STATUS = CancellationRequest.Status.choices
FALLBACK_PAYMENT_STATUS = FallbackPayment.Status.choices

# ── Category enums ─────────────────────────────────────────────────────────
NOTIFICATION_CATEGORY = Notification.Category.choices

# ── Source enums ───────────────────────────────────────────────────────────
CREDIT_SCORE_SOURCE = CreditScore.Source.choices

# ── Content-type enums ─────────────────────────────────────────────────────
COPILOT_MESSAGE_CONTENT_TYPE = CopilotMessage.ContentType.choices

# ── Frequency enums ────────────────────────────────────────────────────────
SUBSCRIPTION_FREQUENCY = DetectedSubscription.Frequency.choices

# ── Alert-type enums ───────────────────────────────────────────────────────
BALANCE_ALERT_TYPE = BalanceAlertRule.AlertType.choices
FRAUD_ALERT_TYPE = FraudAlert.AlertType.choices

# ── Strategy enums ─────────────────────────────────────────────────────────
INTERVENTION_STRATEGY = Intervention.Strategy.choices
RECOVERY_PLAN_STRATEGY = RecoveryPlan.Strategy.choices

# ── Additional collision sources surfaced by drf-spectacular ───────────────
CREDIT_REPORT_PULL_STATUS = CreditReportPull.PullStatus.choices
BILL_NEGOTIATION_STATUS = BillNegotiationResult.NegotiationStatus.choices
SAVINGS_GOAL_STATUS = SavingsGoal.Status.choices
CONCIERGE_TICKET_STATUS = ConciergeTicket.Status.choices
CONCIERGE_TICKET_CATEGORY = ConciergeTicket.Category.choices
EDUCATION_CONTENT_TYPE = EducationContent.ContentType.choices
ONBOARDING_STEP = User.OnboardingStep.choices
