"""Verifica, archiva y firma el paquete portable de MiStock.

Uso:
    python build/package.py dist/MiStock
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path

from check_bundle import verify

ROOT = Path(__file__).resolve().parent.parent


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksum(archive: Path) -> Path:
    target = archive.with_name(archive.name + ".sha256")
    target.write_text(
        f"{sha256(archive)}  {archive.name}\n", encoding="utf-8"
    )
    return target


def make_tar_gz(bundle: Path, destination: Path) -> None:
    with tarfile.open(destination, "w:gz") as archive:
        archive.add(bundle, arcname=bundle.name)


def make_zip(bundle: Path, destination: Path) -> None:
    with zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for path in sorted(bundle.rglob("*")):
            archive.write(path, arcname=path.relative_to(bundle.parent))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    bundle = Path(args[0] if args else "dist/MiStock").resolve()

    # Copia de seguridad de la documentación por si el spec cambia.
    for name in ("README.md", "INSTALL.md"):
        source = ROOT / name
        if source.is_file() and bundle.is_dir():
            shutil.copy2(source, bundle / name)

    if bundle.is_dir():
        # Icono en la raíz para accesos directos de Linux.
        icon_source = bundle / "_internal" / "assets" / "icon.png"
        if icon_source.is_file():
            (bundle / "assets").mkdir(exist_ok=True)
            shutil.copy2(icon_source, bundle / "assets" / "icon.png")

        if sys.platform != "win32":
            shortcut = ROOT / "build" / "create_shortcut.sh"
            if shortcut.is_file():
                target = bundle / "create_shortcut.sh"
                shutil.copy2(shortcut, target)
                target.chmod(0o755)

    errors = verify(bundle)
    if errors:
        print("PAQUETE RECHAZADO:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    dist = bundle.parent
    if sys.platform == "win32":
        archive = dist / "MiStock-windows-x64.zip"
        make_zip(bundle, archive)
    else:
        archive = dist / "MiStock-linux-x86_64.tar.gz"
        make_tar_gz(bundle, archive)

    checksum = write_checksum(archive)
    size_mb = archive.stat().st_size / (1024 * 1024)
    print(f"Archivo:  {archive} ({size_mb:.1f} MB)")
    print(f"SHA-256:  {sha256(archive)}")
    print(f"Suma:     {checksum}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
