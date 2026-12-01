from __future__ import annotations

import pytest

from app.core.errors import DuplicateSKU


def test_sku_must_be_unique(products):
    products.create(name="Café", sku="CAF-001", price_usd_cents=100)

    with pytest.raises(DuplicateSKU):
        products.create(name="Otro café", sku="CAF-001", price_usd_cents=200)


def test_sku_uniqueness_is_case_insensitive(products):
    products.create(name="Café", sku="CAF-001", price_usd_cents=100)

    with pytest.raises(DuplicateSKU):
        products.create(name="Otro café", sku="caf-001", price_usd_cents=200)


def test_update_to_existing_sku_fails(products):
    first = products.create(name="Café", sku="CAF-001", price_usd_cents=100)
    products.create(name="Té", sku="TE-001", price_usd_cents=100)

    with pytest.raises(DuplicateSKU):
        products.update(first.id, sku="TE-001")


def test_null_skus_can_repeat(products):
    first = products.create(name="Uno", price_usd_cents=100)
    second = products.create(name="Dos", price_usd_cents=100)

    assert first.sku is None
    assert second.sku is None


def test_get_by_sku_is_case_insensitive(products):
    product = products.create(name="Café", sku="CAF-001", price_usd_cents=100)

    assert products.get_by_sku("caf-001") == product
    assert products.get_by_sku("CAF-001") == product
    assert products.get_by_sku("NO-EXISTE") is None


def test_sku_is_trimmed(products):
    product = products.create(name="Café", sku="  CAF-001  ", price_usd_cents=100)
    assert product.sku == "CAF-001"
