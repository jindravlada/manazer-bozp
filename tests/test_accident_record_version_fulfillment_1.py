"""Editace evidence plnění povinností aktualizace v náhledu rozhraní."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QGroupBox, QLabel, QLineEdit, QMessageBox, QWidget

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-record-version-fulfillment-1-"))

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
        PRIJEMCE_ODBOROVA_ORGANIZACE,
        PRIJEMCE_ZASTUPCE_BOZP,
        STAV_NEODESLANA,
        STAV_ODESLANA,
        STAV_PRESUNUTA,
        STAV_SPLNENA,
        STAV_ZRUSENA,
        AccidentRecordVersion,
    )
    from moduly.kniha_urazu.sluzby.accident_record_version_service import (
        VerzeZaznamuChyba,
        accident_record_version_service,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        OBLIGATION_AKTUALIZACE_OO,
        OBLIGATION_AKTUALIZACE_POLICIE,
        OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
        OBLIGATION_AKTUALIZACE_ZP,
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
)
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import vytvor_nahled

KLIC_PODPIS = "podepsany_aktualizovany_zaznam"


class RecordVersionFulfillmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_postupne_plneni_terminy_a_stavy(self) -> None:
        with (
            self._nastaveni(zastupce=True),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            okno = vytvor_nahled()
            self._zaloz_v_dialogu(okno, "Nová hospitalizace")
            self.assertEqual(self._stav(okno), STAV_NEODESLANA)
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).lhuta, "2026-03-03")
            self.assertEqual(self._povinnost(okno, KLIC_PODPIS).lhuta, "")
            portal = self._skupina(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
            self.assertEqual(
                portal.findChildren(QLabel, "RecordUpdateFixedMethod")[0].text(),
                "Portál SÚIP",
            )
            self.assertTrue(self._datum(portal).isEnabled())
            self.assertTrue(self._lhuta(portal).line_edit.isReadOnly())
            self.assertFalse(self._lhuta(portal).calendar_button.isVisible())
            oo = self._skupina(okno, OBLIGATION_AKTUALIZACE_OO)
            self.assertEqual(len(oo.findChildren(NullableDateEdit, "RecordUpdateDeadline")), 1)
            prijemci = oo.findChildren(QGroupBox, "RecordUpdateRecipient")
            self.assertEqual(
                [skupina.property("recipientCode") for skupina in prijemci],
                [PRIJEMCE_ODBOROVA_ORGANIZACE, PRIJEMCE_ZASTUPCE_BOZP],
            )
            self.assertTrue(self._datum(prijemci[0]).isEnabled())

            self._datum(portal).set_date_value(date(2026, 3, 4))
            portal.findChildren(QLineEdit, "RecordUpdateFulfillmentTime")[0].setText("10:15")
            portal.findChildren(QLineEdit, "RecordUpdateFulfillmentDetail")[0].setText("podání 4701")
            self.assertTrue(okno._editor.is_dirty())
            self.assertTrue(okno._persist())
            portal_radek = self._povinnost(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
            self.assertEqual(portal_radek.datum, "2026-03-04")
            self.assertEqual(portal_radek.cas, "10:15")
            self.assertEqual(portal_radek.zpusob, "Portál SÚIP")
            self.assertEqual(portal_radek.upresneni, "podání 4701")
            self.assertEqual(portal_radek.lhuta, "2026-03-03")
            self.assertEqual(self._povinnost(okno, KLIC_PODPIS).lhuta, "2026-03-06")
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_ZP).lhuta, "")
            pojistovna = self._skupina(okno, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU)
            self.assertEqual(pojistovna.findChildren(NullableDateEdit, "RecordUpdateDeadline"), [])
            self.assertEqual(
                pojistovna.findChildren(QLineEdit, "RecordUpdateFulfillmentDetail")[0].placeholderText(),
                "poznámka k doplnění ZoÚ",
            )
            self.assertTrue(self._datum(pojistovna).isEnabled())
            self.assertEqual(self._povinnost(okno, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU).lhuta, "")
            self.assertEqual(self._stav(okno), STAV_ODESLANA)
            blok = self._blok(okno, "Aktualizace č. 1")
            self.assertEqual(blok.odznak.text(), "Odesláno")
            self.assertIn("1/7", blok.text_zahlavi())
            self.assertEqual(self._json_doplneni(okno), [])
            self.assertTrue(
                any(
                    "nahlášení pojistné události" in skupina.title()
                    for skupina in okno.findChildren(QGroupBox, "ReportingObligation")
                )
            )
            self.assertFalse(okno.zakonna_together_checkbox.isHidden())

            podpis = self._skupina(okno, KLIC_PODPIS)
            self._datum(podpis).set_date_value(date(2026, 3, 6))
            okno._set_radio_choice(self._zpusob(podpis), "Osobně")
            self.assertTrue(okno._persist())
            for klic in (
                OBLIGATION_AKTUALIZACE_ZP,
                OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
                OBLIGATION_AKTUALIZACE_OO,
                OBLIGATION_AKTUALIZACE_POLICIE,
            ):
                self.assertEqual(self._povinnost(okno, klic).lhuta, "2026-03-10")
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_OO).lhuta, "2026-03-10")
            self.assertEqual(
                self._povinnost(okno, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU).lhuta,
                "",
            )
            self.assertEqual(self._stav(okno), STAV_ODESLANA)
            self.assertIn("2/7", self._blok(okno, "Aktualizace č. 1").text_zahlavi())

            oo = self._skupina(okno, OBLIGATION_AKTUALIZACE_OO)
            odbory = self._prijemce(oo, PRIJEMCE_ODBOROVA_ORGANIZACE)
            self._datum(odbory).set_date_value(date(2026, 3, 12))
            okno._set_radio_choice(self._zpusob(odbory), "Osobně")
            self.assertTrue(okno._persist())
            oo_radek = self._povinnost(okno, OBLIGATION_AKTUALIZACE_OO)
            self.assertTrue(oo_radek.castecne_splneno)
            self.assertFalse(oo_radek.splneno)
            self.assertEqual(oo_radek.lhuta, "2026-03-10")
            self.assertEqual(self._stav(okno), STAV_ODESLANA)
            self.assertEqual(
                self._skupina(okno, OBLIGATION_AKTUALIZACE_OO)
                .findChildren(QLabel, "RecordUpdateObligationStatus")[0]
                .text(),
                "Částečně splněno",
            )

            self._datum(self._prijemce(self._skupina(okno, OBLIGATION_AKTUALIZACE_OO), PRIJEMCE_ZASTUPCE_BOZP)).set_date_value(
                date(2026, 3, 12)
            )
            for klic in (
                OBLIGATION_AKTUALIZACE_ZP,
                OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
                OBLIGATION_AKTUALIZACE_POLICIE,
                OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
            ):
                self._datum(self._skupina(okno, klic)).set_date_value(date(2026, 3, 12))
            self.assertTrue(okno._persist())
            self.assertTrue(self._povinnost(okno, OBLIGATION_AKTUALIZACE_OO).splneno)
            self.assertFalse(self._povinnost(okno, OBLIGATION_AKTUALIZACE_OO).castecne_splneno)
            self.assertEqual(
                self._povinnost(okno, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU).lhuta,
                "",
            )
            self.assertEqual(self._stav(okno), STAV_SPLNENA)
            self.assertEqual(self._blok(okno, "Aktualizace č. 1").odznak.text(), "Splněno")
            self.assertIn("7/7", self._blok(okno, "Aktualizace č. 1").text_zahlavi())

            policie = self._skupina(okno, OBLIGATION_AKTUALIZACE_POLICIE)
            self._datum(policie).clear_date()
            self.assertTrue(okno._persist())
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_POLICIE).datum, "")
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_POLICIE).lhuta, "2026-03-10")
            self.assertEqual(self._stav(okno), STAV_ODESLANA)
            self.assertIn("6/7", self._blok(okno, "Aktualizace č. 1").text_zahlavi())

            prvni_id = self._aktualizace(okno)[0].id
            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Další změna druhu")
            okno._potvrdit_navrh()
            self.assertTrue(okno._persist())
            aktualizace = self._aktualizace(okno)
            self.assertEqual(len(aktualizace), 2)
            druha = aktualizace[1]
            self.assertEqual(druha.stav, STAV_NEODESLANA)
            self.assertEqual(
                self._povinnost_verze(druha.id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum,
                "",
            )
            self.assertEqual(self._povinnost_verze(prvni_id, OBLIGATION_AKTUALIZACE_ZP).datum, "2026-03-12")
            self.assertNotIn("podání 4701", self._json(okno.accident.id))
            self.assertIn("2026-03-04", self._json(okno.accident.id))
            okno.close()

            znovu = SetreniDialog(accident=okno.accident, nahled_rozlozeni=True)
            hotovo = self._blok(znovu, "Aktualizace č. 1")
            self.assertEqual(hotovo.odznak.text(), "Odesláno")
            znovu.close()

    def test_zahozeni_a_zrusene_jsou_jen_pro_cteni(self) -> None:
        with (
            self._nastaveni(zastupce=False),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            okno = vytvor_nahled()
            self._zaloz_v_dialogu(okno, "K zahození")
            portal = self._skupina(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
            self._datum(portal).set_date_value(date(2026, 3, 4))
            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Rozpracováno")
            self.assertFalse(okno._persist())
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum, "")

            okno._storno_navrhu()
            self._datum(self._skupina(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)).set_date_value(
                date(2026, 3, 4)
            )
            okno.show()
            self._app.processEvents()
            with patch(
                "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close",
                return_value="discard",
            ):
                self.assertTrue(okno._editor.request_close())
            okno._editor._closing = True
            okno._closing = True
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum, "")
            okno.close()

            self._oznac_stav(self._aktualizace(okno)[0].id, STAV_ZRUSENA)
            cteni = SetreniDialog(accident=okno.accident, nahled_rozlozeni=True)
            datum = self._datum(self._skupina(cteni, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL))
            self.assertFalse(datum.isEnabled())
            self.assertEqual(self._blok(cteni, "Aktualizace č. 1").odznak.text(), "Zrušeno")
            cteni.close()

            dalsi = vytvor_nahled()
            self._zaloz_v_dialogu(dalsi, "K přesunu")
            self._oznac_stav(
                self._aktualizace(dalsi)[0].id,
                STAV_PRESUNUTA,
                cilovy_accident_id=dalsi.accident.id,
                cilove_poradi=0,
            )
            presun = SetreniDialog(accident=dalsi.accident, nahled_rozlozeni=True)
            self.assertFalse(self._datum(self._skupina(presun, KLIC_PODPIS)).isEnabled())
            self.assertEqual(self._blok(presun, "Aktualizace č. 1").odznak.text(), "Přesunuto")
            presun.close()
            dalsi.close()

            produkce = SetreniDialog(accident=okno.accident)
            self.assertEqual(produkce.findChildren(QGroupBox, "RecordUpdateObligation"), [])
            self.assertEqual(len(self._json_doplneni(produkce)), 1)
            self.assertFalse(produkce.zakonna_together_checkbox.isHidden())
            produkce.close()

    def test_dialog_zobrazi_rozpor_dat_a_neulozi_je(self) -> None:
        with (
            self._nastaveni(zastupce=False),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            okno = vytvor_nahled()
            self._zaloz_v_dialogu(okno, "Chronologie")
            self._uloz_datum(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, date(2026, 3, 2))
            self.assertEqual(
                self._povinnost(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum,
                "2026-03-02",
            )

            self._datum(self._skupina(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)).set_date_value(
                date(2026, 3, 1)
            )
            self._odmitnuto(okno, "nesmí předcházet datu zjištění změny")
            self.assertEqual(
                self._povinnost(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum,
                "2026-03-02",
            )

            self._uloz_datum(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, date(2026, 3, 4))
            self._datum(self._skupina(okno, KLIC_PODPIS)).set_date_value(date(2026, 3, 3))
            self._odmitnuto(okno, "nesmí předcházet datu odeslání aktualizace")
            self.assertEqual(self._povinnost(okno, KLIC_PODPIS).datum, "")

            self._uloz_datum(okno, KLIC_PODPIS, date(2026, 3, 4))
            odbory = self._prijemce(
                self._skupina(okno, OBLIGATION_AKTUALIZACE_OO),
                "odborova_organizace",
            )
            self._datum(odbory).set_date_value(date(2026, 3, 3))
            self._odmitnuto(okno, "nesmí předcházet datu podpisu")
            self._datum(odbory).clear_date()
            self.assertEqual(
                next(
                    item
                    for item in self._povinnost(okno, OBLIGATION_AKTUALIZACE_OO).prijemci
                    if item.prijemce == "odborova_organizace"
                ).datum,
                "",
            )

            self._datum(
                self._skupina(okno, OBLIGATION_AKTUALIZACE_ZP)
            ).set_date_value(date.today() + timedelta(days=1))
            self._odmitnuto(okno, "nesmí být v budoucnosti")
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_ZP).datum, "")
            okno.close()

    def _uloz_datum(self, okno, klic: str, hodnota: date) -> None:
        self._datum(self._skupina(okno, klic)).set_date_value(hodnota)
        with patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok):
            self.assertTrue(okno._persist())

    def _odmitnuto(self, okno, ocekavany_text: str) -> None:
        texty: list[str] = []

        def zachyt(*args):
            texty.append(str(args[-1]))
            return QMessageBox.StandardButton.Ok

        with patch.object(QMessageBox, "warning", side_effect=zachyt):
            self.assertFalse(okno._persist())
        self.assertTrue(any(ocekavany_text in text for text in texty))

    def test_davka_plneni_se_pri_chybe_zrusi_cela(self) -> None:
        with self._nastaveni(zastupce=False):
            okno = vytvor_nahled()
            self._zaloz_v_dialogu(okno, "Atomický zápis")
            portal = self._povinnost(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
            oo = self._povinnost(okno, OBLIGATION_AKTUALIZACE_OO)
            with self.assertRaises(VerzeZaznamuChyba):
                accident_record_version_service.ulozit_evidenci_plneni(
                    [
                        {
                            "obligation_id": portal.id,
                            "datum": "2026-03-04",
                            "zpusob": "Portál SÚIP",
                        },
                        {
                            "obligation_id": oo.id,
                            "prijemce": "neznamy",
                            "datum": "2026-03-12",
                        },
                    ]
                )
            self.assertEqual(self._povinnost(okno, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum, "")
            self.assertEqual(self._stav(okno), STAV_NEODESLANA)
            okno.close()

    def _zaloz_v_dialogu(self, okno, duvod: str) -> None:
        okno._zobraz_navrh_aktualizace()
        okno._navrh_duvod.setText(duvod)
        okno._navrh_datum.set_date_value(date(2026, 3, 2))
        okno._potvrdit_navrh()
        self.assertTrue(okno._persist())

    def _json_doplneni(self, okno) -> list[QGroupBox]:
        return [
            skupina
            for skupina in okno.findChildren(QGroupBox, "ReportingObligation")
            if skupina.title()
            == "Zákonná pojišťovna – doplnění aktualizovaného záznamu o pracovním úrazu"
        ]

    def _skupina(self, okno, klic: str) -> QGroupBox:
        return next(
            skupina
            for skupina in okno.findChildren(QGroupBox, "RecordUpdateObligation")
            if skupina.property("obligationKey") == klic
        )

    def _prijemce(self, skupina: QGroupBox, kod: str) -> QGroupBox:
        return next(
            polozka
            for polozka in skupina.findChildren(QGroupBox, "RecordUpdateRecipient")
            if polozka.property("recipientCode") == kod
        )

    def _datum(self, widget) -> NullableDateEdit:
        return widget.findChildren(NullableDateEdit, "RecordUpdateFulfillmentDate")[0]

    def _lhuta(self, widget) -> NullableDateEdit:
        return widget.findChildren(NullableDateEdit, "RecordUpdateDeadline")[0]

    def _zpusob(self, widget):
        return next(
            child
            for child in widget.findChildren(QWidget)
            if child.objectName() == "RecordUpdateFulfillmentMethod"
        )

    def _blok(self, okno, oznaceni: str):
        return next(blok for blok in okno.nahled_bloky if blok.oznaceni() == oznaceni)

    def _aktualizace(self, okno):
        return [
            verze
            for verze in accident_record_version_service.nacti_verze(okno.accident.id)
            if verze.druh == DRUH_AKTUALIZACE
        ]

    def _povinnost(self, okno, klic: str):
        return self._povinnost_verze(self._aktualizace(okno)[0].id, klic)

    def _povinnost_verze(self, version_id: int, klic: str):
        return next(
            row
            for row in accident_record_version_service.nacti_povinnosti(version_id)
            if row.klic == klic
        )

    def _stav(self, okno) -> str:
        return self._aktualizace(okno)[0].stav

    def _json(self, accident_id: int) -> str:
        investigation = investigation_service.get_or_create(accident_id)
        return getattr(investigation, "zajisteni_dukazu_json", "") or ""

    def _oznac_stav(self, version_id: int, stav: str, **extra) -> None:
        session = get_session()
        try:
            verze = session.get(AccidentRecordVersion, version_id)
            verze.stav = stav
            if stav == STAV_ZRUSENA:
                verze.datum_zruseni = date(2026, 4, 1)
                verze.cas_zruseni = "08:00:00"
                verze.duvod_zruseni = "Chybně založená aktualizace"
            for name, value in extra.items():
                setattr(verze, name, value)
            session.commit()
        finally:
            session.close()

    def _nastaveni(self, *, zastupce: bool):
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
