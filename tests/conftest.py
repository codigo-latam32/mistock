from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from app.db.connection import Database
from app.db.migrations import apply_migrations
from app.db.repos.categories import CategoryRepo
from app.db.repos.products import ProductRepo
from app.db.repos.settings import SettingsRepo


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    apply_migrations(database)
    yield database
    database.close()


@pytest.fixture
def products(db) -> ProductRepo:
    return ProductRepo(db)


@pytest.fixture
def categories(db) -> CategoryRepo:
    return CategoryRepo(db)


@pytest.fixture
def settings(db) -> SettingsRepo:
    return SettingsRepo(db)
