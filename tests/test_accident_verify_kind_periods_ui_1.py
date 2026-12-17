"""Neuložený návrh v editoru nemění automatický úkol ověření druhu."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="verify-kind-periods-ui-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.shared.constants import ENTITY_ACCIDENT
    from moduly.kniha_urazu.sluzby.accident_service import (
        accident_service,
        is_verify_accident_kind_task_title,
    )
    from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
    from moduly.ukoly.sluzby.task_service import task_service

KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
_PROMPT = "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close"


class UkolOvereniEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_zahozeni_navrhu_ukol_necha(self) -> None:
        dnes = date.today()
        saved = accident_service.create_accident(
            year=dnes.year,
            jmeno_prijmeni="Jan Novák",
            accident_date=dnes,
            dpn_od=dnes,
            dpn_do=dnes,
            druh_urazu=KIND_UP_TO_3,
        )
        puvodni = self._ukoly(saved.id)
        self.assertEqual(len(puvodni), 1)
        popis = puvodni[0].description
        self.assertTrue(puvodni[0].completed)

        dialog = AccidentDialog(
            accident=accident_service.get_by_id(saved.id),
            on_persist=lambda data: accident_service.update_accident(saved.id, **data) is not None,
        )
        dialog.show()
        self.app.processEvents()
        try:
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            dialog.tab_hospitalizace.zahajit_pridavani()
            dialog.tab_hospitalizace.form_od.set_date_value(dnes)
            dialog.tab_hospitalizace.form_do.set_date_value(dnes)
            dialog.tab_hospitalizace.potvrdit_button.click()
            self.app.processEvents()
            with patch(_PROMPT, return_value="discard"):
                dialog.close()
            self.app.processEvents()
        finally:
            dialog.deleteLater()
            self.app.processEvents()

        ukoly = self._ukoly(saved.id)
        self.assertEqual(len(ukoly), 1)
        self.assertEqual(ukoly[0].id, puvodni[0].id)
        self.assertEqual(ukoly[0].description, popis)
        self.assertTrue(ukoly[0].completed)
        self.assertEqual(
            accident_service.get_by_id(saved.id).stav_hospitalizace,
            "Nezjištěno",
        )

    def _ukoly(self, accident_id: int) -> list:
        return [
            task
            for task in task_service.list_by_source(ENTITY_ACCIDENT, accident_id)
            if is_verify_accident_kind_task_title(task.title or "")
        ]
