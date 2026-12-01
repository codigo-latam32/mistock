from __future__ import annotations

import pytest

from app.core.errors import ValidationError


def test_defaults_from_migration(settings):
    assert settings.get("bcv_auto_enabled") == "1"
    assert settings.get("bcv_refresh_hours") == "6"
    assert settings.get("currency_rounding") == "standard"
    assert settings.get("telegram_enabled") == "0"


def test_get_missing_key_returns_default(settings):
    assert settings.get("no_existe") is None
    assert settings.get("no_existe", "respaldo") == "respaldo"


def test_set_and_get(settings):
    settings.set("bcv_refresh_hours", 12)
    assert settings.get("bcv_refresh_hours") == "12"
    assert settings.get_int("bcv_refresh_hours") == 12


def test_set_updates_existing_key(settings):
    settings.set("telegram_enabled", "1")
    settings.set("telegram_enabled", "0")
    assert settings.get("telegram_enabled") == "0"
    assert len(settings.all()) == 4


def test_typed_getters_fall_back_on_invalid_values(settings):
    settings.set("bcv_refresh_hours", "mucho")
    assert settings.get_int("bcv_refresh_hours", default=6) == 6
    assert settings.get_int("no_existe", default=9) == 9


def test_get_bool(settings):
    for truthy in ("1", "true", "yes", "si", "on"):
        settings.set("flag", truthy)
        assert settings.get_bool("flag") is True

    for falsy in ("0", "false", "no", ""):
        settings.set("flag", falsy)
        assert settings.get_bool("flag") is False

    assert settings.get_bool("no_existe", default=True) is True


def test_invalid_key_is_rejected(settings):
    with pytest.raises(ValidationError):
        settings.set("   ", "x")
