from __future__ import annotations

import threading

import pytest

from app.db.connection import Database


def test_wal_mode_and_foreign_keys(db):
    conn = db.connection()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_connections_are_thread_local(db):
    main_connection = db.connection()
    captured: dict[str, object] = {}

    def worker() -> None:
        captured["connection"] = db.connection()
        captured["value"] = db.connection().execute("SELECT 1").fetchone()[0]
        db.connection().close()

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()

    assert captured["connection"] is not main_connection
    assert captured["value"] == 1


def test_transaction_rolls_back_on_error(db):
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            conn.execute("INSERT INTO categories (name) VALUES ('Temporal')")
            raise RuntimeError("fallo simulado")

    count = db.connection().execute("SELECT COUNT(*) FROM categories").fetchone()[0]
    assert count == 0


def test_nested_transaction_uses_savepoint(db):
    with db.transaction() as conn:
        conn.execute("INSERT INTO categories (name) VALUES ('Externa')")
        with pytest.raises(ValueError):
            with db.transaction() as inner:
                inner.execute("INSERT INTO categories (name) VALUES ('Interna')")
                raise ValueError("fallo interno")
        conn.execute("INSERT INTO categories (name) VALUES ('Despues')")

    names = {
        row[0] for row in db.connection().execute("SELECT name FROM categories")
    }
    assert names == {"Externa", "Despues"}


def test_database_is_reusable_after_close(tmp_path):
    path = tmp_path / "reusable.db"
    first = Database(path)
    first.connection().execute("CREATE TABLE demo (id INTEGER)")
    first.close()

    second = Database(path)
    tables = {
        row[0]
        for row in second.connection().execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    assert "demo" in tables
    second.close()
