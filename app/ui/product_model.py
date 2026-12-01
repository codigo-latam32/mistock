"""Modelo de tabla para el catalogo de productos."""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

from app.core.models import Product
from app.core.money import format_bs, format_usd, usd_to_bs
from app.services.images import ImageService


class ProductTableModel(QAbstractTableModel):
    HEADERS = ("Foto", "Producto", "SKU", "Categoría", "USD", "Bs", "Stock")
    PHOTO_SIZE = 48

    def __init__(self, images: ImageService, parent=None) -> None:
        super().__init__(parent)
        self.images = images
        self._products: list[Product] = []
        self._categories: dict[int, str] = {}
        self._rate_micros = 0
        self._icon_cache: dict[str, QIcon] = {}

    # ------------------------------------------------------------- API publica
    def set_products(
        self,
        products: list[Product],
        categories: dict[int, str],
        rate_micros: int,
    ) -> None:
        self.beginResetModel()
        self._products = list(products)
        self._categories = dict(categories)
        self._rate_micros = rate_micros
        self._icon_cache.clear()
        self.endResetModel()

    def product_at(self, row: int) -> Product | None:
        if 0 <= row < len(self._products):
            return self._products[row]
        return None

    # ------------------------------------------------------- QAbstractTableModel
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._products)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(  # noqa: N802
        self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole
    ):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        product = self._products[index.row()]
        column = index.column()

        if role == Qt.DisplayRole:
            return self._display_value(product, column)
        if role == Qt.DecorationRole and column == 0:
            return self._photo_icon(product)
        if role == Qt.TextAlignmentRole:
            if column == 0:
                return int(Qt.AlignCenter)
            if column >= 4:
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        if role == Qt.ForegroundRole:
            if not product.is_active:
                return QColor("#9ca3af")
            if column == 6 and self._is_low_stock(product):
                return QColor("#b91c1c")
            return None
        if role == Qt.FontRole and column in (4, 5):
            font = QFont()
            font.setBold(True)
            return font
        if role == Qt.ToolTipRole:
            return self._tooltip(product, column)
        if role == Qt.UserRole:
            return product.id
        return None

    # ------------------------------------------------------------------ Interno
    def _display_value(self, product: Product, column: int) -> str:
        if column == 0:
            return ""
        if column == 1:
            return product.name
        if column == 2:
            return product.sku or "—"
        if column == 3:
            return self._categories.get(product.category_id or -1, "Sin categoría")
        if column == 4:
            return format_usd(product.price_usd_cents)
        if column == 5:
            if self._rate_micros <= 0:
                return "—"
            return format_bs(usd_to_bs(product.price_usd_cents, self._rate_micros))
        if column == 6:
            return str(product.stock)
        return ""

    def _tooltip(self, product: Product, column: int) -> str | None:
        if column == 6 and self._is_low_stock(product):
            return f"Stock bajo: quedan {product.stock} (mínimo {product.min_stock})."
        if column == 6:
            return f"Stock mínimo: {product.min_stock}."
        if not product.is_active:
            return "Producto desactivado."
        return None

    @staticmethod
    def _is_low_stock(product: Product) -> bool:
        return product.min_stock > 0 and product.stock <= product.min_stock

    def _photo_icon(self, product: Product) -> QIcon:
        cache_key = product.thumb_path or f"placeholder:{product.id}:{product.name[:1]}"
        cached = self._icon_cache.get(cache_key)
        if cached is not None:
            return cached

        pixmap = QPixmap()
        for relative in (product.thumb_path, product.image_path):
            path = self.images.resolve(relative)
            if path is not None and path.is_file():
                loaded = QPixmap(str(path))
                if not loaded.isNull():
                    pixmap = loaded
                    break

        if pixmap.isNull():
            pixmap = self._placeholder(product.name)
        else:
            pixmap = pixmap.scaled(
                self.PHOTO_SIZE,
                self.PHOTO_SIZE,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )

        icon = QIcon(pixmap)
        self._icon_cache[cache_key] = icon
        return icon

    def _placeholder(self, name: str) -> QPixmap:
        pixmap = QPixmap(self.PHOTO_SIZE, self.PHOTO_SIZE)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor("#e2e8f0"))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(0, 0, self.PHOTO_SIZE, self.PHOTO_SIZE, 10, 10)
        painter.setPen(QColor("#64748b"))
        font = QFont()
        font.setPointSize(16)
        font.setBold(True)
        painter.setFont(font)
        letter = (name.strip()[:1] or "?").upper()
        painter.drawText(pixmap.rect(), Qt.AlignCenter, letter)
        painter.end()
        return pixmap
