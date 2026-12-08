"""Obnova sdíleného úložiště po migračním testu.

Migrační test dočasně přesměruje domovský adresář, znovu načte singleton
úložiště a nechá engine na ručně složené databázi. Po testu se musí vrátit
původní singleton, připojení i přesměrování, a to i když test selže.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from unittest.mock import patch


class MigrationStorageRedirect:
    """Přesměrování úložiště na dobu jednoho testu s povinnou obnovou."""

    def __init__(self, home: Path) -> None:
        self.home = Path(home)
        self._patch = None
        self._previous = None
        self._storage_module = None
        self._session_module = None
        self._opened = False

    def open(self) -> MigrationStorageRedirect:
        import core.database.session as session_module
        import core.services.storage_service as storage_module

        self._storage_module = storage_module
        self._session_module = session_module
        self._previous = storage_module.storage_service
        self._patch = patch.object(Path, "home", return_value=self.home)
        self._patch.start()
        self._opened = True
        try:
            importlib.reload(storage_module)
            storage_module.storage_service.ensure_structure()
            importlib.reload(session_module)
            session_module.reconfigure_database_engine(force=True)
        except Exception:
            self.restore()
            raise
        return self

    def restore(self) -> None:
        if not self._opened:
            return
        self._opened = False
        patcher = self._patch
        self._patch = None
        try:
            if patcher is not None:
                patcher.stop()
        finally:
            if self._storage_module is not None and self._previous is not None:
                self._storage_module.storage_service = self._previous
            if self._session_module is not None:
                self._session_module.reconfigure_database_engine(force=True)

    @property
    def database_path(self) -> Path:
        return self._storage_module.storage_service.database_path

    @property
    def base(self) -> Path:
        return self._storage_module.storage_service.base
