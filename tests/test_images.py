from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.core.errors import ValidationError
from app.services.images import ImageService


@pytest.fixture
def service(tmp_path) -> ImageService:
    return ImageService(tmp_path)


def _make_image(path: Path, size=(900, 600), color=(200, 30, 30)) -> Path:
    image = Image.new("RGB", size, color)
    image.save(path, "PNG")
    return path


def test_import_image_creates_photo_and_thumbnail(service, tmp_path):
    source = _make_image(tmp_path / "producto.png")

    image_path, thumb_path = service.import_image(source)

    assert image_path.startswith("images/")
    assert image_path.endswith(".jpg")
    assert thumb_path.startswith("thumbs/")

    full = service.resolve(image_path)
    thumb = service.resolve(thumb_path)
    assert full is not None and full.is_file()
    assert thumb is not None and thumb.is_file()

    with Image.open(full) as saved:
        assert max(saved.size) <= 1600
        assert saved.format == "JPEG"
    with Image.open(thumb) as saved_thumb:
        assert max(saved_thumb.size) <= 256


def test_large_image_is_resized(service, tmp_path):
    source = _make_image(tmp_path / "grande.png", size=(3200, 1800))

    image_path, _ = service.import_image(source)

    with Image.open(service.resolve(image_path)) as saved:
        assert max(saved.size) == 1600


def test_import_rejects_non_image(service, tmp_path):
    fake = tmp_path / "no-es-imagen.jpg"
    fake.write_text("texto plano", encoding="utf-8")

    with pytest.raises(ValidationError):
        service.import_image(fake)

    assert list((service.data_dir / "images").rglob("*")) == []
    assert list((service.data_dir / "thumbs").rglob("*")) == []


def test_import_rejects_missing_file(service, tmp_path):
    with pytest.raises(ValidationError):
        service.import_image(tmp_path / "no-existe.jpg")


def test_import_rejects_unsupported_extension(service, tmp_path):
    source = _make_image(tmp_path / "imagen.png").rename(tmp_path / "imagen.xyz")
    with pytest.raises(ValidationError):
        service.import_image(source)


def test_delete_removes_files(service, tmp_path):
    image_path, thumb_path = service.import_image(_make_image(tmp_path / "foto.png"))

    service.delete(image_path)
    service.delete(thumb_path)

    assert service.resolve(image_path).exists() is False
    assert service.resolve(thumb_path).exists() is False


def test_resolve_does_not_escape_data_dir(service, tmp_path):
    outside = tmp_path.parent / "secreto.txt"
    outside.write_text("x", encoding="utf-8")

    assert service.resolve("../secreto.txt") is None
    assert service.resolve(None) is None
    assert service.resolve("") is None


def test_delete_ignores_outside_paths(service, tmp_path):
    outside = tmp_path.parent / "secreto.txt"
    outside.write_text("x", encoding="utf-8")

    service.delete("../secreto.txt")

    assert outside.exists()
