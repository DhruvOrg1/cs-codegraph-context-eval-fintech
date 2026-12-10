"""Account lifecycle HTTP routes."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from neobank.accounts.models import AccountType
from neobank.accounts.service import AccountNotActiveError, AccountService

router = APIRouter(prefix="/accounts", tags=["accounts"])


class OpenAccountRequest(BaseModel):
    customer_id: int
    account_type: AccountType


class LinkOverdraftRequest(BaseModel):
    savings_account_id: int


def get_accounts_router(accounts: AccountService) -> APIRouter:
    @router.post("/")
    def open_account(request: OpenAccountRequest):
        account = accounts.open_account(request.customer_id, request.account_type)
        return {"account_id": account.id, "account_number": account.account_number}

    @router.get("/{account_id}/available-balance")
    def available_balance(account_id: int):
        return {"account_id": account_id, "available_balance_cents": accounts.available_balance(account_id)}

    @router.post("/{account_id}/freeze")
    def freeze(account_id: int):
        accounts.freeze_account(account_id)
        return {"ok": True}

    @router.post("/{account_id}/close")
    def close(account_id: int):
        try:
            accounts.close_account(account_id)
        except AccountNotActiveError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True}

    @router.post("/{account_id}/overdraft-protection")
    def link_overdraft(account_id: int, request: LinkOverdraftRequest):
        accounts.link_overdraft_protection(account_id, request.savings_account_id)
        return {"ok": True}

    return router
