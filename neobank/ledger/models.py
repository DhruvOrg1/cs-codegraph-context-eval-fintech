"""Double-entry ledger models.

Every movement of money in NeoBank is represented as one `Entry` containing
two or more `Posting`s. An Entry only ever balances (sum of debits equals
sum of credits); a single Posting on its own is meaningless.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class TransactionType(str, Enum):
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    TRANSFER = "transfer"
    FEE = "fee"
    INTEREST_ACCRUAL = "interest_accrual"
    REVERSAL = "reversal"
    CARD_AUTHORIZATION_HOLD = "card_authorization_hold"
    CARD_CAPTURE = "card_capture"
    LOAN_DISBURSEMENT = "loan_disbursement"
    LOAN_REPAYMENT = "loan_repayment"


class PostingDirection(str, Enum):
    DEBIT = "debit"
    CREDIT = "credit"


@dataclass
class Posting:
    id: int
    entry_id: int
    account_id: int
    direction: PostingDirection
    amount_cents: int
    created_at: datetime = field(default_factory=datetime.utcnow)

    def signed_amount_cents(self) -> int:
        """Credits increase an account's balance, debits decrease it --
        this is the asset-account convention used throughout NeoBank, since
        every account here is a liability the bank owes the customer."""
        if self.direction == PostingDirection.CREDIT:
            return self.amount_cents
        return -self.amount_cents


@dataclass
class Entry:
    id: int
    transaction_type: TransactionType
    idempotency_key: str
    description: str
    postings: list[Posting] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)

    def is_balanced(self) -> bool:
        return sum(p.signed_amount_cents() for p in self.postings) == 0

    def total_debits_cents(self) -> int:
        return sum(p.amount_cents for p in self.postings if p.direction == PostingDirection.DEBIT)

    def total_credits_cents(self) -> int:
        return sum(p.amount_cents for p in self.postings if p.direction == PostingDirection.CREDIT)

    def postings_for_account(self, account_id: int) -> list[Posting]:
        return [p for p in self.postings if p.account_id == account_id]
