from datetime import date

from neobank.accounts.models import Account, AccountType
from neobank.workers.interest_accrual_worker import InterestAccrualWorker


class FakeAccountRepository:
    def __init__(self, accounts: list[Account]) -> None:
        self._accounts = accounts

    def list_active_by_type(self, account_type):
        return [a for a in self._accounts if a.account_type == account_type]


class FakePostings:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def post_interest_accrual(self, account_id, amount_cents, idempotency_key, description=""):
        self.calls.append({"account_id": account_id, "amount_cents": amount_cents})


class FakeLedgerService:
    def __init__(self, balances: dict[int, int]) -> None:
        self._balances = balances
        self.postings = FakePostings()

    def get_balance(self, account_id):
        return self._balances.get(account_id, 0)


def test_accrues_interest_for_savings_accounts_with_positive_balance():
    accounts = [Account(id=1, customer_id=1, account_number="NB0000000001", account_type=AccountType.SAVINGS)]
    ledger = FakeLedgerService({1: 100_000_00})  # $100,000
    worker = InterestAccrualWorker(FakeAccountRepository(accounts), ledger)

    processed = worker.run_once(as_of=date(2026, 1, 1))

    assert processed == 1
    assert len(ledger.postings.calls) == 1
    assert ledger.postings.calls[0]["account_id"] == 1
    assert ledger.postings.calls[0]["amount_cents"] > 0


def test_skips_accounts_with_zero_balance():
    accounts = [Account(id=1, customer_id=1, account_number="NB0000000001", account_type=AccountType.SAVINGS)]
    ledger = FakeLedgerService({1: 0})
    worker = InterestAccrualWorker(FakeAccountRepository(accounts), ledger)

    processed = worker.run_once(as_of=date(2026, 1, 1))

    assert processed == 0
    assert ledger.postings.calls == []


def test_ignores_checking_accounts():
    accounts = [Account(id=1, customer_id=1, account_number="NB0000000001", account_type=AccountType.CHECKING)]
    ledger = FakeLedgerService({1: 100_000_00})
    worker = InterestAccrualWorker(FakeAccountRepository(accounts), ledger)

    processed = worker.run_once(as_of=date(2026, 1, 1))

    assert processed == 0
