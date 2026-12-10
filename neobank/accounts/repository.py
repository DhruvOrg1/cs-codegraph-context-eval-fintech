"""Read/write access to accounts and holds."""
from __future__ import annotations

import logging
import uuid

from neobank.accounts.models import Account, AccountStatus, AccountType, Hold
from neobank.db.connection import ConnectionPool

logger = logging.getLogger("neobank.accounts.repository")


class AccountRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def insert_account(self, customer_id: int, account_type: AccountType) -> Account:
        account_number = f"NB{uuid.uuid4().int % 10_000_000_000:010d}"
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO accounts (customer_id, account_number, account_type, status) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (customer_id, account_number, account_type.value, AccountStatus.ACTIVE.value),
            )
            return Account(
                id=rows[0]["id"], customer_id=customer_id, account_number=account_number,
                account_type=account_type,
            )
        finally:
            self._pool.release_connection(conn)

    def get_by_id(self, account_id: int) -> Account | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized("SELECT * FROM accounts WHERE id = %s", (account_id,))
            return self._row_to_account(rows[0]) if rows else None
        finally:
            self._pool.release_connection(conn)

    def list_for_customer(self, customer_id: int) -> list[Account]:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM accounts WHERE customer_id = %s", (customer_id,)
            )
            return [self._row_to_account(r) for r in rows]
        finally:
            self._pool.release_connection(conn)

    def list_active_by_type(self, account_type: AccountType) -> list[Account]:
        """Used by background jobs (e.g. interest accrual) that need to
        process every account of a given type, rather than one customer's
        accounts at a time."""
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM accounts WHERE account_type = %s AND status = %s",
                (account_type.value, AccountStatus.ACTIVE.value),
            )
            return [self._row_to_account(r) for r in rows]
        finally:
            self._pool.release_connection(conn)

    def update_status(self, account_id: int, status: AccountStatus) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE accounts SET status = %s WHERE id = %s", (status.value, account_id)
            )
        finally:
            self._pool.release_connection(conn)

    def insert_hold(self, account_id: int, amount_cents: int, reason: str) -> Hold:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO account_holds (account_id, amount_cents, reason) "
                "VALUES (%s, %s, %s) RETURNING id",
                (account_id, amount_cents, reason),
            )
            return Hold(id=rows[0]["id"], account_id=account_id, amount_cents=amount_cents, reason=reason)
        finally:
            self._pool.release_connection(conn)

    def release_hold(self, hold_id: int) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE account_holds SET released_at = now() WHERE id = %s", (hold_id,)
            )
        finally:
            self._pool.release_connection(conn)

    def list_active_holds(self, account_id: int) -> list[Hold]:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM account_holds WHERE account_id = %s AND released_at IS NULL",
                (account_id,),
            )
            return [
                Hold(id=r["id"], account_id=r["account_id"], amount_cents=r["amount_cents"],
                     reason=r["reason"])
                for r in rows
            ]
        finally:
            self._pool.release_connection(conn)

    @staticmethod
    def _row_to_account(row: dict) -> Account:
        return Account(
            id=row["id"], customer_id=row["customer_id"], account_number=row["account_number"],
            account_type=AccountType(row["account_type"]), status=AccountStatus(row["status"]),
        )
