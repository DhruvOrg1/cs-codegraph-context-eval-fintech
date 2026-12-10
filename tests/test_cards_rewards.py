from neobank.cards.rewards import RewardsLedger, calculate_cashback, cashback_rate_for_category


def test_known_category_gets_higher_rate():
    assert cashback_rate_for_category("groceries") > cashback_rate_for_category("other")


def test_unknown_category_gets_default_rate():
    earning = calculate_cashback(final_amount_cents=10_000, category="unknown_category")
    assert earning.rate_bps == 100  # default 1%
    assert earning.earned_cents == 100


def test_groceries_earns_three_percent():
    earning = calculate_cashback(final_amount_cents=10_000, category="groceries")
    assert earning.earned_cents == 300


def test_rewards_ledger_accrues_across_multiple_transactions():
    ledger = RewardsLedger()
    ledger.accrue(1, calculate_cashback(10_000, "groceries"))
    ledger.accrue(1, calculate_cashback(5_000, "other"))
    assert ledger.accrued_balance(1) == 300 + 50


def test_rewards_ledger_tracks_accounts_independently():
    ledger = RewardsLedger()
    ledger.accrue(1, calculate_cashback(10_000, "groceries"))
    assert ledger.accrued_balance(2) == 0


def test_not_eligible_for_payout_below_minimum():
    ledger = RewardsLedger()
    ledger.accrue(1, calculate_cashback(100, "other"))  # 1 cent earned
    assert ledger.is_eligible_for_payout(1) is False


def test_eligible_for_payout_above_minimum():
    ledger = RewardsLedger()
    ledger.accrue(1, calculate_cashback(20_000, "groceries"))  # 600 cents earned
    assert ledger.is_eligible_for_payout(1) is True


def test_clear_after_payout_resets_balance():
    ledger = RewardsLedger()
    ledger.accrue(1, calculate_cashback(20_000, "groceries"))
    payout = ledger.clear_after_payout(1)
    assert payout == 600
    assert ledger.accrued_balance(1) == 0
