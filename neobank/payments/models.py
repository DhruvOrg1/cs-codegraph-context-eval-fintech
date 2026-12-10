"""Transfer models: the customer-facing request/state-machine wrapper
around a ledger transfer or an external wire/ACH movement."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class TransferType(str, Enum):
    INTERNAL = "internal"
    EXTERNAL_ACH = "external_ach"
    EXTERNAL_WIRE = "external_wire"


class TransferStatus(str, Enum):
    PENDING = "pending"
    SETTLED = "settled"
    FAILED = "failed"
    REVERSED = "reversed"


@dataclass
class Transfer:
    id: int
    transfer_type: TransferType
    from_account_id: int
    to_account_id: int | None
    external_routing_number: str | None
    amount_cents: int
    idempotency_key: str
    status: TransferStatus = TransferStatus.PENDING
    ledger_entry_id: int | None = None
    created_at: datetime = field(default_factory=datetime.utcnow)

    def can_be_reversed(self) -> bool:
        return self.status == TransferStatus.SETTLED
