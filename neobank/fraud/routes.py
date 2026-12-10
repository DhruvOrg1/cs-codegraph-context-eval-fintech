"""Fraud case management HTTP routes."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from neobank.fraud.risk_rules import RiskScorer
from neobank.fraud.service import FraudService

router = APIRouter(prefix="/fraud", tags=["fraud"])


class ResolveCaseRequest(BaseModel):
    confirmed_fraud: bool


def get_fraud_router(fraud: FraudService) -> APIRouter:
    @router.get("/cases")
    def list_open_cases():
        cases = fraud.list_open_cases()
        return {"cases": [{"case_id": c.id, "risk_score": c.risk_score} for c in cases]}

    @router.get("/rules")
    def list_active_rules():
        """Lets fraud-ops audit the complete, current rule set without
        reading source code -- see risk_rules.py's module docstring."""
        return {"rules": RiskScorer.list_active_rules()}

    @router.post("/cases/{case_id}/resolve")
    def resolve_case(case_id: int, request: ResolveCaseRequest):
        fraud.resolve_case(case_id, request.confirmed_fraud)
        return {"ok": True}

    return router
