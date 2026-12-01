# -*- mode: python ; coding: utf-8 -*-
"""Empaquetado portable de MiStock con PyInstaller (onedir)."""

import sys

from PyInstaller.utils.hooks import collect_all

datas = [
    ("app/db/migrations", "app/db/migrations"),
    ("app/ui/assets", "app/ui/assets"),
    ("assets/icon.png", "assets"),
    ("README.md", "."),
    ("INSTALL.md", "."),
]

binaries = []
hiddenimports = []

# python-telegram-bot carga módulos de forma dinámica; collect_all copia
# código, datos y binarios de todo el paquete.
telegram_datas, telegram_binaries, telegram_hidden = collect_all("telegram")
datas += telegram_datas
binaries += telegram_binaries
hiddenimports += telegram_hidden

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "_pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MiStock",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon.ico" if sys.platform == "win32" else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MiStock",
)
