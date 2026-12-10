"""Loan models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class LoanStatus(str, Enum):
    PENDING_DECISION = "pending_decision"
    APPROVED = "approved"
    DECLINED = "declined"
    DISBURSED = "disbursed"
    PAID_OFF = "paid_off"
    DEFAULTED = "defaulted"


@dataclass
class LoanApplication:
    customer_id: int
    requested_amount_cents: int
    term_months: int
    annual_income_cents: int
    existing_monthly_debt_cents: int
    credit_score: int


@dataclass
class AmortizationScheduleEntry:
    month: int
    payment_cents: int
    principal_cents: int
    interest_cents: int
    remaining_balance_cents: int


@dataclass
class Loan:
    id: int
    customer_id: int
    loan_account_id: int
    principal_cents: int
    annual_rate_bps: int
    term_months: int
    status: LoanStatus = LoanStatus.PENDING_DECISION
    outstanding_principal_cents: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)

    def is_active(self) -> bool:
        return self.status == LoanStatus.DISBURSED
