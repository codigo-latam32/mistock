from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.config import (
    Config,
    load_config,
    resolve_project_root,
    save_telegram_settings,
    validate_chat_id,
    validate_telegram_token,
)

_TOKEN = "123456789:" + "A" * 30

_ENV_KEYS = (
    "APP_DATA_DIR",
    "APP_DB_PATH",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_OWNER_CHAT_ID",
    "LOG_LEVEL",
    "BCV_AUTO_REFRESH",
    "BCV_REFRESH_HOURS",
)


def _clean_env() -> dict[str, str]:
    snapshot = dict(os.environ)
    for key in _ENV_KEYS:
        os.environ.pop(key, None)
    return snapshot


def _restore_env(snapshot: dict[str, str]) -> None:
    os.environ.clear()
    os.environ.update(snapshot)


def test_load_config_reads_env_file(tmp_path):
    data_dir = tmp_path / "datos"
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                f"APP_DATA_DIR={data_dir}",
                "TELEGRAM_BOT_TOKEN=123456:ABC",
                "TELEGRAM_OWNER_CHAT_ID=-1001234567890",
                "LOG_LEVEL=debug",
            ]
        ),
        encoding="utf-8",
    )

    snapshot = _clean_env()
    try:
        config = load_config(env_file)
    finally:
        _restore_env(snapshot)

    assert config.data_dir == Path(data_dir)
    assert config.db_path == data_dir / "inventario.db"
    assert config.telegram_token == "123456:ABC"
    assert config.telegram_owner_chat_id == -1001234567890
    assert config.log_level == "DEBUG"


def test_load_config_handles_missing_values(tmp_path):
    snapshot = _clean_env()
    try:
        config = load_config(tmp_path / "no-existe.env")
    finally:
        _restore_env(snapshot)

    assert config.telegram_token is None
    assert config.telegram_owner_chat_id is None
    assert config.db_path.name == "inventario.db"


def test_load_config_ignores_invalid_chat_id(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("TELEGRAM_OWNER_CHAT_ID=no-es-un-numero\n", encoding="utf-8")

    snapshot = _clean_env()
    try:
        config = load_config(env_file)
    finally:
        _restore_env(snapshot)

    assert config.telegram_owner_chat_id is None


def test_ensure_dirs_creates_structure(tmp_path):
    config = Config(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "inventario.db",
        telegram_token=None,
        telegram_owner_chat_id=None,
    )
    config.ensure_dirs()

    for subdir in ("images", "thumbs", "inbox", "logs", "backups"):
        assert (config.data_dir / subdir).is_dir()


def test_bcv_refresh_settings(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BCV_AUTO_REFRESH=0\nBCV_REFRESH_HOURS=2.5\n", encoding="utf-8"
    )

    snapshot = _clean_env()
    try:
        config = load_config(env_file)
    finally:
        _restore_env(snapshot)

    assert config.bcv_auto_refresh is False
    assert config.bcv_refresh_hours == 2.5


def test_bcv_refresh_settings_fall_back_on_invalid_values(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("BCV_REFRESH_HOURS=cero\n", encoding="utf-8")

    snapshot = _clean_env()
    try:
        config = load_config(env_file)
    finally:
        _restore_env(snapshot)

    assert config.bcv_auto_refresh is True
    assert config.bcv_refresh_hours == 6.0


def test_resolve_project_root_frozen_uses_executable_folder(tmp_path):
    root = resolve_project_root(tmp_path / "MiStock", frozen=True)

    assert root == tmp_path


def test_resolve_project_root_frozen_falls_back_when_not_writable(
    tmp_path, monkeypatch
):
    fallback = tmp_path / "usuario" / "MiStock"
    monkeypatch.setattr("app.config._is_writable", lambda _directory: False)
    monkeypatch.setattr("app.config._user_data_dir", lambda: fallback)

    root = resolve_project_root(tmp_path / "solo-lectura" / "MiStock", frozen=True)

    assert root == fallback
    assert root.is_dir()


def test_validate_telegram_token_accepts_botfather_format():
    assert validate_telegram_token(f"  {_TOKEN}\n") == _TOKEN


@pytest.mark.parametrize(
    "bad",
    ["", "123456:ABC", "abc:123456789012345678901", "123456789:", "  "],
)
def test_validate_telegram_token_rejects_bad_values(bad):
    with pytest.raises(ValueError):
        validate_telegram_token(bad)


def test_validate_chat_id_accepts_groups_and_empty():
    assert validate_chat_id("1446131493") == 1446131493
    assert validate_chat_id("-1001234567890") == -1001234567890
    assert validate_chat_id("") is None
    assert validate_chat_id(None) is None
    with pytest.raises(ValueError):
        validate_chat_id("no-es-numero")


def test_save_telegram_settings_preserves_other_lines(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LOG_LEVEL=DEBUG\nTELEGRAM_BOT_TOKEN=viejo\n", encoding="utf-8"
    )

    path = save_telegram_settings(_TOKEN, " -100123 ", env_file)

    text = path.read_text(encoding="utf-8")
    assert "LOG_LEVEL=DEBUG" in text
    assert f"TELEGRAM_BOT_TOKEN={_TOKEN}" in text
    assert "TELEGRAM_OWNER_CHAT_ID=-100123" in text
    assert "TELEGRAM_BOT_TOKEN=viejo" not in text
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600


def test_save_telegram_settings_can_clear_owner(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"TELEGRAM_BOT_TOKEN={_TOKEN}\nTELEGRAM_OWNER_CHAT_ID=123\n",
        encoding="utf-8",
    )

    save_telegram_settings(
        _TOKEN, None, env_file, clear_owner_if_empty=True
    )

    assert "TELEGRAM_OWNER_CHAT_ID" not in env_file.read_text(encoding="utf-8")


def test_save_telegram_settings_rejects_invalid_token(tmp_path):
    with pytest.raises(ValueError):
        save_telegram_settings("token-malo", env_file=tmp_path / ".env")
    assert not (tmp_path / ".env").exists()


def test_load_config_migrates_legacy_env_to_data_telegram_env(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("app.config.PROJECT_ROOT", tmp_path)
    legacy = tmp_path / ".env"
    legacy.write_text(
        "\n".join(
            [
                f"TELEGRAM_BOT_TOKEN={_TOKEN}",
                "TELEGRAM_OWNER_CHAT_ID=1446131493",
                "LOG_LEVEL=debug",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    snapshot = _clean_env()
    try:
        config = load_config()
        assert "TELEGRAM_BOT_TOKEN" not in os.environ
        assert "LOG_LEVEL" not in os.environ
    finally:
        _restore_env(snapshot)

    telegram_file = tmp_path / "data" / "telegram.env"
    assert config.telegram_token == _TOKEN
    assert config.telegram_owner_chat_id == 1446131493
    assert config.log_level == "DEBUG"
    assert telegram_file.is_file()
    if os.name != "nt":
        assert telegram_file.stat().st_mode & 0o777 == 0o600

    saved = telegram_file.read_text(encoding="utf-8")
    assert f"TELEGRAM_BOT_TOKEN={_TOKEN}" in saved
    assert "TELEGRAM_OWNER_CHAT_ID=1446131493" in saved

    remaining = legacy.read_text(encoding="utf-8")
    assert "LOG_LEVEL=debug" in remaining
    assert "TELEGRAM_BOT_TOKEN" not in remaining
    assert "TELEGRAM_OWNER_CHAT_ID" not in remaining


def test_load_config_migration_removes_legacy_env_with_only_telegram_keys(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("app.config.PROJECT_ROOT", tmp_path)
    legacy = tmp_path / ".env"
    legacy.write_text(
        f"TELEGRAM_BOT_TOKEN={_TOKEN}\nTELEGRAM_OWNER_CHAT_ID=123\n",
        encoding="utf-8",
    )

    snapshot = _clean_env()
    try:
        config = load_config()
    finally:
        _restore_env(snapshot)

    assert config.telegram_token == _TOKEN
    assert (tmp_path / "data" / "telegram.env").is_file()
    assert not legacy.exists()


def test_load_config_priority_environment_over_telegram_env(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.PROJECT_ROOT", tmp_path)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "telegram.env").write_text(
        f"TELEGRAM_BOT_TOKEN={_TOKEN}\nTELEGRAM_OWNER_CHAT_ID=111\n",
        encoding="utf-8",
    )
    env_token = "987654321:" + "B" * 30

    snapshot = _clean_env()
    os.environ["TELEGRAM_BOT_TOKEN"] = env_token
    os.environ["TELEGRAM_OWNER_CHAT_ID"] = "222"
    try:
        config = load_config()
    finally:
        _restore_env(snapshot)

    assert config.telegram_token == env_token
    assert config.telegram_owner_chat_id == 222


def test_load_config_telegram_env_wins_and_legacy_keeps_other_keys(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("app.config.PROJECT_ROOT", tmp_path)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    old_token = "123456789:" + "Z" * 30
    (data_dir / "telegram.env").write_text(
        f"TELEGRAM_BOT_TOKEN={_TOKEN}\n", encoding="utf-8"
    )
    legacy = tmp_path / ".env"
    legacy.write_text(
        f"TELEGRAM_BOT_TOKEN={old_token}\n"
        "TELEGRAM_OWNER_CHAT_ID=333\n"
        "LOG_LEVEL=DEBUG\n",
        encoding="utf-8",
    )

    snapshot = _clean_env()
    try:
        config = load_config()
    finally:
        _restore_env(snapshot)

    assert config.telegram_token == _TOKEN
    # El chat no estaba en telegram.env: se conserva como respaldo legado.
    assert config.telegram_owner_chat_id == 333

    remaining = legacy.read_text(encoding="utf-8")
    assert "TELEGRAM_BOT_TOKEN" not in remaining
    assert "TELEGRAM_OWNER_CHAT_ID=333" in remaining
    assert "LOG_LEVEL=DEBUG" in remaining


def test_save_telegram_settings_uses_data_dir_and_cleans_legacy(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("app.config.PROJECT_ROOT", tmp_path)
    legacy = tmp_path / ".env"
    legacy.write_text(
        "TELEGRAM_BOT_TOKEN=viejo\nLOG_LEVEL=DEBUG\n", encoding="utf-8"
    )

    path = save_telegram_settings(_TOKEN, "1446", data_dir=tmp_path / "data")

    assert path == tmp_path / "data" / "telegram.env"
    assert f"TELEGRAM_BOT_TOKEN={_TOKEN}" in path.read_text(encoding="utf-8")
    assert "TELEGRAM_OWNER_CHAT_ID=1446" in path.read_text(encoding="utf-8")
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
    assert "TELEGRAM_BOT_TOKEN" not in legacy.read_text(encoding="utf-8")
    assert "LOG_LEVEL=DEBUG" in legacy.read_text(encoding="utf-8")
