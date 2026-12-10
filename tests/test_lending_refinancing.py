from neobank.lending.refinancing import evaluate_refinance_eligibility
from neobank.lending.underwriting import monthly_payment_cents


def test_eligible_when_all_conditions_met():
    offer = evaluate_refinance_eligibility(
        months_since_origination=12, remaining_term_months=24,
        outstanding_principal_cents=1_000_000, current_annual_rate_bps=1500,
        current_monthly_payment_cents=monthly_payment_cents(1_000_000, 1500, 24),
        offered_annual_rate_bps=900,
    )
    assert offer.eligible is True
    assert offer.monthly_savings_cents > 0


def test_ineligible_when_loan_too_new():
    offer = evaluate_refinance_eligibility(
        months_since_origination=2, remaining_term_months=24,
        outstanding_principal_cents=1_000_000, current_annual_rate_bps=1500,
        current_monthly_payment_cents=50_000, offered_annual_rate_bps=900,
    )
    assert offer.eligible is False
    assert any("months old" in r for r in offer.reasons)


def test_ineligible_when_rate_improvement_too_small():
    offer = evaluate_refinance_eligibility(
        months_since_origination=12, remaining_term_months=24,
        outstanding_principal_cents=1_000_000, current_annual_rate_bps=950,
        current_monthly_payment_cents=50_000, offered_annual_rate_bps=920,
    )
    assert offer.eligible is False
    assert any("bps" in r for r in offer.reasons)
