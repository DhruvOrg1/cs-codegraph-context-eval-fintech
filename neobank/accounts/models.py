"""Account models: the customer-facing accounts the ledger posts against."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class AccountType(str, Enum):
    CHECKING = "checking"
    SAVINGS = "savings"
    LOAN = "loan"


class AccountStatus(str, Enum):
    ACTIVE = "active"
    FROZEN = "frozen"
    CLOSED = "closed"


@dataclass
class Hold:
    id: int
    account_id: int
    amount_cents: int
    reason: str
    created_at: datetime = field(default_factory=datetime.utcnow)
    released_at: datetime | None = None

    def is_active(self) -> bool:
        return self.released_at is None


@dataclass
class Account:
    id: int
    customer_id: int
    account_number: str
    account_type: AccountType
    status: AccountStatus = AccountStatus.ACTIVE
    created_at: datetime = field(default_factory=datetime.utcnow)

    def accepts_debits(self) -> bool:
        return self.status == AccountStatus.ACTIVE

    def accepts_credits(self) -> bool:
        """Frozen accounts can still receive incoming funds -- freezing
        blocks the customer from moving money out, not deposits coming
        in -- but closed accounts accept nothing at all."""
        return self.status != AccountStatus.CLOSED
