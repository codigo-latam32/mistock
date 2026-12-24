from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from app.core.errors import ImportDataError
from app.db import migrations as migrations_module
from app.db.connection import Database
from app.db.migrations import apply_migrations
from app.db.repos.products import ProductRepo
from app.services import importer
from app.services.importer import import_inventory, inspect_source

_TOKEN = "123456789:" + "A" * 30
_OLD_TOKEN = "111111111:" + "O" * 30


def _apply_up_to(database: Database, version: int) -> int:
    original = migrations_module.available_migrations
    all_migrations = original()
    migrations_module.available_migrations = lambda: {
        number: path
        for number, path in all_migrations.items()
        if number <= version
    }
    try:
        return apply_migrations(database)
    finally:
        migrations_module.available_migrations = original


def _write_media(data_dir: Path, prefix: str) -> None:
    for folder, filename in (
        ("images", f"{prefix}.jpg"),
        ("thumbs", f"{prefix}-thumb.jpg"),
        ("inbox", f"{prefix}-inbox.jpg"),
    ):
        directory = data_dir / folder
        directory.mkdir(parents=True, exist_ok=True)
        (directory / filename).write_bytes(b"contenido-" + prefix.encode())


def _build_legacy_source(
    root: Path,
    *,
    version: int = 2,
    token: str | None = _TOKEN,
    chat: str | None = "1446131493",
) -> Path:
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(data_dir / "inventario.db")
    try:
        assert _apply_up_to(database, version) == version
        with database.transaction() as conn:
            conn.execute("INSERT INTO categories (name) VALUES ('Bebidas')")
            category_id = conn.execute(
                "SELECT id FROM categories WHERE name = 'Bebidas'"
            ).fetchone()[0]
            conn.execute(
                """
                INSERT INTO products (
                    sku, name, category_id, price_usd_cents, stock
                ) VALUES ('LEG-1', 'Café Legado', ?, 450, 7)
                """,
                (category_id,),
            )
            if version >= 2:
                conn.execute(
                    """
                    INSERT INTO telegram_inbox (
                        update_id, file_unique_id, chat_id, parsed_name,
                        parsed_price_cents, status
                    ) VALUES (1, 'foto-1', 1, 'Pendiente', 100, 'pending')
                    """
                )
    finally:
        database.close()

    _write_media(data_dir, "legado")
    if token or chat:
        lines = []
        if token:
            lines.append(f"TELEGRAM_BOT_TOKEN={token}")
        if chat:
            lines.append(f"TELEGRAM_OWNER_CHAT_ID={chat}")
        lines.append("LOG_LEVEL=DEBUG")
        env_file = root / ".env"
        env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if os.name != "nt":
            os.chmod(env_file, 0o600)
    return data_dir


def _make_destination(tmp_path: Path) -> Path:
    destination = tmp_path / "actual" / "data"
    destination.mkdir(parents=True, exist_ok=True)
    database = Database(destination / "inventario.db")
    try:
        apply_migrations(database)
        ProductRepo(database).create(
            name="Producto Actual", price_usd_cents=999, stock=3
        )
    finally:
        database.close()
    _write_media(destination, "actual")
    telegram = destination / "telegram.env"
    telegram.write_text(
        f"TELEGRAM_BOT_TOKEN={_OLD_TOKEN}\nTELEGRAM_OWNER_CHAT_ID=555\n",
        encoding="utf-8",
    )
    if os.name != "nt":
        os.chmod(telegram, 0o600)
    return destination


def _product_names(db_path: Path) -> list[str]:
    conn = sqlite3.connect(db_path)
    try:
        return [
            row[0]
            for row in conn.execute("SELECT name FROM products ORDER BY id")
        ]
    finally:
        conn.close()


def test_inspect_and_import_from_legacy_installation(tmp_path):
    source_root = tmp_path / "MiStock-0.5.0"
    source_data = _build_legacy_source(source_root)
    destination = _make_destination(tmp_path)

    plan = inspect_source(source_root, destination)

    assert plan.source_root == source_root.resolve()
    assert plan.source_data_dir == source_data.resolve()
    assert plan.schema_version == 2
    assert plan.product_count == 1
    assert plan.pending_count == 1
    assert plan.sale_count == 0
    assert plan.image_count == 1
    assert plan.has_telegram_config is True
    assert plan.telegram_chat_id == "1446131493"
    assert plan.telegram_token == _TOKEN
    assert plan.total_bytes > 0
    assert plan.warnings == ()

    # También se puede seleccionar directamente la carpeta data/.
    direct_plan = inspect_source(source_data, destination)
    assert direct_plan.source_data_dir == source_data.resolve()
    assert direct_plan.schema_version == 2
    assert direct_plan.source_root == source_root.resolve()

    result = import_inventory(source_root, destination)

    assert result.schema_version == 2
    assert result.product_count == 1
    assert result.pending_count == 1
    assert result.image_count == 1
    assert result.telegram_imported is True
    assert result.warnings == ()
    assert result.backup_dir.parent == destination / "backups"
    assert result.backup_dir.is_dir()

    imported = Database(destination / "inventario.db")
    try:
        assert apply_migrations(imported) == 5
        columns = {
            row["name"]
            for row in imported.connection().execute(
                "PRAGMA table_info(categories)"
            )
        }
        assert "name_key" in columns
    finally:
        imported.close()
    assert _product_names(destination / "inventario.db") == ["Café Legado"]

    for folder, filename in (
        ("images", "legado.jpg"),
        ("thumbs", "legado-thumb.jpg"),
        ("inbox", "legado-inbox.jpg"),
    ):
        assert (destination / folder / filename).is_file()
    assert not (destination / "images" / "actual.jpg").exists()

    telegram = destination / "telegram.env"
    text = telegram.read_text(encoding="utf-8")
    assert f"TELEGRAM_BOT_TOKEN={_TOKEN}" in text
    assert "TELEGRAM_OWNER_CHAT_ID=1446131493" in text
    assert _OLD_TOKEN not in text
    if os.name != "nt":
        assert telegram.stat().st_mode & 0o777 == 0o600

    backup = result.backup_dir
    assert _product_names(backup / "inventario.db") == ["Producto Actual"]
    assert (backup / "images" / "actual.jpg").is_file()
    assert (backup / "thumbs" / "actual-thumb.jpg").is_file()
    assert (backup / "inbox" / "actual-inbox.jpg").is_file()
    assert _OLD_TOKEN in (backup / "telegram.env").read_text(encoding="utf-8")

    # El origen no se modifica al importar.
    assert f"TELEGRAM_BOT_TOKEN={_TOKEN}" in (source_root / ".env").read_text(
        encoding="utf-8"
    )


def test_inspect_reads_committed_changes_from_wal(tmp_path):
    source_data = tmp_path / "origen" / "data"
    source_data.mkdir(parents=True)
    database = Database(source_data / "inventario.db")
    try:
        apply_migrations(database)
        database.connection().execute("PRAGMA wal_autocheckpoint = 0")
        ProductRepo(database).create(
            name="Producto en WAL", price_usd_cents=250, stock=1
        )
        assert (source_data / "inventario.db-wal").exists()

        plan = inspect_source(source_data, tmp_path / "destino" / "data")
    finally:
        database.close()

    assert plan.schema_version == 5
    assert plan.product_count == 1


def test_inspect_rejects_missing_or_invalid_sources(tmp_path):
    destination = tmp_path / "destino"

    with pytest.raises(ImportDataError, match="no existe"):
        inspect_source(tmp_path / "no-existe", destination)

    empty = tmp_path / "vacia"
    empty.mkdir()
    with pytest.raises(ImportDataError, match="No se encontró inventario.db"):
        inspect_source(empty, destination)

    only_data = tmp_path / "solo-data"
    (only_data / "data").mkdir(parents=True)
    with pytest.raises(ImportDataError, match="no contiene inventario.db"):
        inspect_source(only_data, destination)

    corrupt = tmp_path / "corrupta"
    (corrupt / "data").mkdir(parents=True)
    (corrupt / "data" / "inventario.db").write_bytes(b"esto no es sqlite")
    with pytest.raises(ImportDataError):
        inspect_source(corrupt / "data", destination)


def test_inspect_rejects_newer_schema_missing_tables_and_bad_fk(tmp_path):
    destination = tmp_path / "destino"

    newer = _build_legacy_source(tmp_path / "nueva", version=5)
    conn = sqlite3.connect(newer / "inventario.db")
    try:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(ImportDataError, match="más nuevo"):
        inspect_source(newer, destination)

    alien = tmp_path / "ajena" / "data"
    alien.mkdir(parents=True)
    conn = sqlite3.connect(alien / "inventario.db")
    try:
        conn.execute("CREATE TABLE otra (id INTEGER)")
        conn.execute("PRAGMA user_version = 1")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(ImportDataError, match="no es una base de MiStock"):
        inspect_source(alien, destination)

    broken_fk = tmp_path / "fk" / "data"
    broken_fk.mkdir(parents=True)
    database = Database(broken_fk / "inventario.db")
    try:
        apply_migrations(database)
        database.connection().execute("PRAGMA foreign_keys = OFF")
        database.connection().execute(
            """
            INSERT INTO products (
                name, category_id, price_usd_cents, stock
            ) VALUES ('Huérfano', 999, 100, 1)
            """
        )
    finally:
        database.close()
    with pytest.raises(ImportDataError, match="referencias internas"):
        inspect_source(broken_fk, destination)


def test_inspect_rejects_overlapping_destination(tmp_path):
    destination = _make_destination(tmp_path)

    with pytest.raises(ImportDataError, match="se solapa"):
        inspect_source(destination, destination)
    with pytest.raises(ImportDataError, match="se solapa"):
        inspect_source(destination.parent, destination)

    nested = destination / "backups" / "vieja"
    nested.mkdir(parents=True)
    (nested / "inventario.db").write_bytes(b"x")
    with pytest.raises(ImportDataError, match="se solapa"):
        inspect_source(nested, destination)


def test_import_preserves_target_telegram_when_source_has_none(tmp_path):
    source_root = tmp_path / "origen"
    _build_legacy_source(source_root, token=None, chat=None)
    destination = _make_destination(tmp_path)
    before = (destination / "telegram.env").read_text(encoding="utf-8")

    result = import_inventory(source_root, destination)

    assert result.telegram_imported is False
    assert (destination / "telegram.env").read_text(encoding="utf-8") == before
    assert _product_names(destination / "inventario.db") == ["Café Legado"]


def test_import_warns_and_preserves_telegram_for_invalid_token(tmp_path):
    source_root = tmp_path / "origen"
    _build_legacy_source(source_root, token="token-malo", chat="1446")
    destination = _make_destination(tmp_path)
    before = (destination / "telegram.env").read_text(encoding="utf-8")

    plan = inspect_source(source_root, destination)
    assert plan.has_telegram_config is False
    assert plan.warnings

    result = import_inventory(source_root, destination)

    assert result.telegram_imported is False
    assert result.warnings
    assert (destination / "telegram.env").read_text(encoding="utf-8") == before


def test_import_rolls_back_when_swap_fails(tmp_path, monkeypatch):
    source_root = tmp_path / "origen"
    _build_legacy_source(source_root)
    destination = _make_destination(tmp_path)

    real_replace = os.replace
    calls = {"count": 0}

    def flaky_replace(source, target):
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("fallo simulado al reemplazar")
        return real_replace(source, target)

    monkeypatch.setattr(importer.os, "replace", flaky_replace)

    with pytest.raises(ImportDataError, match="se restauraron los datos"):
        import_inventory(source_root, destination)

    assert _product_names(destination / "inventario.db") == ["Producto Actual"]
    assert (destination / "images" / "actual.jpg").is_file()
    assert (destination / "thumbs" / "actual-thumb.jpg").is_file()
    assert (destination / "inbox" / "actual-inbox.jpg").is_file()
    assert _OLD_TOKEN in (destination / "telegram.env").read_text(encoding="utf-8")
    assert list(destination.glob(".import-staging-*")) == []
    backups = list((destination / "backups").iterdir())
    assert len(backups) == 1


def test_import_does_not_touch_destination_if_backup_fails(tmp_path, monkeypatch):
    source_root = tmp_path / "origen"
    _build_legacy_source(source_root)
    destination = _make_destination(tmp_path)

    def broken_copy2(*args, **kwargs):
        raise OSError("disco lleno")

    monkeypatch.setattr(importer.shutil, "copy2", broken_copy2)

    with pytest.raises(ImportDataError, match="No se pudo crear el respaldo"):
        import_inventory(source_root, destination)

    assert _product_names(destination / "inventario.db") == ["Producto Actual"]
    assert (destination / "images" / "actual.jpg").is_file()
    assert list(destination.glob(".import-staging-*")) == []
    backups = destination / "backups"
    assert not backups.exists() or list(backups.iterdir()) == []
