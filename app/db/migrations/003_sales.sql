-- Fase 6: modulo de ventas.
-- Cada venta guarda una copia del nombre, SKU y precio de lo vendido, de modo
-- que editar o desactivar un producto no altere el historial.

CREATE TABLE sales (
  id                INTEGER PRIMARY KEY,
  sold_at           TEXT NOT NULL DEFAULT (datetime('now')),
  total_usd_cents   INTEGER NOT NULL CHECK (total_usd_cents >= 0),
  rate_micros       INTEGER CHECK (rate_micros IS NULL OR rate_micros > 0),
  total_bs_cents    INTEGER CHECK (total_bs_cents IS NULL OR total_bs_cents >= 0),
  note              TEXT,
  status            TEXT NOT NULL DEFAULT 'completed'
                    CHECK (status IN ('completed', 'cancelled')),
  cancelled_at      TEXT
);

CREATE INDEX idx_sales_sold_at ON sales(sold_at DESC);

CREATE TABLE sale_items (
  id                    INTEGER PRIMARY KEY,
  sale_id               INTEGER NOT NULL
                        REFERENCES sales(id) ON DELETE CASCADE,
  product_id            INTEGER REFERENCES products(id) ON DELETE SET NULL,
  name                  TEXT NOT NULL,
  sku                   TEXT,
  unit_price_usd_cents  INTEGER NOT NULL CHECK (unit_price_usd_cents >= 0),
  quantity              INTEGER NOT NULL CHECK (quantity > 0),
  line_total_usd_cents  INTEGER NOT NULL CHECK (line_total_usd_cents >= 0)
);

CREATE INDEX idx_sale_items_sale ON sale_items(sale_id);
CREATE INDEX idx_sale_items_product ON sale_items(product_id);
