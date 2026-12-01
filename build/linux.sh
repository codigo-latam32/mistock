#!/usr/bin/env bash
# Genera MiStock portable para Linux (carpeta + tar.gz + SHA-256).
set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
    PYTHON="python3"
fi

echo "Usando $("$PYTHON" --version)"
rm -rf build/pyinstaller dist

"$PYTHON" -m PyInstaller \
    --noconfirm \
    --clean \
    --distpath dist \
    --workpath build/pyinstaller \
    mistock.spec

"$PYTHON" build/package.py dist/MiStock

echo
echo "Listo. Contenido de dist/:"
ls -lh dist
