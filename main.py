"""Punto de entrada de MiStock (Fase 5).

Uso:
    python main.py
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import Config, load_config
from app.core.logsafe import install_secret_filter
from app.db.connection import Database
from app.db.migrations import apply_migrations
from app.resources import resource_path
from app.ui.main_window import MainWindow
from app.ui.style import APP_STYLESHEET

LOGGER = logging.getLogger("mistock")


def _light_palette() -> QPalette:
    """Paleta clara fija, independiente del tema del escritorio.

    Sin esto, en escritorios con tema oscuro Qt pinta de negro los widgets
    que no tienen estilo propio (QSpinBox, popup del QComboBox, indicador
    del QCheckBox) y el texto oscuro de la hoja de estilos queda ilegible.
    """
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: "#f6f7f9",
        QPalette.ColorRole.WindowText: "#1f2937",
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#fbfcfd",
        QPalette.ColorRole.Text: "#1f2937",
        QPalette.ColorRole.Button: "#ffffff",
        QPalette.ColorRole.ButtonText: "#1f2937",
        QPalette.ColorRole.BrightText: "#ffffff",
        QPalette.ColorRole.Highlight: "#2563eb",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#111827",
        QPalette.ColorRole.ToolTipText: "#ffffff",
        QPalette.ColorRole.PlaceholderText: "#9ca3af",
        QPalette.ColorRole.Link: "#2563eb",
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (
        QPalette.ColorRole.Text,
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#9ca3af"))
    return palette


def _setup_logging(config: Config) -> None:
    log_file = config.data_dir / "logs" / "app.log"
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    # httpx registra las URLs de Telegram, que incluyen el token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    install_secret_filter()


def _install_exception_hook() -> None:
    def handle(exc_type, exc_value, exc_traceback) -> None:
        LOGGER.critical(
            "Error no controlado", exc_info=(exc_type, exc_value, exc_traceback)
        )
        QMessageBox.critical(
            None,
            "Error inesperado",
            f"Ocurrió un error inesperado:\n\n{exc_value}\n\n"
            "El detalle quedó guardado en data/logs/app.log.",
        )

    sys.excepthook = handle


def main() -> int:
    config = load_config()
    config.ensure_dirs()
    _setup_logging(config)

    db = Database(config.db_path)
    apply_migrations(db)

    app = QApplication(sys.argv)
    app.setApplicationName("MiStock")
    app.setApplicationDisplayName("MiStock")
    app.setOrganizationName("MiStock")
    app.setStyle("Fusion")
    app.setPalette(_light_palette())
    app.setStyleSheet(APP_STYLESHEET)
    icon_path = resource_path("assets", "icon.png")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    _install_exception_hook()

    lock = QLockFile(str(config.data_dir / "app.lock"))
    if not lock.tryLock(100):
        QMessageBox.warning(
            None,
            "MiStock",
            "Ya hay otra instancia del programa abierta.",
        )
        db.close()
        return 1

    window = MainWindow(db, config)
    window.show()
    LOGGER.info("Aplicación iniciada. Datos en %s", config.data_dir)

    try:
        return app.exec()
    finally:
        db.close()
        lock.unlock()
        LOGGER.info("Aplicación cerrada.")


if __name__ == "__main__":
    raise SystemExit(main())
