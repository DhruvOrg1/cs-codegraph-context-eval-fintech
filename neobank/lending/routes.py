"""Loan origination and repayment HTTP routes."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from neobank.lending.models import LoanApplication
from neobank.lending.service import LendingService

router = APIRouter(prefix="/loans", tags=["loans"])


class LoanApplicationRequest(BaseModel):
    customer_id: int
    requested_amount_cents: int
    term_months: int
    annual_income_cents: int
    existing_monthly_debt_cents: int
    credit_score: int
    deposit_account_id: int


class RepaymentRequest(BaseModel):
    deposit_account_id: int
    payment_cents: int
    scheduled_interest_cents: int
    outstanding_late_fee_cents: int = 0
    days_late: int = 0


def get_lending_router(lending: LendingService) -> APIRouter:
    @router.post("/apply")
    def apply(request: LoanApplicationRequest):
        application = LoanApplication(
            customer_id=request.customer_id, requested_amount_cents=request.requested_amount_cents,
            term_months=request.term_months, annual_income_cents=request.annual_income_cents,
            existing_monthly_debt_cents=request.existing_monthly_debt_cents,
            credit_score=request.credit_score,
        )
        decision = lending.apply_for_loan(application)
        if not decision.approved:
            return {"approved": False, "decline_reasons": decision.decline_reasons}

        loan = lending.originate_loan(application, decision, request.deposit_account_id)
        return {"approved": True, "loan_id": loan.id, "annual_rate_bps": decision.annual_rate_bps}

    @router.post("/{loan_id}/repayments")
    def make_repayment(loan_id: int, request: RepaymentRequest):
        lending.make_repayment(
            loan_id, request.deposit_account_id, request.payment_cents,
            request.scheduled_interest_cents, request.outstanding_late_fee_cents,
            request.days_late,
        )
        return {"ok": True}

    return router
