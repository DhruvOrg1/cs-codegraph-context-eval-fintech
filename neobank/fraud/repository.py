"""Read/write access to fraud cases."""
from __future__ import annotations

import logging

from neobank.db.connection import ConnectionPool
from neobank.fraud.models import FraudCase, FraudCaseStatus

logger = logging.getLogger("neobank.fraud.repository")


class FraudRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def insert_case(
        self, account_id: int, transfer_id: int | None, triggered_signals: list[str], risk_score: int
    ) -> FraudCase:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO fraud_cases (account_id, transfer_id, triggered_signals, "
                "risk_score, status) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (account_id, transfer_id, ",".join(triggered_signals), risk_score,
                 FraudCaseStatus.OPEN.value),
            )
            return FraudCase(
                id=rows[0]["id"], account_id=account_id, transfer_id=transfer_id,
                triggered_signals=triggered_signals, risk_score=risk_score,
            )
        finally:
            self._pool.release_connection(conn)

    def get_by_id(self, case_id: int) -> FraudCase | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized("SELECT * FROM fraud_cases WHERE id = %s", (case_id,))
            return self._row_to_case(rows[0]) if rows else None
        finally:
            self._pool.release_connection(conn)

    def list_open_cases(self) -> list[FraudCase]:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM fraud_cases WHERE status = %s", (FraudCaseStatus.OPEN.value,)
            )
            return [self._row_to_case(r) for r in rows]
        finally:
            self._pool.release_connection(conn)

    def update_status(self, case_id: int, status: FraudCaseStatus) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE fraud_cases SET status = %s WHERE id = %s", (status.value, case_id)
            )
        finally:
            self._pool.release_connection(conn)

    @staticmethod
    def _row_to_case(row: dict) -> FraudCase:
        return FraudCase(
            id=row["id"], account_id=row["account_id"], transfer_id=row.get("transfer_id"),
            triggered_signals=row["triggered_signals"].split(",") if row["triggered_signals"] else [],
            risk_score=row["risk_score"], status=FraudCaseStatus(row["status"]),
        )
