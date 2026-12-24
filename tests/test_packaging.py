from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_check_bundle():
    path = ROOT / "build" / "check_bundle.py"
    spec = importlib.util.spec_from_file_location("check_bundle", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


check_bundle = _load_check_bundle()


def _make_bundle(tmp_path, *, executable: str = "MiStock") -> Path:
    bundle = tmp_path / "MiStock"
    (bundle / "_internal" / "app" / "db" / "migrations").mkdir(parents=True)
    (bundle / "_internal" / "app" / "ui" / "assets").mkdir(parents=True)
    (bundle / "_internal" / "assets").mkdir(parents=True)
    migrations = bundle / "_internal" / "app" / "db" / "migrations"
    for name in (
        "001_init.sql",
        "002_telegram_pending.sql",
        "003_sales.sql",
        "004_telegram_inbox_dedup.sql",
        "005_categories_spanish_nocase.sql",
    ):
        (migrations / name).write_text(f"-- {name}", encoding="utf-8")
    (bundle / "_internal" / "app" / "ui" / "assets" / "check.png").write_bytes(b"png")
    (bundle / "_internal" / "assets" / "icon.png").write_bytes(b"png")
    (bundle / executable).write_text("binario", encoding="utf-8")
    (bundle / "README.md").write_text("readme", encoding="utf-8")
    (bundle / "INSTALL.md").write_text("install", encoding="utf-8")
    return bundle


def test_clean_bundle_passes(tmp_path):
    bundle = _make_bundle(tmp_path)

    assert check_bundle.verify(bundle) == []


def test_windows_executable_is_accepted(tmp_path):
    bundle = _make_bundle(tmp_path, executable="MiStock.exe")

    assert check_bundle.verify(bundle) == []


def test_bundle_with_data_or_env_is_rejected(tmp_path):
    bundle = _make_bundle(tmp_path)
    (bundle / "data").mkdir()
    (bundle / ".env").write_text("TELEGRAM_BOT_TOKEN=secreto", encoding="utf-8")
    (bundle / "telegram.env").write_text(
        "TELEGRAM_BOT_TOKEN=secreto", encoding="utf-8"
    )
    (bundle / "inventario.db").write_bytes(b"db")

    errors = check_bundle.verify(bundle)

    joined = "\n".join(errors)
    assert "data/" in joined
    assert ".env" in joined
    assert "telegram.env" in joined
    assert "inventario.db" in joined


def test_hidden_database_inside_package_is_rejected(tmp_path):
    bundle = _make_bundle(tmp_path)
    hidden = bundle / "_internal" / "app" / "datos.db"
    hidden.write_bytes(b"db")

    errors = check_bundle.verify(bundle)

    assert any("datos.db" in error for error in errors)


def test_missing_resources_are_reported(tmp_path):
    bundle = _make_bundle(tmp_path)
    (bundle / "_internal" / "assets" / "icon.png").unlink()
    (bundle / "INSTALL.md").unlink()

    errors = check_bundle.verify(bundle)

    joined = "\n".join(errors)
    assert "assets/icon.png" in joined
    assert "INSTALL.md" in joined


def test_resources_exist_in_source_tree():
    from app.resources import resource_path

    assert resource_path("assets", "icon.png").is_file()
    assert resource_path("app", "ui", "assets", "check.png").is_file()
