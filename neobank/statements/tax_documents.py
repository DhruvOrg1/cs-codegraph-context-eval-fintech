"""Annual tax document generation (a 1099-INT equivalent): summarizes the
interest a customer earned across the calendar year on their savings
accounts, for accounts that earned enough to require reporting.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

logger = logging.getLogger("neobank.statements.tax_documents")

INTEREST_REPORTING_THRESHOLD_CENTS = 1_000  # $10.00 -- below this, no form is issued


@dataclass
class InterestTaxSummary:
    account_id: int
    customer_id: int
    tax_year: int
    total_interest_earned_cents: int
    requires_reporting: bool = field(init=False)

    def __post_init__(self) -> None:
        self.requires_reporting = self.total_interest_earned_cents >= INTEREST_REPORTING_THRESHOLD_CENTS


def summarize_interest_for_year(
    account_id: int, customer_id: int, tax_year: int, interest_postings_cents: list[int]
) -> InterestTaxSummary:
    total = sum(interest_postings_cents)
    summary = InterestTaxSummary(
        account_id=account_id, customer_id=customer_id, tax_year=tax_year,
        total_interest_earned_cents=total,
    )
    if summary.requires_reporting:
        logger.info(
            "interest tax summary requires reporting",
            extra={"account_id": account_id, "tax_year": tax_year, "total_cents": total},
        )
    return summary


def filing_deadline_for_year(tax_year: int) -> date:
    """Tax documents for a given year must be issued by January 31st of
    the following year, matching the real-world 1099-INT filing deadline
    this reference implementation is modeled on."""
    return date(tax_year + 1, 1, 31)
