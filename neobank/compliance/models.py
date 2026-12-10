"""KYC verification workflow models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from neobank.models.customer import KYCStatus

REQUIRED_DOCUMENT_TYPES = frozenset({"government_id", "proof_of_address"})


class DocumentType(str, Enum):
    GOVERNMENT_ID = "government_id"
    PROOF_OF_ADDRESS = "proof_of_address"
    SSN_VERIFICATION = "ssn_verification"


@dataclass
class KYCCheck:
    id: int
    customer_id: int
    submitted_document_types: set[str] = field(default_factory=set)
    watchlist_screened: bool = False
    watchlist_match_found: bool = False
    status: KYCStatus = KYCStatus.UNVERIFIED
    created_at: datetime = field(default_factory=datetime.utcnow)

    def has_all_required_documents(self) -> bool:
        return REQUIRED_DOCUMENT_TYPES.issubset(self.submitted_document_types)

    def is_eligible_for_approval(self) -> bool:
        return (
            self.has_all_required_documents()
            and self.watchlist_screened
            and not self.watchlist_match_found
        )


@dataclass
class SuspiciousActivityReport:
    id: int
    customer_id: int
    reason: str
    filed_at: datetime = field(default_factory=datetime.utcnow)
