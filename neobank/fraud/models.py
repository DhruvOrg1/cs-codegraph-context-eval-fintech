"""Fraud case and risk-signal models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class FraudCaseStatus(str, Enum):
    OPEN = "open"
    CONFIRMED_FRAUD = "confirmed_fraud"
    FALSE_POSITIVE = "false_positive"


class RiskDecisionAction(str, Enum):
    ALLOW = "allow"
    REVIEW = "review"
    BLOCK = "block"


@dataclass
class FraudCase:
    id: int
    account_id: int
    transfer_id: int | None
    triggered_signals: list[str]
    risk_score: int
    status: FraudCaseStatus = FraudCaseStatus.OPEN
    created_at: datetime = field(default_factory=datetime.utcnow)
