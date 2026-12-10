"""Orchestrates placing a transfer: validate the accounts, optionally screen
for fraud, post it to the ledger, and track its state.
"""
from __future__ import annotations

import logging

from neobank.accounts.service import AccountNotActiveError, AccountService
from neobank.ledger.posting_engine import InsufficientFundsError
from neobank.ledger.service import LedgerService
from neobank.notifications.service import NotificationService
from neobank.payments.models import Transfer, TransferType
from neobank.payments.repository import TransferRepository
from neobank.payments.scheduled_transfers import (
    RecurrenceFrequency,
    ScheduledTransfer,
    advance_or_complete,
    collect_due_transfers,
    validate_schedule_date,
)
from neobank.utils.validators import is_valid_routing_number, require_positive_cents

logger = logging.getLogger("neobank.payments.service")


class TransferRejectedError(Exception):
    pass


class ScheduledTransferRegistry:
    """Tracks every scheduled/recurring transfer a customer has set up.
    In-memory only in this reference implementation, the same way the
    overdraft plan registry and rewards ledger are."""

    def __init__(self) -> None:
        self._schedules: dict[int, ScheduledTransfer] = {}
        self._next_id = 1

    def add(
        self, from_account_id: int, to_account_id: int, amount_cents: int,
        frequency: RecurrenceFrequency, next_run_date, end_date=None,
    ) -> ScheduledTransfer:
        schedule = ScheduledTransfer(
            id=self._next_id, from_account_id=from_account_id, to_account_id=to_account_id,
            amount_cents=amount_cents, frequency=frequency, next_run_date=next_run_date,
            end_date=end_date,
        )
        self._schedules[schedule.id] = schedule
        self._next_id += 1
        return schedule

    def all_schedules(self) -> list[ScheduledTransfer]:
        return list(self._schedules.values())


class TransferService:
    def __init__(
        self,
        repository: TransferRepository,
        accounts: AccountService,
        ledger: LedgerService,
        notifications: NotificationService,
        fraud_service=None,
        scheduled_transfers: ScheduledTransferRegistry | None = None,
    ) -> None:
        self._repository = repository
        self._accounts = accounts
        self._ledger = ledger
        self._notifications = notifications
        # Injected late (after the fraud domain is wired) to avoid a
        # circular import between payments and fraud; may be None in tests
        # that don't exercise fraud screening.
        self._fraud_service = fraud_service
        self._scheduled_transfers = scheduled_transfers or ScheduledTransferRegistry()

    def set_fraud_service(self, fraud_service) -> None:
        self._fraud_service = fraud_service

    def schedule_transfer(
        self, from_account_id: int, to_account_id: int, amount_cents: int,
        frequency: RecurrenceFrequency, scheduled_for, today,
    ) -> ScheduledTransfer:
        require_positive_cents(amount_cents, "amount_cents")
        validate_schedule_date(scheduled_for, today)
        return self._scheduled_transfers.add(
            from_account_id=from_account_id, to_account_id=to_account_id,
            amount_cents=amount_cents, frequency=frequency, next_run_date=scheduled_for,
        )

    def run_due_scheduled_transfers(self, as_of) -> list[Transfer]:
        """Called by a daily worker: finds every scheduled transfer due to
        run today and executes each one."""
        due = collect_due_transfers(self._scheduled_transfers.all_schedules(), as_of)
        results = []
        for schedule in due:
            transfer = self.execute_scheduled_transfer(schedule, as_of)
            if transfer is not None:
                results.append(transfer)
        return results

    def initiate_internal_transfer(
        self, from_account_id: int, to_account_id: int, amount_cents: int, idempotency_key: str
    ) -> Transfer:
        require_positive_cents(amount_cents, "amount_cents")
        existing = self._repository.get_by_idempotency_key(idempotency_key)
        if existing is not None:
            return existing

        self._accounts.require_active_account(from_account_id)
        self._accounts.require_active_account(to_account_id)

        if self._fraud_service is not None:
            decision = self._fraud_service.evaluate_transfer(
                from_account_id=from_account_id, to_account_id=to_account_id,
                amount_cents=amount_cents,
            )
            if decision.is_blocked():
                raise TransferRejectedError(f"Transfer blocked by fraud screening: {decision.reason}")

        transfer = self._repository.insert_transfer(
            transfer_type=TransferType.INTERNAL, from_account_id=from_account_id,
            to_account_id=to_account_id, external_routing_number=None,
            amount_cents=amount_cents, idempotency_key=idempotency_key,
        )
        try:
            entry = self._ledger.postings.post_transfer(
                from_account_id=from_account_id, to_account_id=to_account_id,
                amount_cents=amount_cents, idempotency_key=f"transfer_{transfer.id}",
                channel="internal",
                description=f"Internal transfer {transfer.id}",
            )
        except InsufficientFundsError as exc:
            self._repository.mark_failed(transfer.id)
            raise TransferRejectedError(str(exc)) from exc

        self._repository.mark_settled(transfer.id, entry.id)
        self._notifications.send_transfer_confirmation(to_account_id, amount_cents)
        logger.info(
            "internal transfer settled",
            extra={"transfer_id": transfer.id, "from_account_id": from_account_id,
                   "to_account_id": to_account_id, "amount_cents": amount_cents},
        )
        return transfer

    def initiate_external_transfer(
        self, from_account_id: int, routing_number: str, amount_cents: int, idempotency_key: str
    ) -> Transfer:
        require_positive_cents(amount_cents, "amount_cents")
        if not is_valid_routing_number(routing_number):
            raise ValueError(f"Invalid routing number: {routing_number}")
        existing = self._repository.get_by_idempotency_key(idempotency_key)
        if existing is not None:
            return existing

        self._accounts.require_active_account(from_account_id)

        if self._fraud_service is not None:
            decision = self._fraud_service.evaluate_transfer(
                from_account_id=from_account_id, to_account_id=None, amount_cents=amount_cents,
                is_external=True,
            )
            if decision.is_blocked():
                raise TransferRejectedError(f"Transfer blocked by fraud screening: {decision.reason}")

        transfer = self._repository.insert_transfer(
            transfer_type=TransferType.EXTERNAL_ACH, from_account_id=from_account_id,
            to_account_id=None, external_routing_number=routing_number,
            amount_cents=amount_cents, idempotency_key=idempotency_key,
        )
        try:
            entry = self._ledger.postings.post_withdrawal(
                account_id=from_account_id, amount_cents=amount_cents,
                idempotency_key=f"transfer_{transfer.id}",
                description=f"External transfer {transfer.id} to {routing_number}",
            )
        except InsufficientFundsError as exc:
            self._repository.mark_failed(transfer.id)
            raise TransferRejectedError(str(exc)) from exc

        self._repository.mark_settled(transfer.id, entry.id)
        logger.info(
            "external transfer settled",
            extra={"transfer_id": transfer.id, "from_account_id": from_account_id,
                   "amount_cents": amount_cents},
        )
        return transfer

    def reverse_transfer(self, transfer_id: int, idempotency_key: str) -> None:
        transfer = self._repository.get_by_id(transfer_id)
        if transfer is None:
            raise ValueError(f"Unknown transfer {transfer_id}")
        if not transfer.can_be_reversed():
            raise ValueError(f"Transfer {transfer_id} cannot be reversed from status {transfer.status.value}")
        if transfer.ledger_entry_id is None:
            raise ValueError(f"Transfer {transfer_id} has no ledger entry to reverse")

        self._ledger.postings.post_reversal(transfer.ledger_entry_id, idempotency_key)
        self._repository.mark_reversed(transfer_id)
        logger.info("transfer reversed", extra={"transfer_id": transfer_id})

    def get_transfer(self, transfer_id: int) -> Transfer | None:
        return self._repository.get_by_id(transfer_id)

    def execute_scheduled_transfer(self, scheduled: ScheduledTransfer, run_date) -> Transfer | None:
        """Runs one due scheduled/recurring transfer (see
        `payments.scheduled_transfers`): posts the money movement the same
        way an ad-hoc internal transfer would, then advances the schedule
        to its next occurrence (or marks it executed if it was one-time or
        has run its course). Returns None, without advancing the schedule,
        if the transfer is rejected by fraud screening or insufficient
        funds -- the worker driving this method is expected to retry on
        the next run."""
        idempotency_key = f"scheduled_transfer_{scheduled.id}_{run_date.isoformat()}"
        existing = self._repository.get_by_idempotency_key(idempotency_key)
        if existing is None:
            self._accounts.require_active_account(scheduled.from_account_id)
            self._accounts.require_active_account(scheduled.to_account_id)

            if self._fraud_service is not None:
                decision = self._fraud_service.evaluate_transfer(
                    from_account_id=scheduled.from_account_id,
                    to_account_id=scheduled.to_account_id,
                    amount_cents=scheduled.amount_cents,
                )
                if decision.is_blocked():
                    logger.warning(
                        "scheduled transfer blocked by fraud screening",
                        extra={"scheduled_transfer_id": scheduled.id, "reason": decision.reason},
                    )
                    return None

            transfer = self._repository.insert_transfer(
                transfer_type=TransferType.INTERNAL, from_account_id=scheduled.from_account_id,
                to_account_id=scheduled.to_account_id, external_routing_number=None,
                amount_cents=scheduled.amount_cents, idempotency_key=idempotency_key,
            )
            try:
                entry = self._ledger.postings.post_transfer(
                    from_account_id=scheduled.from_account_id, to_account_id=scheduled.to_account_id,
                    amount_cents=scheduled.amount_cents, idempotency_key=f"transfer_{transfer.id}",
                    channel="scheduled",
                    description=f"Scheduled transfer {scheduled.id}",
                )
            except InsufficientFundsError:
                self._repository.mark_failed(transfer.id)
                logger.warning(
                    "scheduled transfer failed: insufficient funds",
                    extra={"scheduled_transfer_id": scheduled.id},
                )
                return None

            self._repository.mark_settled(transfer.id, entry.id)
            self._notifications.send_transfer_confirmation(scheduled.to_account_id, scheduled.amount_cents)
        else:
            transfer = existing

        advance_or_complete(scheduled, run_date)
        logger.info(
            "scheduled transfer executed",
            extra={"scheduled_transfer_id": scheduled.id, "transfer_id": transfer.id},
        )
        return transfer
