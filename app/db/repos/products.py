"""Repositorio de productos: CRUD, busqueda FTS y movimientos de stock."""

from __future__ import annotations

import re
import sqlite3

from app.core.errors import DuplicateSKU, InsufficientStock, NotFound, ValidationError
from app.core.models import Product, StockMovement
from app.core.validators import clean_name, clean_optional_text, clean_sku, ensure_int
from app.db.connection import Database
from app.db.repos.categories import ensure_category

STOCK_REASONS = frozenset(
    {"initial", "purchase", "sale", "adjustment", "telegram", "import"}
)

_UPDATABLE = frozenset(
    {
        "name",
        "description",
        "sku",
        "category_id",
        "price_usd_cents",
        "min_stock",
        "image_path",
        "thumb_path",
    }
)

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _build_fts_query(query: str) -> str | None:
    """Convierte texto libre en una consulta FTS5 segura con prefijos."""
    tokens = _TOKEN_RE.findall(query)
    if not tokens:
        return None
    return " AND ".join(f'"{token}"*' for token in tokens)


class ProductRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ CRUD
    def create(
        self,
        *,
        name: str,
        price_usd_cents: int,
        stock: int = 0,
        sku: str | None = None,
        description: str | None = None,
        category_id: int | None = None,
        min_stock: int = 0,
        image_path: str | None = None,
        thumb_path: str | None = None,
        source: str = "pc",
    ) -> Product:
        cleaned_name = clean_name(name)
        price = ensure_int(price_usd_cents, "precio", min_value=0)
        initial_stock = ensure_int(stock, "stock", min_value=0)
        minimum = ensure_int(min_stock, "stock minimo", min_value=0)
        cleaned_sku = clean_sku(sku)
        cleaned_description = clean_optional_text(description, "descripcion")
        cleaned_image = clean_optional_text(image_path, "ruta de imagen", 500)
        cleaned_thumb = clean_optional_text(thumb_path, "ruta de miniatura", 500)
        if source not in {"pc", "telegram"}:
            raise ValidationError("El origen del producto no es valido.")

        try:
            with self.db.transaction() as conn:
                if category_id is not None:
                    ensure_category(conn, category_id)
                cursor = conn.execute(
                    """
                    INSERT INTO products (
                        sku, name, description, category_id, price_usd_cents,
                        stock, min_stock, image_path, thumb_path, source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cleaned_sku,
                        cleaned_name,
                        cleaned_description,
                        category_id,
                        price,
                        initial_stock,
                        minimum,
                        cleaned_image,
                        cleaned_thumb,
                        source,
                    ),
                )
                product_id = int(cursor.lastrowid)
                if initial_stock > 0:
                    conn.execute(
                        """
                        INSERT INTO stock_movements (product_id, delta, reason, note)
                        VALUES (?, ?, 'initial', ?)
                        """,
                        (product_id, initial_stock, "Stock inicial"),
                    )
        except sqlite3.IntegrityError as exc:
            if "sku" in str(exc).lower():
                raise DuplicateSKU(f"Ya existe un producto con el SKU «{cleaned_sku}».") from exc
            raise

        return self.require(product_id)

    def get(self, product_id: int) -> Product | None:
        row = self.db.connection().execute(
            "SELECT * FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        return Product.from_row(row) if row is not None else None

    def require(self, product_id: int) -> Product:
        product = self.get(product_id)
        if product is None:
            raise NotFound(f"No existe el producto con id {product_id}.")
        return product

    def get_by_sku(self, sku: str) -> Product | None:
        row = self.db.connection().execute(
            "SELECT * FROM products WHERE sku = ?", (sku.strip(),)
        ).fetchone()
        return Product.from_row(row) if row is not None else None

    def update(self, product_id: int, **fields: object) -> Product:
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise ValidationError(
                "Campos no editables: " + ", ".join(sorted(unknown))
            )
        if not fields:
            return self.require(product_id)

        cleaned: dict[str, object] = {}
        if "name" in fields:
            cleaned["name"] = clean_name(fields["name"])  # type: ignore[arg-type]
        if "description" in fields:
            cleaned["description"] = clean_optional_text(
                fields["description"], "descripcion"  # type: ignore[arg-type]
            )
        if "sku" in fields:
            cleaned["sku"] = clean_sku(fields["sku"])  # type: ignore[arg-type]
        if "category_id" in fields:
            category_id = fields["category_id"]
            if category_id is not None:
                category_id = ensure_int(category_id, "categoria", min_value=1)  # type: ignore[arg-type]
            cleaned["category_id"] = category_id
        if "price_usd_cents" in fields:
            cleaned["price_usd_cents"] = ensure_int(
                fields["price_usd_cents"], "precio", min_value=0  # type: ignore[arg-type]
            )
        if "min_stock" in fields:
            cleaned["min_stock"] = ensure_int(
                fields["min_stock"], "stock minimo", min_value=0  # type: ignore[arg-type]
            )
        if "image_path" in fields:
            cleaned["image_path"] = clean_optional_text(
                fields["image_path"], "ruta de imagen", 500  # type: ignore[arg-type]
            )
        if "thumb_path" in fields:
            cleaned["thumb_path"] = clean_optional_text(
                fields["thumb_path"], "ruta de miniatura", 500  # type: ignore[arg-type]
            )

        assignments = ", ".join(f"{column} = ?" for column in cleaned)
        values = list(cleaned.values()) + [product_id]

        try:
            with self.db.transaction() as conn:
                self._require_row(conn, product_id)
                if cleaned.get("category_id") is not None:
                    ensure_category(conn, cleaned["category_id"])  # type: ignore[arg-type]
                conn.execute(
                    f"UPDATE products SET {assignments}, "
                    "updated_at = datetime('now') WHERE id = ?",
                    values,
                )
        except sqlite3.IntegrityError as exc:
            if "sku" in str(exc).lower():
                raise DuplicateSKU("Ya existe un producto con ese SKU.") from exc
            raise

        return self.require(product_id)

    def deactivate(self, product_id: int) -> None:
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE products SET is_active = 0, updated_at = datetime('now') "
                "WHERE id = ?",
                (product_id,),
            )
            if cursor.rowcount == 0:
                raise NotFound(f"No existe el producto con id {product_id}.")

    def activate(self, product_id: int) -> None:
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE products SET is_active = 1, updated_at = datetime('now') "
                "WHERE id = ?",
                (product_id,),
            )
            if cursor.rowcount == 0:
                raise NotFound(f"No existe el producto con id {product_id}.")

    # --------------------------------------------------------------- Inventario
    def adjust_stock(
        self,
        product_id: int,
        delta: int,
        reason: str = "adjustment",
        note: str | None = None,
    ) -> Product:
        ensure_int(delta, "delta", min_value=None)
        if delta == 0:
            raise ValidationError("El ajuste de stock no puede ser cero.")
        if reason not in STOCK_REASONS:
            raise ValidationError(f"Motivo de movimiento no valido: {reason}.")
        cleaned_note = clean_optional_text(note, "nota", 500)

        with self.db.transaction() as conn:
            row = self._require_row(conn, product_id)
            if not bool(row["is_active"]):
                raise ValidationError("No se puede ajustar el stock de un producto inactivo.")
            new_stock = int(row["stock"]) + delta
            if new_stock < 0:
                raise InsufficientStock(
                    f"Stock insuficiente: hay {row['stock']} y se intenta quitar {-delta}."
                )
            conn.execute(
                "UPDATE products SET stock = ?, updated_at = datetime('now') "
                "WHERE id = ?",
                (new_stock, product_id),
            )
            conn.execute(
                """
                INSERT INTO stock_movements (product_id, delta, reason, note)
                VALUES (?, ?, ?, ?)
                """,
                (product_id, delta, reason, cleaned_note),
            )

        return self.require(product_id)

    def set_stock(
        self, product_id: int, new_stock: int, note: str | None = None
    ) -> Product:
        target = ensure_int(new_stock, "stock", min_value=0)
        current = self.require(product_id)
        delta = target - current.stock
        if delta == 0:
            return current
        return self.adjust_stock(product_id, delta, "adjustment", note)

    def movements(self, product_id: int) -> list[StockMovement]:
        rows = self.db.connection().execute(
            """
            SELECT * FROM stock_movements
            WHERE product_id = ?
            ORDER BY created_at, id
            """,
            (product_id,),
        ).fetchall()
        return [StockMovement.from_row(row) for row in rows]

    def list_low_stock(self) -> list[Product]:
        rows = self.db.connection().execute(
            """
            SELECT * FROM products
            WHERE is_active = 1 AND min_stock > 0 AND stock <= min_stock
            ORDER BY (stock - min_stock), name COLLATE SPANISH_NOCASE
            """
        ).fetchall()
        return [Product.from_row(row) for row in rows]

    # ---------------------------------------------------------------- Busqueda
    def search(
        self,
        query: str = "",
        *,
        category_id: int | None = None,
        include_inactive: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Product]:
        if not isinstance(query, str):
            raise ValidationError("La busqueda debe ser texto.")
        limit = ensure_int(limit, "limite", min_value=1, max_value=500)
        offset = ensure_int(offset, "desplazamiento", min_value=0)
        if category_id is not None:
            category_id = ensure_int(category_id, "categoria", min_value=1)

        category_clause = " AND p.category_id = ?" if category_id is not None else ""
        active_clause = "" if include_inactive else " AND p.is_active = 1"

        fts_query = _build_fts_query(query)
        if query.strip() and fts_query is None:
            return []

        params: list[object] = []
        if fts_query is not None:
            sql = f"""
                SELECT p.* FROM products_fts
                JOIN products p ON p.id = products_fts.rowid
                WHERE products_fts MATCH ?{category_clause}{active_clause}
                ORDER BY p.name COLLATE SPANISH_NOCASE, p.id
                LIMIT ? OFFSET ?
            """
            params.append(fts_query)
        else:
            sql = f"""
                SELECT p.* FROM products p
                WHERE 1 = 1{category_clause}{active_clause}
                ORDER BY p.name COLLATE SPANISH_NOCASE, p.id
                LIMIT ? OFFSET ?
            """

        if category_id is not None:
            params.append(category_id)
        params.extend([limit, offset])

        rows = self.db.connection().execute(sql, params).fetchall()
        return [Product.from_row(row) for row in rows]

    def count_matching(
        self,
        query: str = "",
        *,
        category_id: int | None = None,
        include_inactive: bool = False,
    ) -> int:
        """Cuenta los productos que devolveria search() con el mismo filtro."""
        if not isinstance(query, str):
            raise ValidationError("La busqueda debe ser texto.")
        if category_id is not None:
            category_id = ensure_int(category_id, "categoria", min_value=1)

        category_clause = " AND p.category_id = ?" if category_id is not None else ""
        active_clause = "" if include_inactive else " AND p.is_active = 1"
        fts_query = _build_fts_query(query)
        if query.strip() and fts_query is None:
            return 0

        params: list[object] = []
        if fts_query is not None:
            sql = f"""
                SELECT COUNT(*) AS total FROM products_fts
                JOIN products p ON p.id = products_fts.rowid
                WHERE products_fts MATCH ?{category_clause}{active_clause}
            """
            params.append(fts_query)
        else:
            sql = f"""
                SELECT COUNT(*) AS total FROM products p
                WHERE 1 = 1{category_clause}{active_clause}
            """
        if category_id is not None:
            params.append(category_id)

        row = self.db.connection().execute(sql, params).fetchone()
        return int(row["total"])

    def count(self, *, include_inactive: bool = True) -> int:
        where = "" if include_inactive else " WHERE is_active = 1"
        row = self.db.connection().execute(
            f"SELECT COUNT(*) AS total FROM products{where}"
        ).fetchone()
        return int(row["total"])

    # ---------------------------------------------------------------- Internos
    @staticmethod
    def _require_row(conn: sqlite3.Connection, product_id: int) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if row is None:
            raise NotFound(f"No existe el producto con id {product_id}.")
        return row
