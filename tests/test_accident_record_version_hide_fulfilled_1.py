"""Skrývání splněných ohlašovacích povinností v náhledu rozhraní."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QGroupBox, QLabel, QMessageBox, QPushButton, QSizePolicy

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-record-version-hide-fulfilled-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.database.session import get_session
    from core.widgets.nullable_date_edit import NullableDateEdit
    from moduly.kniha_urazu.modely.accident_record_version import (
        DRUH_AKTUALIZACE,
        KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
        STAV_PRESUNUTA,
        STAV_SPLNENA,
        STAV_ZRUSENA,
        AccidentRecordVersion,
    )
    from moduly.kniha_urazu.sluzby.accident_record_version_service import (
        accident_record_version_service,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        OBLIGATION_AKTUALIZACE_OO,
    )
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import (
        SetreniDialog,
        _uloz_skryti_splnenych,
    )
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import vytvor_nahled


class RecordVersionHideFulfilledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        _uloz_skryti_splnenych(False)

    def test_skryti_je_vizualni_a_volba_se_pamata(self) -> None:
        with self._nastaveni(), self._hlasky():
            okno = vytvor_nahled()
            json_pred = self._json(okno.accident.id)
            tlacitko = okno.findChild(QPushButton, "ToggleFulfilledObligations")
            self.assertEqual(tlacitko.text(), "Skrýt splněné")
            self.assertEqual(
                tlacitko.sizePolicy().horizontalPolicy(),
                QSizePolicy.Policy.Fixed,
            )
            self.assertFalse(okno._editor.is_dirty())
            prvotni = self._blok(okno, "Prvotní záznam")
            splnene = [p for p in okno._povinnosti_bloku(prvotni) if okno._povinnost_je_splnena(p)]
            otevrene = [p for p in okno._povinnosti_bloku(prvotni) if p not in splnene]
            self.assertTrue(splnene)
            self.assertTrue(otevrene)
            tlacitko.click()
            self.assertEqual(tlacitko.text(), "Zobrazit vše")
            self.assertFalse(okno._editor.is_dirty())
            self.assertTrue(all(polozka.isHidden() for polozka in splnene))
            self.assertFalse(any(polozka.isHidden() for polozka in otevrene))
            self.assertFalse(prvotni.isHidden())
            datum = otevrene[0].findChildren(NullableDateEdit)[0]
            datum.set_date_value(date(2026, 3, 12))
            self.assertTrue(okno._editor.is_dirty())
            tlacitko.click()
            tlacitko.click()
            self.assertEqual(datum.get_date(), date(2026, 3, 12))
            popisek = okno.findChild(QLabel, "HiddenObligationCount")
            self.assertEqual(popisek.text(), f"Skryté povinnosti: {self._pocet_skrytych(okno)}")
            self.assertGreater(self._pocet_skrytych(okno), 0)

            ohlaseni = self._blok(okno, "OHLÁŠENÍ")
            puvodni = [
                (label, label.text())
                for label in ohlaseni.findChildren(QLabel, "ReportingObligationStatus")
            ]
            for label, _text in puvodni:
                label.setText("✔ Odesláno / předáno")
            okno._aplikuj_skryti_splnenych()
            self.assertTrue(ohlaseni.isHidden())
            for label, text in puvodni:
                label.setText(text)
            okno._aplikuj_skryti_splnenych()
            self.assertFalse(ohlaseni.isHidden())

            prvotni.prepnout()
            self.assertFalse(prvotni.je_rozbaleny())
            prvotni.prepnout()
            self.assertTrue(prvotni.je_rozbaleny())
            self.assertEqual(self._json(okno.accident.id), json_pred)
            okno.close()

            znovu = vytvor_nahled()
            self.assertEqual(
                znovu.findChild(QPushButton, "ToggleFulfilledObligations").text(),
                "Zobrazit vše",
            )
            self.assertTrue(
                any(
                    polozka.isHidden()
                    for blok in znovu.nahled_bloky
                    for polozka in znovu._povinnosti_bloku(blok)
                )
            )
            znovu.findChild(QPushButton, "ToggleFulfilledObligations").click()
            self.assertEqual(
                znovu.findChild(QPushButton, "ToggleFulfilledObligations").text(),
                "Skrýt splněné",
            )
            self.assertFalse(znovu.findChild(QLabel, "HiddenObligationCount").isVisible())
            self.assertTrue(
                all(
                    not polozka.isHidden() and not blok.isHidden()
                    for blok in znovu.nahled_bloky
                    for polozka in znovu._povinnosti_bloku(blok)
                )
            )
            znovu.close()

            produkce = SetreniDialog(accident=okno.accident)
            self.assertIsNone(produkce.findChild(QPushButton, "ToggleFulfilledObligations"))
            produkce.close()

    def test_splneny_blok_se_skryje_a_castecna_spolecna_povinnost_zustane(self) -> None:
        with self._nastaveni(zastupce=True), self._hlasky():
            okno = vytvor_nahled()
            self._zaloz(okno, "Doplnění evidence")
            self.assertTrue(okno._persist())
            blok = self._blok(okno, "Aktualizace č. 1")
            self._vypln_terminy(blok)
            self.assertTrue(okno._persist())
            self.assertEqual(self._stav(okno), STAV_SPLNENA)
            blok = self._blok(okno, "Aktualizace č. 1")
            okno._prepnout_skryti_splnenych()
            self.assertTrue(blok.isHidden())
            okno._prepnout_skryti_splnenych()
            self.assertFalse(blok.isHidden())
            okno.close()

            castecn = vytvor_nahled()
            self._zaloz(castecn, "Jen část odborů")
            self.assertTrue(castecn._persist())
            blok = self._blok(castecn, "Aktualizace č. 1")
            self._datum(self._skupina(castecn, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)).set_date_value(
                date(2026, 3, 4)
            )
            self._datum(self._skupina(castecn, KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM)).set_date_value(
                date(2026, 3, 6)
            )
            odbory = self._skupina(castecn, OBLIGATION_AKTUALIZACE_OO)
            self._datum(odbory).set_date_value(date(2026, 3, 10))
            self.assertTrue(castecn._persist())
            blok = self._blok(castecn, "Aktualizace č. 1")
            oo = self._skupina(castecn, OBLIGATION_AKTUALIZACE_OO)
            self.assertEqual(
                oo.findChildren(QLabel, "RecordUpdateObligationStatus")[0].text(),
                "Částečně splněno",
            )
            castecn._prepnout_skryti_splnenych()
            self.assertFalse(blok.isHidden())
            self.assertFalse(oo.isHidden())
            self.assertTrue(self._skupina(castecn, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).isHidden())
            self.assertTrue(self._skupina(castecn, KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM).isHidden())
            castecn.close()

    def test_zrusena_a_presunuta_aktualizace_zustanou_sede(self) -> None:
        with self._nastaveni(), self._hlasky():
            okno = vytvor_nahled()
            json_pred = self._json(okno.accident.id)
            self._zaloz(okno, "Nemá se zrušit uložením skrytí")
            self.assertTrue(okno._persist())
            verze = self._aktualizace(okno)[0]
            okno._prijmout_zruseni(verze.id, verze.poradi, "Chybně založená")
            self.assertTrue(okno._persist())
            self._zaloz(okno, "Bude přesunutá")
            self.assertTrue(okno._persist())
            self._nastav_stav(okno, 2, STAV_PRESUNUTA)
            okno._obnov_bloky_aktualizaci()
            zrusena = self._blok(okno, "Aktualizace č. 1")
            presunuta = self._blok(okno, "Aktualizace č. 2")
            okno._prepnout_skryti_splnenych()
            self.assertFalse(zrusena.isHidden())
            self.assertFalse(zrusena.je_rozbaleny())
            self.assertEqual(zrusena.odznak.text(), "Zrušeno")
            self.assertIn("#f3f4f6", zrusena.zahlavi.styleSheet())
            self.assertIn("#eef2f6", zrusena.odznak.styleSheet())
            self.assertFalse(presunuta.isHidden())
            self.assertFalse(presunuta.je_rozbaleny())
            self.assertEqual(presunuta.odznak.text(), "Přesunuto")
            self.assertIn("#f3f4f6", presunuta.zahlavi.styleSheet())
            self.assertTrue(getattr(presunuta, "ponechat_pri_skryti", False))
            json_po_zapisu = self._json(okno.accident.id)
            self.assertNotIn("Chybně založená", json_po_zapisu)
            okno.show()
            self._app.processEvents()
            with patch(
                "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close",
                return_value="discard",
            ):
                self.assertTrue(okno._editor.request_close())
            okno._editor._closing = True
            okno._closing = True
            okno.close()
            self.assertEqual(self._json(okno.accident.id), json_po_zapisu)
            self.assertEqual(self._aktualizace(okno)[0].stav, STAV_ZRUSENA)

    def _zaloz(self, okno, duvod: str) -> None:
        okno._zobraz_navrh_aktualizace()
        okno._navrh_duvod.setText(duvod)
        okno._potvrdit_navrh()

    def _vypln_terminy(self, blok) -> None:
        for group in blok.findChildren(QGroupBox, "RecordUpdateObligation"):
            klic = group.property("obligationKey")
            if klic == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL:
                den = date(2026, 3, 4)
            elif klic == KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM:
                den = date(2026, 3, 6)
            else:
                den = date(2026, 3, 10)
            for editor in group.findChildren(NullableDateEdit, "RecordUpdateFulfillmentDate"):
                editor.set_date_value(den)

    def _datum(self, group):
        return group.findChildren(NullableDateEdit, "RecordUpdateFulfillmentDate")[0]

    def _skupina(self, okno, klic: str):
        return next(
            group
            for group in okno.findChildren(QGroupBox, "RecordUpdateObligation")
            if group.property("obligationKey") == klic and not self._je_v_prijemci(group)
        )

    def _je_v_prijemci(self, widget) -> bool:
        rodic = widget.parentWidget()
        while rodic is not None:
            if rodic.objectName() == "RecordUpdateRecipient":
                return True
            rodic = rodic.parentWidget()
        return False

    def _blok(self, okno, oznaceni: str):
        return next(blok for blok in okno.nahled_bloky if blok.oznaceni() == oznaceni)

    def _pocet_skrytych(self, okno) -> int:
        pocet = 0
        for blok in okno.nahled_bloky:
            if blok.isHidden():
                pocet += len(okno._povinnosti_bloku(blok))
            else:
                pocet += sum(polozka.isHidden() for polozka in okno._povinnosti_bloku(blok))
        return pocet

    def _aktualizace(self, okno):
        return [
            verze
            for verze in accident_record_version_service.nacti_verze(okno.accident.id)
            if verze.druh == DRUH_AKTUALIZACE
        ]

    def _stav(self, okno) -> str:
        return self._aktualizace(okno)[-1].stav

    def _nastav_stav(self, okno, poradi: int, stav: str) -> None:
        session = get_session()
        try:
            row = (
                session.query(AccidentRecordVersion)
                .filter(AccidentRecordVersion.accident_id == okno.accident.id)
                .filter(AccidentRecordVersion.poradi == poradi)
                .one()
            )
            row.stav = stav
            row.cilovy_accident_id = okno.accident.id
            row.cilove_poradi = 1
            session.commit()
        finally:
            session.close()

    def _json(self, accident_id: int) -> str:
        investigation = investigation_service.get_or_create(accident_id)
        return getattr(investigation, "zajisteni_dukazu_json", "") or ""

    def _hlasky(self):
        stack = ExitStack()
        stack.enter_context(patch.object(SetreniDialog, "_show_save_confirmation", return_value=None))
        stack.enter_context(
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok)
        )
        return stack

    def _nastaveni(self, zastupce: bool = False):
        stack = ExitStack()
        for modul in (
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
            "moduly.kniha_urazu.sluzby.accident_record_version_service",
        ):
            stack.enter_context(
                patch.multiple(
                    modul,
                    employer_union_organization_active=lambda: True,
                    employer_bozp_representative_active=lambda: zastupce,
                )
            )
        return stack


if __name__ == "__main__":
    unittest.main()
