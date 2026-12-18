"""Chronologie data odeslání podkladů k nemocenskému.

Datum nesmí předcházet začátku úseku ani ležet za rozhodným dnem.
Odeslání před 15. dnem zůstává platné. Pozdější posun začátku DPN
uložené datum nemaže, ale nesplní jím povinnost ani nepotlačí upozornění.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
    TEXT_DATUM_PRED_ZACATKEM,
    TEXT_DATUM_V_BUDOUCNOSTI,
    NemocenskeChyba,
    duvod_data_odeslani,
    migrovat_odeslani_nemocenskeho,
    stav_odeslani_useku,
    ulozit_odeslani_useku,
    vymazat_odeslani_useku,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    applicable_obligations,
    obligations_summary_state,
)
from moduly.kniha_urazu.ui.setreni.sekce_nemocenskeho import (
    STAV_ODESLANO,
    STAV_ODESLAT,
)

ROZHODNY = date(2026, 6, 15)
KIND = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"


class DuvodDataOdeslaniTests(unittest.TestCase):
    def test_hranice_zacatku_a_rozhodneho_dne(self) -> None:
        zacatek = date(2026, 1, 1)
        den = date(2026, 1, 10)
        self.assertIsNone(duvod_data_odeslani(None, zacatek, den))
        self.assertIsNone(duvod_data_odeslani(zacatek, zacatek, den))
        self.assertIsNone(duvod_data_odeslani(date(2026, 1, 2), zacatek, den))
        self.assertIsNone(duvod_data_odeslani(den, zacatek, den))
        self.assertEqual(
            duvod_data_odeslani(date(2025, 12, 31), zacatek, den),
            TEXT_DATUM_PRED_ZACATKEM,
        )
        self.assertEqual(
            duvod_data_odeslani(date(2026, 1, 11), zacatek, den),
            TEXT_DATUM_V_BUDOUCNOSTI,
        )


class AccidentDpnSicknessDateTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-sickness-date-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.session = session_module
        from core.database.database_initializer import initialize_database

        initialize_database()
        from core.dashboard.attention_item import ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS
        from core.dashboard.attention_service import get_attention_items
        from moduly.agenda.sluzby.agenda_service import get_agenda_items
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        self.item_type = ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS
        self.attention = get_attention_items
        self.agenda = get_agenda_items
        self.accidents = accident_service

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_neplatne_datum_se_nezapise_a_pred_patnactym_dnem_ano(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 20))
        with self.assertRaises(NemocenskeChyba) as pred:
            self._odeslat(accident.id, date(2025, 12, 31), date(2026, 6, 15))
        self.assertEqual(str(pred.exception), TEXT_DATUM_PRED_ZACATKEM)
        self.assertEqual(self._pocet(accident.id), 0)
        with self.assertRaises(NemocenskeChyba) as budouci:
            self._odeslat(accident.id, date(2026, 1, 11), date(2026, 1, 10))
        self.assertEqual(str(budouci.exception), TEXT_DATUM_V_BUDOUCNOSTI)
        self.assertEqual(self._pocet(accident.id), 0)

        self._odeslat(accident.id, date(2026, 1, 2), date(2026, 1, 2))
        druhy_den = stav_odeslani_useku(accident.id, rozhodny_den=date(2026, 1, 2))
        self.assertFalse(druhy_den.useky[0].vyzadovana)
        self.assertTrue(druhy_den.useky[0].splneno)
        self.assertEqual(druhy_den.useky[0].odeslani.datum, date(2026, 1, 2))

        self._odeslat(accident.id, date(2026, 1, 20), ROZHODNY)
        po_ukonceni = stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY)
        self.assertTrue(po_ukonceni.useky[0].splneno)
        self.assertEqual(po_ukonceni.useky[0].odeslani.datum, date(2026, 1, 20))
        self._migruj()
        self.assertEqual(self._polozky(accident.id), [])

    def test_posun_zacatku_ponecha_datum_a_vrati_upozorneni(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 2, 28))
        self._odeslat(accident.id, date(2026, 1, 5), ROZHODNY)
        self._migruj()
        self._posun_zacatek(accident.id, date(2026, 1, 10))
        stav = stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY)
        self.assertEqual(stav.useky[0].odeslani.datum, date(2026, 1, 5))
        self.assertTrue(stav.useky[0].odeslani.predano)
        self.assertFalse(stav.useky[0].splneno)
        self.assertTrue(stav.useky[0].vyzadovana)
        self.assertEqual(self._pocet(accident.id), 1)
        self.assertEqual(len(self._polozky(accident.id)), 1)
        self.assertEqual(len(self._agenda(accident.id)), 1)
        self.assertEqual(self._souhrn(accident.id), "waiting")

        self._odeslat(accident.id, date(2026, 1, 10), ROZHODNY)
        self.assertEqual(self._polozky(accident.id), [])
        self.assertEqual(self._souhrn(accident.id), "done")
        vymazat_odeslani_useku(accident.id, None)
        self.assertEqual(len(self._polozky(accident.id)), 1)
        self.assertEqual(self._souhrn(accident.id), "waiting")

    def test_ui_upozorni_odmitne_zapis_a_umozni_opravu_i_vymazani(self) -> None:
        from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog

        accident = self._create(date(2026, 1, 1), date(2026, 2, 28))
        self._migruj()
        dialog = SetreniDialog(accident=self._nacteny(accident.id))
        blok = dialog.sekce_nemocenskeho.bloky()[0]
        blok.datum.set_date_value(date(2025, 12, 20))
        self.assertFalse(blok.odeslano())
        self.assertEqual(blok.stav.text(), STAV_ODESLAT)
        self.assertEqual(blok.upozorneni.text(), TEXT_DATUM_PRED_ZACATKEM)
        self.assertFalse(blok.upozorneni.isHidden())
        with patch(
            "moduly.kniha_urazu.ui.setreni.setreni_dialog.QMessageBox.warning"
        ) as warning:
            self.assertFalse(dialog._persist())
        self.assertEqual(warning.call_args.args[1], "ČSSZ / ÚSSZ – nemocenské pojištění")
        self.assertEqual(warning.call_args.args[2], TEXT_DATUM_PRED_ZACATKEM)
        self.assertEqual(self._pocet(accident.id), 0)

        blok.datum.set_date_value(blok.rozhodny_den + timedelta(days=1))
        self.assertEqual(blok.upozorneni.text(), TEXT_DATUM_V_BUDOUCNOSTI)
        self.assertEqual(blok.stav.text(), STAV_ODESLAT)
        with patch(
            "moduly.kniha_urazu.ui.setreni.setreni_dialog.QMessageBox.warning"
        ):
            self.assertFalse(dialog._persist())
        self.assertEqual(self._pocet(accident.id), 0)

        blok.datum.set_date_value(date(2026, 1, 2))
        self.assertTrue(blok.odeslano())
        self.assertEqual(blok.stav.text(), STAV_ODESLANO)
        self.assertTrue(blok.upozorneni.isHidden())
        self.assertTrue(dialog._persist())
        self.assertEqual(
            stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY).useky[0].odeslani.datum,
            date(2026, 1, 2),
        )
        self.assertEqual(self._polozky(accident.id), [])

        blok.datum.set_date_value(date(2025, 12, 20))
        with patch(
            "moduly.kniha_urazu.ui.setreni.setreni_dialog.QMessageBox.warning"
        ):
            self.assertFalse(dialog._persist())
        self.assertEqual(
            stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY).useky[0].odeslani.datum,
            date(2026, 1, 2),
        )
        dialog.close()

        self._posun_zacatek(accident.id, date(2026, 1, 10))
        znovu = SetreniDialog(accident=self._nacteny(accident.id))
        ulozeny = znovu.sekce_nemocenskeho.bloky()[0]
        self.assertEqual(ulozeny.datum.get_date(), date(2026, 1, 2))
        self.assertEqual(ulozeny.upozorneni.text(), TEXT_DATUM_PRED_ZACATKEM)
        self.assertEqual(ulozeny.stav.text(), STAV_ODESLAT)
        self.assertEqual(len(self._polozky(accident.id)), 1)
        self.assertEqual(self._souhrn(accident.id), "waiting")
        ulozeny.datum.set_date_value(date(2026, 1, 10))
        self.assertTrue(ulozeny.upozorneni.isHidden())
        self.assertTrue(znovu._persist())
        self.assertEqual(self._polozky(accident.id), [])

        ulozeny.datum.clear_date()
        self.assertTrue(ulozeny.upozorneni.isHidden())
        self.assertEqual(ulozeny.stav.text(), STAV_ODESLAT)
        self.assertTrue(znovu._persist())
        self.assertEqual(self._pocet(accident.id), 0)
        self.assertEqual(len(self._polozky(accident.id)), 1)
        self.assertEqual(len(self._agenda(accident.id)), 1)
        znovu.close()

    def _create(self, dpn_od: date, dpn_do: date | None):
        return self.accidents.create_accident(
            jmeno_prijmeni="Jan Novák",
            accident_date=dpn_od,
            druh_urazu=KIND,
            dpn_od=dpn_od,
            dpn_do=dpn_do,
        )

    def _nacteny(self, accident_id: int):
        return self.accidents.get_by_id(accident_id)

    def _odeslat(self, accident_id: int, datum: date, rozhodny_den: date) -> None:
        ulozit_odeslani_useku(
            accident_id,
            None,
            predano=True,
            kompletni=None,
            datum=datum,
            cas=None,
            zpusob="Datová schránka",
            upresneni=None,
            rozhodny_den=rozhodny_den,
        )

    def _posun_zacatek(self, accident_id: int, zahajeni: date) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            accident.dpn_od = zahajeni

    def _migruj(self) -> None:
        vysledek = migrovat_odeslani_nemocenskeho()
        self.assertTrue(vysledek.provedeno or vysledek.jiz_dokonceno)

    def _pocet(self, accident_id: int) -> int:
        from moduly.kniha_urazu.modely.accident_dpn_evidence import AccidentDpnSicknessSend

        with self.session.transaction() as session:
            return len(
                session.query(AccidentDpnSicknessSend)
                .filter(AccidentDpnSicknessSend.accident_id == accident_id)
                .all()
            )

    def _polozky(self, accident_id: int):
        return [
            item
            for item in self.attention(today=ROZHODNY)
            if item.item_type == self.item_type and int(item.source_id) == accident_id
        ]

    def _agenda(self, accident_id: int):
        return [
            item
            for item in self.agenda(today=ROZHODNY)
            if item.item_type == self.item_type and int(item.source_id) == accident_id
        ]

    def _souhrn(self, accident_id: int) -> str | None:
        accident = self._nacteny(accident_id)
        radky = [
            {"key": item.key, "datum": "2026-01-20"}
            for item in applicable_obligations(accident, saved_data={})
        ]
        return obligations_summary_state(
            accident,
            radky,
            ROZHODNY,
            saved_data={"admin_zaslani": radky},
        )


if __name__ == "__main__":
    unittest.main()
