#!/usr/bin/env bash
# Crea un acceso directo con icono en el menú de aplicaciones de Linux.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
ICON="$APP_DIR/assets/icon.png"
EXECUTABLE="$APP_DIR/MiStock"

if [ ! -x "$EXECUTABLE" ]; then
    echo "No se encontró el ejecutable MiStock junto a este script." >&2
    exit 1
fi
if [ ! -f "$ICON" ]; then
    echo "No se encontró el icono en $ICON" >&2
    exit 1
fi

APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS_DIR"
ENTRY="$APPS_DIR/mistock.desktop"

cat > "$ENTRY" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=MiStock
Comment=Inventario y productos de la tienda
Exec=$EXECUTABLE
Icon=$ICON
Terminal=false
Categories=Office;Finance;
StartupWMClass=MiStock
EOF

chmod +x "$ENTRY"
echo "Acceso directo creado en $ENTRY"
echo "Si tu menú no lo muestra todavía, cierra sesión y vuelve a entrar."
