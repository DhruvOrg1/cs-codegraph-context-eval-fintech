"""KYC verification HTTP routes."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from neobank.compliance.models import DocumentType
from neobank.compliance.service import ComplianceService, InvalidKYCTransitionError

router = APIRouter(prefix="/compliance/kyc", tags=["compliance"])


class SubmitDocumentRequest(BaseModel):
    document_type: DocumentType


class ScreenRequest(BaseModel):
    full_legal_name: str


def get_compliance_router(compliance: ComplianceService) -> APIRouter:
    @router.post("/{customer_id}/documents")
    def submit_document(customer_id: int, request: SubmitDocumentRequest):
        check = compliance.submit_document(customer_id, request.document_type)
        return {"status": check.status.value}

    @router.post("/{customer_id}/screen")
    def screen(customer_id: int, request: ScreenRequest):
        check = compliance.run_watchlist_screening(customer_id, request.full_legal_name)
        return {"watchlist_match_found": check.watchlist_match_found}

    @router.post("/{customer_id}/approve")
    def approve(customer_id: int):
        try:
            check = compliance.approve(customer_id)
        except InvalidKYCTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"status": check.status.value}

    @router.get("/{customer_id}/status")
    def get_status(customer_id: int):
        return {"status": compliance.get_status(customer_id).value}

    return router
