"""Textos y diálogos compartidos para importar datos de otra instalación."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from app.core.errors import InventoryError
from app.services.importer import (
    ImportPlan,
    ImportResult,
    inspect_source,
)


def format_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.0f} KB"
    return f"{num_bytes} B"


def describe_plan(plan: ImportPlan) -> str:
    lines = [
        f"Carpeta de datos: {plan.source_data_dir}",
        f"Versión del esquema: {plan.schema_version}",
        f"Productos: {plan.product_count}",
    ]
    if plan.pending_count:
        lines.append(f"Pendientes de Telegram: {plan.pending_count}")
    if plan.sale_count:
        lines.append(f"Ventas registradas: {plan.sale_count}")
    lines.append(
        f"Fotos en catálogo: {plan.image_count} · "
        f"Tamaño aproximado: {format_size(plan.total_bytes)}"
    )
    if plan.has_telegram_config:
        lines.append(
            "Telegram: sí · se copiarán el token y el chat del dueño."
        )
    else:
        lines.append(
            "Telegram: no se encontró un token válido · se conservará la "
            "configuración actual, si existe."
        )
    for warning in plan.warnings:
        lines.append(f"Aviso: {warning}")
    return "\n".join(lines)


def describe_result(result: ImportResult) -> str:
    lines = [f"Se importaron {result.product_count} productos."]
    if result.pending_count:
        lines.append(f"Pendientes de Telegram: {result.pending_count}.")
    if result.sale_count:
        lines.append(f"Ventas registradas: {result.sale_count}.")
    lines.append(f"Fotos en catálogo: {result.image_count}.")
    if result.telegram_imported:
        lines.append("Configuración de Telegram: importada.")
    else:
        lines.append("Configuración de Telegram: se conservó la actual.")
    lines.append("")
    lines.append("Respaldo de los datos anteriores:")
    lines.append(str(result.backup_dir))
    for warning in result.warnings:
        lines.append(f"Aviso: {warning}")
    return "\n".join(lines)


def ask_import_source(
    parent, data_dir: Path, *, restart_note: bool = False
) -> Path | None:
    """Pide una carpeta, valida el origen y confirma con un resumen."""
    folder = QFileDialog.getExistingDirectory(
        parent,
        "Selecciona la carpeta de la instalación antigua (o su carpeta data/)",
        str(Path.home()),
    )
    if not folder:
        return None

    try:
        plan = inspect_source(folder, data_dir)
    except InventoryError as exc:
        QMessageBox.warning(parent, "No se puede importar", str(exc))
        return None

    extra = (
        "Al continuar, MiStock se cerrará, respaldará tus datos actuales e "
        "importará los seleccionados; luego se volverá a abrir."
        if restart_note
        else "Se respaldarán tus datos actuales en data/backups/ antes de importar."
    )
    answer = QMessageBox.question(
        parent,
        "Importar inventario",
        f"{describe_plan(plan)}\n\n{extra}\n\n¿Continuar?",
        QMessageBox.Yes | QMessageBox.No,
        QMessageBox.No,
    )
    return Path(folder) if answer == QMessageBox.Yes else None
