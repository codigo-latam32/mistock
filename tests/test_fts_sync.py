from __future__ import annotations


def test_rename_is_reflected_in_search(products):
    product = products.create(name="Café Molido", price_usd_cents=100)

    assert [item.id for item in products.search("cafe")] == [product.id]

    products.update(product.id, name="Té Verde")

    assert products.search("cafe") == []
    assert [item.id for item in products.search("te")] == [product.id]


def test_sku_change_is_reflected_in_search(products):
    product = products.create(name="Producto", sku="VIEJO-1", price_usd_cents=100)

    assert [item.id for item in products.search("VIEJO-1")] == [product.id]

    products.update(product.id, sku="NUEVO-2")

    assert products.search("VIEJO-1") == []
    assert [item.id for item in products.search("NUEVO-2")] == [product.id]


def test_hard_delete_removes_from_search(products, db):
    product = products.create(name="Producto Borrado", price_usd_cents=100)
    assert products.search("borrado") != []

    with db.transaction() as conn:
        conn.execute("DELETE FROM products WHERE id = ?", (product.id,))

    assert products.search("borrado") == []


def test_fts_index_is_consistent(products):
    products.create(name="Café Molido", sku="CAF-1", price_usd_cents=100)
    products.create(name="Azúcar", sku="AZU-1", price_usd_cents=100)

    # 'integrity-check' lanza excepcion si el indice externo quedo corrupto.
    products.db.connection().execute(
        "INSERT INTO products_fts (products_fts) VALUES ('integrity-check')"
    )
