from __future__ import annotations

from app.db.migrations import apply_migrations, latest_version


def test_fresh_database_has_all_tables(db):
    conn = db.connection()

    assert latest_version() == 3
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 3

    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    expected = {
        "categories",
        "products",
        "stock_movements",
        "settings",
        "telegram_users",
        "bcv_rates",
        "telegram_inbox",
        "products_fts",
        "sales",
        "sale_items",
    }
    assert expected <= tables


def test_migrations_are_idempotent(db):
    assert apply_migrations(db) == 3
    assert apply_migrations(db) == 3

    conn = db.connection()
    assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 4
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 3


def test_telegram_inbox_has_phase4_columns(db):
    columns = {
        row["name"]
        for row in db.connection().execute("PRAGMA table_info(telegram_inbox)")
    }
    assert {
        "parsed_sku",
        "parsed_category",
        "parsed_description",
        "parsed_min_stock",
        "photo_file_id",
    } <= columns


def test_default_settings_are_seeded(db):
    rows = {
        row["key"]: row["value"]
        for row in db.connection().execute("SELECT key, value FROM settings")
    }
    assert rows == {
        "bcv_auto_enabled": "1",
        "bcv_refresh_hours": "6",
        "currency_rounding": "standard",
        "telegram_enabled": "0",
    }


def test_schema_constraints_are_active(db):
    conn = db.connection()
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    # El stock no puede ser negativo a nivel de esquema.
    try:
        conn.execute(
            "INSERT INTO products (name, price_usd_cents, stock) VALUES ('X', 100, -1)"
        )
    except Exception as exc:  # sqlite3.IntegrityError
        assert "CHECK" in str(exc).upper()
    else:
        raise AssertionError("La restriccion CHECK de stock no se aplico")
