"""Account lifecycle and available-balance calculation.

Available balance is the ledger's settled balance minus every active hold
-- it is never stored directly, always computed fresh, so it can never
drift out of sync with the ledger or with hold state.
"""
from __future__ import annotations

import logging

from neobank.accounts.models import Account, AccountStatus, AccountType
from neobank.accounts.overdraft import OverdraftPlanRegistry, decide_overdraft_coverage
from neobank.accounts.repository import AccountRepository
from neobank.ledger.service import LedgerService

logger = logging.getLogger("neobank.accounts.service")


class AccountNotActiveError(Exception):
    pass


class AccountService:
    def __init__(
        self, repository: AccountRepository, ledger: LedgerService,
        overdraft_plans: OverdraftPlanRegistry | None = None,
    ) -> None:
        self._repository = repository
        self._ledger = ledger
        self._overdraft_plans = overdraft_plans or OverdraftPlanRegistry()

    def open_account(self, customer_id: int, account_type: AccountType) -> Account:
        account = self._repository.insert_account(customer_id, account_type)
        logger.info(
            "account opened",
            extra={"customer_id": customer_id, "account_id": account.id,
                   "account_type": account_type.value},
        )
        return account

    def freeze_account(self, account_id: int) -> None:
        self._repository.update_status(account_id, AccountStatus.FROZEN)
        logger.info("account frozen", extra={"account_id": account_id})

    def unfreeze_account(self, account_id: int) -> None:
        self._repository.update_status(account_id, AccountStatus.ACTIVE)
        logger.info("account unfrozen", extra={"account_id": account_id})

    def close_account(self, account_id: int) -> None:
        account = self._repository.get_by_id(account_id)
        if account is None:
            raise ValueError(f"Unknown account {account_id}")
        if self.available_balance(account_id) != 0:
            raise ValueError(
                f"Cannot close account {account_id} with a non-zero available balance"
            )
        self._repository.update_status(account_id, AccountStatus.CLOSED)
        logger.info("account closed", extra={"account_id": account_id})

    def available_balance(self, account_id: int) -> int:
        settled_balance = self._ledger.get_balance(account_id)
        held_amount = sum(h.amount_cents for h in self._repository.list_active_holds(account_id))
        return settled_balance - held_amount

    def place_hold(self, account_id: int, amount_cents: int, reason: str) -> int:
        account = self._repository.get_by_id(account_id)
        if account is None or not account.accepts_debits():
            raise AccountNotActiveError(f"Account {account_id} cannot accept a new hold")
        hold = self._repository.insert_hold(account_id, amount_cents, reason)
        logger.info(
            "hold placed",
            extra={"account_id": account_id, "amount_cents": amount_cents, "hold_id": hold.id},
        )
        return hold.id

    def release_hold(self, hold_id: int) -> None:
        self._repository.release_hold(hold_id)
        logger.info("hold released", extra={"hold_id": hold_id})

    def require_active_account(self, account_id: int, action_description: str) -> Account:
        """`action_description` names what the caller was trying to do
        (e.g. "internal transfer", "external transfer") so that the
        resulting error -- surfaced to support agents and customers alike
        -- says what failed, not just which account."""
        account = self._repository.get_by_id(account_id)
        if account is None:
            raise ValueError(f"Unknown account {account_id}")
        if not account.accepts_debits():
            raise AccountNotActiveError(
                f"Account {account_id} is {account.status.value} and cannot be used for {action_description}"
            )
        return account

    def link_overdraft_protection(self, checking_account_id: int, savings_account_id: int) -> None:
        self._overdraft_plans.link(checking_account_id, savings_account_id)
        logger.info(
            "overdraft protection linked",
            extra={"checking_account_id": checking_account_id, "savings_account_id": savings_account_id},
        )

    def cover_shortfall_if_needed(self, checking_account_id: int, debit_amount_cents: int) -> int:
        """Called before debiting a checking account for more than it can
        cover: pulls from the linked savings account (plus a flat fee) if
        an overdraft plan is linked and eligible. Returns the amount
        transferred from savings, in cents (0 if no transfer was needed or
        possible)."""
        plan = self._overdraft_plans.get_plan(checking_account_id)
        checking_balance = self.available_balance(checking_account_id)
        savings_balance = (
            self.available_balance(plan.linked_savings_account_id) if plan is not None else 0
        )
        decision = decide_overdraft_coverage(
            plan=plan, checking_balance_cents=checking_balance, debit_amount_cents=debit_amount_cents,
            savings_balance_cents=savings_balance,
            overdraft_transfers_used_today=self._overdraft_plans.transfers_used_today(checking_account_id),
        )
        if not decision.should_cover:
            return 0

        self._ledger.postings.post_transfer(
            from_account_id=plan.linked_savings_account_id, to_account_id=checking_account_id,
            amount_cents=decision.transfer_amount_cents,
            idempotency_key=f"overdraft_cover_{checking_account_id}_{decision.transfer_amount_cents}",
            description="Overdraft protection transfer",
        )
        self._ledger.postings.post_fee(
            account_id=checking_account_id, amount_cents=decision.fee_cents,
            idempotency_key=f"overdraft_fee_{checking_account_id}_{decision.transfer_amount_cents}",
            fee_type="overdraft_protection",
        )
        self._overdraft_plans.record_transfer_used(checking_account_id)
        logger.info(
            "overdraft protection transfer completed",
            extra={"checking_account_id": checking_account_id,
                   "transfer_amount_cents": decision.transfer_amount_cents},
        )
        return decision.transfer_amount_cents
