from __future__ import annotations

import pytest


@pytest.fixture
def catalog(products, categories):
    bebidas = categories.create("Bebidas")
    abarrotes = categories.create("Abarrotes")

    cafe = products.create(
        name="Café Molido",
        sku="CAF-001",
        price_usd_cents=450,
        stock=5,
        category_id=bebidas.id,
    )
    cafetera = products.create(
        name="Cafetera Eléctrica",
        sku="CAF-100",
        price_usd_cents=2500,
        stock=2,
        category_id=bebidas.id,
    )
    azucar = products.create(
        name="Azúcar",
        sku="AZU-001",
        price_usd_cents=105,
        stock=10,
        category_id=abarrotes.id,
    )
    viejo = products.create(
        name="Café Viejo",
        sku="CAF-999",
        price_usd_cents=100,
        stock=0,
        category_id=bebidas.id,
    )
    products.deactivate(viejo.id)

    return {
        "cafe": cafe,
        "cafetera": cafetera,
        "azucar": azucar,
        "viejo": viejo,
        "bebidas": bebidas,
        "abarrotes": abarrotes,
    }


def test_search_ignores_accents(products, catalog):
    names = {product.name for product in products.search("cafe")}
    assert names == {"Café Molido", "Cafetera Eléctrica"}


def test_search_is_prefix_based(products, catalog):
    assert [product.name for product in products.search("cafet")] == [
        "Cafetera Eléctrica"
    ]


def test_search_by_sku(products, catalog):
    results = products.search("CAF-001")
    assert [product.name for product in results] == ["Café Molido"]


def test_search_excludes_inactive_by_default(products, catalog):
    names = {product.name for product in products.search("cafe")}
    assert "Café Viejo" not in names

    names_with_inactive = {
        product.name for product in products.search("cafe", include_inactive=True)
    }
    assert "Café Viejo" in names_with_inactive


def test_search_filters_by_category(products, catalog):
    results = products.search("caf", category_id=catalog["abarrotes"].id)
    assert results == []

    results = products.search("azu", category_id=catalog["abarrotes"].id)
    assert [product.name for product in results] == ["Azúcar"]


def test_empty_query_lists_everything_sorted(products, catalog):
    results = products.search("", limit=2)
    assert [product.name for product in results] == ["Azúcar", "Café Molido"]

    results = products.search("", limit=1, offset=1)
    assert [product.name for product in results] == ["Café Molido"]


def test_search_sanitizes_fts_syntax(products, catalog):
    # Comillas, asteriscos y parentesis no deben romper la consulta.
    assert products.search('"caf*') != []
    assert isinstance(products.search("caf* OR ("), list)
    assert products.search("!!!") == []
    assert products.search("   ") != []


def test_search_validates_arguments(products):
    from app.core.errors import ValidationError

    with pytest.raises(ValidationError):
        products.search("x", limit=0)
    with pytest.raises(ValidationError):
        products.search("x", limit=10_000)
    with pytest.raises(ValidationError):
        products.search("x", offset=-1)
    with pytest.raises(ValidationError):
        products.search(123)  # type: ignore[arg-type]


def test_count_matching_mirrors_search(products, catalog):
    assert products.count_matching("cafe") == 2
    assert products.count_matching("cafe", include_inactive=True) == 3
    assert products.count_matching("caf", category_id=catalog["abarrotes"].id) == 0
    assert products.count_matching("") == 3
    assert products.count_matching("!!!") == 0
