#!/usr/bin/env bash
# Genera MiStock portable para Linux (carpeta + tar.gz + SHA-256).
set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
    PYTHON="python3"
fi

BUNDLE="dist/MiStock"
BACKUP_DIR="build/backups"
STAMP="$(date +%Y%m%d-%H%M%S)"
RESTORE=""

restore_data() {
    if [ -n "${RESTORE:-}" ] && [ -d "$RESTORE" ]; then
        echo "Restaurando datos en $BUNDLE/data"
        mkdir -p "$BUNDLE/data"
        cp -a "$RESTORE/." "$BUNDLE/data/"
        RESTORE=""
    fi
}

# Nunca borrar los datos del usuario. Si dist/MiStock/data tiene contenido se
# respalda aquí y se restaura al salir: el tar.gz sale sin datos, pero la copia
# local sigue funcionando con su inventario incluso si la compilación falla.
if [ -d "$BUNDLE/data" ] && [ -n "$(ls -A "$BUNDLE/data" 2>/dev/null)" ]; then
    mkdir -p "$BACKUP_DIR"
    RESTORE="$BACKUP_DIR/data-$STAMP"
    echo "Respaldando datos existentes en $RESTORE"
    cp -a "$BUNDLE/data" "$RESTORE"
fi
trap restore_data EXIT

echo "Usando $("$PYTHON" --version)"
# Solo se borra la carpeta que se va a reconstruir; dist/windows y los
# archivos ya empaquetados se conservan.
rm -rf build/pyinstaller "$BUNDLE"

"$PYTHON" -m PyInstaller \
    --noconfirm \
    --clean \
    --distpath dist \
    --workpath build/pyinstaller \
    mistock.spec

"$PYTHON" build/package.py "$BUNDLE"

restore_data

echo
echo "Listo. Contenido de dist/:"
ls -lh dist
