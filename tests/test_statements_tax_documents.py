from datetime import date

from neobank.statements.tax_documents import (
    INTEREST_REPORTING_THRESHOLD_CENTS,
    filing_deadline_for_year,
    summarize_interest_for_year,
)


def test_below_threshold_does_not_require_reporting():
    summary = summarize_interest_for_year(
        account_id=1, customer_id=1, tax_year=2026, interest_postings_cents=[200, 300]
    )
    assert summary.total_interest_earned_cents == 500
    assert summary.requires_reporting is False


def test_above_threshold_requires_reporting():
    summary = summarize_interest_for_year(
        account_id=1, customer_id=1, tax_year=2026,
        interest_postings_cents=[600, 600],
    )
    assert summary.total_interest_earned_cents == 1200
    assert summary.requires_reporting is True


def test_exactly_at_threshold_requires_reporting():
    summary = summarize_interest_for_year(
        account_id=1, customer_id=1, tax_year=2026,
        interest_postings_cents=[INTEREST_REPORTING_THRESHOLD_CENTS],
    )
    assert summary.requires_reporting is True


def test_filing_deadline_is_january_31_of_next_year():
    assert filing_deadline_for_year(2026) == date(2027, 1, 31)
