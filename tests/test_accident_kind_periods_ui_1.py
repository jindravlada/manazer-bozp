"""Upozornění na druh úrazu sleduje neuložený návrh DPN a hospitalizace."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-kind-periods-ui-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        DPN_KIND_MISMATCH_MESSAGE,
    )
    from moduly.kniha_urazu.ui.accident_dialog import (
        KIND_MISMATCH_BACK_LABEL,
        KIND_MISMATCH_SAVE_LABEL,
        AccidentDialog,
    )

KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
KIND_SERIOUS = "závažný pracovní úraz (hospitalizace více než 5 po sobě jdoucích dnů)"


class KontrolaDruhuUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_neulozene_zmeny_aktualizuji_a_skryji_upozorneni(self) -> None:
        dialog = AccidentDialog()
        try:
            self._nastav(dialog, date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 3), KIND_UP_TO_3)
            self.assertTrue(self._label(dialog).isHidden())

            self._pridej_dpn(dialog, date(2026, 1, 10), date(2026, 1, 11))
            self.assertIn(DPN_KIND_MISMATCH_MESSAGE, self._label(dialog).text())

            dialog.tab_opakovane_dpn.table.selectRow(1)
            dialog.tab_opakovane_dpn.odstranit_button.click()
            self.app.processEvents()
            self.assertTrue(self._label(dialog).isHidden())

            dialog.tab_uraz_widget.druh_urazu.set_value(KIND_OVER_3)
            dialog.tab_uraz_widget.dpn_do.set_date_value(date(2026, 1, 20))
            self.app.processEvents()
            self.assertTrue(self._label(dialog).isHidden())

            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej_hospitalizaci(dialog, date(2026, 1, 1), date(2026, 1, 5))
            self.assertTrue(self._label(dialog).isHidden())

            dialog.tab_hospitalizace.table.selectRow(0)
            dialog.tab_hospitalizace.upravit_button.click()
            dialog.tab_hospitalizace.form_do.set_date_value(date(2026, 1, 6))
            dialog.tab_hospitalizace.potvrdit_button.click()
            self.app.processEvents()
            self.assertIn("trvala 6 kalendářních dnů", self._label(dialog).text())
            self.assertNotIn(DPN_KIND_MISMATCH_MESSAGE, self._label(dialog).text())

            dialog.tab_uraz_widget.druh_urazu.set_value(KIND_SERIOUS)
            self.app.processEvents()
            self.assertTrue(self._label(dialog).isHidden())

            dialog.tab_uraz_widget.druh_urazu.set_value(KIND_OVER_3)
            self.app.processEvents()
            self.assertIn("trvala 6 kalendářních dnů", self._label(dialog).text())

            dialog.tab_hospitalizace.table.selectRow(0)
            dialog.tab_hospitalizace.odstranit_button.click()
            self.app.processEvents()
            self.assertEqual(dialog.tab_uraz_widget.stav_hospitalizace.currentText(), "Ano")
            self.assertTrue(self._label(dialog).isHidden())
        finally:
            dialog.close()

    def test_probihajici_dpn_od_roku_2026_upozorni(self) -> None:
        dialog = AccidentDialog()
        try:
            zacatek = date.today() - timedelta(days=3)
            self._nastav(dialog, zacatek, zacatek, None, KIND_UP_TO_3)
            self.assertIn(DPN_KIND_MISMATCH_MESSAGE, self._label(dialog).text())
            self._obejdi(dialog)
            boxes = self._answer_kind_mismatch(save=False)
            with patch.object(QDialog, "accept", return_value=None) as accept:
                dialog.accept()
            accept.assert_not_called()
            self.assertEqual(len(boxes), 1)
            self.assertEqual(dialog.tab_uraz_widget.druh_urazu.value(), KIND_UP_TO_3)
        finally:
            dialog.close()

    def test_hospitalizace_neblokuje_ulozeni(self) -> None:
        dialog = AccidentDialog()
        try:
            self._nastav(dialog, date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 20), KIND_OVER_3)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej_hospitalizaci(dialog, date(2026, 1, 1), date(2026, 1, 6))
            self.assertIn("trvala 6 kalendářních dnů", self._label(dialog).text())
            self._obejdi(dialog)
            boxes = self._answer_kind_mismatch(save=True)
            with patch.object(QDialog, "accept", return_value=None) as accept:
                dialog.accept()
            accept.assert_called_once()
            self.assertEqual(len(boxes), 1)
            self.assertIn("trvala 6 kalendářních dnů", boxes[0].text())
            self.assertEqual(dialog.tab_uraz_widget.druh_urazu.value(), KIND_OVER_3)
        finally:
            dialog.close()

    def test_starsi_uraz_a_opakovana_dpn_v_roce_2026(self) -> None:
        dialog = AccidentDialog()
        try:
            self._nastav(
                dialog,
                date(2025, 12, 1),
                date(2025, 12, 1),
                date(2025, 12, 3),
                KIND_UP_TO_3,
            )
            self.assertTrue(self._label(dialog).isHidden())
            self._pridej_dpn(dialog, date(2026, 1, 5), date(2026, 1, 6))
            self.assertIn(DPN_KIND_MISMATCH_MESSAGE, self._label(dialog).text())

            dialog.tab_uraz_widget.druh_urazu.set_value(KIND_OVER_3)
            dialog.tab_uraz_widget.dpn_do.set_date_value(date(2025, 12, 20))
            self.app.processEvents()
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej_hospitalizaci(dialog, date(2025, 12, 1), date(2025, 12, 6))
            self.assertIn(
                "podle nařízení vlády č. 201/2010 Sb.",
                self._label(dialog).text(),
            )
            self.assertNotIn("322/2025", self._label(dialog).text())
        finally:
            dialog.close()

    def test_ano_bez_obdobi_a_nezjisteno_neupozorni(self) -> None:
        dialog = AccidentDialog()
        try:
            self._nastav(dialog, date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 10), KIND_OVER_3)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self.app.processEvents()
            self.assertTrue(self._label(dialog).isHidden())
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Nezjištěno")
            self.app.processEvents()
            self.assertTrue(self._label(dialog).isHidden())
        finally:
            dialog.close()

    def _nastav(self, dialog, uraz, dpn_od, dpn_do, druh) -> None:
        dialog.tab_podatel_widget.datum_zapisu.set_date_value(uraz)
        dialog.tab_uraz_widget.accident_date.set_date_iso(uraz.isoformat())
        dialog.tab_uraz_widget.druh_urazu.set_value(druh)
        dialog.tab_uraz_widget.dpn_od.set_date_value(dpn_od)
        dialog.tab_uraz_widget.dpn_do.set_date_value(dpn_do)
        self.app.processEvents()

    def _pridej_dpn(self, dialog, zahajeni, ukonceni) -> None:
        dialog.tab_opakovane_dpn.zahajit_pridavani()
        dialog.tab_opakovane_dpn.form_od.set_date_value(zahajeni)
        dialog.tab_opakovane_dpn.form_do.set_date_value(ukonceni)
        dialog.tab_opakovane_dpn.potvrdit_button.click()
        self.app.processEvents()

    def _pridej_hospitalizaci(self, dialog, zahajeni, ukonceni) -> None:
        dialog.tab_hospitalizace.zahajit_pridavani()
        dialog.tab_hospitalizace.form_od.set_date_value(zahajeni)
        dialog.tab_hospitalizace.form_do.set_date_value(ukonceni)
        dialog.tab_hospitalizace.potvrdit_button.click()
        self.app.processEvents()

    def _obejdi(self, dialog) -> None:
        for tab in (
            dialog.tab_podatel_widget,
            dialog.tab_zamestnanec_widget,
            dialog.tab_uraz_widget,
            dialog.tab_pracoviste_widget,
            dialog.tab_dalsi_widget,
            dialog.tab_svedci_widget,
        ):
            if hasattr(tab, "validate"):
                tab.validate = MagicMock(return_value=[])

    def _label(self, dialog):
        return dialog.tab_uraz_widget.dpn_kind_warning_label

    def _answer_kind_mismatch(self, *, save: bool):
        boxes: list[QMessageBox] = []

        def fake_exec(box):
            if KIND_MISMATCH_SAVE_LABEL not in {button.text() for button in box.buttons()}:
                return 0
            boxes.append(box)
            label = KIND_MISMATCH_SAVE_LABEL if save else KIND_MISMATCH_BACK_LABEL
            for button in box.buttons():
                if button.text() == label:
                    box._test_clicked = button
                    break
            return 0

        def fake_clicked(box):
            return getattr(box, "_test_clicked", None)

        exec_patch = patch.object(QMessageBox, "exec", fake_exec)
        clicked_patch = patch.object(QMessageBox, "clickedButton", fake_clicked)
        exec_patch.start()
        clicked_patch.start()
        self.addCleanup(exec_patch.stop)
        self.addCleanup(clicked_patch.stop)
        return boxes
