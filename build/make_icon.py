"""Genera el icono de MiStock a partir de ``assets/icon-source.jpeg``.

El original es negro sobre blanco. Este script:

1. Hace transparente el fondo blanco exterior (sin tocar las letras «Mi»).
2. Tiñe el trazo con el azul de la marca.
3. Recorta, centra y genera ``icon.png`` y un ``icon.ico`` multiresolución.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SOURCE = ASSETS / "icon-source.jpeg"
BLUE = (37, 99, 235)  # #2563eb
WHITE_THRESHOLD = 235


def _remove_white_background(source: Image.Image) -> Image.Image:
    """Devuelve RGBA con el blanco exterior transparente.

    El relleno desde la esquina solo alcanza el fondo que rodea la figura;
    las letras blancas interiores quedan intactas porque están encerradas
    por el trazo negro.
    """
    gray = source.convert("L")
    near_white = gray.point(lambda value: 255 if value >= WHITE_THRESHOLD else 0)
    marker = near_white.copy()
    ImageDraw.floodfill(marker, (0, 0), 128)
    exterior = marker.load()
    pixels = source.load()

    result = Image.new("RGBA", source.size, (0, 0, 0, 0))
    output = result.load()
    width, height = source.size
    for y in range(height):
        for x in range(width):
            if exterior[x, y] == 128:
                continue
            red, green, blue = pixels[x, y]
            luminance = (red * 299 + green * 587 + blue * 114) // 1000
            if luminance >= WHITE_THRESHOLD:
                # Letras y detalles blancos interiores.
                output[x, y] = (255, 255, 255, 255)
            else:
                # Trazo de la marca, con borde suavizado por alfa.
                output[x, y] = (*BLUE, 255 - luminance)
    return result


def build_icon(size: int = 256) -> Image.Image:
    source = Image.open(SOURCE).convert("RGB")
    art = _remove_white_background(source)

    bbox = art.getbbox()
    if bbox is None:
        raise SystemExit(f"La imagen {SOURCE} no tiene contenido visible.")

    content = art.crop(bbox)
    side = max(content.size)
    margin = round(side * 0.09)
    canvas = Image.new("RGBA", (side + margin * 2, side + margin * 2), (0, 0, 0, 0))
    canvas.paste(
        content,
        ((canvas.width - content.width) // 2, (canvas.height - content.height) // 2),
        content,
    )
    return canvas.resize((size, size), Image.LANCZOS)


def main() -> None:
    if not SOURCE.exists():
        raise SystemExit(f"Falta la imagen original: {SOURCE}")

    ASSETS.mkdir(parents=True, exist_ok=True)
    icon = build_icon()
    icon.save(ASSETS / "icon.png")
    icon.save(
        ASSETS / "icon.ico",
        sizes=[
            (16, 16),
            (24, 24),
            (32, 32),
            (48, 48),
            (64, 64),
            (128, 128),
            (256, 256),
        ],
    )
    print(f"Generado {ASSETS / 'icon.png'} y {ASSETS / 'icon.ico'}")


if __name__ == "__main__":
    main()
