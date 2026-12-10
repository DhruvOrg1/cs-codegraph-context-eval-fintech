from datetime import datetime

from neobank.compliance.aml_monitoring import (
    AccountActivitySummary,
    AmlMonitor,
    check_aggregate_activity,
    check_same_day_aggregation,
    requires_ctr_filing,
)


def test_requires_ctr_filing_above_threshold():
    assert requires_ctr_filing(10_000_00) is True


def test_does_not_require_ctr_filing_below_threshold():
    assert requires_ctr_filing(9_999_99) is False


def test_same_day_aggregation_flags_structuring_pattern():
    flag = check_same_day_aggregation(1, [4_000_00, 4_000_00, 3_000_00])
    assert flag is not None
    assert flag.flag_type == "same_day_aggregation"


def test_same_day_aggregation_does_not_flag_below_total():
    flag = check_same_day_aggregation(1, [1_000_00, 2_000_00])
    assert flag is None


def test_aggregate_activity_flags_high_volume():
    summary = AccountActivitySummary(
        account_id=1, period_start=datetime(2026, 1, 1), period_end=datetime(2026, 1, 31),
        total_cash_equivalent_cents=60_000_00, total_transaction_count=40,
    )
    flag = check_aggregate_activity(summary)
    assert flag is not None


def test_monitor_evaluate_transaction_combines_both_checks():
    monitor = AmlMonitor()
    flags = monitor.evaluate_transaction(
        account_id=1, amount_cents=15_000_00, same_day_amounts_cents=[15_000_00]
    )
    assert any(f.flag_type == "ctr_required" for f in flags)
