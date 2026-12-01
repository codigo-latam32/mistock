"""Utilidades de fecha/hora.

SQLite guarda las fechas en UTC con formato 'YYYY-MM-DD HH:MM:SS'.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def humanize_age(value: str | None, *, now: datetime | None = None) -> str:
    moment = parse_utc(value)
    if moment is None:
        return "fecha desconocida"

    current = now or utc_now()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)

    seconds = max(0, int((current - moment).total_seconds()))
    if seconds < 60:
        return "recién"

    minutes = seconds // 60
    if minutes < 60:
        return f"hace {minutes} min"

    hours = minutes // 60
    if hours < 24:
        return f"hace {hours} h"

    days = hours // 24
    if days < 30:
        return f"hace {days} d"

    months = days // 30
    if months < 12:
        return f"hace {months} mes" + ("es" if months > 1 else "")

    years = days // 365
    return f"hace {years} año" + ("s" if years > 1 else "")


def is_older_than(
    value: str | None, hours: float, *, now: datetime | None = None
) -> bool:
    moment = parse_utc(value)
    if moment is None:
        return True
    current = now or utc_now()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current - moment > timedelta(hours=hours)
