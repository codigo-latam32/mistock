"""Rutas a recursos empaquetados con PyInstaller.

En desarrollo los recursos viven en la raíz del proyecto. En un binario
``onedir`` PyInstaller los copia a ``_internal`` y expone esa carpeta en
``sys._MEIPASS``, así que hay que resolverlas en tiempo de ejecución.
"""

from __future__ import annotations

import sys
from pathlib import Path


def resource_root() -> Path:
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled)
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    return resource_root().joinpath(*parts)
