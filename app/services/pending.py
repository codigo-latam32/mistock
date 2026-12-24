"""Aprobación o rechazo de productos capturados por Telegram."""

from __future__ import annotations

import logging
import time

from app.core.errors import DuplicateCategory, ValidationError
from app.core.models import PendingProduct, Product
from app.db.connection import Database
from app.db.repos.categories import CategoryRepo
from app.db.repos.pending import PendingRepo
from app.db.repos.products import ProductRepo
from app.services.images import ImageService

LOGGER = logging.getLogger(__name__)


class PendingService:
    def __init__(self, db: Database, images: ImageService) -> None:
        self.db = db
        self.images = images
        self.pending = PendingRepo(db)
        self.products = ProductRepo(db)
        self.categories = CategoryRepo(db)

    def approve(
        self,
        pending_id: int,
        *,
        name: str | None = None,
        price_usd_cents: int | None = None,
        stock: int | None = None,
        sku: str | None = None,
        category: str | None = None,
        description: str | None = None,
        min_stock: int | None = None,
    ) -> Product:
        item = self.pending.get(pending_id)
        if item.status != "pending":
            raise ValidationError(
                "Ese producto ya fue revisado. Actualiza la lista."
            )

        final_name = (name if name is not None else item.name or "").strip()
        if not final_name:
            raise ValidationError("El producto no tiene nombre.")

        final_price = (
            price_usd_cents
            if price_usd_cents is not None
            else item.price_usd_cents
        )
        if final_price is None:
            raise ValidationError(
                "El producto no tiene precio. Edítalo antes de aprobarlo."
            )

        final_stock = stock if stock is not None else (item.stock or 0)
        final_sku = sku if sku is not None else item.sku
        final_category = category if category is not None else item.category
        final_description = (
            description if description is not None else item.description
        )
        final_min_stock = (
            min_stock if min_stock is not None else (item.min_stock or 0)
        )

        new_paths: tuple[str, str] | None = None
        if item.local_image_path:
            source = self.images.resolve(item.local_image_path)
            if source is not None and source.is_file():
                new_paths = self.images.import_image(source)
            else:
                LOGGER.warning(
                    "El pendiente %s no tiene imagen disponible (%s).",
                    item.id,
                    item.local_image_path,
                )

        try:
            # Producto, categoria nueva y estado del pendiente se confirman
            # juntos: si algo falla no queda un producto duplicado ni un
            # pendiente a medias.
            with self.db.transaction():
                category_id = self._resolve_category(final_category)
                product = self.products.create(
                    name=final_name,
                    price_usd_cents=final_price,
                    stock=final_stock,
                    sku=final_sku,
                    description=final_description,
                    category_id=category_id,
                    min_stock=final_min_stock,
                    image_path=new_paths[0] if new_paths else None,
                    thumb_path=new_paths[1] if new_paths else None,
                    source="telegram",
                )
                self.pending.mark_approved(item.id, product.id)
        except Exception:
            if new_paths is not None:
                self.images.delete(new_paths[0])
                self.images.delete(new_paths[1])
            raise

        self._delete_inbox_image(item)
        LOGGER.info("Pendiente %s aprobado como producto %s", item.id, product.id)
        return product

    def reject(self, pending_id: int, reason: str | None = None) -> PendingProduct:
        item = self.pending.get(pending_id)
        if item.status != "pending":
            raise ValidationError(
                "Ese producto ya fue revisado. Actualiza la lista."
            )
        rejected = self.pending.mark_rejected(item.id, reason)
        self._delete_inbox_image(item)
        LOGGER.info("Pendiente %s rechazado", item.id)
        return rejected

    def _resolve_category(self, name: str | None) -> int | None:
        cleaned = (name or "").strip()
        if not cleaned:
            return None
        existing = self.categories.get_by_name(cleaned)
        if existing is not None:
            return existing.id
        try:
            return self.categories.create(cleaned).id
        except DuplicateCategory:
            existing = self.categories.get_by_name(cleaned)
            return existing.id if existing is not None else None

    def _delete_inbox_image(self, item: PendingProduct) -> None:
        if not item.local_image_path:
            return
        path = self.images.resolve(item.local_image_path)
        if path is None:
            return
        try:
            path.unlink(missing_ok=True)
        except OSError:
            LOGGER.warning("No se pudo borrar la imagen de la bandeja: %s", path)

    def cleanup_orphan_inbox(self, *, max_age_hours: float = 24.0) -> int:
        """Borra fotos de `inbox/` que ninguna captura reclama.

        Las capturas abandonadas (p. ej. el usuario cierra el chat a mitad
        del flujo) dejan el archivo descargado sin fila en `telegram_inbox`.
        Solo se tocan archivos más viejos que `max_age_hours`.
        """
        inbox = self.images.data_dir / "inbox"
        if not inbox.is_dir():
            return 0

        with self.db.connection() as conn:
            used = {
                row[0]
                for row in conn.execute(
                    "SELECT local_image_path FROM telegram_inbox "
                    "WHERE local_image_path IS NOT NULL"
                )
            }

        cutoff = time.time() - max_age_hours * 3600
        removed = 0
        for path in inbox.iterdir():
            if not path.is_file():
                continue
            relative = path.relative_to(self.images.data_dir).as_posix()
            if relative in used:
                continue
            try:
                if path.stat().st_mtime > cutoff:
                    continue
                path.unlink()
                removed += 1
            except OSError:
                LOGGER.warning("No se pudo borrar la foto huérfana: %s", path.name)
        if removed:
            LOGGER.info("Fotos huérfanas de la bandeja borradas: %s", removed)
        return removed
