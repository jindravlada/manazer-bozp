"""Viditelnost obsahových panelů pracovní plochy."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QPushButton

_TMP = Path(tempfile.mkdtemp())

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.dashboard.viditelnost_panelu import (
        PANELY_PRACOVNI_PLOCHY,
        nacti_viditelnost_panelu,
        smaz_viditelnost_panelu,
        uloz_viditelnost_panelu,
        vychozi_viditelnost_panelu,
    )
    from core.dashboard.widget_exam_retraining import is_testy_module_enabled
    from moduly.dashboard.ui.dashboard_page import DashboardPage
    from moduly.dashboard.ui.nastaveni_plochy_dialog import NastaveniPlochyDialog


class ViditelnostPaneluTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        smaz_viditelnost_panelu()

    def test_chybejici_klic_necha_vsechny_panely_viditelne(self) -> None:
        self.assertEqual(nacti_viditelnost_panelu(), vychozi_viditelnost_panelu())
        page = DashboardPage()
        for klic, widget in page._panely_obsahu():
            if klic == "zkousky" and not is_testy_module_enabled():
                self.assertTrue(widget.isHidden(), klic)
            else:
                self.assertFalse(widget.isHidden(), klic)
        self.assertFalse(page.header.isHidden())
        self.assertFalse(page.settings_button.isHidden())
        self.assertEqual(page.settings_button.text(), "Nastavení pracovní plochy")
        self.assertFalse(page.settings_button.icon().isNull())
        page.resize(1100, 760)
        page.show()
        for _ in range(12):
            QApplication.processEvents()
        button = page.settings_button
        self.assertGreaterEqual(button.width(), button.sizeHint().width())
        self.assertLessEqual(button.geometry().bottom(), page.header.height())
        title = page._header_title
        need = QFontMetrics(title.font()).horizontalAdvance(title.text())
        self.assertGreaterEqual(title.width() + 1, need)
        page.deleteLater()

    def test_potvrzeni_skryje_vybrane_panely_a_volba_prezije_novou_stranku(self) -> None:
        page = DashboardPage()

        def exec_ok(dialog) -> QDialog.DialogCode:
            dialog.checkboxes["statistiky"].setChecked(False)
            dialog.checkboxes["kontroly"].setChecked(False)
            self.assertTrue(dialog.checkboxes["nadchazejici"].isChecked())
            return QDialog.DialogCode.Accepted

        with patch.object(NastaveniPlochyDialog, "exec", exec_ok):
            page.settings_button.click()

        self.assertTrue(page.stats.isHidden())
        self.assertTrue(page.controls.isHidden())
        self.assertFalse(page.upcoming.isHidden())
        self.assertFalse(page.accident_duties.isHidden())
        self.assertFalse(page.calendar.isHidden())
        ulozene = nacti_viditelnost_panelu()
        self.assertFalse(ulozene["statistiky"])
        self.assertFalse(ulozene["kontroly"])
        self.assertTrue(ulozene["urazy"])
        soubor = storage_module.storage_service.config_dir / "rozhrani.ini"
        self.assertTrue(soubor.is_file())

        page2 = DashboardPage()
        self.assertTrue(page2.stats.isHidden())
        self.assertTrue(page2.controls.isHidden())
        self.assertFalse(page2.upcoming.isHidden())
        page.deleteLater()
        page2.deleteLater()

    def test_zruseni_dialogu_plochu_ani_soubor_nemeni(self) -> None:
        page = DashboardPage()

        def exec_zrusit(dialog) -> QDialog.DialogCode:
            dialog.checkboxes["statistiky"].setChecked(False)
            return QDialog.DialogCode.Rejected

        with patch.object(NastaveniPlochyDialog, "exec", exec_zrusit):
            page.settings_button.click()

        self.assertFalse(page.stats.isHidden())
        self.assertTrue(nacti_viditelnost_panelu()["statistiky"])
        page.deleteLater()

    def test_obnoveni_vychoziho_zapise_az_po_potvrzeni(self) -> None:
        skryte = vychozi_viditelnost_panelu()
        skryte["statistiky"] = False
        skryte["kontroly"] = False
        uloz_viditelnost_panelu(skryte)

        dialog = NastaveniPlochyDialog(nacti_viditelnost_panelu())
        self.assertFalse(dialog.checkboxes["statistiky"].isChecked())
        self.assertEqual(dialog.restore_button.text(), "Obnovit výchozí nastavení")
        dialog.restore_button.click()
        self.assertTrue(all(box.isChecked() for box in dialog.checkboxes.values()))
        self.assertFalse(nacti_viditelnost_panelu()["statistiky"])

        page = DashboardPage()
        self.assertTrue(page.stats.isHidden())
        page._pouzit_viditelnost_panelu(dialog.volba())
        self.assertFalse(page.stats.isHidden())
        self.assertFalse(page.controls.isHidden())
        self.assertTrue(all(nacti_viditelnost_panelu().values()))

        page2 = DashboardPage()
        self.assertFalse(page2.stats.isHidden())
        self.assertFalse(page2.controls.isHidden())
        dialog.deleteLater()
        page.deleteLater()
        page2.deleteLater()

    def test_skryti_vsech_panelu_ponecha_hlavicku_a_tlacitko(self) -> None:
        page = DashboardPage()
        page._pouzit_viditelnost_panelu(
            {klic: False for klic, _nazev in PANELY_PRACOVNI_PLOCHY}
        )
        for klic, widget in page._panely_obsahu():
            self.assertTrue(widget.isHidden(), klic)
        self.assertFalse(page.header.isHidden())
        self.assertFalse(page.settings_button.isHidden())
        self.assertTrue(page.settings_button.isEnabled())

        page.refresh()
        for klic, widget in page._panely_obsahu():
            self.assertTrue(widget.isHidden(), klic)
        self.assertFalse(page.header.isHidden())
        self.assertFalse(page.settings_button.isHidden())
        page.deleteLater()

    def test_vypnuty_modul_zkousek_zustane_skryty(self) -> None:
        page = DashboardPage()
        with patch(
            "moduly.dashboard.ui.dashboard_page.is_testy_module_enabled",
            return_value=False,
        ):
            page._pouzit_viditelnost_panelu(vychozi_viditelnost_panelu())
            self.assertTrue(page.exam_retraining.isHidden())
            self.assertTrue(page.exam_separator.isHidden())
            self.assertFalse(page.summary.isHidden())
        self.assertTrue(nacti_viditelnost_panelu()["zkousky"])
        page.deleteLater()

    def test_dialog_nabizi_kazdy_obsahovy_panel(self) -> None:
        dialog = NastaveniPlochyDialog(vychozi_viditelnost_panelu())
        self.assertEqual(dialog.windowTitle(), "Nastavení pracovní plochy")
        self.assertEqual(
            [box.text() for box in dialog.checkboxes.values()],
            [nazev for _klic, nazev in PANELY_PRACOVNI_PLOCHY],
        )
        potvrdit = dialog.findChild(QPushButton, "PouzitViditelnostPanelu")
        self.assertIsNotNone(potvrdit)
        self.assertEqual(potvrdit.text(), "Použít")
        zrusit = dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self.assertIsNotNone(zrusit)
        self.assertEqual(zrusit.text(), "Zrušit")
        dialog.deleteLater()
