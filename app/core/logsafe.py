"""Utilidades para que los tokens nunca terminen en los registros."""

from __future__ import annotations

import logging
import re

# Tokens de Telegram: ``123456789:AA...`` y también dentro de una URL
# ``.../bot123456789:AA.../getMe``. El grupo del prefijo bot es opcional.
_TOKEN_RE = re.compile(r"(bot)?(\d{5,}):[A-Za-z0-9_-]{10,}")


def _redact_match(match: re.Match[str]) -> str:
    prefix = match.group(1) or ""
    return f"{prefix}{match.group(2)}:<redacted>"


def redact_secrets(text: str) -> str:
    return _TOKEN_RE.sub(_redact_match, text)


class TokenRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact_secrets(arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        elif isinstance(record.args, dict):
            record.args = {
                key: redact_secrets(value) if isinstance(value, str) else value
                for key, value in record.args.items()
            }
        return True


class RedactingFormatter(logging.Formatter):
    """Envuelve un formateador y limpia también los tracebacks.

    El filtro de registro no puede tocar ``exc_info`` porque el texto del
    traceback se genera después; por eso se redacta el resultado final.
    """

    def __init__(self, inner: logging.Formatter) -> None:
        super().__init__()
        self._inner = inner

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(self._inner.format(record))


def install_secret_filter() -> None:
    """Añade el filtro a todos los handlers ya configurados."""
    root = logging.getLogger()
    for handler in root.handlers:
        handler.addFilter(TokenRedactionFilter())
        formatter = handler.formatter
        if not isinstance(formatter, RedactingFormatter):
            handler.setFormatter(RedactingFormatter(formatter or logging.Formatter()))
