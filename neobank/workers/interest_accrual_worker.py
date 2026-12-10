"""Nightly background job that accrues interest on every active savings
account. Runs outside the request/response cycle, invoked by an external
scheduler (not included in this reference implementation).
"""
from __future__ import annotations

import logging
from datetime import date

from neobank.accounts.models import AccountType
from neobank.accounts.repository import AccountRepository
from neobank.ledger.service import LedgerService

logger = logging.getLogger("neobank.workers.interest_accrual")

SAVINGS_ANNUAL_RATE_BPS = 150  # 1.50% APR, accrued daily


class InterestAccrualWorker:
    def __init__(self, accounts: AccountRepository, ledger: LedgerService) -> None:
        self._accounts = accounts
        self._ledger = ledger

    def run_once(self, as_of: date | None = None) -> int:
        """Accrues one day's interest for every active savings account.
        Returns the number of accounts processed."""
        as_of = as_of or date.today()
        savings_accounts = self._accounts.list_active_by_type(AccountType.SAVINGS)
        processed = 0
        for account in savings_accounts:
            balance = self._ledger.get_balance(account.id)
            if balance <= 0:
                continue
            daily_interest_cents = self._daily_interest_cents(balance)
            if daily_interest_cents <= 0:
                continue
            self._ledger.postings.post_interest_accrual(
                account_id=account.id, amount_cents=daily_interest_cents,
                idempotency_key=f"interest_accrual_{account.id}_{as_of.isoformat()}",
                description=f"Daily interest accrual for {as_of.isoformat()}",
            )
            processed += 1
        logger.info(
            "interest accrual run complete",
            extra={"as_of": as_of.isoformat(), "accounts_processed": processed},
        )
        return processed

    @staticmethod
    def _daily_interest_cents(balance_cents: int) -> int:
        daily_rate = (SAVINGS_ANNUAL_RATE_BPS / 10_000) / 365
        return round(balance_cents * daily_rate)
