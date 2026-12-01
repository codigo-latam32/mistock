"""Ventana de aprobación de productos recibidos por Telegram."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.core.errors import InventoryError
from app.core.money import format_usd
from app.services.images import ImageService
from app.services.pending import PendingService


class PendingDialog(QDialog):
    changed = Signal()

    def __init__(
        self,
        parent,
        *,
        service: PendingService,
        images: ImageService,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.images = images
        self.items = []

        self.setWindowTitle("Productos pendientes de Telegram")
        self.setMinimumSize(760, 480)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        title = QLabel("Productos pendientes")
        title.setObjectName("title")
        root.addWidget(title)

        self.hint = QLabel(
            "Lo que llega por Telegram aparece aquí. Revisa la foto y los datos, "
            "y aprueba para agregarlo al catálogo."
        )
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        root.addWidget(self.hint)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Foto", "Producto", "USD", "Stock", "Categoría", "Recibido"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setIconSize(QSize(48, 48))
        self.table.verticalHeader().setDefaultSectionSize(60)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        for column in (2, 3, 4, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.table.setColumnWidth(0, 64)
        root.addWidget(self.table, 1)

        self.empty_label = QLabel("No hay productos pendientes.")
        self.empty_label.setObjectName("muted")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setVisible(False)
        root.addWidget(self.empty_label)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        footer.addWidget(self.count_label)
        footer.addStretch(1)

        self.refresh_btn = QPushButton("Actualizar")
        self.refresh_btn.clicked.connect(self.refresh)
        footer.addWidget(self.refresh_btn)

        self.reject_btn = QPushButton("Rechazar")
        self.reject_btn.setObjectName("danger")
        self.reject_btn.clicked.connect(self._reject)
        footer.addWidget(self.reject_btn)

        self.approve_btn = QPushButton("Aprobar")
        self.approve_btn.setObjectName("primary")
        self.approve_btn.clicked.connect(self._approve)
        footer.addWidget(self.approve_btn)

        self.close_btn = QPushButton("Cerrar")
        self.close_btn.clicked.connect(self.accept)
        footer.addWidget(self.close_btn)
        root.addLayout(footer)

        self.table.itemSelectionChanged.connect(self._update_buttons)

    def refresh(self) -> None:
        try:
            self.items = self.service.pending.list("pending", limit=200)
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo leer la bandeja", str(exc))
            self.items = []

        self.table.setRowCount(len(self.items))
        for row, item in enumerate(self.items):
            photo_item = QTableWidgetItem()
            photo_item.setData(Qt.UserRole, item.id)
            path = self.images.resolve(item.local_image_path)
            if path is not None and path.is_file():
                pixmap = QPixmap(str(path))
                if not pixmap.isNull():
                    photo_item.setIcon(
                        QIcon(
                            pixmap.scaled(
                                48,
                                48,
                                Qt.KeepAspectRatio,
                                Qt.SmoothTransformation,
                            )
                        )
                    )
            self.table.setItem(row, 0, photo_item)

            values = (
                item.name or "Sin nombre",
                format_usd(item.price_usd_cents or 0),
                f"{item.stock or 0} und",
                item.category or "—",
                self._short_datetime(item.received_at),
            )
            for column, text in enumerate(values, start=1):
                cell = QTableWidgetItem(text)
                if column in (2, 3):
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, column, cell)

        has_items = bool(self.items)
        self.table.setVisible(has_items)
        self.empty_label.setVisible(not has_items)
        self.count_label.setText(
            f"{len(self.items)} pendiente" + ("s" if len(self.items) != 1 else "")
        )

        if has_items:
            self.table.selectRow(0)
        self._update_buttons()

    def _update_buttons(self) -> None:
        enabled = self._selected_id() is not None
        self.approve_btn.setEnabled(enabled)
        self.reject_btn.setEnabled(enabled)

    def _selected_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.items):
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        value = item.data(Qt.UserRole)
        return int(value) if value is not None else None

    def _approve(self) -> None:
        pending_id = self._selected_id()
        if pending_id is None:
            return
        try:
            product = self.service.approve(pending_id)
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo aprobar", str(exc))
            return
        self.changed.emit()
        self.refresh()
        self.count_label.setText(
            f"Aprobado: {product.name} · {len(self.items)} pendiente"
            + ("s" if len(self.items) != 1 else "")
        )

    def _reject(self) -> None:
        pending_id = self._selected_id()
        if pending_id is None:
            return
        item = next((entry for entry in self.items if entry.id == pending_id), None)
        name = item.name if item is not None else "este producto"
        answer = QMessageBox.question(
            self,
            "Rechazar producto",
            f"¿Rechazar «{name}»?\n\nSe descarta la captura y su foto.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.service.reject(pending_id)
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo rechazar", str(exc))
            return
        self.changed.emit()
        self.refresh()

    @staticmethod
    def _short_datetime(value: str) -> str:
        try:
            date_part, time_part = value.split(" ", 1)
            year, month, day = date_part.split("-")
        except ValueError:
            return value
        return f"{day}/{month} {time_part[:5]}"
