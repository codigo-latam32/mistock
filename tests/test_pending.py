from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.bot.capture import parse_caption
from app.core.errors import DuplicateSKU, ValidationError
from app.db.repos.categories import CategoryRepo
from app.db.repos.pending import PendingRepo
from app.db.repos.products import ProductRepo
from app.services.images import ImageService
from app.services.pending import PendingService


def _make_image(tmp_path: Path, name: str = "foto.jpg") -> tuple[ImageService, str]:
    data_dir = tmp_path / "data"
    inbox = data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (80, 80), (200, 30, 30)).save(inbox / name, "JPEG")
    return ImageService(data_dir), f"inbox/{name}"


def test_pending_repo_stores_and_deduplicates(db):
    repo = PendingRepo(db)
    first = repo.create(
        chat_id=123,
        update_id=9001,
        name="Café",
        price_usd_cents=450,
        stock=5,
        category="Bebidas",
        sku="CAF-1",
    )
    duplicate = repo.create(
        chat_id=123,
        update_id=9001,
        name="Otro nombre",
        price_usd_cents=999,
    )

    assert duplicate.id == first.id
    assert repo.count() == 1
    assert repo.get(first.id).category == "Bebidas"
    assert repo.get(first.id).sku == "CAF-1"


def test_pending_repo_allows_same_photo_in_different_updates(db):
    repo = PendingRepo(db)

    first = repo.create(
        chat_id=123,
        update_id=100,
        file_unique_id="foto-repetida",
        name="Café | 4,50 | 1",
        price_usd_cents=450,
        stock=1,
        local_image_path="inbox/telegram_100_foto-repetida.jpg",
    )
    second = repo.create(
        chat_id=123,
        update_id=101,
        file_unique_id="foto-repetida",
        name="Café | 5,00 | 2",
        price_usd_cents=500,
        stock=2,
        local_image_path="inbox/telegram_101_foto-repetida.jpg",
    )

    assert second.id != first.id
    assert repo.count() == 2
    assert repo.get(first.id).local_image_path != repo.get(second.id).local_image_path


def test_pending_repo_lists_newest_first(db):
    repo = PendingRepo(db)
    first = repo.create(chat_id=1, name="Primero", price_usd_cents=100)
    second = repo.create(chat_id=1, name="Segundo", price_usd_cents=200)

    items = repo.list()
    assert [item.id for item in items] == [second.id, first.id]


def test_approve_creates_product_and_imports_image(db, tmp_path):
    images, relative = _make_image(tmp_path)
    service = PendingService(db, images)
    pending = service.pending.create(
        chat_id=1,
        update_id=1,
        name="Café Molido",
        price_usd_cents=450,
        stock=7,
        category="Bebidas",
        sku="CAF-001",
        min_stock=2,
        local_image_path=relative,
    )

    product = service.approve(pending.id)

    assert product.name == "Café Molido"
    assert product.price_usd_cents == 450
    assert product.stock == 7
    assert product.min_stock == 2
    assert product.source == "telegram"
    assert product.sku == "CAF-001"
    assert product.image_path is not None
    assert product.thumb_path is not None
    assert images.resolve(product.image_path).is_file()
    assert images.resolve(product.thumb_path).is_file()

    category = CategoryRepo(db).get_by_name("Bebidas")
    assert category is not None
    assert product.category_id == category.id

    reviewed = service.pending.get(pending.id)
    assert reviewed.status == "approved"
    assert reviewed.product_id == product.id
    assert reviewed.reviewed_at is not None
    assert not (images.data_dir / relative).exists()


def test_approve_without_image_still_works(db, tmp_path):
    images = ImageService(tmp_path / "data")
    service = PendingService(db, images)
    pending = service.pending.create(
        chat_id=1,
        name="Arroz",
        price_usd_cents=110,
        stock=0,
    )

    product = service.approve(pending.id)

    assert product.image_path is None
    assert product.thumb_path is None
    assert ProductRepo(db).require(product.id).name == "Arroz"


def test_approve_rejects_pending_without_price(db, tmp_path):
    service = PendingService(db, ImageService(tmp_path / "data"))
    pending = service.pending.create(chat_id=1, name="Sin precio")

    with pytest.raises(ValidationError):
        service.approve(pending.id)

    assert service.pending.get(pending.id).status == "pending"


def test_approve_rolls_back_everything_if_marking_fails(db, tmp_path, monkeypatch):
    images, relative = _make_image(tmp_path)
    service = PendingService(db, images)
    pending = service.pending.create(
        chat_id=1,
        update_id=1,
        name="Café Molido",
        price_usd_cents=450,
        stock=5,
        category="Nueva categoría",
        local_image_path=relative,
    )

    def fail(self, pending_id, product_id):
        raise RuntimeError("fallo simulado")

    monkeypatch.setattr(PendingRepo, "mark_approved", fail)

    with pytest.raises(RuntimeError):
        service.approve(pending.id)

    assert ProductRepo(db).count() == 0
    assert CategoryRepo(db).list() == []
    conn = db.connection()
    assert conn.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0] == 0
    stored = service.pending.get(pending.id)
    assert stored.status == "pending"
    assert stored.product_id is None
    assert stored.reviewed_at is None
    assert (images.data_dir / relative).exists()
    imported = [
        path
        for folder in ("images", "thumbs")
        if (images.data_dir / folder).is_dir()
        for path in (images.data_dir / folder).rglob("*")
        if path.is_file()
    ]
    assert imported == []


def test_approve_rolls_back_category_and_images_on_duplicate_sku(db, tmp_path):
    images, relative = _make_image(tmp_path)
    service = PendingService(db, images)
    products = ProductRepo(db)
    products.create(name="Existente", price_usd_cents=100, sku="DUP-1")
    pending = service.pending.create(
        chat_id=1,
        update_id=1,
        name="Nuevo",
        price_usd_cents=450,
        stock=2,
        sku="DUP-1",
        category="Categoría nueva",
        local_image_path=relative,
    )

    with pytest.raises(DuplicateSKU):
        service.approve(pending.id)

    assert products.count() == 1
    assert CategoryRepo(db).list() == []
    stored = service.pending.get(pending.id)
    assert stored.status == "pending"
    assert stored.product_id is None
    assert (images.data_dir / relative).exists()
    imported = [
        path
        for folder in ("images", "thumbs")
        if (images.data_dir / folder).is_dir()
        for path in (images.data_dir / folder).rglob("*")
        if path.is_file()
    ]
    assert imported == []


def test_reject_marks_and_removes_inbox_image(db, tmp_path):
    images, relative = _make_image(tmp_path)
    service = PendingService(db, images)
    pending = service.pending.create(
        chat_id=1,
        name="Producto malo",
        price_usd_cents=100,
        local_image_path=relative,
    )

    rejected = service.reject(pending.id)

    assert rejected.status == "rejected"
    assert not (images.data_dir / relative).exists()
    assert service.pending.count("pending") == 0


def test_caption_pipe_format():
    captured = parse_caption("Café 500g | 4,50 | 12 | Bebidas | CAF-001")

    assert captured.name == "Café 500g"
    assert captured.price_usd_cents == 450
    assert captured.stock == 12
    assert captured.category == "Bebidas"
    assert captured.sku == "CAF-001"


def test_caption_key_value_format():
    captured = parse_caption(
        "Nombre: Harina de maíz\nPrecio: 1,05\nStock: 40 und\nCategoría: Abarrotes"
    )

    assert captured.name == "Harina de maíz"
    assert captured.price_usd_cents == 105
    assert captured.stock == 40
    assert captured.category == "Abarrotes"
    assert captured.sku is None


def test_caption_requires_price():
    with pytest.raises(ValidationError):
        parse_caption("Solo el nombre")


def test_caption_rejects_negative_stock():
    with pytest.raises(ValidationError):
        parse_caption("Producto | 1,00 | -2")


def test_reusing_a_reviewed_capture_is_rejected(db):
    repo = PendingRepo(db)
    item = repo.create(chat_id=1, update_id=77, name="Café", price_usd_cents=100)
    repo.mark_rejected(item.id)

    with pytest.raises(ValidationError):
        repo.create(chat_id=1, update_id=77, name="Café otra vez", price_usd_cents=200)


def test_cleanup_orphan_inbox_removes_only_unreferenced_old_files(db, tmp_path):
    images, relative = _make_image(tmp_path)
    service = PendingService(db, images)
    PendingRepo(db).create(
        chat_id=1,
        update_id=1,
        name="Con foto",
        price_usd_cents=100,
        local_image_path=relative,
    )

    inbox = tmp_path / "data" / "inbox"
    orphan = inbox / "abandonada.jpg"
    orphan.write_bytes(b"x")
    fresh = inbox / "nueva.jpg"
    fresh.write_bytes(b"x")
    old = time.time() - 48 * 3600
    os.utime(orphan, (old, old))

    removed = service.cleanup_orphan_inbox(max_age_hours=24)

    assert removed == 1
    assert not orphan.exists()
    assert fresh.exists()
    assert (tmp_path / "data" / relative).exists()


def test_bot_application_requires_token(db, tmp_path):
    from app.bot.app import build_application
    from app.config import Config
    from app.core.errors import TelegramConfigError

    config = Config(
        data_dir=tmp_path,
        db_path=db.db_path,
        telegram_token=None,
        telegram_owner_chat_id=None,
    )
    with pytest.raises(TelegramConfigError):
        build_application(config, db)


def test_bot_application_registers_handlers_and_owner(db, tmp_path):
    from app.bot.app import build_application, load_owner_chat_id
    from app.config import Config
    from app.db.repos.settings import SettingsRepo

    config = Config(
        data_dir=tmp_path,
        db_path=db.db_path,
        telegram_token="123456:ABC-DEF",
        telegram_owner_chat_id=None,
    )
    SettingsRepo(db).set("telegram_owner_chat_id", 987654321)

    application = build_application(config, db)

    assert load_owner_chat_id(config, db) == 987654321
    assert application.bot_data["owner_chat_id"] == 987654321
    assert len(application.handlers[0]) >= 5


class _FakeMessage:
    def __init__(self) -> None:
        self.replies: list[str] = []

    async def reply_text(self, text: str, **_kwargs) -> None:
        self.replies.append(text)


class _FakeChat:
    def __init__(self, chat_id: int) -> None:
        self.id = chat_id


def _fake_update(chat_id: int, *, with_message: bool = True):
    return SimpleNamespace(
        effective_chat=_FakeChat(chat_id),
        effective_message=_FakeMessage() if with_message else None,
    )


def _fake_context(owner: int | None):
    return SimpleNamespace(
        application=SimpleNamespace(bot_data={"owner_chat_id": owner})
    )


def test_edited_messages_get_a_clear_reply():
    from app.bot.handlers import edited_notice

    update = _fake_update(42)
    asyncio.run(edited_notice(update, _fake_context(42)))

    assert update.effective_message.replies
    assert "editados" in update.effective_message.replies[0]


def test_require_owner_survives_updates_without_message():
    from app.bot.handlers import _require_owner

    update = _fake_update(42, with_message=False)

    # Sin mensaje no hay dónde responder, pero no debe lanzar.
    assert asyncio.run(_require_owner(update, _fake_context(None))) is False
    assert asyncio.run(_require_owner(update, _fake_context(99))) is False
