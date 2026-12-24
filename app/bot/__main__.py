"""Ejecuta el bot de Telegram en primer plano (sin la ventana).

Uso:
    python -m app.bot

Útil para probar el bot o dejarlo escuchando mientras la PC está encendida.
No lo ejecutes a la vez que la aplicación de escritorio: ambos harían
polling con el mismo token y Telegram rechazaría uno de los dos.
"""

from __future__ import annotations

import logging
import sys

from telegram import Update

from app.bot.app import build_application, load_owner_chat_id
from app.config import load_config
from app.core.errors import TelegramConfigError
from app.core.logsafe import install_secret_filter
from app.db.connection import Database
from app.db.migrations import apply_migrations

LOGGER = logging.getLogger("inventario.bot")


def main() -> int:
    config = load_config()
    config.ensure_dirs()
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(config.data_dir / "logs" / "bot.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    install_secret_filter()

    db = Database(config.db_path)
    apply_migrations(db)
    try:
        application = build_application(config, db)
    except TelegramConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print(
            "Configura el token con «python -m app.cli telegram-setup» o desde\n"
            "«Telegram → Configurar bot…» en la app.\n"
            "Luego envía /start al bot desde tu cuenta para vincular el chat.",
            file=sys.stderr,
        )
        db.close()
        return 1

    owner = load_owner_chat_id(config, db)
    if owner is None:
        print(
            "Bot sin chat vinculado. Envía /start desde tu cuenta de Telegram "
            "para vincularlo (solo el primer chat queda como dueño)."
        )
    else:
        print(f"Bot vinculado al chat {owner}. Ctrl+C para detener.")

    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        LOGGER.info("Bot detenido por el usuario.")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
