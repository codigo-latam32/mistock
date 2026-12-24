-- Fase 6.1: categorias sin distincion de mayusculas ni tildes.
-- SQLite NOCASE solo pliega ASCII; name_key usa la clave espanola
-- (SPANISH_KEY se registra en cada conexion desde Database).

ALTER TABLE categories ADD COLUMN name_key TEXT;

UPDATE categories SET name_key = SPANISH_KEY(name);

-- Si ya existen duplicados por tildes (p. ej. Tecnologia / Tecnología),
-- los productos pasan a la categoria mas antigua antes de borrar la copia.
UPDATE products
SET category_id = (
  SELECT MIN(keeper.id)
  FROM categories AS current
  JOIN categories AS keeper ON keeper.name_key = current.name_key
  WHERE current.id = products.category_id
)
WHERE category_id IS NOT NULL;

DELETE FROM categories
WHERE id NOT IN (SELECT MIN(id) FROM categories GROUP BY name_key);

CREATE UNIQUE INDEX idx_categories_name_key ON categories(name_key);

CREATE TRIGGER categories_name_key_ai AFTER INSERT ON categories
WHEN NEW.name_key IS NULL
BEGIN
  UPDATE categories SET name_key = SPANISH_KEY(NEW.name) WHERE id = NEW.id;
END;

CREATE TRIGGER categories_name_key_au AFTER UPDATE OF name ON categories
BEGIN
  UPDATE categories SET name_key = SPANISH_KEY(NEW.name) WHERE id = NEW.id;
END;
