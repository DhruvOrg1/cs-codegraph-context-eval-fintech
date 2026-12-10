"""KYC verification workflow as an explicit state machine.

A customer moves UNVERIFIED -> PENDING (once any document is submitted) ->
VERIFIED (once every required document is submitted and watchlist screening
comes back clear) or REJECTED (watchlist match, or manual rejection).
"""
from __future__ import annotations

import logging

from neobank.compliance.aml_monitoring import AmlFlag, AmlMonitor
from neobank.compliance.models import DocumentType, KYCCheck
from neobank.compliance.repository import ComplianceRepository
from neobank.models.customer import KYCStatus

logger = logging.getLogger("neobank.compliance.service")

# Synthetic watchlist of illustrative names only -- never a real sanctions
# or watchlist data source.
_SYNTHETIC_WATCHLIST_NAMES = {"john doe sanctioned test", "jane smith sanctioned test"}


class InvalidKYCTransitionError(Exception):
    pass


class ComplianceService:
    def __init__(self, repository: ComplianceRepository, aml_monitor: AmlMonitor | None = None) -> None:
        self._repository = repository
        self._aml_monitor = aml_monitor or AmlMonitor()

    def screen_transaction_for_aml(
        self, account_id: int, amount_cents: int, same_day_amounts_cents: list[int]
    ) -> list[AmlFlag]:
        """Called alongside (not instead of) fraud screening for every
        transfer -- AML reporting obligations exist regardless of whether
        a transaction looks fraudulent."""
        flags = self._aml_monitor.evaluate_transaction(account_id, amount_cents, same_day_amounts_cents)
        for flag in flags:
            self.file_suspicious_activity_report(account_id, flag.reason)
        return flags

    def submit_document(self, customer_id: int, document_type: DocumentType) -> KYCCheck:
        check = self._repository.get_or_create_check(customer_id)
        if check.status == KYCStatus.VERIFIED:
            raise InvalidKYCTransitionError(f"Customer {customer_id} is already verified")
        check.submitted_document_types.add(document_type.value)
        if check.status == KYCStatus.UNVERIFIED:
            check.status = KYCStatus.PENDING
        self._repository.update_check(check)
        logger.info(
            "KYC document submitted",
            extra={"customer_id": customer_id, "document_type": document_type.value},
        )
        return check

    def run_watchlist_screening(self, customer_id: int, full_legal_name: str) -> KYCCheck:
        check = self._repository.get_or_create_check(customer_id)
        match_found = full_legal_name.strip().lower() in _SYNTHETIC_WATCHLIST_NAMES
        check.watchlist_screened = True
        check.watchlist_match_found = match_found
        self._repository.update_check(check)
        if match_found:
            logger.warning("watchlist match found", extra={"customer_id": customer_id})
        return check

    def approve(self, customer_id: int) -> KYCCheck:
        check = self._repository.get_or_create_check(customer_id)
        if not check.is_eligible_for_approval():
            raise InvalidKYCTransitionError(
                f"Customer {customer_id} is not eligible for approval: "
                f"documents_complete={check.has_all_required_documents()}, "
                f"watchlist_screened={check.watchlist_screened}, "
                f"watchlist_match_found={check.watchlist_match_found}"
            )
        check.status = KYCStatus.VERIFIED
        self._repository.update_check(check)
        logger.info("KYC approved", extra={"customer_id": customer_id})
        return check

    def reject(self, customer_id: int) -> KYCCheck:
        check = self._repository.get_or_create_check(customer_id)
        check.status = KYCStatus.REJECTED
        self._repository.update_check(check)
        logger.info("KYC rejected", extra={"customer_id": customer_id})
        return check

    def get_status(self, customer_id: int) -> KYCStatus:
        return self._repository.get_or_create_check(customer_id).status

    def file_suspicious_activity_report(self, customer_id: int, reason: str) -> None:
        """Records that a SAR would be filed with the relevant regulator.
        This reference implementation only logs and stores the record --
        it does not actually transmit anything to a regulatory body."""
        self._repository.insert_sar(customer_id, reason)
        logger.warning(
            "suspicious activity report filed (reference implementation: not actually transmitted)",
            extra={"customer_id": customer_id, "reason": reason},
        )
