"""Read/write access to KYC checks and suspicious activity reports."""
from __future__ import annotations

import logging

from neobank.compliance.models import KYCCheck, SuspiciousActivityReport
from neobank.db.connection import ConnectionPool
from neobank.models.customer import KYCStatus

logger = logging.getLogger("neobank.compliance.repository")


class ComplianceRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def get_or_create_check(self, customer_id: int) -> KYCCheck:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM kyc_checks WHERE customer_id = %s", (customer_id,)
            )
            if rows:
                return self._row_to_check(rows[0])
            new_rows = conn.execute_parameterized(
                "INSERT INTO kyc_checks (customer_id, submitted_document_types, "
                "watchlist_screened, watchlist_match_found, status) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (customer_id, "", False, False, KYCStatus.UNVERIFIED.value),
            )
            return KYCCheck(id=new_rows[0]["id"], customer_id=customer_id)
        finally:
            self._pool.release_connection(conn)

    def update_check(self, check: KYCCheck) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE kyc_checks SET submitted_document_types = %s, watchlist_screened = %s, "
                "watchlist_match_found = %s, status = %s WHERE id = %s",
                (
                    ",".join(sorted(check.submitted_document_types)), check.watchlist_screened,
                    check.watchlist_match_found, check.status.value, check.id,
                ),
            )
        finally:
            self._pool.release_connection(conn)

    def insert_sar(self, customer_id: int, reason: str) -> SuspiciousActivityReport:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO suspicious_activity_reports (customer_id, reason) "
                "VALUES (%s, %s) RETURNING id",
                (customer_id, reason),
            )
            return SuspiciousActivityReport(id=rows[0]["id"], customer_id=customer_id, reason=reason)
        finally:
            self._pool.release_connection(conn)

    @staticmethod
    def _row_to_check(row: dict) -> KYCCheck:
        submitted = set(row["submitted_document_types"].split(",")) if row["submitted_document_types"] else set()
        return KYCCheck(
            id=row["id"], customer_id=row["customer_id"], submitted_document_types=submitted,
            watchlist_screened=row["watchlist_screened"], watchlist_match_found=row["watchlist_match_found"],
            status=KYCStatus(row["status"]),
        )
