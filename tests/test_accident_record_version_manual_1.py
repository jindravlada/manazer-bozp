"""Ruční založení aktualizace a doplnění důvodu v náhledu rozhraní."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QGroupBox, QLabel, QMessageBox, QPushButton, QSpinBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-record-version-manual-1-"))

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
        DRUH_PRVOTNI,
        PUVOD_RUCNI,
        STAV_NEODESLANA,
        AccidentRecordVersion,
        AccidentRecordVersionReason,
    )
    from moduly.kniha_urazu.sluzby.accident_record_version_service import (
        accident_record_version_service,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        OBLIGATION_OIP_OBU_ZASLANI,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import vytvor_nahled


KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"


class RecordVersionManualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_tlacitko_jen_po_odeslani_noveho_rezimu(self) -> None:
        with self._bez_zapisu_nastaveni():
            stary = self._zaloz(date(2025, 12, 15), "Starší úraz")
            self._uloz_odeslani(stary.id)
            bez_odeslani = self._zaloz(date(2026, 2, 2), "Bez odeslání")
            s_odeslanim = self._zaloz(date(2026, 3, 2), "S odesláním")
            self._uloz_odeslani(s_odeslanim.id)

            dialog_stary = SetreniDialog(accident=stary, nahled_rozlozeni=True)
            dialog_bez = SetreniDialog(accident=bez_odeslani, nahled_rozlozeni=True)
            dialog_ok = SetreniDialog(accident=s_odeslanim, nahled_rozlozeni=True)
            dialog_zivy = SetreniDialog(accident=s_odeslanim)

        self.assertTrue(dialog_stary._tlacitko_aktualizace.isHidden())
        self.assertTrue(dialog_bez._tlacitko_aktualizace.isHidden())
        self.assertFalse(dialog_ok._tlacitko_aktualizace.isHidden())
        self.assertEqual(dialog_ok._tlacitko_aktualizace.text(), "+ Přidat aktualizaci")
        self.assertFalse(
            any(
                tlacitko.text() == "+ Přidat aktualizaci"
                for tlacitko in dialog_zivy.findChildren(QPushButton)
            )
        )
        self.assertEqual(self._pocet_urazu(stary.id), 0)
        self.assertEqual(self._pocet_urazu(bez_odeslani.id), 0)
        self.assertEqual(self._pocet_urazu(s_odeslanim.id), 0)

    def test_ulozeni_zalozi_aktualizaci_a_opakovat_nevytvori_druhou(self) -> None:
        with (
            self._bez_zapisu_nastaveni(),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
        ):
            okno = vytvor_nahled()
            json_pred = self._json(okno.accident.id)
            self.assertEqual(self._pocet_urazu(okno.accident.id), 0)
            self.assertEqual(okno._navrh_poznamka.maxLength(), 200)
            self.assertEqual(okno._navrh_formular.findChildren(QSpinBox), [])

            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Nová hospitalizace")
            okno._navrh_datum.set_date_value(date(2026, 3, 18))
            okno._navrh_poznamka.setText("Doplněno po propuštění")
            with patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok):
                self.assertFalse(okno._persist())
            self.assertEqual(self._pocet_urazu(okno.accident.id), 0)
            okno._potvrdit_navrh()
            self.assertEqual(self._pocet_urazu(okno.accident.id), 0)
            self.assertTrue(okno._navrh_formular.isHidden())
            self.assertEqual(okno._tlacitko_aktualizace.text(), "+ Přidat důvod")
            self.assertTrue(okno._persist())

            verze = self._aktualizace(okno.accident.id)
            self.assertEqual(len(verze), 1)
            self.assertEqual(verze[0].poradi, 1)
            self.assertEqual(verze[0].stav, STAV_NEODESLANA)
            self.assertEqual(verze[0].datum_zjisteni, date(2026, 3, 18))
            self.assertEqual(verze[0].poznamka_zjisteni, "Doplněno po propuštění")
            self.assertEqual(self._pocet_urazu(okno.accident.id, DRUH_PRVOTNI), 1)
            duvody = accident_record_version_service.nacti_duvody(verze[0].id)
            self.assertEqual([duvod.duvod for duvod in duvody], ["Nová hospitalizace"])
            self.assertEqual(duvody[0].puvod, PUVOD_RUCNI)
            blok = self._blok(okno, "Aktualizace č. 1")
            self.assertTrue(blok.je_rozbaleny())
            self.assertEqual(
                [label.text() for label in blok.findChildren(QLabel, "RecordUpdateReason")],
                ["Důvod: Nová hospitalizace"],
            )
            self.assertTrue(
                any(
                    label.text().startswith("Zjištěno")
                    for label in blok.obsah.findChildren(QLabel)
                )
            )
            povinnosti = accident_record_version_service.nacti_povinnosti(verze[0].id)
            portal = next(
                row for row in povinnosti if row.klic == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL
            )
            self.assertTrue(portal.ovlivnuje_splneni)
            self.assertTrue(portal.lhuta)
            skupiny = blok.findChildren(QGroupBox, "RecordUpdateObligation")
            self.assertGreaterEqual(len(skupiny), 1)
            lhuta = skupiny[0].findChildren(NullableDateEdit, "RecordUpdateDeadline")[0]
            self.assertTrue(lhuta.line_edit.isReadOnly())
            self.assertTrue(
                skupiny[0].findChildren(NullableDateEdit, "RecordUpdateFulfillmentDate")[0].isEnabled()
            )
            self._json_zustalo_bez_duvodu(okno.accident.id, "Nová hospitalizace")
            self.assertIn("2026-03-04", json_pred)

            self.assertTrue(okno._persist())
            self.assertEqual(len(accident_record_version_service.nacti_duvody(verze[0].id)), 1)
            self.assertEqual(len(self._aktualizace(okno.accident.id)), 1)

            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Nová hospitalizace")
            okno._navrh_klic = duvody[0].klic_zmeny
            okno._potvrdit_navrh()
            okno._save_keep_open()
            self.assertEqual(len(accident_record_version_service.nacti_duvody(verze[0].id)), 1)
            self.assertEqual(len(self._aktualizace(okno.accident.id)), 1)

            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Změna druhu pracovního úrazu")
            okno._potvrdit_navrh()
            okno._save_keep_open()
            self.assertEqual(len(self._aktualizace(okno.accident.id)), 1)
            self.assertEqual(
                [duvod.duvod for duvod in accident_record_version_service.nacti_duvody(verze[0].id)],
                ["Nová hospitalizace", "Změna druhu pracovního úrazu"],
            )
            blok = self._blok(okno, "Aktualizace č. 1")
            self.assertTrue(blok.je_rozbaleny())
            self.assertEqual(
                [label.text() for label in blok.findChildren(QLabel, "RecordUpdateReason")],
                [
                    "Důvod: Nová hospitalizace",
                    "Důvod: Změna druhu pracovního úrazu",
                ],
            )
            okno.show()
            okno.resize(1100, 720)
            self._app.processEvents()
            self.assertEqual(okno._ohlaseni_scroll.horizontalScrollBar().maximum(), 0)
            okno.resize(1600, 900)
            self._app.processEvents()
            self.assertEqual(okno._ohlaseni_scroll.horizontalScrollBar().maximum(), 0)
            okno.close()

    def test_doplneni_zjisteni_a_zahozeni_neulozi_duvod(self) -> None:
        with self._bez_zapisu_nastaveni():
            okno = vytvor_nahled()
            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Ukončení dalšího období DPN")
            okno._potvrdit_navrh()
            self.assertEqual(self._pocet_urazu(okno.accident.id), 0)
            self.assertTrue(okno._persist())
            verze = self._aktualizace(okno.accident.id)[0]
            self.assertIsNone(verze.datum_zjisteni)
            self.assertEqual(verze.poznamka_zjisteni, "")

            okno._zobraz_navrh_aktualizace()
            okno._navrh_datum.set_date_value(date(2026, 4, 2))
            okno._navrh_poznamka.setText("Až po kontrole dokladů")
            okno._potvrdit_navrh()
            self.assertTrue(okno._persist())
            verze = self._aktualizace(okno.accident.id)[0]
            self.assertEqual(verze.datum_zjisteni, date(2026, 4, 2))
            self.assertEqual(verze.poznamka_zjisteni, "Až po kontrole dokladů")
            self.assertEqual(len(accident_record_version_service.nacti_duvody(verze.id)), 1)
            self._json_zustalo_bez_duvodu(okno.accident.id, "Ukončení dalšího období DPN")
            okno.close()

            dalsi = vytvor_nahled()
            json_dalsi = self._json(dalsi.accident.id)
            dalsi.show()
            self._app.processEvents()
            dalsi._zobraz_navrh_aktualizace()
            dalsi._navrh_duvod.setText("Tento důvod se zahodí")
            dalsi._potvrdit_navrh()
            self.assertTrue(dalsi._editor.is_dirty())
            self.assertEqual(self._pocet_duvodu(dalsi.accident.id), 0)
            with patch(
                "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close",
                return_value="discard",
            ):
                self.assertTrue(dalsi._editor.request_close())
            dalsi._editor._closing = True
            dalsi._closing = True
            self.assertEqual(self._pocet_duvodu(dalsi.accident.id), 0)
            self.assertEqual(self._json(dalsi.accident.id), json_dalsi)
            dalsi.close()

    def test_bez_duvodu_se_aktualizace_nezalozi(self) -> None:
        with self._bez_zapisu_nastaveni():
            okno = vytvor_nahled()
            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Nemá se potvrdit")
            okno._storno_navrhu()
            self.assertTrue(okno._navrh_formular.isHidden())
            self.assertEqual(okno._navrh_duvod.text(), "")
            self.assertEqual(okno._potvrzene_navrhy, [])
            okno._zobraz_navrh_aktualizace()
            okno._navrh_datum.set_date_value(date(2026, 4, 1))
            with patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok):
                okno._potvrdit_navrh()
            self.assertEqual(okno._potvrzene_navrhy, [])
            self.assertEqual(self._pocet_urazu(okno.accident.id), 0)
            okno.close()

    def _aktualizace(self, accident_id: int):
        return [
            verze
            for verze in accident_record_version_service.nacti_verze(accident_id)
            if verze.druh == DRUH_AKTUALIZACE
        ]

    def _blok(self, okno, oznaceni: str):
        return next(blok for blok in okno.nahled_bloky if blok.oznaceni() == oznaceni)

    def _zaloz(self, accident_date: date, name: str):
        return accident_service.create_accident(
            jmeno_prijmeni=name,
            accident_date=accident_date,
            druh_urazu=KIND_OVER_3,
            dpn_od=accident_date,
            dpn_do=date(accident_date.year, accident_date.month, min(accident_date.day + 10, 28)),
        )

    def _uloz_odeslani(self, accident_id: int) -> None:
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(
                {
                    "admin_zaslani": [
                        {
                            "key": OBLIGATION_OIP_OBU_ZASLANI,
                            "datum": "2026-03-04",
                            "cas": "09:10",
                            "zpusob": "Portál SÚIP",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
        )

    def _json_zustalo_bez_duvodu(self, accident_id: int, duvod: str) -> None:
        ulozene = json.loads(self._json(accident_id))
        self.assertNotIn("navrh_aktualizace", ulozene)
        self.assertNotIn(duvod, self._json(accident_id))
        self.assertTrue(
            any(
                row.get("key") == OBLIGATION_OIP_OBU_ZASLANI and row.get("datum") == "2026-03-04"
                for row in ulozene.get("admin_zaslani", [])
            )
        )

    def _json(self, accident_id: int) -> str:
        investigation = investigation_service.get_or_create(accident_id)
        return getattr(investigation, "zajisteni_dukazu_json", "") or ""

    def _pocet_urazu(self, accident_id: int, druh: str | None = None) -> int:
        session = get_session()
        try:
            dotaz = session.query(AccidentRecordVersion).filter(
                AccidentRecordVersion.accident_id == accident_id
            )
            if druh is not None:
                dotaz = dotaz.filter(AccidentRecordVersion.druh == druh)
            return dotaz.count()
        finally:
            session.close()

    def _pocet_duvodu(self, accident_id: int) -> int:
        session = get_session()
        try:
            return (
                session.query(AccidentRecordVersionReason)
                .join(
                    AccidentRecordVersion,
                    AccidentRecordVersionReason.version_id == AccidentRecordVersion.id,
                )
                .filter(AccidentRecordVersion.accident_id == accident_id)
                .count()
            )
        finally:
            session.close()

    def _bez_zapisu_nastaveni(self):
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
