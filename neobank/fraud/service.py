"""Evaluates transfers against the risk rules engine and manages the
resulting fraud cases."""
from __future__ import annotations

import logging
from datetime import datetime

from neobank.fraud.models import FraudCaseStatus
from neobank.fraud.repository import FraudRepository
from neobank.fraud.risk_rules import RiskDecision, RiskScorer, TransferRiskContext
from neobank.notifications.service import NotificationService

logger = logging.getLogger("neobank.fraud.service")


class FraudService:
    def __init__(
        self, repository: FraudRepository, notifications: NotificationService,
        scorer: RiskScorer | None = None,
    ) -> None:
        self._repository = repository
        self._notifications = notifications
        self._scorer = scorer or RiskScorer()

    def evaluate_transfer(
        self,
        from_account_id: int,
        to_account_id: int | None,
        amount_cents: int,
        is_external: bool = False,
        transfer_id: int | None = None,
        **context_overrides,
    ) -> RiskDecision:
        """Builds a risk context for this transfer and scores it. Fields
        not supplied by the caller (device fingerprint, recent transfer
        history, geolocation) default to values that fire no signal, since
        this reference implementation does not have a real historical
        activity store wired in; a production deployment would populate
        every field here from the account's real recent activity."""
        context = TransferRiskContext(
            account_id=from_account_id,
            amount_cents=amount_cents,
            is_external=is_external,
            is_new_payee=context_overrides.get("is_new_payee", False),
            transaction_country=context_overrides.get("transaction_country", "US"),
            account_home_country=context_overrides.get("account_home_country", "US"),
            known_device_fingerprint=context_overrides.get("known_device_fingerprint"),
            current_device_fingerprint=context_overrides.get("current_device_fingerprint"),
            days_since_last_account_activity=context_overrides.get("days_since_last_account_activity", 0),
            recent_transfer_timestamps=context_overrides.get("recent_transfer_timestamps", []),
            recent_transfer_amounts_cents=context_overrides.get("recent_transfer_amounts_cents", []),
            is_round_trip_of_recent_incoming=context_overrides.get("is_round_trip_of_recent_incoming", False),
            password_changed_in_last_24h=context_overrides.get("password_changed_in_last_24h", False),
            is_first_external_transfer=context_overrides.get("is_first_external_transfer", False),
            failed_authentication_attempts_today=context_overrides.get("failed_authentication_attempts_today", 0),
            ip_country=context_overrides.get("ip_country"),
            recent_payee_ids=context_overrides.get("recent_payee_ids", []),
            payee_id=to_account_id,
            now=context_overrides.get("now", datetime.utcnow()),
        )
        decision = self._scorer.score(context)

        if decision.signals:
            case = self._repository.insert_case(
                account_id=from_account_id, transfer_id=transfer_id,
                triggered_signals=[s.name for s in decision.signals], risk_score=decision.score,
            )
            if decision.is_blocked():
                self._notifications.send_fraud_alert(from_account_id, decision.reason())
                logger.warning("transfer blocked by fraud screening", extra={"case_id": case.id})
            else:
                logger.info("fraud case opened for review", extra={"case_id": case.id})

        return decision

    def resolve_case(self, case_id: int, confirmed_fraud: bool) -> None:
        status = FraudCaseStatus.CONFIRMED_FRAUD if confirmed_fraud else FraudCaseStatus.FALSE_POSITIVE
        self._repository.update_status(case_id, status)
        logger.info("fraud case resolved", extra={"case_id": case_id, "status": status.value})

    def list_open_cases(self):
        return self._repository.list_open_cases()
