from neobank.accounts.overdraft import (
    OVERDRAFT_TRANSFER_FEE_CENTS,
    OverdraftPlan,
    calculate_shortfall,
    decide_overdraft_coverage,
)


def test_no_shortfall_when_balance_covers_debit():
    assert calculate_shortfall(checking_balance_cents=1000, debit_amount_cents=500) == 0


def test_shortfall_is_the_gap_between_balance_and_debit():
    assert calculate_shortfall(checking_balance_cents=100, debit_amount_cents=500) == 400


def test_no_coverage_needed_when_no_shortfall():
    decision = decide_overdraft_coverage(
        plan=None, checking_balance_cents=1000, debit_amount_cents=500,
        savings_balance_cents=0, overdraft_transfers_used_today=0,
    )
    assert decision.should_cover is False
    assert decision.shortfall_cents == 0


def test_no_plan_means_no_coverage_even_with_shortfall():
    decision = decide_overdraft_coverage(
        plan=None, checking_balance_cents=0, debit_amount_cents=500,
        savings_balance_cents=10_000, overdraft_transfers_used_today=0,
    )
    assert decision.should_cover is False
    assert decision.shortfall_cents == 500


def test_plan_covers_shortfall_with_fee():
    plan = OverdraftPlan(checking_account_id=1, linked_savings_account_id=2)
    decision = decide_overdraft_coverage(
        plan=plan, checking_balance_cents=0, debit_amount_cents=500,
        savings_balance_cents=10_000, overdraft_transfers_used_today=0,
    )
    assert decision.should_cover is True
    assert decision.transfer_amount_cents == 500 + OVERDRAFT_TRANSFER_FEE_CENTS
    assert decision.fee_cents == OVERDRAFT_TRANSFER_FEE_CENTS


def test_plan_does_not_cover_when_savings_insufficient():
    plan = OverdraftPlan(checking_account_id=1, linked_savings_account_id=2)
    decision = decide_overdraft_coverage(
        plan=plan, checking_balance_cents=0, debit_amount_cents=500,
        savings_balance_cents=100, overdraft_transfers_used_today=0,
    )
    assert decision.should_cover is False


def test_plan_does_not_cover_after_daily_limit_reached():
    plan = OverdraftPlan(checking_account_id=1, linked_savings_account_id=2)
    decision = decide_overdraft_coverage(
        plan=plan, checking_balance_cents=0, debit_amount_cents=500,
        savings_balance_cents=10_000, overdraft_transfers_used_today=3,
    )
    assert decision.should_cover is False
    assert "limit" in decision.reason.lower()


def test_disabled_plan_does_not_cover():
    plan = OverdraftPlan(checking_account_id=1, linked_savings_account_id=2, enabled=False)
    decision = decide_overdraft_coverage(
        plan=plan, checking_balance_cents=0, debit_amount_cents=500,
        savings_balance_cents=10_000, overdraft_transfers_used_today=0,
    )
    assert decision.should_cover is False
