"""Copia, redimensiona y elimina las fotos de productos.

Las rutas que se guardan en SQLite son relativas a data/ para que mover
la carpeta del proyecto no rompa nada.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import ValidationError

MAX_IMAGE_SIDE = 1600
THUMB_SIDE = 256
VALID_EXTENSIONS = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
)


class ImageService:
    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir).resolve()
        self.images_dir = self.data_dir / "images"
        self.thumbs_dir = self.data_dir / "thumbs"

    def import_image(self, source: str | Path) -> tuple[str, str]:
        """Guarda la foto y su miniatura. Devuelve rutas relativas."""
        source_path = Path(source)
        if not source_path.is_file():
            raise ValidationError(f"No existe la imagen: {source_path.name}")
        if source_path.suffix.lower() not in VALID_EXTENSIONS:
            raise ValidationError(
                "Formato de imagen no soportado. Usa JPG, PNG o WebP."
            )

        key = uuid.uuid4().hex
        now = datetime.now()
        relative_dir = Path("images") / f"{now:%Y}" / f"{now:%m}"
        absolute_dir = self.data_dir / relative_dir
        image_path = absolute_dir / f"{key}.jpg"
        thumb_path = self.thumbs_dir / f"{key}.jpg"

        try:
            with Image.open(source_path) as original:
                image = ImageOps.exif_transpose(original)
                if image.mode not in ("RGB", "L"):
                    image = image.convert("RGB")
                elif image.mode == "L":
                    image = image.convert("RGB")
                image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)

                absolute_dir.mkdir(parents=True, exist_ok=True)
                image.save(image_path, "JPEG", quality=85, optimize=True)

                thumb = image.copy()
                thumb.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.Resampling.LANCZOS)
                thumb_path.parent.mkdir(parents=True, exist_ok=True)
                thumb.save(thumb_path, "JPEG", quality=80, optimize=True)
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            image_path.unlink(missing_ok=True)
            thumb_path.unlink(missing_ok=True)
            raise ValidationError(
                "No se pudo leer la imagen. ¿El archivo está dañado?"
            ) from exc

        return (
            image_path.relative_to(self.data_dir).as_posix(),
            thumb_path.relative_to(self.data_dir).as_posix(),
        )

    def resolve(self, relative_path: str | None) -> Path | None:
        """Convierte una ruta relativa en absoluta, sin salir de data/."""
        if not relative_path:
            return None
        candidate = (self.data_dir / relative_path).resolve()
        try:
            candidate.relative_to(self.data_dir)
        except ValueError:
            return None
        return candidate

    def delete(self, relative_path: str | None) -> None:
        path = self.resolve(relative_path)
        if path is not None:
            path.unlink(missing_ok=True)
