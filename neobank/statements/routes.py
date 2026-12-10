"""Statement generation HTTP routes."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter

from neobank.statements.service import StatementService

router = APIRouter(prefix="/statements", tags=["statements"])


def get_statements_router(statements: StatementService) -> APIRouter:
    @router.get("/accounts/{account_id}")
    def get_statement(account_id: int, period_start: date):
        statement = statements.generate_monthly_statement(account_id, period_start)
        return {
            "account_id": statement.account_id,
            "period_start": statement.period_start.isoformat(),
            "period_end": statement.period_end.isoformat(),
            "opening_balance_cents": statement.opening_balance_cents,
            "closing_balance_cents": statement.closing_balance_cents,
            "total_credits_cents": statement.total_credits_cents(),
            "total_debits_cents": statement.total_debits_cents(),
            "line_count": len(statement.lines),
        }

    @router.get("/accounts/{account_id}/tax-summary/{tax_year}")
    def get_tax_summary(account_id: int, tax_year: int, customer_id: int):
        summary = statements.generate_annual_interest_summary(account_id, customer_id, tax_year)
        return {
            "total_interest_earned_cents": summary.total_interest_earned_cents,
            "requires_reporting": summary.requires_reporting,
        }

    return router
