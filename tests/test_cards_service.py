import pytest

from neobank.accounts.models import Account, AccountStatus, AccountType
from neobank.cards.models import AuthorizationStatus, Card, CardStatus
from neobank.cards.service import CardNotActiveError, CardService, DailyLimitExceededError
from neobank.ledger.posting_engine import PostingEngine
from neobank.ledger.service import LedgerService
from neobank.notifications.service import NotificationService
from tests.test_ledger_posting_engine import FakeLedgerRepository


class FakeCardRepository:
    def __init__(self) -> None:
        self._cards: dict[int, Card] = {}
        self._authorizations: dict[int, object] = {}
        self._next_card_id = 1
        self._next_auth_id = 1

    def issue_card(self, account_id, daily_limit_cents):
        card = Card(id=self._next_card_id, account_id=account_id, last_four="1234", daily_limit_cents=daily_limit_cents)
        self._cards[card.id] = card
        self._next_card_id += 1
        return card

    def get_by_id(self, card_id):
        return self._cards.get(card_id)

    def update_status(self, card_id, status):
        self._cards[card_id].status = status

    def update_daily_limit(self, card_id, daily_limit_cents):
        self._cards[card_id].daily_limit_cents = daily_limit_cents

    def insert_authorization(self, card_id, account_id, amount_cents, merchant_name, hold_id, merchant_category="other"):
        from neobank.cards.models import Authorization

        auth = Authorization(
            id=self._next_auth_id, card_id=card_id, account_id=account_id, amount_cents=amount_cents,
            merchant_name=merchant_name, merchant_category=merchant_category, hold_id=hold_id,
        )
        self._authorizations[auth.id] = auth
        self._next_auth_id += 1
        return auth

    def get_authorization(self, authorization_id):
        return self._authorizations.get(authorization_id)

    def mark_authorization_captured(self, authorization_id, ledger_entry_id):
        auth = self._authorizations[authorization_id]
        auth.status = AuthorizationStatus.CAPTURED
        auth.ledger_entry_id = ledger_entry_id

    def mark_authorization_voided(self, authorization_id):
        self._authorizations[authorization_id].status = AuthorizationStatus.VOIDED

    def record_refund(self, authorization_id, refund_amount_cents, new_total_refunded_cents):
        auth = self._authorizations[authorization_id]
        auth.total_refunded_cents = new_total_refunded_cents
        if new_total_refunded_cents >= auth.amount_cents:
            auth.status = AuthorizationStatus.REFUNDED

    def sum_held_authorizations(self, card_id):
        return sum(
            a.amount_cents for a in self._authorizations.values()
            if a.card_id == card_id and a.status == AuthorizationStatus.HELD
        )


class FakeAccountService:
    def __init__(self, account: Account) -> None:
        self._account = account
        self._holds: dict[int, int] = {}
        self._next_hold_id = 1

    def require_active_account(self, account_id):
        if self._account.status != AccountStatus.ACTIVE:
            raise ValueError("not active")
        return self._account

    def place_hold(self, account_id, amount_cents, reason):
        hold_id = self._next_hold_id
        self._holds[hold_id] = amount_cents
        self._next_hold_id += 1
        return hold_id

    def release_hold(self, hold_id):
        self._holds.pop(hold_id, None)

    def active_hold_count(self):
        return len(self._holds)


@pytest.fixture
def setup():
    account = Account(id=1, customer_id=1, account_number="NB0000000001", account_type=AccountType.CHECKING)
    ledger_repo = FakeLedgerRepository()
    ledger = LedgerService(ledger_repo, PostingEngine(ledger_repo))
    ledger.postings.post_deposit(account_id=1, amount_cents=5_000_00, idempotency_key="seed1")

    accounts = FakeAccountService(account)
    cards = CardService(FakeCardRepository(), accounts, ledger, NotificationService())
    card = cards.issue_card(account_id=1, daily_limit_cents=1_000_00)
    return cards, accounts, ledger, card


def test_authorize_places_a_hold(setup):
    cards, accounts, ledger, card = setup
    cards.authorize_transaction(card.id, 50_00, "Coffee Shop")
    assert accounts.active_hold_count() == 1


def test_authorize_rejects_over_daily_limit(setup):
    cards, accounts, ledger, card = setup
    with pytest.raises(DailyLimitExceededError):
        cards.authorize_transaction(card.id, 2_000_00, "Electronics Store")


def test_authorize_rejects_frozen_card(setup):
    cards, accounts, ledger, card = setup
    cards.freeze_card(card.id)
    with pytest.raises(CardNotActiveError):
        cards.authorize_transaction(card.id, 10_00, "Coffee Shop")


def test_capture_posts_to_ledger_and_releases_hold(setup):
    cards, accounts, ledger, card = setup
    authorization = cards.authorize_transaction(card.id, 50_00, "Groceries Store", "groceries")
    cards.capture_authorization(authorization.id, final_amount_cents=48_00)
    assert ledger.get_balance(1) == 5_000_00 - 48_00
    assert accounts.active_hold_count() == 0


def test_capture_earns_cashback(setup):
    cards, accounts, ledger, card = setup
    authorization = cards.authorize_transaction(card.id, 100_00, "Groceries Store", "groceries")
    cards.capture_authorization(authorization.id, final_amount_cents=100_00)
    paid_cents = cards.pay_out_cashback(1)
    assert paid_cents == 300  # 3% of 10000 cents


def test_full_refund_reverses_captured_amount(setup):
    cards, accounts, ledger, card = setup
    authorization = cards.authorize_transaction(card.id, 50_00, "Electronics Store")
    cards.capture_authorization(authorization.id, final_amount_cents=50_00)
    assert ledger.get_balance(1) == 5_000_00 - 50_00

    cards.refund_captured_authorization(authorization.id, refund_amount_cents=50_00)
    assert ledger.get_balance(1) == 5_000_00


def test_void_releases_hold_without_posting(setup):
    cards, accounts, ledger, card = setup
    authorization = cards.authorize_transaction(card.id, 50_00, "Coffee Shop")
    cards.void_authorization(authorization.id)
    assert ledger.get_balance(1) == 5_000_00  # untouched
    assert accounts.active_hold_count() == 0
