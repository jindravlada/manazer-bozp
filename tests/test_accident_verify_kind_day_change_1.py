"""Změna kalendářního dne bez restartu rozpozná nesoulad prvotní DPN."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="verify-kind-day-change-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from PySide6.QtWidgets import QApplication

    from core.shared.constants import ENTITY_ACCIDENT
    from core.shared.working_days import add_czech_workdays
    from core.windows.main_window import MainWindow
    from moduly.kniha_urazu.sluzby.accident_service import (
        accident_service,
        is_verify_accident_kind_task_title,
    )
    from moduly.ukoly.sluzby.task_service import task_service

KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"


class ZmenaDneOvereniDruhuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_posun_dne_aktivuje_ukol_prvotni_dpn(self) -> None:
        dnes = date.today()
        zacatek = dnes - timedelta(days=2)
        saved = accident_service.create_accident(
            year=dnes.year,
            jmeno_prijmeni="Prvotní DPN",
            accident_date=zacatek,
            dpn_od=zacatek,
            druh_urazu=KIND_UP_TO_3,
        )
        puvodni = self._ukoly(saved.id)[0]
        self.assertEqual(puvodni.priority, "Normální")
        preventivni_termin = puvodni.due_date

        window = MainWindow()
        try:
            window._today_provider = lambda: dnes
            window._seen_date = dnes
            zitra = dnes + timedelta(days=1)
            window._today_provider = lambda: zitra
            window._pulse_local_date()
            po_dni = self._ukoly(saved.id)[0]
            self.assertEqual(po_dni.id, puvodni.id)
            self.assertEqual(po_dni.priority, "Vysoká")
            self.assertEqual(po_dni.due_date, add_czech_workdays(zitra, 1))
            self.assertEqual(preventivni_termin, zacatek + timedelta(days=5))
            self.assertIn("trvá 4 kalendářních dnů", po_dni.description)
            self.assertFalse(po_dni.completed)

            task_service.mark_completed(po_dni.id)
            pozitri = zitra + timedelta(days=1)
            window._today_provider = lambda: pozitri
            window._pulse_local_date()
            po_rucnim = self._ukoly(saved.id)[0]
            self.assertEqual(po_rucnim.id, puvodni.id)
            self.assertFalse(po_rucnim.completed)
            self.assertEqual(po_rucnim.due_date, po_dni.due_date)
            self.assertEqual(po_rucnim.priority, "Vysoká")
        finally:
            window.deleteLater()
            self.app.processEvents()

    def _ukoly(self, accident_id: int) -> list:
        return [
            task
            for task in task_service.list_by_source(ENTITY_ACCIDENT, accident_id)
            if is_verify_accident_kind_task_title(task.title or "")
        ]
