"""Worker que consulta la tasa BCV sin bloquear la interfaz."""

from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from app.core.errors import InventoryError
from app.services.rates import RateService

LOGGER = logging.getLogger(__name__)


class BcvWorker(QThread):
    succeeded = Signal(object)  # BcvRate
    failed = Signal(str)

    def __init__(self, service: RateService, parent=None) -> None:
        super().__init__(parent)
        self.service = service

    def run(self) -> None:  # ejecutado en el hilo del worker
        try:
            rate = self.service.refresh()
        except InventoryError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - nunca debe tumbar la UI
            LOGGER.exception("Error inesperado consultando la tasa BCV")
            self.failed.emit(f"Error inesperado: {exc}")
        else:
            self.succeeded.emit(rate)
