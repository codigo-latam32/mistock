"""Repositorio de la tasa BCV.

La tasa vigente es la unica fila con is_current = 1. Cada cambio inserta
una fila nueva (nunca se sobrescribe) para conservar el historial. La
consulta automatica a bcv.org.ve vive en app/services/rates.py.
"""

from __future__ import annotations

from datetime import date

from app.core.errors import NotFound, ValidationError
from app.core.models import BcvRate
from app.db.connection import Database

RATE_SOURCES = frozenset({"bcv", "manual", "fallback"})


class RateRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def current(self) -> BcvRate | None:
        row = self.db.connection().execute(
            "SELECT * FROM bcv_rates WHERE is_current = 1"
        ).fetchone()
        return BcvRate.from_row(row) if row is not None else None

    def require_current(self) -> BcvRate:
        rate = self.current()
        if rate is None:
            raise NotFound("Todavia no hay una tasa BCV registrada.")
        return rate

    def set_rate(
        self,
        rate_micros: int,
        *,
        source: str = "manual",
        value_date: str | None = None,
        raw_payload: str | None = None,
    ) -> BcvRate:
        if isinstance(rate_micros, bool) or not isinstance(rate_micros, int):
            raise ValidationError("La tasa debe ser un numero entero de micros.")
        if rate_micros <= 0:
            raise ValidationError("La tasa debe ser mayor que cero.")
        if source not in RATE_SOURCES:
            raise ValidationError(f"Origen de tasa no valido: {source}.")

        with self.db.transaction() as conn:
            conn.execute("UPDATE bcv_rates SET is_current = 0 WHERE is_current = 1")
            cursor = conn.execute(
                """
                INSERT INTO bcv_rates (
                    rate_micros, source, value_date, raw_payload, is_current
                ) VALUES (?, ?, ?, ?, 1)
                """,
                (
                    rate_micros,
                    source,
                    value_date or date.today().isoformat(),
                    raw_payload,
                ),
            )
            rate_id = int(cursor.lastrowid)

        return self.get(rate_id)

    def get(self, rate_id: int) -> BcvRate:
        row = self.db.connection().execute(
            "SELECT * FROM bcv_rates WHERE id = ?", (rate_id,)
        ).fetchone()
        if row is None:
            raise NotFound(f"No existe la tasa con id {rate_id}.")
        return BcvRate.from_row(row)

    def touch(self, rate_id: int) -> BcvRate:
        """Marca la fila como consultada ahora sin crear otra entrada."""
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE bcv_rates SET fetched_at = datetime('now') WHERE id = ?",
                (rate_id,),
            )
            if cursor.rowcount == 0:
                raise NotFound(f"No existe la tasa con id {rate_id}.")
        return self.get(rate_id)

    def history(self, limit: int = 30) -> list[BcvRate]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValidationError("El limite debe estar entre 1 y 500.")
        rows = self.db.connection().execute(
            "SELECT * FROM bcv_rates ORDER BY fetched_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [BcvRate.from_row(row) for row in rows]
