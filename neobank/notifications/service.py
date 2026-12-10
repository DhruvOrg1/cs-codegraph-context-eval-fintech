"""Sends customer-facing alerts. Reference implementation logs only."""
from __future__ import annotations

import logging

logger = logging.getLogger("neobank.notifications")


class NotificationService:
    def send_transfer_confirmation(self, account_id: int, amount_cents: int) -> None:
        logger.info(
            "transfer confirmation sent",
            extra={"account_id": account_id, "amount_cents": amount_cents},
        )

    def send_fraud_alert(self, account_id: int, reason: str) -> None:
        logger.info(
            "fraud alert sent",
            extra={"account_id": account_id, "reason": reason},
        )

    def send_statement_ready(self, account_id: int, period: str) -> None:
        logger.info(
            "statement ready notice sent",
            extra={"account_id": account_id, "period": period},
        )

    def send_loan_decision(self, customer_id: int, approved: bool) -> None:
        logger.info(
            "loan decision notice sent",
            extra={"customer_id": customer_id, "approved": approved},
        )

    def send_card_authorization_declined(self, account_id: int, merchant_name: str) -> None:
        logger.info(
            "card authorization declined notice sent",
            extra={"account_id": account_id, "merchant_name": merchant_name},
        )

    def send_card_refund_confirmation(self, account_id: int, refund_amount_cents: int) -> None:
        logger.info(
            "card refund confirmation sent",
            extra={"account_id": account_id, "refund_amount_cents": refund_amount_cents},
        )
