"""Card issuance and the authorize/capture/void lifecycle."""
from __future__ import annotations

import logging
from datetime import datetime

from neobank.accounts.service import AccountService
from neobank.cards.models import Authorization, AuthorizationStatus, Card, CardStatus
from neobank.cards.repository import CardRepository
from neobank.cards.rewards import RewardsLedger, calculate_cashback
from neobank.ledger.service import LedgerService
from neobank.notifications.service import NotificationService

logger = logging.getLogger("neobank.cards.service")

DEFAULT_DAILY_LIMIT_CENTS = 500_000


class CardNotActiveError(Exception):
    pass


class DailyLimitExceededError(Exception):
    pass


class RefundExceedsCapturedAmountError(Exception):
    pass


class CardService:
    def __init__(
        self, repository: CardRepository, accounts: AccountService, ledger: LedgerService,
        notifications: NotificationService, rewards: RewardsLedger | None = None,
    ) -> None:
        self._repository = repository
        self._accounts = accounts
        self._ledger = ledger
        self._notifications = notifications
        self._rewards = rewards or RewardsLedger()

    def issue_card(self, account_id: int, daily_limit_cents: int = DEFAULT_DAILY_LIMIT_CENTS) -> Card:
        self._accounts.require_active_account(account_id)
        card = self._repository.issue_card(account_id, daily_limit_cents)
        logger.info("card issued", extra={"account_id": account_id, "card_id": card.id})
        return card

    def freeze_card(self, card_id: int) -> None:
        self._repository.update_status(card_id, CardStatus.FROZEN)
        logger.info("card frozen", extra={"card_id": card_id})

    def cancel_card(self, card_id: int) -> None:
        self._repository.update_status(card_id, CardStatus.CANCELLED)
        logger.info("card cancelled", extra={"card_id": card_id})

    def set_spending_limit(self, card_id: int, daily_limit_cents: int) -> None:
        if daily_limit_cents <= 0:
            raise ValueError("daily_limit_cents must be positive")
        self._repository.update_daily_limit(card_id, daily_limit_cents)
        logger.info("card spending limit updated",
                    extra={"card_id": card_id, "daily_limit_cents": daily_limit_cents})

    def authorize_transaction(
        self, card_id: int, amount_cents: int, merchant_name: str, merchant_category: str = "other"
    ) -> Authorization:
        """Places an authorization hold for a card-present or
        card-not-present purchase. Does not post to the ledger -- that only
        happens when the merchant later captures the authorization."""
        card = self._repository.get_by_id(card_id)
        if card is None or not card.can_authorize():
            self._notifications.send_card_authorization_declined(
                card.account_id if card else 0, merchant_name
            )
            raise CardNotActiveError(f"Card {card_id} is not active")

        already_held = self._repository.sum_held_authorizations(card_id)
        if already_held + amount_cents > card.daily_limit_cents:
            self._notifications.send_card_authorization_declined(card.account_id, merchant_name)
            raise DailyLimitExceededError(
                f"Card {card_id} daily limit of {card.daily_limit_cents} cents exceeded "
                f"({already_held} already held, {amount_cents} requested)"
            )

        hold_id = self._accounts.place_hold(
            card.account_id, amount_cents, reason=f"Card authorization at {merchant_name}"
        )
        authorization = self._repository.insert_authorization(
            card_id, card.account_id, amount_cents, merchant_name, hold_id, merchant_category
        )
        logger.info(
            "card authorization held",
            extra={"card_id": card_id, "authorization_id": authorization.id,
                   "amount_cents": amount_cents, "merchant_name": merchant_name, "hold_id": hold_id},
        )
        return authorization

    def capture_authorization(self, authorization_id: int, final_amount_cents: int) -> None:
        """Settles a held authorization: posts the final captured amount
        to the ledger. `final_amount_cents` may differ from the original
        authorization amount (tips, partial shipments)."""
        authorization = self._repository.get_authorization(authorization_id)
        if authorization is None:
            raise ValueError(f"Unknown authorization {authorization_id}")

        entry = self._ledger.postings.post_card_capture(
            account_id=authorization.account_id, amount_cents=final_amount_cents,
            idempotency_key=f"card_capture_{authorization_id}",
            merchant_name=authorization.merchant_name,
        )
        self._repository.mark_authorization_captured(authorization_id, entry.id)
        if authorization.hold_id is not None:
            self._accounts.release_hold(authorization.hold_id)

        earning = calculate_cashback(final_amount_cents, authorization.merchant_category)
        self._rewards.accrue(authorization.account_id, earning)

        logger.info(
            "card authorization captured",
            extra={"authorization_id": authorization_id, "final_amount_cents": final_amount_cents,
                   "cashback_earned_cents": earning.earned_cents},
        )

    def pay_out_cashback(self, account_id: int) -> int:
        """Pays out an account's accrued cashback balance as a ledger
        deposit, if it has crossed the minimum payout threshold. Returns
        the amount paid out, in cents (0 if below threshold)."""
        if not self._rewards.is_eligible_for_payout(account_id):
            return 0
        payout_cents = self._rewards.clear_after_payout(account_id)
        today = datetime.utcnow().strftime("%Y-%m-%d")
        self._ledger.postings.post_deposit(
            account_id=account_id, amount_cents=payout_cents,
            idempotency_key=f"cashback_payout_{account_id}_{today}",
            description="Monthly cashback payout",
        )
        return payout_cents

    def refund_captured_authorization(self, authorization_id: int, refund_amount_cents: int) -> None:
        """Issues a refund (full or partial) for an already-captured
        purchase -- e.g. the customer returned one item from a
        multi-item order. `refund_amount_cents` may be less than the
        original captured amount; several partial refunds against the
        same authorization are allowed as long as their total never
        exceeds what was captured."""
        authorization = self._repository.get_authorization(authorization_id)
        if authorization is None:
            raise ValueError(f"Unknown authorization {authorization_id}")
        if authorization.status != AuthorizationStatus.CAPTURED:
            raise ValueError(
                f"Authorization {authorization_id} is {authorization.status.value}, not captured"
            )
        if refund_amount_cents > authorization.refundable_amount_cents():
            raise RefundExceedsCapturedAmountError(
                f"Cannot refund {refund_amount_cents} cents: only "
                f"{authorization.refundable_amount_cents()} cents remain refundable"
            )

        self._ledger.postings.post_reversal(
            original_entry_id=authorization.ledger_entry_id,
            idempotency_key=f"card_refund_{authorization_id}_{refund_amount_cents}",
        )
        new_total_refunded = authorization.total_refunded_cents + refund_amount_cents
        self._repository.record_refund(authorization_id, refund_amount_cents, new_total_refunded)

        self._notifications.send_card_refund_confirmation(authorization.account_id, refund_amount_cents)
        logger.info(
            "card authorization refunded",
            extra={"authorization_id": authorization_id, "refund_amount_cents": refund_amount_cents,
                   "total_refunded_cents": new_total_refunded},
        )

    def void_authorization(self, authorization_id: int) -> None:
        """Releases a held authorization without capturing it (the
        merchant cancelled the transaction, or the hold expired). Also
        releases the account hold placed at authorization time -- without
        this, the held funds would stay locked forever even though the
        transaction never settles."""
        authorization = self._repository.get_authorization(authorization_id)
        if authorization is None:
            raise ValueError(f"Unknown authorization {authorization_id}")
        self._repository.mark_authorization_voided(authorization_id)
        if authorization.hold_id is not None:
            self._accounts.release_hold(authorization.hold_id)
        logger.info("card authorization voided", extra={"authorization_id": authorization_id})
