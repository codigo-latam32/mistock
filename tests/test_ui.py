from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QMessageBox

from app.config import Config
from app.db.repos.categories import CategoryRepo
from app.db.repos.products import ProductRepo
from app.db.repos.rates import RateRepo
from app.services.images import ImageService
from app.ui.dialogs import ProductDialog, StockDialog
from app.ui.main_window import MainWindow
from app.ui.telegram_setup_dialog import TelegramSetupDialog

_TOKEN = "123456789:" + "A" * 30


def _config(tmp_path, db) -> Config:
    config = Config(
        data_dir=tmp_path / "data",
        db_path=db.db_path,
        telegram_token=None,
        telegram_owner_chat_id=None,
        bcv_auto_refresh=False,
    )
    config.ensure_dirs()
    return config


def test_window_lists_and_filters(qapp, db, tmp_path):
    products = ProductRepo(db)
    categories = CategoryRepo(db)
    bebidas = categories.create("Bebidas")
    products.create(
        name="Café Molido",
        sku="CAF-001",
        price_usd_cents=450,
        stock=5,
        category_id=bebidas.id,
    )
    products.create(name="Arroz", price_usd_cents=110, stock=10)

    window = MainWindow(db, _config(tmp_path, db))
    try:
        assert window.model.rowCount() == 2

        window.search_edit.setText("cafe")
        window._search_now()
        assert window.model.rowCount() == 1
        assert window.model.product_at(0).name == "Café Molido"

        window.search_edit.clear()
        window._search_now()
        assert window.model.rowCount() == 2

        index = window.category_combo.findData(bebidas.id)
        window.category_combo.setCurrentIndex(index)
        assert window.model.rowCount() == 1
    finally:
        window.close()


def test_bs_column_uses_current_rate(qapp, db, tmp_path):
    ProductRepo(db).create(name="Café", price_usd_cents=1250, stock=1)
    RateRepo(db).set_rate(36_587_200)

    window = MainWindow(db, _config(tmp_path, db))
    try:
        model = window.model
        assert model.data(model.index(0, 4), Qt.DisplayRole) == "$12,50"
        assert model.data(model.index(0, 5), Qt.DisplayRole) == "457,34 Bs"
        assert "36,5872" in window.rate_chip.text()
    finally:
        window.close()


def test_toggle_button_reactivates_inactive_product(qapp, db, tmp_path, monkeypatch):
    products = ProductRepo(db)
    product = products.create(name="Viejo", price_usd_cents=100)
    products.deactivate(product.id)

    window = MainWindow(db, _config(tmp_path, db))
    try:
        window.show_inactive.setChecked(True)
        window._search_now()
        window._select_product(product.id)

        assert window.deactivate_btn.text() == "Reactivar"
        assert window.deactivate_btn.isEnabled()

        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.question",
            lambda *args, **kwargs: QMessageBox.Yes,
        )
        window._toggle_active_selected()

        assert products.get(product.id).is_active is True
        assert window.deactivate_btn.text() == "Desactivar"
    finally:
        window.close()


def test_without_rate_bs_column_is_empty(qapp, db, tmp_path):
    ProductRepo(db).create(name="Café", price_usd_cents=1250, stock=1)

    window = MainWindow(db, _config(tmp_path, db))
    try:
        assert window.model.data(window.model.index(0, 5), Qt.DisplayRole) == "—"
        assert "Sin tasa" in window.rate_chip.text()
    finally:
        window.close()


def test_product_dialog_prefills_and_parses(qapp, db, tmp_path):
    products = ProductRepo(db)
    categories = CategoryRepo(db)
    product = products.create(
        name="Café", sku="CAF-1", price_usd_cents=450, stock=5
    )

    dialog = ProductDialog(
        None,
        categories=categories.list(),
        category_repo=categories,
        images=ImageService(_config(tmp_path, db).data_dir),
        product=product,
    )

    assert dialog.name_edit.text() == "Café"
    assert dialog.price_edit.text() == "4,50"
    assert dialog.stock_spin.isEnabled() is False

    dialog.name_edit.setText("Café editado")
    dialog.price_edit.setText("12,50")
    dialog.accept()

    assert dialog.data is not None
    assert dialog.data.name == "Café editado"
    assert dialog.data.price_usd_cents == 1250
    assert dialog.data.stock == 5


def test_new_product_dialog_collects_stock(qapp, db, tmp_path):
    categories = CategoryRepo(db)
    dialog = ProductDialog(
        None,
        categories=categories.list(),
        category_repo=categories,
        images=ImageService(_config(tmp_path, db).data_dir),
    )

    assert dialog.stock_spin.isEnabled() is True
    dialog.name_edit.setText("Producto nuevo")
    dialog.price_edit.setText("1,25")
    dialog.stock_spin.setValue(4)
    dialog.accept()

    assert dialog.data is not None
    assert dialog.data.price_usd_cents == 125
    assert dialog.data.stock == 4


def test_stock_dialog_applies_entry(qapp, db, tmp_path):
    products = ProductRepo(db)
    product = products.create(name="Arroz", price_usd_cents=100, stock=5)

    dialog = StockDialog(None, product, products)
    dialog.quantity_spin.setValue(3)
    dialog.accept()

    assert dialog.adjusted is not None
    assert dialog.adjusted.stock == 8
    assert len(products.movements(product.id)) == 2


def test_rate_chip_shows_source_and_value_date(qapp, db, tmp_path):
    RateRepo(db).set_rate(
        926_359_200, source="bcv", value_date="2026-11-27"
    )

    window = MainWindow(db, _config(tmp_path, db))
    try:
        assert window.rate_chip.text().startswith("Tasa BCV:")
        assert "926,3592" in window.rate_chip.text()
        assert "Fecha valor: 2026-11-27" in window.rate_chip.toolTip()
    finally:
        window.close()


def test_auto_refresh_is_off_in_tests(qapp, db, tmp_path):
    window = MainWindow(db, _config(tmp_path, db))
    try:
        window._maybe_auto_refresh()
        assert window._bcv_worker is None
        assert window.refresh_rate_btn.text() == "Actualizar BCV"
    finally:
        window.close()


def test_rate_history_dialog_lists_current_rate(qapp, db):
    from app.ui.dialogs import RateHistoryDialog

    rates = RateRepo(db)
    rates.set_rate(900_000_000, source="manual")
    rates.set_rate(926_359_200, source="bcv", value_date="2026-11-27")

    dialog = RateHistoryDialog(None, rates.history())
    try:
        assert dialog.table.rowCount() == 2
        assert dialog.table.item(0, 1).text() == "926,3592"
        assert "vigente" in dialog.table.item(0, 2).text()
        assert "vigente" not in dialog.table.item(1, 2).text()
    finally:
        dialog.close()


def test_pending_badge_and_dialog(qapp, db, tmp_path):
    from app.db.repos.pending import PendingRepo
    from app.ui.pending_dialog import PendingDialog

    PendingRepo(db).create(
        chat_id=1,
        name="Café de Telegram",
        price_usd_cents=450,
        stock=3,
        category="Bebidas",
    )

    window = MainWindow(db, _config(tmp_path, db))
    try:
        assert window.pending_btn.text() == "Pendientes (1)"
        assert window.pending_btn.isEnabled() is True

        dialog = PendingDialog(
            None,
            service=window.pending_service,
            images=window.images,
        )
        try:
            assert dialog.table.rowCount() == 1
            assert dialog.table.item(0, 1).text() == "Café de Telegram"
            assert dialog.table.item(0, 2).text() == "$4,50"
            assert dialog.approve_btn.isEnabled() is True
        finally:
            dialog.close()
    finally:
        window.close()


def test_window_without_token_does_not_start_bot(qapp, db, tmp_path):
    window = MainWindow(db, _config(tmp_path, db))
    try:
        assert window._telegram_worker is None
        assert "Configurar bot" in (window._bot_error or "")
    finally:
        window.close()


def test_telegram_setup_dialog_saves_valid_token(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.PROJECT_ROOT", tmp_path)
    dialog = TelegramSetupDialog()
    try:
        dialog.token_edit.setText(_TOKEN)
        dialog.chat_edit.setText("1446131493")
        dialog._save()

        assert dialog.result() == QDialog.Accepted
        saved = tmp_path / "data" / "telegram.env"
        text = saved.read_text(encoding="utf-8")
        assert f"TELEGRAM_BOT_TOKEN={_TOKEN}" in text
        assert "TELEGRAM_OWNER_CHAT_ID=1446131493" in text
        assert not (tmp_path / ".env").exists()
        if os.name != "nt":
            assert saved.stat().st_mode & 0o777 == 0o600
    finally:
        dialog.close()


def test_telegram_setup_dialog_rejects_bad_token(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.PROJECT_ROOT", tmp_path)
    dialog = TelegramSetupDialog()
    try:
        dialog.token_edit.setText("token-malo")
        dialog._save()

        assert dialog.result() != QDialog.Accepted
        assert "formato" in dialog.status_label.text()
        assert not (tmp_path / ".env").exists()
        assert not (tmp_path / "data" / "telegram.env").exists()
    finally:
        dialog.close()
