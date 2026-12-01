-- Fase 1: esquema inicial de Inventario Local.
-- Se aplica una sola vez; la version se controla con PRAGMA user_version.

CREATE TABLE categories (
  id          INTEGER PRIMARY KEY,
  name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
  created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE products (
  id               INTEGER PRIMARY KEY,
  sku              TEXT UNIQUE COLLATE NOCASE,      -- opcional, codigo interno / barras
  name             TEXT NOT NULL,
  description      TEXT,
  category_id      INTEGER REFERENCES categories(id) ON DELETE SET NULL,
  price_usd_cents  INTEGER NOT NULL CHECK (price_usd_cents >= 0),
  stock            INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
  min_stock        INTEGER NOT NULL DEFAULT 0 CHECK (min_stock >= 0),
  image_path       TEXT,                            -- relativo a data/images/...
  thumb_path       TEXT,                            -- relativo a data/thumbs/...
  source           TEXT NOT NULL DEFAULT 'pc'
                   CHECK (source IN ('pc', 'telegram')),
  is_active        INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
  created_at       TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX idx_products_name   ON products(name COLLATE NOCASE);
CREATE INDEX idx_products_cat    ON products(category_id);
CREATE INDEX idx_products_active ON products(is_active);

-- Busqueda instantanea insensible a acentos (cafe -> Cafe).
CREATE VIRTUAL TABLE products_fts USING fts5(
  name,
  sku,
  description,
  content='products',
  content_rowid='id',
  tokenize="unicode61 remove_diacritics 2"
);

CREATE TRIGGER products_ai AFTER INSERT ON products BEGIN
  INSERT INTO products_fts(rowid, name, sku, description)
  VALUES (new.id, new.name, new.sku, new.description);
END;

CREATE TRIGGER products_ad AFTER DELETE ON products BEGIN
  INSERT INTO products_fts(products_fts, rowid, name, sku, description)
  VALUES ('delete', old.id, old.name, old.sku, old.description);
END;

CREATE TRIGGER products_au AFTER UPDATE ON products BEGIN
  INSERT INTO products_fts(products_fts, rowid, name, sku, description)
  VALUES ('delete', old.id, old.name, old.sku, old.description);
  INSERT INTO products_fts(rowid, name, sku, description)
  VALUES (new.id, new.name, new.sku, new.description);
END;

-- Auditoria y entradas/salidas manuales. 'sale' queda reservado para el futuro.
CREATE TABLE stock_movements (
  id          INTEGER PRIMARY KEY,
  product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
  delta       INTEGER NOT NULL CHECK (delta <> 0),
  reason      TEXT NOT NULL
              CHECK (reason IN ('initial', 'purchase', 'sale', 'adjustment', 'telegram', 'import')),
  note        TEXT,
  created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX idx_movements_product ON stock_movements(product_id, created_at);

CREATE TABLE settings (
  key         TEXT PRIMARY KEY,
  value       TEXT,
  updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE telegram_users (
  chat_id     INTEGER PRIMARY KEY,
  label       TEXT NOT NULL,
  role        TEXT NOT NULL DEFAULT 'owner' CHECK (role IN ('owner', 'staff')),
  is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
  added_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Historial de tasa BCV. La tasa vigente es la fila con is_current = 1.
CREATE TABLE bcv_rates (
  id           INTEGER PRIMARY KEY,
  rate_micros  INTEGER NOT NULL CHECK (rate_micros > 0),  -- Bs por USD x 1.000.000
  source       TEXT NOT NULL CHECK (source IN ('bcv', 'manual', 'fallback')),
  value_date   TEXT,
  fetched_at   TEXT NOT NULL DEFAULT (datetime('now')),
  raw_payload  TEXT,
  is_current   INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1))
);

CREATE UNIQUE INDEX idx_rate_current ON bcv_rates(is_current) WHERE is_current = 1;
CREATE INDEX idx_rate_fetched ON bcv_rates(fetched_at DESC);

-- Bandeja de entrada del bot (Fase 4). Se crea ahora para no migrar despues.
CREATE TABLE telegram_inbox (
  id                  INTEGER PRIMARY KEY,
  update_id           INTEGER UNIQUE,
  file_unique_id      TEXT UNIQUE,
  chat_id             INTEGER NOT NULL,
  from_user_id        INTEGER,
  username            TEXT,
  caption_raw         TEXT,
  parsed_name         TEXT,
  parsed_price_cents  INTEGER,
  parsed_stock        INTEGER,
  local_image_path    TEXT,
  thumb_path          TEXT,
  status              TEXT NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending', 'approved', 'rejected', 'error')),
  error_msg           TEXT,
  product_id          INTEGER REFERENCES products(id) ON DELETE SET NULL,
  received_at         TEXT NOT NULL DEFAULT (datetime('now')),
  reviewed_at         TEXT
);

CREATE INDEX idx_inbox_status ON telegram_inbox(status, received_at DESC);

-- Valores por defecto de configuracion.
INSERT INTO settings (key, value) VALUES
  ('bcv_auto_enabled',  '1'),
  ('bcv_refresh_hours', '6'),
  ('currency_rounding', 'standard'),
  ('telegram_enabled',  '0');
