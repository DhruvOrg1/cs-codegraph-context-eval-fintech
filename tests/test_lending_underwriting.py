from neobank.lending.models import LoanApplication
from neobank.lending.underwriting import (
    UnderwritingEngine,
    allocate_payment,
    calculate_early_payoff_amount,
    calculate_late_fee,
    credit_tier_for_score,
    debt_to_income_ratio,
    generate_amortization_schedule,
    interest_rate_for_tier,
    monthly_payment_cents,
)


def test_monthly_payment_amortizes_fully():
    schedule = generate_amortization_schedule(principal_cents=1_200_000, annual_rate_bps=1000, term_months=24)
    assert len(schedule) == 24
    assert schedule[-1].remaining_balance_cents == 0


def test_monthly_payment_is_consistent_across_months():
    schedule = generate_amortization_schedule(principal_cents=1_200_000, annual_rate_bps=1000, term_months=24)
    payments = {entry.payment_cents for entry in schedule[:-1]}
    assert len(payments) == 1  # every payment but the last is identical


def test_interest_portion_decreases_over_time():
    schedule = generate_amortization_schedule(principal_cents=1_200_000, annual_rate_bps=1000, term_months=24)
    assert schedule[0].interest_cents > schedule[-1].interest_cents


def test_zero_rate_divides_principal_evenly():
    payment = monthly_payment_cents(principal_cents=1200, annual_rate_bps=0, term_months=12)
    assert payment == 100


def test_credit_tier_boundaries():
    assert credit_tier_for_score(750).value == "excellent"
    assert credit_tier_for_score(700).value == "good"
    assert credit_tier_for_score(600).value == "fair"
    assert credit_tier_for_score(500).value == "poor"


def test_better_tier_gets_lower_rate():
    assert interest_rate_for_tier(credit_tier_for_score(750)) < interest_rate_for_tier(credit_tier_for_score(500))


def test_debt_to_income_ratio_basic():
    # $1000/month debt against $60,000/year income = $5000/month income -> 20%
    ratio = debt_to_income_ratio(monthly_debt_cents=100_000, annual_income_cents=6_000_000)
    assert abs(ratio - 0.20) < 0.001


def test_debt_to_income_zero_income_is_infinite():
    assert debt_to_income_ratio(monthly_debt_cents=100, annual_income_cents=0) == float("inf")


def test_application_approved_for_strong_applicant():
    application = LoanApplication(
        customer_id=1, requested_amount_cents=1_000_000, term_months=36,
        annual_income_cents=8_000_000, existing_monthly_debt_cents=50_000, credit_score=760,
    )
    decision = UnderwritingEngine().evaluate_application(application)
    assert decision.approved is True
    assert decision.annual_rate_bps == interest_rate_for_tier(credit_tier_for_score(760))


def test_application_declined_for_low_credit_score():
    application = LoanApplication(
        customer_id=1, requested_amount_cents=1_000_000, term_months=36,
        annual_income_cents=8_000_000, existing_monthly_debt_cents=50_000, credit_score=400,
    )
    decision = UnderwritingEngine().evaluate_application(application)
    assert decision.approved is False
    assert any("credit score" in reason.lower() for reason in decision.decline_reasons)


def test_application_declined_for_excessive_debt_to_income():
    application = LoanApplication(
        customer_id=1, requested_amount_cents=500_000, term_months=12,
        annual_income_cents=1_200_000, existing_monthly_debt_cents=95_000, credit_score=760,
    )
    decision = UnderwritingEngine().evaluate_application(application)
    assert decision.approved is False


def test_application_declined_for_disallowed_term():
    application = LoanApplication(
        customer_id=1, requested_amount_cents=500_000, term_months=7,
        annual_income_cents=6_000_000, existing_monthly_debt_cents=0, credit_score=760,
    )
    decision = UnderwritingEngine().evaluate_application(application)
    assert decision.approved is False


def test_late_fee_waived_within_grace_period():
    assert calculate_late_fee(days_late=5) == 0


def test_late_fee_charged_after_grace_period():
    assert calculate_late_fee(days_late=15) > 0


def test_allocate_payment_waterfall_fee_then_interest_then_principal():
    allocation = allocate_payment(payment_cents=1000, scheduled_interest_cents=300, outstanding_late_fee_cents=100)
    assert allocation.fee_cents == 100
    assert allocation.interest_cents == 300
    assert allocation.principal_cents == 600
    assert allocation.total_cents() == 1000


def test_allocate_payment_insufficient_for_full_waterfall():
    allocation = allocate_payment(payment_cents=150, scheduled_interest_cents=300, outstanding_late_fee_cents=100)
    assert allocation.fee_cents == 100
    assert allocation.interest_cents == 50
    assert allocation.principal_cents == 0


def test_early_payoff_amount_at_start_of_loan():
    schedule = generate_amortization_schedule(principal_cents=120_000, annual_rate_bps=1000, term_months=12)
    payoff = calculate_early_payoff_amount(schedule, as_of_month=1)
    assert payoff == 120_000
