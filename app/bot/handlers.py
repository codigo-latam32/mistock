"""Conversación de Telegram para capturar productos."""

from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import NetworkError, TelegramError, TimedOut
from telegram.warnings import PTBUserWarning
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from app.bot.capture import parse_caption
from app.core.errors import InventoryError, ValidationError
from app.core.money import format_usd, parse_usd
from app.db.repos.pending import PendingRepo
from app.db.repos.settings import SettingsRepo
from app.services.images import ImageService
from app.services.pending import PendingService

LOGGER = logging.getLogger(__name__)

# El flujo se guarda por chat, no por mensaje; el aviso de PTB no aplica.
warnings.filterwarnings(
    "ignore",
    category=PTBUserWarning,
    message=r"If 'per_message=False'.*",
)

PHOTO, NAME, PRICE, STOCK, CATEGORY, SKU, CONFIRM = range(7)
OWNER_SETTING = "telegram_owner_chat_id"


@dataclass(frozen=True, slots=True)
class BotServices:
    data_dir: Path
    images: ImageService
    pending: PendingRepo
    pending_service: PendingService
    settings: SettingsRepo


def register_handlers(application) -> None:
    application.add_handler(_build_conversation(), group=0)
    application.add_handler(CommandHandler("start", start), group=0)
    application.add_handler(CommandHandler("ayuda", help_command), group=0)
    application.add_handler(CommandHandler("help", help_command), group=0)
    application.add_handler(CommandHandler("id", show_id), group=0)
    application.add_handler(CommandHandler("pendientes", list_pending), group=0)
    application.add_handler(CommandHandler("cancelar", cancel_outside), group=0)
    # Los mensajes nuevos viven en el mismo grupo que la conversacion:
    # PTB detiene el grupo al primer handler que coincide, asi una foto o un
    # texto del flujo no recibe ademas la respuesta de quick_capture/unknown.
    application.add_handler(
        MessageHandler(filters.UpdateType.MESSAGE & filters.PHOTO, quick_capture),
        group=0,
    )
    application.add_handler(
        MessageHandler(
            filters.UpdateType.MESSAGE & filters.TEXT & ~filters.COMMAND, unknown
        ),
        group=0,
    )
    application.add_handler(
        MessageHandler(filters.UpdateType.EDITED, edited_notice), group=2
    )
    application.add_error_handler(on_error)


def _text_message(callback) -> MessageHandler:
    """Solo mensajes nuevos de texto; los editados se tratan aparte."""
    return MessageHandler(
        filters.UpdateType.MESSAGE & filters.TEXT & ~filters.COMMAND, callback
    )


def _build_conversation() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("nuevo", new_product)],
        states={
            PHOTO: [
                MessageHandler(filters.UpdateType.MESSAGE & filters.PHOTO, receive_photo),
                CommandHandler("saltar", skip_photo),
            ],
            NAME: [_text_message(receive_name)],
            PRICE: [_text_message(receive_price)],
            STOCK: [_text_message(receive_stock)],
            CATEGORY: [
                _text_message(receive_category),
                CommandHandler("saltar", skip_category),
            ],
            SKU: [
                _text_message(receive_sku),
                CommandHandler("saltar", skip_sku),
            ],
            CONFIRM: [CallbackQueryHandler(confirm, pattern=r"^tg:(save|cancel)$")],
        },
        fallbacks=[
            CommandHandler("cancelar", cancel),
            CommandHandler("cancel", cancel),
        ],
        allow_reentry=True,
    )


# ------------------------------------------------------------------ Ayuda
async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Registra el fallo y avisa al chat si la red falló al responder."""
    error = context.error
    LOGGER.error("Error en el bot: %s: %s", type(error).__name__, str(error))
    if not isinstance(update, Update) or update.effective_message is None:
        return
    if isinstance(error, (TimedOut, NetworkError)):
        text = "Hubo un problema de conexión con Telegram. Intenta de nuevo."
    else:
        text = "Ocurrió un error inesperado. Intenta de nuevo en un momento."
    try:
        await update.effective_message.reply_text(text)
    except TelegramError as exc:
        LOGGER.warning("No se pudo avisar del error al chat: %s", str(exc))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    services = _services(context)
    chat_id = update.effective_chat.id
    owner = _owner_id(context)
    _clear_capture(context, services)

    if owner is None:
        context.application.bot_data["owner_chat_id"] = chat_id
        services.settings.set(OWNER_SETTING, chat_id)
        LOGGER.info("Chat de Telegram %s vinculado como dueño del bot.", chat_id)
        await update.effective_message.reply_text(
            "Bot vinculado a este chat.\n\n"
            f"Tu chat_id es {chat_id}. Solo este chat podrá usarlo.\n\n"
            "Envíame /nuevo para capturar un producto, o manda una foto con "
            "el pie «Nombre | Precio | Stock»."
        )
        return

    if chat_id != owner:
        await update.effective_message.reply_text(
            "Este bot está reservado al dueño de la tienda."
        )
        return

    await update.effective_message.reply_text(
        "MiStock · bot de captura\n\n"
        "/nuevo — capturar un producto paso a paso\n"
        "Foto con pie — formato «Nombre | Precio | Stock»\n"
        "/pendientes — ver lo que falta aprobar en la PC\n"
        "/id — mostrar tu chat_id\n"
        "/ayuda — esta lista"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_owner(update, context):
        return
    await update.effective_message.reply_text(
        "Cómo capturar un producto:\n\n"
        "1. /nuevo y sigue las preguntas.\n"
        "2. O envía una foto con el pie:\n"
        "   Café 500g | 4,50 | 12 | Bebidas\n"
        "   (nombre | precio USD | stock | categoría opcional)\n\n"
        "El producto queda pendiente y lo apruebas desde la PC."
    )


async def show_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        f"chat_id: {update.effective_chat.id}\n"
        f"usuario: @{update.effective_user.username or 'sin usuario'}"
    )


async def list_pending(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_owner(update, context):
        return
    services = _services(context)
    items = services.pending.list("pending", limit=20)
    if not items:
        await update.effective_message.reply_text("No hay productos pendientes.")
        return

    lines = [f"Pendientes: {services.pending.count()}"]
    for index, item in enumerate(items, start=1):
        price = format_usd(item.price_usd_cents or 0)
        stock = item.stock or 0
        lines.append(f"{index}. {item.name or 'Sin nombre'} — {price} — {stock} und")
    lines.append("\nApruébalos desde la ventana «Pendientes» de la PC.")
    await update.effective_message.reply_text("\n".join(lines))


# ------------------------------------------------------------ Flujo guiado
async def new_product(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    _clear_capture(context, _services(context))
    context.user_data["flow"] = True
    await update.effective_message.reply_text(
        "Envíame una foto del producto o escribe /saltar si no tienes."
    )
    return PHOTO


async def receive_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    services = _services(context)
    old_relative = context.user_data.pop("image_path", None)
    _discard_inbox_image(services, old_relative)
    try:
        relative, unique_id, file_id = await _download_photo(update, services)
    except (TelegramError, OSError) as exc:
        LOGGER.warning("No se pudo descargar la foto: %s", exc)
        await update.effective_message.reply_text(
            "No pude descargar la foto. Intenta de nuevo o escribe /saltar."
        )
        return PHOTO

    context.user_data["image_path"] = relative
    context.user_data["file_unique_id"] = unique_id
    context.user_data["photo_file_id"] = file_id
    await update.effective_message.reply_text("¿Nombre del producto?")
    return NAME


async def skip_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    services = _services(context)
    relative = context.user_data.pop("image_path", None)
    context.user_data.pop("file_unique_id", None)
    context.user_data.pop("photo_file_id", None)
    _discard_inbox_image(services, relative)
    await update.effective_message.reply_text("¿Nombre del producto?")
    return NAME


async def receive_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    name = (update.effective_message.text or "").strip()
    if not name:
        await update.effective_message.reply_text("El nombre no puede estar vacío.")
        return NAME
    if len(name) > 120:
        await update.effective_message.reply_text("El nombre es demasiado largo (máx. 120).")
        return NAME
    context.user_data["name"] = name
    await update.effective_message.reply_text("¿Precio en USD? Ejemplo: 4,50")
    return PRICE


async def receive_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    text = (update.effective_message.text or "").strip()
    try:
        cents = parse_usd(text)
    except ValidationError as exc:
        await update.effective_message.reply_text(f"Precio no válido: {exc}\nPrueba otra vez.")
        return PRICE
    context.user_data["price_usd_cents"] = cents
    await update.effective_message.reply_text("¿Stock inicial? Escribe 0 si no tienes.")
    return STOCK


async def receive_stock(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    text = (update.effective_message.text or "").strip().lower().removesuffix("und").strip()
    try:
        stock = int(text)
    except ValueError:
        await update.effective_message.reply_text("El stock debe ser un número entero.")
        return STOCK
    if stock < 0:
        await update.effective_message.reply_text("El stock no puede ser negativo.")
        return STOCK
    context.user_data["stock"] = stock
    await update.effective_message.reply_text(
        "¿Categoría? Escríbela o /saltar para dejarla sin categoría."
    )
    return CATEGORY


async def receive_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    text = (update.effective_message.text or "").strip()
    context.user_data["category"] = None if text.casefold() in {"", "-", "sin"} else text
    await update.effective_message.reply_text(
        "¿SKU o código? Escríbelo o /saltar para dejarlo vacío."
    )
    return SKU


async def skip_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    context.user_data["category"] = None
    await update.effective_message.reply_text(
        "¿SKU o código? Escríbelo o /saltar para dejarlo vacío."
    )
    return SKU


async def receive_sku(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    text = (update.effective_message.text or "").strip()
    context.user_data["sku"] = None if text.casefold() in {"", "-", "sin"} else text
    return await _send_confirmation(update, context)


async def skip_sku(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_owner(update, context):
        return ConversationHandler.END
    context.user_data["sku"] = None
    return await _send_confirmation(update, context)


async def _send_confirmation(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    data = context.user_data
    lines = [
        "Confirma el producto:",
        f"Nombre: {data.get('name')}",
        f"Precio: {format_usd(int(data.get('price_usd_cents') or 0))}",
        f"Stock: {data.get('stock', 0)} und",
        f"Categoría: {data.get('category') or '—'}",
        f"SKU: {data.get('sku') or '—'}",
        f"Foto: {'sí' if data.get('image_path') else 'no'}",
    ]
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Guardar", callback_data="tg:save"),
                InlineKeyboardButton("Cancelar", callback_data="tg:cancel"),
            ]
        ]
    )
    await update.effective_message.reply_text("\n".join(lines), reply_markup=keyboard)
    return CONFIRM


async def confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    if not await _require_owner(update, context):
        return ConversationHandler.END

    services = _services(context)
    if query.data == "tg:cancel":
        image_path = context.user_data.get("image_path")
        context.user_data.clear()
        _discard_inbox_image(services, image_path)
        await query.edit_message_text("Captura cancelada.")
        return ConversationHandler.END

    data = context.user_data
    image_path = data.get("image_path")
    if not data.get("name") or data.get("price_usd_cents") is None:
        context.user_data.clear()
        _discard_inbox_image(services, image_path)
        await query.edit_message_text(
            "Esta captura ya fue guardada o cancelada."
        )
        return ConversationHandler.END
    try:
        pending = services.pending.create(
            chat_id=update.effective_chat.id,
            update_id=update.update_id,
            file_unique_id=data.get("file_unique_id"),
            from_user_id=update.effective_user.id if update.effective_user else None,
            username=update.effective_user.username if update.effective_user else None,
            caption_raw=" | ".join(
                str(data.get(key) or "")
                for key in ("name", "price_usd_cents", "stock", "category", "sku")
            ),
            name=data.get("name"),
            price_usd_cents=data.get("price_usd_cents"),
            stock=data.get("stock"),
            sku=data.get("sku"),
            category=data.get("category"),
            min_stock=0,
            local_image_path=image_path,
            photo_file_id=data.get("photo_file_id"),
        )
    except InventoryError as exc:
        context.user_data.clear()
        _discard_inbox_image(services, image_path)
        await query.edit_message_text(f"No se pudo guardar: {exc}")
        return ConversationHandler.END

    context.user_data.clear()
    if pending.local_image_path != image_path:
        _discard_inbox_image(services, image_path)
    _notify_pending(context)
    await query.edit_message_text(
        f"Guardado como pendiente #{pending.id}.\n"
        f"Pendientes en total: {services.pending.count()}.\n\n"
        "Apruébalo desde la PC, en la ventana «Pendientes»."
    )
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    _clear_capture(context, _services(context))
    await update.effective_message.reply_text("Captura cancelada.")
    return ConversationHandler.END


async def cancel_outside(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_owner(update, context):
        return
    _clear_capture(context, _services(context))
    await update.effective_message.reply_text("No hay ninguna captura en curso.")


# ------------------------------------------------------- Foto con pie de foto
async def quick_capture(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_owner(update, context):
        return
    if context.user_data.get("flow"):
        await update.effective_message.reply_text(
            "Tienes una captura en curso. Termínala con los botones o usa /cancelar."
        )
        return
    caption = update.effective_message.caption or ""
    try:
        captured = parse_caption(caption)
    except ValidationError as exc:
        await update.effective_message.reply_text(
            f"{exc}\n\nUsa el formato «Nombre | Precio | Stock» o /nuevo."
        )
        return

    services = _services(context)
    try:
        relative, unique_id, file_id = await _download_photo(update, services)
    except (TelegramError, OSError) as exc:
        LOGGER.warning("No se pudo descargar la foto: %s", exc)
        await update.effective_message.reply_text("No pude descargar la foto. Intenta de nuevo.")
        return

    try:
        pending = services.pending.create(
            chat_id=update.effective_chat.id,
            update_id=update.update_id,
            file_unique_id=unique_id,
            from_user_id=update.effective_user.id if update.effective_user else None,
            username=update.effective_user.username if update.effective_user else None,
            caption_raw=caption,
            name=captured.name,
            price_usd_cents=captured.price_usd_cents,
            stock=captured.stock,
            sku=captured.sku,
            category=captured.category,
            description=captured.description,
            min_stock=0,
            local_image_path=relative,
            photo_file_id=file_id,
        )
    except InventoryError as exc:
        _discard_inbox_image(services, relative)
        await update.effective_message.reply_text(f"No se pudo guardar: {exc}")
        return

    if pending.local_image_path != relative:
        _discard_inbox_image(services, relative)
    _notify_pending(context)
    await update.effective_message.reply_text(
        f"Guardado como pendiente #{pending.id}: {captured.name}.\n"
        f"Pendientes en total: {services.pending.count()}.\n\n"
        "Apruébalo desde la PC."
    )


async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_owner(update, context):
        return
    if context.user_data.get("flow"):
        await update.effective_message.reply_text(
            "Tienes una captura en curso. Sigue las preguntas o usa /cancelar."
        )
        return
    await update.effective_message.reply_text(
        "No entendí ese mensaje. Usa /nuevo, envía una foto con pie de foto "
        "o /ayuda."
    )


async def edited_notice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """No reprocesamos ediciones: evita duplicados y estados inconsistentes."""
    if not await _require_owner(update, context):
        return
    await update.effective_message.reply_text(
        "No proceso mensajes editados. Envía el dato de nuevo o usa /cancelar."
    )


# ------------------------------------------------------------------ Utils
def _services(context: ContextTypes.DEFAULT_TYPE) -> BotServices:
    return context.application.bot_data["services"]


def _owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    value = context.application.bot_data.get("owner_chat_id")
    return int(value) if value is not None else None


async def _require_owner(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    owner = _owner_id(context)
    chat_id = update.effective_chat.id
    if owner is None:
        message = update.effective_message
        if message is not None:
            await message.reply_text(
                "Envía /start para vincular este chat como dueño del bot."
            )
        return False
    if chat_id != owner:
        denied = context.application.bot_data.setdefault("denied_chats", set())
        if chat_id not in denied:
            denied.add(chat_id)
            LOGGER.warning("Mensaje ignorado del chat no autorizado %s", chat_id)
            message = update.effective_message
            if message is not None:
                await message.reply_text(
                    "Este bot está reservado al dueño de la tienda."
                )
        return False
    return True


async def _download_photo(
    update: Update, services: BotServices
) -> tuple[str, str, str]:
    photo = update.effective_message.photo[-1]
    telegram_file = await photo.get_file()
    # La misma foto puede reenviarse en otra captura (distinto update_id):
    # el nombre incluye el update_id para no sobrescribir el archivo previo.
    update_id = getattr(update, "update_id", None)
    prefix = str(update_id) if update_id is not None else uuid4().hex[:12]
    filename = f"telegram_{prefix}_{photo.file_unique_id}.jpg"
    target = services.data_dir / "inbox" / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        await telegram_file.download_to_drive(custom_path=str(target))
    except Exception:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    relative = target.relative_to(services.data_dir).as_posix()
    return relative, photo.file_unique_id, photo.file_id


def _discard_inbox_image(services: BotServices, relative: str | None) -> None:
    """Borra una foto descargada que nunca llego a un pendiente."""
    if not relative:
        return
    path = services.images.resolve(relative)
    if path is None:
        return
    inbox = (services.data_dir / "inbox").resolve()
    try:
        path.resolve().relative_to(inbox)
    except (OSError, ValueError):
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        LOGGER.warning("No se pudo borrar la foto descartada: %s", path)


def _clear_capture(context: ContextTypes.DEFAULT_TYPE, services: BotServices) -> None:
    relative = context.user_data.get("image_path")
    context.user_data.clear()
    _discard_inbox_image(services, relative)


def _notify_pending(context: ContextTypes.DEFAULT_TYPE) -> None:
    callback = context.application.bot_data.get("on_pending")
    if callable(callback):
        try:
            callback()
        except Exception:  # noqa: BLE001 - la UI nunca debe romper el bot
            LOGGER.exception("Error avisando a la interfaz sobre un pendiente")
