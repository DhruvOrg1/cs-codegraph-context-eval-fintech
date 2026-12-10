"""Loan underwriting and amortization engine.

This module contains every piece of math and decisioning logic the lending
domain needs: the amortization formula used to generate a repayment
schedule, the credit-decision rules that decide whether and on what terms a
loan application is approved, and the payment-allocation waterfall used
when a repayment is applied against an outstanding loan.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum

from neobank.lending.models import AmortizationScheduleEntry, LoanApplication

logger = logging.getLogger("neobank.lending.underwriting")

# ----------------------------------------------------------------------
# Rate and tier tables. Rates are in basis points (1/100th of a percent):
# 1250 bps == 12.50% APR.
# ----------------------------------------------------------------------

MIN_LOAN_AMOUNT_CENTS = 100_000  # $1,000
MAX_LOAN_TO_ANNUAL_INCOME_RATIO = 0.5
MAX_DEBT_TO_INCOME_RATIO = 0.43
MIN_CREDIT_SCORE = 580
ALLOWED_TERM_MONTHS = {12, 24, 36, 48, 60}
LATE_FEE_FLAT_CENTS = 2_500
LATE_FEE_GRACE_PERIOD_DAYS = 10


class CreditTier(str, Enum):
    EXCELLENT = "excellent"  # 740+
    GOOD = "good"            # 670-739
    FAIR = "fair"             # 580-669
    POOR = "poor"             # below 580


_TIER_RATES_BPS = {
    CreditTier.EXCELLENT: 650,
    CreditTier.GOOD: 950,
    CreditTier.FAIR: 1450,
    CreditTier.POOR: 2200,
}


@dataclass(frozen=True)
class UnderwritingDecision:
    approved: bool
    approved_amount_cents: int
    annual_rate_bps: int
    decline_reasons: list[str]

    def summary(self) -> str:
        if self.approved:
            return (
                f"Approved for {self.approved_amount_cents} cents at "
                f"{self.annual_rate_bps / 100:.2f}% APR"
            )
        return "Declined: " + "; ".join(self.decline_reasons)


def credit_tier_for_score(credit_score: int) -> CreditTier:
    if credit_score >= 740:
        return CreditTier.EXCELLENT
    if credit_score >= 670:
        return CreditTier.GOOD
    if credit_score >= 580:
        return CreditTier.FAIR
    return CreditTier.POOR


def interest_rate_for_tier(tier: CreditTier) -> int:
    return _TIER_RATES_BPS[tier]


def debt_to_income_ratio(monthly_debt_cents: int, annual_income_cents: int) -> float:
    if annual_income_cents <= 0:
        return float("inf")
    monthly_income_cents = annual_income_cents / 12
    if monthly_income_cents <= 0:
        return float("inf")
    return monthly_debt_cents / monthly_income_cents


def monthly_payment_cents(principal_cents: int, annual_rate_bps: int, term_months: int) -> int:
    """Standard fixed-rate amortization formula:

        M = P * r * (1 + r)^n / ((1 + r)^n - 1)

    where r is the monthly interest rate and n is the term in months. When
    the rate is exactly zero (never happens in production, but useful for
    tests), the payment is simply the principal divided evenly."""
    if term_months <= 0:
        raise ValueError("term_months must be positive")
    monthly_rate = (annual_rate_bps / 10_000) / 12
    if monthly_rate == 0:
        return round(principal_cents / term_months)
    growth = (1 + monthly_rate) ** term_months
    payment = principal_cents * monthly_rate * growth / (growth - 1)
    return round(payment)


def generate_amortization_schedule(
    principal_cents: int, annual_rate_bps: int, term_months: int
) -> list[AmortizationScheduleEntry]:
    """Generates a full month-by-month schedule. The final month's payment
    is adjusted so the remaining balance lands on exactly zero, absorbing
    whatever rounding error accumulated from using a fixed integer payment
    every other month."""
    payment = monthly_payment_cents(principal_cents, annual_rate_bps, term_months)
    monthly_rate = (annual_rate_bps / 10_000) / 12
    schedule: list[AmortizationScheduleEntry] = []
    remaining = principal_cents

    for month in range(1, term_months + 1):
        interest_portion = round(remaining * monthly_rate)
        if month == term_months:
            # Last payment: pay off whatever is left exactly, rather than
            # the fixed `payment` amount, to avoid leaving a residual
            # balance of a few cents due to rounding across the schedule.
            principal_portion = remaining
            this_payment = principal_portion + interest_portion
        else:
            principal_portion = payment - interest_portion
            this_payment = payment
        remaining -= principal_portion
        schedule.append(
            AmortizationScheduleEntry(
                month=month, payment_cents=this_payment, principal_cents=principal_portion,
                interest_cents=interest_portion, remaining_balance_cents=max(remaining, 0),
            )
        )
    return schedule


def calculate_early_payoff_amount(
    schedule: list[AmortizationScheduleEntry], as_of_month: int
) -> int:
    """The amount required to pay off a loan early, as of the start of
    `as_of_month`: the remaining principal balance after the prior month's
    scheduled payment, with no prepayment penalty in this product."""
    if as_of_month <= 1:
        return schedule[0].remaining_balance_cents + schedule[0].principal_cents
    prior_entry = schedule[as_of_month - 2]
    return prior_entry.remaining_balance_cents


def calculate_late_fee(days_late: int) -> int:
    """A flat late fee once a payment is more than the grace period late;
    no fee at all within the grace period."""
    if days_late <= LATE_FEE_GRACE_PERIOD_DAYS:
        return 0
    return LATE_FEE_FLAT_CENTS


@dataclass(frozen=True)
class PaymentAllocation:
    fee_cents: int
    interest_cents: int
    principal_cents: int

    def total_cents(self) -> int:
        return self.fee_cents + self.interest_cents + self.principal_cents


def allocate_payment(
    payment_cents: int, scheduled_interest_cents: int, outstanding_late_fee_cents: int
) -> PaymentAllocation:
    """Allocates an incoming payment using the standard waterfall: fees
    first, then interest, then whatever is left goes to principal. If the
    payment doesn't cover fees and interest in full, principal gets
    nothing this cycle."""
    remaining = payment_cents

    fee_paid = min(remaining, outstanding_late_fee_cents)
    remaining -= fee_paid

    interest_paid = min(remaining, scheduled_interest_cents)
    remaining -= interest_paid

    principal_paid = max(remaining, 0)

    return PaymentAllocation(fee_cents=fee_paid, interest_cents=interest_paid, principal_cents=principal_paid)


class UnderwritingEngine:
    """Runs every credit-decision rule against a loan application and
    produces a single, final decision."""

    def evaluate_application(self, application: LoanApplication) -> UnderwritingDecision:
        decline_reasons: list[str] = []

        if application.requested_amount_cents < MIN_LOAN_AMOUNT_CENTS:
            decline_reasons.append(
                f"Requested amount below minimum of {MIN_LOAN_AMOUNT_CENTS} cents"
            )

        if application.term_months not in ALLOWED_TERM_MONTHS:
            decline_reasons.append(f"Term {application.term_months} months is not offered")

        if application.credit_score < MIN_CREDIT_SCORE:
            decline_reasons.append(f"Credit score {application.credit_score} below minimum {MIN_CREDIT_SCORE}")

        max_amount_for_income = int(application.annual_income_cents * MAX_LOAN_TO_ANNUAL_INCOME_RATIO)
        if application.requested_amount_cents > max_amount_for_income:
            decline_reasons.append(
                f"Requested amount exceeds {MAX_LOAN_TO_ANNUAL_INCOME_RATIO:.0%} of annual income"
            )

        tier = credit_tier_for_score(application.credit_score)
        annual_rate_bps = interest_rate_for_tier(tier)
        projected_payment = 0
        if application.term_months in ALLOWED_TERM_MONTHS:
            projected_payment = monthly_payment_cents(
                application.requested_amount_cents, annual_rate_bps, application.term_months
            )
        projected_monthly_debt = application.existing_monthly_debt_cents + projected_payment
        dti = debt_to_income_ratio(projected_monthly_debt, application.annual_income_cents)
        if dti > MAX_DEBT_TO_INCOME_RATIO:
            decline_reasons.append(
                f"Projected debt-to-income ratio {dti:.0%} exceeds maximum "
                f"{MAX_DEBT_TO_INCOME_RATIO:.0%}"
            )

        if decline_reasons:
            logger.info(
                "loan application declined",
                extra={"customer_id": application.customer_id, "reasons": decline_reasons},
            )
            return UnderwritingDecision(
                approved=False, approved_amount_cents=0, annual_rate_bps=0,
                decline_reasons=decline_reasons,
            )

        logger.info(
            "loan application approved",
            extra={"customer_id": application.customer_id, "tier": tier.value,
                   "annual_rate_bps": annual_rate_bps},
        )
        return UnderwritingDecision(
            approved=True, approved_amount_cents=application.requested_amount_cents,
            annual_rate_bps=annual_rate_bps, decline_reasons=[],
        )
