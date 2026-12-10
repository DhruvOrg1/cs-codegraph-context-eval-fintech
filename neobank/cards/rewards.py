"""Card rewards/cashback program: earns cashback on captured card
transactions at a category-specific rate, and credits it back to the
customer's account once a month.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger("neobank.cards.rewards")

DEFAULT_CASHBACK_RATE_BPS = 100  # 1% on most spending
_CATEGORY_RATES_BPS = {
    "groceries": 300,
    "dining": 200,
    "travel": 250,
    "gas": 150,
}
MINIMUM_MONTHLY_PAYOUT_CENTS = 100  # cashback balances under $1 roll over


@dataclass(frozen=True)
class CashbackEarning:
    authorization_amount_cents: int
    category: str
    rate_bps: int
    earned_cents: int


def cashback_rate_for_category(category: str) -> int:
    return _CATEGORY_RATES_BPS.get(category.lower(), DEFAULT_CASHBACK_RATE_BPS)


def calculate_cashback(final_amount_cents: int, category: str) -> CashbackEarning:
    rate_bps = cashback_rate_for_category(category)
    earned_cents = (final_amount_cents * rate_bps) // 10_000
    return CashbackEarning(
        authorization_amount_cents=final_amount_cents, category=category,
        rate_bps=rate_bps, earned_cents=earned_cents,
    )


class RewardsLedger:
    """An in-memory accrual ledger for cashback earned between payout
    cycles. A production deployment would persist this per-account, the
    same way the main ledger persists postings; this reference
    implementation keeps it in memory for simplicity."""

    def __init__(self) -> None:
        self._accrued_cents: dict[int, int] = {}

    def accrue(self, account_id: int, earning: CashbackEarning) -> None:
        self._accrued_cents[account_id] = self._accrued_cents.get(account_id, 0) + earning.earned_cents
        logger.debug(
            "cashback accrued",
            extra={"account_id": account_id, "earned_cents": earning.earned_cents,
                   "category": earning.category},
        )

    def accrued_balance(self, account_id: int) -> int:
        return self._accrued_cents.get(account_id, 0)

    def is_eligible_for_payout(self, account_id: int) -> bool:
        return self.accrued_balance(account_id) >= MINIMUM_MONTHLY_PAYOUT_CENTS

    def clear_after_payout(self, account_id: int) -> int:
        """Resets an account's accrued balance to zero and returns the
        amount that was paid out, for the caller to post to the ledger."""
        payout_cents = self._accrued_cents.pop(account_id, 0)
        if payout_cents > 0:
            logger.info(
                "cashback payout cleared from accrual ledger",
                extra={"account_id": account_id, "payout_cents": payout_cents},
            )
        return payout_cents
