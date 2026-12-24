"""Ventana principal: catálogo, búsqueda, CRUD y tasa BCV."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import replace
from functools import partial
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.config import Config
from app.core.errors import InventoryError, ValidationError
from app.core.money import format_rate, format_rate_value, format_usd, parse_rate
from app.core.timeutil import humanize_age, is_older_than
from app.bot.app import load_owner_chat_id
from app.db.connection import Database
from app.db.repos.categories import CategoryRepo
from app.db.repos.pending import PendingRepo
from app.db.repos.products import ProductRepo
from app.db.repos.rates import RateRepo
from app.db.repos.sales import SalesRepo
from app.services.bcv import fetch_bcv_rate
from app.services.images import ImageService
from app.services.pending import PendingService
from app.services.rates import RateService
from app.ui.dialogs import ProductDialog, RateHistoryDialog, StockDialog
from app.ui.import_flow import ask_import_source
from app.ui.pending_dialog import PendingDialog
from app.ui.product_model import ProductTableModel
from app.ui.sales_dialogs import NewSaleDialog, SalesHistoryDialog
from app.ui.telegram_setup_dialog import TelegramSetupDialog
from app.workers.bcv_worker import BcvWorker
from app.workers.telegram_worker import TelegramWorker

LOGGER = logging.getLogger(__name__)

APP_VERSION = "0.6.1"
BCV_TIMEOUT = (3.0, 6.0)
RATE_SOURCE_LABELS = {
    "bcv": "Tasa BCV",
    "manual": "Tasa manual",
    "fallback": "Tasa de respaldo",
}


class MainWindow(QMainWindow):
    PAGE_SIZE = 100

    def __init__(self, db: Database, config: Config) -> None:
        super().__init__()
        self.db = db
        self.config = config
        self.products = ProductRepo(db)
        self.categories = CategoryRepo(db)
        self.rates = RateRepo(db)
        self.sales = SalesRepo(db)
        self.rate_service = RateService(
            db,
            fetcher=partial(fetch_bcv_rate, timeout=BCV_TIMEOUT, retries=0),
        )
        self.images = ImageService(config.data_dir)
        self.pending = PendingRepo(db)
        self.pending_service = PendingService(db, self.images)
        self.page_size = self.PAGE_SIZE
        self._bcv_worker: BcvWorker | None = None
        self._telegram_worker: TelegramWorker | None = None
        self._bot_error: str | None = None
        self._closing = False
        self.import_folder: Path | None = None

        try:
            self.pending_service.cleanup_orphan_inbox()
        except Exception:  # noqa: BLE001 - la limpieza nunca impide arrancar
            LOGGER.warning("No se pudieron limpiar fotos huérfanas", exc_info=True)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(lambda: self._refresh(reset_limit=True))

        self._rate_timer = QTimer(self)
        self._rate_timer.setInterval(30 * 60 * 1000)  # revisa cada 30 minutos
        self._rate_timer.timeout.connect(self._maybe_auto_refresh)

        self._startup_rate_timer = QTimer(self)
        self._startup_rate_timer.setSingleShot(True)
        self._startup_rate_timer.setInterval(1200)
        self._startup_rate_timer.timeout.connect(self._maybe_auto_refresh)

        self._pending_timer = QTimer(self)
        self._pending_timer.setInterval(5000)
        self._pending_timer.timeout.connect(self._update_pending_badge)

        self.setWindowTitle("MiStock — Catálogo")
        self.resize(1200, 760)
        self.setMinimumSize(940, 580)

        self._build_ui()
        self._build_menu()
        self._connect_signals()
        self._load_categories()
        self._refresh()
        self._pending_timer.start()
        self._update_pending_badge()
        self._start_telegram()

        if self.config.bcv_auto_refresh:
            self._rate_timer.start()
            self._startup_rate_timer.start()

    # ------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("root")
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 16, 18, 8)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("MiStock")
        title.setObjectName("title")
        subtitle = QLabel("Catálogo, precios y stock de tu negocio")
        subtitle.setObjectName("subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch(1)

        self.pending_btn = QPushButton("Pendientes")
        self.pending_btn.setObjectName("pendingBadge")
        self.pending_btn.setToolTip("Productos recibidos por Telegram pendientes de aprobar")
        header.addWidget(self.pending_btn)

        self.rate_chip = QLabel("Sin tasa BCV")
        self.rate_chip.setObjectName("rateChipWarning")
        header.addWidget(self.rate_chip)

        self.refresh_rate_btn = QPushButton("Actualizar BCV")
        self.refresh_rate_btn.setObjectName("link")
        self.refresh_rate_btn.setToolTip("Consultar ahora la tasa oficial en bcv.org.ve")
        header.addWidget(self.refresh_rate_btn)

        self.change_rate_btn = QPushButton("Cambiar tasa…")
        self.change_rate_btn.setObjectName("link")
        self.change_rate_btn.setToolTip("Registrar manualmente la tasa BCV vigente")
        header.addWidget(self.change_rate_btn)

        self.new_btn = QPushButton("+ Nuevo producto")
        header.addWidget(self.new_btn)

        self.sell_btn = QPushButton("Vender")
        self.sell_btn.setObjectName("primary")
        self.sell_btn.setToolTip("Registrar una venta (F7)")
        header.addWidget(self.sell_btn)

        root.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("search")
        self.search_edit.setPlaceholderText("Buscar por nombre, SKU o categoría…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(280)
        toolbar.addWidget(self.search_edit, 1)

        self.search_btn = QPushButton("Buscar")
        self.search_btn.setToolTip("Buscar productos (Enter)")
        toolbar.addWidget(self.search_btn)

        self.category_combo = QComboBox()
        self.category_combo.setMinimumWidth(170)
        self.category_combo.setToolTip("Filtrar por categoría")
        toolbar.addWidget(self.category_combo)

        self.show_inactive = QCheckBox("Ver inactivos")
        toolbar.addWidget(self.show_inactive)

        self.refresh_btn = QPushButton("Actualizar")
        self.refresh_btn.setToolTip("Recargar el catálogo (F5)")
        toolbar.addWidget(self.refresh_btn)

        root.addLayout(toolbar)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.edit_btn = QPushButton("Editar")
        self.stock_btn = QPushButton("Ajustar stock")
        self.deactivate_btn = QPushButton("Desactivar")
        self.deactivate_btn.setObjectName("danger")
        actions.addWidget(self.edit_btn)
        actions.addWidget(self.stock_btn)
        actions.addWidget(self.deactivate_btn)
        actions.addStretch(1)

        self.load_more_btn = QPushButton("Cargar más")
        self.load_more_btn.setObjectName("link")
        self.load_more_btn.setVisible(False)
        actions.addWidget(self.load_more_btn)
        root.addLayout(actions)

        self.model = ProductTableModel(self.images, self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setIconSize(QSize(48, 48))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(60)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setStretchLastSection(False)

        header_view = self.table.horizontalHeader()
        widths = {0: 62, 2: 110, 3: 150, 4: 100, 5: 120, 6: 70}
        for column, width in widths.items():
            header_view.setSectionResizeMode(column, QHeaderView.Fixed)
            self.table.setColumnWidth(column, width)
        header_view.setSectionResizeMode(1, QHeaderView.Stretch)

        self.empty_page = QWidget()
        empty_layout = QVBoxLayout(self.empty_page)
        empty_layout.setAlignment(Qt.AlignCenter)
        empty_layout.setSpacing(6)
        self.empty_title = QLabel("Todavía no hay productos")
        self.empty_title.setObjectName("emptyTitle")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_hint = QLabel("Crea el primero con «+ Nuevo producto».")
        self.empty_hint.setObjectName("muted")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        empty_layout.addWidget(self.empty_hint)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty_page)
        root.addWidget(self.stack, 1)

        self.setCentralWidget(central)

        self.status_label = QLabel("")
        self.statusBar().addWidget(self.status_label, 1)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&Archivo")

        new_action = QAction("Nuevo producto", self)
        new_action.setShortcut(QKeySequence.New)
        new_action.triggered.connect(self._new_product)
        file_menu.addAction(new_action)

        refresh_action = QAction("Actualizar catálogo", self)
        refresh_action.setShortcut(QKeySequence("F5"))
        refresh_action.triggered.connect(lambda: self._refresh(reset_limit=True))
        file_menu.addAction(refresh_action)

        import_action = QAction("Importar datos de otra instalación…", self)
        import_action.triggered.connect(self._import_data)
        file_menu.addAction(import_action)

        file_menu.addSeparator()
        quit_action = QAction("Salir", self)
        quit_action.setShortcut(QKeySequence.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        sales_menu = self.menuBar().addMenu("&Ventas")

        new_sale_action = QAction("Nueva venta", self)
        new_sale_action.setShortcut(QKeySequence("F7"))
        new_sale_action.triggered.connect(self._new_sale)
        sales_menu.addAction(new_sale_action)

        sales_history_action = QAction("Historial y reportes…", self)
        sales_history_action.setShortcut(QKeySequence("F8"))
        sales_history_action.triggered.connect(self._show_sales_history)
        sales_menu.addAction(sales_history_action)

        rate_menu = self.menuBar().addMenu("&Tasa BCV")

        refresh_rate_action = QAction("Actualizar desde BCV", self)
        refresh_rate_action.setShortcut(QKeySequence("F6"))
        refresh_rate_action.triggered.connect(lambda: self._refresh_bcv(manual=True))
        rate_menu.addAction(refresh_rate_action)

        manual_rate_action = QAction("Cambiar tasa manualmente…", self)
        manual_rate_action.triggered.connect(self._change_rate)
        rate_menu.addAction(manual_rate_action)

        rate_menu.addSeparator()
        history_action = QAction("Ver historial…", self)
        history_action.triggered.connect(self._show_rate_history)
        rate_menu.addAction(history_action)

        telegram_menu = self.menuBar().addMenu("&Telegram")
        pending_action = QAction("Ver pendientes…", self)
        pending_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        pending_action.triggered.connect(self._open_pending)
        telegram_menu.addAction(pending_action)

        bot_status_action = QAction("Estado del bot…", self)
        bot_status_action.triggered.connect(self._show_bot_status)
        telegram_menu.addAction(bot_status_action)

        bot_setup_action = QAction("Configurar bot…", self)
        bot_setup_action.triggered.connect(self._configure_telegram)
        telegram_menu.addAction(bot_setup_action)

        help_menu = self.menuBar().addMenu("A&yuda")
        about_action = QAction("Acerca de MiStock", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

        self._find_shortcut = QShortcut(QKeySequence.Find, self)
        self._find_shortcut.activated.connect(self._focus_search)

    def _connect_signals(self) -> None:
        self.search_edit.textChanged.connect(lambda: self._search_timer.start())
        self.search_edit.returnPressed.connect(self._search_now)
        self.search_btn.clicked.connect(self._search_now)
        self.category_combo.currentIndexChanged.connect(self._search_now)
        self.show_inactive.toggled.connect(self._search_now)
        self.refresh_btn.clicked.connect(lambda: self._refresh(reset_limit=True))
        self.load_more_btn.clicked.connect(self._load_more)
        self.new_btn.clicked.connect(self._new_product)
        self.sell_btn.clicked.connect(self._new_sale)
        self.edit_btn.clicked.connect(self._edit_selected)
        self.stock_btn.clicked.connect(self._adjust_stock)
        self.deactivate_btn.clicked.connect(self._toggle_active_selected)
        self.change_rate_btn.clicked.connect(self._change_rate)
        self.refresh_rate_btn.clicked.connect(lambda: self._refresh_bcv(manual=True))
        self.pending_btn.clicked.connect(self._open_pending)
        self.table.doubleClicked.connect(lambda _index: self._edit_selected())
        self.table.selectionModel().selectionChanged.connect(
            lambda *_args: self._update_actions()
        )

    # ------------------------------------------------------------- Catálogo
    def _refresh(self, *, reset_limit: bool = False) -> None:
        if reset_limit:
            self.page_size = self.PAGE_SIZE

        query = self.search_edit.text()
        category_id = self.category_combo.currentData()
        include_inactive = self.show_inactive.isChecked()

        try:
            total = self.products.count_matching(
                query,
                category_id=category_id,
                include_inactive=include_inactive,
            )
            items = self.products.search(
                query,
                category_id=category_id,
                include_inactive=include_inactive,
                limit=self.page_size,
            )
            categories = {category.id: category.name for category in self.categories.list()}
            rate = self.rates.current()
            low_stock = len(self.products.list_low_stock())
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo cargar el catálogo", str(exc))
            return

        self.model.set_products(items, categories, rate.rate_micros if rate else 0)
        self.stack.setCurrentWidget(self.table if items else self.empty_page)
        if not items:
            has_filter = bool(query.strip()) or category_id is not None
            if has_filter:
                self.empty_title.setText("Sin resultados")
                self.empty_hint.setText("Prueba con otro nombre, SKU o categoría.")
            else:
                self.empty_title.setText("Todavía no hay productos")
                self.empty_hint.setText("Crea el primero con «+ Nuevo producto».")

        self.load_more_btn.setVisible(len(items) < total)
        self.load_more_btn.setText(f"Cargar más ({len(items)} de {total})")
        self._update_rate_chip(rate)
        self._update_status(total, low_stock)
        self._update_actions()

    def _search_now(self) -> None:
        self._search_timer.stop()
        self._refresh(reset_limit=True)

    def _load_more(self) -> None:
        self.page_size += self.PAGE_SIZE
        self._refresh()

    def _load_categories(self, select_id: int | None = None) -> None:
        current = select_id if select_id is not None else self.category_combo.currentData()
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem("Todas las categorías", None)
        for category in self.categories.list():
            self.category_combo.addItem(category.name, category.id)
        index = self.category_combo.findData(current)
        self.category_combo.setCurrentIndex(index if index >= 0 else 0)
        self.category_combo.blockSignals(False)

    def _selected_product(self):
        indexes = self.table.selectionModel().selectedRows()
        if not indexes:
            return None
        return self.model.product_at(indexes[0].row())

    def _select_product(self, product_id: int) -> None:
        for row in range(self.model.rowCount()):
            product = self.model.product_at(row)
            if product is not None and product.id == product_id:
                self.table.selectRow(row)
                self.table.scrollTo(self.model.index(row, 0))
                return

    def _update_actions(self) -> None:
        product = self._selected_product()
        has_selection = product is not None
        is_active = has_selection and product.is_active
        self.edit_btn.setEnabled(has_selection)
        self.stock_btn.setEnabled(is_active)

        if has_selection and not product.is_active:
            self._set_toggle_button("Reactivar", "primary")
            self.deactivate_btn.setEnabled(True)
        else:
            self._set_toggle_button("Desactivar", "danger")
            self.deactivate_btn.setEnabled(is_active)

    def _set_toggle_button(self, text: str, object_name: str) -> None:
        """Cambia el botón entre Desactivar y Reactivar.

        Qt no vuelve a evaluar la hoja de estilos al cambiar `objectName`,
        así que hay que re-aplicarla para que cambie el color.
        """
        button = self.deactivate_btn
        if button.text() == text and button.objectName() == object_name:
            return
        button.setText(text)
        button.setObjectName(object_name)
        button.style().unpolish(button)
        button.style().polish(button)
        button.update()

    def _update_rate_chip(self, rate) -> None:
        if rate is None:
            self.rate_chip.setObjectName("rateChipWarning")
            self.rate_chip.setText("Sin tasa BCV")
            self.rate_chip.setToolTip(
                "Los precios en Bs no se muestran hasta registrar una tasa."
            )
        else:
            self.rate_chip.setObjectName("rateChip")
            prefix = RATE_SOURCE_LABELS.get(rate.source, "Tasa")
            self.rate_chip.setText(f"{prefix}: {format_rate(rate.rate_micros)}")
            details = [f"Origen: {rate.source}"]
            if rate.value_date:
                details.append(f"Fecha valor: {rate.value_date}")
            details.append(f"Actualizada {humanize_age(rate.fetched_at)}")
            self.rate_chip.setToolTip(" · ".join(details))
        self.rate_chip.style().unpolish(self.rate_chip)
        self.rate_chip.style().polish(self.rate_chip)

    # ------------------------------------------------------------------ BCV
    def _maybe_auto_refresh(self) -> None:
        if self._closing or not self.config.bcv_auto_refresh:
            return
        if self._bcv_worker is not None:
            return
        rate = self.rates.current()
        if rate is None or is_older_than(
            rate.fetched_at, self.config.bcv_refresh_hours
        ):
            self._refresh_bcv()

    def _refresh_bcv(self, *, manual: bool = False) -> None:
        if self._bcv_worker is not None:
            return
        self.refresh_rate_btn.setEnabled(False)
        self.refresh_rate_btn.setText("Consultando…")
        self.change_rate_btn.setEnabled(False)

        worker = BcvWorker(self.rate_service, self)
        worker.succeeded.connect(self._on_rate_success)
        worker.failed.connect(
            lambda message, manual=manual: self._on_rate_failure(
                message, manual=manual
            )
        )
        worker.finished.connect(self._on_rate_finished)
        self._bcv_worker = worker
        worker.start()

    def _on_rate_success(self, rate) -> None:
        self._refresh()
        self.statusBar().showMessage(
            f"Tasa BCV actualizada: {format_rate(rate.rate_micros)}", 8000
        )

    def _on_rate_failure(self, message: str, *, manual: bool) -> None:
        LOGGER.warning("No se pudo actualizar la tasa BCV: %s", message)
        current = self.rates.current()
        if current is None:
            fallback = (
                "No hay una tasa guardada; los precios en Bs seguirán vacíos."
            )
        else:
            fallback = (
                "Se mantiene la última tasa guardada: "
                f"{format_rate(current.rate_micros)} "
                f"({humanize_age(current.fetched_at)})."
            )
        self.statusBar().showMessage(
            f"No se pudo consultar el BCV. {fallback}", 12000
        )
        if manual:
            QMessageBox.warning(
                self,
                "No se pudo actualizar la tasa",
                f"{message}\n\n{fallback}",
            )

    def _on_rate_finished(self) -> None:
        worker = self._bcv_worker
        self._bcv_worker = None
        if worker is not None:
            worker.deleteLater()
        self.refresh_rate_btn.setEnabled(True)
        self.refresh_rate_btn.setText("Actualizar BCV")
        self.change_rate_btn.setEnabled(True)

    def _show_rate_history(self) -> None:
        try:
            history = self.rates.history(50)
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo leer el historial", str(exc))
            return
        RateHistoryDialog(self, history).exec()

    def _import_data(self) -> None:
        folder = ask_import_source(
            self, self.config.data_dir, restart_note=True
        )
        if folder is None:
            return
        self.import_folder = folder
        # main.py cierra la base, importa con respaldo y vuelve a abrir la
        # ventana con los datos nuevos.
        self.close()

    # ------------------------------------------------------------- Telegram
    def _update_pending_badge(self) -> None:
        try:
            count = self.pending.count()
        except InventoryError:
            count = 0
        self.pending_btn.setText(f"Pendientes ({count})")
        self.pending_btn.setEnabled(count > 0)
        if count:
            self.pending_btn.setToolTip(
                f"{count} producto(s) de Telegram esperando aprobación"
            )
        else:
            self.pending_btn.setToolTip("No hay productos pendientes de Telegram")
        self.pending_btn.style().unpolish(self.pending_btn)
        self.pending_btn.style().polish(self.pending_btn)

    def _open_pending(self) -> None:
        dialog = PendingDialog(
            self,
            service=self.pending_service,
            images=self.images,
        )
        dialog.changed.connect(self._on_pending_changed)
        dialog.exec()
        self._update_pending_badge()

    def _on_pending_changed(self) -> None:
        self._refresh()
        self._update_pending_badge()

    def _start_telegram(self) -> None:
        if not self.config.telegram_token:
            self._bot_error = (
                "Falta el token del bot. Configúralo en "
                "«Telegram → Configurar bot…»."
            )
            return

        worker = TelegramWorker(self.config, self.db, self)
        worker.status_changed.connect(self._on_bot_status)
        worker.failed.connect(self._on_bot_failed)
        worker.pending_changed.connect(self._on_bot_pending)
        self._telegram_worker = worker
        worker.start()

    def _stop_telegram(self) -> None:
        worker = self._telegram_worker
        if worker is not None and worker.isRunning():
            worker.stop()
            if not worker.wait(15000):
                LOGGER.warning("Bot de Telegram aún activo; se cancela.")
                worker.terminate()
                worker.wait(1000)
        self._telegram_worker = None

    def _restart_telegram(self) -> None:
        self._stop_telegram()
        self._bot_error = None
        self._start_telegram()

    def _configure_telegram(self) -> None:
        dialog = TelegramSetupDialog(
            self,
            token=self.config.telegram_token,
            owner_chat_id=self.config.telegram_owner_chat_id,
            data_dir=self.config.data_dir,
        )
        if dialog.exec() != QDialog.Accepted or not dialog.saved_token:
            return

        self.config = replace(
            self.config,
            telegram_token=dialog.saved_token,
            telegram_owner_chat_id=dialog.saved_chat_id,
        )
        self._restart_telegram()
        self.statusBar().showMessage(
            "Bot de Telegram configurado. Escuchando…", 8000
        )

    def _on_bot_status(self, status: str) -> None:
        if status == "Activo":
            owner = load_owner_chat_id(self.config, self.db)
            if owner is None:
                message = (
                    "Bot de Telegram activo · envía /start para vincular tu chat"
                )
            else:
                message = f"Bot de Telegram activo · chat {owner}"
        else:
            message = f"Bot de Telegram: {status}"
        self.statusBar().showMessage(message, 6000)

    def _on_bot_failed(self, message: str) -> None:
        self._bot_error = message
        LOGGER.warning("Bot de Telegram: %s", message)
        self.statusBar().showMessage(
            "Bot de Telegram detenido. Revisa «Telegram → Estado del bot».",
            10000,
        )

    def _on_bot_pending(self) -> None:
        self._update_pending_badge()
        self.statusBar().showMessage(
            "Llegó un producto por Telegram. Revísalo en «Pendientes».",
            8000,
        )

    def _show_bot_status(self) -> None:
        if not self.config.telegram_token:
            answer = QMessageBox.question(
                self,
                "Bot de Telegram",
                "El bot todavía no está configurado.\n\n"
                "¿Quieres configurarlo ahora? MiStock abrirá un asistente "
                "para pegar el token de @BotFather, sin usar la terminal.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if answer == QMessageBox.Yes:
                self._configure_telegram()
            return

        owner = load_owner_chat_id(self.config, self.db)
        if owner is None:
            owner_text = "sin vincular (envía /start al bot desde tu cuenta)"
        else:
            owner_text = str(owner)

        running = (
            self._telegram_worker is not None
            and self._telegram_worker.isRunning()
        )
        lines = [
            f"Estado: {'activo' if running else 'detenido'}",
            f"Chat dueño: {owner_text}",
            f"Pendientes: {self.pending.count()}",
        ]
        if self._bot_error:
            lines.append(f"Último error: {self._bot_error}")
        lines.append("\nPuedes cambiar el bot en «Telegram → Configurar bot…».")
        lines.append("Registro: data/logs/app.log")
        QMessageBox.information(self, "Bot de Telegram", "\n".join(lines))

    def _update_status(self, total: int, low_stock: int) -> None:
        parts = [f"{total} producto" + ("s" if total != 1 else "")]
        if self.search_edit.text().strip() or self.category_combo.currentData() is not None:
            parts.append("filtro activo")
        if low_stock:
            parts.append(f"{low_stock} con stock bajo")
        self.status_label.setText("  ·  ".join(parts))

    # --------------------------------------------------------------- Acciones
    def _new_sale(self) -> None:
        rate = self.rates.current()
        dialog = NewSaleDialog(
            self,
            products=self.products,
            sales=self.sales,
            rate_micros=rate.rate_micros if rate else None,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.sale is None:
            return
        self._refresh()
        self.statusBar().showMessage(
            f"Venta #{dialog.sale.id} registrada: "
            f"{format_usd(dialog.sale.total_usd_cents)}",
            8000,
        )

    def _show_sales_history(self) -> None:
        dialog = SalesHistoryDialog(self, self.sales)
        dialog.exec()
        if dialog.changed:
            self._refresh()

    def _new_product(self) -> None:
        dialog = ProductDialog(
            self,
            categories=self.categories.list(),
            category_repo=self.categories,
            images=self.images,
        )
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self._load_categories()
        if not accepted or dialog.data is None:
            return

        data = dialog.data
        new_paths: tuple[str, str] | None = None
        try:
            if data.image_source is not None:
                new_paths = self.images.import_image(data.image_source)
            product = self.products.create(
                name=data.name,
                sku=data.sku,
                description=data.description,
                category_id=data.category_id,
                price_usd_cents=data.price_usd_cents,
                stock=data.stock,
                min_stock=data.min_stock,
                image_path=new_paths[0] if new_paths else None,
                thumb_path=new_paths[1] if new_paths else None,
            )
        except InventoryError as exc:
            if new_paths is not None:
                self._delete_paths(new_paths)
            QMessageBox.warning(self, "No se pudo crear el producto", str(exc))
            return

        self._refresh(reset_limit=True)
        self._select_product(product.id)

    def _edit_selected(self) -> None:
        product = self._selected_product()
        if product is None:
            return

        dialog = ProductDialog(
            self,
            categories=self.categories.list(),
            category_repo=self.categories,
            images=self.images,
            product=product,
        )
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self._load_categories()
        if not accepted or dialog.data is None:
            return

        data = dialog.data
        new_paths: tuple[str, str] | None = None
        try:
            if data.image_source is not None:
                new_paths = self.images.import_image(data.image_source)
            fields: dict[str, object] = {
                "name": data.name,
                "sku": data.sku,
                "description": data.description,
                "category_id": data.category_id,
                "price_usd_cents": data.price_usd_cents,
                "min_stock": data.min_stock,
            }
            if new_paths is not None:
                fields["image_path"] = new_paths[0]
                fields["thumb_path"] = new_paths[1]
            elif data.remove_image:
                fields["image_path"] = None
                fields["thumb_path"] = None
            updated = self.products.update(product.id, **fields)
        except InventoryError as exc:
            if new_paths is not None:
                self._delete_paths(new_paths)
            QMessageBox.warning(self, "No se pudo guardar", str(exc))
            return

        if new_paths is not None or data.remove_image:
            self.images.delete(product.image_path)
            self.images.delete(product.thumb_path)

        self._refresh()
        self._select_product(updated.id)

    def _adjust_stock(self) -> None:
        product = self._selected_product()
        if product is None:
            return
        dialog = StockDialog(self, product, self.products)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._refresh()
            self._select_product(product.id)

    def _toggle_active_selected(self) -> None:
        product = self._selected_product()
        if product is None:
            return
        if product.is_active:
            self._deactivate_product(product)
        else:
            self._activate_product(product)

    def _deactivate_product(self, product) -> None:
        answer = QMessageBox.question(
            self,
            "Desactivar producto",
            f"¿Desactivar «{product.name}»?\n\n"
            "No se borra del historial: dejará de aparecer en el catálogo "
            "y podrás verlo activando «Ver inactivos».",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.products.deactivate(product.id)
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo desactivar", str(exc))
            return
        self._refresh()
        self._select_product(product.id)

    def _activate_product(self, product) -> None:
        answer = QMessageBox.question(
            self,
            "Reactivar producto",
            f"¿Reactivar «{product.name}»?\n\n"
            "Volverá al catálogo con su foto, stock e historial.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.products.activate(product.id)
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo reactivar", str(exc))
            return
        self._refresh()
        self._select_product(product.id)

    def _change_rate(self) -> None:
        rate = self.rates.current()
        current_text = format_rate_value(rate.rate_micros) if rate else ""
        text, accepted = QInputDialog.getText(
            self,
            "Tasa BCV",
            "Tasa oficial en Bs por USD:",
            QLineEdit.Normal,
            current_text,
        )
        if not accepted:
            return
        try:
            rate_micros = parse_rate(text)
        except ValidationError as exc:
            QMessageBox.warning(self, "Tasa no válida", str(exc))
            return
        try:
            self.rates.set_rate(rate_micros, source="manual")
        except InventoryError as exc:
            QMessageBox.warning(self, "No se pudo guardar la tasa", str(exc))
            return
        self._refresh()
        self.statusBar().showMessage(
            f"Tasa manual guardada: {format_rate(rate_micros)}", 8000
        )

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _delete_paths(self, paths: tuple[str, str]) -> None:
        for path in paths:
            self.images.delete(path)

    def closeEvent(self, event) -> None:
        self._closing = True
        self._search_timer.stop()
        self._rate_timer.stop()
        self._startup_rate_timer.stop()
        self._pending_timer.stop()

        self._stop_telegram()

        worker = self._bcv_worker
        if worker is not None and worker.isRunning():
            # La consulta usa timeouts cortos; esperamos a que termine para
            # no destruir un QThread en ejecución.
            if not worker.wait(20000):
                LOGGER.warning("Consulta BCV aún activa al cerrar; se cancela.")
                worker.terminate()
                worker.wait(1000)
        self._bcv_worker = None
        super().closeEvent(event)

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "Acerca de MiStock",
            "<b>MiStock</b> "
            f"{APP_VERSION}<br>"
            "Ventas, importación y Telegram<br><br>"
            f"Datos: {self.config.data_dir}<br>"
            f"SQLite: {sqlite3.sqlite_version}",
        )
