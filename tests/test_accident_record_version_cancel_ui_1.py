"""Rušení chybně založené aktualizace v náhledu rozhraní."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-record-version-cancel-ui-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.widgets.nullable_date_edit import NullableDateEdit
    from moduly.kniha_urazu.modely.accident_record_version import (
        DRUH_AKTUALIZACE,
        STAV_NEODESLANA,
        STAV_ODESLANA,
        STAV_ZRUSENA,
    )
    from moduly.kniha_urazu.sluzby.accident_record_version_service import (
        accident_record_version_service,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        OBLIGATION_OIP_OBU_ZASLANI,
    )
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import (
    RozbalovaciBlok,
    vytvor_nahled,
)


class RecordVersionCancelUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_zruseni_se_zapise_az_ulozenim_a_historie_zustane(self) -> None:
        with (
            self._nastaveni(),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            okno = vytvor_nahled()
            self.assertEqual(okno.findChildren(QPushButton, "CancelSavedUpdateButton"), [])
            self._zaloz(okno, "Omylem založená aktualizace")
            self.assertEqual(okno.findChildren(QPushButton, "CancelSavedUpdateButton"), [])

            self.assertTrue(okno._persist())
            tlacitka = okno.findChildren(QPushButton, "CancelSavedUpdateButton")
            self.assertEqual(len(tlacitka), 1)
            self.assertEqual(tlacitka[0].text(), "Zrušit aktualizaci")
            self.assertEqual(
                tlacitka[0].sizePolicy().horizontalPolicy(),
                QSizePolicy.Policy.Fixed,
            )
            prvotni = self._blok(okno, "Prvotní záznam")
            self.assertEqual(prvotni.findChildren(QPushButton, "CancelSavedUpdateButton"), [])
            dialog = okno._dialog_zruseni(1)
            self.assertIn("aktualizace č. 1", dialog.findChild(QLabel, "CancelRecordUpdateWarning").text())
            self.assertIn("nevratné", dialog.findChild(QLabel, "CancelRecordUpdateWarning").text())
            duvod = dialog.findChild(QLineEdit, "CancelRecordUpdateReason")
            self.assertEqual(duvod.maxLength(), 200)
            potvrdit = next(
                tlacitko
                for tlacitko in dialog.findChildren(QPushButton)
                if tlacitko.text() == "Zrušit aktualizaci"
            )
            self.assertFalse(potvrdit.isEnabled())
            duvod.setText("   ")
            self.assertFalse(potvrdit.isEnabled())
            duvod.setText("Chybně založená aktualizace")
            self.assertTrue(potvrdit.isEnabled())

            verze = self._aktualizace(okno)[0]
            with patch.object(dialog, "exec", return_value=QDialog.DialogCode.Rejected):
                with patch.object(okno, "_dialog_zruseni", return_value=dialog):
                    okno._pozadat_o_zruseni(verze.id, verze.poradi)
            self.assertIsNone(okno._zruseni_navrh)
            self.assertEqual(self._stav(okno), STAV_NEODESLANA)

            duvod.setText("")
            with patch.object(dialog, "exec", return_value=QDialog.DialogCode.Accepted):
                with patch.object(okno, "_dialog_zruseni", return_value=dialog):
                    okno._pozadat_o_zruseni(verze.id, verze.poradi)
            self.assertIsNone(okno._zruseni_navrh)

            duvod.setText("Chybně založená aktualizace")
            with patch.object(dialog, "exec", return_value=QDialog.DialogCode.Accepted):
                with patch.object(okno, "_dialog_zruseni", return_value=dialog):
                    okno._pozadat_o_zruseni(verze.id, verze.poradi)
            self.assertEqual(okno._zruseni_navrh["duvod"], "Chybně založená aktualizace")
            self.assertTrue(okno._editor.is_dirty())
            self.assertEqual(self._stav(okno), STAV_NEODESLANA)

            self.assertTrue(okno._persist())
            ulozena = self._aktualizace(okno)[0]
            self.assertEqual(ulozena.stav, STAV_ZRUSENA)
            self.assertEqual(ulozena.duvod_zruseni, "Chybně založená aktualizace")
            self.assertEqual(ulozena.datum_zruseni, date.today())
            self.assertRegex(ulozena.cas_zruseni, r"^\d{2}:\d{2}:\d{2}$")
            self.assertEqual(ulozena.poradi, 1)
            self.assertEqual(
                [duvod.duvod for duvod in accident_record_version_service.nacti_duvody(ulozena.id)],
                ["Omylem založená aktualizace"],
            )
            blok = self._blok(okno, "Aktualizace č. 1")
            self.assertFalse(blok.je_rozbaleny())
            self.assertEqual(blok.odznak.text(), "Zrušeno")
            self.assertIn("#eef2f6", blok.odznak.styleSheet())
            blok.prepnout()
            self.assertTrue(blok.je_rozbaleny())
            self.assertIn("#f3f4f6", blok.zahlavi.styleSheet())
            self.assertNotIn("#e8eef5", blok.zahlavi.styleSheet())
            self.assertEqual(
                blok.findChild(QLabel, "RecordUpdateCancellationNotice").text(),
                "Aktualizace byla zrušena. Evidované povinnosti již nevyžadují plnění.",
            )
            self.assertIn(
                "Omylem založená aktualizace",
                blok.findChild(QLabel, "RecordUpdateReason").text(),
            )
            historie = blok.findChild(RozbalovaciBlok, "RecordUpdateObligationHistory")
            self.assertEqual(historie.oznaceni(), "Historie povinností")
            self.assertFalse(historie.je_rozbaleny())
            self.assertIn("#f3f4f6", historie.zahlavi.styleSheet())
            self.assertTrue(historie.odznak.isHidden())
            texty_stavu = []
            for pruh in blok.findChildren(QLabel, "RecordUpdateObligationStatus"):
                texty_stavu.append(pruh.text())
                styl = pruh.styleSheet()
                self.assertIn("#eef2f6", styl)
                self.assertIn("#334155", styl)
                for barva in ("#d9f0dd", "#fff3cd", "#ffe0b2", "#f8d7da"):
                    self.assertNotIn(barva, styl)
            self.assertIn("Nevyřízeno", texty_stavu)
            self.assertIn(
                "Chybně založená aktualizace",
                blok.findChild(QLabel, "RecordUpdateCancellationReason").text(),
            )
            self.assertIn(
                str(date.today().day),
                blok.findChild(QLabel, "RecordUpdateCancellationDate").text(),
            )
            self.assertRegex(
                blok.findChild(QLabel, "RecordUpdateCancellationTime").text(),
                r"\d{2}:\d{2}:\d{2}",
            )
            self.assertEqual(blok.findChildren(QPushButton, "CancelSavedUpdateButton"), [])
            self.assertFalse(
                blok.findChildren(NullableDateEdit, "RecordUpdateFulfillmentDate")[0].isEnabled()
            )
            self.assertNotIn("Chybně založená aktualizace", self._json(okno.accident.id))
            self.assertIn("2026-03-04", self._json(okno.accident.id))

            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Nová platná aktualizace")
            okno._potvrdit_navrh()
            self.assertTrue(okno._persist())
            aktualizace = self._aktualizace(okno)
            self.assertEqual([verze.poradi for verze in aktualizace], [1, 2])
            self.assertEqual(aktualizace[0].stav, STAV_ZRUSENA)
            self.assertEqual(aktualizace[1].stav, STAV_NEODESLANA)
            druha = self._blok(okno, "Aktualizace č. 2")
            self.assertIn("#e8eef5", druha.zahlavi.styleSheet())
            self.assertIsNone(druha.findChild(RozbalovaciBlok, "RecordUpdateObligationHistory"))
            self.assertIn(
                "#fff3cd",
                druha.findChildren(QLabel, "RecordUpdateObligationStatus")[0].styleSheet(),
            )
            self.assertEqual(
                len(self._blok(okno, "Aktualizace č. 2").findChildren(QPushButton, "CancelSavedUpdateButton")),
                1,
            )
            okno.close()

    def test_zahozeni_a_odeslana_aktualizace_se_nerusi(self) -> None:
        with (
            self._nastaveni(),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            okno = vytvor_nahled()
            self._zaloz(okno, "Nemá se zrušit")
            self.assertTrue(okno._persist())
            verze = self._aktualizace(okno)[0]
            okno._prijmout_zruseni(verze.id, verze.poradi, "Rozmyšleno")
            okno.show()
            self._app.processEvents()
            with patch(
                "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close",
                return_value="discard",
            ):
                self.assertTrue(okno._editor.request_close())
            okno._editor._closing = True
            okno._closing = True
            self.assertEqual(self._stav(okno), STAV_NEODESLANA)
            self.assertEqual(self._aktualizace(okno)[0].duvod_zruseni, "")
            okno.close()

            odeslana = vytvor_nahled()
            self._zaloz(odeslana, "Už odeslaná")
            self.assertTrue(odeslana._persist())
            datum = self._skupina(odeslana, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).findChildren(
                NullableDateEdit, "RecordUpdateFulfillmentDate"
            )[0]
            datum.set_date_value(date(2026, 3, 4))
            self.assertTrue(odeslana._persist())
            self.assertEqual(self._stav(odeslana), STAV_ODESLANA)
            self.assertEqual(odeslana.findChildren(QPushButton, "CancelSavedUpdateButton"), [])
            verze = self._aktualizace(odeslana)[0]
            odeslana._zruseni_navrh = {
                "version_id": verze.id,
                "poradi": verze.poradi,
                "duvod": "Nemá projít",
            }
            self.assertFalse(odeslana._persist())
            self.assertEqual(self._stav(odeslana), STAV_ODESLANA)
            self.assertEqual(self._aktualizace(odeslana)[0].duvod_zruseni, "")
            odeslana.close()

            produkce = SetreniDialog(accident=okno.accident)
            self.assertEqual(produkce.findChildren(QPushButton, "CancelSavedUpdateButton"), [])
            produkce.close()

    def _zaloz(self, okno, duvod: str) -> None:
        okno._zobraz_navrh_aktualizace()
        okno._navrh_duvod.setText(duvod)
        okno._potvrdit_navrh()

    def _skupina(self, okno, klic: str):
        from PySide6.QtWidgets import QGroupBox

        return next(
            skupina
            for skupina in okno.findChildren(QGroupBox, "RecordUpdateObligation")
            if skupina.property("obligationKey") == klic
        )

    def _blok(self, okno, oznaceni: str):
        return next(blok for blok in okno.nahled_bloky if blok.oznaceni() == oznaceni)

    def _aktualizace(self, okno):
        return [
            verze
            for verze in accident_record_version_service.nacti_verze(okno.accident.id)
            if verze.druh == DRUH_AKTUALIZACE
        ]

    def _stav(self, okno) -> str:
        return self._aktualizace(okno)[0].stav

    def _json(self, accident_id: int) -> str:
        investigation = investigation_service.get_or_create(accident_id)
        return getattr(investigation, "zajisteni_dukazu_json", "") or ""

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
