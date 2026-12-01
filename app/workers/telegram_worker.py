"""Hilo que mantiene el bot de Telegram escuchando sin bloquear la UI."""

from __future__ import annotations

import asyncio
import logging
import traceback

from PySide6.QtCore import QThread, Signal

from app.bot.app import build_application, run_application
from app.config import Config
from app.core.errors import TelegramConfigError
from app.core.logsafe import redact_secrets
from app.db.connection import Database

LOGGER = logging.getLogger(__name__)


class TelegramWorker(QThread):
    status_changed = Signal(str)
    failed = Signal(str)
    pending_changed = Signal()

    def __init__(self, config: Config, db: Database, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.db = db
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._stop_requested = False

    def run(self) -> None:  # ejecutado en el hilo del worker
        try:
            asyncio.run(self._run())
        except TelegramConfigError as exc:
            message = redact_secrets(str(exc))
            LOGGER.error("Bot sin configurar: %s", message)
            self.failed.emit(message)
        except Exception as exc:  # noqa: BLE001 - nunca debe tumbar la app
            # El traceback se formatea aquí y se redacta antes de registrarlo:
            # python-telegram-bot incluye el token en InvalidToken.
            detail = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            )
            LOGGER.error(
                "El bot de Telegram se detuvo por un error:\n%s",
                redact_secrets(detail),
            )
            self.failed.emit(
                redact_secrets(f"Error inesperado del bot: {exc}")
            )

    async def _run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event()
        if self._stop_requested:
            self._stop_event.set()
        self.status_changed.emit("Conectando…")

        application = build_application(
            self.config,
            self.db,
            on_pending=self.pending_changed.emit,
        )
        await run_application(
            application,
            self._stop_event,
            on_ready=lambda: self.status_changed.emit("Activo"),
        )

    def stop(self) -> None:
        self._stop_requested = True
        loop = self._loop
        event = self._stop_event
        if loop is not None and event is not None:
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                # El bucle ya terminó.
                pass
