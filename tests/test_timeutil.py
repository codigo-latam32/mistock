from __future__ import annotations

from datetime import datetime, timezone

from app.core.timeutil import humanize_age, is_older_than, parse_utc

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def test_parse_utc_accepts_sqlite_format_and_z():
    assert parse_utc("2026-11-27 10:00:00") == datetime(
        2026, 11, 27, 10, 0, tzinfo=timezone.utc
    )
    assert parse_utc("2026-11-27T10:00:00Z") == datetime(
        2026, 11, 27, 10, 0, tzinfo=timezone.utc
    )
    assert parse_utc(None) is None
    assert parse_utc("no es fecha") is None


def test_humanize_age_buckets():
    assert humanize_age("2026-11-27 11:59:40", now=NOW) == "recién"
    assert humanize_age("2026-11-27 11:35:00", now=NOW) == "hace 25 min"
    assert humanize_age("2026-11-27 10:00:00", now=NOW) == "hace 2 h"
    assert humanize_age("2026-11-25 12:00:00", now=NOW) == "hace 2 d"
    assert humanize_age(None, now=NOW) == "fecha desconocida"


def test_is_older_than_uses_hours():
    assert is_older_than("2026-11-27 10:00:00", 3, now=NOW) is False
    assert is_older_than("2026-11-27 10:00:00", 1, now=NOW) is True
    assert is_older_than(None, 1, now=NOW) is True
