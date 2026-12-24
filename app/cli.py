"""CLI de verificacion (sin interfaz grafica).

Uso:
    python -m app.cli init
    python -m app.cli seed
    python -m app.cli list --q cafe
    python -m app.cli adjust 3 -2 --reason adjustment --note "merma"
    python -m app.cli movements 3
    python -m app.cli activate 3
    python -m app.cli deactivate 3
    python -m app.cli rate --refresh
    python -m app.cli pending
    python -m app.cli telegram
"""

from __future__ import annotations

import argparse
import sqlite3
import sys

from app.config import Config, load_config
from app.core.errors import InventoryError
from app.core.money import format_rate, format_usd, parse_usd
from app.db.connection import Database
from app.db.migrations import apply_migrations
from app.db.repos.categories import CategoryRepo
from app.db.repos.pending import PendingRepo
from app.db.repos.products import ProductRepo
from app.db.repos.rates import RateRepo
from app.services.rates import RateService

SEED_CATEGORIES = ("Bebidas", "Abarrotes", "Limpieza", "Snacks", "Cuidado personal")

# (nombre, sku, precio_usd, stock, categoria, stock_minimo)
SEED_PRODUCTS = (
    ("Café Molido 500g", "CAF-001", "4,50", 12, "Bebidas", 3),
    ("Café en Grano 1kg", "CAF-002", "9,90", 6, "Bebidas", 2),
    ("Té Verde 20 sobres", "TE-001", "2,25", 20, "Bebidas", 5),
    ("Jugo de Naranja 1L", "JUG-001", "1,80", 15, "Bebidas", 4),
    ("Agua Mineral 5L", "AGU-001", "1,20", 30, "Bebidas", 10),
    ("Arroz 1kg", "ARR-001", "1,10", 40, "Abarrotes", 10),
    ("Harina de Maíz 1kg", "HAR-001", "0,95", 50, "Abarrotes", 15),
    ("Aceite de Girasol 1L", "ACE-001", "2,40", 18, "Abarrotes", 6),
    ("Azúcar 1kg", "AZU-001", "1,05", 35, "Abarrotes", 10),
    ("Pasta Larga 500g", "PAS-001", "1,15", 25, "Abarrotes", 8),
    ("Detergente 1L", "DET-001", "2,80", 14, "Limpieza", 5),
    ("Cloro 1L", "CLO-001", "1,50", 22, "Limpieza", 6),
    ("Jabón de Baño", "JAB-001", "0,85", 40, "Limpieza", 12),
    ("Papel Higiénico 4 rollos", "PAP-001", "2,10", 16, "Limpieza", 6),
    ("Galletas de Chocolate", "GAL-001", "1,25", 28, "Snacks", 10),
    ("Papas Fritas 150g", "PAPF-001", "1,75", 20, "Snacks", 8),
    ("Chocolate 70%", "CHO-001", "2,50", 2, "Snacks", 4),
    ("Maní Salado 200g", "MAN-001", "1,40", 3, "Snacks", 5),
    ("Shampoo 400ml", "SHA-001", "3,20", 10, "Cuidado personal", 4),
    ("Crema Dental", "CRE-001", "2,00", 24, "Cuidado personal", 8),
    ("Desodorante", "DES-001", "2,60", 8, "Cuidado personal", 3),
)


def _open_db() -> tuple[Database, Config]:
    config = load_config()
    config.ensure_dirs()
    db = Database(config.db_path)
    apply_migrations(db)
    return db, config


def cmd_init(_args: argparse.Namespace) -> int:
    db, config = _open_db()
    try:
        version = db.connection().execute("PRAGMA user_version").fetchone()[0]
        print(f"Base de datos: {config.db_path}")
        print(f"Carpeta de datos: {config.data_dir}")
        print(f"Esquema en version: {version}")
    finally:
        db.close()
    return 0


def cmd_seed(_args: argparse.Namespace) -> int:
    db, _config = _open_db()
    try:
        categories = CategoryRepo(db)
        products = ProductRepo(db)
        category_ids: dict[str, int] = {}

        for name in SEED_CATEGORIES:
            existing = categories.get_by_name(name)
            category_ids[name] = existing.id if existing else categories.create(name).id

        created = 0
        skipped = 0
        for name, sku, price, stock, category, min_stock in SEED_PRODUCTS:
            if products.get_by_sku(sku) is not None:
                skipped += 1
                continue
            products.create(
                name=name,
                sku=sku,
                price_usd_cents=parse_usd(price),
                stock=stock,
                category_id=category_ids[category],
                min_stock=min_stock,
            )
            created += 1

        print(f"Productos creados: {created} · ya existentes: {skipped}")
        print(f"Total en catalogo: {products.count()}")
    finally:
        db.close()
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    db, _config = _open_db()
    try:
        repo = ProductRepo(db)
        results = repo.search(
            args.q or "",
            category_id=args.category,
            include_inactive=args.all,
            limit=args.limit,
        )
        if not results:
            print("Sin resultados.")
            return 0

        print(f"{'ID':>4}  {'SKU':<10} {'PRODUCTO':<30} {'USD':>9}  {'STOCK':>5}")
        print("-" * 66)
        for product in results:
            sku = product.sku or "—"
            print(
                f"{product.id:>4}  {sku:<10} {product.name[:30]:<30} "
                f"{format_usd(product.price_usd_cents):>9}  {product.stock:>5}"
            )
        print(f"\n{len(results)} producto(s).")
    finally:
        db.close()
    return 0


def cmd_adjust(args: argparse.Namespace) -> int:
    db, _config = _open_db()
    try:
        product = ProductRepo(db).adjust_stock(
            args.product_id, args.delta, args.reason, args.note
        )
        print(
            f"{product.name}: stock {product.stock} "
            f"(movimiento {args.delta:+d}, motivo {args.reason})"
        )
    finally:
        db.close()
    return 0


def cmd_movements(args: argparse.Namespace) -> int:
    db, _config = _open_db()
    try:
        repo = ProductRepo(db)
        product = repo.require(args.product_id)
        movements = repo.movements(args.product_id)
        print(f"Movimientos de {product.name} (stock actual {product.stock}):")
        if not movements:
            print("  Sin movimientos.")
        for movement in movements:
            note = f" · {movement.note}" if movement.note else ""
            print(
                f"  {movement.created_at}  {movement.delta:+4d}  "
                f"{movement.reason:<10}{note}"
            )
    finally:
        db.close()
    return 0


def cmd_activate(args: argparse.Namespace) -> int:
    db, _config = _open_db()
    try:
        repo = ProductRepo(db)
        product = repo.require(args.product_id)
        if product.is_active:
            print(f"{product.name}: ya estaba activo.")
            return 0
        repo.activate(args.product_id)
        print(f"{product.name}: reactivado en el catálogo.")
    finally:
        db.close()
    return 0


def cmd_deactivate(args: argparse.Namespace) -> int:
    db, _config = _open_db()
    try:
        repo = ProductRepo(db)
        product = repo.require(args.product_id)
        if not product.is_active:
            print(f"{product.name}: ya estaba desactivado.")
            return 0
        repo.deactivate(args.product_id)
        print(f"{product.name}: desactivado. Se conserva su historial.")
    finally:
        db.close()
    return 0


def cmd_rate(args: argparse.Namespace) -> int:
    db, _config = _open_db()
    try:
        repo = RateRepo(db)
        if args.refresh:
            rate = RateService(db).refresh()
            print(f"Tasa BCV actualizada: {format_rate(rate.rate_micros)}")

        current = repo.current()
        if current is None:
            print("Sin tasa registrada.")
        else:
            value_date = current.value_date or "—"
            print(
                f"Tasa vigente: {format_rate(current.rate_micros)} · "
                f"origen {current.source} · fecha valor {value_date} · "
                f"registrada {current.fetched_at}"
            )

        if args.history:
            for item in repo.history(args.history):
                mark = " *" if item.is_current else "  "
                print(
                    f"{mark} {item.fetched_at}  "
                    f"{format_rate(item.rate_micros):>14}  "
                    f"{item.source:<8}  {item.value_date or '—'}"
                )
    finally:
        db.close()
    return 0


def cmd_pending(args: argparse.Namespace) -> int:
    db, _config = _open_db()
    try:
        repo = PendingRepo(db)
        items = repo.list(args.status, limit=args.limit)
        if not items:
            print(f"Sin productos en estado «{args.status}».")
            return 0
        print(
            f"{'ID':>4}  {'ESTADO':<9} {'PRODUCTO':<30} "
            f"{'USD':>9}  {'STOCK':>5}  RECIBIDO"
        )
        print("-" * 82)
        for item in items:
            name = (item.name or "Sin nombre")[:30]
            price = format_usd(item.price_usd_cents or 0)
            print(
                f"{item.id:>4}  {item.status:<9} {name:<30} "
                f"{price:>9}  {item.stock or 0:>5}  {item.received_at}"
            )
        print(f"\n{len(items)} producto(s).")
    finally:
        db.close()
    return 0


def cmd_telegram(_args: argparse.Namespace) -> int:
    from app.bot.app import load_owner_chat_id

    db, config = _open_db()
    try:
        owner = load_owner_chat_id(config, db)
        print(
            "Token: "
            + (
                "configurado"
                if config.telegram_token
                else "FALTA en data/telegram.env"
            )
        )
        print(f"Chat dueño: {owner if owner is not None else 'sin vincular'}")
        print(f"Pendientes: {PendingRepo(db).count()}")
        if config.telegram_token:
            print("Para probar el bot sin la ventana: python -m app.bot")
        else:
            print(
                "Ejecuta: python -m app.cli telegram-setup\n"
                "o configura el bot desde «Telegram → Configurar bot…» en la app."
            )
    finally:
        db.close()
    return 0


def cmd_telegram_setup(_args: argparse.Namespace) -> int:
    import getpass

    from app.config import save_telegram_settings

    print("Configuración del bot de Telegram")
    print("1. En Telegram, habla con @BotFather y usa /newbot.")
    print("2. Copia el token que te entrega.")
    print()

    token = getpass.getpass("Token del bot (no se mostrará): ").strip()
    if not token:
        print("Cancelado: no escribiste ningún token.", file=sys.stderr)
        return 1

    owner_raw = input(
        "Chat id del dueño (opcional, Enter para vincular con /start): "
    ).strip()

    config = load_config()
    config.ensure_dirs()
    try:
        env_path = save_telegram_settings(token, owner_raw, data_dir=config.data_dir)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(f"\nToken guardado en {env_path} (permisos 600).")

    try:
        import requests

        response = requests.get(
            f"https://api.telegram.org/bot{token}/getMe", timeout=10
        )
        payload = response.json()
        if payload.get("ok"):
            username = payload["result"].get("username")
            print(f"Token válido. Bot: @{username}")
        else:
            print(
                "Telegram rechazó el token. Revisa que esté completo.",
                file=sys.stderr,
            )
    except Exception as exc:  # noqa: BLE001 - solo es una comprobación
        print(f"No se pudo comprobar el token ahora: {exc}")

    print(
        "\nAbre la aplicación o ejecuta «python -m app.bot» y envía /start "
        "al bot desde tu cuenta."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="MiStock · herramientas de mantenimiento",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="crea data/ e inicializa la base")
    init_parser.set_defaults(func=cmd_init)

    seed_parser = subparsers.add_parser("seed", help="carga productos de demostracion")
    seed_parser.set_defaults(func=cmd_seed)

    list_parser = subparsers.add_parser("list", help="lista o busca productos")
    list_parser.add_argument("-q", "--q", default="", help="texto a buscar")
    list_parser.add_argument("--category", type=int, default=None, help="id de categoria")
    list_parser.add_argument("--all", action="store_true", help="incluye inactivos")
    list_parser.add_argument("--limit", type=int, default=50)
    list_parser.set_defaults(func=cmd_list)

    adjust_parser = subparsers.add_parser("adjust", help="ajusta el stock de un producto")
    adjust_parser.add_argument("product_id", type=int)
    adjust_parser.add_argument("delta", type=int)
    adjust_parser.add_argument(
        "--reason",
        default="adjustment",
        choices=["purchase", "sale", "adjustment", "import"],
    )
    adjust_parser.add_argument("--note", default=None)
    adjust_parser.set_defaults(func=cmd_adjust)

    movements_parser = subparsers.add_parser(
        "movements", help="muestra el historial de stock"
    )
    movements_parser.add_argument("product_id", type=int)
    movements_parser.set_defaults(func=cmd_movements)

    activate_parser = subparsers.add_parser(
        "activate", help="reactiva un producto desactivado"
    )
    activate_parser.add_argument("product_id", type=int)
    activate_parser.set_defaults(func=cmd_activate)

    deactivate_parser = subparsers.add_parser(
        "deactivate", help="oculta un producto sin borrarlo"
    )
    deactivate_parser.add_argument("product_id", type=int)
    deactivate_parser.set_defaults(func=cmd_deactivate)

    rate_parser = subparsers.add_parser("rate", help="muestra o actualiza la tasa BCV")
    rate_parser.add_argument(
        "--refresh",
        action="store_true",
        help="consulta bcv.org.ve y guarda la tasa vigente",
    )
    rate_parser.add_argument(
        "--history",
        type=int,
        default=0,
        metavar="N",
        help="muestra las ultimas N tasas",
    )
    rate_parser.set_defaults(func=cmd_rate)

    pending_parser = subparsers.add_parser(
        "pending", help="lista productos capturados por Telegram"
    )
    pending_parser.add_argument(
        "--status",
        default="pending",
        choices=["pending", "approved", "rejected", "error"],
    )
    pending_parser.add_argument("--limit", type=int, default=50)
    pending_parser.set_defaults(func=cmd_pending)

    telegram_parser = subparsers.add_parser(
        "telegram", help="muestra el estado de configuracion del bot"
    )
    telegram_parser.set_defaults(func=cmd_telegram)

    setup_parser = subparsers.add_parser(
        "telegram-setup", help="guarda el token del bot en data/telegram.env"
    )
    setup_parser.set_defaults(func=cmd_telegram_setup)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (InventoryError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
