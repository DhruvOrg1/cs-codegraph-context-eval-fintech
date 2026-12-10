"""Card issuance and authorization models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class CardStatus(str, Enum):
    ACTIVE = "active"
    FROZEN = "frozen"
    CANCELLED = "cancelled"


class AuthorizationStatus(str, Enum):
    HELD = "held"
    CAPTURED = "captured"
    VOIDED = "voided"
    REFUNDED = "refunded"


@dataclass
class Card:
    id: int
    account_id: int
    last_four: str
    status: CardStatus = CardStatus.ACTIVE
    daily_limit_cents: int = 500_000
    created_at: datetime = field(default_factory=datetime.utcnow)

    def can_authorize(self) -> bool:
        return self.status == CardStatus.ACTIVE


@dataclass
class Authorization:
    id: int
    card_id: int
    account_id: int
    amount_cents: int
    merchant_name: str
    merchant_category: str = "other"
    hold_id: int | None = None
    status: AuthorizationStatus = AuthorizationStatus.HELD
    ledger_entry_id: int | None = None
    total_refunded_cents: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)

    def refundable_amount_cents(self) -> int:
        return self.amount_cents - self.total_refunded_cents
