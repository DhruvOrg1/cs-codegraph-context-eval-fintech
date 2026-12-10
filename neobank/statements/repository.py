"""Read access to the postings that back a statement period."""
from __future__ import annotations

import logging
from datetime import date

from neobank.db.connection import ConnectionPool

logger = logging.getLogger("neobank.statements.repository")


class StatementRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def get_balance_as_of(self, account_id: int, as_of: date) -> int:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT COALESCE(SUM(CASE WHEN direction = 'credit' THEN amount_cents "
                "ELSE -amount_cents END), 0) AS balance_cents FROM ledger_postings "
                "WHERE account_id = %s AND created_at <= %s",
                (account_id, as_of),
            )
            return rows[0]["balance_cents"] if rows else 0
        finally:
            self._pool.release_connection(conn)

    def list_interest_amounts_for_year(self, account_id: int, tax_year: int) -> list[int]:
        """Every interest-accrual posting credited to this account during
        the given calendar year, for annual tax document generation."""
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT p.amount_cents FROM ledger_postings p "
                "JOIN ledger_entries e ON e.id = p.entry_id "
                "WHERE p.account_id = %s AND e.transaction_type = 'interest_accrual' "
                "AND EXTRACT(YEAR FROM p.created_at) = %s",
                (account_id, tax_year),
            )
            return [r["amount_cents"] for r in rows]
        finally:
            self._pool.release_connection(conn)

    def list_postings_for_period(self, account_id: int, period_start: date, period_end: date) -> list[dict]:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT p.*, e.description FROM ledger_postings p "
                "JOIN ledger_entries e ON e.id = p.entry_id "
                "WHERE p.account_id = %s AND p.created_at >= %s AND p.created_at <= %s "
                "ORDER BY p.created_at ASC",
                (account_id, period_start, period_end),
            )
            return rows
        finally:
            self._pool.release_connection(conn)
