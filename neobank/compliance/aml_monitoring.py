"""Ongoing anti-money-laundering transaction monitoring: distinct from the
fraud domain's risk scoring (which protects the customer and the bank from
account compromise), this module exists to satisfy regulatory reporting
obligations -- specifically, flagging large cash-like transactions for a
Currency Transaction Report (CTR) equivalent, and tracking aggregate
activity against a rolling reporting window.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

logger = logging.getLogger("neobank.compliance.aml_monitoring")

CTR_THRESHOLD_CENTS = 10_000_00  # $10,000, matching the real-world CTR trigger
AGGREGATION_WINDOW_DAYS = 1
MONITORING_PERIOD_DAYS = 30
HIGH_AGGREGATE_ACTIVITY_THRESHOLD_CENTS = 50_000_00


@dataclass(frozen=True)
class AmlFlag:
    account_id: int
    flag_type: str
    amount_cents: int
    reason: str


@dataclass
class AccountActivitySummary:
    account_id: int
    period_start: datetime
    period_end: datetime
    total_cash_equivalent_cents: int = 0
    total_transaction_count: int = 0


def requires_ctr_filing(amount_cents: int) -> bool:
    """A single transaction at or above the CTR threshold requires its own
    report, independent of any aggregation."""
    return amount_cents >= CTR_THRESHOLD_CENTS


def check_same_day_aggregation(
    account_id: int, same_day_amounts_cents: list[int]
) -> AmlFlag | None:
    """Several transactions on the same calendar day that individually fall
    under the CTR threshold, but sum to at or above it, trigger the same
    filing requirement as a single large transaction would -- this is the
    aggregation rule that structuring (see the fraud domain's
    `structuring_check`) is specifically designed to evade."""
    total = sum(same_day_amounts_cents)
    if total >= CTR_THRESHOLD_CENTS and all(a < CTR_THRESHOLD_CENTS for a in same_day_amounts_cents):
        return AmlFlag(
            account_id=account_id, flag_type="same_day_aggregation", amount_cents=total,
            reason=f"{len(same_day_amounts_cents)} same-day transactions totaling {total} cents",
        )
    return None


def check_aggregate_activity(summary: AccountActivitySummary) -> AmlFlag | None:
    """Flags an account whose total activity over the monitoring period is
    unusually high, even if no single transaction or single day crossed
    the CTR threshold -- a slower-moving pattern that per-transaction and
    per-day checks alone would miss."""
    if summary.total_cash_equivalent_cents >= HIGH_AGGREGATE_ACTIVITY_THRESHOLD_CENTS:
        return AmlFlag(
            account_id=summary.account_id, flag_type="high_aggregate_activity",
            amount_cents=summary.total_cash_equivalent_cents,
            reason=(
                f"{summary.total_cash_equivalent_cents} cents across "
                f"{summary.total_transaction_count} transactions in the monitoring period"
            ),
        )
    return None


def monitoring_window(as_of: datetime) -> tuple[datetime, datetime]:
    return as_of - timedelta(days=MONITORING_PERIOD_DAYS), as_of


class AmlMonitor:
    def evaluate_transaction(
        self, account_id: int, amount_cents: int, same_day_amounts_cents: list[int]
    ) -> list[AmlFlag]:
        flags: list[AmlFlag] = []
        if requires_ctr_filing(amount_cents):
            flags.append(
                AmlFlag(
                    account_id=account_id, flag_type="ctr_required", amount_cents=amount_cents,
                    reason=f"Single transaction of {amount_cents} cents meets the CTR threshold",
                )
            )
        aggregation_flag = check_same_day_aggregation(account_id, same_day_amounts_cents)
        if aggregation_flag is not None:
            flags.append(aggregation_flag)
        if flags:
            logger.warning(
                "AML flags raised",
                extra={"account_id": account_id, "flag_count": len(flags)},
            )
        return flags

    def evaluate_period_summary(self, summary: AccountActivitySummary) -> list[AmlFlag]:
        flag = check_aggregate_activity(summary)
        return [flag] if flag is not None else []
