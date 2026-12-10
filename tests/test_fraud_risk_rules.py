from datetime import datetime, timedelta

from neobank.fraud.models import RiskDecisionAction
from neobank.fraud.risk_rules import RiskScorer, TransferRiskContext


def _base_context(**overrides) -> TransferRiskContext:
    defaults = dict(
        account_id=1, amount_cents=5_000, is_external=False, is_new_payee=False,
        transaction_country="US", account_home_country="US", known_device_fingerprint="dev-1",
        current_device_fingerprint="dev-1", days_since_last_account_activity=0,
    )
    defaults.update(overrides)
    return TransferRiskContext(**defaults)


def test_clean_transfer_is_allowed():
    decision = RiskScorer().score(_base_context())
    assert decision.action == RiskDecisionAction.ALLOW
    assert decision.signals == []


def test_large_amount_triggers_signal():
    decision = RiskScorer().score(_base_context(amount_cents=15_000_00))
    names = [s.name for s in decision.signals]
    assert "large_amount" in names


def test_geo_mismatch_triggers_signal():
    decision = RiskScorer().score(_base_context(transaction_country="FR", account_home_country="US"))
    assert any(s.name == "geo_mismatch" for s in decision.signals)


def test_device_mismatch_triggers_signal():
    decision = RiskScorer().score(
        _base_context(known_device_fingerprint="dev-1", current_device_fingerprint="dev-2")
    )
    assert any(s.name == "device_fingerprint_mismatch" for s in decision.signals)


def test_no_device_mismatch_signal_when_no_known_device():
    decision = RiskScorer().score(
        _base_context(known_device_fingerprint=None, current_device_fingerprint="dev-2")
    )
    assert not any(s.name == "device_fingerprint_mismatch" for s in decision.signals)


def test_velocity_check_triggers_on_many_recent_transfers():
    now = datetime.utcnow()
    recent = [now - timedelta(minutes=i) for i in range(5)]
    decision = RiskScorer().score(_base_context(recent_transfer_timestamps=recent, now=now))
    assert any(s.name == "velocity" for s in decision.signals)


def test_structuring_check_triggers_on_near_threshold_amounts():
    decision = RiskScorer().score(
        _base_context(recent_transfer_amounts_cents=[9_500_00, 9_600_00, 9_700_00])
    )
    assert any(s.name == "structuring" for s in decision.signals)


def test_high_risk_country_triggers_signal():
    decision = RiskScorer().score(_base_context(transaction_country="IR"))
    assert any(s.name == "high_risk_country" for s in decision.signals)


def test_account_takeover_pattern_requires_both_conditions():
    decision = RiskScorer().score(
        _base_context(
            password_changed_in_last_24h=True, known_device_fingerprint="dev-1",
            current_device_fingerprint="dev-2",
        )
    )
    assert any(s.name == "account_takeover_pattern" for s in decision.signals)


def test_account_takeover_pattern_does_not_fire_alone():
    decision = RiskScorer().score(_base_context(password_changed_in_last_24h=True))
    assert not any(s.name == "account_takeover_pattern" for s in decision.signals)


def test_high_combined_score_results_in_block():
    decision = RiskScorer().score(
        _base_context(
            amount_cents=20_000_00, transaction_country="IR",
            password_changed_in_last_24h=True, known_device_fingerprint="dev-1",
            current_device_fingerprint="dev-2",
        )
    )
    assert decision.action == RiskDecisionAction.BLOCK
    assert decision.is_blocked() is True


def test_explain_includes_every_triggered_signal():
    decision = RiskScorer().score(_base_context(transaction_country="IR"))
    explanation = RiskScorer.explain(decision)
    assert explanation["action"] == decision.action.value
    assert len(explanation["signals"]) == len(decision.signals)


def test_concentrated_single_payee_triggers_with_enough_history():
    decision = RiskScorer().score(
        _base_context(payee_id=99, recent_payee_ids=[99, 99, 99, 99, 42])
    )
    assert any(s.name == "concentrated_single_payee" for s in decision.signals)


def test_repeated_failed_authentication_triggers_signal():
    decision = RiskScorer().score(_base_context(failed_authentication_attempts_today=4))
    assert any(s.name == "repeated_failed_authentication" for s in decision.signals)


def test_new_device_high_value_triggers_with_no_known_fingerprint():
    decision = RiskScorer().score(
        _base_context(known_device_fingerprint=None, current_device_fingerprint="dev-9", amount_cents=6_000_00)
    )
    assert any(s.name == "new_device_high_value" for s in decision.signals)


def test_new_device_high_value_does_not_fire_for_known_device():
    decision = RiskScorer().score(
        _base_context(known_device_fingerprint="dev-1", current_device_fingerprint="dev-1", amount_cents=6_000_00)
    )
    assert not any(s.name == "new_device_high_value" for s in decision.signals)
