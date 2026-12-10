"""Shared, low-level validation helpers reused across every domain."""
from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ACCOUNT_NUMBER_RE = re.compile(r"^NB[0-9]{10}$")
_ROUTING_RE = re.compile(r"^[0-9]{9}$")


def is_valid_email(value: str) -> bool:
    return bool(value) and bool(_EMAIL_RE.match(value))


def is_valid_account_number(value: str) -> bool:
    """Synthetic account numbers in this system always look like
    NB followed by 10 digits -- never a real bank's actual format."""
    return bool(value) and bool(_ACCOUNT_NUMBER_RE.match(value))


def is_valid_routing_number(value: str) -> bool:
    """Synthetic 9-digit routing number, for external transfer validation
    only -- not checked against any real routing-number registry."""
    return bool(value) and bool(_ROUTING_RE.match(value))


def require_positive_cents(value: int, field_name: str) -> int:
    if value <= 0:
        raise ValueError(f"{field_name} must be a positive integer number of cents, got {value}")
    return value


def require_non_negative_cents(value: int, field_name: str) -> int:
    if value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer number of cents, got {value}")
    return value
