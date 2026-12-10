"""Read/write access to cards and authorizations."""
from __future__ import annotations

import logging
import secrets

from neobank.cards.models import Authorization, AuthorizationStatus, Card, CardStatus
from neobank.db.connection import ConnectionPool

logger = logging.getLogger("neobank.cards.repository")


class CardRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def issue_card(self, account_id: int, daily_limit_cents: int) -> Card:
        last_four = f"{secrets.randbelow(10_000):04d}"
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO cards (account_id, last_four, status, daily_limit_cents) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (account_id, last_four, CardStatus.ACTIVE.value, daily_limit_cents),
            )
            return Card(
                id=rows[0]["id"], account_id=account_id, last_four=last_four,
                daily_limit_cents=daily_limit_cents,
            )
        finally:
            self._pool.release_connection(conn)

    def get_by_id(self, card_id: int) -> Card | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized("SELECT * FROM cards WHERE id = %s", (card_id,))
            return self._row_to_card(rows[0]) if rows else None
        finally:
            self._pool.release_connection(conn)

    def update_status(self, card_id: int, status: CardStatus) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE cards SET status = %s WHERE id = %s", (status.value, card_id)
            )
        finally:
            self._pool.release_connection(conn)

    def update_daily_limit(self, card_id: int, daily_limit_cents: int) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE cards SET daily_limit_cents = %s WHERE id = %s",
                (daily_limit_cents, card_id),
            )
        finally:
            self._pool.release_connection(conn)

    def insert_authorization(
        self, card_id: int, account_id: int, amount_cents: int, merchant_name: str, hold_id: int,
        merchant_category: str = "other",
    ) -> Authorization:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "INSERT INTO card_authorizations (card_id, account_id, amount_cents, "
                "merchant_name, merchant_category, hold_id, status) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (card_id, account_id, amount_cents, merchant_name, merchant_category, hold_id,
                 AuthorizationStatus.HELD.value),
            )
            return Authorization(
                id=rows[0]["id"], card_id=card_id, account_id=account_id,
                amount_cents=amount_cents, merchant_name=merchant_name,
                merchant_category=merchant_category, hold_id=hold_id,
            )
        finally:
            self._pool.release_connection(conn)

    def get_authorization(self, authorization_id: int) -> Authorization | None:
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT * FROM card_authorizations WHERE id = %s", (authorization_id,)
            )
            return self._row_to_authorization(rows[0]) if rows else None
        finally:
            self._pool.release_connection(conn)

    def mark_authorization_captured(self, authorization_id: int, ledger_entry_id: int) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE card_authorizations SET status = %s, ledger_entry_id = %s WHERE id = %s",
                (AuthorizationStatus.CAPTURED.value, ledger_entry_id, authorization_id),
            )
        finally:
            self._pool.release_connection(conn)

    def mark_authorization_voided(self, authorization_id: int) -> None:
        conn = self._pool.acquire_connection()
        try:
            conn.execute_parameterized(
                "UPDATE card_authorizations SET status = %s WHERE id = %s",
                (AuthorizationStatus.VOIDED.value, authorization_id),
            )
        finally:
            self._pool.release_connection(conn)

    def record_refund(self, authorization_id: int, refund_amount_cents: int, new_total_refunded_cents: int) -> None:
        """Records a (possibly partial) refund against a captured
        authorization. The authorization moves to REFUNDED status once
        `new_total_refunded_cents` reaches the original captured amount;
        otherwise it stays CAPTURED, since more of it may still be
        refunded later."""
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT amount_cents FROM card_authorizations WHERE id = %s", (authorization_id,)
            )
            fully_refunded = bool(rows) and new_total_refunded_cents >= rows[0]["amount_cents"]
            conn.execute_parameterized(
                "UPDATE card_authorizations SET total_refunded_cents = %s, status = %s WHERE id = %s",
                (
                    new_total_refunded_cents,
                    AuthorizationStatus.REFUNDED.value if fully_refunded else AuthorizationStatus.CAPTURED.value,
                    authorization_id,
                ),
            )
        finally:
            self._pool.release_connection(conn)

    def sum_held_authorizations(self, card_id: int) -> int:
        """Sum of all HELD (not yet captured or voided) authorizations for
        a card -- used to check a card's daily limit against new
        authorizations plus everything already pending."""
        conn = self._pool.acquire_connection()
        try:
            rows = conn.execute_parameterized(
                "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM card_authorizations "
                "WHERE card_id = %s AND status = %s",
                (card_id, AuthorizationStatus.HELD.value),
            )
            return rows[0]["total"] if rows else 0
        finally:
            self._pool.release_connection(conn)

    @staticmethod
    def _row_to_card(row: dict) -> Card:
        return Card(
            id=row["id"], account_id=row["account_id"], last_four=row["last_four"],
            status=CardStatus(row["status"]), daily_limit_cents=row["daily_limit_cents"],
        )

    @staticmethod
    def _row_to_authorization(row: dict) -> Authorization:
        return Authorization(
            id=row["id"], card_id=row["card_id"], account_id=row["account_id"],
            amount_cents=row["amount_cents"], merchant_name=row["merchant_name"],
            merchant_category=row.get("merchant_category", "other"),
            hold_id=row.get("hold_id"), status=AuthorizationStatus(row["status"]),
            ledger_entry_id=row.get("ledger_entry_id"),
            total_refunded_cents=row.get("total_refunded_cents", 0),
        )
