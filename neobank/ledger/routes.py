"""Read-only ledger query endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from neobank.ledger.service import LedgerService

router = APIRouter(prefix="/ledger", tags=["ledger"])


def get_ledger_router(ledger: LedgerService) -> APIRouter:
    @router.get("/accounts/{account_id}/balance")
    def get_balance(account_id: int):
        return {"account_id": account_id, "balance_cents": ledger.get_balance(account_id)}

    @router.get("/accounts/{account_id}/history")
    def get_history(account_id: int, limit: int = 50):
        return {"postings": ledger.get_transaction_history(account_id, limit=limit)}

    @router.get("/entries/{entry_id}")
    def get_entry(entry_id: int):
        entry = ledger.get_entry(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Entry not found")
        return ledger.postings.summarize_entry(entry)

    return router
