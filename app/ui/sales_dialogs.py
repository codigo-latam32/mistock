"""Dialogos del modulo de ventas: nueva venta, historial y detalle."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.core.errors import InventoryError, ValidationError
from app.core.models import Product, Sale
from app.core.money import (
    format_bs,
    format_rate,
    format_usd,
    format_usd_amount,
    parse_usd,
    usd_to_bs,
)
from app.db.repos.products import ProductRepo
from app.db.repos.sales import SaleLine, SalesRepo

STATUS_LABELS = {"completed": "Completada", "cancelled": "Anulada"}


def _local_datetime(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone()


def format_sale_datetime(value: str) -> str:
    parsed = _local_datetime(value)
    return parsed.strftime("%d/%m/%Y %H:%M") if parsed else value


def _money_item(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
    return item


def _text_item(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
    return item


def _make_table(headers: list[str], widths: dict[int, int] | None = None) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(38)
    table.horizontalHeader().setHighlightSections(False)
    table.horizontalHeader().setStretchLastSection(False)
    for column, width in (widths or {}).items():
        table.horizontalHeader().setSectionResizeMode(column, QHeaderView.Fixed)
        table.setColumnWidth(column, width)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    return table


class NewSaleDialog(QDialog):
    """Carrito de venta. Valida stock y registra todo en una transaccion."""

    def __init__(
        self,
        parent,
        *,
        products: ProductRepo,
        sales: SalesRepo,
        rate_micros: int | None,
    ) -> None:
        super().__init__(parent)
        self.products = products
        self.sales = sales
        self.rate_micros = rate_micros
        self.sale: Sale | None = None
        self._lines: list[dict] = []

        self.setWindowTitle("Nueva venta")
        self.setMinimumSize(860, 600)
        self._build_ui()
        self._refresh_totals()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        title = QLabel("Nueva venta")
        title.setObjectName("title")
        root.addWidget(title)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            "Buscar producto por nombre o SKU y pulsa Añadir…"
        )
        self.search_edit.returnPressed.connect(self._add_first_result)
        self.search_edit.textChanged.connect(self._search_products)
        self.add_btn = QPushButton("Añadir")
        self.add_btn.clicked.connect(self._add_selected_result)
        search_row.addWidget(self.search_edit, 1)
        search_row.addWidget(self.add_btn)
        root.addLayout(search_row)

        self.results = QListWidget()
        self.results.setMaximumHeight(118)
        self.results.setVisible(False)
        self.results.itemDoubleClicked.connect(
            lambda _item: self._add_selected_result()
        )
        root.addWidget(self.results)

        self.table = _make_table(
            ["Producto", "Precio unit. USD", "Cantidad", "Total USD", ""],
            {1: 132, 2: 104, 3: 112, 4: 74},
        )
        self.table.setMinimumHeight(210)
        root.addWidget(self.table, 1)

        discount_row = QHBoxLayout()
        discount_row.setSpacing(10)
        self.discount_check = QCheckBox("Aplicar descuentos (editar precio)")
        self.discount_check.toggled.connect(self._toggle_discounts)
        discount_row.addWidget(self.discount_check)
        self.discount_hint = QLabel("")
        self.discount_hint.setObjectName("hint")
        self.discount_hint.setVisible(False)
        discount_row.addWidget(self.discount_hint, 1)
        root.addLayout(discount_row)

        note_row = QHBoxLayout()
        note_row.setSpacing(8)
        note_row.addWidget(QLabel("Nota"))
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("Opcional: cliente, referencia, forma de pago…")
        self.note_edit.setMaxLength(500)
        note_row.addWidget(self.note_edit, 1)
        root.addLayout(note_row)

        summary = QHBoxLayout()
        summary.setSpacing(24)
        summary.addStretch(1)
        self.items_label = QLabel("0 artículos")
        self.items_label.setObjectName("muted")
        summary.addWidget(self.items_label)
        self.subtotal_label = QLabel("Subtotal $0,00")
        summary.addWidget(self.subtotal_label)
        self.rate_label = QLabel("")
        self.rate_label.setObjectName("muted")
        summary.addWidget(self.rate_label)
        self.total_bs_label = QLabel("")
        self.total_bs_label.setObjectName("title")
        self.total_bs_label.setStyleSheet("font-size: 19px;")
        summary.addWidget(self.total_bs_label)
        root.addLayout(summary)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        save_button = self.buttons.button(QDialogButtonBox.Save)
        save_button.setText("Registrar venta")
        save_button.setObjectName("primary")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

    # -------------------------------------------------------------- Busqueda
    def _search_products(self, text: str) -> None:
        query = text.strip()
        self.results.clear()
        if not query:
            self.results.setVisible(False)
            return
        try:
            matches = self.products.search(query, limit=8)
        except InventoryError:
            matches = []
        for product in matches:
            label = (
                f"{product.name} · {format_usd(product.price_usd_cents)} · "
                f"{product.stock} und"
            )
            if product.sku:
                label += f" · {product.sku}"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, product)
            self.results.addItem(item)
        self.results.setVisible(bool(matches))
        if matches:
            self.results.setCurrentRow(0)

    def _add_first_result(self) -> None:
        if self.results.isVisible() and self.results.count():
            self.results.setCurrentRow(0)
            self._add_selected_result()

    def _add_selected_result(self) -> None:
        item = self.results.currentItem()
        if item is None:
            return
        product: Product = item.data(Qt.UserRole)
        self._add_product(product)

    # --------------------------------------------------------------- Carrito
    def _line_index(self, product_id: int) -> int | None:
        for index, line in enumerate(self._lines):
            if line["product"].id == product_id:
                return index
        return None

    def _add_product(self, product: Product) -> None:
        if product.stock <= 0:
            QMessageBox.information(
                self,
                "Sin stock",
                f"«{product.name}» no tiene unidades disponibles.",
            )
            return

        index = self._line_index(product.id)
        if index is not None:
            line = self._lines[index]
            if line["qty"] >= product.stock:
                QMessageBox.information(
                    self,
                    "Sin stock suficiente",
                    f"Solo hay {product.stock} unidades de «{product.name}».",
                )
                return
            line["qty"] += 1
        else:
            self._lines.append(
                {
                    "product": product,
                    "price_cents": product.price_usd_cents,
                    "qty": 1,
                }
            )

        self.search_edit.clear()
        self.results.setVisible(False)
        self._rebuild_table()

    def _remove_line(self, product_id: int) -> None:
        index = self._line_index(product_id)
        if index is None:
            return
        self._lines.pop(index)
        self._rebuild_table()

    def _rebuild_table(self) -> None:
        self.table.setRowCount(0)
        for row, line in enumerate(self._lines):
            product: Product = line["product"]
            self.table.insertRow(row)

            name_item = _text_item(product.name)
            if product.sku:
                name_item.setToolTip(f"SKU {product.sku}")
            self.table.setItem(row, 0, name_item)

            price_edit = QLineEdit(format_usd_amount(line["price_cents"]))
            price_edit.setEnabled(self.discount_check.isChecked())
            price_edit.editingFinished.connect(
                lambda row=row: self._on_price_edited(row)
            )
            self.table.setCellWidget(row, 1, price_edit)

            qty_spin = QSpinBox()
            qty_spin.setRange(1, max(1, product.stock))
            qty_spin.setValue(line["qty"])
            qty_spin.setSuffix(" und")
            qty_spin.valueChanged.connect(
                lambda value, row=row: self._on_quantity_changed(row, value)
            )
            self.table.setCellWidget(row, 2, qty_spin)

            self.table.setItem(row, 3, _money_item(""))
            remove_btn = QPushButton("Quitar")
            remove_btn.setObjectName("link")
            remove_btn.setToolTip("Quitar esta línea")
            remove_btn.clicked.connect(
                lambda _checked=False, pid=product.id: self._remove_line(pid)
            )
            self.table.setCellWidget(row, 4, remove_btn)
            self._update_row(row)

        self._refresh_totals()

    def _update_row(self, row: int) -> None:
        if not (0 <= row < len(self._lines)):
            return
        line = self._lines[row]
        total_item = self.table.item(row, 3)
        if total_item is not None:
            total_item.setText(format_usd(line["price_cents"] * line["qty"]))
        price_edit = self.table.cellWidget(row, 1)
        if isinstance(price_edit, QLineEdit):
            base = line["product"].price_usd_cents
            discounted = line["price_cents"] < base
            price_edit.setStyleSheet(
                "color: #b45309; font-weight: 600;" if discounted else ""
            )
            price_edit.setToolTip(
                f"Precio base: {format_usd(base)}"
                + (" · precio con descuento" if discounted else "")
            )

    def _on_price_edited(self, row: int) -> None:
        if not (0 <= row < len(self._lines)):
            return
        edit = self.table.cellWidget(row, 1)
        if not isinstance(edit, QLineEdit):
            return
        try:
            cents = parse_usd(edit.text())
        except ValidationError as exc:
            QMessageBox.warning(self, "Precio no válido", str(exc))
            edit.setText(format_usd_amount(self._lines[row]["price_cents"]))
            return
        self._lines[row]["price_cents"] = cents
        edit.setText(format_usd_amount(cents))
        self._update_row(row)
        self._refresh_totals()

    def _on_quantity_changed(self, row: int, value: int) -> None:
        if not (0 <= row < len(self._lines)):
            return
        self._lines[row]["qty"] = int(value)
        self._update_row(row)
        self._refresh_totals()

    def _toggle_discounts(self, enabled: bool) -> None:
        for row, line in enumerate(self._lines):
            edit = self.table.cellWidget(row, 1)
            if isinstance(edit, QLineEdit):
                edit.setEnabled(enabled)
            if not enabled:
                line["price_cents"] = line["product"].price_usd_cents
                if isinstance(edit, QLineEdit):
                    edit.setText(format_usd_amount(line["price_cents"]))
            self._update_row(row)
        self._refresh_totals()

    def _subtotal(self) -> int:
        return sum(line["price_cents"] * line["qty"] for line in self._lines)

    def _refresh_totals(self) -> None:
        subtotal = self._subtotal()
        units = sum(line["qty"] for line in self._lines)
        self.items_label.setText(f"{units} artículo" + ("s" if units != 1 else ""))
        self.subtotal_label.setText(f"Subtotal {format_usd(subtotal)}")
        if self.rate_micros:
            self.rate_label.setText(f"Tasa BCV {format_rate(self.rate_micros)}")
            self.total_bs_label.setText(
                format_bs(usd_to_bs(subtotal, self.rate_micros))
            )
        else:
            self.rate_label.setText("Sin tasa BCV (solo USD)")
            self.total_bs_label.setText("—")

        discounted = any(
            line["price_cents"] < line["product"].price_usd_cents
            for line in self._lines
        )
        self.discount_hint.setVisible(discounted)
        if discounted:
            self.discount_hint.setText(
                "Hay líneas por debajo del precio base del catálogo."
            )
        save_button = self.buttons.button(QDialogButtonBox.Save)
        save_button.setEnabled(bool(self._lines))

    # -------------------------------------------------------------- Guardado
    def accept(self) -> None:
        if not self._lines:
            QMessageBox.information(
                self, "Venta vacía", "Añade al menos un producto."
            )
            return
        use_discount = self.discount_check.isChecked()
        lines = [
            SaleLine(
                product_id=line["product"].id,
                quantity=line["qty"],
                unit_price_usd_cents=(
                    line["price_cents"] if use_discount else None
                ),
            )
            for line in self._lines
        ]
        try:
            self.sale = self.sales.create(
                lines,
                note=self.note_edit.text().strip() or None,
                rate_micros=self.rate_micros,
            )
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo registrar la venta", str(exc))
            return
        super().accept()


class SaleDetailDialog(QDialog):
    """Detalle de solo lectura de una venta."""

    def __init__(self, parent, sale: Sale) -> None:
        super().__init__(parent)
        self.sale = sale
        self.setWindowTitle(f"Venta #{sale.id}")
        self.setMinimumSize(640, 460)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)

        title = QLabel(f"Venta #{self.sale.id}")
        title.setObjectName("title")
        root.addWidget(title)

        status = STATUS_LABELS.get(self.sale.status, self.sale.status)
        when = format_sale_datetime(self.sale.sold_at)
        subtitle = QLabel(f"{when} · {status}")
        subtitle.setObjectName("muted")
        root.addWidget(subtitle)

        table = _make_table(
            ["Producto", "SKU", "Precio", "Cant.", "Total"],
            {0: 260, 1: 100, 2: 100, 3: 70, 4: 110},
        )
        table.setRowCount(len(self.sale.items))
        for row, item in enumerate(self.sale.items):
            table.setItem(row, 0, _text_item(item.name))
            table.setItem(row, 1, _text_item(item.sku or "—"))
            table.setItem(row, 2, _money_item(format_usd(item.unit_price_usd_cents)))
            table.setItem(row, 3, _money_item(str(item.quantity)))
            table.setItem(row, 4, _money_item(format_usd(item.line_total_usd_cents)))
        root.addWidget(table, 1)

        if self.sale.note:
            note = QLabel(f"Nota: {self.sale.note}")
            note.setObjectName("hint")
            note.setWordWrap(True)
            root.addWidget(note)

        totals = QLabel(
            f"Total {format_usd(self.sale.total_usd_cents)}"
            + (
                f" · {format_bs(Decimal(self.sale.total_bs_cents) / 100)}"
                if self.sale.total_bs_cents is not None
                else " · sin tasa BCV"
            )
        )
        totals.setObjectName("title")
        root.addWidget(totals)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Cerrar")
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)


class SalesHistoryDialog(QDialog):
    """Historial de ventas, totales por periodo y productos mas vendidos."""

    def __init__(self, parent, sales: SalesRepo) -> None:
        super().__init__(parent)
        self.sales = sales
        self.changed = False
        self.setWindowTitle("Ventas — historial y reportes")
        self.setMinimumSize(940, 620)
        self._build_ui()
        self._apply_period()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Historial de ventas")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch(1)

        header.addWidget(QLabel("Periodo"))
        self.period_combo = QComboBox()
        for label, key in (
            ("Hoy", "today"),
            ("Últimos 7 días", "week"),
            ("Este mes", "month"),
            ("Todo", "all"),
            ("Personalizado", "custom"),
        ):
            self.period_combo.addItem(label, key)
        self.period_combo.currentIndexChanged.connect(self._on_period_changed)
        header.addWidget(self.period_combo)

        self.from_edit = QDateEdit()
        self.from_edit.setCalendarPopup(True)
        self.from_edit.setDisplayFormat("dd/MM/yyyy")
        self.from_edit.dateChanged.connect(self._on_dates_changed)
        header.addWidget(self.from_edit)

        header.addWidget(QLabel("a"))

        self.to_edit = QDateEdit()
        self.to_edit.setCalendarPopup(True)
        self.to_edit.setDisplayFormat("dd/MM/yyyy")
        self.to_edit.dateChanged.connect(self._on_dates_changed)
        header.addWidget(self.to_edit)
        root.addLayout(header)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("hint")
        root.addWidget(self.summary_label)

        self.tabs = QTabWidget()

        self.sales_table = _make_table(
            ["Fecha", "Artículos", "Total USD", "Total Bs", "Tasa", "Estado"],
            {0: 210, 1: 90, 2: 110, 3: 130, 4: 120},
        )
        self.sales_table.doubleClicked.connect(
            lambda _index: self._show_detail()
        )
        self.sales_table.selectionModel().selectionChanged.connect(
            lambda *_args: self._update_buttons()
        )
        self.tabs.addTab(self.sales_table, "Ventas")

        self.top_table = _make_table(
            ["Producto", "Unidades", "Total USD"],
            {0: 360, 1: 100},
        )
        self.tabs.addTab(self.top_table, "Más vendidos")
        root.addWidget(self.tabs, 1)

        buttons = QHBoxLayout()
        self.detail_btn = QPushButton("Ver detalle")
        self.detail_btn.clicked.connect(self._show_detail)
        self.cancel_btn = QPushButton("Anular venta…")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.clicked.connect(self._cancel_sale)
        close_btn = QPushButton("Cerrar")
        close_btn.clicked.connect(self.accept)
        buttons.addWidget(self.detail_btn)
        buttons.addWidget(self.cancel_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        root.addLayout(buttons)

    # --------------------------------------------------------------- Periodo
    def _apply_period(self) -> None:
        key = self.period_combo.currentData()
        if key == "custom":
            self.from_edit.setEnabled(True)
            self.to_edit.setEnabled(True)
            return

        today = QDate.currentDate()
        if key == "today":
            start = end = today
        elif key == "week":
            start, end = today.addDays(-6), today
        elif key == "month":
            start, end = QDate(today.year(), today.month(), 1), today
        else:  # "all"
            start = QDate(2000, 1, 1)
            end = today

        for edit, value in ((self.from_edit, start), (self.to_edit, end)):
            edit.blockSignals(True)
            edit.setDate(value)
            edit.blockSignals(False)
        self.from_edit.setEnabled(False)
        self.to_edit.setEnabled(False)

    def _on_period_changed(self) -> None:
        self._apply_period()
        self.refresh()

    def _on_dates_changed(self) -> None:
        if self.period_combo.currentData() != "custom":
            self.period_combo.blockSignals(True)
            self.period_combo.setCurrentIndex(self.period_combo.findData("custom"))
            self.period_combo.blockSignals(False)
            self.from_edit.setEnabled(True)
            self.to_edit.setEnabled(True)
        self.refresh()

    def _range(self) -> tuple[str | None, str | None]:
        if self.period_combo.currentData() == "all":
            return None, None
        return (
            self.from_edit.date().toString("yyyy-MM-dd"),
            self.to_edit.date().toString("yyyy-MM-dd"),
        )

    # ----------------------------------------------------------------- Datos
    def refresh(self) -> None:
        date_from, date_to = self._range()
        try:
            totals = self.sales.totals(
                date_from=date_from, date_to=date_to
            )
            sales = self.sales.history(
                date_from=date_from, date_to=date_to
            )
            top = self.sales.top_products(
                date_from=date_from, date_to=date_to, limit=10
            )
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo cargar el historial", str(exc))
            return

        self.summary_label.setText(
            f"{totals.count} venta"
            f"{'s' if totals.count != 1 else ''} · "
            f"{totals.items} artículos vendidos · "
            f"{format_usd(totals.total_usd_cents)} · "
            f"{format_bs(Decimal(totals.total_bs_cents) / 100)}"
        )

        self.sales_table.setRowCount(0)
        for sale in sales:
            row = self.sales_table.rowCount()
            self.sales_table.insertRow(row)
            date_item = _text_item(format_sale_datetime(sale.sold_at))
            date_item.setData(Qt.UserRole, sale.id)
            self.sales_table.setItem(row, 0, date_item)
            self.sales_table.setItem(row, 1, _money_item(str(sale.item_count)))
            self.sales_table.setItem(
                row, 2, _money_item(format_usd(sale.total_usd_cents))
            )
            self.sales_table.setItem(
                row,
                3,
                _money_item(
                    format_bs(Decimal(sale.total_bs_cents) / 100)
                    if sale.total_bs_cents is not None
                    else "—"
                ),
            )
            self.sales_table.setItem(
                row,
                4,
                _text_item(
                    format_rate(sale.rate_micros)
                    if sale.rate_micros
                    else "—"
                ),
            )
            status_item = _text_item(
                STATUS_LABELS.get(sale.status, sale.status)
            )
            if sale.is_cancelled:
                status_item.setForeground(Qt.red)
            self.sales_table.setItem(row, 5, status_item)

        self.top_table.setRowCount(0)
        for product in top:
            row = self.top_table.rowCount()
            self.top_table.insertRow(row)
            self.top_table.setItem(row, 0, _text_item(product.name))
            self.top_table.setItem(row, 1, _money_item(str(product.quantity)))
            self.top_table.setItem(
                row, 2, _money_item(format_usd(product.total_usd_cents))
            )

        self._update_buttons()

    def _selected_sale(self) -> Sale | None:
        rows = self.sales_table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.sales_table.item(rows[0].row(), 0)
        if item is None:
            return None
        sale_id = item.data(Qt.UserRole)
        if sale_id is None:
            return None
        try:
            return self.sales.get(int(sale_id))
        except InventoryError:
            return None

    def _update_buttons(self) -> None:
        sale = self._selected_sale()
        self.detail_btn.setEnabled(sale is not None)
        self.cancel_btn.setEnabled(sale is not None and not sale.is_cancelled)

    # --------------------------------------------------------------- Acciones
    def _show_detail(self) -> None:
        sale = self._selected_sale()
        if sale is None:
            return
        SaleDetailDialog(self, sale).exec()

    def _cancel_sale(self) -> None:
        sale = self._selected_sale()
        if sale is None:
            return
        if sale.is_cancelled:
            QMessageBox.information(
                self, "Venta anulada", "Esta venta ya está anulada."
            )
            return
        answer = QMessageBox.question(
            self,
            "Anular venta",
            f"¿Anular la venta #{sale.id} por "
            f"{format_usd(sale.total_usd_cents)}?\n\n"
            "Se devolverá el stock de todos los productos y la venta quedará "
            "registrada como anulada.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.sales.cancel(sale.id)
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo anular", str(exc))
            return
        self.changed = True
        self.refresh()
