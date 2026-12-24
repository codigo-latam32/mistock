from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from telegram.ext import (
    CommandHandler,
    ConversationHandler,
    MessageHandler,
)

from app.bot import handlers
from app.bot.app import build_application
from app.bot.handlers import (
    CATEGORY,
    CONFIRM,
    NAME,
    PHOTO,
    SKU,
    BotServices,
    cancel,
    confirm,
    new_product,
    quick_capture,
    receive_photo,
    skip_category,
    skip_sku,
    skip_photo,
    start,
)
from app.config import Config
from app.core.errors import InventoryError
from app.db.repos.pending import PendingRepo
from app.db.repos.settings import SettingsRepo
from app.services.images import ImageService
from app.services.pending import PendingService

_TOKEN = "123456789:" + "A" * 30


class _FakeMessage:
    def __init__(self, *, text=None, caption=None, photo=None) -> None:
        self.text = text
        self.caption = caption
        self.photo = photo or []
        self.replies: list[str] = []
        self.reply_kwargs: list[dict] = []

    async def reply_text(self, text: str, **kwargs) -> None:
        self.replies.append(text)
        self.reply_kwargs.append(kwargs)


class _FakeChat:
    def __init__(self, chat_id: int) -> None:
        self.id = chat_id


class _FakeFile:
    def __init__(self, data: bytes = b"foto", *, fail: bool = False) -> None:
        self.data = data
        self.fail = fail

    async def download_to_drive(self, custom_path: str) -> None:
        target = Path(custom_path)
        if self.fail:
            target.write_bytes(b"parcial")
            raise OSError("fallo de red")
        target.write_bytes(self.data)


class _FakePhoto:
    def __init__(self, unique_id: str, file_id: str, file: _FakeFile) -> None:
        self.file_unique_id = unique_id
        self.file_id = file_id
        self._file = file

    async def get_file(self):
        return self._file


class _FakeCallbackQuery:
    def __init__(self, data: str) -> None:
        self.data = data
        self.answered = False
        self.edited: list[str] = []

    async def answer(self) -> None:
        self.answered = True

    async def edit_message_text(self, text: str) -> None:
        self.edited.append(text)


def _make_update(
    *,
    chat_id: int = 42,
    update_id: int = 500,
    text: str | None = None,
    caption: str | None = None,
    photo: _FakePhoto | None = None,
    callback_query: _FakeCallbackQuery | None = None,
):
    message = _FakeMessage(
        text=text,
        caption=caption,
        photo=[photo] if photo is not None else None,
    )
    return SimpleNamespace(
        update_id=update_id,
        effective_chat=_FakeChat(chat_id),
        effective_user=SimpleNamespace(id=7, username="duena"),
        effective_message=message,
        callback_query=callback_query,
    )


def _services(db, tmp_path: Path) -> BotServices:
    data_dir = tmp_path / "data"
    (data_dir / "inbox").mkdir(parents=True, exist_ok=True)
    images = ImageService(data_dir)
    return BotServices(
        data_dir=data_dir,
        images=images,
        pending=PendingRepo(db),
        pending_service=PendingService(db, images),
        settings=SettingsRepo(db),
    )


def _context(services: BotServices, *, owner: int | None = 42, user_data=None):
    return SimpleNamespace(
        user_data={} if user_data is None else user_data,
        application=SimpleNamespace(
            bot_data={"owner_chat_id": owner, "services": services}
        ),
    )


def _inbox_file(services: BotServices, name: str = "captura.jpg") -> str:
    target = services.data_dir / "inbox" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"foto")
    return f"inbox/{name}"


def test_handlers_use_group_zero_and_saltar_in_category_and_sku(db, tmp_path):
    config = Config(
        data_dir=tmp_path / "data",
        db_path=db.db_path,
        telegram_token=_TOKEN,
        telegram_owner_chat_id=None,
    )
    config.ensure_dirs()

    application = build_application(config, db)

    assert 1 not in application.handlers
    assert set(application.handlers) == {0, 2}
    group_zero = application.handlers[0]
    conversation = next(
        handler
        for handler in group_zero
        if isinstance(handler, ConversationHandler)
    )
    photo_handlers = [
        handler
        for handler in group_zero
        if isinstance(handler, MessageHandler)
        and getattr(handler, "callback", None) is quick_capture
    ]
    assert len(photo_handlers) == 1

    saltar_callbacks = {}
    for state, state_handlers in conversation.states.items():
        for handler in state_handlers:
            if isinstance(handler, CommandHandler) and "saltar" in handler.commands:
                saltar_callbacks[state] = handler.callback
    assert saltar_callbacks == {
        PHOTO: handlers.skip_photo,
        CATEGORY: handlers.skip_category,
        SKU: handlers.skip_sku,
    }


def test_skip_category_goes_to_sku_without_category(db, tmp_path):
    services = _services(db, tmp_path)
    update = _make_update(text="/saltar")
    context = _context(services, user_data={"category": "Bebidas"})

    state = asyncio.run(skip_category(update, context))

    assert state == SKU
    assert context.user_data["category"] is None
    assert "SKU" in update.effective_message.replies[-1]


def test_skip_sku_goes_to_confirmation_without_sku(db, tmp_path):
    services = _services(db, tmp_path)
    update = _make_update(text="/saltar")
    context = _context(
        services,
        user_data={
            "name": "Café",
            "price_usd_cents": 450,
            "stock": 3,
            "category": "Bebidas",
        },
    )

    state = asyncio.run(skip_sku(update, context))

    assert state == CONFIRM
    assert context.user_data["sku"] is None
    reply = update.effective_message.replies[-1]
    assert "Confirma el producto" in reply
    assert "SKU: —" in reply
    assert update.effective_message.reply_kwargs[-1]["reply_markup"] is not None


def test_cancel_start_and_new_clear_downloaded_inbox_photo(db, tmp_path):
    services = _services(db, tmp_path)

    relative = _inbox_file(services, "a.jpg")
    update = _make_update()
    context = _context(services, user_data={"flow": True, "image_path": relative})
    assert asyncio.run(cancel(update, context)) == ConversationHandler.END
    assert not (services.data_dir / relative).exists()
    assert context.user_data == {}
    assert update.effective_message.replies[-1] == "Captura cancelada."

    relative = _inbox_file(services, "b.jpg")
    update = _make_update()
    context = _context(services, user_data={"flow": True, "image_path": relative})
    asyncio.run(start(update, context))
    assert not (services.data_dir / relative).exists()
    assert context.user_data == {}

    relative = _inbox_file(services, "c.jpg")
    update = _make_update()
    context = _context(services, user_data={"image_path": relative})
    assert asyncio.run(new_product(update, context)) == PHOTO
    assert not (services.data_dir / relative).exists()
    assert context.user_data == {"flow": True}


def test_skip_photo_and_replacing_photo_delete_previous_inbox_file(db, tmp_path):
    services = _services(db, tmp_path)

    old = _inbox_file(services, "vieja.jpg")
    update = _make_update()
    context = _context(services, user_data={"flow": True, "image_path": old})
    assert asyncio.run(skip_photo(update, context)) == NAME
    assert not (services.data_dir / old).exists()
    assert "image_path" not in context.user_data

    old = _inbox_file(services, "anterior.jpg")
    photo = _FakePhoto("UNIQ", "file-id", _FakeFile())
    update = _make_update(update_id=777, photo=photo)
    context = _context(services, user_data={"flow": True, "image_path": old})
    assert asyncio.run(receive_photo(update, context)) == NAME

    new_relative = context.user_data["image_path"]
    assert new_relative == "inbox/telegram_777_UNIQ.jpg"
    assert (services.data_dir / new_relative).exists()
    assert not (services.data_dir / old).exists()
    assert context.user_data["file_unique_id"] == "UNIQ"
    assert context.user_data["photo_file_id"] == "file-id"


def test_download_photo_uses_update_id_and_cleans_partial_failure(db, tmp_path):
    services = _services(db, tmp_path)
    photo = _FakePhoto("UNIQ", "file-id", _FakeFile(b"contenido"))

    first = _make_update(update_id=1, photo=photo)
    second = _make_update(update_id=2, photo=photo)
    rel1, unique_id, file_id = asyncio.run(
        handlers._download_photo(first, services)
    )
    rel2, _, _ = asyncio.run(handlers._download_photo(second, services))

    assert rel1 == "inbox/telegram_1_UNIQ.jpg"
    assert rel2 == "inbox/telegram_2_UNIQ.jpg"
    assert unique_id == "UNIQ"
    assert file_id == "file-id"
    assert (services.data_dir / rel1).read_bytes() == b"contenido"
    assert (services.data_dir / rel2).exists()

    failing_photo = _FakePhoto("UNIQ", "file-id", _FakeFile(fail=True))
    failing = _make_update(update_id=3, photo=failing_photo)
    with pytest.raises(OSError):
        asyncio.run(handlers._download_photo(failing, services))

    remaining = sorted(
        path.name for path in (services.data_dir / "inbox").iterdir()
    )
    assert remaining == ["telegram_1_UNIQ.jpg", "telegram_2_UNIQ.jpg"]


def test_quick_capture_deletes_downloaded_photo_when_saving_fails(
    db, tmp_path, monkeypatch
):
    services = _services(db, tmp_path)
    photo = _FakePhoto("FALLA", "file-id", _FakeFile())
    update = _make_update(
        update_id=900, caption="Café | 4,50 | 3", photo=photo
    )
    context = _context(services)

    def broken_create(self, **kwargs):
        raise InventoryError("duplicado simulado")

    monkeypatch.setattr(PendingRepo, "create", broken_create)

    asyncio.run(quick_capture(update, context))

    assert "No se pudo guardar" in update.effective_message.replies[-1]
    assert list((services.data_dir / "inbox").iterdir()) == []


def test_confirm_cancel_deletes_inbox_photo(db, tmp_path):
    services = _services(db, tmp_path)
    relative = _inbox_file(services, "cancelar.jpg")
    query = _FakeCallbackQuery("tg:cancel")
    update = _make_update(update_id=10, callback_query=query)
    context = _context(
        services,
        user_data={
            "flow": True,
            "image_path": relative,
            "name": "Café",
            "price_usd_cents": 450,
        },
    )

    state = asyncio.run(confirm(update, context))

    assert state == ConversationHandler.END
    assert query.answered is True
    assert query.edited == ["Captura cancelada."]
    assert not (services.data_dir / relative).exists()
    assert context.user_data == {}


def test_discard_inbox_image_only_touches_inbox_files(db, tmp_path):
    services = _services(db, tmp_path)
    images_dir = services.data_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    keep = images_dir / "keep.jpg"
    keep.write_bytes(b"x")
    delete = services.data_dir / "inbox" / "borrar.jpg"
    delete.write_bytes(b"x")

    handlers._discard_inbox_image(services, "images/keep.jpg")
    handlers._discard_inbox_image(services, "inbox/borrar.jpg")

    assert keep.exists()
    assert not delete.exists()
