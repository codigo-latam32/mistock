"""Punto de entrada de MiStock.

Uso:
    python main.py
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config import Config, load_config
from app.core.errors import InventoryError
from app.core.logsafe import install_secret_filter
from app.db.connection import Database
from app.db.migrations import apply_migrations
from app.db.repos.products import ProductRepo
from app.db.repos.settings import SettingsRepo
from app.resources import resource_path
from app.services.importer import import_inventory
from app.ui.import_flow import describe_result
from app.ui.main_window import MainWindow
from app.ui.style import APP_STYLESHEET
from app.ui.welcome_dialog import WelcomeDialog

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


def _run_app(config: Config, app: QApplication) -> int:
    """Bucle principal: bienvenida, ventana y reimportación desde el menú."""
    mark_welcome_done = False

    while True:
        db = Database(config.db_path)
        apply_migrations(db)
        settings = SettingsRepo(db)
        if mark_welcome_done:
            settings.set("welcome_done", "1")
            mark_welcome_done = False

        if not settings.get_bool("welcome_done"):
            if ProductRepo(db).count() > 0:
                # Instalacion existente que actualiza: no le mostramos la
                # bienvenida; ya tiene su inventario.
                settings.set("welcome_done", "1")
            else:
                dialog = WelcomeDialog(None, data_dir=config.data_dir)
                if (
                    dialog.exec() != QDialog.DialogCode.Accepted
                    or dialog.action is None
                ):
                    db.close()
                    LOGGER.info("Primer arranque cancelado por el usuario.")
                    return 0
                if dialog.action == "import":
                    folder = dialog.selected_folder
                    db.close()
                    if folder is None:
                        continue
                    try:
                        result = import_inventory(folder, config.data_dir)
                    except InventoryError as exc:
                        QMessageBox.warning(None, "No se pudo importar", str(exc))
                        continue
                    QMessageBox.information(
                        None, "Inventario importado", describe_result(result)
                    )
                    config = load_config()
                    mark_welcome_done = True
                    continue
                settings.set("welcome_done", "1")

        window = MainWindow(db, config)
        window.show()
        LOGGER.info("Aplicación iniciada. Datos en %s", config.data_dir)
        code = app.exec()
        folder = window.import_folder
        window.deleteLater()
        db.close()

        if folder is None:
            return code

        try:
            result = import_inventory(folder, config.data_dir)
        except InventoryError as exc:
            QMessageBox.warning(None, "No se pudo importar", str(exc))
            continue
        QMessageBox.information(
            None, "Inventario importado", describe_result(result)
        )
        config = load_config()
        LOGGER.info("Reabriendo MiStock tras importar desde %s", folder)


def main() -> int:
    config = load_config()
    config.ensure_dirs()
    _setup_logging(config)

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
        return 1

    try:
        return _run_app(config, app)
    finally:
        lock.unlock()
        LOGGER.info("Aplicación cerrada.")


if __name__ == "__main__":
    raise SystemExit(main())
