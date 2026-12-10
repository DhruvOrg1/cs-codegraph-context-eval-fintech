"""Scheduled and recurring transfer logic: lets a customer set up a
transfer to run on a future date, optionally repeating on a fixed
cadence, rather than only ever transferring immediately.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum

logger = logging.getLogger("neobank.payments.scheduled_transfers")

MAX_SCHEDULE_HORIZON_DAYS = 365


class RecurrenceFrequency(str, Enum):
    ONE_TIME = "one_time"
    WEEKLY = "weekly"
    BIWEEKLY = "biweekly"
    MONTHLY = "monthly"


class ScheduledTransferStatus(str, Enum):
    SCHEDULED = "scheduled"
    EXECUTED = "executed"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass
class ScheduledTransfer:
    id: int
    from_account_id: int
    to_account_id: int
    amount_cents: int
    frequency: RecurrenceFrequency
    next_run_date: date
    end_date: date | None = None
    status: ScheduledTransferStatus = ScheduledTransferStatus.SCHEDULED
    run_count: int = 0

    def is_recurring(self) -> bool:
        return self.frequency != RecurrenceFrequency.ONE_TIME

    def is_due(self, as_of: date) -> bool:
        return self.status == ScheduledTransferStatus.SCHEDULED and self.next_run_date <= as_of

    def has_ended(self, as_of: date) -> bool:
        return self.end_date is not None and as_of > self.end_date


def validate_schedule_date(scheduled_for: date, today: date) -> None:
    if scheduled_for < today:
        raise ValueError(f"Cannot schedule a transfer for {scheduled_for}, which is in the past")
    if (scheduled_for - today).days > MAX_SCHEDULE_HORIZON_DAYS:
        raise ValueError(
            f"Cannot schedule a transfer more than {MAX_SCHEDULE_HORIZON_DAYS} days in advance"
        )


def next_run_date_after(current_run_date: date, frequency: RecurrenceFrequency) -> date | None:
    """Computes the next occurrence after a recurring transfer runs. Returns
    None for a one-time transfer, since there is no next occurrence."""
    if frequency == RecurrenceFrequency.ONE_TIME:
        return None
    if frequency == RecurrenceFrequency.WEEKLY:
        return current_run_date + timedelta(days=7)
    if frequency == RecurrenceFrequency.BIWEEKLY:
        return current_run_date + timedelta(days=14)
    if frequency == RecurrenceFrequency.MONTHLY:
        return _add_one_month(current_run_date)
    raise ValueError(f"Unknown recurrence frequency: {frequency}")


def _add_one_month(d: date) -> date:
    if d.month == 12:
        return d.replace(year=d.year + 1, month=1)
    # Clamp the day to avoid e.g. "February 30th" when the source date is
    # the 29th-31st of a longer month.
    next_month = d.month + 1
    year = d.year
    day = d.day
    while True:
        try:
            return d.replace(year=year, month=next_month, day=day)
        except ValueError:
            day -= 1


def collect_due_transfers(
    schedules: list[ScheduledTransfer], as_of: date
) -> list[ScheduledTransfer]:
    """Returns every scheduled transfer that should run today, excluding
    any that have already passed their end date (which should have been
    cancelled already, but this is a defensive second check)."""
    return [s for s in schedules if s.is_due(as_of) and not s.has_ended(as_of)]


def advance_or_complete(transfer: ScheduledTransfer, executed_on: date) -> None:
    """Mutates a scheduled transfer after it successfully runs: either
    advances it to its next occurrence, or marks it executed if it was a
    one-time transfer or has reached its end date."""
    transfer.run_count += 1
    next_date = next_run_date_after(executed_on, transfer.frequency)
    if next_date is None or (transfer.end_date is not None and next_date > transfer.end_date):
        transfer.status = ScheduledTransferStatus.EXECUTED
    else:
        transfer.next_run_date = next_date
