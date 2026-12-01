"""Configuracion de la aplicacion.

Prioridad: variables de entorno > archivo .env > valores por defecto.
El token del bot nunca se guarda en la base de datos ni en el codigo.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

TOKEN_PATTERN = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}")


def _is_writable(directory: Path) -> bool:
    """Comprueba de verdad si se puede escribir en una carpeta.

    ``os.access`` no es fiable en Windows, así que se intenta crear un
    archivo temporal y se borra de inmediato.
    """
    probe = directory / ".mistock-escritura"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe.write_text("", encoding="utf-8")
    except OSError:
        return False
    finally:
        try:
            probe.unlink()
        except OSError:
            pass
    return True


def _user_data_dir() -> Path:
    """Carpeta de respaldo para instalaciones en rutas no escribibles.

    Sirve para el caso de copiar MiStock en ``C:\\Program Files`` o en una
    unidad de solo lectura: los datos pasan a la carpeta del usuario.
    """
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / "MiStock"
    else:
        base = os.environ.get("XDG_DATA_HOME")
        if base:
            return Path(base) / "mistock"
    return Path.home() / ".mistock"


def resolve_project_root(
    executable: str | Path | None = None,
    frozen: bool | None = None,
) -> Path:
    """Carpeta que contiene ``data/`` y ``.env``.

    - En desarrollo: la raíz del proyecto.
    - Congelado: la carpeta del ejecutable (modelo portable).
    - Si esa carpeta no se puede escribir: una carpeta del usuario.
    """
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if not frozen:
        return Path(__file__).resolve().parent.parent

    base = Path(executable or sys.executable).resolve().parent
    if _is_writable(base):
        return base
    fallback = _user_data_dir()
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


PROJECT_ROOT = resolve_project_root()


def _load_dotenv(env_file: Path | None = None) -> None:
    path = env_file or (PROJECT_ROOT / ".env")
    if not path.exists():
        return
    try:
        from dotenv import load_dotenv
    except ImportError:  # la app funciona sin python-dotenv
        return
    load_dotenv(path, override=False)


@dataclass(frozen=True, slots=True)
class Config:
    data_dir: Path
    db_path: Path
    telegram_token: str | None
    telegram_owner_chat_id: int | None
    log_level: str = "INFO"
    bcv_auto_refresh: bool = True
    bcv_refresh_hours: float = 6.0

    def ensure_dirs(self) -> None:
        """Crea data/ y sus subcarpetas si no existen."""
        for subdir in ("", "images", "thumbs", "inbox", "logs", "backups"):
            (self.data_dir / subdir).mkdir(parents=True, exist_ok=True)


def load_config(env_file: Path | None = None) -> Config:
    _load_dotenv(env_file)

    data_dir = Path(
        os.environ.get("APP_DATA_DIR") or (PROJECT_ROOT / "data")
    ).expanduser()
    db_path = Path(
        os.environ.get("APP_DB_PATH") or (data_dir / "inventario.db")
    ).expanduser()

    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip() or None
    raw_chat_id = (os.environ.get("TELEGRAM_OWNER_CHAT_ID") or "").strip()
    chat_id = int(raw_chat_id) if raw_chat_id.lstrip("-").isdigit() else None

    log_level = (os.environ.get("LOG_LEVEL") or "INFO").strip().upper()

    auto_refresh_raw = (os.environ.get("BCV_AUTO_REFRESH") or "1").strip().lower()
    auto_refresh = auto_refresh_raw not in {"0", "false", "no", "off"}

    try:
        refresh_hours = float((os.environ.get("BCV_REFRESH_HOURS") or "6").strip())
    except ValueError:
        refresh_hours = 6.0
    if refresh_hours <= 0:
        refresh_hours = 6.0

    return Config(
        data_dir=data_dir,
        db_path=db_path,
        telegram_token=token,
        telegram_owner_chat_id=chat_id,
        log_level=log_level,
        bcv_auto_refresh=auto_refresh,
        bcv_refresh_hours=refresh_hours,
    )


def validate_telegram_token(token: str) -> str:
    """Devuelve el token limpio o lanza ``ValueError`` si no es válido."""
    value = (token or "").strip()
    if not TOKEN_PATTERN.fullmatch(value):
        raise ValueError(
            "El token no tiene el formato esperado. Copia el de @BotFather "
            "completo, por ejemplo: 123456789:AAH..."
        )
    return value


def validate_chat_id(raw: str | int | None) -> int | None:
    """Convierte el chat id opcional; vacío significa «vincular con /start»."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if not text.lstrip("-").isdigit():
        raise ValueError("El chat id debe ser un número (puede empezar por -).")
    return int(text)


def save_telegram_settings(
    token: str,
    owner_chat_id: str | int | None = None,
    env_file: Path | None = None,
    *,
    clear_owner_if_empty: bool = False,
) -> Path:
    """Guarda token y chat id en ``.env`` conservando el resto de líneas.

    Con ``clear_owner_if_empty=True`` un chat id vacío elimina la línea
    existente (útil para desvincular el dueño). El archivo se crea con
    permisos 600 cuando el sistema lo permite.
    """
    token = validate_telegram_token(token)
    chat_id = validate_chat_id(owner_chat_id)

    path = Path(env_file) if env_file is not None else (PROJECT_ROOT / ".env")
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    values = {"TELEGRAM_BOT_TOKEN": token}
    if chat_id is not None:
        values["TELEGRAM_OWNER_CHAT_ID"] = str(chat_id)
    elif clear_owner_if_empty:
        lines = [
            line
            for line in lines
            if not line.strip().startswith("TELEGRAM_OWNER_CHAT_ID=")
        ]

    for key, value in values.items():
        for index, line in enumerate(lines):
            if line.strip().startswith(f"{key}="):
                lines[index] = f"{key}={value}"
                break
        else:
            lines.append(f"{key}={value}")

    content = "\n".join(lines).rstrip() + "\n"
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    os.replace(temporary, path)
    return path

