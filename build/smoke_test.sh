#!/usr/bin/env bash
# Prueba de humo del paquete Linux: extrae, verifica y arranca sin datos.
set -euo pipefail

cd "$(dirname "$0")/.."
ARCHIVE="${1:-dist/MiStock-linux-x86_64.tar.gz}"
TEMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TEMP_DIR"' EXIT

echo "Extrayendo $ARCHIVE…"
tar -xzf "$ARCHIVE" -C "$TEMP_DIR"
BUNDLE="$TEMP_DIR/MiStock"

echo "Verificando que no haya datos ni tokens…"
if [ -e "$BUNDLE/data" ] || [ -e "$BUNDLE/.env" ]; then
    echo "ERROR: el paquete contiene data/ o .env" >&2
    exit 1
fi
.venv/bin/python build/check_bundle.py "$BUNDLE"

echo "Arrancando 9 segundos en modo offscreen…"
set +e
QT_QPA_PLATFORM=offscreen timeout 9s "$BUNDLE/MiStock"
code=$?
set -e
if [ "$code" -ne 0 ] && [ "$code" -ne 124 ]; then
    echo "ERROR: MiStock terminó con código $code" >&2
    exit 1
fi

echo "Comprobando la base creada en limpio…"
python3 - "$BUNDLE/data/inventario.db" <<'PY'
import sqlite3
import sys

conn = sqlite3.connect(sys.argv[1])
products, categories = conn.execute(
    "SELECT (SELECT COUNT(*) FROM products), (SELECT COUNT(*) FROM categories)"
).fetchone()
version = conn.execute("PRAGMA user_version").fetchone()[0]
print(f"  productos={products} categorías={categories} esquema={version}")
if products or categories or version < 2:
    raise SystemExit("ERROR: la instalación limpia no arrancó vacía")
PY

echo "Prueba de humo correcta."
