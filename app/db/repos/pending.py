"""Bandeja de entrada de productos capturados por Telegram."""

from __future__ import annotations

import sqlite3

from app.core.errors import NotFound, ValidationError
from app.core.models import PendingProduct
from app.db.connection import Database

PENDING_STATUSES = frozenset({"pending", "approved", "rejected", "error"})


class PendingRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(
        self,
        *,
        chat_id: int,
        update_id: int | None = None,
        file_unique_id: str | None = None,
        from_user_id: int | None = None,
        username: str | None = None,
        caption_raw: str | None = None,
        name: str | None = None,
        price_usd_cents: int | None = None,
        stock: int | None = None,
        sku: str | None = None,
        category: str | None = None,
        description: str | None = None,
        min_stock: int | None = 0,
        local_image_path: str | None = None,
        photo_file_id: str | None = None,
    ) -> PendingProduct:
        if not isinstance(chat_id, int) or isinstance(chat_id, bool):
            raise ValidationError("El chat de Telegram no es válido.")
        for label, value in (
            ("precio", price_usd_cents),
            ("stock", stock),
            ("stock mínimo", min_stock),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value < 0
            ):
                raise ValidationError(f"El {label} no es válido.")

        existing = self._find_existing(update_id, file_unique_id)
        if existing is not None:
            if existing.status == "pending":
                return existing
            raise ValidationError(
                "Esa captura ya fue revisada. Envía una foto nueva o usa /nuevo."
            )

        try:
            with self.db.transaction() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO telegram_inbox (
                        update_id, file_unique_id, chat_id, from_user_id,
                        username, caption_raw, parsed_name, parsed_price_cents,
                        parsed_stock, parsed_sku, parsed_category,
                        parsed_description, parsed_min_stock, local_image_path,
                        photo_file_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        update_id,
                        file_unique_id,
                        chat_id,
                        from_user_id,
                        username,
                        caption_raw,
                        name,
                        price_usd_cents,
                        stock,
                        sku,
                        category,
                        description,
                        min_stock,
                        local_image_path,
                        photo_file_id,
                    ),
                )
                pending_id = int(cursor.lastrowid)
        except sqlite3.IntegrityError:
            existing = self._find_existing(update_id, file_unique_id)
            if existing is not None:
                if existing.status == "pending":
                    return existing
                raise ValidationError(
                    "Esa captura ya fue revisada. Envía una foto nueva o usa /nuevo."
                )
            raise

        return self.get(pending_id)

    def _find_existing(
        self, update_id: int | None, file_unique_id: str | None
    ) -> PendingProduct | None:
        conn = self.db.connection()
        row = None
        if update_id is not None:
            row = conn.execute(
                "SELECT * FROM telegram_inbox WHERE update_id = ?", (update_id,)
            ).fetchone()
        if row is None and file_unique_id:
            row = conn.execute(
                "SELECT * FROM telegram_inbox WHERE file_unique_id = ?",
                (file_unique_id,),
            ).fetchone()
        return PendingProduct.from_row(row) if row is not None else None

    def get(self, pending_id: int) -> PendingProduct:
        row = self.db.connection().execute(
            "SELECT * FROM telegram_inbox WHERE id = ?", (pending_id,)
        ).fetchone()
        if row is None:
            raise NotFound(f"No existe el producto pendiente con id {pending_id}.")
        return PendingProduct.from_row(row)

    def list(
        self, status: str = "pending", limit: int = 100
    ) -> list[PendingProduct]:
        if status not in PENDING_STATUSES:
            raise ValidationError(f"Estado de pendiente no válido: {status}.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValidationError("El límite debe estar entre 1 y 500.")
        rows = self.db.connection().execute(
            """
            SELECT * FROM telegram_inbox
            WHERE status = ?
            ORDER BY received_at DESC, id DESC
            LIMIT ?
            """,
            (status, limit),
        ).fetchall()
        return [PendingProduct.from_row(row) for row in rows]

    def count(self, status: str = "pending") -> int:
        if status not in PENDING_STATUSES:
            raise ValidationError(f"Estado de pendiente no válido: {status}.")
        row = self.db.connection().execute(
            "SELECT COUNT(*) AS total FROM telegram_inbox WHERE status = ?",
            (status,),
        ).fetchone()
        return int(row["total"])

    def mark_approved(self, pending_id: int, product_id: int) -> PendingProduct:
        self._set_status(pending_id, "approved", product_id=product_id)
        return self.get(pending_id)

    def mark_rejected(self, pending_id: int, reason: str | None = None) -> PendingProduct:
        self._set_status(pending_id, "rejected", error_msg=reason)
        return self.get(pending_id)

    def mark_error(self, pending_id: int, message: str) -> PendingProduct:
        self._set_status(pending_id, "error", error_msg=message)
        return self.get(pending_id)

    def _set_status(
        self,
        pending_id: int,
        status: str,
        *,
        product_id: int | None = None,
        error_msg: str | None = None,
    ) -> None:
        if status not in PENDING_STATUSES or status == "pending":
            raise ValidationError("Estado final de pendiente no válido.")
        with self.db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE telegram_inbox
                SET status = ?, product_id = ?, error_msg = ?,
                    reviewed_at = datetime('now')
                WHERE id = ? AND status = 'pending'
                """,
                (status, product_id, error_msg, pending_id),
            )
            if cursor.rowcount == 0:
                raise NotFound(
                    f"No hay un pendiente activo con id {pending_id}."
                )
