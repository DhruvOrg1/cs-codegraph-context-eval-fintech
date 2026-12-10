"""Delinquency tracking and collections workflow for past-due loans.

A loan becomes delinquent the day after a scheduled payment is missed, and
moves through increasingly serious delinquency buckets the longer it stays
unpaid, eventually becoming eligible for charge-off (writing the loan off
as a loss) once it crosses the policy's maximum delinquency window.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger("neobank.lending.collections")

CHARGE_OFF_DAYS_PAST_DUE = 180
COLLECTIONS_QUEUE_DAYS_PAST_DUE = 30


class DelinquencyBucket(str, Enum):
    CURRENT = "current"
    DAYS_1_29 = "1_29_days_past_due"
    DAYS_30_59 = "30_59_days_past_due"
    DAYS_60_89 = "60_89_days_past_due"
    DAYS_90_179 = "90_179_days_past_due"
    CHARGE_OFF_ELIGIBLE = "charge_off_eligible"


@dataclass(frozen=True)
class DelinquencyAssessment:
    loan_id: int
    days_past_due: int
    bucket: DelinquencyBucket
    is_charge_off_eligible: bool
    should_enter_collections_queue: bool
    priority_score: int


def bucket_for_days_past_due(days_past_due: int) -> DelinquencyBucket:
    if days_past_due <= 0:
        return DelinquencyBucket.CURRENT
    if days_past_due < 30:
        return DelinquencyBucket.DAYS_1_29
    if days_past_due < 60:
        return DelinquencyBucket.DAYS_30_59
    if days_past_due < 90:
        return DelinquencyBucket.DAYS_60_89
    if days_past_due < CHARGE_OFF_DAYS_PAST_DUE:
        return DelinquencyBucket.DAYS_90_179
    return DelinquencyBucket.CHARGE_OFF_ELIGIBLE


def priority_score_for(days_past_due: int, outstanding_principal_cents: int) -> int:
    """A simple collections-queue priority score: larger outstanding
    balances and longer delinquency both raise priority, since both the
    size of the loss and the urgency of acting increase together. Capped
    so an extremely large balance cannot overwhelm the days-past-due
    signal entirely."""
    balance_component = min(outstanding_principal_cents // 10_000, 500)
    days_component = min(days_past_due * 2, 400)
    return balance_component + days_component


def assess_delinquency(
    loan_id: int, days_past_due: int, outstanding_principal_cents: int
) -> DelinquencyAssessment:
    bucket = bucket_for_days_past_due(days_past_due)
    is_charge_off_eligible = bucket == DelinquencyBucket.CHARGE_OFF_ELIGIBLE
    should_enter_queue = days_past_due >= COLLECTIONS_QUEUE_DAYS_PAST_DUE
    priority = (
        priority_score_for(days_past_due, outstanding_principal_cents)
        if should_enter_queue
        else 0
    )
    assessment = DelinquencyAssessment(
        loan_id=loan_id, days_past_due=days_past_due, bucket=bucket,
        is_charge_off_eligible=is_charge_off_eligible,
        should_enter_collections_queue=should_enter_queue, priority_score=priority,
    )
    if is_charge_off_eligible:
        logger.warning(
            "loan eligible for charge-off",
            extra={"loan_id": loan_id, "days_past_due": days_past_due},
        )
    elif should_enter_queue:
        logger.info(
            "loan entering collections queue",
            extra={"loan_id": loan_id, "days_past_due": days_past_due, "priority_score": priority},
        )
    return assessment


def rank_collections_queue(
    assessments: list[DelinquencyAssessment],
) -> list[DelinquencyAssessment]:
    """Orders a batch of assessments for the collections team to work,
    highest priority first. Loans not yet past the queue threshold are
    excluded entirely rather than sorted to the bottom."""
    queued = [a for a in assessments if a.should_enter_collections_queue]
    return sorted(queued, key=lambda a: a.priority_score, reverse=True)
