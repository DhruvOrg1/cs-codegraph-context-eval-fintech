import pytest

from neobank.compliance.models import DocumentType, KYCCheck
from neobank.compliance.service import ComplianceService, InvalidKYCTransitionError
from neobank.models.customer import KYCStatus


class FakeComplianceRepository:
    def __init__(self) -> None:
        self._checks: dict[int, KYCCheck] = {}
        self._next_id = 1

    def get_or_create_check(self, customer_id):
        if customer_id not in self._checks:
            self._checks[customer_id] = KYCCheck(id=self._next_id, customer_id=customer_id)
            self._next_id += 1
        return self._checks[customer_id]

    def update_check(self, check):
        self._checks[check.customer_id] = check

    def insert_sar(self, customer_id, reason):
        return None


@pytest.fixture
def compliance():
    return ComplianceService(FakeComplianceRepository())


def test_new_customer_starts_unverified(compliance):
    assert compliance.get_status(1) == KYCStatus.UNVERIFIED


def test_submitting_a_document_moves_to_pending(compliance):
    check = compliance.submit_document(1, DocumentType.GOVERNMENT_ID)
    assert check.status == KYCStatus.PENDING


def test_cannot_approve_without_all_required_documents(compliance):
    compliance.submit_document(1, DocumentType.GOVERNMENT_ID)
    with pytest.raises(InvalidKYCTransitionError):
        compliance.approve(1)


def test_cannot_approve_without_watchlist_screening(compliance):
    compliance.submit_document(1, DocumentType.GOVERNMENT_ID)
    compliance.submit_document(1, DocumentType.PROOF_OF_ADDRESS)
    with pytest.raises(InvalidKYCTransitionError):
        compliance.approve(1)


def test_full_happy_path_approval(compliance):
    compliance.submit_document(1, DocumentType.GOVERNMENT_ID)
    compliance.submit_document(1, DocumentType.PROOF_OF_ADDRESS)
    compliance.run_watchlist_screening(1, "ordinary customer name")
    check = compliance.approve(1)
    assert check.status == KYCStatus.VERIFIED


def test_watchlist_match_blocks_approval(compliance):
    compliance.submit_document(1, DocumentType.GOVERNMENT_ID)
    compliance.submit_document(1, DocumentType.PROOF_OF_ADDRESS)
    check = compliance.run_watchlist_screening(1, "John Doe Sanctioned Test")
    assert check.watchlist_match_found is True
    with pytest.raises(InvalidKYCTransitionError):
        compliance.approve(1)


def test_reject_sets_rejected_status(compliance):
    check = compliance.reject(1)
    assert check.status == KYCStatus.REJECTED


def test_cannot_submit_documents_once_verified(compliance):
    compliance.submit_document(1, DocumentType.GOVERNMENT_ID)
    compliance.submit_document(1, DocumentType.PROOF_OF_ADDRESS)
    compliance.run_watchlist_screening(1, "ordinary customer name")
    compliance.approve(1)
    with pytest.raises(InvalidKYCTransitionError):
        compliance.submit_document(1, DocumentType.SSN_VERIFICATION)
