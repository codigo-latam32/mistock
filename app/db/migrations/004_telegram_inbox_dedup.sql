-- Fase 6.1: permitir reenviar la misma foto con otro pie o caption.
-- Telegram identifica cada actualizacion con update_id (unico); file_unique_id
-- identifica la foto, que puede usarse en varias capturas distintas.

CREATE TABLE telegram_inbox_new (
  id                  INTEGER PRIMARY KEY,
  update_id           INTEGER UNIQUE,
  file_unique_id      TEXT,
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
  reviewed_at         TEXT,
  parsed_sku          TEXT,
  parsed_category     TEXT,
  parsed_description  TEXT,
  parsed_min_stock    INTEGER,
  photo_file_id       TEXT
);

INSERT INTO telegram_inbox_new (
  id, update_id, file_unique_id, chat_id, from_user_id, username,
  caption_raw, parsed_name, parsed_price_cents, parsed_stock,
  local_image_path, thumb_path, status, error_msg, product_id,
  received_at, reviewed_at, parsed_sku, parsed_category,
  parsed_description, parsed_min_stock, photo_file_id
)
SELECT
  id, update_id, file_unique_id, chat_id, from_user_id, username,
  caption_raw, parsed_name, parsed_price_cents, parsed_stock,
  local_image_path, thumb_path, status, error_msg, product_id,
  received_at, reviewed_at, parsed_sku, parsed_category,
  parsed_description, parsed_min_stock, photo_file_id
FROM telegram_inbox;

DROP TABLE telegram_inbox;
ALTER TABLE telegram_inbox_new RENAME TO telegram_inbox;

CREATE INDEX idx_inbox_status ON telegram_inbox(status, received_at DESC);
CREATE INDEX idx_inbox_received ON telegram_inbox(received_at DESC);
CREATE INDEX idx_inbox_file_unique ON telegram_inbox(file_unique_id);
