"""Importacion segura de datos de otra instalacion de MiStock.

El origen puede ser la carpeta de una instalacion (con ``data/`` dentro) o
directamente su carpeta ``data/``. Antes de tocar los datos actuales se
valida una instantanea de la base, se muestra un resumen al usuario y se
guarda un respaldo completo en ``data/backups/import-FECHA/``.
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from app.config import (
    TELEGRAM_FILENAME,
    read_env_file,
    validate_chat_id,
    validate_telegram_token,
)
from app.core.errors import ImportDataError
from app.db.migrations import latest_version

LOGGER = logging.getLogger(__name__)

DB_FILES = ("inventario.db", "inventario.db-wal", "inventario.db-shm")
MEDIA_DIRS = ("images", "thumbs", "inbox")
REQUIRED_TABLES = frozenset({"products", "categories", "settings", "bcv_rates"})


@dataclass(frozen=True, slots=True)
class ImportPlan:
    source_root: Path | None
    source_data_dir: Path
    schema_version: int
    product_count: int
    pending_count: int
    sale_count: int
    image_count: int
    has_telegram_config: bool
    telegram_chat_id: str | None
    telegram_token: str | None = field(repr=False)
    total_bytes: int
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ImportResult:
    source_data_dir: Path
    backup_dir: Path
    schema_version: int
    product_count: int
    pending_count: int
    sale_count: int
    image_count: int
    telegram_imported: bool
    warnings: tuple[str, ...] = ()


def _source_layout(folder: str | Path) -> tuple[Path | None, Path]:
    raw = Path(folder).expanduser().resolve()
    if not raw.is_dir():
        raise ImportDataError(f"La carpeta seleccionada no existe: {raw}")

    if (raw / "inventario.db").is_file():
        root = raw.parent if raw.name.casefold() == "data" else None
        return root, raw

    nested = raw / "data" / "inventario.db"
    if nested.is_file():
        return raw, raw / "data"

    if (raw / "data").is_dir():
        raise ImportDataError(
            "La carpeta data/ no contiene inventario.db. "
            "Selecciona la carpeta de una instalación de MiStock."
        )
    raise ImportDataError(
        "No se encontró inventario.db en la carpeta seleccionada. "
        "Elige la carpeta de la instalación antigua o su carpeta data/."
    )


def _snapshot_database(source_db: Path, target_db: Path) -> None:
    """Copia la base de origen (incluido su WAL) a un archivo unico."""
    target_db.parent.mkdir(parents=True, exist_ok=True)
    try:
        source_uri = source_db.resolve().as_uri() + "?mode=ro"
        source = sqlite3.connect(source_uri, uri=True, timeout=5.0)
        try:
            target = sqlite3.connect(target_db)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()
        return
    except sqlite3.Error:
        # Algunas bases en WAL no se pueden abrir en solo lectura si falta
        # el -shm; copiamos el trio a una carpeta temporal y reintentamos.
        try:
            target_db.unlink(missing_ok=True)
        except OSError:
            pass

    try:
        with tempfile.TemporaryDirectory(prefix="mistock-src-") as tmp:
            temp_source = Path(tmp) / "inventario.db"
            shutil.copy2(source_db, temp_source)
            for suffix in ("-wal", "-shm"):
                extra = source_db.with_name(source_db.name + suffix)
                if extra.is_file():
                    shutil.copy2(extra, temp_source.with_name(temp_source.name + suffix))
            source = sqlite3.connect(temp_source, timeout=5.0)
            try:
                target = sqlite3.connect(target_db)
                try:
                    source.backup(target)
                finally:
                    target.close()
            finally:
                source.close()
    except (OSError, sqlite3.Error) as exc:
        try:
            target_db.unlink(missing_ok=True)
        except OSError:
            pass
        raise ImportDataError(
            "No se pudo leer la base de datos de origen. "
            "Cierra MiStock en la instalación antigua e inténtalo de nuevo."
        ) from exc


def _inspect_database(db_path: Path) -> tuple[int, int, int, int]:
    """Valida la instantanea y devuelve (version, productos, pendientes, ventas)."""
    try:
        conn = sqlite3.connect(db_path, timeout=5.0)
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchall()
            if len(integrity) != 1 or integrity[0][0] != "ok":
                raise ImportDataError(
                    "La base de datos de origen está dañada o incompleta."
                )

            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version < 1:
                raise ImportDataError(
                    "El archivo inventario.db no parece una base de MiStock válida."
                )
            supported = latest_version()
            if version > supported:
                raise ImportDataError(
                    f"La base de origen usa el esquema {version}, más nuevo que "
                    f"esta versión de MiStock ({supported}). Actualiza MiStock "
                    "antes de importar."
                )

            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            missing = REQUIRED_TABLES - tables
            if missing:
                raise ImportDataError(
                    "El archivo inventario.db no es una base de MiStock "
                    f"(faltan tablas: {', '.join(sorted(missing))})."
                )

            foreign_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_errors:
                raise ImportDataError(
                    "La base de origen tiene referencias internas inconsistentes "
                    "y no se puede importar sin riesgo."
                )

            products = int(
                conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
            )
            pending = 0
            if "telegram_inbox" in tables:
                pending = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM telegram_inbox WHERE status = 'pending'"
                    ).fetchone()[0]
                )
            sales = 0
            if "sales" in tables:
                sales = int(conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0])
            return version, products, pending, sales
        finally:
            conn.close()
    except ImportDataError:
        raise
    except sqlite3.Error as exc:
        raise ImportDataError(
            "No se pudo leer la base de datos de origen; el archivo no es una "
            "base SQLite válida de MiStock."
        ) from exc


def _telegram_candidates(
    source_root: Path | None, source_data: Path
) -> list[Path]:
    candidates = [source_data / TELEGRAM_FILENAME]
    if source_root is not None:
        candidates.append(source_root / ".env")
    elif source_data.name.casefold() == "data":
        candidates.append(source_data.parent / ".env")
    candidates.append(source_data / ".env")

    unique: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(path)
    return unique


def _read_telegram_config(
    source_root: Path | None, source_data: Path
) -> tuple[str | None, str | None, tuple[str, ...]]:
    values: dict[str, str] = {}
    for candidate in _telegram_candidates(source_root, source_data):
        env_values = read_env_file(candidate)
        for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_OWNER_CHAT_ID"):
            raw = (env_values.get(key) or "").strip()
            if key not in values and raw:
                values[key] = raw

    warnings: list[str] = []
    token: str | None = None
    chat_id: str | None = None

    raw_token = values.get("TELEGRAM_BOT_TOKEN")
    if raw_token:
        try:
            token = validate_telegram_token(raw_token)
        except ValueError:
            warnings.append(
                "La configuración de Telegram encontrada no es válida; "
                "se importarán solo los datos del inventario."
            )

    raw_chat = values.get("TELEGRAM_OWNER_CHAT_ID")
    if raw_chat:
        try:
            parsed_chat = validate_chat_id(raw_chat)
            chat_id = str(parsed_chat) if parsed_chat is not None else None
        except ValueError:
            warnings.append(
                "El chat id de Telegram no es válido; se omitirá esa línea."
            )

    if not token:
        chat_id = None
    return token, chat_id, tuple(warnings)


def _media_stats(source_data: Path) -> tuple[int, int]:
    image_count = 0
    total_bytes = 0
    for dirname in MEDIA_DIRS:
        directory = source_data / dirname
        if not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if not path.is_file():
                continue
            try:
                total_bytes += path.stat().st_size
            except OSError:
                continue
            if dirname == "images":
                image_count += 1
    return image_count, total_bytes


def inspect_source(folder: str | Path, data_dir: str | Path) -> ImportPlan:
    """Valida el origen y devuelve un resumen sin modificar nada."""
    source_root, source_data = _source_layout(folder)
    destination = Path(data_dir).expanduser().resolve()
    source_resolved = source_data.resolve()

    if (
        source_resolved == destination
        or source_resolved in destination.parents
        or destination in source_resolved.parents
    ):
        raise ImportDataError(
            "No puedes importar una carpeta que se solapa con los datos "
            "actuales de MiStock."
        )

    with tempfile.TemporaryDirectory(prefix="mistock-import-") as tmp:
        snapshot = Path(tmp) / "inventario.db"
        _snapshot_database(source_data / "inventario.db", snapshot)
        version, products, pending, sales = _inspect_database(snapshot)
        db_bytes = snapshot.stat().st_size

    token, chat_id, warnings = _read_telegram_config(source_root, source_data)
    image_count, media_bytes = _media_stats(source_data)

    return ImportPlan(
        source_root=source_root,
        source_data_dir=source_data,
        schema_version=version,
        product_count=products,
        pending_count=pending,
        sale_count=sales,
        image_count=image_count,
        has_telegram_config=bool(token),
        telegram_chat_id=chat_id,
        telegram_token=token,
        total_bytes=db_bytes + media_bytes,
        warnings=warnings,
    )


def _create_backup(destination: Path) -> Path:
    backups = destination / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = backups / f"import-{stamp}"
    suffix = 1
    while candidate.exists():
        candidate = backups / f"import-{stamp}-{suffix}"
        suffix += 1
    candidate.mkdir(parents=True)

    try:
        for name in (*DB_FILES, TELEGRAM_FILENAME):
            source = destination / name
            if source.is_file():
                shutil.copy2(source, candidate / name)
        for dirname in MEDIA_DIRS:
            source = destination / dirname
            if source.is_dir():
                shutil.copytree(source, candidate / dirname)
    except OSError as exc:
        shutil.rmtree(candidate, ignore_errors=True)
        raise ImportDataError(
            "No se pudo crear el respaldo de los datos actuales; "
            "no se modificó nada."
        ) from exc
    return candidate


def _restore_backup(backup: Path, destination: Path) -> None:
    for name in DB_FILES:
        (destination / name).unlink(missing_ok=True)
        source = backup / name
        if source.is_file():
            shutil.copy2(source, destination / name)

    telegram_target = destination / TELEGRAM_FILENAME
    telegram_backup = backup / TELEGRAM_FILENAME
    if telegram_backup.is_file():
        shutil.copy2(telegram_backup, telegram_target)
    else:
        telegram_target.unlink(missing_ok=True)

    for dirname in MEDIA_DIRS:
        target = destination / dirname
        if target.exists():
            shutil.rmtree(target)
        source = backup / dirname
        if source.is_dir():
            shutil.copytree(source, target)


def _swap_into_place(staging: Path, destination: Path, backup: Path) -> None:
    try:
        for name in DB_FILES:
            (destination / name).unlink(missing_ok=True)
        os.replace(staging / "inventario.db", destination / "inventario.db")

        staged_telegram = staging / TELEGRAM_FILENAME
        if staged_telegram.is_file():
            target_telegram = destination / TELEGRAM_FILENAME
            os.replace(staged_telegram, target_telegram)
            try:
                os.chmod(target_telegram, 0o600)
            except OSError:
                pass

        for dirname in MEDIA_DIRS:
            target = destination / dirname
            if target.exists():
                shutil.rmtree(target)
            os.replace(staging / dirname, target)
    except Exception as exc:
        LOGGER.exception("Fallo al reemplazar los datos durante la importación")
        try:
            _restore_backup(backup, destination)
        except Exception as restore_exc:  # noqa: BLE001
            LOGGER.exception("No se pudo restaurar el respaldo %s", backup)
            raise ImportDataError(
                "No se pudo completar la importación y tampoco restaurar "
                f"automáticamente. Tus datos anteriores están en: {backup}"
            ) from restore_exc
        raise ImportDataError(
            "No se pudo completar la importación; se restauraron los datos "
            f"anteriores. Detalle: {exc}"
        ) from exc


def import_inventory(folder: str | Path, data_dir: str | Path) -> ImportResult:
    """Importa el inventario de ``folder`` sobre ``data_dir`` con respaldo."""
    destination = Path(data_dir).expanduser().resolve()
    plan = inspect_source(folder, destination)
    destination.mkdir(parents=True, exist_ok=True)

    backup_dir = _create_backup(destination)
    staging = destination / f".import-staging-{uuid4().hex}"
    staging.mkdir(parents=True, exist_ok=False)

    try:
        staged_db = staging / "inventario.db"
        _snapshot_database(plan.source_data_dir / "inventario.db", staged_db)
        version, products, pending, sales = _inspect_database(staged_db)

        for dirname in MEDIA_DIRS:
            source = plan.source_data_dir / dirname
            target = staging / dirname
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                target.mkdir()

        telegram_imported = False
        if plan.telegram_token:
            lines = [f"TELEGRAM_BOT_TOKEN={plan.telegram_token}"]
            if plan.telegram_chat_id:
                lines.append(f"TELEGRAM_OWNER_CHAT_ID={plan.telegram_chat_id}")
            telegram_path = staging / TELEGRAM_FILENAME
            telegram_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            try:
                os.chmod(telegram_path, 0o600)
            except OSError:
                pass
            telegram_imported = True

        _swap_into_place(staging, destination, backup_dir)
    except ImportDataError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    except (OSError, shutil.Error) as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise ImportDataError(
            f"No se pudo copiar el inventario seleccionado; no se modificaron "
            f"los datos actuales. Detalle: {exc}"
        ) from exc
    else:
        shutil.rmtree(staging, ignore_errors=True)

    LOGGER.info(
        "Inventario importado desde %s: %s productos, respaldo en %s",
        plan.source_data_dir,
        products,
        backup_dir,
    )
    return ImportResult(
        source_data_dir=plan.source_data_dir,
        backup_dir=backup_dir,
        schema_version=version,
        product_count=products,
        pending_count=pending,
        sale_count=sales,
        image_count=plan.image_count,
        telegram_imported=telegram_imported,
        warnings=plan.warnings,
    )
