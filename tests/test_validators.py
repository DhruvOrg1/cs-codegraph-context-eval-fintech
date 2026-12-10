import pytest

from neobank.utils.validators import (
    is_valid_account_number,
    is_valid_email,
    is_valid_routing_number,
    require_non_negative_cents,
    require_positive_cents,
)


def test_valid_email():
    assert is_valid_email("jane@example.com") is True


def test_invalid_email_missing_at():
    assert is_valid_email("janeexample.com") is False


def test_empty_email_is_invalid():
    assert is_valid_email("") is False


def test_valid_account_number():
    assert is_valid_account_number("NB1234567890") is True


def test_invalid_account_number_wrong_prefix():
    assert is_valid_account_number("XX1234567890") is False


def test_invalid_account_number_wrong_length():
    assert is_valid_account_number("NB123") is False


def test_valid_routing_number():
    assert is_valid_routing_number("123456789") is True


def test_invalid_routing_number_too_short():
    assert is_valid_routing_number("12345") is False


def test_require_positive_cents_accepts_positive():
    assert require_positive_cents(100, "amount") == 100


def test_require_positive_cents_rejects_zero():
    with pytest.raises(ValueError):
        require_positive_cents(0, "amount")


def test_require_positive_cents_rejects_negative():
    with pytest.raises(ValueError):
        require_positive_cents(-5, "amount")


def test_require_non_negative_cents_accepts_zero():
    assert require_non_negative_cents(0, "amount") == 0


def test_require_non_negative_cents_rejects_negative():
    with pytest.raises(ValueError):
        require_non_negative_cents(-1, "amount")
