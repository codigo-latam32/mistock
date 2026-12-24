"""Aborta el empaquetado si el bundle contiene datos privados.

Uso:
    python build/check_bundle.py dist/MiStock
"""

from __future__ import annotations

import sys
from pathlib import Path

FORBIDDEN_NAMES = {".env", "telegram.env", "app.lock", "inventario.db"}
REQUIRED_FILES = (
    "app/db/migrations/001_init.sql",
    "app/db/migrations/002_telegram_pending.sql",
    "app/db/migrations/003_sales.sql",
    "app/db/migrations/004_telegram_inbox_dedup.sql",
    "app/db/migrations/005_categories_spanish_nocase.sql",
    "app/ui/assets/check.png",
    "assets/icon.png",
)
REQUIRED_DOCS = ("README.md", "INSTALL.md")


def verify(bundle: Path) -> list[str]:
    errors: list[str] = []

    if not bundle.is_dir():
        return [f"No existe la carpeta del paquete: {bundle}"]

    executable = next(
        (
            candidate
            for candidate in (bundle / "MiStock", bundle / "MiStock.exe")
            if candidate.is_file()
        ),
        None,
    )
    if executable is None:
        errors.append("Falta el ejecutable MiStock (o MiStock.exe).")

    if (bundle / "data").exists():
        errors.append("El paquete contiene data/ (base, fotos o registros).")
    for name in sorted(FORBIDDEN_NAMES):
        if (bundle / name).exists():
            errors.append(f"El paquete contiene un archivo prohibido: {name}")

    # Los recursos pueden estar en la raíz (PyInstaller < 6) o en _internal.
    candidates = (bundle, bundle / "_internal")
    for relative in REQUIRED_FILES:
        if not any((base / relative).is_file() for base in candidates):
            errors.append(f"Falta un recurso necesario: {relative}")
    for doc in REQUIRED_DOCS:
        if not (bundle / doc).is_file():
            errors.append(f"Falta la documentación: {doc}")

    for path in bundle.rglob("*"):
        if path.is_file() and path.name in FORBIDDEN_NAMES:
            errors.append(f"Archivo privado dentro del paquete: {path.relative_to(bundle)}")
        if path.is_file() and path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
            errors.append(f"Base de datos dentro del paquete: {path.relative_to(bundle)}")

    return errors


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    bundle = Path(args[0] if args else "dist/MiStock")

    errors = verify(bundle)
    if errors:
        print("PAQUETE RECHAZADO:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(f"Paquete limpio: {bundle.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
