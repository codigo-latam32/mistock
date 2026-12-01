from __future__ import annotations

import time

import pytest

from app.core.errors import NotFound, ValidationError


def test_create_and_get(products):
    product = products.create(
        name="Café Molido", price_usd_cents=450, stock=3, sku="CAF-1"
    )

    assert product.id > 0
    assert product.name == "Café Molido"
    assert product.stock == 3
    assert product.is_active is True
    assert product.source == "pc"
    assert products.get(product.id) == product


def test_create_normalizes_text(products):
    product = products.create(name="  Café   Molido  ", price_usd_cents=100)
    assert product.name == "Café Molido"
    assert product.sku is None
    assert product.description is None


def test_update_fields_and_timestamp(products):
    product = products.create(name="Producto", price_usd_cents=100)
    time.sleep(1.05)

    updated = products.update(
        product.id, name="Producto editado", price_usd_cents=250
    )

    assert updated.name == "Producto editado"
    assert updated.price_usd_cents == 250
    assert updated.updated_at != product.updated_at


def test_update_rejects_stock_and_unknown_fields(products):
    product = products.create(name="Producto", price_usd_cents=100)

    with pytest.raises(ValidationError):
        products.update(product.id, stock=5)
    with pytest.raises(ValidationError):
        products.update(product.id, campo_inventado="x")


def test_update_validation(products):
    product = products.create(name="Producto", price_usd_cents=100)

    with pytest.raises(ValidationError):
        products.update(product.id, name="")
    with pytest.raises(ValidationError):
        products.update(product.id, price_usd_cents=-1)


def test_deactivate_hides_from_default_search(products):
    product = products.create(name="Único Producto", price_usd_cents=100)

    products.deactivate(product.id)

    stored = products.get(product.id)
    assert stored is not None
    assert stored.is_active is False
    assert products.search("unico") == []
    assert len(products.search("unico", include_inactive=True)) == 1


def test_activate_returns_product_to_default_search(products):
    product = products.create(name="Único Producto", price_usd_cents=100)
    products.deactivate(product.id)

    products.activate(product.id)

    stored = products.get(product.id)
    assert stored is not None
    assert stored.is_active is True
    assert len(products.search("unico")) == 1


def test_missing_product_raises(products):
    with pytest.raises(NotFound):
        products.require(999)
    with pytest.raises(NotFound):
        products.update(999, name="X")
    with pytest.raises(NotFound):
        products.deactivate(999)
    with pytest.raises(NotFound):
        products.activate(999)


def test_create_validation(products):
    with pytest.raises(ValidationError):
        products.create(name="", price_usd_cents=1)
    with pytest.raises(ValidationError):
        products.create(name="X", price_usd_cents=-1)
    with pytest.raises(ValidationError):
        products.create(name="X", price_usd_cents=1, stock=-1)
    with pytest.raises(ValidationError):
        products.create(name="X", price_usd_cents=1, min_stock=-1)
    with pytest.raises(ValidationError):
        products.create(name="X", price_usd_cents=1, source="otro")


def test_count_and_low_stock(products):
    products.create(name="Normal", price_usd_cents=100, stock=10, min_stock=2)
    products.create(name="Bajo", price_usd_cents=100, stock=1, min_stock=3)
    products.create(name="Sin minimo", price_usd_cents=100, stock=0, min_stock=0)

    assert products.count() == 3
    low = products.list_low_stock()
    assert [product.name for product in low] == ["Bajo"]
