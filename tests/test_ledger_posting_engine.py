import pytest

from neobank.ledger.models import Entry, Posting, PostingDirection
from neobank.ledger.posting_engine import InsufficientFundsError, PostingEngine


class FakeLedgerRepository:
    """An in-memory stand-in for LedgerRepository, used so these tests
    exercise the posting engine's real logic without needing a real
    database connection."""

    def __init__(self) -> None:
        self._entries: dict[int, Entry] = {}
        self._postings: list[Posting] = []
        self._next_entry_id = 1
        self._next_posting_id = 1

    def get_entry_by_idempotency_key(self, idempotency_key):
        for entry in self._entries.values():
            if entry.idempotency_key == idempotency_key:
                return entry
        return None

    def get_entry_by_id(self, entry_id):
        return self._entries.get(entry_id)

    def insert_entry(self, transaction_type, idempotency_key, description, postings):
        entry_id = self._next_entry_id
        self._next_entry_id += 1
        posting_objs = []
        for account_id, direction, amount_cents in postings:
            posting = Posting(
                id=self._next_posting_id, entry_id=entry_id, account_id=account_id,
                direction=direction, amount_cents=amount_cents,
            )
            self._next_posting_id += 1
            posting_objs.append(posting)
            self._postings.append(posting)
        entry = Entry(
            id=entry_id, transaction_type=transaction_type, idempotency_key=idempotency_key,
            description=description, postings=posting_objs,
        )
        self._entries[entry_id] = entry
        return entry

    def get_balance(self, account_id):
        return sum(p.signed_amount_cents() for p in self._postings if p.account_id == account_id)

    def list_postings_for_account(self, account_id, limit=100):
        return [p for p in self._postings if p.account_id == account_id][:limit]


@pytest.fixture
def engine():
    return PostingEngine(FakeLedgerRepository())


def test_deposit_increases_balance(engine):
    engine.post_deposit(account_id=1, amount_cents=1000, idempotency_key="dep1")
    assert engine.get_account_balance(1) == 1000


def test_withdrawal_decreases_balance(engine):
    engine.post_deposit(account_id=1, amount_cents=1000, idempotency_key="dep1")
    engine.post_withdrawal(account_id=1, amount_cents=400, idempotency_key="wd1")
    assert engine.get_account_balance(1) == 600


def test_withdrawal_rejects_insufficient_funds(engine):
    engine.post_deposit(account_id=1, amount_cents=100, idempotency_key="dep1")
    with pytest.raises(InsufficientFundsError):
        engine.post_withdrawal(account_id=1, amount_cents=200, idempotency_key="wd1")


def test_transfer_moves_money_between_accounts(engine):
    engine.post_deposit(account_id=1, amount_cents=1000, idempotency_key="dep1")
    engine.post_transfer(from_account_id=1, to_account_id=2, amount_cents=300, idempotency_key="tx1", channel="internal")
    assert engine.get_account_balance(1) == 700
    assert engine.get_account_balance(2) == 300


def test_transfer_to_self_raises():
    engine = PostingEngine(FakeLedgerRepository())
    with pytest.raises(ValueError):
        engine.post_transfer(from_account_id=1, to_account_id=1, amount_cents=100, idempotency_key="tx1", channel="internal")


def test_idempotent_replay_returns_same_entry(engine):
    first = engine.post_deposit(account_id=1, amount_cents=500, idempotency_key="dep1")
    second = engine.post_deposit(account_id=1, amount_cents=500, idempotency_key="dep1")
    assert first.id == second.id
    assert engine.get_account_balance(1) == 500  # not posted twice


def test_reversal_nets_original_entry_to_zero(engine):
    entry = engine.post_deposit(account_id=1, amount_cents=500, idempotency_key="dep1")
    engine.post_reversal(entry.id, idempotency_key="rev1")
    assert engine.get_account_balance(1) == 0


def test_every_posted_entry_is_balanced(engine):
    engine.post_deposit(account_id=1, amount_cents=500, idempotency_key="dep1")
    entry = engine.post_transfer(from_account_id=1, to_account_id=2, amount_cents=250, idempotency_key="tx1", channel="internal")
    PostingEngine.validate_entry_is_balanced(entry)  # should not raise


def test_loan_repayment_splits_principal_and_interest(engine):
    engine.post_loan_disbursement(
        loan_account_id=10, deposit_account_id=1, amount_cents=100_000, idempotency_key="disb1"
    )
    engine.post_loan_repayment(
        loan_account_id=10, deposit_account_id=1, principal_cents=800, interest_cents=200,
        idempotency_key="repay1",
    )
    # loan account started owing 100_000 (debit), repayment credits 1000 total
    assert engine.get_account_balance(10) == -100_000 + 1000


def test_reconcile_account_reports_mismatch(engine):
    engine.post_deposit(account_id=1, amount_cents=500, idempotency_key="dep1")
    report = engine.reconcile_account(1, expected_balance_cents=400)
    assert report["matches"] is False
    assert report["difference_cents"] == 100
