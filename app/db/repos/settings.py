"""Repositorio de configuracion clave/valor."""

from __future__ import annotations

from app.core.errors import ValidationError
from app.db.connection import Database


class SettingsRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, key: str, default: str | None = None) -> str | None:
        row = self.db.connection().execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row is not None else default

    def set(self, key: str, value: str | int | bool | None) -> None:
        if not isinstance(key, str) or not key.strip():
            raise ValidationError("La clave de configuracion es obligatoria.")
        text = None if value is None else str(value)
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = datetime('now')
                """,
                (key.strip(), text),
            )

    def get_int(self, key: str, default: int = 0) -> int:
        raw = self.get(key)
        if raw is None:
            return default
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default

    def get_bool(self, key: str, default: bool = False) -> bool:
        raw = self.get(key)
        if raw is None:
            return default
        return raw.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}

    def all(self) -> dict[str, str | None]:
        rows = self.db.connection().execute(
            "SELECT key, value FROM settings ORDER BY key"
        ).fetchall()
        return {row["key"]: row["value"] for row in rows}
