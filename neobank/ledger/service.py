"""Thin façade combining the repository and posting engine for callers
outside the ledger domain. Other domains depend on `LedgerService`, not on
`LedgerRepository` or `PostingEngine` directly, so the ledger domain is free
to restructure its internals without breaking callers."""
from __future__ import annotations

import logging

from neobank.ledger.models import Entry
from neobank.ledger.posting_engine import PostingEngine
from neobank.ledger.repository import LedgerRepository

logger = logging.getLogger("neobank.ledger.service")


class LedgerService:
    def __init__(self, repository: LedgerRepository, posting_engine: PostingEngine) -> None:
        self._repository = repository
        self._posting_engine = posting_engine

    @property
    def postings(self) -> PostingEngine:
        """Exposes the posting engine directly for domains that need its
        full method set (transfers, card captures, loan postings)."""
        return self._posting_engine

    def get_balance(self, account_id: int) -> int:
        return self._repository.get_balance(account_id)

    def get_transaction_history(self, account_id: int, limit: int = 50) -> list[dict]:
        postings = self._repository.list_postings_for_account(account_id, limit=limit)
        return [
            {
                "posting_id": p.id,
                "entry_id": p.entry_id,
                "direction": p.direction.value,
                "amount_cents": p.amount_cents,
                "created_at": p.created_at.isoformat(),
            }
            for p in postings
        ]

    def get_entry(self, entry_id: int) -> Entry | None:
        return self._repository.get_entry_by_id(entry_id)
