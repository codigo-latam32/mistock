-- Fase 4: datos que el bot captura y la PC revisa antes de aprobar.
-- La tabla telegram_inbox se creo en la Fase 1; aqui se amplia.

ALTER TABLE telegram_inbox ADD COLUMN parsed_sku TEXT;
ALTER TABLE telegram_inbox ADD COLUMN parsed_category TEXT;
ALTER TABLE telegram_inbox ADD COLUMN parsed_description TEXT;
ALTER TABLE telegram_inbox ADD COLUMN parsed_min_stock INTEGER;
ALTER TABLE telegram_inbox ADD COLUMN photo_file_id TEXT;

CREATE INDEX IF NOT EXISTS idx_inbox_received
  ON telegram_inbox(received_at DESC);
