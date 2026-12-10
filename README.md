<p align="center">
  <img src="assets/icon.png" width="120" alt="Icono de MiStock">
</p>

<h1 align="center">MiStock</h1>

Programa de escritorio para gestionar productos e inventario de una tienda,
con precios en USD y Bs (tasa BCV) y captura de productos por Telegram.

**Estado actual: Fase 6 completada** — escritorio funcional con catálogo,
búsqueda, fotos, stock, tasa BCV automática, bot de Telegram por polling y
**módulo de ventas** con historial, anulación y reportes por período.
Los productos que llegan por Telegram quedan pendientes y se aprueban desde
la PC. La versión portable se distribuye como carpeta comprimida para Linux
y Windows, sin exigir Python instalado.

> Para instalar la versión portable (usuario final) usa **`INSTALL.md`**.
> Este README es para desarrollo y mantenimiento.

## Descargar

**[Última versión publicada](https://github.com/codigo-latam32/mistock/releases/latest)** ·
[Todas las versiones](https://github.com/codigo-latam32/mistock/releases)

| Sistema | Paquete | Requisitos |
|---|---|---|
| **Windows 10/11** (64 bits) | [MiStock-windows-x64.zip](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-windows-x64.zip) | — |
| **Linux** (64 bits) | [MiStock-linux-x86_64.tar.gz](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-linux-x86_64.tar.gz) | glibc 2.35+ (Ubuntu 22.04+, Debian 12+) |

Verificación de integridad:
[SHA-256 de Windows](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-windows-x64.zip.sha256) ·
[SHA-256 de Linux](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-linux-x86_64.tar.gz.sha256)

Descomprime el paquete y ejecuta `MiStock.exe` (Windows) o `./MiStock` (Linux).
Los datos se crean en `data/`, junto al ejecutable. **El paquete no incluye
productos, datos ni credenciales**: cada instalación configura su propio bot
de Telegram. Instrucciones paso a paso en **[INSTALL.md](INSTALL.md)**.

## Requisitos

**Versión portable:** Windows 10/11 o Linux de 64 bits, 2 GB de RAM
(recomendado 4 GB), 1 GB libre y pantalla de 1024 × 600. No requiere Python,
cuenta ni permisos de administrador.

**Desde el código:**

- Python 3.10 o superior
- SQLite con FTS5 (incluido en Python 3.11 de Debian/antiX/Windows)
- Linux o Windows
- ~170 MB de RAM en reposo

## Puesta en marcha

```bash
cd inventario-local
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # en Windows: .venv\Scripts\pip
```

> En antiX / Debian mínimo puede faltar `venv`:
> `sudo apt install python3-venv python3-pip`
>
> Si Qt no abre por falta de librerías gráficas:
> `sudo apt install libgl1 libegl1 libxkbcommon-x11-0`

Primera vez (crea `data/` y la base **vacía**, sin productos):

```bash
.venv/bin/python -m app.cli init
```

Solo si quieres una demo con 21 productos de ejemplo:

```bash
.venv/bin/python -m app.cli seed
```

`seed` nunca se ejecuta solo: una instalación limpia arranca sin productos.

Abrir la aplicación:

```bash
.venv/bin/python main.py          # Linux
.venv\Scripts\python main.py      # Windows
```

## Configurar el bot de Telegram

1. En Telegram, habla con **@BotFather** y usa `/newbot`.
2. Copia el token que te entrega.
3. Abre MiStock y ve a **Telegram → Configurar bot…**. Pega el token,
   pulsa **Probar conexión** y luego **Guardar y reiniciar bot**.
   - Este asistente es la única vía en la versión portable, que no tiene
     terminal.
   - El token queda en `.env`, junto al ejecutable, con permisos
     restringidos.
4. Envía `/start` al bot desde tu cuenta. El primer chat que lo haga queda
   vinculado como dueño. También puedes fijar el chat_id a mano en el mismo
   asistente o con `TELEGRAM_OWNER_CHAT_ID` en `.env`.

Desde el código también puedes usar la terminal:

```bash
.venv/bin/python -m app.cli telegram-setup
```

Pega el token cuando lo pida (no se muestra en pantalla). El comando lo
guarda en `.env` y comprueba el bot con Telegram.

Para probar el bot sin abrir la ventana:

```bash
.venv/bin/python -m app.bot
```

No ejecutes la ventana y `app.bot` a la vez: ambos hacen polling con el mismo
token y Telegram rechaza uno de los dos.

## Funciones principales

- **Catálogo** con foto, nombre, SKU, categoría, precio USD, equivalente en Bs
  y stock. Stock bajo resaltado en rojo.
- **Búsqueda instantánea** por nombre, SKU o categoría: barra + botón
  «Buscar», Enter, filtro por categoría y debounce de 250 ms. No distingue
  acentos (`cafe` encuentra `Café`).
- **Alta y edición** de productos con categoría (se puede crear al vuelo),
  precio, stock mínimo, descripción y una foto. La imagen se copia a
  `data/images/` y se genera una miniatura automática en `data/thumbs/`.
- **Ajuste de stock** con entrada, salida o corrección exacta; cada cambio
  queda auditado en `stock_movements`.
- **Ventas** (`F7`): carrito con búsqueda de productos, cantidades y total en
  USD y Bs a la tasa vigente. Descuento opcional por línea (casilla que
  habilita editar el precio, con aviso si queda bajo el precio base). Al
  registrar, descuenta stock y deja un movimiento `sale` por producto.
- **Historial y reportes** (`F8`): ventas por período (hoy, 7 días, mes,
  rango personalizado), totales, productos más vendidos y detalle de cada
  venta. **Anular** una venta reintegra el stock y conserva el registro.
- **Desactivar / Reactivar** producto (borrado lógico): el mismo botón cambia
  a «Reactivar» al seleccionar un inactivo, y «Ver inactivos» los muestra en
  gris. No se pierde el historial.
- **Tasa BCV automática** al arrancar y cada 6 horas (configurable), en un
  hilo aparte para no congelar la ventana. Botón «Actualizar BCV» (`F6`) y
  menú «Tasa BCV» con historial.
- **Respaldo**: si `bcv.org.ve` no responde o cambia su HTML, se conserva la
  última tasa guardada y el chip indica cuándo se actualizó. Si aún no hay
  ninguna, la columna Bs muestra «—».
- **Tasa manual** disponible como alternativa inmediata (menú «Tasa BCV»).
  El historial conserva cada consulta y cambio manual; las consultas que
  devuelven la misma tasa y fecha no duplican filas.
- **Bot de Telegram** integrado: se inicia con la aplicación y escucha en un
  hilo aparte. Solo responde al chat del dueño.
  - `/nuevo`: captura guiada (foto, nombre, precio, stock, categoría, SKU).
  - Foto con pie `Nombre | Precio | Stock | Categoría`: captura rápida.
  - `/pendientes`: consulta lo que falta aprobar.
- **Bandeja de pendientes** en la PC: botón «Pendientes (N)», vista con foto y
  datos, y botones **Aprobar** / **Rechazar**. Al aprobar se crea el producto,
  se importa la foto a `data/images/` y queda con origen `telegram`.
- Atajos: `Ctrl+N` nuevo, `Ctrl+F` buscar, `Ctrl+Shift+P` pendientes,
  `F5` actualizar, `F6` actualizar BCV.

## Empaquetado portable

La distribución es una carpeta **onedir** de PyInstaller: el usuario
descomprime y ejecuta, sin instalar Python. Los datos quedan en `data/`, al
lado del ejecutable.

```bash
.venv/bin/pip install -r requirements-build.txt
./build/linux.sh          # Linux → dist/MiStock-linux-x86_64.tar.gz
build\windows.bat         # Windows → dist\MiStock-windows-x64.zip
```

Cada script:

1. Genera `dist/MiStock/` con el ejecutable y `_internal/`.
2. Ejecuta `build/check_bundle.py`, que **aborta** si el paquete contiene
   `data/`, `.env`, `app.lock` o cualquier base de datos.
3. Copia `README.md` e `INSTALL.md`.
4. Crea el archivo comprimido y su `.sha256`.

Windows debe compilarse en Windows: PyInstaller no hace compilación cruzada.
El icono del ejecutable (`.ico`) y de la ventana (`.png`) se genera desde
`assets/icon-source.jpeg` con `build/make_icon.py`. El paquete Linux incluye
`create_shortcut.sh`, que crea un acceso directo con el icono en el menú.

El primer arranque de una instalación limpia crea `data/` y aplica las
migraciones, pero **no inserta productos**.

## Comandos de mantenimiento

| Comando | Qué hace |
|---|---|
| `python -m app.cli init` | Crea `data/` y aplica las migraciones. |
| `python -m app.cli seed` | Carga 21 productos demo (idempotente). |
| `python -m app.cli list -q cafe` | Busca por nombre o SKU, sin distinguir acentos. |
| `python -m app.cli list --category 1 --limit 10` | Filtra por categoría. |
| `python -m app.cli adjust 3 -2 --reason adjustment --note "merma"` | Ajusta stock y deja auditoría. |
| `python -m app.cli movements 3` | Historial de movimientos del producto. |
| `python -m app.cli activate 3` | Reactiva un producto desactivado. |
| `python -m app.cli deactivate 3` | Desactiva un producto sin borrarlo. |
| `python -m app.cli rate` | Muestra la tasa vigente. |
| `python -m app.cli rate --refresh --history 10` | Consulta el BCV, guarda la tasa y muestra las últimas 10. |
| `python -m app.cli telegram` | Estado del token, chat dueño y pendientes. |
| `python -m app.cli telegram-setup` | Guarda el token del bot en `.env`. |
| `python -m app.cli pending` | Lista productos pendientes de aprobar. |
| `python -m app.bot` | Ejecuta solo el bot, sin la ventana. |

## Pruebas

```bash
.venv/bin/python -m pytest
```

196 pruebas cubren migraciones, conexiones por hilo, transacciones,
dinero/redondeo, CRUD, SKU, categorías, búsqueda FTS, auditoría de stock,
ventas (stock, descuentos, anulación, totales y reportes), tasas BCV,
imágenes, parseo del HTML del BCV, respaldo de tasa, utilidades de
fecha, bandeja de Telegram, parser de pies de foto, aprobación de pendientes,
limpieza de fotos huérfanas, redacción de tokens en registros, rutas
portables, guardado de `.env`, asistente de Telegram, verificación del
paquete portable y pruebas de humo de la interfaz (Qt offscreen).

## Estructura

```
inventario-local/
├─ main.py                     # arranque: lock, logging, QApplication, icono
├─ mistock.spec                # receta PyInstaller onedir
├─ INSTALL.md                  # guía para el usuario final
├─ assets/                     # icono fuente, icon.png e icon.ico
├─ build/                      # linux.sh, windows.bat, verificación y empaque
├─ app/
│  ├─ config.py                # .env, rutas portables, guardado del token
│  ├─ resources.py             # rutas en desarrollo y con PyInstaller
│  ├─ cli.py                   # verificación manual sin UI
│  ├─ bot/                     # bot de Telegram (handlers, parser, arranque)
│  ├─ core/                    # modelos, errores, validadores, dinero, fechas
│  ├─ db/
│  │  ├─ connection.py         # SQLite WAL, thread-local, transacciones
│  │  ├─ migrations.py         # PRAGMA user_version
│  │  ├─ migrations/           # 001_init, 002_telegram_pending, 003_sales
│  │  └─ repos/                # products, categories, settings, rates, pending, sales
│  ├─ services/
│  │  ├─ bcv.py                # cliente y parser de bcv.org.ve
│  │  ├─ rates.py              # consulta + guardado con respaldo
│  │  ├─ pending.py            # aprobar/rechazar capturas de Telegram
│  │  └─ images.py             # copia, redimensiona y miniaturas
│  ├─ workers/
│  │  ├─ bcv_worker.py         # consulta BCV en segundo plano (QThread)
│  │  └─ telegram_worker.py    # polling del bot en segundo plano
│  └─ ui/
│     ├─ main_window.py        # catálogo, búsqueda, acciones, tasa, bot
│     ├─ product_model.py      # modelo de tabla con fotos
│     ├─ pending_dialog.py     # aprobación de productos de Telegram
│     ├─ telegram_setup_dialog.py  # asistente de token sin terminal
│     ├─ dialogs.py            # producto, stock e historial de tasas
│     ├─ sales_dialogs.py      # nueva venta, historial, reportes y detalle
│     ├─ style.py              # hoja de estilos
│     └─ assets/               # iconos del estilo (marca del checkbox)
├─ tests/
├─ dist/                       # paquetes generados (ignorado por git)
└─ data/                       # base, imágenes, miniaturas, logs (ignorado por git)
```

## Decisiones de datos

- **Dinero:** precios en centavos enteros de USD (`price_usd_cents`);
  tasa BCV en micros (`rate_micros`, Bs/USD × 1.000.000). Cálculos con
  `Decimal` y redondeo `HALF_UP` a 2 decimales.
- **Fechas:** UTC (`datetime('now')`), formato `YYYY-MM-DD HH:MM:SS`.
- **Borrado:** lógico (`is_active = 0`) para conservar historial.
- **Stock:** cambia por `adjust_stock`/`set_stock` y por las ventas; cada
  cambio deja una fila en `stock_movements` (`sale` para ventas, `adjustment`
  para anulaciones y conteos).
- **Búsqueda:** FTS5 con `remove_diacritics 2`; orden alfabético español
  con la colación `SPANISH_NOCASE` registrada en cada conexión.
- **Imágenes:** una por producto. Se guardan rutas relativas a `data/` y una
  miniatura JPEG de 256 px; nunca se sirve la foto completa en la tabla.
- **Tasa BCV:** cada cambio inserta una fila nueva en `bcv_rates`; solo una
  tiene `is_current = 1`. La consulta automática usa origen `bcv`, la entrada
  manual `manual`; si el sitio falla se mantiene la última fila vigente. La
  fecha valor del BCV se guarda aparte de la fecha de consulta (`fetched_at`).
- **Telegram:** el bot usa polling (sin webhooks ni servidor externo). Cada
  captura se guarda en `telegram_inbox` con estado `pending`; la foto queda en
  `data/inbox/`. Al aprobar se crea el producto con `source='telegram'`, se
  importa la imagen y la captura pasa a `approved`. Rechazar la marca
  `rejected` y borra la foto temporal. `update_id` y `file_unique_id` evitan
  procesar dos veces el mismo mensaje. Los mensajes editados no se reprocesan
  (se responde con un aviso) y al arrancar se borran las fotos de `data/inbox/`
  con más de 24 h que ninguna captura reclama.
- **Configuración:** `.env` para secretos; tabla `settings` para opciones
  editables desde la UI y el chat dueño vinculado.

## Configuración

En la versión portable, usa **Telegram → Configurar bot…**: el token se
guarda en `.env`, junto al ejecutable (o en la carpeta de usuario si el
programa está en una ruta protegida).

Desde el código puedes copiar `.env.example` a `.env` o usar
`python -m app.cli telegram-setup`. El archivo `.env` no se versiona y
nunca debe incluirse en un paquete.

```bash
cp .env.example .env
```

Variables de Telegram:

| Variable | Obligatoria | Qué hace |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Sí | Token de @BotFather. Sin él, la app funciona pero el bot no arranca. |
| `TELEGRAM_OWNER_CHAT_ID` | No | Chat autorizado. Si se omite, el primer `/start` vincula el chat. |

Variables de la tasa BCV:

| Variable | Por defecto | Qué hace |
|---|---|---|
| `BCV_AUTO_REFRESH` | `1` | `0` desactiva la consulta automática. |
| `BCV_REFRESH_HOURS` | `6` | Horas entre consultas automáticas. |

La app también se puede abrir sin conexión: funciona con la última tasa
guardada y permite introducirla a mano.

## Siguiente fase

Fase 7: reportes avanzados y exportación (CSV/PDF), y más adelante la venta
desde Telegram. También quedan pendientes las correcciones de la 0.5.1 y la
tasa Euro del BCV junto con los paquetes `.deb` y AppImage de la 0.5.2.
