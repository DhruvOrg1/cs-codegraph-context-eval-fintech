import pytest

from neobank.accounts.models import Account, AccountStatus, AccountType
from neobank.accounts.service import AccountNotActiveError, AccountService
from neobank.ledger.posting_engine import PostingEngine
from neobank.ledger.service import LedgerService
from neobank.notifications.service import NotificationService
from neobank.payments.models import TransferStatus
from neobank.payments.service import TransferRejectedError, TransferService
from tests.test_ledger_posting_engine import FakeLedgerRepository


class FakeAccountRepository:
    def __init__(self, accounts: dict[int, Account]) -> None:
        self._accounts = accounts
        self._holds: dict[int, int] = {}

    def get_by_id(self, account_id):
        return self._accounts.get(account_id)

    def list_active_holds(self, account_id):
        return []

    def insert_hold(self, account_id, amount_cents, reason):
        raise NotImplementedError

    def release_hold(self, hold_id):
        pass


class FakeAccountService:
    """A minimal stand-in that only implements what TransferService uses."""

    def __init__(self, accounts: dict[int, Account]) -> None:
        self._accounts = accounts

    def require_active_account(self, account_id, action_description=""):
        account = self._accounts.get(account_id)
        if account is None or account.status != AccountStatus.ACTIVE:
            raise ValueError(f"Account {account_id} not active")
        return account


class FakeTransferRepository:
    def __init__(self) -> None:
        self._by_id = {}
        self._by_key = {}
        self._next_id = 1

    def get_by_idempotency_key(self, key):
        return self._by_key.get(key)

    def insert_transfer(self, transfer_type, from_account_id, to_account_id, external_routing_number, amount_cents, idempotency_key):
        from neobank.payments.models import Transfer

        transfer = Transfer(
            id=self._next_id, transfer_type=transfer_type, from_account_id=from_account_id,
            to_account_id=to_account_id, external_routing_number=external_routing_number,
            amount_cents=amount_cents, idempotency_key=idempotency_key,
        )
        self._next_id += 1
        self._by_id[transfer.id] = transfer
        self._by_key[idempotency_key] = transfer
        return transfer

    def mark_settled(self, transfer_id, ledger_entry_id):
        self._by_id[transfer_id].status = TransferStatus.SETTLED
        self._by_id[transfer_id].ledger_entry_id = ledger_entry_id

    def mark_failed(self, transfer_id):
        self._by_id[transfer_id].status = TransferStatus.FAILED

    def mark_reversed(self, transfer_id):
        self._by_id[transfer_id].status = TransferStatus.REVERSED

    def get_by_id(self, transfer_id):
        return self._by_id.get(transfer_id)


@pytest.fixture
def setup():
    accounts = {
        1: Account(id=1, customer_id=1, account_number="NB0000000001", account_type=AccountType.CHECKING),
        2: Account(id=2, customer_id=2, account_number="NB0000000002", account_type=AccountType.CHECKING),
    }
    ledger_repo = FakeLedgerRepository()
    posting_engine = PostingEngine(ledger_repo)
    ledger = LedgerService(ledger_repo, posting_engine)
    ledger.postings.post_deposit(account_id=1, amount_cents=10_000_00, idempotency_key="seed1")

    payments = TransferService(
        FakeTransferRepository(), FakeAccountService(accounts), ledger, NotificationService(),
    )
    return payments, ledger


def test_internal_transfer_settles_and_moves_money(setup):
    payments, ledger = setup
    transfer = payments.initiate_internal_transfer(
        from_account_id=1, to_account_id=2, amount_cents=2_000_00, idempotency_key="tx1"
    )
    assert transfer.status == TransferStatus.SETTLED
    assert ledger.get_balance(1) == 8_000_00
    assert ledger.get_balance(2) == 2_000_00


def test_idempotent_internal_transfer_replay(setup):
    payments, ledger = setup
    first = payments.initiate_internal_transfer(1, 2, 2_000_00, "tx1")
    second = payments.initiate_internal_transfer(1, 2, 2_000_00, "tx1")
    assert first.id == second.id
    assert ledger.get_balance(2) == 2_000_00  # not moved twice


def test_frozen_account_error_names_the_attempted_action():
    accounts_repo = FakeAccountRepository({
        1: Account(id=1, customer_id=1, account_number="NB0000000001",
                   account_type=AccountType.CHECKING, status=AccountStatus.FROZEN),
        2: Account(id=2, customer_id=2, account_number="NB0000000002", account_type=AccountType.CHECKING),
    })
    ledger_repo = FakeLedgerRepository()
    ledger = LedgerService(ledger_repo, PostingEngine(ledger_repo))
    account_service = AccountService(accounts_repo, ledger)
    payments = TransferService(
        FakeTransferRepository(), account_service, ledger, NotificationService(),
    )
    with pytest.raises(AccountNotActiveError, match="internal transfer"):
        payments.initiate_internal_transfer(1, 2, 1_000_00, "tx1")


def test_transfer_blocked_by_fraud_screening(setup):
    payments, ledger = setup

    class AlwaysBlockFraudService:
        def evaluate_transfer(self, **kwargs):
            class Decision:
                def is_blocked(self_inner):
                    return True
                reason = "test block"
            return Decision()

    payments.set_fraud_service(AlwaysBlockFraudService())
    with pytest.raises(TransferRejectedError):
        payments.initiate_internal_transfer(1, 2, 1_000_00, "tx2")
    assert ledger.get_balance(2) == 0  # never settled
