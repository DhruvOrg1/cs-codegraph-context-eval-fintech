"""Append-only access to the admin audit log."""
from __future__ import annotations

import logging

from neobank.audit.models import AuditAction, AuditLogEntry
from neobank.db.connection import ConnectionPool

logger = logging.getLogger("neobank.audit.repository")


class AuditLogRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def insert_entry(
        self, actor_email: str, action: AuditAction, target_type: str, target_id: int,
        details: str = "",
    ) -> AuditLogEntry:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO audit_log (actor_email, action, target_type, target_id, details) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (actor_email, action.value, target_type, target_id, details),
            )
            return AuditLogEntry(
                id=rows[0]["id"], actor_email=actor_email, action=action,
                target_type=target_type, target_id=target_id, details=details,
            )
        finally:
            self._pool.release_connection(conn)

    def list_for_target(self, target_type: str, target_id: int) -> list[AuditLogEntry]:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM audit_log WHERE target_type = %s AND target_id = %s "
                "ORDER BY created_at DESC",
                (target_type, target_id),
            )
            return [
                AuditLogEntry(
                    id=r["id"], actor_email=r["actor_email"], action=AuditAction(r["action"]),
                    target_type=r["target_type"], target_id=r["target_id"], details=r["details"],
                )
                for r in rows
            ]
        finally:
            self._pool.release_connection(conn)
