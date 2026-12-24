"""Gestor de conexiones SQLite.

Una conexion por hilo, tal como recomienda la documentacion de sqlite3.
La UI, el bot y el actualizador de tasa viven en hilos distintos y comparten
la misma base de datos sin pisarse gracias a WAL + busy_timeout.
"""

from __future__ import annotations

import sqlite3
import threading
import unicodedata
from contextlib import contextmanager
from functools import lru_cache
from itertools import count
from pathlib import Path
from typing import Iterator


@lru_cache(maxsize=4096)
def spanish_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    without_marks = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return without_marks.casefold()


# Se conserva el alias privado por compatibilidad con codigo existente.
_spanish_key = spanish_key


def _spanish_nocase(left: str, right: str) -> int:
    """Orden alfabetico espanol: 'Café' antes que 'Cafetera'."""
    key_left = spanish_key(left)
    key_right = spanish_key(right)
    return (key_left > key_right) - (key_left < key_right)


class Database:
    """Administra conexiones SQLite thread-local y transacciones."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._local = threading.local()
        self._lock = threading.Lock()
        self._connections: list[sqlite3.Connection] = []
        self._savepoints = count(1)

    def _new_connection(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            self.db_path,
            timeout=5.0,
            isolation_level=None,  # autocommit; las transacciones son explicitas
            check_same_thread=False,  # el acceso sigue siendo thread-local
        )
        conn.row_factory = sqlite3.Row
        conn.create_collation("SPANISH_NOCASE", _spanish_nocase)
        conn.create_function("SPANISH_KEY", 1, spanish_key, deterministic=True)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    def connection(self) -> sqlite3.Connection:
        """Devuelve la conexion del hilo actual, creandola si hace falta."""
        conn = getattr(self._local, "connection", None)
        if conn is None:
            conn = self._new_connection()
            self._local.connection = conn
            with self._lock:
                self._connections.append(conn)
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Transaccion de escritura. Anidar usa SAVEPOINT."""
        conn = self.connection()

        if conn.in_transaction:
            name = f"sp_{next(self._savepoints)}"
            conn.execute(f"SAVEPOINT {name}")
            try:
                yield conn
            except BaseException:
                conn.execute(f"ROLLBACK TO {name}")
                conn.execute(f"RELEASE {name}")
                raise
            else:
                conn.execute(f"RELEASE {name}")
            return

        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")

    def close(self) -> None:
        """Cierra todas las conexiones abiertas por esta instancia."""
        with self._lock:
            connections = list(self._connections)
            self._connections.clear()
        for conn in connections:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        self._local = threading.local()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
