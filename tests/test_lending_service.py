import pytest

from neobank.lending.models import AmortizationScheduleEntry, Loan, LoanStatus
from neobank.lending.service import LendingService
from neobank.lending.underwriting import generate_amortization_schedule
from neobank.ledger.posting_engine import PostingEngine
from neobank.ledger.service import LedgerService
from neobank.notifications.service import NotificationService
from tests.test_ledger_posting_engine import FakeLedgerRepository


class FakeLoanRepository:
    def __init__(self, loan: Loan, schedule: list[AmortizationScheduleEntry]) -> None:
        self._loan = loan
        self._schedule = schedule

    def get_by_id(self, loan_id):
        return self._loan

    def get_schedule(self, loan_id):
        return self._schedule

    def apply_principal_payment(self, loan_id, principal_cents):
        self._loan.outstanding_principal_cents = max(
            self._loan.outstanding_principal_cents - principal_cents, 0
        )

    def update_status(self, loan_id, status):
        self._loan.status = status


class FakeAccountService:
    def require_active_account(self, account_id):
        pass


@pytest.fixture
def setup():
    principal = 1_000_000
    annual_rate_bps = 1200
    term_months = 24
    schedule = generate_amortization_schedule(principal, annual_rate_bps, term_months)
    loan = Loan(
        id=1, customer_id=1, loan_account_id=10, principal_cents=principal,
        annual_rate_bps=annual_rate_bps, term_months=term_months,
        status=LoanStatus.DISBURSED, outstanding_principal_cents=principal,
    )
    ledger_repo = FakeLedgerRepository()
    ledger = LedgerService(ledger_repo, PostingEngine(ledger_repo))
    ledger.postings.post_deposit(account_id=10, amount_cents=principal, idempotency_key="seed_loan_account")

    lending = LendingService(
        FakeLoanRepository(loan, schedule), FakeAccountService(), ledger, NotificationService(),
    )
    return lending, loan


def test_early_payoff_quote_is_positive(setup):
    lending, loan = setup
    quote_cents = lending.quote_early_payoff(loan.id, as_of_month=12)
    assert quote_cents > 0


def test_pay_off_loan_early_marks_loan_paid_off(setup):
    lending, loan = setup
    lending.pay_off_loan_early(loan.id, deposit_account_id=1, as_of_month=12)
    assert loan.status == LoanStatus.PAID_OFF
