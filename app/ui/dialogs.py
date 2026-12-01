"""Diálogos de producto y de ajuste de stock."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.errors import InventoryError, ValidationError
from app.core.models import BcvRate, Category, Product
from app.core.money import format_rate_value, format_usd_amount, parse_usd
from app.core.validators import clean_name
from app.db.repos.categories import CategoryRepo
from app.db.repos.products import ProductRepo
from app.services.images import ImageService

IMAGE_FILTER = "Imágenes (*.jpg *.jpeg *.png *.webp *.bmp *.gif *.tif *.tiff)"


@dataclass(frozen=True, slots=True)
class ProductFormData:
    name: str
    sku: str | None
    category_id: int | None
    price_usd_cents: int
    stock: int
    min_stock: int
    description: str | None
    image_source: Path | None = None
    remove_image: bool = False


class ProductDialog(QDialog):
    """Alta y edición. No toca la base: la ventana principal aplica los cambios."""

    def __init__(
        self,
        parent,
        *,
        categories: list[Category],
        category_repo: CategoryRepo,
        images: ImageService,
        product: Product | None = None,
    ) -> None:
        super().__init__(parent)
        self.category_repo = category_repo
        self.images = images
        self.product = product
        self.data: ProductFormData | None = None
        self._new_image: Path | None = None
        self._remove_image = False

        self.setWindowTitle("Editar producto" if product else "Nuevo producto")
        self.setMinimumWidth(620)
        self._build_ui(categories)
        self._load_product()

    # ------------------------------------------------------------------ UI
    def _build_ui(self, categories: list[Category]) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(14)

        title = QLabel("Editar producto" if self.product else "Nuevo producto")
        title.setObjectName("title")
        root.addWidget(title)

        content = QHBoxLayout()
        content.setSpacing(20)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Ej. Café Molido 500g")
        self.name_edit.setMaxLength(120)
        form.addRow("Nombre *", self.name_edit)

        self.sku_edit = QLineEdit()
        self.sku_edit.setPlaceholderText("Opcional, ej. CAF-001")
        self.sku_edit.setMaxLength(40)
        form.addRow("SKU", self.sku_edit)

        category_row = QWidget()
        category_layout = QHBoxLayout(category_row)
        category_layout.setContentsMargins(0, 0, 0, 0)
        category_layout.setSpacing(6)
        self.category_combo = QComboBox()
        self.category_combo.addItem("Sin categoría", None)
        for category in categories:
            self.category_combo.addItem(category.name, category.id)
        self.new_category_btn = QPushButton("Nueva…")
        self.new_category_btn.setToolTip("Crear una categoría nueva")
        self.new_category_btn.clicked.connect(self._create_category)
        category_layout.addWidget(self.category_combo, 1)
        category_layout.addWidget(self.new_category_btn)
        form.addRow("Categoría", category_row)

        self.price_edit = QLineEdit()
        self.price_edit.setPlaceholderText("0,00")
        form.addRow("Precio (USD) *", self.price_edit)

        self.stock_spin = QSpinBox()
        self.stock_spin.setRange(0, 1_000_000)
        self.stock_spin.setSuffix(" und")
        self.stock_spin.setFixedHeight(34)
        form.addRow("Stock inicial", self.stock_spin)

        self.stock_note = QLabel(
            "El stock se modifica con «Ajustar stock» para conservar la auditoría."
        )
        self.stock_note.setObjectName("muted")
        self.stock_note.setWordWrap(True)
        form.addRow("", self.stock_note)

        self.min_stock_spin = QSpinBox()
        self.min_stock_spin.setRange(0, 1_000_000)
        self.min_stock_spin.setSuffix(" und")
        self.min_stock_spin.setFixedHeight(34)
        self.min_stock_spin.setToolTip("Aviso de stock bajo cuando el stock llegue a este valor")
        form.addRow("Stock mínimo", self.min_stock_spin)

        content.addLayout(form, 1)

        image_column = QVBoxLayout()
        image_column.setSpacing(8)
        self.preview = QLabel("Sin foto")
        self.preview.setObjectName("imagePreview")
        self.preview.setFixedSize(150, 150)
        self.preview.setAlignment(Qt.AlignCenter)
        image_column.addWidget(self.preview, 0, Qt.AlignHCenter)

        self.choose_image_btn = QPushButton("Elegir foto…")
        self.choose_image_btn.clicked.connect(self._choose_image)
        image_column.addWidget(self.choose_image_btn)

        self.remove_image_btn = QPushButton("Quitar foto")
        self.remove_image_btn.setObjectName("danger")
        self.remove_image_btn.setEnabled(False)
        self.remove_image_btn.clicked.connect(self._remove_photo)
        image_column.addWidget(self.remove_image_btn)
        image_column.addStretch(1)
        content.addLayout(image_column)

        root.addLayout(content)

        description_label = QLabel("Descripción")
        description_label.setObjectName("muted")
        root.addWidget(description_label)
        self.description_edit = QPlainTextEdit()
        self.description_edit.setPlaceholderText("Detalles opcionales del producto")
        self.description_edit.setFixedHeight(72)
        root.addWidget(self.description_edit)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        save_button = self.buttons.button(QDialogButtonBox.Save)
        save_button.setText("Guardar")
        save_button.setObjectName("primary")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

    def _load_product(self) -> None:
        if self.product is None:
            self.stock_note.setVisible(False)
            self._render_preview(None)
            return

        self.name_edit.setText(self.product.name)
        self.sku_edit.setText(self.product.sku or "")
        if self.product.category_id is not None:
            index = self.category_combo.findData(self.product.category_id)
            if index >= 0:
                self.category_combo.setCurrentIndex(index)
        self.price_edit.setText(format_usd_amount(self.product.price_usd_cents))
        self.stock_spin.setValue(self.product.stock)
        self.stock_spin.setEnabled(False)
        self.stock_note.setVisible(True)
        self.min_stock_spin.setValue(self.product.min_stock)
        self.description_edit.setPlainText(self.product.description or "")
        self._render_preview(
            self.images.resolve(self.product.thumb_path or self.product.image_path)
        )

    # -------------------------------------------------------------- Acciones
    def _create_category(self) -> None:
        text, accepted = QInputDialog.getText(
            self, "Nueva categoría", "Nombre de la categoría:"
        )
        if not accepted:
            return
        try:
            category = self.category_repo.create(text)
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo crear", str(exc))
            return
        self.category_combo.addItem(category.name, category.id)
        self.category_combo.setCurrentIndex(self.category_combo.count() - 1)

    def _choose_image(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Elegir foto del producto", "", IMAGE_FILTER
        )
        if not filename:
            return
        pixmap = QPixmap(filename)
        if pixmap.isNull():
            QMessageBox.warning(
                self, "Imagen no válida", "No se pudo abrir ese archivo como imagen."
            )
            return
        self._new_image = Path(filename)
        self._remove_image = False
        self._render_preview(Path(filename))

    def _remove_photo(self) -> None:
        self._new_image = None
        self._remove_image = True
        self._render_preview(None)

    def _render_preview(self, path: Path | None) -> None:
        if path is not None and path.is_file():
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self.preview.setPixmap(
                    pixmap.scaled(
                        150,
                        150,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                )
                self.remove_image_btn.setEnabled(True)
                return
        self.preview.clear()
        self.preview.setText("Sin foto")
        self.remove_image_btn.setEnabled(
            bool(self.product and (self.product.image_path or self.product.thumb_path))
            and not self._remove_image
        )

    # -------------------------------------------------------------- Validación
    def accept(self) -> None:
        try:
            name = clean_name(self.name_edit.text())
        except ValidationError as exc:
            QMessageBox.warning(self, "Falta el nombre", str(exc))
            self.name_edit.setFocus()
            return

        price_text = self.price_edit.text().strip()
        if not price_text:
            QMessageBox.warning(self, "Falta el precio", "Ingresa el precio en USD.")
            self.price_edit.setFocus()
            return
        try:
            price = parse_usd(price_text)
        except ValidationError as exc:
            QMessageBox.warning(self, "Precio no válido", str(exc))
            self.price_edit.setFocus()
            return

        sku = self.sku_edit.text().strip() or None
        if sku is not None and len(sku) > 40:
            QMessageBox.warning(self, "SKU no válido", "El SKU no puede superar 40 caracteres.")
            self.sku_edit.setFocus()
            return

        description = self.description_edit.toPlainText().strip() or None
        if description is not None and len(description) > 2000:
            QMessageBox.warning(
                self, "Descripción muy larga", "Máximo 2000 caracteres."
            )
            return

        self.data = ProductFormData(
            name=name,
            sku=sku,
            category_id=self.category_combo.currentData(),
            price_usd_cents=price,
            stock=self.stock_spin.value(),
            min_stock=self.min_stock_spin.value(),
            description=description,
            image_source=self._new_image,
            remove_image=self._remove_image,
        )
        super().accept()


class StockDialog(QDialog):
    """Entrada, salida o corrección exacta de stock, con auditoría."""

    def __init__(self, parent, product: Product, repo: ProductRepo) -> None:
        super().__init__(parent)
        self.product = product
        self.repo = repo
        self.adjusted: Product | None = None

        self.setWindowTitle(f"Ajustar stock — {product.name}")
        self.setMinimumWidth(460)
        self._build_ui()
        self._on_operation_changed()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        title = QLabel(self.product.name)
        title.setObjectName("title")
        root.addWidget(title)

        current = QLabel(f"Stock actual: {self.product.stock} und")
        current.setObjectName("muted")
        root.addWidget(current)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.operation_combo = QComboBox()
        self.operation_combo.addItem("Entrada (+)", "in")
        self.operation_combo.addItem("Salida (−)", "out")
        self.operation_combo.addItem("Fijar stock exacto", "set")
        form.addRow("Operación", self.operation_combo)

        self.quantity_spin = QSpinBox()
        self.quantity_spin.setRange(1, 1_000_000)
        self.quantity_spin.setSuffix(" und")
        self.quantity_spin.setFixedHeight(34)
        form.addRow("Cantidad", self.quantity_spin)

        self.reason_combo = QComboBox()
        self.reason_combo.addItem("Compra / reposición", "purchase")
        self.reason_combo.addItem("Ajuste / conteo físico", "adjustment")
        self.reason_combo.addItem("Importación", "import")
        form.addRow("Motivo", self.reason_combo)

        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("Opcional: ej. merma, conteo físico…")
        form.addRow("Nota", self.note_edit)

        root.addLayout(form)

        self.result_label = QLabel("")
        self.result_label.setObjectName("muted")
        root.addWidget(self.result_label)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        save_button = self.buttons.button(QDialogButtonBox.Save)
        save_button.setText("Guardar")
        save_button.setObjectName("primary")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        self.operation_combo.currentIndexChanged.connect(self._on_operation_changed)
        self.quantity_spin.valueChanged.connect(self._update_result)

    def _on_operation_changed(self) -> None:
        operation = self.operation_combo.currentData()
        exact = operation == "set"
        self.reason_combo.setEnabled(not exact)
        if exact:
            self.quantity_spin.setMinimum(0)
            self.quantity_spin.setValue(self.product.stock)
        else:
            if self.quantity_spin.minimum() == 0:
                self.quantity_spin.setMinimum(1)
            if self.quantity_spin.value() == 0:
                self.quantity_spin.setValue(1)
        self._update_result()

    def _update_result(self) -> None:
        operation = self.operation_combo.currentData()
        quantity = self.quantity_spin.value()
        if operation == "in":
            result = self.product.stock + quantity
        elif operation == "out":
            result = self.product.stock - quantity
        else:
            result = quantity

        save_button = self.buttons.button(QDialogButtonBox.Save)
        if result < 0:
            self.result_label.setText("No hay stock suficiente para esa salida.")
            self.result_label.setStyleSheet("color: #b91c1c; font-weight: 600;")
            save_button.setEnabled(False)
        else:
            self.result_label.setText(f"Stock resultante: {result} und")
            self.result_label.setStyleSheet("")
            save_button.setEnabled(True)

    def accept(self) -> None:
        operation = self.operation_combo.currentData()
        quantity = self.quantity_spin.value()
        note = self.note_edit.text().strip() or None
        try:
            if operation == "set":
                self.adjusted = self.repo.set_stock(self.product.id, quantity, note)
            else:
                delta = quantity if operation == "in" else -quantity
                self.adjusted = self.repo.adjust_stock(
                    self.product.id,
                    delta,
                    self.reason_combo.currentData(),
                    note,
                )
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo ajustar el stock", str(exc))
            return
        super().accept()


class RateHistoryDialog(QDialog):
    """Historial de tasas BCV registradas, de la más reciente a la más antigua."""

    SOURCE_LABELS = {
        "bcv": "BCV",
        "manual": "Manual",
        "fallback": "Respaldo",
    }

    def __init__(self, parent, rates: list[BcvRate]) -> None:
        super().__init__(parent)
        self.rates = rates

        self.setWindowTitle("Historial de tasas BCV")
        self.setMinimumSize(620, 380)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        title = QLabel("Historial de tasas BCV")
        title.setObjectName("title")
        root.addWidget(title)

        hint = QLabel(
            "Cada consulta o cambio manual queda registrado. "
            "La fila marcada como «vigente» es la que se usa para los precios en Bs."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Fecha valor", "Tasa (Bs/USD)", "Origen", "Registrada"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        root.addWidget(self.table, 1)

        if self.rates:
            self._fill_table()
        else:
            empty = QLabel("Todavía no hay tasas registradas.")
            empty.setObjectName("muted")
            empty.setAlignment(Qt.AlignCenter)
            root.addWidget(empty)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.buttons.button(QDialogButtonBox.Close).setText("Cerrar")
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

    def _fill_table(self) -> None:
        self.table.setRowCount(len(self.rates))
        for row, rate in enumerate(self.rates):
            source = self.SOURCE_LABELS.get(rate.source, rate.source)
            if rate.is_current:
                source += " · vigente"

            values = (
                rate.value_date or "—",
                format_rate_value(rate.rate_micros),
                source,
                self._short_datetime(rate.fetched_at),
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column in (1,):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if rate.is_current:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(row, column, item)
        self.table.setCurrentCell(-1, -1)
        self.table.clearSelection()

    @staticmethod
    def _short_datetime(value: str) -> str:
        try:
            date_part, time_part = value.split(" ", 1)
            year, month, day = date_part.split("-")
        except ValueError:
            return value
        return f"{day}/{month}/{year} {time_part[:5]}"
