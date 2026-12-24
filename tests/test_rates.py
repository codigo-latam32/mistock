from __future__ import annotations

import pytest

from app.core.errors import NotFound, ValidationError
from app.db.repos.rates import RateRepo


@pytest.fixture
def rates(db) -> RateRepo:
    return RateRepo(db)


def test_no_current_rate_initially(rates):
    assert rates.current() is None
    with pytest.raises(NotFound):
        rates.require_current()


def test_set_manual_rate(rates):
    rate = rates.set_rate(36_587_200)

    assert rate.rate_micros == 36_587_200
    assert rate.source == "manual"
    assert rate.is_current is True
    assert rates.current() == rate
    assert rate.value_date is not None


def test_new_rate_replaces_current_but_keeps_history(rates):
    first = rates.set_rate(36_000_000)
    second = rates.set_rate(37_000_000, source="bcv", value_date="2026-11-27")

    current = rates.current()
    assert current is not None
    assert current.id == second.id
    assert current.rate_micros == 37_000_000

    history = rates.history()
    assert [item.id for item in history] == [second.id, first.id]
    assert history[1].is_current is False


def test_invalid_rates_are_rejected(rates):
    with pytest.raises(ValidationError):
        rates.set_rate(0)
    with pytest.raises(ValidationError):
        rates.set_rate(-1)
    with pytest.raises(ValidationError):
        rates.set_rate(36_000_000, source="otro")
    with pytest.raises(ValidationError):
        rates.set_rate("36")  # type: ignore[arg-type]


def test_history_limit_validation(rates):
    with pytest.raises(ValidationError):
        rates.history(0)
    with pytest.raises(ValidationError):
        rates.history(501)


def test_missing_rate_id(rates):
    with pytest.raises(NotFound):
        rates.get(999)
    with pytest.raises(NotFound):
        rates.touch(999)


def test_touch_updates_fetched_at_without_creating_history(rates, db):
    rate = rates.set_rate(36_000_000)
    db.connection().execute(
        "UPDATE bcv_rates SET fetched_at = '2020-01-01 00:00:00' WHERE id = ?",
        (rate.id,),
    )

    touched = rates.touch(rate.id)

    assert touched.id == rate.id
    assert touched.rate_micros == rate.rate_micros
    assert touched.fetched_at != "2020-01-01 00:00:00"
    assert len(rates.history()) == 1
