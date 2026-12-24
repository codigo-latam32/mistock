"""Configuracion de la aplicacion.

Prioridad para Telegram:
    variables de entorno > data/telegram.env > archivo .env legado.

El token del bot nunca se guarda en la base de datos ni en el codigo.
Las instalaciones antiguas que tenian el token en ``.env`` lo migran
automaticamente a ``data/telegram.env`` la primera vez que se carga la
configuracion.
"""

from __future__ import annotations

import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

TOKEN_PATTERN = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}")
TELEGRAM_KEYS = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_OWNER_CHAT_ID")
TELEGRAM_FILENAME = "telegram.env"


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


def _simple_dotenv(path: Path) -> dict[str, str]:
    """Lector minimo de respaldo si python-dotenv no esta instalado."""
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return values
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, raw = stripped.partition("=")
        value = raw.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def read_env_file(path: Path) -> dict[str, str]:
    """Lee un archivo .env sin modificar ``os.environ``."""
    if not path.is_file():
        return {}
    try:
        from dotenv import dotenv_values

        raw_values = dotenv_values(path)
    except ImportError:
        return _simple_dotenv(path)
    except (OSError, UnicodeDecodeError):
        return {}
    return {
        str(key): ("" if value is None else str(value))
        for key, value in raw_values.items()
        if key is not None
    }


_read_env_file = read_env_file


def _atomic_write(path: Path, content: str, *, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    try:
        os.chmod(temporary, mode)
    except OSError:
        pass
    os.replace(temporary, path)
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _key_line_pattern(keys: tuple[str, ...]) -> re.Pattern[str]:
    names = "|".join(re.escape(key) for key in keys)
    return re.compile(rf"^\s*(?:{names})\s*=")


def _strip_env_keys(path: Path, keys: tuple[str, ...]) -> None:
    """Quita las claves indicadas de un .env conservando el resto."""
    if not path.is_file():
        return
    try:
        original = path.read_text(encoding="utf-8")
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return
    pattern = _key_line_pattern(keys)
    kept = [line for line in original.splitlines() if not pattern.match(line)]
    if not any(line.strip() for line in kept):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return
    try:
        _atomic_write(path, "\n".join(kept).rstrip() + "\n", mode=mode)
    except OSError:
        pass


def _write_telegram_env(
    path: Path, token: str | None, chat_id: str | int | None
) -> None:
    lines: list[str] = []
    if token and str(token).strip():
        lines.append(f"TELEGRAM_BOT_TOKEN={str(token).strip()}")
    if chat_id is not None and str(chat_id).strip():
        lines.append(f"TELEGRAM_OWNER_CHAT_ID={str(chat_id).strip()}")
    if not lines:
        return
    _atomic_write(path, "\n".join(lines) + "\n", mode=0o600)


def _migrate_legacy_telegram(
    legacy_path: Path,
    telegram_path: Path,
    legacy_values: dict[str, str],
) -> bool:
    """Mueve token y chat del .env antiguo a data/telegram.env.

    Si data/telegram.env ya existe, solo se quitan del .env legado las
    claves que ya estan alli (para no dejar una copia vieja del token) y
    se conserva el resto de variables y las claves que falten.
    """
    token = (legacy_values.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (legacy_values.get("TELEGRAM_OWNER_CHAT_ID") or "").strip()
    if not token and not chat_id:
        return False

    if telegram_path.exists():
        existing = read_env_file(telegram_path)
        duplicated = tuple(
            key
            for key in TELEGRAM_KEYS
            if (existing.get(key) or "").strip()
        )
        if duplicated:
            _strip_env_keys(legacy_path, duplicated)
        return False

    try:
        _write_telegram_env(telegram_path, token or None, chat_id or None)
    except OSError:
        return False
    _strip_env_keys(legacy_path, TELEGRAM_KEYS)
    return True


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


def _first_value(key: str, *sources: dict[str, str]) -> str | None:
    for source in sources:
        raw = source.get(key)
        if raw is not None and str(raw).strip():
            return str(raw).strip()
    return None


def _default_data_dir() -> Path:
    raw = (os.environ.get("APP_DATA_DIR") or "").strip()
    return Path(raw).expanduser() if raw else (PROJECT_ROOT / "data")


def load_config(env_file: Path | None = None) -> Config:
    legacy_path = (
        Path(env_file).expanduser()
        if env_file is not None
        else (PROJECT_ROOT / ".env")
    )
    legacy = read_env_file(legacy_path)
    environ = {key: value for key, value in os.environ.items() if value is not None}

    raw_data_dir = _first_value("APP_DATA_DIR", environ, legacy)
    data_dir = Path(raw_data_dir).expanduser() if raw_data_dir else (PROJECT_ROOT / "data")
    telegram_path = data_dir / TELEGRAM_FILENAME

    # Solo migramos el .env real de la instalacion; un env_file explicito se
    # usa tal cual (util para pruebas y configuraciones externas). Si
    # telegram.env ya existe, la funcion solo quita del .env las claves
    # duplicadas para no dejar una copia vieja del token.
    if env_file is None:
        _migrate_legacy_telegram(legacy_path, telegram_path, legacy)

    telegram_values = read_env_file(telegram_path)

    raw_db_path = _first_value("APP_DB_PATH", environ, legacy)
    db_path = (
        Path(raw_db_path).expanduser() if raw_db_path else (data_dir / "inventario.db")
    )

    token = _first_value("TELEGRAM_BOT_TOKEN", environ, telegram_values, legacy)
    raw_chat_id = _first_value(
        "TELEGRAM_OWNER_CHAT_ID", environ, telegram_values, legacy
    )
    chat_id = (
        int(raw_chat_id)
        if raw_chat_id and raw_chat_id.lstrip("-").isdigit()
        else None
    )

    log_level = (_first_value("LOG_LEVEL", environ, legacy) or "INFO").upper()

    auto_refresh_raw = (
        _first_value("BCV_AUTO_REFRESH", environ, legacy) or "1"
    ).lower()
    auto_refresh = auto_refresh_raw not in {"0", "false", "no", "off"}

    try:
        refresh_hours = float(
            _first_value("BCV_REFRESH_HOURS", environ, legacy) or "6"
        )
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
    data_dir: Path | None = None,
) -> Path:
    """Guarda token y chat id en ``data/telegram.env``.

    Con ``clear_owner_if_empty=True`` un chat id vacío elimina la línea
    existente (útil para desvincular el dueño). El archivo se crea con
    permisos 600 cuando el sistema lo permite.

    ``env_file`` permite indicar otra ruta (pruebas o configuraciones
    externas); si se omite, se usa ``data_dir/telegram.env``.
    """
    token = validate_telegram_token(token)
    chat_id = validate_chat_id(owner_chat_id)

    if env_file is not None:
        path = Path(env_file)
    else:
        base = Path(data_dir).expanduser() if data_dir is not None else _default_data_dir()
        path = base / TELEGRAM_FILENAME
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
    _atomic_write(path, content, mode=0o600)

    # Si acabamos de guardar en data/telegram.env, no dejamos una copia
    # antigua del token en el .env de la raiz.
    if env_file is None:
        legacy_path = PROJECT_ROOT / ".env"
        try:
            if legacy_path.resolve() != path.resolve():
                _strip_env_keys(legacy_path, TELEGRAM_KEYS)
        except OSError:
            pass
    return path
