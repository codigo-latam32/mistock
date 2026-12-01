from __future__ import annotations

import io
import logging

from app.core.logsafe import (
    RedactingFormatter,
    TokenRedactionFilter,
    redact_secrets,
)

_TOKEN = "123456789:" + "A" * 30


def test_redact_secrets_hides_token_in_url():
    text = "POST https://api.telegram.org/bot123456789:AAHsecret-token/getMe"
    redacted = redact_secrets(text)

    assert "AAHsecret-token" not in redacted
    assert "bot123456789:<redacted>" in redacted


def test_redact_secrets_hides_bare_token():
    text = f"El token `{_TOKEN}` fue rechazado por el servidor."

    redacted = redact_secrets(text)

    assert _TOKEN not in redacted
    assert "123456789:<redacted>" in redacted


def test_filter_redacts_message_and_args():
    record = logging.LogRecord(
        "httpx",
        logging.INFO,
        __file__,
        1,
        "POST %s",
        ("https://api.telegram.org/bot123456789:AAHsecret-token/getMe",),
        None,
    )

    TokenRedactionFilter().filter(record)

    assert "AAHsecret-token" not in record.getMessage()
    assert "<redacted>" in record.getMessage()


def test_redacting_formatter_cleans_exception_traceback():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(
        RedactingFormatter(logging.Formatter("%(levelname)s %(message)s"))
    )
    logger = logging.getLogger("test.logsafe.traceback")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.DEBUG)

    try:
        raise ValueError(f"The token `{_TOKEN}` was rejected")
    except ValueError:
        logger.exception("El bot se detuvo")

    output = stream.getvalue()
    assert _TOKEN not in output
    assert "123456789:<redacted>" in output
    assert "Traceback" in output
