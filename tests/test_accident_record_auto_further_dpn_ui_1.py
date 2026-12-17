"""Náhled změny dalšího období DPN a zobrazení vzniklé aktualizace."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-auto-further-dpn-ui-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.nahled_dalsi_dpn import sestavit_nahled, zobraz_nahled
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog


class RecordAutoFurtherDpnPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_vznik_a_dalsi_oprava_zustanou_v_jedne_aktualizaci(self) -> None:
        with (
            self._nastaveni(),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            panel, okno = sestavit_nahled()
            panel._od_obdobi.set_date_value(date(2026, 4, 1))
            panel._do_obdobi.set_date_value(date(2026, 4, 10))
            panel._pridat()
            panel._ulozit()
            self._app.processEvents()

            blok = next(
                blok for blok in okno.nahled_bloky if blok.oznaceni() == "Aktualizace č. 1"
            )
            text = blok.findChildren(QLabel, "RecordUpdateReason")[0].text()
            self.assertIn(
                "Důvod: Vznikla další pracovní neschopnost od 1. 4. 2026 do 10. 4. 2026.",
                text,
            )
            self.assertNotIn("č.", text.split("Důvod: ", 1)[-1])
            self.assertEqual(okno.accident.druh_urazu, "závažný pracovní úraz")

            panel._seznam.setCurrentRow(0)
            panel._do_obdobi.set_date_value(date(2026, 4, 15))
            panel._upravit()
            panel._ulozit()
            self._app.processEvents()
            blok = next(
                blok for blok in okno.nahled_bloky if blok.oznaceni() == "Aktualizace č. 1"
            )
            text = blok.findChildren(QLabel, "RecordUpdateReason")[0].text()
            self.assertIn(
                "Důvod: Vznikla další pracovní neschopnost od 1. 4. 2026 do 15. 4. 2026.",
                text,
            )
            self.assertNotIn("z 10. 4. 2026", text)
            self.assertEqual(
                [
                    blok.oznaceni()
                    for blok in okno.nahled_bloky
                    if blok.oznaceni().startswith("Aktualizace")
                ],
                ["Aktualizace č. 1"],
            )
            okno.close()
            panel.close()

    def test_administrace_je_maximalizovana_a_panel_je_posuvny(self) -> None:
        with self._nastaveni():
            panel, okno = sestavit_nahled()
            zobraz_nahled(panel, okno)
            self._app.processEvents()

            self.assertTrue(okno.isMaximized())
            self.assertIn("Administrace úrazu", okno.windowTitle())
            self.assertIsNone(panel.parent())
            self.assertTrue(panel.windowFlags() & Qt.WindowType.Window)
            self.assertFalse(panel.windowFlags() & Qt.WindowType.FramelessWindowHint)
            uvod = panel.findChild(QLabel, "PreviewFurtherDpnIntro")
            self.assertGreaterEqual(uvod.height(), uvod.heightForWidth(uvod.width()))
            self.assertGreaterEqual(panel.width(), 640)
            oblast = self._app.primaryScreen().availableGeometry()
            ramec = panel.frameGeometry()
            self.assertLessEqual(ramec.right(), oblast.right() + 2)
            self.assertLessEqual(ramec.bottom(), oblast.bottom() + 2)
            self.assertGreaterEqual(ramec.right(), oblast.right() - 24)
            self.assertGreaterEqual(ramec.bottom(), oblast.bottom() - 24)
            okno.close()
            panel.close()

    def _nastaveni(self):
        stack = ExitStack()
        for modul in (
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
            "moduly.kniha_urazu.sluzby.accident_record_version_service",
        ):
            stack.enter_context(
                patch.multiple(
                    modul,
                    employer_union_organization_active=lambda: True,
                    employer_bozp_representative_active=lambda: False,
                )
            )
        return stack


if __name__ == "__main__":
    unittest.main()
