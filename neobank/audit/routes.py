"""Audit log HTTP routes (read-only; entries are written by other services)."""
from __future__ import annotations

from fastapi import APIRouter

from neobank.audit.service import AuditService

router = APIRouter(prefix="/audit", tags=["audit"])


def get_audit_router(audit: AuditService) -> APIRouter:
    @router.get("/{target_type}/{target_id}")
    def get_history(target_type: str, target_id: int):
        entries = audit.history_for(target_type, target_id)
        return {
            "entries": [
                {"actor_email": e.actor_email, "action": e.action.value, "details": e.details}
                for e in entries
            ]
        }

    return router
