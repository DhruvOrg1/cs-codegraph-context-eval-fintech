"""Statement models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True)
class StatementLine:
    posting_id: int
    direction: str
    amount_cents: int
    description: str
    posted_at: datetime


@dataclass
class Statement:
    account_id: int
    period_start: date
    period_end: date
    opening_balance_cents: int
    closing_balance_cents: int
    lines: list[StatementLine] = field(default_factory=list)

    def total_credits_cents(self) -> int:
        return sum(l.amount_cents for l in self.lines if l.direction == "credit")

    def total_debits_cents(self) -> int:
        return sum(l.amount_cents for l in self.lines if l.direction == "debit")
