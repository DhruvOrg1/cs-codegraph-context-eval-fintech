from datetime import date

import pytest

from neobank.payments.scheduled_transfers import (
    RecurrenceFrequency,
    ScheduledTransfer,
    ScheduledTransferStatus,
    advance_or_complete,
    collect_due_transfers,
    next_run_date_after,
    validate_schedule_date,
)


def test_validate_schedule_date_rejects_past_date():
    with pytest.raises(ValueError):
        validate_schedule_date(date(2020, 1, 1), today=date(2026, 1, 1))


def test_validate_schedule_date_accepts_today():
    validate_schedule_date(date(2026, 1, 1), today=date(2026, 1, 1))


def test_next_run_date_one_time_is_none():
    assert next_run_date_after(date(2026, 1, 1), RecurrenceFrequency.ONE_TIME) is None


def test_next_run_date_weekly():
    assert next_run_date_after(date(2026, 1, 1), RecurrenceFrequency.WEEKLY) == date(2026, 1, 8)


def test_next_run_date_monthly_handles_month_end():
    assert next_run_date_after(date(2026, 1, 31), RecurrenceFrequency.MONTHLY) == date(2026, 2, 28)


def test_collect_due_transfers_only_returns_due_ones():
    due = ScheduledTransfer(
        id=1, from_account_id=1, to_account_id=2, amount_cents=1000,
        frequency=RecurrenceFrequency.ONE_TIME, next_run_date=date(2026, 1, 1),
    )
    not_due = ScheduledTransfer(
        id=2, from_account_id=1, to_account_id=2, amount_cents=1000,
        frequency=RecurrenceFrequency.ONE_TIME, next_run_date=date(2026, 2, 1),
    )
    result = collect_due_transfers([due, not_due], as_of=date(2026, 1, 1))
    assert result == [due]


def test_advance_or_complete_marks_one_time_as_executed():
    transfer = ScheduledTransfer(
        id=1, from_account_id=1, to_account_id=2, amount_cents=1000,
        frequency=RecurrenceFrequency.ONE_TIME, next_run_date=date(2026, 1, 1),
    )
    advance_or_complete(transfer, executed_on=date(2026, 1, 1))
    assert transfer.status == ScheduledTransferStatus.EXECUTED
    assert transfer.run_count == 1


def test_advance_or_complete_advances_recurring_transfer():
    transfer = ScheduledTransfer(
        id=1, from_account_id=1, to_account_id=2, amount_cents=1000,
        frequency=RecurrenceFrequency.WEEKLY, next_run_date=date(2026, 1, 1),
    )
    advance_or_complete(transfer, executed_on=date(2026, 1, 1))
    assert transfer.status == ScheduledTransferStatus.SCHEDULED
    assert transfer.next_run_date == date(2026, 1, 8)
