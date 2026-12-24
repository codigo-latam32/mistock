from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.errors import ValidationError
from app.core.money import (
    cents_to_usd,
    format_bs,
    format_rate,
    format_usd,
    parse_rate,
    parse_usd,
    rate_to_decimal,
    usd_to_bs,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12,50", 1250),
        ("12.50", 1250),
        ("$12.50", 1250),
        ("$ 12,50", 1250),
        ("12", 1200),
        ("0,99", 99),
        ("1.234,56", 123456),
        ("1,234.56", 123456),
        ("1.234", 123400),
        ("1,234", 123),
        ("1,235", 124),
        ("12.5", 1250),
        ("0.500", 50),
        (12.5, 1250),
        (Decimal("4.50"), 450),
    ],
)
def test_parse_usd(raw, expected):
    assert parse_usd(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "abc", "-5", "-0,01", None, "1,2.3.4"])
def test_parse_usd_rejects_invalid_values(raw):
    with pytest.raises(ValidationError):
        parse_usd(raw)


def test_parse_rate():
    assert parse_rate("36,5872") == 36_587_200
    assert parse_rate("36.5872") == 36_587_200
    # La coma es siempre decimal (no separador de miles).
    assert parse_rate("1,234") == 1_234_000


@pytest.mark.parametrize("raw", ["0", "0,0000", "-1", "abc"])
def test_parse_rate_rejects_invalid_values(raw):
    with pytest.raises(ValidationError):
        parse_rate(raw)


def test_usd_to_bs():
    assert usd_to_bs(1250, 36_587_200) == Decimal("457.34")
    assert usd_to_bs(100, 1_000_000) == Decimal("1.00")
    assert usd_to_bs(0, 36_587_200) == Decimal("0.00")


def test_usd_to_bs_rounds_half_up():
    # 0,01 USD x 0,50 Bs = 0,005 -> 0,01
    assert usd_to_bs(1, 500_000) == Decimal("0.01")


def test_usd_to_bs_rejects_invalid_input():
    with pytest.raises(ValidationError):
        usd_to_bs(-1, 36_587_200)
    with pytest.raises(ValidationError):
        usd_to_bs(100, 0)


def test_format_usd_uses_venezuelan_format():
    assert format_usd(1250) == "$12,50"
    assert format_usd(123456) == "$1.234,56"
    assert format_usd(0) == "$0,00"


def test_format_bs():
    assert format_bs(Decimal("457.34")) == "457,34 Bs"
    assert format_bs(Decimal("1234.5")) == "1.234,50 Bs"


def test_format_rate():
    assert format_rate(36_587_200) == "36,5872 Bs/USD"
    assert format_rate(1_000_000) == "1,0000 Bs/USD"
    assert rate_to_decimal(36_587_200) == Decimal("36.5872")


def test_cents_to_usd():
    assert cents_to_usd(1250) == Decimal("12.50")
    assert cents_to_usd(0) == Decimal("0.00")
    with pytest.raises(ValidationError):
        cents_to_usd(-1)
