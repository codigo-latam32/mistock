"""Errores de dominio. La UI los muestra tal cual al usuario."""


class InventoryError(Exception):
    """Error base del dominio de inventario."""


class ValidationError(InventoryError):
    """Datos invalidos enviados por la UI, el CLI o el bot."""


class NotFound(InventoryError):
    """El registro solicitado no existe."""


class DuplicateSKU(InventoryError):
    """Ya existe un producto con ese SKU."""


class DuplicateCategory(InventoryError):
    """Ya existe una categoria con ese nombre."""


class InsufficientStock(InventoryError):
    """El ajuste dejaria el stock en negativo."""


class TelegramConfigError(InventoryError):
    """Falta el token del bot o no se pudo iniciar Telegram."""


class ImportDataError(InventoryError):
    """No se pudieron validar o importar datos de otra instalacion."""
