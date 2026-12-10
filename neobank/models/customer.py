"""Customer model, shared across accounts, cards, lending, and compliance."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class KYCStatus(str, Enum):
    UNVERIFIED = "unverified"
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


@dataclass
class Customer:
    id: int
    full_name: str
    email: str
    date_of_birth: str
    country_code: str
    kyc_status: KYCStatus = KYCStatus.UNVERIFIED
    created_at: datetime = field(default_factory=datetime.utcnow)

    def is_eligible_for_banking_products(self) -> bool:
        """Lending, card issuance, and large transfers all require a fully
        verified customer; unverified or rejected customers may still hold
        a basic account."""
        return self.kyc_status == KYCStatus.VERIFIED
