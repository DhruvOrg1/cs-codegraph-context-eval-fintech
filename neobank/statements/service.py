"""Generates monthly statements from the ledger's own posting history."""
from __future__ import annotations

import logging
from datetime import date, timedelta

from neobank.notifications.service import NotificationService
from neobank.statements.models import Statement, StatementLine
from neobank.statements.repository import StatementRepository
from neobank.statements.tax_documents import InterestTaxSummary, summarize_interest_for_year

logger = logging.getLogger("neobank.statements.service")


class StatementService:
    def __init__(self, repository: StatementRepository, notifications: NotificationService) -> None:
        self._repository = repository
        self._notifications = notifications

    def generate_monthly_statement(self, account_id: int, period_start: date) -> Statement:
        period_end = self._end_of_month(period_start)
        opening_balance = self._repository.get_balance_as_of(
            account_id, period_start - timedelta(days=1)
        )
        posting_rows = self._repository.list_postings_for_period(account_id, period_start, period_end)
        lines = [
            StatementLine(
                posting_id=r["id"], direction=r["direction"], amount_cents=r["amount_cents"],
                description=r["description"], posted_at=r["created_at"],
            )
            for r in posting_rows
        ]
        closing_balance = self._repository.get_balance_as_of(account_id, period_end)

        statement = Statement(
            account_id=account_id, period_start=period_start, period_end=period_end,
            opening_balance_cents=opening_balance, closing_balance_cents=closing_balance,
            lines=lines,
        )
        self._notifications.send_statement_ready(account_id, period_start.strftime("%Y-%m"))
        logger.info(
            "monthly statement generated",
            extra={"account_id": account_id, "period_start": period_start.isoformat(),
                   "line_count": len(lines)},
        )
        return statement

    def generate_annual_interest_summary(
        self, account_id: int, customer_id: int, tax_year: int
    ) -> InterestTaxSummary:
        interest_amounts = self._repository.list_interest_amounts_for_year(account_id, tax_year)
        return summarize_interest_for_year(account_id, customer_id, tax_year, interest_amounts)

    @staticmethod
    def _end_of_month(period_start: date) -> date:
        if period_start.month == 12:
            next_month = date(period_start.year + 1, 1, 1)
        else:
            next_month = date(period_start.year, period_start.month + 1, 1)
        return next_month - timedelta(days=1)
