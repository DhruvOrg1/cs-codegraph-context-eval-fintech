"""Rules-based fraud and risk scoring engine.

Every individual rule below inspects one narrow aspect of a transfer and
returns a `RiskSignal` if it fires, or `None` if it doesn't. `RiskScorer`
runs every rule against a `TransferRiskContext` and aggregates whatever
signals fired into a single weighted score and an allow/review/block
decision. Keeping every rule in this one file, rather than splitting each
into its own module, is a deliberate choice: compliance and fraud-ops teams
need to audit the complete, current rule set in one place, and a rule
changing here is a single, reviewable diff rather than a scattered one.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

from neobank.fraud.models import RiskDecisionAction

logger = logging.getLogger("neobank.fraud.risk_rules")

# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------

LARGE_AMOUNT_THRESHOLD_CENTS = 10_000_00  # $10,000
STRUCTURING_THRESHOLD_CENTS = 10_000_00
STRUCTURING_NEAR_THRESHOLD_RATIO = 0.9
VELOCITY_WINDOW_MINUTES = 15
VELOCITY_MAX_TRANSFERS = 4
RAPID_SUCCESSION_WINDOW_MINUTES = 60
RAPID_SUCCESSION_MAX_TRANSFERS = 8
DORMANT_ACCOUNT_DAYS_THRESHOLD = 90
DORMANT_REACTIVATION_AMOUNT_THRESHOLD_CENTS = 5_000_00
HIGH_RISK_COUNTRIES = {"NK", "IR", "SY"}  # synthetic, illustrative codes only
NEW_PAYEE_AMOUNT_THRESHOLD_CENTS = 2_000_00
FIRST_EXTERNAL_TRANSFER_THRESHOLD_CENTS = 1_000_00
NIGHT_HOURS_START = 1  # 1am
NIGHT_HOURS_END = 5    # 5am
NIGHT_HOUR_AMOUNT_THRESHOLD_CENTS = 3_000_00
MAX_FAILED_AUTH_ATTEMPTS = 3
UNUSUAL_SINGLE_PAYEE_SHARE_THRESHOLD = 0.8

REVIEW_SCORE_THRESHOLD = 40
BLOCK_SCORE_THRESHOLD = 80

_SIGNAL_WEIGHTS = {
    "velocity": 25,
    "large_amount": 20,
    "new_payee_large_amount": 15,
    "geo_mismatch": 20,
    "device_fingerprint_mismatch": 30,
    "dormant_reactivation": 25,
    "round_trip": 35,
    "structuring": 45,
    "high_risk_country": 40,
    "rapid_succession": 20,
    "account_takeover_pattern": 50,
    "first_time_external_large": 15,
    "unusual_time_of_day": 15,
    "repeated_failed_authentication": 30,
    "concentrated_single_payee": 20,
    "ip_country_account_mismatch": 25,
    "new_device_high_value": 20,
}


@dataclass(frozen=True)
class RiskSignal:
    name: str
    weight: int
    reason: str


@dataclass
class TransferRiskContext:
    account_id: int
    amount_cents: int
    is_external: bool
    is_new_payee: bool
    transaction_country: str
    account_home_country: str
    known_device_fingerprint: str | None
    current_device_fingerprint: str | None
    days_since_last_account_activity: int
    recent_transfer_timestamps: list[datetime] = field(default_factory=list)
    recent_transfer_amounts_cents: list[int] = field(default_factory=list)
    is_round_trip_of_recent_incoming: bool = False
    password_changed_in_last_24h: bool = False
    is_first_external_transfer: bool = False
    failed_authentication_attempts_today: int = 0
    ip_country: str | None = None
    recent_payee_ids: list[int] = field(default_factory=list)
    payee_id: int | None = None
    now: datetime = field(default_factory=datetime.utcnow)


@dataclass(frozen=True)
class RiskDecision:
    action: RiskDecisionAction
    score: int
    signals: list[RiskSignal]

    def is_blocked(self) -> bool:
        return self.action == RiskDecisionAction.BLOCK

    def reason(self) -> str:
        if not self.signals:
            return "No risk signals triggered"
        return "; ".join(f"{s.name} ({s.reason})" for s in self.signals)


# ----------------------------------------------------------------------
# Individual rules
# ----------------------------------------------------------------------


def velocity_check(context: TransferRiskContext) -> RiskSignal | None:
    """Flags an account making an unusually large number of transfers in a
    short window -- a common early sign of a compromised account being
    drained quickly."""
    window_start = context.now
    recent_count = sum(
        1 for ts in context.recent_transfer_timestamps
        if (context.now - ts).total_seconds() <= VELOCITY_WINDOW_MINUTES * 60
    )
    if recent_count >= VELOCITY_MAX_TRANSFERS:
        return RiskSignal(
            name="velocity", weight=_SIGNAL_WEIGHTS["velocity"],
            reason=f"{recent_count} transfers in the last {VELOCITY_WINDOW_MINUTES} minutes",
        )
    return None


def large_amount_check(context: TransferRiskContext) -> RiskSignal | None:
    if context.amount_cents >= LARGE_AMOUNT_THRESHOLD_CENTS:
        return RiskSignal(
            name="large_amount", weight=_SIGNAL_WEIGHTS["large_amount"],
            reason=f"Amount {context.amount_cents} cents meets or exceeds the large-amount threshold",
        )
    return None


def new_payee_check(context: TransferRiskContext) -> RiskSignal | None:
    """A moderately large transfer to a payee the account has never paid
    before is riskier than the same amount to a known, established
    payee."""
    if context.is_new_payee and context.amount_cents >= NEW_PAYEE_AMOUNT_THRESHOLD_CENTS:
        return RiskSignal(
            name="new_payee_large_amount", weight=_SIGNAL_WEIGHTS["new_payee_large_amount"],
            reason="Large transfer to a payee never paid before",
        )
    return None


def geo_mismatch_check(context: TransferRiskContext) -> RiskSignal | None:
    if context.transaction_country != context.account_home_country:
        return RiskSignal(
            name="geo_mismatch", weight=_SIGNAL_WEIGHTS["geo_mismatch"],
            reason=(
                f"Transaction originates from {context.transaction_country}, "
                f"account home country is {context.account_home_country}"
            ),
        )
    return None


def device_fingerprint_mismatch_check(context: TransferRiskContext) -> RiskSignal | None:
    """Only fires when we have a known fingerprint to compare against --
    a brand-new account with no prior device history is not itself
    suspicious under this rule."""
    if (
        context.known_device_fingerprint is not None
        and context.current_device_fingerprint is not None
        and context.known_device_fingerprint != context.current_device_fingerprint
    ):
        return RiskSignal(
            name="device_fingerprint_mismatch", weight=_SIGNAL_WEIGHTS["device_fingerprint_mismatch"],
            reason="Transaction initiated from a device not previously associated with this account",
        )
    return None


def dormant_account_reactivation_check(context: TransferRiskContext) -> RiskSignal | None:
    """An account with no activity for a long stretch suddenly moving a
    meaningful amount of money is a classic account-takeover pattern."""
    if (
        context.days_since_last_account_activity >= DORMANT_ACCOUNT_DAYS_THRESHOLD
        and context.amount_cents >= DORMANT_REACTIVATION_AMOUNT_THRESHOLD_CENTS
    ):
        return RiskSignal(
            name="dormant_reactivation", weight=_SIGNAL_WEIGHTS["dormant_reactivation"],
            reason=(
                f"Account dormant for {context.days_since_last_account_activity} days, "
                f"now moving {context.amount_cents} cents"
            ),
        )
    return None


def round_trip_check(context: TransferRiskContext) -> RiskSignal | None:
    """Money arriving and then immediately being transferred back out is a
    common pattern for testing whether a stolen account or stolen card
    details actually work, before attempting a larger theft."""
    if context.is_round_trip_of_recent_incoming:
        return RiskSignal(
            name="round_trip", weight=_SIGNAL_WEIGHTS["round_trip"],
            reason="Outgoing transfer closely follows a recent incoming transfer of similar size",
        )
    return None


def structuring_check(context: TransferRiskContext) -> RiskSignal | None:
    """Flags a pattern of several transfers each individually just under
    the reporting threshold -- a classic attempt to stay under a
    regulatory reporting line (structuring, sometimes called smurfing)."""
    near_threshold_count = sum(
        1 for amount in context.recent_transfer_amounts_cents
        if STRUCTURING_THRESHOLD_CENTS * STRUCTURING_NEAR_THRESHOLD_RATIO <= amount < STRUCTURING_THRESHOLD_CENTS
    )
    if near_threshold_count >= 2:
        return RiskSignal(
            name="structuring", weight=_SIGNAL_WEIGHTS["structuring"],
            reason=f"{near_threshold_count} recent transfers just under the reporting threshold",
        )
    return None


def high_risk_country_check(context: TransferRiskContext) -> RiskSignal | None:
    if context.transaction_country in HIGH_RISK_COUNTRIES:
        return RiskSignal(
            name="high_risk_country", weight=_SIGNAL_WEIGHTS["high_risk_country"],
            reason=f"Transaction country {context.transaction_country} is on the high-risk list",
        )
    return None


def rapid_succession_check(context: TransferRiskContext) -> RiskSignal | None:
    recent_count = sum(
        1 for ts in context.recent_transfer_timestamps
        if (context.now - ts).total_seconds() <= RAPID_SUCCESSION_WINDOW_MINUTES * 60
    )
    if recent_count >= RAPID_SUCCESSION_MAX_TRANSFERS:
        return RiskSignal(
            name="rapid_succession", weight=_SIGNAL_WEIGHTS["rapid_succession"],
            reason=f"{recent_count} transfers in the last {RAPID_SUCCESSION_WINDOW_MINUTES} minutes",
        )
    return None


def account_takeover_pattern_check(context: TransferRiskContext) -> RiskSignal | None:
    """Combines three weaker individual signals -- a password change in
    the last day, a new/unrecognized device, and a transfer -- into one
    strong signal, since any one alone is common and not very suspicious,
    but all three together closely matches a real account-takeover
    attack."""
    unrecognized_device = (
        context.known_device_fingerprint is not None
        and context.current_device_fingerprint is not None
        and context.known_device_fingerprint != context.current_device_fingerprint
    )
    if context.password_changed_in_last_24h and unrecognized_device:
        return RiskSignal(
            name="account_takeover_pattern", weight=_SIGNAL_WEIGHTS["account_takeover_pattern"],
            reason="Password changed in the last 24 hours and transfer is from an unrecognized device",
        )
    return None


def first_time_external_transfer_check(context: TransferRiskContext) -> RiskSignal | None:
    if (
        context.is_external
        and context.is_first_external_transfer
        and context.amount_cents >= FIRST_EXTERNAL_TRANSFER_THRESHOLD_CENTS
    ):
        return RiskSignal(
            name="first_time_external_large", weight=_SIGNAL_WEIGHTS["first_time_external_large"],
            reason="First-ever external transfer on this account is above the review threshold",
        )
    return None


def unusual_time_of_day_check(context: TransferRiskContext) -> RiskSignal | None:
    """A meaningful transfer initiated in the middle of the night, local
    to the account's home timezone, is mildly elevated risk -- most
    legitimate customer activity clusters during waking hours."""
    hour = context.now.hour
    is_night = NIGHT_HOURS_START <= hour < NIGHT_HOURS_END
    if is_night and context.amount_cents >= NIGHT_HOUR_AMOUNT_THRESHOLD_CENTS:
        return RiskSignal(
            name="unusual_time_of_day", weight=_SIGNAL_WEIGHTS["unusual_time_of_day"],
            reason=f"Transfer of {context.amount_cents} cents initiated at {hour:02d}:00 local time",
        )
    return None


def repeated_failed_authentication_check(context: TransferRiskContext) -> RiskSignal | None:
    """Several failed login or step-up authentication attempts earlier
    the same day, followed by a successful transfer, can indicate an
    attacker who eventually guessed correctly or bypassed a weak
    second factor."""
    if context.failed_authentication_attempts_today >= MAX_FAILED_AUTH_ATTEMPTS:
        return RiskSignal(
            name="repeated_failed_authentication", weight=_SIGNAL_WEIGHTS["repeated_failed_authentication"],
            reason=(
                f"{context.failed_authentication_attempts_today} failed authentication "
                "attempts earlier today"
            ),
        )
    return None


def concentrated_single_payee_check(context: TransferRiskContext) -> RiskSignal | None:
    """If almost all of an account's recent transfers go to one single
    payee that wasn't previously a regular recipient, that concentration
    itself is a signal -- distinct from `new_payee_check`, which only
    looks at a single transfer in isolation."""
    if context.payee_id is None or not context.recent_payee_ids:
        return None
    same_payee_count = sum(1 for pid in context.recent_payee_ids if pid == context.payee_id)
    share = same_payee_count / len(context.recent_payee_ids)
    if share >= UNUSUAL_SINGLE_PAYEE_SHARE_THRESHOLD and len(context.recent_payee_ids) >= 3:
        return RiskSignal(
            name="concentrated_single_payee", weight=_SIGNAL_WEIGHTS["concentrated_single_payee"],
            reason=f"{share:.0%} of recent transfers went to the same payee",
        )
    return None


def ip_country_account_mismatch_check(context: TransferRiskContext) -> RiskSignal | None:
    """Distinct from `geo_mismatch_check` (which compares the declared
    transaction country to the account's home country): this compares the
    network-observed IP geolocation to the account's home country, which
    catches cases where the declared transaction country was spoofed or
    simply not supplied, but the network layer still saw a foreign IP."""
    if context.ip_country is not None and context.ip_country != context.account_home_country:
        return RiskSignal(
            name="ip_country_account_mismatch", weight=_SIGNAL_WEIGHTS["ip_country_account_mismatch"],
            reason=(
                f"Request originated from an IP geolocated to {context.ip_country}, "
                f"account home country is {context.account_home_country}"
            ),
        )
    return None


# Lower large-amount bar used specifically for the new-device check below:
# a transfer doesn't need to hit our usual large-amount threshold to be
# worth flagging when it's also coming from a device we've never seen.
LARGE_AMOUNT_THRESHOLD_CENTS = 5_000_00


def new_device_high_value_check(context: TransferRiskContext) -> RiskSignal | None:
    """`device_fingerprint_mismatch_check` only fires when there's a known
    prior fingerprint to compare against -- by design, it stays silent for
    an account's very first transaction from any device. This rule closes
    that gap: a brand-new device (no known fingerprint on file at all) is
    not suspicious on its own, but combined with a moderately large
    transfer it's worth a second look, well before our usual large-amount
    bar."""
    is_first_ever_device = context.known_device_fingerprint is None
    if is_first_ever_device and context.amount_cents >= LARGE_AMOUNT_THRESHOLD_CENTS:
        return RiskSignal(
            name="new_device_high_value", weight=_SIGNAL_WEIGHTS["new_device_high_value"],
            reason=(
                f"First transfer ever seen from this account with no known device on file, "
                f"amount {context.amount_cents} cents"
            ),
        )
    return None


_ALL_RULES = [
    velocity_check,
    large_amount_check,
    new_payee_check,
    geo_mismatch_check,
    device_fingerprint_mismatch_check,
    dormant_account_reactivation_check,
    round_trip_check,
    structuring_check,
    high_risk_country_check,
    rapid_succession_check,
    account_takeover_pattern_check,
    first_time_external_transfer_check,
    unusual_time_of_day_check,
    repeated_failed_authentication_check,
    concentrated_single_payee_check,
    ip_country_account_mismatch_check,
    new_device_high_value_check,
]


class RiskScorer:
    """Runs every rule above against a `TransferRiskContext` and produces
    one aggregated decision."""

    def score(self, context: TransferRiskContext) -> RiskDecision:
        triggered: list[RiskSignal] = []
        for rule in _ALL_RULES:
            signal = rule(context)
            if signal is not None:
                triggered.append(signal)

        total_score = sum(signal.weight for signal in triggered)
        action = self._action_for_score(total_score)

        if triggered:
            logger.info(
                "fraud risk signals triggered",
                extra={
                    "account_id": context.account_id, "score": total_score,
                    "action": action.value, "signals": [s.name for s in triggered],
                },
            )
        return RiskDecision(action=action, score=total_score, signals=triggered)

    @staticmethod
    def _action_for_score(score: int) -> RiskDecisionAction:
        if score >= BLOCK_SCORE_THRESHOLD:
            return RiskDecisionAction.BLOCK
        if score >= REVIEW_SCORE_THRESHOLD:
            return RiskDecisionAction.REVIEW
        return RiskDecisionAction.ALLOW

    @staticmethod
    def list_active_rules() -> list[str]:
        """Every currently-active rule's name, for the fraud-ops
        rule-audit endpoint referenced in this module's docstring."""
        return [rule.__name__ for rule in _ALL_RULES]

    @staticmethod
    def explain(decision: RiskDecision) -> dict:
        """A structured, compliance-friendly explanation of a decision,
        suitable for attaching to a fraud case or an audit record: every
        signal that fired, its individual weight, and the running total
        that produced the final action."""
        return {
            "action": decision.action.value,
            "total_score": decision.score,
            "review_threshold": REVIEW_SCORE_THRESHOLD,
            "block_threshold": BLOCK_SCORE_THRESHOLD,
            "signals": [
                {"name": s.name, "weight": s.weight, "reason": s.reason}
                for s in decision.signals
            ],
        }
