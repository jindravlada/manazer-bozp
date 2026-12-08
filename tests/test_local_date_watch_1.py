"""Centrální kontrola data bez změny systémových hodin."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="local-date-watch-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from PySide6.QtWidgets import QApplication, QDialog, QTableWidget, QTableWidgetItem

    from core.widgets.long_operation_runner import LongOperationRunner, LongOperationState
    from core.windows.main_window import MainWindow, _capture_table_selection, _restore_table_selection

PRAGUE = ZoneInfo("Europe/Prague")


class LocalDateWatch1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.window = MainWindow()
        cls.base = date(2026, 12, 7)
        cls.window._today_provider = lambda: cls.base
        cls.window._seen_date = cls.base
        cls.window._date_label.setText(cls.window._format_today_cs(cls.base))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.window.deleteLater()

    def setUp(self) -> None:
        self.window._today_provider = lambda: self.base
        self.window._seen_date = self.base
        self.window._date_label.setText(self.window._format_today_cs(self.base))
        self.window._date_refresh_pending = False
        self.window._date_refreshing = False
        self.calls: list[str] = []
        self._pages = []
        for key, page in self.window._page_widgets.items():
            self._pages.append((page, getattr(page, "refresh", None)))

            def _refresh(name=key):
                self.calls.append(name)

            page.refresh = _refresh

    def tearDown(self) -> None:
        for page, refresh in self._pages:
            if refresh is not None:
                page.refresh = refresh
            elif hasattr(page, "refresh"):
                del page.refresh

    def test_timer_is_one_minute(self) -> None:
        self.assertEqual(self.window._date_timer.interval(), 60_000)
        self.assertTrue(self.window._date_timer.isActive())

    def test_unchanged_date_does_not_refresh_modules(self) -> None:
        self.window._pulse_local_date()
        self.assertEqual(self.calls, [])
        self.assertIn("07.12.2026", self.window._date_label.text())

    def test_forward_and_backward_date_refreshes_only_visible_module(self) -> None:
        visible = self.window.current_page_widget()
        visible_key = next(
            key for key, page in self.window._page_widgets.items() if page is visible
        )
        self.window._today_provider = lambda: date(2026, 12, 9)
        self.window._pulse_local_date()
        self.assertEqual(self.calls, [visible_key])
        self.assertIn("09.12.2026", self.window._date_label.text())

        self.calls.clear()
        self.window._today_provider = lambda: date(2026, 12, 5)
        self.window._pulse_local_date()
        self.assertEqual(self.calls, [visible_key])
        self.assertIn("05.12.2026", self.window._date_label.text())
        self.assertEqual(len(self.calls), 1)

    def test_dialog_long_operation_and_dirty_form_defer_refresh(self) -> None:
        self.window._today_provider = lambda: date(2026, 12, 10)
        dialog = QDialog()
        dialog.show()
        self.window._pulse_local_date()
        self.assertEqual(self.calls, [])
        self.assertTrue(self.window._date_refresh_pending)
        dialog.close()
        self.window._pulse_local_date()
        self.assertEqual(len(self.calls), 1)

        self.calls.clear()
        self.window._today_provider = lambda: date(2026, 12, 11)
        runner = LongOperationRunner(self.window)
        runner._state = LongOperationState.RUNNING
        self.window._pulse_local_date()
        self.assertEqual(self.calls, [])
        runner._state = LongOperationState.IDLE
        self.window._pulse_local_date()
        self.assertEqual(len(self.calls), 1)

        self.calls.clear()
        settings = self.window._page_widgets["nastaveni"]
        original = settings.employer_has_unsaved_changes
        settings.employer_has_unsaved_changes = lambda: True
        self.window._today_provider = lambda: date(2026, 12, 12)
        try:
            self.window._pulse_local_date()
            self.assertEqual(self.calls, [])
            settings.employer_has_unsaved_changes = lambda: False
            self.window._pulse_local_date()
            self.assertEqual(len(self.calls), 1)
        finally:
            settings.employer_has_unsaved_changes = original

    def test_exam_lock_defers_until_unlock(self) -> None:
        self.window._today_provider = lambda: date(2026, 12, 13)
        self.window.set_electronic_exam_lock(True)
        self.window._pulse_local_date()
        self.assertEqual(self.calls, [])
        self.window.set_electronic_exam_lock(False)
        self.assertEqual(len(self.calls), 1)

    def test_selection_survives_reload(self) -> None:
        page = self.window.current_page_widget()
        table = QTableWidget(2, 1, page)
        table.setItem(0, 0, QTableWidgetItem("10"))
        table.setItem(1, 0, QTableWidgetItem("20"))
        table.selectRow(1)

        def refresh() -> None:
            table.clearSelection()

        page.refresh = refresh
        self.window._today_provider = lambda: date(2026, 12, 14)
        self.window._pulse_local_date()
        selected = [
            table.item(index.row(), 0).text()
            for index in table.selectionModel().selectedRows()
        ]
        self.assertEqual(selected, ["20"])
        captured = _capture_table_selection(page)
        self.assertTrue(any(token[1] == ("20",) for token in captured))
        table.clearSelection()
        _restore_table_selection(captured)
        table.deleteLater()

    def test_same_day_news_due_without_module_refresh(self) -> None:
        tab = self.window._page_widgets["agenda"].novinky_tab
        morning = datetime(2026, 12, 7, 8, 0, tzinfo=PRAGUE)
        tab._plan_aktivni = True
        tab._cas = lambda: morning
        tab._dalsi_kontrola = morning.replace(hour=9)
        tab.auto_check.blockSignals(True)
        tab.auto_check.setChecked(True)
        tab.auto_check.blockSignals(False)
        called: list[str] = []
        tab._tik = lambda: called.append("tik")
        tab.zkontroluj_splatnost()
        self.assertEqual(called, [])
        tab._cas = lambda: morning.replace(hour=9, minute=1)
        self.window._pulse_local_date()
        self.assertEqual(called, ["tik"])
        self.assertEqual(self.calls, [])
        tab._plan_aktivni = False
        tab._dalsi_kontrola = None
