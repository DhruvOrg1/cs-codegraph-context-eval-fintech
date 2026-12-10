"""Overdraft protection: automatically covers a checking account shortfall
by pulling from a customer-linked savings account, rather than letting the
debit fail or driving the checking account negative.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger("neobank.accounts.overdraft")

OVERDRAFT_TRANSFER_FEE_CENTS = 1_000  # $10 flat fee per overdraft transfer
MAX_DAILY_OVERDRAFT_TRANSFERS = 3


@dataclass(frozen=True)
class OverdraftPlan:
    checking_account_id: int
    linked_savings_account_id: int
    enabled: bool = True


class OverdraftPlanRegistry:
    """Tracks which checking accounts have an overdraft plan linked, and
    how many overdraft transfers each has used today. In-memory only in
    this reference implementation, the same way the rewards ledger is."""

    def __init__(self) -> None:
        self._plans: dict[int, OverdraftPlan] = {}
        self._transfers_used_today: dict[int, int] = {}

    def link(self, checking_account_id: int, savings_account_id: int) -> None:
        self._plans[checking_account_id] = OverdraftPlan(
            checking_account_id=checking_account_id, linked_savings_account_id=savings_account_id,
        )

    def get_plan(self, checking_account_id: int) -> OverdraftPlan | None:
        return self._plans.get(checking_account_id)

    def transfers_used_today(self, checking_account_id: int) -> int:
        return self._transfers_used_today.get(checking_account_id, 0)

    def record_transfer_used(self, checking_account_id: int) -> None:
        self._transfers_used_today[checking_account_id] = (
            self.transfers_used_today(checking_account_id) + 1
        )


@dataclass(frozen=True)
class OverdraftCoverageDecision:
    should_cover: bool
    shortfall_cents: int
    transfer_amount_cents: int
    fee_cents: int
    reason: str


def calculate_shortfall(checking_balance_cents: int, debit_amount_cents: int) -> int:
    """How far negative the checking account would go if the debit were
    allowed to post as-is. Zero or negative means there's no shortfall at
    all -- the account can already cover it."""
    return max(debit_amount_cents - checking_balance_cents, 0)


def decide_overdraft_coverage(
    plan: OverdraftPlan | None,
    checking_balance_cents: int,
    debit_amount_cents: int,
    savings_balance_cents: int,
    overdraft_transfers_used_today: int,
) -> OverdraftCoverageDecision:
    shortfall = calculate_shortfall(checking_balance_cents, debit_amount_cents)
    if shortfall <= 0:
        return OverdraftCoverageDecision(
            should_cover=False, shortfall_cents=0, transfer_amount_cents=0,
            fee_cents=0, reason="No shortfall",
        )

    if plan is None or not plan.enabled:
        return OverdraftCoverageDecision(
            should_cover=False, shortfall_cents=shortfall, transfer_amount_cents=0,
            fee_cents=0, reason="No overdraft protection plan linked to this account",
        )

    if overdraft_transfers_used_today >= MAX_DAILY_OVERDRAFT_TRANSFERS:
        return OverdraftCoverageDecision(
            should_cover=False, shortfall_cents=shortfall, transfer_amount_cents=0,
            fee_cents=0, reason=f"Daily overdraft transfer limit of {MAX_DAILY_OVERDRAFT_TRANSFERS} reached",
        )

    transfer_amount = shortfall + OVERDRAFT_TRANSFER_FEE_CENTS
    if savings_balance_cents < transfer_amount:
        return OverdraftCoverageDecision(
            should_cover=False, shortfall_cents=shortfall, transfer_amount_cents=0,
            fee_cents=0, reason="Linked savings account has insufficient funds to cover the shortfall and fee",
        )

    logger.info(
        "overdraft coverage approved",
        extra={
            "checking_account_id": plan.checking_account_id, "shortfall_cents": shortfall,
            "transfer_amount_cents": transfer_amount,
        },
    )
    return OverdraftCoverageDecision(
        should_cover=True, shortfall_cents=shortfall, transfer_amount_cents=transfer_amount,
        fee_cents=OVERDRAFT_TRANSFER_FEE_CENTS, reason="Covered from linked savings account",
    )
