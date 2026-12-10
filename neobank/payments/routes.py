"""Transfer HTTP routes."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from neobank.ledger.posting_engine import InsufficientFundsError
from neobank.payments.scheduled_transfers import RecurrenceFrequency
from neobank.payments.service import TransferRejectedError, TransferService

router = APIRouter(prefix="/transfers", tags=["transfers"])


class InternalTransferRequest(BaseModel):
    from_account_id: int
    to_account_id: int
    amount_cents: int
    idempotency_key: str


class ExternalTransferRequest(BaseModel):
    from_account_id: int
    routing_number: str
    amount_cents: int
    idempotency_key: str


class ScheduleTransferRequest(BaseModel):
    from_account_id: int
    to_account_id: int
    amount_cents: int
    frequency: RecurrenceFrequency
    scheduled_for: date


def get_payments_router(payments: TransferService) -> APIRouter:
    @router.post("/internal")
    def internal_transfer(request: InternalTransferRequest):
        try:
            transfer = payments.initiate_internal_transfer(
                request.from_account_id, request.to_account_id, request.amount_cents,
                request.idempotency_key,
            )
        except (TransferRejectedError, InsufficientFundsError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"transfer_id": transfer.id, "status": transfer.status.value}

    @router.post("/external")
    def external_transfer(request: ExternalTransferRequest):
        try:
            transfer = payments.initiate_external_transfer(
                request.from_account_id, request.routing_number, request.amount_cents,
                request.idempotency_key,
            )
        except (TransferRejectedError, InsufficientFundsError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"transfer_id": transfer.id, "status": transfer.status.value}

    @router.post("/scheduled")
    def schedule_transfer(request: ScheduleTransferRequest):
        try:
            schedule = payments.schedule_transfer(
                request.from_account_id, request.to_account_id, request.amount_cents,
                request.frequency, request.scheduled_for, date.today(),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "scheduled_transfer_id": schedule.id, "status": schedule.status.value,
            "next_run_date": schedule.next_run_date.isoformat(),
        }

    @router.get("/{transfer_id}")
    def get_transfer(transfer_id: int):
        transfer = payments.get_transfer(transfer_id)
        if transfer is None:
            raise HTTPException(status_code=404, detail="Transfer not found")
        return {"transfer_id": transfer.id, "status": transfer.status.value,
                "amount_cents": transfer.amount_cents}

    return router
