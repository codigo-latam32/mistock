"""Diálogo de bienvenida para el primer arranque de MiStock."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.ui.import_flow import ask_import_source


class WelcomeDialog(QDialog):
    """Ofrece importar un inventario existente o empezar uno nuevo."""

    def __init__(self, parent=None, *, data_dir: Path) -> None:
        super().__init__(parent)
        self.data_dir = Path(data_dir)
        self.action: str | None = None
        self.selected_folder: Path | None = None

        self.setWindowTitle("Bienvenido a MiStock")
        self.setMinimumWidth(640)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        title = QLabel("Bienvenido a MiStock")
        title.setObjectName("title")
        root.addWidget(title)

        intro = QLabel(
            "Todo queda guardado en tu computadora, en la carpeta data/. "
            "Elige cómo quieres empezar:"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        import_hint = QLabel(
            "<b>Importar Inventario</b><br>"
            "¿Ya usabas una versión anterior de MiStock? Selecciona la "
            "carpeta de esa instalación (la que contiene data/) o directamente "
            "su carpeta data/. Se copiarán productos, fotos, ventas y la "
            "configuración de Telegram, con un respaldo previo."
        )
        import_hint.setWordWrap(True)
        import_hint.setObjectName("hint")
        root.addWidget(import_hint)

        create_hint = QLabel(
            "<b>Crear Inventario</b><br>"
            "Empieza con un catálogo vacío. Podrás añadir productos a mano o "
            "desde el bot de Telegram."
        )
        create_hint.setWordWrap(True)
        create_hint.setObjectName("hint")
        root.addWidget(create_hint)

        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        buttons.addStretch(1)

        self.import_btn = QPushButton("Importar Inventario")
        self.import_btn.setObjectName("primary")
        self.import_btn.setMinimumHeight(42)
        self.import_btn.clicked.connect(self._choose_import)
        buttons.addWidget(self.import_btn)

        self.create_btn = QPushButton("Crear Inventario")
        self.create_btn.setMinimumHeight(42)
        self.create_btn.clicked.connect(self._choose_create)
        buttons.addWidget(self.create_btn)
        root.addLayout(buttons)

        note = QLabel(
            "MiStock no busca instalaciones antiguas automáticamente: tú "
            "indicas la carpeta."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignRight)
        root.addWidget(note)

    def _choose_import(self) -> None:
        folder = ask_import_source(self, self.data_dir)
        if folder is None:
            return
        self.action = "import"
        self.selected_folder = folder
        self.accept()

    def _choose_create(self) -> None:
        self.action = "create"
        self.accept()
