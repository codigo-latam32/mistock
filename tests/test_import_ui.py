from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

import main as app_main
from app.config import Config
from app.core.errors import ImportDataError
from app.db.connection import Database
from app.db.migrations import apply_migrations
from app.db.repos.products import ProductRepo
from app.db.repos.settings import SettingsRepo
from app.services.importer import ImportResult
from app.ui import import_flow
from app.ui.import_flow import ask_import_source
from app.ui.main_window import MainWindow
from app.ui.welcome_dialog import WelcomeDialog


def _config(tmp_path: Path) -> Config:
    condition = Config(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "inventario.db",
        telegram_token=None,
        telegram_owner_chat_id=None,
        bcv_auto_refresh=False,
    )
    condition.ensure_dirs()
    return condition


def _make_source(tmp_path: Path, name: str = "viejo") -> Path:
    root = tmp_path / name
    data_dir = root / "data"
    data_dir.mkdir(parents=True)
    database = Database(data_dir / "inventario.db")
    try:
        apply_migrations(database)
        ProductRepo(database).create(
            name="Café Viejo", price_usd_cents=450, stock=2
        )
    finally:
        database.close()
    return root


def test_welcome_dialog_offers_both_buttons_and_create(qapp, tmp_path):
    dialog = WelcomeDialog(None, data_dir=tmp_path / "data")
    try:
        assert dialog.import_btn.text() == "Importar Inventario"
        assert dialog.create_btn.text() == "Crear Inventario"

        dialog.create_btn.click()

        assert dialog.action == "create"
        assert dialog.selected_folder is None
        assert dialog.result() == QDialog.DialogCode.Accepted
    finally:
        dialog.close()


def test_welcome_dialog_import_uses_selected_folder(qapp, tmp_path, monkeypatch):
    source = tmp_path / "elegida"
    monkeypatch.setattr(
        "app.ui.welcome_dialog.ask_import_source",
        lambda parent, data_dir: source,
    )
    dialog = WelcomeDialog(None, data_dir=tmp_path / "data")
    try:
        dialog.import_btn.click()

        assert dialog.action == "import"
        assert dialog.selected_folder == source
        assert dialog.result() == QDialog.DialogCode.Accepted
    finally:
        dialog.close()


def test_welcome_dialog_import_cancel_stays_open(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.ui.welcome_dialog.ask_import_source",
        lambda parent, data_dir: None,
    )
    dialog = WelcomeDialog(None, data_dir=tmp_path / "data")
    try:
        dialog.import_btn.click()

        assert dialog.action is None
        assert dialog.result() != QDialog.DialogCode.Accepted
    finally:
        dialog.close()


def test_welcome_dialog_closing_with_x_returns_rejected_without_action(
    qapp, tmp_path
):
    dialog = WelcomeDialog(None, data_dir=tmp_path / "data")
    try:
        dialog.reject()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert dialog.action is None
    finally:
        dialog.close()


def test_ask_import_source_shows_summary_and_confirms(
    qapp, tmp_path, monkeypatch
):
    source = _make_source(tmp_path)
    destination = tmp_path / "destino" / "data"
    selected = {"folder": str(source)}
    answers = {"value": QMessageBox.No}
    asked: list[str] = []
    warnings: list[str] = []

    monkeypatch.setattr(
        import_flow.QFileDialog,
        "getExistingDirectory",
        lambda *args, **kwargs: selected["folder"],
    )

    def fake_question(parent, title, text, *args, **kwargs):
        asked.append(text)
        return answers["value"]

    def fake_warning(parent, title, text, *args, **kwargs):
        warnings.append(text)
        return QMessageBox.Ok

    monkeypatch.setattr(import_flow.QMessageBox, "question", fake_question)
    monkeypatch.setattr(import_flow.QMessageBox, "warning", fake_warning)

    assert ask_import_source(None, destination, restart_note=True) is None
    assert warnings == []
    assert "Productos: 1" in asked[-1]
    assert "Versión del esquema: 5" in asked[-1]
    assert "se cerrará" in asked[-1]

    answers["value"] = QMessageBox.Yes
    assert ask_import_source(None, destination, restart_note=True) == source
    assert "se cerrará" in asked[-1]

    assert ask_import_source(None, destination, restart_note=False) == source
    assert "se cerrará" not in asked[-1]
    assert "Se respaldarán tus datos actuales" in asked[-1]

    empty_folder = tmp_path / "sin-base"
    empty_folder.mkdir()
    selected["folder"] = str(empty_folder)
    assert ask_import_source(None, destination) is None
    assert warnings and "No se encontró inventario.db" in warnings[-1]

    selected["folder"] = ""
    assert ask_import_source(None, destination) is None


def test_main_window_has_import_menu_entry_and_closes_after_confirm(
    qapp, db, tmp_path, monkeypatch
):
    config = _config(tmp_path)
    window = MainWindow(db, config)
    source = tmp_path / "origen"
    calls = []

    def fake_ask(parent, data_dir, *, restart_note=False):
        calls.append((parent, data_dir, restart_note))
        return source

    monkeypatch.setattr("app.ui.main_window.ask_import_source", fake_ask)
    try:
        file_menu = window.menuBar().actions()[0].menu()
        titles = [action.text() for action in file_menu.actions()]
        assert "Importar datos de otra instalación…" in titles

        window.show()
        window._import_data()

        assert calls == [(window, config.data_dir, True)]
        assert window.import_folder == source
        assert not window.isVisible()
    finally:
        window.close()


def test_main_window_cleans_old_orphan_inbox_on_startup(qapp, db, tmp_path):
    config = _config(tmp_path)
    inbox = config.data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    orphan = inbox / "abandonada.jpg"
    orphan.write_bytes(b"x")
    old = time.time() - 48 * 3600
    os.utime(orphan, (old, old))

    window = MainWindow(db, config)
    try:
        assert not orphan.exists()
    finally:
        window.close()


def _install_run_app_fakes(
    monkeypatch,
    *,
    welcome_results=None,
    window_import_folders=None,
    exit_codes=None,
    import_behavior=None,
):
    state = {
        "welcome_calls": [],
        "windows": [],
        "import_calls": [],
        "infos": [],
        "warnings": [],
        "load_config_calls": 0,
    }
    welcome_queue = list(welcome_results or [])
    folder_queue = list(window_import_folders or [])
    codes = list(exit_codes or [])

    class FakeWelcomeDialog:
        def __init__(self, parent, *, data_dir):
            self.parent = parent
            self.data_dir = data_dir
            self.action = None
            self.selected_folder = None
            state["welcome_calls"].append(self)

        def exec(self):
            entry = welcome_queue.pop(0)
            self.action = entry.get("action")
            self.selected_folder = entry.get("folder")
            return entry["result"]

    class FakeWindow:
        def __init__(self, db, config):
            self.db = db
            self.config = config
            self.shown = False
            self.deleted = False
            self.import_folder = folder_queue.pop(0) if folder_queue else None
            state["windows"].append(self)

        def show(self):
            self.shown = True

        def deleteLater(self):
            self.deleted = True

    def fake_import(folder, data_dir):
        state["import_calls"].append((Path(folder), Path(data_dir)))
        if import_behavior is not None:
            return import_behavior(folder, data_dir)
        backup = Path(data_dir) / "backups" / "import-fake"
        return ImportResult(
            source_data_dir=Path(folder) / "data",
            backup_dir=backup,
            schema_version=5,
            product_count=2,
            pending_count=0,
            sale_count=0,
            image_count=1,
            telegram_imported=False,
            warnings=(),
        )

    class FakeApplication:
        def exec(self):
            return codes.pop(0) if codes else 0

    def fake_info(parent, title, text, *args, **kwargs):
        state["infos"].append((title, text))
        return QMessageBox.Ok

    def fake_warning(parent, title, text, *args, **kwargs):
        state["warnings"].append((title, text))
        return QMessageBox.Ok

    monkeypatch.setattr(app_main, "WelcomeDialog", FakeWelcomeDialog)
    monkeypatch.setattr(app_main, "MainWindow", FakeWindow)
    monkeypatch.setattr(app_main, "import_inventory", fake_import)
    monkeypatch.setattr(app_main.QMessageBox, "information", fake_info)
    monkeypatch.setattr(app_main.QMessageBox, "warning", fake_warning)
    return state, FakeApplication()


def _reload_config_recorder(monkeypatch, config):
    calls = {"count": 0}

    def fake_load_config():
        calls["count"] += 1
        return config

    monkeypatch.setattr(app_main, "load_config", fake_load_config)
    return calls


def test_run_app_exits_when_welcome_closed_with_x(tmp_path, monkeypatch):
    config = _config(tmp_path)
    state, app = _install_run_app_fakes(
        monkeypatch,
        welcome_results=[
            {"result": QDialog.DialogCode.Rejected, "action": None}
        ],
    )

    code = app_main._run_app(config, app)

    assert code == 0
    assert len(state["welcome_calls"]) == 1
    assert state["welcome_calls"][0].data_dir == config.data_dir
    assert state["windows"] == []
    database = Database(config.db_path)
    try:
        assert SettingsRepo(database).get("welcome_done") is None
    finally:
        database.close()


def test_run_app_welcome_create_marks_done_and_opens_window(
    tmp_path, monkeypatch
):
    config = _config(tmp_path)
    state, app = _install_run_app_fakes(
        monkeypatch,
        welcome_results=[
            {"result": QDialog.DialogCode.Accepted, "action": "create"}
        ],
    )

    code = app_main._run_app(config, app)

    assert code == 0
    assert [window.shown for window in state["windows"]] == [True]
    assert state["windows"][0].deleted is True
    assert state["import_calls"] == []
    database = Database(config.db_path)
    try:
        assert SettingsRepo(database).get_bool("welcome_done") is True
    finally:
        database.close()


def test_run_app_skips_welcome_for_existing_catalog(tmp_path, monkeypatch):
    config = _config(tmp_path)
    database = Database(config.db_path)
    try:
        apply_migrations(database)
        ProductRepo(database).create(name="Existente", price_usd_cents=100)
    finally:
        database.close()
    state, app = _install_run_app_fakes(monkeypatch)

    code = app_main._run_app(config, app)

    assert code == 0
    assert state["welcome_calls"] == []
    assert [window.shown for window in state["windows"]] == [True]
    database = Database(config.db_path)
    try:
        assert SettingsRepo(database).get_bool("welcome_done") is True
    finally:
        database.close()


def test_run_app_welcome_import_marks_done_and_reopens(tmp_path, monkeypatch):
    config = _config(tmp_path)
    source = _make_source(tmp_path)
    state, app = _install_run_app_fakes(
        monkeypatch,
        welcome_results=[
            {
                "result": QDialog.DialogCode.Accepted,
                "action": "import",
                "folder": source,
            }
        ],
    )
    load_calls = _reload_config_recorder(monkeypatch, config)

    code = app_main._run_app(config, app)

    assert code == 0
    assert state["import_calls"] == [(source.resolve(), config.data_dir)]
    assert len(state["welcome_calls"]) == 1
    assert len(state["windows"]) == 1
    assert state["infos"] and "Se importaron 2 productos" in state["infos"][0][1]
    assert load_calls["count"] == 1
    database = Database(config.db_path)
    try:
        assert SettingsRepo(database).get_bool("welcome_done") is True
    finally:
        database.close()


def test_run_app_welcome_import_failure_shows_welcome_again(
    tmp_path, monkeypatch
):
    config = _config(tmp_path)
    source = _make_source(tmp_path)
    state, app = _install_run_app_fakes(
        monkeypatch,
        welcome_results=[
            {
                "result": QDialog.DialogCode.Accepted,
                "action": "import",
                "folder": source,
            },
            {"result": QDialog.DialogCode.Accepted, "action": "create"},
        ],
        import_behavior=lambda folder, data_dir: (_ for _ in ()).throw(
            ImportDataError("base dañada")
        ),
    )

    code = app_main._run_app(config, app)

    assert code == 0
    assert len(state["welcome_calls"]) == 2
    assert state["warnings"] and "base dañada" in state["warnings"][0][1]
    assert state["infos"] == []
    assert len(state["windows"]) == 1


def test_run_app_menu_import_imports_and_reopens_window(tmp_path, monkeypatch):
    config = _config(tmp_path)
    database = Database(config.db_path)
    try:
        apply_migrations(database)
        SettingsRepo(database).set("welcome_done", "1")
    finally:
        database.close()
    source = _make_source(tmp_path)
    state, app = _install_run_app_fakes(
        monkeypatch,
        window_import_folders=[source, None],
        exit_codes=[0, 0],
    )
    load_calls = _reload_config_recorder(monkeypatch, config)

    code = app_main._run_app(config, app)

    assert code == 0
    assert len(state["windows"]) == 2
    assert all(window.shown for window in state["windows"])
    assert all(window.deleted for window in state["windows"])
    assert state["import_calls"] == [(source.resolve(), config.data_dir)]
    assert state["infos"] and "Se importaron 2 productos" in state["infos"][0][1]
    assert load_calls["count"] == 1


def test_run_app_menu_import_failure_reopens_old_data(tmp_path, monkeypatch):
    config = _config(tmp_path)
    database = Database(config.db_path)
    try:
        apply_migrations(database)
        SettingsRepo(database).set("welcome_done", "1")
        ProductRepo(database).create(name="Viejo", price_usd_cents=100)
    finally:
        database.close()
    source = _make_source(tmp_path)
    state, app = _install_run_app_fakes(
        monkeypatch,
        window_import_folders=[source, None],
        exit_codes=[0, 0],
        import_behavior=lambda folder, data_dir: (_ for _ in ()).throw(
            ImportDataError("fallo al importar")
        ),
    )

    code = app_main._run_app(config, app)

    assert code == 0
    assert len(state["windows"]) == 2
    assert state["warnings"] and "fallo al importar" in state["warnings"][0][1]
    assert state["infos"] == []
