# Instalar MiStock

MiStock es una aplicación de escritorio para llevar el inventario de una
tienda. Funciona **sin servidores, sin cuentas y sin instalar Python**: todo
vive en una carpeta y los datos se guardan en el mismo equipo.

Esta guía es para la **versión portable** (carpeta comprimida). Si vas a
ejecutar MiStock desde el código fuente, usa el `README.md`.

---

## Descargar

| Sistema | Paquete |
|---|---|
| Windows 10/11 (64 bits) | [MiStock-windows-x64.zip](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-windows-x64.zip) |
| Linux (64 bits) | [MiStock-linux-x86_64.tar.gz](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-linux-x86_64.tar.gz) |

[Todas las versiones](https://github.com/codigo-latam32/mistock/releases) ·
[SHA-256 Windows](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-windows-x64.zip.sha256) ·
[SHA-256 Linux](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-linux-x86_64.tar.gz.sha256)

---

## 1. Requisitos

| | Mínimo | Recomendado |
|---|---|---|
| Sistema | Windows 10 (64 bits) · Linux de 64 bits | Windows 11 · Debian 12 / Ubuntu 22.04 o similar |
| Procesador | Cualquier x86_64 de los últimos ~10 años | Dos núcleos a 2 GHz o mejor |
| Memoria RAM | 2 GB en el equipo (MiStock usa ~170 MB) | 4 GB |
| Disco libre | 1 GB | 2–4 GB si guardas muchas fotos |
| Pantalla | 1024 × 600 | 1366 × 768 o superior |
| Internet | Opcional | Recomendado (tasa BCV y Telegram) |

No necesita tarjeta gráfica dedicada, permisos de administrador ni conexión
permanente. Con 1.000 productos y fotos, la carpeta `data/` ronda los
100–300 MB.

En Linux, el paquete portable requiere **glibc 2.35 o superior**
(Ubuntu 22.04+, Debian 12+ y derivados).

---

## 2. Instalar en Windows

1. Descarga [MiStock-windows-x64.zip](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-windows-x64.zip)
   y su archivo [`.sha256`](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-windows-x64.zip.sha256).
2. Descomprime el ZIP en una carpeta tuya, por ejemplo:
   `C:\MiStock` o `D:\Programas\MiStock`.
   - **No** lo ejecutes desde dentro del ZIP.
   - Evita `C:\Program Files` si no tienes permisos de escritura.
3. Abre la carpeta y ejecuta **`MiStock.exe`**.
4. La primera vez, Windows puede mostrar el aviso de SmartScreen
   («Windows protegió tu PC»). Es normal en programas sin firma comercial:
   pulsa **Más información → Ejecutar de todas formas**.

Puedes crear un acceso directo: clic derecho en `MiStock.exe` →
**Enviar a → Escritorio (crear acceso directo)**. El icono de MiStock se
aplica automáticamente.

---

## 3. Instalar en Linux

1. Descarga [MiStock-linux-x86_64.tar.gz](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-linux-x86_64.tar.gz)
   y su [`.sha256`](https://github.com/codigo-latam32/mistock/releases/latest/download/MiStock-linux-x86_64.tar.gz.sha256).
2. Extrae el archivo:

   ```bash
   tar -xzf MiStock-linux-x86_64.tar.gz
   cd MiStock
   ```

3. Ejecuta:

   ```bash
   ./MiStock
   ```

   Si aparece «Permiso denegado»:

   ```bash
   chmod +x MiStock
   ./MiStock
   ```

4. Para crear un acceso directo con icono en el menú de aplicaciones:

   ```bash
   ./create_shortcut.sh
   ```

   El icono está en `assets/icon.png`.

### Librerías del sistema (solo si no abre)

La versión portable incluye Qt, pero usa librerías básicas del sistema. En
Debian/Ubuntu/antiX:

```bash
sudo apt install libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0 \
  libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
  libxcb-render-util0 libxcb-shape0 libxcb-xinerama0
```

En distribuciones con Wayland, si la ventana no aparece, prueba:

```bash
QT_QPA_PLATFORM=xcb ./MiStock
```

---

## 4. Primer arranque

Al abrir MiStock por primera vez:

1. Se crea sola la carpeta **`data/`** junto al programa.
2. Aparece la ventana de **bienvenida** con dos botones:
   - **«Importar Inventario»**: si ya usabas una versión anterior de
     MiStock en este u otro equipo. Elige la carpeta de la instalación
     antigua (la que contiene `data/`) o directamente su carpeta `data/`.
     MiStock revisa la base, muestra un resumen (productos, pendientes,
     ventas, imágenes y configuración de Telegram) y pide confirmación.
     Antes de cambiar nada guarda un respaldo de tus datos actuales en
     `data/backups/import-FECHA/`; luego copia la base, las fotos y el
     token/chat de Telegram, cierra la ventana y la reabre con el
     inventario importado. Si algo falla, los datos anteriores quedan
     intactos. La instalación antigua no se modifica.
   - **«Crear Inventario»**: para empezar de cero. El catálogo aparece
     **vacío**: no incluye productos de demostración.
   Si cierras la bienvenida con la **X**, MiStock se cierra sin cambios y la
   volverá a mostrar en el próximo arranque.
3. Si elegiste crear, pulsa **«Nuevo producto»** (`Ctrl+N`) y carga tu primer
   artículo con nombre, precio en USD, stock y, si quieres, una foto.
4. La tasa BCV se consulta automáticamente. Si no hay internet, la columna
   Bs muestra «—» y puedes fijarla a mano en **«Tasa BCV → Cambiar tasa
   manualmente»**.
5. Para vender, pulsa **«Vender»** (`F7`), añade productos al carrito y
   registra la venta: el stock baja solo. En **«Ventas → Historial y
   reportes»** (`F8`) ves totales por período, los más vendidos y puedes
   anular una venta (devuelve el stock).

También puedes importar datos más adelante desde **Archivo → Importar datos
de otra instalación…**; la ventana se cierra, se hace la importación con
respaldo y se reabre automáticamente. Los archivos importados se migran solos
a la versión actual.

Los datos se guardan en:

```
MiStock/
├─ MiStock(.exe)
├─ assets/
├─ data/
│  ├─ inventario.db      ← productos, stock, ventas, tasas, pendientes
│  ├─ telegram.env       ← token y chat del bot (permisos 600)
│  ├─ images/            ← fotos originales
│  ├─ thumbs/            ← miniaturas
│  ├─ inbox/             ← fotos temporales de Telegram
│  ├─ backups/           ← respaldos automáticos de importaciones
│  └─ logs/app.log       ← registro de la aplicación
└─ ...
```

> Si instalas MiStock en una carpeta protegida (por ejemplo
> `C:\Program Files`), la aplicación usará una carpeta escribible del
> usuario (`%APPDATA%\MiStock` o `~/.mistock`). Para que sea realmente
> portable, usa una carpeta normal.

---

## 5. Configurar el bot de Telegram (opcional)

El bot permite enviar productos desde el teléfono; quedan **pendientes**
hasta aprobarlos en la PC. Cada instalación debe tener **su propio bot**.

1. En Telegram, abre **@BotFather** y envía `/newbot`.
2. Elige un nombre y un usuario que termine en `bot`.
3. Copia el **token** que te entrega (parece
   `123456789:AAH...`). No lo compartas con nadie.
4. En MiStock abre **Telegram → Configurar bot…**, pega el token y pulsa
   **Probar conexión**.
5. Pulsa **Guardar y reiniciar bot**. El token queda en
   `data/telegram.env` con permisos restringidos, nunca en la base de datos.
   Si vienes de una versión anterior con el token en `.env`, se migra solo a
   `data/telegram.env` al arrancar (el `.env` no se borra si tiene otras
   variables).
6. Desde tu cuenta de Telegram, envía **`/start`** al bot. El primer chat
   que lo haga queda vinculado como dueño.
7. Prueba con `/nuevo` o envía una foto con el pie:
   `Nombre | Precio | Stock | Categoría`.

Importante:

- El bot **solo recibe mensajes mientras MiStock está abierto** y el equipo
  encendido. No es un servidor.
- **No ejecutes dos copias** de MiStock con el mismo token: Telegram solo
  permite un poller y una de las dos se desconecta.
- MiStock solo responde al chat del dueño. Si cambias de cuenta, vuelve a
  configurar el chat o envía `/start` desde la nueva.
- Si el token se filtró, usa `/revoke` en @BotFather y configura el nuevo
  token en MiStock.

---

## 6. Copias de seguridad y traslado

La copia de seguridad es **copiar la carpeta `data/`**.

1. Cierra MiStock.
2. Copia `data/` a un pendrive, disco externo o nube.
3. Para restaurar, devuelve esa carpeta junto al ejecutable.

Para pasar el inventario a otro equipo: instala MiStock allí y copia tu
`data/` en la nueva instalación, o abre MiStock en el equipo nuevo y elige
**«Importar Inventario»** en la bienvenida apuntando a la carpeta de la
instalación antigua.

Ten en cuenta que `data/telegram.env` guarda el token del bot: trata la
carpeta `data/` como privada y no la compartas.

No copies `data/` con MiStock abierto: la base puede quedar a medias.

---

## 7. Actualizar MiStock

1. Cierra MiStock.
2. Descarga la nueva versión y descomprímela en otra carpeta.
3. Elige una de estas dos formas:
   - Abre el nuevo `MiStock` y en la bienvenida pulsa **«Importar
     Inventario»**, seleccionando la carpeta de tu instalación anterior
     (la que tiene `data/`). Se respalda lo que haya, se copian base, fotos
     y configuración de Telegram, y la ventana se reabre con todo listo.
   - O copia manualmente tu carpeta **`data/`** antigua dentro de la nueva
     instalación (reemplazando la nueva, que estará vacía).
4. Las migraciones de la base se aplican solas al abrir.

Nunca borres `data/` al actualizar: ahí está todo tu inventario.

---

## 8. Desinstalar

1. Cierra MiStock.
2. Si quieres conservar el inventario, copia antes `data/`.
3. Borra la carpeta de MiStock.

No se escribe nada en el registro de Windows ni se instalan servicios.

---

## 9. Problemas frecuentes

| Síntoma | Solución |
|---|---|
| «Ya hay otra instancia abierta» | Cierra la otra ventana de MiStock. Solo puede haber una. |
| El bot no responde | Comprueba que MiStock esté abierto, el token guardado y que hayas enviado `/start` desde tu cuenta. |
| «Sin tasa» en la columna Bs | Sin internet o BCV no responde. Usa una tasa manual o espera a la próxima consulta. |
| La ventana no abre en Linux | Instala las librerías del punto 3 y prueba `QT_QPA_PLATFORM=xcb ./MiStock`. |
| Windows muestra SmartScreen | Es normal sin firma comercial: «Más información → Ejecutar de todas formas». |
| El antivirus marca el `.exe` | Falso positivo habitual en ejecutables PyInstaller. Verifica el SHA-256 y añade una exclusión. |
| Los datos no aparecen tras mover la carpeta | La carpeta `data/` debe estar junto al ejecutable (o en la carpeta de usuario indicada en el punto 4). |
| Olvidé el token | Crea otro bot con @BotFather o usa `/token` en @BotFather y vuelve a configurarlo en MiStock. |
| La importación falla | Comprueba que la carpeta elegida sea la de una instalación de MiStock (con `data/inventario.db`) y que no sea la misma carpeta de datos actual. El mensaje indica el motivo y no se cambia nada. |

---

## 10. Verificar la descarga

Cada archivo incluye un `.sha256`. En Linux:

```bash
sha256sum -c MiStock-linux-x86_64.tar.gz.sha256
```

En Windows (PowerShell):

```powershell
Get-FileHash .\MiStock-windows-x64.zip -Algorithm SHA256
```

El valor debe coincidir con el publicado junto a la descarga.
