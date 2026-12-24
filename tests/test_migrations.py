from __future__ import annotations

import sqlite3

import pytest

from app.core.errors import DuplicateCategory
from app.db import migrations as migrations_module
from app.db.connection import Database
from app.db.migrations import apply_migrations, latest_version
from app.db.repos.categories import CategoryRepo


def test_fresh_database_has_all_tables(db):
    conn = db.connection()

    assert latest_version() == 5
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 5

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
    assert apply_migrations(db) == 5
    assert apply_migrations(db) == 5

    conn = db.connection()
    assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 4
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 5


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


def test_telegram_inbox_dedups_by_update_id_not_file_unique_id(db):
    conn = db.connection()

    conn.execute(
        """
        INSERT INTO telegram_inbox (
            update_id, file_unique_id, chat_id, parsed_name
        ) VALUES (1001, 'foto-repetida', 1, 'Primera')
        """
    )
    conn.execute(
        """
        INSERT INTO telegram_inbox (
            update_id, file_unique_id, chat_id, parsed_name
        ) VALUES (1002, 'foto-repetida', 1, 'Segunda')
        """
    )

    assert (
        conn.execute("SELECT COUNT(*) FROM telegram_inbox").fetchone()[0] == 2
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            """
            INSERT INTO telegram_inbox (
                update_id, file_unique_id, chat_id, parsed_name
            ) VALUES (1001, 'otra-foto', 1, 'Duplicada')
            """
        )

    indexes = {
        row["name"]
        for row in conn.execute("PRAGMA index_list(telegram_inbox)")
    }
    assert "idx_inbox_status" in indexes
    assert "idx_inbox_received" in indexes
    assert "idx_inbox_file_unique" in indexes


def _set_available_up_to(monkeypatch, version: int) -> None:
    all_migrations = migrations_module.available_migrations()
    monkeypatch.setattr(
        migrations_module,
        "available_migrations",
        lambda: {
            number: path
            for number, path in all_migrations.items()
            if number <= version
        },
    )


def test_migration_005_merges_accent_duplicate_categories(tmp_path, monkeypatch):
    database = Database(tmp_path / "legacy.db")
    try:
        _set_available_up_to(monkeypatch, 4)
        assert apply_migrations(database) == 4
        monkeypatch.undo()

        with database.transaction() as conn:
            conn.execute("INSERT INTO categories (name) VALUES ('Tecnologia')")
            old_category = conn.execute(
                "SELECT id FROM categories WHERE name = 'Tecnologia'"
            ).fetchone()[0]
            conn.execute("INSERT INTO categories (name) VALUES ('Tecnología')")
            new_category = conn.execute(
                "SELECT id FROM categories WHERE name = 'Tecnología'"
            ).fetchone()[0]
            conn.execute(
                """
                INSERT INTO products (
                    name, category_id, price_usd_cents, stock
                ) VALUES ('Laptop', ?, 50000, 2)
                """,
                (old_category,),
            )
            conn.execute(
                """
                INSERT INTO products (
                    name, category_id, price_usd_cents, stock
                ) VALUES ('Mouse', ?, 1000, 4)
                """,
                (new_category,),
            )

        assert apply_migrations(database) == 5

        conn = database.connection()
        categories = conn.execute(
            "SELECT id, name, name_key FROM categories"
        ).fetchall()
        assert [(row["id"], row["name"]) for row in categories] == [
            (old_category, "Tecnologia")
        ]
        assert categories[0]["name_key"] == "tecnologia"

        product_categories = {
            row["name"]: row["category_id"]
            for row in conn.execute("SELECT name, category_id FROM products")
        }
        assert product_categories == {
            "Laptop": old_category,
            "Mouse": old_category,
        }
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

        repo = CategoryRepo(database)
        assert repo.get_by_name("tecnología").id == old_category
        with pytest.raises(DuplicateCategory):
            repo.create("Tecnologia")
        with pytest.raises(DuplicateCategory):
            repo.create("TECNOLOGÍA")

        otra = repo.create("Hogar")
        with pytest.raises(DuplicateCategory):
            repo.rename(otra.id, "Tecnología")
        renamed = repo.rename(old_category, "Tecnología")
        assert renamed.name == "Tecnología"
        assert repo.get_by_name("tecnologia").id == old_category
    finally:
        database.close()


def test_category_name_key_triggers_keep_raw_sql_in_sync(db):
    conn = db.connection()
    conn.execute("INSERT INTO categories (name) VALUES ('Electrónica')")
    row = conn.execute(
        "SELECT id, name_key FROM categories WHERE name = 'Electrónica'"
    ).fetchone()
    assert row["name_key"] == "electronica"

    conn.execute(
        "UPDATE categories SET name = 'Hogar' WHERE id = ?", (row["id"],)
    )
    assert (
        conn.execute(
            "SELECT name_key FROM categories WHERE id = ?", (row["id"],)
        ).fetchone()[0]
        == "hogar"
    )

    conn.execute("INSERT INTO categories (name) VALUES ('Café')")
    assert (
        conn.execute(
            "SELECT name_key FROM categories WHERE name = 'Café'"
        ).fetchone()[0]
        == "cafe"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO categories (name) VALUES ('Cafe')")
