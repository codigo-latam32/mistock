"""Asistente para configurar el bot de Telegram sin usar la terminal.

En la versión portable no hay consola, así que este diálogo hace lo mismo
que ``python -m app.cli telegram-setup``: valida el token, lo guarda en
``data/telegram.env`` y permite reiniciar el bot.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from app.config import (
    save_telegram_settings,
    validate_chat_id,
    validate_telegram_token,
)

LOGGER = logging.getLogger(__name__)

BOTFATHER_URL = "https://t.me/BotFather"
USER_AGENT = "MiStock/0.6.1"


def check_bot_token(token: str, timeout: float = 12.0) -> str:
    """Consulta ``getMe`` y devuelve el usuario del bot.

    Los mensajes de error nunca incluyen la URL ni el token.
    """
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/getMe",
        headers={"User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 404):
            raise ValueError(
                "Telegram rechazó el token. Revisa que lo copiaste completo."
            ) from None
        raise ValueError(f"Telegram respondió HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ValueError(
            "No se pudo conectar con Telegram. Revisa tu conexión a internet."
        ) from None
    except json.JSONDecodeError:
        raise ValueError("Telegram devolvió una respuesta inesperada.") from None

    if not payload.get("ok"):
        raise ValueError(
            payload.get("description") or "Telegram rechazó el token."
        )
    return str(payload.get("result", {}).get("username") or "")


class _TokenCheckWorker(QThread):
    checked = Signal(bool, str)

    def __init__(self, token: str, parent=None) -> None:
        super().__init__(parent)
        self._token = token

    def run(self) -> None:
        try:
            username = check_bot_token(self._token)
        except ValueError as exc:
            self.checked.emit(False, str(exc))
        except Exception:  # noqa: BLE001 - jamás debe tumbar la ventana
            LOGGER.exception("Fallo inesperado al comprobar el token")
            self.checked.emit(
                False, "No se pudo comprobar el token. Inténtalo más tarde."
            )
        else:
            if username:
                self.checked.emit(True, f"Token válido. Bot: @{username}")
            else:
                self.checked.emit(True, "Token válido.")


class TelegramSetupDialog(QDialog):
    """Pide token y chat id, comprueba el bot y escribe ``data/telegram.env``."""

    def __init__(
        self,
        parent=None,
        *,
        token: str | None = None,
        owner_chat_id: int | None = None,
        data_dir: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Configurar bot de Telegram")
        self.setMinimumWidth(560)
        self._data_dir = data_dir
        self._checker: _TokenCheckWorker | None = None
        self.saved_token: str | None = None
        self.saved_chat_id: int | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        intro = QLabel(
            "MiStock puede recibir productos desde Telegram. El bot es tuyo: "
            "cada instalación usa su propio token y nadie más puede leerlo."
            "<br><br>"
            f"1. Abre <a href=\"{BOTFATHER_URL}\">@BotFather</a> en Telegram.<br>"
            "2. Envía <b>/newbot</b>, elige un nombre y copia el token.<br>"
            "3. Pégalo aquí y pulsa «Probar conexión».<br>"
            "4. Después envía <b>/start</b> al bot desde tu cuenta."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        intro.setOpenExternalLinks(False)
        intro.linkActivated.connect(
            lambda _url: QDesktopServices.openUrl(QUrl(BOTFATHER_URL))
        )
        layout.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(10)

        self.token_edit = QLineEdit(token or "")
        self.token_edit.setEchoMode(QLineEdit.Password)
        self.token_edit.setPlaceholderText("123456789:AAH...")
        self.token_edit.setClearButtonEnabled(True)
        form.addRow("Token del bot", self.token_edit)

        self.show_token = QCheckBox("Mostrar token")
        self.show_token.toggled.connect(self._toggle_token_visibility)
        form.addRow("", self.show_token)

        self.chat_edit = QLineEdit(
            str(owner_chat_id) if owner_chat_id is not None else ""
        )
        self.chat_edit.setPlaceholderText("Opcional; se vincula con /start")
        form.addRow("Chat id del dueño", self.chat_edit)

        layout.addLayout(form)

        hint = QLabel(
            "El chat id solo es necesario si quieres fijar el dueño ahora. "
            "Si lo dejas vacío, el primer chat que envíe <b>/start</b> queda "
            "vinculado. No compartas el token: quien lo tenga controla el bot."
        )
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.RichText)
        hint.setObjectName("hint")
        layout.addWidget(hint)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.buttons = QDialogButtonBox()
        self.save_button = self.buttons.addButton(
            "Guardar y reiniciar bot", QDialogButtonBox.AcceptRole
        )
        self.test_button = self.buttons.addButton(
            "Probar conexión", QDialogButtonBox.ActionRole
        )
        self.buttons.addButton(QDialogButtonBox.Cancel)
        self.save_button.setObjectName("primary")
        self.save_button.setEnabled(bool(token))
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        self.test_button.clicked.connect(self._test)
        layout.addWidget(self.buttons)

        self.token_edit.textChanged.connect(self._on_token_changed)
        self.token_edit.returnPressed.connect(self._test)

    # ------------------------------------------------------------ acciones
    def _on_token_changed(self, text: str) -> None:
        if self._checker is None:
            self.save_button.setEnabled(bool(text.strip()))

    def _toggle_token_visibility(self, visible: bool) -> None:
        self.token_edit.setEchoMode(
            QLineEdit.Normal if visible else QLineEdit.Password
        )

    def _set_status(self, text: str, *, error: bool = False) -> None:
        color = "#b91c1c" if error else "#1d4ed8"
        self.status_label.setStyleSheet(f"color: {color};")
        self.status_label.setText(text)

    def _reading(self) -> tuple[str, int | None]:
        token = validate_telegram_token(self.token_edit.text())
        chat_id = validate_chat_id(self.chat_edit.text())
        return token, chat_id

    def _test(self) -> None:
        if self._checker is not None:
            return
        try:
            token, _chat_id = self._reading()
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            self.token_edit.setFocus()
            return

        self._set_status("Comprobando con Telegram…")
        self.save_button.setEnabled(False)
        self.test_button.setEnabled(False)

        checker = _TokenCheckWorker(token, self)
        checker.checked.connect(self._on_checked)
        checker.finished.connect(self._on_checker_finished)
        self._checker = checker
        checker.start()

    def _on_checked(self, ok: bool, message: str) -> None:
        self._set_status(message, error=not ok)
        self.save_button.setEnabled(bool(self.token_edit.text().strip()))

    def _on_checker_finished(self) -> None:
        self.test_button.setEnabled(True)
        self._checker = None

    def _save(self) -> None:
        try:
            token, chat_id = self._reading()
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return

        try:
            env_path = save_telegram_settings(
                token,
                chat_id,
                clear_owner_if_empty=True,
                data_dir=self._data_dir,
            )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                "No se pudo guardar",
                f"No se pudo escribir la configuración:\n\n{exc}",
            )
            return

        self.saved_token = token
        self.saved_chat_id = chat_id
        LOGGER.info("Configuración de Telegram guardada en %s", env_path)
        self._stop_checker()
        self.accept()

    # ------------------------------------------------------------- cierre
    def _stop_checker(self) -> None:
        checker = self._checker
        if checker is None:
            return
        if checker.isRunning():
            checker.wait(2000)
            if checker.isRunning():
                checker.terminate()
                checker.wait(1000)
        self._checker = None

    def closeEvent(self, event) -> None:  # noqa: N802 - API de Qt
        self._stop_checker()
        super().closeEvent(event)

    def reject(self) -> None:
        self._stop_checker()
        super().reject()
