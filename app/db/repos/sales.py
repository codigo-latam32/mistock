"""Repositorio de ventas: registro atomico, anulacion e informes.

Una venta descuenta stock y deja un movimiento por producto dentro de la
misma transaccion. La anulacion devuelve el stock y conserva el historial.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from app.core.errors import InsufficientStock, NotFound, ValidationError
from app.core.models import Sale, SaleItem
from app.core.money import usd_cents_to_bs_cents
from app.core.validators import clean_optional_text, ensure_int
from app.db.connection import Database

MAX_HISTORY = 1000


@dataclass(frozen=True, slots=True)
class SaleLine:
    """Linea a vender. ``unit_price_usd_cents`` None usa el precio del catalogo."""

    product_id: int
    quantity: int
    unit_price_usd_cents: int | None = None


@dataclass(frozen=True, slots=True)
class SalesTotals:
    count: int
    items: int
    total_usd_cents: int
    total_bs_cents: int


@dataclass(frozen=True, slots=True)
class TopProduct:
    name: str
    quantity: int
    total_usd_cents: int


def _period_filter(
    column: str, date_from: str | None, date_to: str | None
) -> tuple[str, list[object]]:
    clauses: list[str] = []
    params: list[object] = []
    if date_from:
        clauses.append(f"date({column}, 'localtime') >= ?")
        params.append(date_from)
    if date_to:
        clauses.append(f"date({column}, 'localtime') <= ?")
        params.append(date_to)
    return (" AND " + " AND ".join(clauses) if clauses else ""), params


class SalesRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    # --------------------------------------------------------------- Registro
    def create(
        self,
        lines: list[SaleLine],
        *,
        note: str | None = None,
        rate_micros: int | None = None,
    ) -> Sale:
        if not lines:
            raise ValidationError("La venta no tiene productos.")
        cleaned_note = clean_optional_text(note, "nota", 500)
        if rate_micros is not None:
            ensure_int(rate_micros, "tasa", min_value=1)

        prepared: list[tuple[int, str, str | None, int, int, int]] = []
        totals_by_product: dict[int, int] = {}

        with self.db.transaction() as conn:
            for line in lines:
                product_id = ensure_int(line.product_id, "producto", min_value=1)
                quantity = ensure_int(
                    line.quantity, "cantidad", min_value=1, max_value=1_000_000
                )
                row = conn.execute(
                    "SELECT id, name, sku, price_usd_cents, stock, is_active "
                    "FROM products WHERE id = ?",
                    (product_id,),
                ).fetchone()
                if row is None:
                    raise NotFound(f"No existe el producto con id {product_id}.")
                if not bool(row["is_active"]):
                    raise ValidationError(
                        f"«{row['name']}» está inactivo y no se puede vender."
                    )
                if line.unit_price_usd_cents is None:
                    unit_price = int(row["price_usd_cents"])
                else:
                    unit_price = ensure_int(
                        line.unit_price_usd_cents,
                        "precio",
                        min_value=0,
                    )
                line_total = unit_price * quantity
                prepared.append(
                    (
                        product_id,
                        str(row["name"]),
                        row["sku"],
                        unit_price,
                        quantity,
                        line_total,
                    )
                )
                totals_by_product[product_id] = (
                    totals_by_product.get(product_id, 0) + quantity
                )

            # Validar stock agregado: dos lineas del mismo producto suman.
            for product_id, quantity in totals_by_product.items():
                row = conn.execute(
                    "SELECT name, stock FROM products WHERE id = ?", (product_id,)
                ).fetchone()
                if quantity > int(row["stock"]):
                    raise InsufficientStock(
                        f"Stock insuficiente de «{row['name']}»: "
                        f"hay {row['stock']} y se intenta vender {quantity}."
                    )

            total_usd = sum(item[5] for item in prepared)
            total_bs = (
                usd_cents_to_bs_cents(total_usd, rate_micros)
                if rate_micros is not None
                else None
            )
            cursor = conn.execute(
                """
                INSERT INTO sales (
                    total_usd_cents, rate_micros, total_bs_cents, note
                ) VALUES (?, ?, ?, ?)
                """,
                (total_usd, rate_micros, total_bs, cleaned_note),
            )
            sale_id = int(cursor.lastrowid)

            for (
                product_id,
                name,
                sku,
                unit_price,
                quantity,
                line_total,
            ) in prepared:
                conn.execute(
                    """
                    INSERT INTO sale_items (
                        sale_id, product_id, name, sku,
                        unit_price_usd_cents, quantity, line_total_usd_cents
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sale_id,
                        product_id,
                        name,
                        sku,
                        unit_price,
                        quantity,
                        line_total,
                    ),
                )

            for product_id, quantity in totals_by_product.items():
                conn.execute(
                    "UPDATE products SET stock = stock - ?, "
                    "updated_at = datetime('now') WHERE id = ?",
                    (quantity, product_id),
                )
                conn.execute(
                    """
                    INSERT INTO stock_movements (product_id, delta, reason, note)
                    VALUES (?, ?, 'sale', ?)
                    """,
                    (product_id, -quantity, f"Venta #{sale_id}"),
                )

        return self.get(sale_id)

    # --------------------------------------------------------------- Consulta
    def get(self, sale_id: int) -> Sale:
        row = self.db.connection().execute(
            "SELECT * FROM sales WHERE id = ?", (sale_id,)
        ).fetchone()
        if row is None:
            raise NotFound(f"No existe la venta con id {sale_id}.")
        items = self.db.connection().execute(
            "SELECT * FROM sale_items WHERE sale_id = ? ORDER BY id",
            (sale_id,),
        ).fetchall()
        sale = Sale.from_row(row)
        sale_items = tuple(SaleItem.from_row(item) for item in items)
        return replace(
            sale,
            items=sale_items,
            item_count=sum(item.quantity for item in sale_items),
        )

    def history(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = MAX_HISTORY,
    ) -> list[Sale]:
        limit = ensure_int(limit, "limite", min_value=1, max_value=MAX_HISTORY)
        where, params = _period_filter("s.sold_at", date_from, date_to)
        rows = self.db.connection().execute(
            f"""
            SELECT s.*, COALESCE(SUM(si.quantity), 0) AS item_count
            FROM sales s
            LEFT JOIN sale_items si ON si.sale_id = s.id
            WHERE 1 = 1{where}
            GROUP BY s.id
            ORDER BY s.sold_at DESC, s.id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
        return [Sale.from_row(row) for row in rows]

    def totals(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> SalesTotals:
        where, params = _period_filter("s.sold_at", date_from, date_to)
        row = self.db.connection().execute(
            f"""
            SELECT
              (SELECT COUNT(*) FROM sales s
               WHERE s.status = 'completed'{where}) AS count,
              (SELECT COALESCE(SUM(si.quantity), 0)
               FROM sale_items si JOIN sales s ON s.id = si.sale_id
               WHERE s.status = 'completed'{where}) AS items,
              (SELECT COALESCE(SUM(s.total_usd_cents), 0) FROM sales s
               WHERE s.status = 'completed'{where}) AS usd,
              (SELECT COALESCE(SUM(s.total_bs_cents), 0) FROM sales s
               WHERE s.status = 'completed'{where}) AS bs
            """,
            (*params, *params, *params, *params),
        ).fetchone()
        return SalesTotals(
            count=int(row["count"]),
            items=int(row["items"]),
            total_usd_cents=int(row["usd"]),
            total_bs_cents=int(row["bs"]),
        )

    def top_products(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 10,
    ) -> list[TopProduct]:
        limit = ensure_int(limit, "limite", min_value=1, max_value=100)
        where, params = _period_filter("s.sold_at", date_from, date_to)
        rows = self.db.connection().execute(
            f"""
            SELECT si.name AS name,
                   SUM(si.quantity) AS quantity,
                   SUM(si.line_total_usd_cents) AS total
            FROM sale_items si
            JOIN sales s ON s.id = si.sale_id
            WHERE s.status = 'completed'{where}
            GROUP BY COALESCE(si.product_id, -si.id), si.name
            ORDER BY quantity DESC, total DESC, name
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
        return [
            TopProduct(
                name=str(row["name"]),
                quantity=int(row["quantity"]),
                total_usd_cents=int(row["total"]),
            )
            for row in rows
        ]

    # --------------------------------------------------------------- Anulacion
    def cancel(self, sale_id: int, *, note: str | None = None) -> Sale:
        """Anula la venta, reintegra el stock y deja auditoria."""
        cleaned_note = clean_optional_text(note, "nota", 500)
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT id, status FROM sales WHERE id = ?", (sale_id,)
            ).fetchone()
            if row is None:
                raise NotFound(f"No existe la venta con id {sale_id}.")
            if row["status"] == "cancelled":
                raise ValidationError("Esta venta ya está anulada.")

            items = conn.execute(
                "SELECT product_id, quantity FROM sale_items WHERE sale_id = ?",
                (sale_id,),
            ).fetchall()
            for item in items:
                product_id = item["product_id"]
                if product_id is None:
                    continue
                exists = conn.execute(
                    "SELECT 1 FROM products WHERE id = ?", (product_id,)
                ).fetchone()
                if exists is None:
                    continue
                quantity = int(item["quantity"])
                conn.execute(
                    "UPDATE products SET stock = stock + ?, "
                    "updated_at = datetime('now') WHERE id = ?",
                    (quantity, product_id),
                )
                audit_note = f"Anulación venta #{sale_id}"
                if cleaned_note:
                    audit_note = f"{audit_note}: {cleaned_note}"
                conn.execute(
                    """
                    INSERT INTO stock_movements (product_id, delta, reason, note)
                    VALUES (?, ?, 'adjustment', ?)
                    """,
                    (product_id, quantity, audit_note),
                )

            conn.execute(
                "UPDATE sales SET status = 'cancelled', "
                "cancelled_at = datetime('now') WHERE id = ?",
                (sale_id,),
            )

        return self.get(sale_id)
