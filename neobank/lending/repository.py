"""Read/write access to loans and amortization schedules."""
from __future__ import annotations

import logging

from neobank.db.connection import ConnectionPool
from neobank.lending.models import AmortizationScheduleEntry, Loan, LoanStatus

logger = logging.getLogger("neobank.lending.repository")


class LoanRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def insert_loan(
        self, customer_id: int, loan_account_id: int, principal_cents: int,
        annual_rate_bps: int, term_months: int,
    ) -> Loan:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO loans (customer_id, loan_account_id, principal_cents, "
                "annual_rate_bps, term_months, status, outstanding_principal_cents) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    customer_id, loan_account_id, principal_cents, annual_rate_bps,
                    term_months, LoanStatus.APPROVED.value, principal_cents,
                ),
            )
            return Loan(
                id=rows[0]["id"], customer_id=customer_id, loan_account_id=loan_account_id,
                principal_cents=principal_cents, annual_rate_bps=annual_rate_bps,
                term_months=term_months, status=LoanStatus.APPROVED,
                outstanding_principal_cents=principal_cents,
            )
        finally:
            self._pool.release_connection(conn)

    def get_by_id(self, loan_id: int) -> Loan | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized("SELECT * FROM loans WHERE id = %s", (loan_id,))
            return self._row_to_loan(rows[0]) if rows else None
        finally:
            self._pool.release_connection(conn)

    def update_status(self, loan_id: int, status: LoanStatus) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE loans SET status = %s WHERE id = %s", (status.value, loan_id)
            )
        finally:
            self._pool.release_connection(conn)

    def apply_principal_payment(self, loan_id: int, principal_cents: int) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE loans SET outstanding_principal_cents = "
                "GREATEST(outstanding_principal_cents - %s, 0) WHERE id = %s",
                (principal_cents, loan_id),
            )
        finally:
            self._pool.release_connection(conn)

    def insert_schedule_entries(self, loan_id: int, entries: list[AmortizationScheduleEntry]) -> None:
        conn = self._pool.acquire_connection()
        try:
            for entry in entries:
                conn.execute_parameterized(
                    "INSERT INTO loan_schedule_entries (loan_id, month, payment_cents, "
                    "principal_cents, interest_cents, remaining_balance_cents) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (loan_id, entry.month, entry.payment_cents, entry.principal_cents,
                     entry.interest_cents, entry.remaining_balance_cents),
                )
        finally:
            self._pool.release_connection(conn)

    def get_schedule(self, loan_id: int) -> list[AmortizationScheduleEntry]:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM loan_schedule_entries WHERE loan_id = %s ORDER BY month ASC",
                (loan_id,),
            )
            return [
                AmortizationScheduleEntry(
                    month=row["month"], payment_cents=row["payment_cents"],
                    principal_cents=row["principal_cents"], interest_cents=row["interest_cents"],
                    remaining_balance_cents=row["remaining_balance_cents"],
                )
                for row in rows
            ]
        finally:
            self._pool.release_connection(conn)

    def list_overdue(self) -> list[Loan]:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM loans WHERE status = %s AND next_payment_due_at < now()",
                (LoanStatus.DISBURSED.value,),
            )
            return [self._row_to_loan(r) for r in rows]
        finally:
            self._pool.release_connection(conn)

    @staticmethod
    def _row_to_loan(row: dict) -> Loan:
        return Loan(
            id=row["id"], customer_id=row["customer_id"], loan_account_id=row["loan_account_id"],
            principal_cents=row["principal_cents"], annual_rate_bps=row["annual_rate_bps"],
            term_months=row["term_months"], status=LoanStatus(row["status"]),
            outstanding_principal_cents=row["outstanding_principal_cents"],
        )
