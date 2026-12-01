from __future__ import annotations

import urllib.error

import pytest

from app.ui.telegram_setup_dialog import check_bot_token

_TOKEN = "123456789:" + "A" * 30


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return self._payload


def test_check_bot_token_returns_username(monkeypatch):
    payload = b'{"ok": true, "result": {"username": "mistock_bot"}}'
    monkeypatch.setattr(
        "app.ui.telegram_setup_dialog.urllib.request.urlopen",
        lambda *_args, **_kwargs: _FakeResponse(payload),
    )

    assert check_bot_token(_TOKEN) == "mistock_bot"


def test_check_bot_token_rejects_401_without_leaking_token(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", None, None
        )

    monkeypatch.setattr(
        "app.ui.telegram_setup_dialog.urllib.request.urlopen", fake_urlopen
    )

    with pytest.raises(ValueError) as error:
        check_bot_token(_TOKEN)

    assert _TOKEN not in str(error.value)
    assert "rechazó el token" in str(error.value)


def test_check_bot_token_handles_no_connection(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.URLError("sin red")

    monkeypatch.setattr(
        "app.ui.telegram_setup_dialog.urllib.request.urlopen", fake_urlopen
    )

    with pytest.raises(ValueError) as error:
        check_bot_token(_TOKEN)

    assert "conexión" in str(error.value)
    assert _TOKEN not in str(error.value)
