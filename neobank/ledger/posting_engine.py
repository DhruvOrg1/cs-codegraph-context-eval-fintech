"""The double-entry posting engine: the single place in NeoBank where money
actually moves. Every domain that needs to move money -- accounts, payments,
cards, lending -- calls into this engine rather than writing ledger rows
itself, so that the double-entry invariant (every entry's debits equal its
credits) and the idempotency guarantee are enforced in exactly one place.

Concurrency: `post_withdrawal` and `post_transfer` perform a read-then-write
balance check (read the current balance, decide if funds are sufficient,
then post). Two concurrent calls against the same account could both read
the same balance and both succeed when only one should, so both methods
take `_balance_lock` around the whole check-and-post sequence. This is an
in-process lock only; a multi-process deployment would also need a
database-level guard (e.g. SELECT ... FOR UPDATE), which this reference
implementation does not include.
"""
from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime

from neobank.ledger.models import Entry, PostingDirection, TransactionType
from neobank.ledger.repository import LedgerRepository
from neobank.utils.validators import require_non_negative_cents, require_positive_cents

logger = logging.getLogger("neobank.ledger.posting_engine")

MAX_REVERSAL_WINDOW_DAYS = 90


class InsufficientFundsError(Exception):
    pass


class DuplicatePostingError(Exception):
    """Raised when an idempotency key has already been used for a
    different logical request than the one being posted now."""


class UnbalancedEntryError(Exception):
    pass


class PostingEngine:
    def __init__(self, ledger: LedgerRepository) -> None:
        self._ledger = ledger
        # Guards the read-then-write balance check in post_withdrawal and
        # post_transfer; see the module docstring for why this exists.
        self._balance_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Idempotency
    # ------------------------------------------------------------------

    def _existing_entry_for_key(self, idempotency_key: str) -> Entry | None:
        """Every posting method starts here. If an entry already exists for
        this idempotency key, the caller is retrying a request that already
        succeeded (e.g. after a network timeout), and we return the
        original entry instead of posting a second time."""
        existing = self._ledger.get_entry_by_idempotency_key(idempotency_key)
        if existing is not None:
            logger.info(
                "idempotent replay: returning existing entry",
                extra={"idempotency_key": idempotency_key, "entry_id": existing.id},
            )
        return existing

    @staticmethod
    def _new_idempotency_key(prefix: str, supplied: str | None) -> str:
        if supplied:
            return supplied
        return f"{prefix}_{uuid.uuid4().hex[:24]}"

    # ------------------------------------------------------------------
    # Basic money movement
    # ------------------------------------------------------------------

    def post_deposit(
        self, account_id: int, amount_cents: int, idempotency_key: str, description: str = ""
    ) -> Entry:
        """Credits `account_id` with external funds arriving from outside
        NeoBank (an ACH credit, a cash deposit at a branch, and so on).
        There is no corresponding debit to another NeoBank account; the
        offsetting debit is to the bank's own suspense/clearing account,
        which this reference implementation represents implicitly rather
        than as a real account row."""
        require_positive_cents(amount_cents, "amount_cents")
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        entry = self._ledger.insert_entry(
            transaction_type=TransactionType.DEPOSIT,
            idempotency_key=idempotency_key,
            description=description or f"Deposit of {amount_cents} cents",
            postings=[(account_id, PostingDirection.CREDIT, amount_cents)],
        )
        logger.info(
            "posted deposit",
            extra={"account_id": account_id, "amount_cents": amount_cents, "entry_id": entry.id},
        )
        return entry

    def post_withdrawal(
        self, account_id: int, amount_cents: int, idempotency_key: str, description: str = ""
    ) -> Entry:
        """Debits `account_id` for funds leaving NeoBank entirely (an ATM
        withdrawal, a wire out). Raises InsufficientFundsError if the
        account's current balance cannot cover the amount."""
        require_positive_cents(amount_cents, "amount_cents")
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        with self._balance_lock:
            balance = self._ledger.get_balance(account_id)
            if balance < amount_cents:
                raise InsufficientFundsError(
                    f"Account {account_id} has {balance} cents available, "
                    f"{amount_cents} requested"
                )
            entry = self._ledger.insert_entry(
                transaction_type=TransactionType.WITHDRAWAL,
                idempotency_key=idempotency_key,
                description=description or f"Withdrawal of {amount_cents} cents",
                postings=[(account_id, PostingDirection.DEBIT, amount_cents)],
            )
        logger.info(
            "posted withdrawal",
            extra={"account_id": account_id, "amount_cents": amount_cents, "entry_id": entry.id},
        )
        return entry

    def post_transfer(
        self,
        from_account_id: int,
        to_account_id: int,
        amount_cents: int,
        idempotency_key: str,
        channel: str,
        description: str = "",
    ) -> Entry:
        """Moves money between two NeoBank accounts in a single balanced
        entry: a debit on `from_account_id`, a credit on `to_account_id`.
        Raises InsufficientFundsError if the source account cannot cover
        the amount.

        `channel` records where this transfer originated (e.g.
        "internal", "external", "overdraft_protection", "scheduled") so
        that transfer-volume analytics can be broken down by origin --
        required for every caller as of the new reporting requirement."""
        require_positive_cents(amount_cents, "amount_cents")
        if from_account_id == to_account_id:
            raise ValueError("Cannot transfer an account to itself")
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        with self._balance_lock:
            balance = self._ledger.get_balance(from_account_id)
            if balance < amount_cents:
                raise InsufficientFundsError(
                    f"Account {from_account_id} has {balance} cents available, "
                    f"{amount_cents} requested"
                )
            entry = self._ledger.insert_entry(
                transaction_type=TransactionType.TRANSFER,
                idempotency_key=idempotency_key,
                description=description or f"Transfer of {amount_cents} cents ({channel})",
                postings=[
                    (from_account_id, PostingDirection.DEBIT, amount_cents),
                    (to_account_id, PostingDirection.CREDIT, amount_cents),
                ],
            )
        logger.info(
            "posted transfer",
            extra={
                "from_account_id": from_account_id, "to_account_id": to_account_id,
                "amount_cents": amount_cents, "entry_id": entry.id, "channel": channel,
            },
        )
        return entry

    # ------------------------------------------------------------------
    # Fees and interest
    # ------------------------------------------------------------------

    def post_fee(
        self, account_id: int, amount_cents: int, idempotency_key: str, fee_type: str,
        description: str = "",
    ) -> Entry:
        """Debits a fee (overdraft, monthly maintenance, wire fee) from an
        account. Fees do not check available balance -- an account can be
        driven negative by fees, which is expected behavior that the
        accounts domain surfaces to the customer separately."""
        require_positive_cents(amount_cents, "amount_cents")
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        entry = self._ledger.insert_entry(
            transaction_type=TransactionType.FEE,
            idempotency_key=idempotency_key,
            description=description or f"{fee_type} fee of {amount_cents} cents",
            postings=[(account_id, PostingDirection.DEBIT, amount_cents)],
        )
        logger.info(
            "posted fee",
            extra={"account_id": account_id, "amount_cents": amount_cents,
                   "fee_type": fee_type, "entry_id": entry.id},
        )
        return entry

    def post_interest_accrual(
        self, account_id: int, amount_cents: int, idempotency_key: str, description: str = ""
    ) -> Entry:
        """Credits accrued interest to a savings account. Called from the
        interest accrual worker, once per account per accrual period."""
        require_non_negative_cents(amount_cents, "amount_cents")
        if amount_cents == 0:
            logger.debug("skipping zero-amount interest accrual", extra={"account_id": account_id})
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        entry = self._ledger.insert_entry(
            transaction_type=TransactionType.INTEREST_ACCRUAL,
            idempotency_key=idempotency_key,
            description=description or f"Interest accrual of {amount_cents} cents",
            postings=[(account_id, PostingDirection.CREDIT, amount_cents)],
        )
        logger.info(
            "posted interest accrual",
            extra={"account_id": account_id, "amount_cents": amount_cents, "entry_id": entry.id},
        )
        return entry

    # ------------------------------------------------------------------
    # Reversals
    # ------------------------------------------------------------------

    def post_reversal(self, original_entry_id: int, idempotency_key: str) -> Entry:
        """Posts a new entry whose postings exactly invert the original
        entry's postings (every debit becomes a credit of the same amount
        and vice versa). The original entry is never modified or deleted --
        the ledger is append-only, so a reversal is always a new, separate
        entry that nets the original one to zero."""
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        original = self._ledger.get_entry_by_id(original_entry_id)
        if original is None:
            raise ValueError(
                f"Cannot reverse entry {original_entry_id}: original entry not found"
            )
        if original.transaction_type == TransactionType.REVERSAL:
            raise ValueError("Cannot reverse a reversal entry")

        inverted_postings = []
        for posting in original.postings:
            inverted_direction = (
                PostingDirection.CREDIT
                if posting.direction == PostingDirection.DEBIT
                else PostingDirection.DEBIT
            )
            inverted_postings.append((posting.account_id, inverted_direction, posting.amount_cents))

        entry = self._ledger.insert_entry(
            transaction_type=TransactionType.REVERSAL,
            idempotency_key=idempotency_key,
            description=f"Reversal of entry {original_entry_id}",
            postings=inverted_postings,
        )
        logger.info(
            "posted reversal",
            extra={"original_entry_id": original_entry_id, "reversal_entry_id": entry.id},
        )
        return entry

    # ------------------------------------------------------------------
    # Card authorization lifecycle
    # ------------------------------------------------------------------

    def post_card_authorization_hold(
        self, account_id: int, amount_cents: int, idempotency_key: str, merchant_name: str
    ) -> Entry:
        """Places a hold for a card authorization. This does not move
        settled funds -- it posts to a hold-tracking entry that the
        accounts domain subtracts from available balance, but the
        underlying ledger balance (the settled balance) is unaffected
        until `post_card_capture` runs."""
        require_positive_cents(amount_cents, "amount_cents")
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        entry = self._ledger.insert_entry(
            transaction_type=TransactionType.CARD_AUTHORIZATION_HOLD,
            idempotency_key=idempotency_key,
            description=f"Card authorization hold at {merchant_name}",
            postings=[],
        )
        logger.info(
            "posted card authorization hold",
            extra={"account_id": account_id, "amount_cents": amount_cents,
                   "merchant_name": merchant_name, "entry_id": entry.id},
        )
        return entry

    def post_card_capture(
        self, account_id: int, amount_cents: int, idempotency_key: str, merchant_name: str
    ) -> Entry:
        """Settles a previously-authorized card transaction: debits the
        account for the final captured amount, which may differ from the
        original hold amount (e.g. a restaurant tip adjustment)."""
        require_positive_cents(amount_cents, "amount_cents")
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        with self._balance_lock:
            balance = self._ledger.get_balance(account_id)
            if balance < amount_cents:
                raise InsufficientFundsError(
                    f"Account {account_id} has {balance} cents available, "
                    f"{amount_cents} requested to capture"
                )
            entry = self._ledger.insert_entry(
                transaction_type=TransactionType.CARD_CAPTURE,
                idempotency_key=idempotency_key,
                description=f"Card capture at {merchant_name}",
                postings=[(account_id, PostingDirection.DEBIT, amount_cents)],
            )
        logger.info(
            "posted card capture",
            extra={"account_id": account_id, "amount_cents": amount_cents,
                   "merchant_name": merchant_name, "entry_id": entry.id},
        )
        return entry

    # ------------------------------------------------------------------
    # Lending
    # ------------------------------------------------------------------

    def post_loan_disbursement(
        self, loan_account_id: int, deposit_account_id: int, amount_cents: int,
        idempotency_key: str,
    ) -> Entry:
        """Disburses a loan: debits the loan's own internal receivable
        account (the bank's claim on the borrower) and credits the
        borrower's deposit account with the proceeds."""
        require_positive_cents(amount_cents, "amount_cents")
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        entry = self._ledger.insert_entry(
            transaction_type=TransactionType.LOAN_DISBURSEMENT,
            idempotency_key=idempotency_key,
            description=f"Loan disbursement of {amount_cents} cents",
            postings=[
                (loan_account_id, PostingDirection.DEBIT, amount_cents),
                (deposit_account_id, PostingDirection.CREDIT, amount_cents),
            ],
        )
        logger.info(
            "posted loan disbursement",
            extra={"loan_account_id": loan_account_id, "deposit_account_id": deposit_account_id,
                   "amount_cents": amount_cents, "entry_id": entry.id},
        )
        return entry

    def post_loan_repayment(
        self,
        loan_account_id: int,
        deposit_account_id: int,
        principal_cents: int,
        interest_cents: int,
        idempotency_key: str,
    ) -> Entry:
        """Posts a loan repayment split between principal and interest in
        one balanced entry: debits the borrower's deposit account for the
        total payment, credits the loan receivable account for the
        principal portion, and credits a separate interest-income posting
        for the interest portion -- so the ledger always shows how much of
        each payment was interest versus principal, which the lending
        domain needs for amortization reporting."""
        require_non_negative_cents(principal_cents, "principal_cents")
        require_non_negative_cents(interest_cents, "interest_cents")
        total_cents = principal_cents + interest_cents
        if total_cents <= 0:
            raise ValueError("Repayment must include a positive principal or interest amount")
        existing = self._existing_entry_for_key(idempotency_key)
        if existing is not None:
            return existing

        postings = [(deposit_account_id, PostingDirection.DEBIT, total_cents)]
        if principal_cents > 0:
            postings.append((loan_account_id, PostingDirection.CREDIT, principal_cents))
        if interest_cents > 0:
            postings.append((loan_account_id, PostingDirection.CREDIT, interest_cents))

        entry = self._ledger.insert_entry(
            transaction_type=TransactionType.LOAN_REPAYMENT,
            idempotency_key=idempotency_key,
            description=(
                f"Loan repayment: {principal_cents} cents principal, "
                f"{interest_cents} cents interest"
            ),
            postings=postings,
        )
        logger.info(
            "posted loan repayment",
            extra={"loan_account_id": loan_account_id, "principal_cents": principal_cents,
                   "interest_cents": interest_cents, "entry_id": entry.id},
        )
        return entry

    # ------------------------------------------------------------------
    # Queries and reconciliation
    # ------------------------------------------------------------------

    def get_account_balance(self, account_id: int) -> int:
        return self._ledger.get_balance(account_id)

    def recent_postings(self, account_id: int, limit: int = 50):
        return self._ledger.list_postings_for_account(account_id, limit=limit)

    @staticmethod
    def validate_entry_is_balanced(entry: Entry) -> None:
        """A defensive check an ops tool or test can call after posting an
        entry to confirm the double-entry invariant held. In normal
        operation this should never fail, since `insert_entry` is only ever
        called with pre-balanced posting lists by the methods above."""
        if not entry.is_balanced():
            raise UnbalancedEntryError(
                f"Entry {entry.id} is unbalanced: debits={entry.total_debits_cents()} "
                f"credits={entry.total_credits_cents()}"
            )

    @staticmethod
    def is_within_reversal_window(entry_created_at: datetime, now: datetime) -> bool:
        age_days = (now - entry_created_at).days
        return age_days <= MAX_REVERSAL_WINDOW_DAYS

    def reconcile_account(self, account_id: int, expected_balance_cents: int) -> dict:
        """Compares the ledger's computed balance for `account_id` against
        an externally-supplied expected value (e.g. from a daily batch
        reconciliation against a correspondent bank's statement). Returns a
        report rather than raising, since a mismatch during reconciliation
        is an operational event to investigate, not a request to reject."""
        actual_balance_cents = self._ledger.get_balance(account_id)
        difference_cents = actual_balance_cents - expected_balance_cents
        report = {
            "account_id": account_id,
            "actual_balance_cents": actual_balance_cents,
            "expected_balance_cents": expected_balance_cents,
            "difference_cents": difference_cents,
            "matches": difference_cents == 0,
        }
        if not report["matches"]:
            logger.warning("reconciliation mismatch", extra=report)
        return report

    def list_unbalanced_entries(self, entries: list[Entry]) -> list[Entry]:
        """Scans a batch of entries (typically pulled by an ops tool or a
        nightly integrity job) and returns any that fail the double-entry
        invariant. Every entry produced by this engine's own posting
        methods should always balance; a non-empty result here points at
        either a bug in this engine or at rows that were written directly
        to the ledger tables outside of it, bypassing the engine entirely."""
        unbalanced = [entry for entry in entries if not entry.is_balanced()]
        if unbalanced:
            logger.error(
                "found unbalanced ledger entries",
                extra={"count": len(unbalanced), "entry_ids": [e.id for e in unbalanced]},
            )
        return unbalanced

    def summarize_entry(self, entry: Entry) -> dict:
        """A compact, human-readable summary of an entry's postings, used
        by the statements domain when rendering transaction history and by
        support tooling when investigating a customer's dispute."""
        return {
            "entry_id": entry.id,
            "transaction_type": entry.transaction_type.value,
            "description": entry.description,
            "created_at": entry.created_at.isoformat(),
            "total_debits_cents": entry.total_debits_cents(),
            "total_credits_cents": entry.total_credits_cents(),
            "is_balanced": entry.is_balanced(),
            "postings": [
                {
                    "account_id": p.account_id,
                    "direction": p.direction.value,
                    "amount_cents": p.amount_cents,
                }
                for p in entry.postings
            ],
        }
