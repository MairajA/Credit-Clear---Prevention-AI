"""
Subscription detection service.

Scans a user's transaction history for recurring charge patterns
and creates/updates DetectedSubscription records.

Detection algorithm:
1. Group posted debit/payment transactions by normalized merchant name.
2. For each merchant with 2+ charges, compute the average interval.
3. Map the interval to a frequency (weekly, monthly, quarterly, annual).
4. Assign a confidence score based on: charge count, amount consistency,
   interval regularity.
5. Create or update DetectedSubscription records, skipping merchants
   already tracked as active/cancelled.
"""

from __future__ import annotations

import logging
import statistics
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from credit_clear.accounts.models import DetectedSubscription
from credit_clear.accounts.models import Transaction

logger = logging.getLogger(__name__)

# Interval-to-frequency mapping (days -> frequency)
FREQUENCY_RANGES = [
    (5, 9, DetectedSubscription.Frequency.WEEKLY),
    (12, 18, DetectedSubscription.Frequency.BIWEEKLY),
    (25, 35, DetectedSubscription.Frequency.MONTHLY),
    (80, 100, DetectedSubscription.Frequency.QUARTERLY),
    (160, 200, DetectedSubscription.Frequency.SEMI_ANNUAL),
    (330, 400, DetectedSubscription.Frequency.ANNUAL),
]

MIN_CHARGES = 2
MIN_CONFIDENCE = Decimal("0.40")


def _normalize_merchant(name: str) -> str:
    """Strip transaction-specific suffixes (e.g. 'NETFLIX.COM*12345' -> 'NETFLIX.COM')."""
    cleaned = name.upper().split("*")[0].strip()
    # Also strip trailing numbers/codes after common separators
    for sep in ["#", "-", "  "]:
        cleaned = cleaned.split(sep)[0].strip()
    return cleaned


def _detect_frequency(intervals: list[int]) -> str | None:
    """Map average interval (in days) to a subscription frequency."""
    if not intervals:
        return None
    avg = statistics.mean(intervals)
    for low, high, freq in FREQUENCY_RANGES:
        if low <= avg <= high:
            return freq
    return None


def _compute_confidence(
    charge_count: int,
    amounts: list[Decimal],
    intervals: list[int],
) -> Decimal:
    """
    Confidence score (0.00 - 1.00) based on:
    - charge_count: more charges = higher confidence
    - amount_consistency: low std dev relative to mean = higher
    - interval_regularity: low std dev of intervals = higher
    """
    score = Decimal("0.00")

    # Charge count factor (max 0.30)
    count_factor = min(charge_count / 6, 1.0)
    score += Decimal(str(round(count_factor * 0.30, 2)))

    # Amount consistency factor (max 0.40)
    if len(amounts) >= 2:
        mean_amt = statistics.mean(float(a) for a in amounts)
        if mean_amt > 0:
            std_amt = statistics.stdev(float(a) for a in amounts)
            cv = std_amt / mean_amt  # coefficient of variation
            consistency = max(0, 1.0 - cv * 2)  # cv=0 -> 1.0, cv>=0.5 -> 0
            score += Decimal(str(round(consistency * 0.40, 2)))
    else:
        score += Decimal("0.20")

    # Interval regularity factor (max 0.30)
    if len(intervals) >= 2:
        mean_int = statistics.mean(intervals)
        if mean_int > 0:
            std_int = statistics.stdev(intervals)
            regularity = max(0, 1.0 - (std_int / mean_int) * 2)
            score += Decimal(str(round(regularity * 0.30, 2)))
    else:
        score += Decimal("0.15")

    return min(score, Decimal("1.00"))


def detect_subscriptions(user) -> dict:
    """
    Scan user's transactions and detect subscription patterns.

    Returns:
        {
            "created": int,
            "updated": int,
            "skipped": int,
        }
    """
    # Fetch last 12 months of debit/payment transactions
    since = timezone.now().date() - timedelta(days=365)

    transactions = (
        Transaction.objects
        .filter(
            account__user=user,
            transaction_type__in=[
                Transaction.TransactionType.DEBIT,
                Transaction.TransactionType.PAYMENT,
            ],
            status=Transaction.TransactionStatus.POSTED,
            transaction_date__gte=since,
        )
        .exclude(merchant_name="")
        .order_by("transaction_date")
        .values("merchant_name", "amount", "transaction_date", "category", "account_id")
    )

    # Group by normalized merchant name
    merchant_groups: dict[str, list] = defaultdict(list)
    for txn in transactions:
        key = _normalize_merchant(txn["merchant_name"])
        if key:
            merchant_groups[key].append(txn)

    # Already tracked subscriptions (skip these normalized names)
    existing = set(
        DetectedSubscription.objects
        .filter(
            user=user,
            status__in=[
                DetectedSubscription.Status.ACTIVE,
                DetectedSubscription.Status.CANCELLED,
            ],
        )
        .values_list("normalized_name", flat=True)
    )

    stats = {"created": 0, "updated": 0, "skipped": 0}

    for normalized, txns in merchant_groups.items():
        if len(txns) < MIN_CHARGES:
            continue

        if normalized in existing:
            stats["skipped"] += 1
            continue

        # Sort by date and compute intervals
        txns.sort(key=lambda t: t["transaction_date"])
        dates = [t["transaction_date"] for t in txns]
        amounts = [t["amount"] for t in txns]
        intervals = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]

        frequency = _detect_frequency(intervals)
        if not frequency:
            continue

        confidence = _compute_confidence(len(txns), amounts, intervals)
        if confidence < MIN_CONFIDENCE:
            continue

        avg_amount = sum(amounts) / len(amounts)

        # Create or update
        sub, created = DetectedSubscription.objects.update_or_create(
            user=user,
            normalized_name=normalized,
            status__in=[DetectedSubscription.Status.DETECTED, DetectedSubscription.Status.PAUSED],
            defaults={
                "merchant_name": txns[-1]["merchant_name"],  # most recent raw name
                "category": txns[-1].get("category", ""),
                "account_id": txns[-1].get("account_id"),
                "amount": round(avg_amount, 2),
                "frequency": frequency,
                "status": DetectedSubscription.Status.DETECTED,
                "last_charge_date": dates[-1],
                "first_detected_date": dates[0],
                "charge_count": len(txns),
                "confidence_score": confidence,
            },
        )

        # Estimate next charge date
        freq_days = {
            DetectedSubscription.Frequency.WEEKLY: 7,
            DetectedSubscription.Frequency.BIWEEKLY: 14,
            DetectedSubscription.Frequency.MONTHLY: 30,
            DetectedSubscription.Frequency.QUARTERLY: 90,
            DetectedSubscription.Frequency.SEMI_ANNUAL: 180,
            DetectedSubscription.Frequency.ANNUAL: 365,
        }
        sub.next_charge_date = dates[-1] + timedelta(days=freq_days.get(frequency, 30))
        sub.save(update_fields=["next_charge_date"])

        if created:
            stats["created"] += 1
        else:
            stats["updated"] += 1

    return stats
