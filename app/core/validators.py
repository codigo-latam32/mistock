"""Validaciones compartidas por repositorios y, mas adelante, por la UI y el bot."""

from __future__ import annotations

from .errors import ValidationError


def clean_name(value: str, field: str = "nombre", max_len: int = 120) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"El {field} es obligatorio.")
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValidationError(f"El {field} es obligatorio.")
    if len(cleaned) > max_len:
        raise ValidationError(f"El {field} no puede superar {max_len} caracteres.")
    return cleaned


def clean_optional_text(
    value: str | None, field: str = "texto", max_len: int = 2000
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"El {field} debe ser texto.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        raise ValidationError(f"El {field} no puede superar {max_len} caracteres.")
    return cleaned


def clean_sku(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("El SKU debe ser texto.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 40:
        raise ValidationError("El SKU no puede superar 40 caracteres.")
    return cleaned


def ensure_int(
    value: int,
    field: str,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"El campo {field} debe ser un numero entero.")
    if min_value is not None and value < min_value:
        raise ValidationError(f"El campo {field} no puede ser menor que {min_value}.")
    if max_value is not None and value > max_value:
        raise ValidationError(f"El campo {field} no puede ser mayor que {max_value}.")
    return value
