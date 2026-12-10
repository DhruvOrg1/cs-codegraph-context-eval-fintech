"""Admin action audit trail models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class AuditAction(str, Enum):
    ACCOUNT_FROZEN = "account_frozen"
    ACCOUNT_CLOSED = "account_closed"
    CARD_LIMIT_OVERRIDE = "card_limit_override"
    LOAN_MANUAL_APPROVAL = "loan_manual_approval"
    FRAUD_CASE_RESOLVED = "fraud_case_resolved"
    KYC_MANUAL_OVERRIDE = "kyc_manual_override"
    TRANSFER_REVERSED = "transfer_reversed"


@dataclass
class AuditLogEntry:
    id: int
    actor_email: str
    action: AuditAction
    target_type: str
    target_id: int
    details: str = ""
    created_at: datetime = field(default_factory=datetime.utcnow)
