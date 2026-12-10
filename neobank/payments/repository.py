"""Read/write access to transfer requests."""
from __future__ import annotations

import logging

from neobank.db.connection import ConnectionPool
from neobank.payments.models import Transfer, TransferStatus, TransferType

logger = logging.getLogger("neobank.payments.repository")


class TransferRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def get_by_idempotency_key(self, idempotency_key: str) -> Transfer | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM transfers WHERE idempotency_key = %s", (idempotency_key,)
            )
            return self._row_to_transfer(rows[0]) if rows else None
        finally:
            self._pool.release_connection(conn)

    def insert_transfer(
        self,
        transfer_type: TransferType,
        from_account_id: int,
        to_account_id: int | None,
        external_routing_number: str | None,
        amount_cents: int,
        idempotency_key: str,
    ) -> Transfer:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO transfers (transfer_type, from_account_id, to_account_id, "
                "external_routing_number, amount_cents, idempotency_key, status) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    transfer_type.value, from_account_id, to_account_id,
                    external_routing_number, amount_cents, idempotency_key,
                    TransferStatus.PENDING.value,
                ),
            )
            return Transfer(
                id=rows[0]["id"], transfer_type=transfer_type, from_account_id=from_account_id,
                to_account_id=to_account_id, external_routing_number=external_routing_number,
                amount_cents=amount_cents, idempotency_key=idempotency_key,
            )
        finally:
            self._pool.release_connection(conn)

    def mark_settled(self, transfer_id: int, ledger_entry_id: int) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE transfers SET status = %s, ledger_entry_id = %s WHERE id = %s",
                (TransferStatus.SETTLED.value, ledger_entry_id, transfer_id),
            )
        finally:
            self._pool.release_connection(conn)

    def mark_failed(self, transfer_id: int) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE transfers SET status = %s WHERE id = %s",
                (TransferStatus.FAILED.value, transfer_id),
            )
        finally:
            self._pool.release_connection(conn)

    def mark_reversed(self, transfer_id: int) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE transfers SET status = %s WHERE id = %s",
                (TransferStatus.REVERSED.value, transfer_id),
            )
        finally:
            self._pool.release_connection(conn)

    def get_by_id(self, transfer_id: int) -> Transfer | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized("SELECT * FROM transfers WHERE id = %s", (transfer_id,))
            return self._row_to_transfer(rows[0]) if rows else None
        finally:
            self._pool.release_connection(conn)

    @staticmethod
    def _row_to_transfer(row: dict) -> Transfer:
        return Transfer(
            id=row["id"], transfer_type=TransferType(row["transfer_type"]),
            from_account_id=row["from_account_id"], to_account_id=row["to_account_id"],
            external_routing_number=row["external_routing_number"],
            amount_cents=row["amount_cents"], idempotency_key=row["idempotency_key"],
            status=TransferStatus(row["status"]), ledger_entry_id=row.get("ledger_entry_id"),
        )
