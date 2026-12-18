"""Rozhraní podkladů k nemocenskému po souvislých úsecích DPN.

Bez příznaku migrace zůstává původní jeden řádek.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QGroupBox, QLabel

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
    migrovat_odeslani_nemocenskeho,
    stav_odeslani_useku,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    CSSZ_STATUS_REQUIRED,
    OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
    SITUACE_CIZI_ZAMESTNANEC_NA_NASEM,
    _cssz_required_unsent,
    cssz_nemocenske_is_required,
    obligation_key_from_row,
)
from moduly.kniha_urazu.ui.setreni.sekce_nemocenskeho import (
    STAV_NEVZNIKLA,
    STAV_NEVZTAHUJE,
    STAV_ODESLANO,
    STAV_ODESLAT,
    TEXT_HISTORIE,
    text_stavu,
)

ROZHODNY = date(2026, 6, 1)
CERVENA = "#f8d7da"


class TextStavuTests(unittest.TestCase):
    def test_ctyri_stavy_a_zadne_cervene_po_terminu(self) -> None:
        self.assertEqual(
            text_stavu(odeslano=False, vyzadovana=False, vyjimka=False),
            (STAV_NEVZNIKLA, "neutral"),
        )
        self.assertEqual(
            text_stavu(odeslano=False, vyzadovana=True, vyjimka=False),
            (STAV_ODESLAT, "pending"),
        )
        self.assertEqual(
            text_stavu(odeslano=True, vyzadovana=False, vyjimka=False),
            (STAV_ODESLANO, "done"),
        )
        self.assertEqual(
            text_stavu(odeslano=True, vyzadovana=True, vyjimka=True),
            (STAV_ODESLANO, "done"),
        )
        self.assertEqual(
            text_stavu(odeslano=False, vyzadovana=True, vyjimka=True),
            (STAV_NEVZTAHUJE, "neutral"),
        )
        self.assertNotIn("overdue", {druh for _text, druh in (
            text_stavu(odeslano=False, vyzadovana=True, vyjimka=False),
        )})


class AccidentDpnSicknessUiTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-sickness-ui-"))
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
        self.database = storage_module.storage_service.database_path
        from core.database.database_initializer import initialize_database

        initialize_database()
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            accident_episode_service,
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        self.episode = accident_episode_service
        self.accidents = accident_service
        self._union = patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=False,
        )
        self._union.start()

    def tearDown(self) -> None:
        self._union.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_bez_migrace_zustava_puvodni_radek(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 20))
        dialog = self._dialog(accident)
        self.assertIsNone(dialog.sekce_nemocenskeho)
        self.assertIn(CSSZ_STATUS_REQUIRED, self._vsechny_texty(dialog))
        self.assertIn(
            "ČSSZ / ÚSSZ – podklady k nemocenskému",
            [box.title() for box in dialog.findChildren(QGroupBox)],
        )
        dialog.reject()

    def test_ctyrnact_dnu_je_neutralni_a_patnact_oranzovych(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 14))
        self._migruj()
        dialog = self._dialog(accident)
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        self.assertEqual(
            dialog._obal_nemocenskeho.title(),
            "ČSSZ / ÚSSZ – nemocenské pojištění",
        )
        stav = self._stavy(dialog)
        self.assertEqual(stav, [STAV_NEVZNIKLA])
        self.assertIn("#eef2f6", self._styly(dialog)[0])
        self.assertNotIn(CERVENA, self._styly(dialog)[0])
        sekce = [label.text() for label in dialog.sekce_nemocenskeho.findChildren(QLabel)]
        self.assertNotIn("Po termínu", sekce)
        self.assertFalse(any("Lhůta" in text for text in sekce))
        self.assertNotIn(CSSZ_STATUS_REQUIRED, sekce)
        dialog.obnov_nemocenske_z_editoru(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 15),
            opakovane=[],
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(self._stavy(dialog), [STAV_ODESLAT])
        self.assertIn("#fff3cd", self._styly(dialog)[0])
        self.assertEqual(self._nacteny(accident.id).dpn_do, date(2026, 1, 14))
        dialog.reject()

    def test_odeslani_pred_povinnosti_se_ulozi_a_zahozeni_je_necha(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 10))
        raw = self._json_cssz(accident.id, poznamka="puvodni", lhuta="2026-02-01")
        self._migruj()
        dialog = self._dialog(accident)
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        blok = dialog.sekce_nemocenskeho.bloky()[0]
        blok.datum.set_date_value(date(2026, 1, 8))
        self.assertEqual(blok.stav.text(), STAV_ODESLANO)
        self.assertIn("#d9f0dd", blok.stav.styleSheet())
        self.assertTrue(dialog._nemocenske_ma_zmeny())
        dialog.reject()
        self.assertEqual(self._json_text(accident.id), raw)
        self.assertFalse(
            stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY).useky[0].splneno
        )

        dialog = self._dialog(self._nacteny(accident.id))
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        blok = dialog.sekce_nemocenskeho.bloky()[0]
        blok.datum.set_date_value(date(2026, 1, 8))
        blok.cas.setText("09:15")
        blok.zpusob.setCurrentText("E-mail")
        blok.upresneni.setText("předem")
        dialog.accept()
        ulozeno = stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY)
        self.assertTrue(ulozeno.useky[0].splneno)
        self.assertEqual(ulozeno.useky[0].odeslani.datum, date(2026, 1, 8))
        self.assertEqual(ulozeno.useky[0].odeslani.zpusob, "E-mail")
        self.assertEqual(self._cssz_json(accident.id).get("poznamka"), "puvodni")
        self.assertEqual(self._cssz_json(accident.id).get("lhuta"), "2026-02-01")
        self.assertNotIn("datum", self._cssz_json(accident.id))

        dialog = self._dialog(self._nacteny(accident.id))
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        blok = dialog.sekce_nemocenskeho.bloky()[0]
        self.assertEqual(blok.datum.get_date(), date(2026, 1, 8))
        self.assertEqual(blok.stav.text(), STAV_ODESLANO)
        blok.datum.set_date_value(date(2026, 1, 9))
        dialog.accept()
        opraveno = stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY)
        self.assertEqual(opraveno.useky[0].odeslani.datum, date(2026, 1, 9))

        dialog = self._dialog(self._nacteny(accident.id))
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        blok = dialog.sekce_nemocenskeho.bloky()[0]
        blok.datum.clear_date()
        blok.cas.clear()
        blok.zpusob.setCurrentIndex(0)
        blok.upresneni.clear()
        self.assertEqual(self._stavy(dialog), [STAV_NEVZNIKLA])
        dialog.accept()
        smazano = stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY)
        self.assertFalse(smazano.useky[0].splneno)
        self.assertIsNone(smazano.useky[0].odeslani)

    def test_cizi_zamestnanec_je_neutralni_a_odeslani_zustava_zelene(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 20))
        self._cizi(accident.id)
        self._migruj()
        dialog = self._dialog(self._nacteny(accident.id))
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        self.assertEqual(self._stavy(dialog), [STAV_NEVZTAHUJE])
        self.assertIn("#eef2f6", self._styly(dialog)[0])
        dialog.sekce_nemocenskeho.bloky()[0].datum.set_date_value(date(2026, 1, 5))
        self.assertEqual(self._stavy(dialog), [STAV_ODESLANO])
        dialog.reject()

    def test_oddelena_obdobi_se_nescitaji_a_navazujici_ano(self) -> None:
        oddelene = self._create(date(2026, 1, 1), date(2026, 1, 10))
        self._period(oddelene.id, date(2026, 3, 1), date(2026, 3, 10))
        navazujici = self._create(date(2026, 2, 1), date(2026, 2, 10))
        self._period(navazujici.id, date(2026, 2, 11), date(2026, 2, 15))
        self._migruj()
        dialog = self._dialog(oddelene)
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        self.assertEqual(self._stavy(dialog), [STAV_NEVZNIKLA, STAV_NEVZNIKLA])
        dialog.reject()
        dialog = self._dialog(navazujici)
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        self.assertEqual(len(dialog.sekce_nemocenskeho.bloky()), 1)
        self.assertEqual(self._stavy(dialog), [STAV_ODESLAT])
        self.assertIn("15 kalendářních dnů", dialog.sekce_nemocenskeho.bloky()[0].delka.text())
        dialog.reject()

    def test_navrh_pred_ulozenim_urazu_drzi_rozepsane_datum(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 10))
        self._migruj()
        dialog = self._dialog(accident)
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        blok = dialog.sekce_nemocenskeho.bloky()[0]
        blok.datum.set_date_value(date(2026, 1, 6))
        dialog.obnov_nemocenske_z_editoru(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
            opakovane=[
                {
                    "period_id": None,
                    "zahajeni": date(2026, 1, 11),
                    "ukonceni": date(2026, 1, 15),
                }
            ],
            rozhodny_den=ROZHODNY,
        )
        bloky = dialog.sekce_nemocenskeho.bloky()
        self.assertEqual(len(bloky), 1)
        self.assertEqual(bloky[0].datum.get_date(), date(2026, 1, 6))
        self.assertEqual(bloky[0].stav.text(), STAV_ODESLANO)
        self.assertIn("15.01.2026", bloky[0].title())
        self.assertEqual(self._nacteny(accident.id).dpn_do, date(2026, 1, 10))
        self.assertEqual(self._pocet_odeslani(accident.id), 0)
        dialog.accept()
        ulozeno = stav_odeslani_useku(accident.id, rozhodny_den=ROZHODNY)
        self.assertEqual(len(ulozeno.useky), 1)
        self.assertTrue(ulozeno.useky[0].splneno)
        self.assertEqual(ulozeno.useky[0].delka_dnu, 10)
        self.assertFalse(
            cssz_nemocenske_is_required(self._nacteny(accident.id), today=ROZHODNY)
        )

    def test_historie_se_nezapocita_do_zadnego_useku(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 20))
        self._period(accident.id, date(2026, 3, 1), date(2026, 3, 20))
        self._json_cssz(accident.id, predano=True, datum="2026-01-16")
        self._migruj()
        dialog = self._dialog(accident)
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        self.assertEqual(self._stavy(dialog), [STAV_ODESLAT, STAV_ODESLAT])
        historie = dialog.findChildren(QGroupBox, "HistorieNemocenskeho")
        self.assertEqual(len(historie), 1)
        texty = [label.text() for label in historie[0].findChildren(QLabel)]
        self.assertIn(TEXT_HISTORIE, texty)
        self.assertTrue(
            all(not usek.splneno for usek in stav_odeslani_useku(
                accident.id, rozhodny_den=ROZHODNY
            ).useky)
        )
        dialog.reject()
        self.assertEqual(self._pocet_odeslani(accident.id), 1)

    def test_otevreni_nezapise_a_souhrn_seznamu_cte_nesplneny_usek(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 10))
        self._period(accident.id, date(2026, 3, 1), date(2026, 3, 20))
        self._migruj()
        pred = self._pocet_odeslani(accident.id)
        dialog = self._dialog(accident)
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        self.assertIn(STAV_ODESLAT, self._stavy(dialog))
        dialog.reject()
        self.assertEqual(self._pocet_odeslani(accident.id), pred)
        nacteny = self._nacteny(accident.id)
        self.assertFalse(cssz_nemocenske_is_required(nacteny, today=ROZHODNY))
        self.assertTrue(
            _cssz_required_unsent(nacteny, {}, None, ROZHODNY)
        )

    def test_nahledove_rozlozeni_ukazuje_useky(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 20))
        self._migruj()
        dialog = self._dialog(accident, nahled_rozlozeni=True)
        dialog.obnov_nemocenske_ulozena(ROZHODNY)
        self.assertEqual(self._stavy(dialog), [STAV_ODESLAT])
        self.assertFalse(dialog._obal_nemocenskeho.isHidden())
        self.assertEqual(dialog._obal_nemocenskeho.odznak.text(), "Nevyřízeno")
        self.assertIn("#fff3cd", dialog._obal_nemocenskeho.odznak.styleSheet())
        dialog.reject()

    def _dialog(self, accident, **kwargs):
        from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog

        return SetreniDialog(accident=accident, **kwargs)

    def _create(self, dpn_od: date, dpn_do: date):
        return self.accidents.create_accident(
            jmeno_prijmeni="Jan Novák",
            accident_date=dpn_od,
            druh_urazu=(
                "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
            ),
            dpn_od=dpn_od,
            dpn_do=dpn_do,
        )

    def _nacteny(self, accident_id: int):
        return self.accidents.get_by_id(accident_id)

    def _period(self, accident_id: int, zahajeni: date, ukonceni: date) -> int:
        prehled = self.episode.pridat_opakovane_dpn(
            accident_id,
            zahajeni,
            ukonceni,
            rozhodny_den=ROZHODNY,
        )
        return int(prehled.obdobi[-1].period_id)

    def _cizi(self, accident_id: int) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            accident.dalsi_zamestnavatel_typ = SITUACE_CIZI_ZAMESTNANEC_NA_NASEM

    def _json_cssz(self, accident_id: int, **fields) -> str:
        from moduly.kniha_urazu.sluzby.investigation_service import investigation_service

        row = {"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE}
        row.update(fields)
        raw = json.dumps(
            {"admin_zaslani": [row], "dpn_employer_responsibility": {"note": "beze změny"}},
            ensure_ascii=False,
        )
        investigation_service.save_zajisteni_dukazu(accident_id, raw)
        return raw

    def _json_text(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _cssz_json(self, accident_id: int) -> dict:
        data = json.loads(self._json_text(accident_id))
        for row in data.get("admin_zaslani") or []:
            if obligation_key_from_row(row) == OBLIGATION_CSSZ_USSZ_NEMOCENSKE:
                return row
        return {}

    def _migruj(self) -> None:
        vysledek = migrovat_odeslani_nemocenskeho()
        self.assertTrue(vysledek.provedeno or vysledek.jiz_dokonceno)

    def _pocet_odeslani(self, accident_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_dpn_sickness_sends WHERE accident_id = ?",
                    (accident_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _stavy(self, dialog) -> list[str]:
        return [label.text() for label in self._stavove(dialog)]

    def _styly(self, dialog) -> list[str]:
        return [label.styleSheet() for label in self._stavove(dialog)]

    def _stavove(self, dialog) -> list[QLabel]:
        return list(dialog.findChildren(QLabel, "StavNemocenskeho"))

    def _vsechny_texty(self, dialog) -> list[str]:
        return [label.text() for label in dialog.findChildren(QLabel)]


if __name__ == "__main__":
    unittest.main()
