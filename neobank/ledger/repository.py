"""Read/write access to ledger entries and postings."""
from __future__ import annotations

import logging

from neobank.db.connection import ConnectionPool
from neobank.ledger.models import Entry, Posting, PostingDirection, TransactionType

logger = logging.getLogger("neobank.ledger.repository")


class LedgerRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def get_entry_by_idempotency_key(self, idempotency_key: str) -> Entry | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM ledger_entries WHERE idempotency_key = %s", (idempotency_key,)
            )
            if not rows:
                return None
            return self._load_entry(conn, rows[0])
        finally:
            self._pool.release_connection(conn)

    def get_entry_by_id(self, entry_id: int) -> Entry | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM ledger_entries WHERE id = %s", (entry_id,)
            )
            if not rows:
                return None
            return self._load_entry(conn, rows[0])
        finally:
            self._pool.release_connection(conn)

    def insert_entry(
        self,
        transaction_type: TransactionType,
        idempotency_key: str,
        description: str,
        postings: list[tuple[int, PostingDirection, int]],
    ) -> Entry:
        """`postings` is a list of (account_id, direction, amount_cents).
        Inserts the entry row and every posting row inside the same
        connection, so callers running this inside a transaction get
        atomicity from the underlying database."""
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO ledger_entries (transaction_type, idempotency_key, description) "
                "VALUES (%s, %s, %s) RETURNING id",
                (transaction_type.value, idempotency_key, description),
            )
            entry_id = rows[0]["id"]
            postings_out: list[Posting] = []
            for account_id, direction, amount_cents in postings:
                posting_rows = conn.execute_parameterized(
                    "INSERT INTO ledger_postings (entry_id, account_id, direction, amount_cents) "
                    "VALUES (%s, %s, %s, %s) RETURNING id",
                    (entry_id, account_id, direction.value, amount_cents),
                )
                postings_out.append(
                    Posting(
                        id=posting_rows[0]["id"], entry_id=entry_id, account_id=account_id,
                        direction=direction, amount_cents=amount_cents,
                    )
                )
            return Entry(
                id=entry_id, transaction_type=transaction_type, idempotency_key=idempotency_key,
                description=description, postings=postings_out,
            )
        finally:
            self._pool.release_connection(conn)

    def get_balance(self, account_id: int) -> int:
        """Computes an account's balance as the signed sum of every posting
        ever made against it. This is the authoritative balance -- NeoBank
        never stores a running balance column that could drift out of sync
        with the postings themselves."""
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT COALESCE(SUM(CASE WHEN direction = 'credit' THEN amount_cents "
                "ELSE -amount_cents END), 0) AS balance_cents FROM ledger_postings "
                "WHERE account_id = %s",
                (account_id,),
            )
            return rows[0]["balance_cents"] if rows else 0
        finally:
            self._pool.release_connection(conn)

    def list_postings_for_account(self, account_id: int, limit: int = 100) -> list[Posting]:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM ledger_postings WHERE account_id = %s "
                "ORDER BY created_at DESC LIMIT %s",
                (account_id, limit),
            )
            return [
                Posting(
                    id=r["id"], entry_id=r["entry_id"], account_id=r["account_id"],
                    direction=PostingDirection(r["direction"]), amount_cents=r["amount_cents"],
                )
                for r in rows
            ]
        finally:
            self._pool.release_connection(conn)

    def _load_entry(self, conn, row: dict) -> Entry:
        posting_rows = conn.execute_parameterized(
            "SELECT * FROM ledger_postings WHERE entry_id = %s", (row["id"],)
        )
        postings = [
            Posting(
                id=p["id"], entry_id=p["entry_id"], account_id=p["account_id"],
                direction=PostingDirection(p["direction"]), amount_cents=p["amount_cents"],
            )
            for p in posting_rows
        ]
        return Entry(
            id=row["id"], transaction_type=TransactionType(row["transaction_type"]),
            idempotency_key=row["idempotency_key"], description=row["description"],
            postings=postings,
        )
