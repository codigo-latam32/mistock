from __future__ import annotations

from datetime import date

import pytest

from app.core.errors import InsufficientStock, NotFound, ValidationError
from app.db.repos.sales import SaleLine, SalesRepo


@pytest.fixture
def sales(db) -> SalesRepo:
    return SalesRepo(db)


def test_sale_decrements_stock_and_keeps_snapshot(products, sales):
    product = products.create(
        name="Café Molido", sku="CAF-001", price_usd_cents=450, stock=10
    )

    sale = sales.create([SaleLine(product.id, 3)], rate_micros=36_500_000)

    assert sale.total_usd_cents == 1350
    assert sale.total_bs_cents == 49275  # 13,50 USD * 36,50 = 492,75 Bs
    assert sale.rate_micros == 36_500_000
    assert sale.item_count == 3
    assert sale.status == "completed"
    assert len(sale.items) == 1
    assert sale.items[0].name == "Café Molido"
    assert sale.items[0].sku == "CAF-001"
    assert sale.items[0].quantity == 3

    assert products.require(product.id).stock == 7

    movements = products.movements(product.id)
    assert [movement.delta for movement in movements] == [10, -3]
    assert movements[-1].reason == "sale"
    assert f"#{sale.id}" in (movements[-1].note or "")


def test_editing_product_does_not_change_past_sale(products, sales):
    product = products.create(name="Mouse", price_usd_cents=800, stock=5)
    sale = sales.create([SaleLine(product.id, 1)])

    products.update(product.id, name="Mouse inalámbrico", price_usd_cents=1200)

    stored = sales.get(sale.id)
    assert stored.items[0].name == "Mouse"
    assert stored.items[0].unit_price_usd_cents == 800
    assert stored.total_usd_cents == 800


def test_discount_price_below_catalog_is_allowed(products, sales):
    product = products.create(name="Cuaderno", price_usd_cents=250, stock=4)

    sale = sales.create([SaleLine(product.id, 2, unit_price_usd_cents=200)])

    assert sale.total_usd_cents == 400
    assert sale.items[0].unit_price_usd_cents == 200
    assert sale.items[0].line_total_usd_cents == 400


def test_insufficient_stock_rolls_back_everything(products, sales, db):
    product = products.create(name="Arroz", price_usd_cents=110, stock=1)

    with pytest.raises(InsufficientStock):
        sales.create([SaleLine(product.id, 2)])

    conn = db.connection()
    assert conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM sale_items").fetchone()[0] == 0
    assert products.require(product.id).stock == 1
    assert len(products.movements(product.id)) == 1


def test_duplicate_lines_validate_aggregated_stock(products, sales):
    product = products.create(name="Taza", price_usd_cents=300, stock=5)

    with pytest.raises(InsufficientStock):
        sales.create(
            [
                SaleLine(product.id, 3),
                SaleLine(product.id, 3),
            ]
        )

    assert products.require(product.id).stock == 5


def test_inactive_product_cannot_be_sold(products, sales):
    product = products.create(name="Viejo", price_usd_cents=100, stock=3)
    products.deactivate(product.id)

    with pytest.raises(ValidationError):
        sales.create([SaleLine(product.id, 1)])


def test_empty_sale_is_rejected(sales):
    with pytest.raises(ValidationError):
        sales.create([])


def test_cancel_sale_restores_stock_and_audits(products, sales):
    product = products.create(name="Café", price_usd_cents=450, stock=10)
    sale = sales.create([SaleLine(product.id, 4)], rate_micros=36_500_000)

    cancelled = sales.cancel(sale.id)

    assert cancelled.is_cancelled
    assert cancelled.cancelled_at is not None
    assert products.require(product.id).stock == 10

    movements = products.movements(product.id)
    assert movements[-1].delta == 4
    assert movements[-1].reason == "adjustment"
    assert "Anulación" in (movements[-1].note or "")
    assert f"#{sale.id}" in (movements[-1].note or "")

    with pytest.raises(ValidationError):
        sales.cancel(sale.id)


def test_cancel_unknown_sale_raises(sales):
    with pytest.raises(NotFound):
        sales.cancel(999)


def test_totals_ignore_cancelled_sales(products, sales):
    first = products.create(name="A", price_usd_cents=100, stock=10)
    second = products.create(name="B", price_usd_cents=250, stock=10)

    sales.create([SaleLine(first.id, 2)], rate_micros=36_500_000)
    cancelled = sales.create([SaleLine(second.id, 4)], rate_micros=36_500_000)
    sales.cancel(cancelled.id)

    totals = sales.totals()
    assert totals.count == 1
    assert totals.items == 2
    assert totals.total_usd_cents == 200
    assert totals.total_bs_cents == 7300  # 2 USD * 36,50

    assert len(sales.history()) == 2


def test_history_filters_by_local_date(products, sales, db):
    product = products.create(name="A", price_usd_cents=100, stock=10)
    sales.create([SaleLine(product.id, 1)])
    db.connection().execute("UPDATE sales SET sold_at = datetime('now', '-2 days')")

    today = sales.history(
        date_from=date.today().isoformat(),
        date_to=date.today().isoformat(),
    )
    assert today == []

    assert len(sales.history()) == 1
    assert len(sales.history(date_from=None, date_to=None)) == 1


def test_top_products_report(products, sales):
    coffee = products.create(name="Café", price_usd_cents=450, stock=20)
    mouse = products.create(name="Mouse", price_usd_cents=800, stock=20)

    sales.create([SaleLine(coffee.id, 5), SaleLine(mouse.id, 2)])

    top = sales.top_products()
    assert [entry.name for entry in top] == ["Café", "Mouse"]
    assert top[0].quantity == 5
    assert top[0].total_usd_cents == 2250
    assert top[1].quantity == 2


def test_new_sale_dialog_registers_sale(qapp, db, products, sales):
    from app.ui.sales_dialogs import NewSaleDialog

    product = products.create(name="Café", price_usd_cents=450, stock=6)
    dialog = NewSaleDialog(
        None, products=products, sales=sales, rate_micros=36_500_000
    )
    dialog._add_product(product)
    assert dialog.table.rowCount() == 1
    assert "Bs" in dialog.total_bs_label.text()

    dialog.accept()

    assert dialog.sale is not None
    assert dialog.sale.total_usd_cents == 450
    assert products.require(product.id).stock == 5


def test_history_dialog_lists_sales(qapp, products, sales):
    from app.ui.sales_dialogs import SalesHistoryDialog

    product = products.create(name="Café", price_usd_cents=450, stock=6)
    sales.create([SaleLine(product.id, 1)], rate_micros=36_500_000)

    dialog = SalesHistoryDialog(None, sales)
    assert dialog.sales_table.rowCount() == 1
    assert "1 venta ·" in dialog.summary_label.text()
    assert dialog.top_table.rowCount() == 1


def test_custom_period_enables_date_range(qapp, sales):
    from app.ui.sales_dialogs import SalesHistoryDialog

    dialog = SalesHistoryDialog(None, sales)
    assert not dialog.from_edit.isEnabled()

    dialog.period_combo.setCurrentIndex(dialog.period_combo.findData("custom"))
    assert dialog.from_edit.isEnabled()
    assert dialog.to_edit.isEnabled()

    dialog.period_combo.setCurrentIndex(dialog.period_combo.findData("today"))
    assert not dialog.from_edit.isEnabled()
