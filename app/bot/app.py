"""Construcción y ciclo de vida de la aplicación de Telegram."""

from __future__ import annotations

import asyncio
import logging

from telegram import Update
from telegram.ext import Application

from app.bot.handlers import OWNER_SETTING, BotServices, register_handlers
from app.config import Config
from app.core.errors import TelegramConfigError
from app.db.connection import Database
from app.db.repos.pending import PendingRepo
from app.db.repos.settings import SettingsRepo
from app.services.images import ImageService
from app.services.pending import PendingService

LOGGER = logging.getLogger(__name__)


def load_owner_chat_id(config: Config, db: Database) -> int | None:
    if config.telegram_owner_chat_id is not None:
        return config.telegram_owner_chat_id
    stored = SettingsRepo(db).get(OWNER_SETTING)
    if stored and stored.lstrip("-").isdigit():
        return int(stored)
    return None


def build_application(
    config: Config,
    db: Database,
    *,
    on_pending=None,
) -> Application:
    if not config.telegram_token:
        raise TelegramConfigError(
            "Falta TELEGRAM_BOT_TOKEN en data/telegram.env. "
            "Crea un bot con @BotFather y pega el token en «Telegram → "
            "Configurar bot…»."
        )

    images = ImageService(config.data_dir)
    services = BotServices(
        data_dir=config.data_dir,
        images=images,
        pending=PendingRepo(db),
        pending_service=PendingService(db, images),
        settings=SettingsRepo(db),
    )
    try:
        services.pending_service.cleanup_orphan_inbox()
    except Exception:  # noqa: BLE001 - la limpieza nunca impide arrancar
        LOGGER.warning("No se pudieron limpiar fotos huérfanas", exc_info=True)

    application = (
        Application.builder()
        .token(config.telegram_token)
        # Conexiones lentas o móviles necesitan más margen que los 5 s por
        # defecto, sobre todo al descargar fotos.
        .connect_timeout(20.0)
        .read_timeout(40.0)
        .write_timeout(40.0)
        .pool_timeout(10.0)
        .build()
    )
    application.bot_data["services"] = services
    application.bot_data["owner_chat_id"] = load_owner_chat_id(config, db)
    application.bot_data["on_pending"] = on_pending
    register_handlers(application)
    return application


async def run_application(
    application: Application,
    stop_event: asyncio.Event,
    *,
    on_ready=None,
) -> None:
    """Polling manual, apto para un hilo secundario (sin signal handlers)."""
    await application.initialize()
    await application.start()
    await application.updater.start_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=False,
        poll_interval=1.0,
    )
    LOGGER.info("Bot de Telegram escuchando.")
    if callable(on_ready):
        on_ready()
    try:
        await stop_event.wait()
    finally:
        LOGGER.info("Deteniendo bot de Telegram…")
        await application.updater.stop()
        await application.stop()
        await application.shutdown()
