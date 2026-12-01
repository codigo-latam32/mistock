from __future__ import annotations

import pytest

from app.core.errors import InsufficientStock, ValidationError


def test_initial_stock_creates_movement(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=5)

    movements = products.movements(product.id)
    assert len(movements) == 1
    assert movements[0].delta == 5
    assert movements[0].reason == "initial"


def test_create_without_stock_has_no_movements(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=0)
    assert products.movements(product.id) == []


def test_adjust_increases_and_decreases(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=5)

    product = products.adjust_stock(product.id, 3, "purchase", "compra")
    assert product.stock == 8

    product = products.adjust_stock(product.id, -2, "adjustment")
    assert product.stock == 6

    movements = products.movements(product.id)
    assert [movement.delta for movement in movements] == [5, 3, -2]
    assert [movement.reason for movement in movements] == [
        "initial",
        "purchase",
        "adjustment",
    ]
    assert movements[1].note == "compra"


def test_adjust_cannot_go_negative(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=5)

    with pytest.raises(InsufficientStock):
        products.adjust_stock(product.id, -6, "adjustment")

    assert products.require(product.id).stock == 5
    assert len(products.movements(product.id)) == 1


def test_zero_delta_is_rejected(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=5)
    with pytest.raises(ValidationError):
        products.adjust_stock(product.id, 0)
    assert len(products.movements(product.id)) == 1


def test_invalid_reason_is_rejected(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=5)
    with pytest.raises(ValidationError):
        products.adjust_stock(product.id, 1, "regalo")
    assert products.require(product.id).stock == 5


def test_set_stock_records_the_difference(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=5)

    product = products.set_stock(product.id, 10, "conteo fisico")

    assert product.stock == 10
    movements = products.movements(product.id)
    assert [movement.delta for movement in movements] == [5, 5]
    assert movements[-1].reason == "adjustment"
    assert movements[-1].note == "conteo fisico"


def test_set_same_stock_does_not_create_movement(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=5)
    products.set_stock(product.id, 5)
    assert len(products.movements(product.id)) == 1


def test_inactive_product_cannot_be_adjusted(products):
    product = products.create(name="Arroz", price_usd_cents=110, stock=5)
    products.deactivate(product.id)

    with pytest.raises(ValidationError):
        products.adjust_stock(product.id, 1)
