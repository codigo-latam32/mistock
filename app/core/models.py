"""Modelos de dominio (dataclasses inmutables)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Category:
    id: int
    name: str
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Category":
        return cls(id=row["id"], name=row["name"], created_at=row["created_at"])


@dataclass(frozen=True, slots=True)
class Product:
    id: int
    sku: str | None
    name: str
    description: str | None
    category_id: int | None
    price_usd_cents: int
    stock: int
    min_stock: int
    image_path: str | None
    thumb_path: str | None
    source: str
    is_active: bool
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Product":
        return cls(
            id=row["id"],
            sku=row["sku"],
            name=row["name"],
            description=row["description"],
            category_id=row["category_id"],
            price_usd_cents=row["price_usd_cents"],
            stock=row["stock"],
            min_stock=row["min_stock"],
            image_path=row["image_path"],
            thumb_path=row["thumb_path"],
            source=row["source"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True, slots=True)
class StockMovement:
    id: int
    product_id: int
    delta: int
    reason: str
    note: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "StockMovement":
        return cls(
            id=row["id"],
            product_id=row["product_id"],
            delta=row["delta"],
            reason=row["reason"],
            note=row["note"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True, slots=True)
class PendingProduct:
    id: int
    update_id: int | None
    file_unique_id: str | None
    chat_id: int
    from_user_id: int | None
    username: str | None
    caption_raw: str | None
    name: str | None
    price_usd_cents: int | None
    stock: int | None
    sku: str | None
    category: str | None
    description: str | None
    min_stock: int | None
    local_image_path: str | None
    status: str
    error_msg: str | None
    product_id: int | None
    received_at: str
    reviewed_at: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "PendingProduct":
        return cls(
            id=row["id"],
            update_id=row["update_id"],
            file_unique_id=row["file_unique_id"],
            chat_id=row["chat_id"],
            from_user_id=row["from_user_id"],
            username=row["username"],
            caption_raw=row["caption_raw"],
            name=row["parsed_name"],
            price_usd_cents=row["parsed_price_cents"],
            stock=row["parsed_stock"],
            sku=row["parsed_sku"],
            category=row["parsed_category"],
            description=row["parsed_description"],
            min_stock=row["parsed_min_stock"],
            local_image_path=row["local_image_path"],
            status=row["status"],
            error_msg=row["error_msg"],
            product_id=row["product_id"],
            received_at=row["received_at"],
            reviewed_at=row["reviewed_at"],
        )


@dataclass(frozen=True, slots=True)
class SaleItem:
    id: int
    sale_id: int
    product_id: int | None
    name: str
    sku: str | None
    unit_price_usd_cents: int
    quantity: int
    line_total_usd_cents: int

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "SaleItem":
        return cls(
            id=row["id"],
            sale_id=row["sale_id"],
            product_id=row["product_id"],
            name=row["name"],
            sku=row["sku"],
            unit_price_usd_cents=row["unit_price_usd_cents"],
            quantity=row["quantity"],
            line_total_usd_cents=row["line_total_usd_cents"],
        )


@dataclass(frozen=True, slots=True)
class Sale:
    id: int
    sold_at: str
    total_usd_cents: int
    rate_micros: int | None
    total_bs_cents: int | None
    note: str | None
    status: str
    cancelled_at: str | None
    items: tuple[SaleItem, ...] = ()
    item_count: int = 0

    @property
    def is_cancelled(self) -> bool:
        return self.status == "cancelled"

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Sale":
        return cls(
            id=row["id"],
            sold_at=row["sold_at"],
            total_usd_cents=row["total_usd_cents"],
            rate_micros=row["rate_micros"],
            total_bs_cents=row["total_bs_cents"],
            note=row["note"],
            status=row["status"],
            cancelled_at=row["cancelled_at"],
            item_count=(
                row["item_count"] if "item_count" in row.keys() else 0
            ),
        )


@dataclass(frozen=True, slots=True)
class BcvRate:
    id: int
    rate_micros: int
    source: str
    value_date: str | None
    fetched_at: str
    is_current: bool

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "BcvRate":
        return cls(
            id=row["id"],
            rate_micros=row["rate_micros"],
            source=row["source"],
            value_date=row["value_date"],
            fetched_at=row["fetched_at"],
            is_current=bool(row["is_current"]),
        )
