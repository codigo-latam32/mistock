"""Migraciones versionadas mediante PRAGMA user_version.

Cada archivo NNN_nombre.sql se aplica una sola vez y dentro de una
transaccion, de modo que una migracion fallida no deja la base a medias.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .connection import Database

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _split_statements(script: str) -> list[str]:
    """Divide un script SQL respetando triggers (BEGIN ... END;)."""
    statements: list[str] = []
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            if statement:
                statements.append(statement)
            buffer = ""
    remainder = buffer.strip()
    if remainder:
        statements.append(remainder)
    return statements


def available_migrations() -> dict[int, Path]:
    migrations: dict[int, Path] = {}
    for path in sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql")):
        migrations[int(path.name[:3])] = path
    return migrations


def latest_version() -> int:
    migrations = available_migrations()
    return max(migrations) if migrations else 0


def apply_migrations(db: Database) -> int:
    """Aplica las migraciones pendientes y devuelve la version final."""
    conn = db.connection()
    current = int(conn.execute("PRAGMA user_version").fetchone()[0])
    migrations = available_migrations()

    for version in sorted(migrations):
        if version <= current:
            continue
        path = migrations[version]
        script = path.read_text(encoding="utf-8")
        with db.transaction() as tx:
            for statement in _split_statements(script):
                tx.execute(statement)
            tx.execute(f"PRAGMA user_version = {int(version)}")
        current = version

    return current
