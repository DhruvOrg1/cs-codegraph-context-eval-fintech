"""Card HTTP routes."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from neobank.cards.service import (
    CardNotActiveError,
    CardService,
    DailyLimitExceededError,
    RefundExceedsCapturedAmountError,
)

router = APIRouter(prefix="/cards", tags=["cards"])


class IssueCardRequest(BaseModel):
    account_id: int
    daily_limit_cents: int = 500_000


class AuthorizeRequest(BaseModel):
    amount_cents: int
    merchant_name: str
    merchant_category: str = "other"


class CaptureRequest(BaseModel):
    final_amount_cents: int


class RefundRequest(BaseModel):
    refund_amount_cents: int


def get_cards_router(cards: CardService) -> APIRouter:
    @router.post("/")
    def issue_card(request: IssueCardRequest):
        card = cards.issue_card(request.account_id, request.daily_limit_cents)
        return {"card_id": card.id, "last_four": card.last_four}

    @router.post("/{card_id}/freeze")
    def freeze_card(card_id: int):
        cards.freeze_card(card_id)
        return {"ok": True}

    @router.post("/{card_id}/authorize")
    def authorize(card_id: int, request: AuthorizeRequest):
        try:
            authorization = cards.authorize_transaction(
                card_id, request.amount_cents, request.merchant_name, request.merchant_category
            )
        except (CardNotActiveError, DailyLimitExceededError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"authorization_id": authorization.id, "status": authorization.status.value}

    @router.post("/authorizations/{authorization_id}/capture")
    def capture(authorization_id: int, request: CaptureRequest):
        cards.capture_authorization(authorization_id, request.final_amount_cents)
        return {"ok": True}

    @router.post("/authorizations/{authorization_id}/refund")
    def refund(authorization_id: int, request: RefundRequest):
        try:
            cards.refund_captured_authorization(authorization_id, request.refund_amount_cents)
        except RefundExceedsCapturedAmountError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"ok": True}

    @router.post("/authorizations/{authorization_id}/void")
    def void(authorization_id: int):
        cards.void_authorization(authorization_id)
        return {"ok": True}

    @router.post("/accounts/{account_id}/cashback-payout")
    def cashback_payout(account_id: int):
        paid_cents = cards.pay_out_cashback(account_id)
        return {"paid_cents": paid_cents}

    return router
