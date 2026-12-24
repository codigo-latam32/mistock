from __future__ import annotations

import pytest

from app.core.errors import DuplicateCategory, NotFound, ValidationError


def test_create_and_list(categories):
    bebidas = categories.create("Bebidas")
    abarrotes = categories.create("Abarrotes")

    assert bebidas.id > 0
    assert [category.name for category in categories.list()] == ["Abarrotes", "Bebidas"]
    assert categories.get(bebidas.id) == bebidas
    assert categories.get_by_name("bebidas") == bebidas


def test_duplicate_name_is_case_insensitive(categories):
    categories.create("Bebidas")
    with pytest.raises(DuplicateCategory):
        categories.create("bebidas")
    with pytest.raises(DuplicateCategory):
        categories.create("  BEBIDAS  ")


def test_rename(categories):
    category = categories.create("Bebida")
    renamed = categories.rename(category.id, "Bebidas")
    assert renamed.name == "Bebidas"
    assert categories.get_by_name("bebida") is None


def test_accent_insensitive_lookup_and_duplicates(categories):
    tecnologia = categories.create("Tecnología")

    assert categories.get_by_name("tecnologia") == tecnologia
    assert categories.get_by_name("TECNOLOGIA") == tecnologia
    with pytest.raises(DuplicateCategory):
        categories.create("Tecnologia")
    with pytest.raises(DuplicateCategory):
        categories.create("TECNOLOGÍA")


def test_rename_updates_accent_insensitive_key(categories):
    tecnologia = categories.create("Tecnología")
    hogar = categories.create("Hogar")

    with pytest.raises(DuplicateCategory):
        categories.rename(hogar.id, "Tecnologia")
    assert categories.get(hogar.id).name == "Hogar"

    renamed = categories.rename(hogar.id, "Electrónica")
    assert categories.get_by_name("electronica") == renamed
    assert categories.get_by_name("Hogar") is None
    assert categories.get_by_name("Tecnologia") == tecnologia


def test_rename_to_existing_name_fails(categories):
    categories.create("Bebidas")
    abarrotes = categories.create("Abarrotes")

    with pytest.raises(DuplicateCategory):
        categories.rename(abarrotes.id, "Bebidas")


def test_delete_sets_product_category_to_null(categories, products):
    category = categories.create("Bebidas")
    product = products.create(
        name="Café", price_usd_cents=100, category_id=category.id
    )

    categories.delete(category.id)

    stored = products.require(product.id)
    assert stored.category_id is None
    assert categories.get(category.id) is None


def test_delete_missing_category(categories):
    with pytest.raises(NotFound):
        categories.delete(999)


def test_invalid_names(categories):
    with pytest.raises(ValidationError):
        categories.create("   ")
    with pytest.raises(ValidationError):
        categories.create("x" * 81)
