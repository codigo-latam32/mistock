"""Lectura del pie de foto que acompaña a un producto enviado al bot.

Formatos aceptados:
    Café Molido 500g | 4,50 | 12 | Bebidas | CAF-001
    Nombre: Café Molido 500g
    Precio: 4,50
    Stock: 12
    Categoría: Bebidas
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.errors import ValidationError
from app.core.money import parse_usd

_ALIASES = {
    "nombre": "name",
    "producto": "name",
    "precio": "price",
    "precio usd": "price",
    "stock": "stock",
    "cantidad": "stock",
    "categoria": "category",
    "categoría": "category",
    "sku": "sku",
    "codigo": "sku",
    "código": "sku",
    "descripcion": "description",
    "descripción": "description",
}
_LINE_RE = re.compile(r"^\s*([^:]{2,24})\s*:\s*(.+?)\s*$")


@dataclass(frozen=True, slots=True)
class CapturedProduct:
    name: str
    price_usd_cents: int
    stock: int
    sku: str | None = None
    category: str | None = None
    description: str | None = None


def parse_caption(text: str) -> CapturedProduct:
    raw = (text or "").strip()
    if not raw:
        raise ValidationError("El mensaje no tiene texto.")

    fields: dict[str, str] = {}
    plain_lines: list[str] = []
    for line in raw.splitlines():
        match = _LINE_RE.match(line)
        if match:
            key = _ALIASES.get(match.group(1).strip().casefold())
            if key is not None:
                fields[key] = match.group(2).strip()
                continue
        plain_lines.append(line.strip())

    if not fields.get("name"):
        if len(plain_lines) == 1 and "|" in plain_lines[0]:
            parts = [part.strip() for part in plain_lines[0].split("|")]
            _assign_positions(fields, parts)
        elif plain_lines:
            _assign_positions(fields, plain_lines)

    name = (fields.get("name") or "").strip()
    if not name:
        raise ValidationError(
            "No encontré el nombre. Usa «Nombre: ...» o el formato "
            "«Nombre | Precio | Stock»."
        )

    price_raw = fields.get("price")
    if not price_raw:
        raise ValidationError("Falta el precio en USD.")
    try:
        price_cents = parse_usd(price_raw)
    except ValidationError as exc:
        raise ValidationError(f"Precio no válido: {exc}") from exc

    stock_raw = (fields.get("stock") or "0").strip().lower()
    stock_raw = stock_raw.removesuffix("und").strip()
    try:
        stock = int(stock_raw)
    except ValueError as exc:
        raise ValidationError("El stock debe ser un número entero.") from exc
    if stock < 0:
        raise ValidationError("El stock no puede ser negativo.")

    return CapturedProduct(
        name=name,
        price_usd_cents=price_cents,
        stock=stock,
        sku=_optional(fields.get("sku")),
        category=_optional(fields.get("category")),
        description=_optional(fields.get("description")),
    )


def _assign_positions(fields: dict[str, str], parts: list[str]) -> None:
    names = ("name", "price", "stock", "category", "sku", "description")
    for key, value in zip(names, parts):
        if value and not fields.get(key):
            fields[key] = value


def _optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if cleaned.casefold() in {"", "-", "sin", "ninguna", "ninguno"}:
        return None
    return cleaned
