"""Loan refinancing eligibility and savings calculation: decides whether an
existing loan qualifies to be refinanced into a new loan at today's rates,
and quantifies how much the customer would save if they do.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from neobank.lending.underwriting import monthly_payment_cents

logger = logging.getLogger("neobank.lending.refinancing")

MIN_MONTHS_SINCE_ORIGINATION = 6
MIN_RATE_IMPROVEMENT_BPS = 50  # must save at least 0.50% APR to be worth refinancing
MIN_REMAINING_TERM_MONTHS = 6


@dataclass(frozen=True)
class RefinanceOffer:
    eligible: bool
    reasons: list[str]
    new_annual_rate_bps: int
    new_monthly_payment_cents: int
    monthly_savings_cents: int
    total_savings_over_remaining_term_cents: int


def evaluate_refinance_eligibility(
    months_since_origination: int,
    remaining_term_months: int,
    outstanding_principal_cents: int,
    current_annual_rate_bps: int,
    current_monthly_payment_cents: int,
    offered_annual_rate_bps: int,
) -> RefinanceOffer:
    reasons: list[str] = []

    if months_since_origination < MIN_MONTHS_SINCE_ORIGINATION:
        reasons.append(
            f"Loan must be at least {MIN_MONTHS_SINCE_ORIGINATION} months old "
            f"({months_since_origination} so far)"
        )

    if remaining_term_months < MIN_REMAINING_TERM_MONTHS:
        reasons.append(
            f"Remaining term of {remaining_term_months} months is too short to refinance"
        )

    rate_improvement_bps = current_annual_rate_bps - offered_annual_rate_bps
    if rate_improvement_bps < MIN_RATE_IMPROVEMENT_BPS:
        reasons.append(
            f"Offered rate only improves by {rate_improvement_bps} bps, "
            f"minimum is {MIN_RATE_IMPROVEMENT_BPS} bps"
        )

    new_payment = monthly_payment_cents(
        outstanding_principal_cents, offered_annual_rate_bps, remaining_term_months
    ) if remaining_term_months > 0 else 0
    monthly_savings = current_monthly_payment_cents - new_payment
    total_savings = monthly_savings * remaining_term_months

    eligible = not reasons
    if eligible:
        logger.info(
            "refinance offer eligible",
            extra={"monthly_savings_cents": monthly_savings, "total_savings_cents": total_savings},
        )
    return RefinanceOffer(
        eligible=eligible, reasons=reasons, new_annual_rate_bps=offered_annual_rate_bps,
        new_monthly_payment_cents=new_payment, monthly_savings_cents=monthly_savings,
        total_savings_over_remaining_term_cents=total_savings,
    )
