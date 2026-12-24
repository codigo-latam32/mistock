"""Utilidades monetarias.

Reglas del proyecto:
- El precio en USD se guarda como entero de centavos.
- La tasa BCV se guarda como entero de micros (Bs/USD x 1.000.000).
- Los calculos en Bs usan Decimal con redondeo HALF_UP a 2 decimales.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .errors import ValidationError

_CENT = Decimal("0.01")
_UNIT = Decimal("1")
_RATE_SCALE = Decimal("1000000")

_NUMBER_RE = re.compile(r"-?\d[\d.,]*")


def _normalize_number(token: str) -> str:
    token = token.strip()
    negative = token.startswith("-")
    if negative:
        token = token[1:]
    if not token or not any(char.isdigit() for char in token):
        raise ValidationError(f"«{token}» no es un monto valido.")

    has_comma = "," in token
    has_dot = "." in token

    if has_comma and has_dot:
        decimal_sep = "," if token.rfind(",") > token.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        token = token.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif has_comma or has_dot:
        sep = "," if has_comma else "."
        if token.count(sep) > 1:
            token = token.replace(sep, "")
        else:
            integer_part, _, decimal_part = token.partition(sep)
            # En formato venezolano la coma es siempre decimal: "1,234" es
            # 1,234 USD. El punto con tres decimales se interpreta como miles
            # ("1.234" = 1234 USD): asi se conserva la compatibilidad previa.
            if (
                sep == "."
                and len(decimal_part) == 3
                and integer_part not in ("", "0")
            ):
                token = token.replace(sep, "")
            else:
                token = token.replace(sep, ".")

    return ("-" if negative else "") + token


def _parse_decimal(raw: str | int | float | Decimal) -> Decimal:
    if isinstance(raw, Decimal):
        value = raw
    elif isinstance(raw, bool):
        raise ValidationError("El monto debe ser texto o numero.")
    elif isinstance(raw, (int, float)):
        value = Decimal(str(raw))
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            raise ValidationError("El monto esta vacio.")
        match = _NUMBER_RE.search(text)
        if not match:
            raise ValidationError(f"«{raw}» no es un monto valido.")
        try:
            value = Decimal(_normalize_number(match.group(0)))
        except (InvalidOperation, ValueError) as exc:
            raise ValidationError(f"«{raw}» no es un monto valido.") from exc
    else:
        raise ValidationError("El monto debe ser texto o numero.")

    if not value.is_finite():
        raise ValidationError("El monto no es valido.")
    if value < 0:
        raise ValidationError("El monto no puede ser negativo.")
    return value


def parse_usd(raw: str | int | float | Decimal) -> int:
    """Convierte '12,50', '$12.50' o '12' a centavos enteros."""
    value = _parse_decimal(raw)
    return int((value * 100).quantize(_UNIT, rounding=ROUND_HALF_UP))


def parse_rate(raw: str | int | float | Decimal) -> int:
    """Convierte '36,5872' a micros (36.587.200)."""
    value = _parse_decimal(raw)
    micros = int((value * _RATE_SCALE).quantize(_UNIT, rounding=ROUND_HALF_UP))
    if micros <= 0:
        raise ValidationError("La tasa debe ser mayor que cero.")
    return micros


def cents_to_usd(cents: int) -> Decimal:
    if cents < 0:
        raise ValidationError("El precio no puede ser negativo.")
    return (Decimal(cents) / 100).quantize(_CENT, rounding=ROUND_HALF_UP)


def usd_to_bs(cents: int, rate_micros: int) -> Decimal:
    """Calcula Bs a partir de centavos USD y la tasa en micros."""
    if cents < 0:
        raise ValidationError("El precio no puede ser negativo.")
    if rate_micros <= 0:
        raise ValidationError("La tasa debe ser mayor que cero.")
    bs = Decimal(cents) * Decimal(rate_micros) / (Decimal(100) * _RATE_SCALE)
    return bs.quantize(_CENT, rounding=ROUND_HALF_UP)


def usd_cents_to_bs_cents(cents: int, rate_micros: int) -> int:
    """Calcula el total en centavos de bolivar, ya redondeado a 2 decimales."""
    return int(usd_to_bs(cents, rate_micros) * 100)


def _format_number(value: Decimal, decimals: int = 2) -> str:
    quantum = Decimal(1).scaleb(-decimals)
    rounded = value.quantize(quantum, rounding=ROUND_HALF_UP)
    text = f"{rounded:,.{decimals}f}"
    # Formato venezolano: 1.234,56
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def format_usd(cents: int) -> str:
    return "$" + _format_number(Decimal(cents) / 100)


def format_usd_amount(cents: int) -> str:
    """Cantidad sin simbolo, para precargar campos de edicion: '12,50'."""
    return _format_number(Decimal(cents) / 100)


def format_bs(value: Decimal) -> str:
    return _format_number(value) + " Bs"


def rate_to_decimal(rate_micros: int) -> Decimal:
    if rate_micros <= 0:
        raise ValidationError("La tasa debe ser mayor que cero.")
    return Decimal(rate_micros) / _RATE_SCALE


def format_rate_value(rate_micros: int) -> str:
    """Tasa sin sufijo, para precargar el dialogo: '36,5872'."""
    return _format_number(rate_to_decimal(rate_micros), 4)


def format_rate(rate_micros: int) -> str:
    return format_rate_value(rate_micros) + " Bs/USD"
