"""Repositorio de categorias."""

from __future__ import annotations

import sqlite3

from app.core.errors import DuplicateCategory, NotFound, ValidationError
from app.core.models import Category
from app.core.validators import clean_name
from app.db.connection import Database, spanish_key


class CategoryRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, name: str) -> Category:
        cleaned = clean_name(name, "nombre de la categoria", 80)
        try:
            with self.db.transaction() as conn:
                cursor = conn.execute(
                    "INSERT INTO categories (name, name_key) VALUES (?, ?)",
                    (cleaned, spanish_key(cleaned)),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicateCategory(f"Ya existe la categoria «{cleaned}».") from exc
        return self.require(int(cursor.lastrowid))

    def get(self, category_id: int) -> Category | None:
        row = self.db.connection().execute(
            "SELECT * FROM categories WHERE id = ?", (category_id,)
        ).fetchone()
        return Category.from_row(row) if row is not None else None

    def get_by_name(self, name: str) -> Category | None:
        row = self.db.connection().execute(
            "SELECT * FROM categories WHERE name_key = ?",
            (spanish_key(name.strip()),),
        ).fetchone()
        return Category.from_row(row) if row is not None else None

    def require(self, category_id: int) -> Category:
        category = self.get(category_id)
        if category is None:
            raise NotFound(f"No existe la categoria con id {category_id}.")
        return category

    def list(self) -> list[Category]:
        rows = self.db.connection().execute(
            "SELECT * FROM categories ORDER BY name COLLATE SPANISH_NOCASE"
        ).fetchall()
        return [Category.from_row(row) for row in rows]

    def rename(self, category_id: int, name: str) -> Category:
        cleaned = clean_name(name, "nombre de la categoria", 80)
        try:
            with self.db.transaction() as conn:
                cursor = conn.execute(
                    "UPDATE categories SET name = ?, name_key = ? WHERE id = ?",
                    (cleaned, spanish_key(cleaned), category_id),
                )
                if cursor.rowcount == 0:
                    raise NotFound(f"No existe la categoria con id {category_id}.")
        except sqlite3.IntegrityError as exc:
            raise DuplicateCategory(f"Ya existe la categoria «{cleaned}».") from exc
        return self.require(category_id)

    def delete(self, category_id: int) -> None:
        with self.db.transaction() as conn:
            cursor = conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
            if cursor.rowcount == 0:
                raise NotFound(f"No existe la categoria con id {category_id}.")


def ensure_category(conn: sqlite3.Connection, category_id: int) -> None:
    """Valida la FK dentro de una transaccion abierta."""
    if isinstance(category_id, bool) or not isinstance(category_id, int):
        raise ValidationError("La categoria debe ser un id entero.")
    row = conn.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone()
    if row is None:
        raise NotFound(f"No existe la categoria con id {category_id}.")
