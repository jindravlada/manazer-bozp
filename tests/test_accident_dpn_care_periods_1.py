"""Péče a prohlídka po obdobích DPN. Ostrá databáze se neotevírá.

Rozhraní, pracovní plocha a Agenda se nemění. Původní JSON zůstává.
"""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from moduly.kniha_urazu.sluzby.accident_dpn_care import (
    EXAM_REQUIRED_NO,
    EXAM_REQUIRED_YES,
    RETURN_MODE_NOT_STARTED,
    RETURN_MODE_SAME,
)
from moduly.kniha_urazu.sluzby.accident_dpn_care_periods import (
    MIGRACE_PECE_NAVRATU,
    MigracePeceChyba,
    PeceNavratChyba,
    migrovat_peci_a_navraty,
    ulozit_navrat,
    ulozit_spolecne_udaje,
    vypocitat_povinnosti_prohlidek,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import accident_episode_service

ROZHODNY = date(2026, 12, 31)
NAVRA = date(2026, 4, 20)


class AccidentDpnCarePeriodTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-dpn-care-"))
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

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_sloupce_jsou_volitelne_a_doplneni_je_neprepisuje(self) -> None:
        from core.database.database_initializer import _ensure_mapped_columns
        from moduly.kniha_urazu.modely.accident_dpn_evidence import (
            AccidentDpnCareReturn,
        )

        info = self._column("accident_dpn_care_returns", "exam_date")
        self.assertEqual(info["notnull"], 0)
        self.assertEqual(
            self._column("accident_dpn_care_returns", "work_category")["notnull"],
            0,
        )
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        ulozit_navrat(
            accident_id,
            None,
            datum_navratu=None,
            zpusob_navratu=RETURN_MODE_SAME,
            datum_prohlidky=date(2026, 1, 12),
            vysledek_prohlidky=None,
            duvod_prohlidky=None,
            kategorie_prace=None,
            profesni_riziko=None,
        )
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "ALTER TABLE accident_dpn_care_returns DROP COLUMN exam_date"
            )
            connection.commit()
        finally:
            connection.close()
        _ensure_mapped_columns(AccidentDpnCareReturn)
        _ensure_mapped_columns(AccidentDpnCareReturn)
        self.assertIsNone(self._navrat(accident_id, None)["exam_date"])
        self.assertEqual(self._navrat(accident_id, None)["return_mode"], RETURN_MODE_SAME)

    def test_migrace_prenese_jen_skutecne_udaje_a_json_ponecha(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 3, 15))
        raw = json.dumps(
            {
                "dpn_care_return": {
                    "category_1_no_risk": EXAM_REQUIRED_NO,
                    "severe_consequences": EXAM_REQUIRED_YES,
                    "exam_date": "2026-03-20",
                    "exam_result": "zdravotně způsobilý",
                    "return_date": "2026-03-18",
                    "return_mode": RETURN_MODE_SAME,
                    "exam_required": EXAM_REQUIRED_YES,
                    "exam_deadline": "2026-03-25",
                },
                "dpn_employer_responsibility": {"note": "beze změny"},
            },
            ensure_ascii=False,
        )
        self._json(accident_id, raw)
        self._period(accident_id, date(2026, 4, 1), date(2026, 4, 10))
        result = migrovat_peci_a_navraty()
        self.assertTrue(result.provedeno)
        self.assertEqual(result.pocet_navratu, 1)
        self.assertEqual(result.pocet_spolecnych, 1)
        self.assertEqual(self._json_text(accident_id), raw)
        shared = self._shared(accident_id)
        self.assertIsNone(shared["work_category"])
        self.assertIsNone(shared["professional_risk"])
        self.assertEqual(shared["severe_consequences"], EXAM_REQUIRED_YES)
        primary = self._navrat(accident_id, None)
        self.assertEqual(primary["exam_date"], "2026-03-20")
        self.assertEqual(primary["return_date"], "2026-03-18")
        self.assertIsNone(primary["work_category"])
        self.assertEqual(self._pocet_navratu(accident_id), 1)
        second = migrovat_peci_a_navraty()
        self.assertTrue(second.jiz_dokonceno)
        self.assertEqual(self._pocet_navratu(accident_id), 1)
        self.assertEqual(self._json_text(accident_id), raw)
        self._smazat_priznak()
        again = migrovat_peci_a_navraty()
        self.assertTrue(again.provedeno)
        self.assertEqual(self._navrat(accident_id, None)["exam_date"], "2026-03-20")
        self.assertEqual(self._pocet_navratu(accident_id), 1)
        self.assertEqual(self._json_text(accident_id), raw)

    def test_kategorie_bez_rizika_se_prenese_jen_pri_jednoznacne_odpovedi(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        raw = json.dumps(
            {"dpn_care_return": {"category_1_no_risk": EXAM_REQUIRED_YES}},
            ensure_ascii=False,
        )
        self._json(accident_id, raw)
        migrovat_peci_a_navraty()
        shared = self._shared(accident_id)
        self.assertEqual(shared["work_category"], "1")
        self.assertEqual(shared["professional_risk"], EXAM_REQUIRED_NO)
        self.assertEqual(self._pocet_navratu(accident_id), 0)
        self.assertEqual(self._json_text(accident_id), raw)

    def test_neshoda_migraci_zrusi_a_json_zustane(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        raw = json.dumps(
            {"dpn_care_return": {"exam_date": "2026-02-02"}},
            ensure_ascii=False,
        )
        self._json(accident_id, raw)
        with self.session.transaction() as session:
            from moduly.kniha_urazu.modely.accident_dpn_evidence import (
                AccidentDpnCareReturn,
            )

            session.add(
                AccidentDpnCareReturn(
                    accident_id=accident_id,
                    period_id=None,
                    poradi=1,
                    exam_date=date(2026, 1, 5),
                )
            )
        with self.assertRaises(MigracePeceChyba):
            migrovat_peci_a_navraty()
        self.assertEqual(self._navrat(accident_id, None)["exam_date"], "2026-01-05")
        self.assertEqual(self._json_text(accident_id), raw)
        self.assertFalse(self._priznak())

    def test_selhani_zalohy_nic_nezapise(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        raw = json.dumps(
            {"dpn_care_return": {"return_mode": RETURN_MODE_SAME}},
            ensure_ascii=False,
        )
        self._json(accident_id, raw)
        with patch(
            "core.backup.safety_backup.create_verified_application_safety_backup",
            side_effect=ValueError("zálohu se nepodařilo ověřit"),
        ):
            with self.assertRaises(MigracePeceChyba):
                migrovat_peci_a_navraty()
        self.assertEqual(self._pocet_navratu(accident_id), 0)
        self.assertEqual(self._json_text(accident_id), raw)
        self.assertFalse(self._priznak())

    def test_oddelena_obdobi_se_nescitaji_a_navazujici_jsou_jedno_preruseni(self) -> None:
        oddelena = self._accident(date(2026, 1, 1), date(2026, 1, 28))
        self._period(oddelena, date(2026, 1, 30), date(2026, 2, 26))
        vysledek = vypocitat_povinnosti_prohlidek(oddelena, rozhodny_den=ROZHODNY)
        self.assertTrue(vysledek.lze_vypocitat)
        self.assertEqual(len(vysledek.povinnosti), 2)
        self.assertTrue(all(not polozka.vyzadovana for polozka in vysledek.povinnosti))
        self.assertEqual(
            [polozka.delka_dnu for polozka in vysledek.povinnosti],
            [28, 28],
        )

        navazujici = self._accident(date(2026, 1, 1), date(2026, 1, 28))
        self._period(navazujici, date(2026, 1, 29), date(2026, 2, 25))
        presne = vypocitat_povinnosti_prohlidek(navazujici, rozhodny_den=ROZHODNY)
        self.assertEqual(len(presne.povinnosti), 1)
        self.assertEqual(presne.povinnosti[0].delka_dnu, 56)
        self.assertFalse(presne.povinnosti[0].vyzadovana)

        delsi = self._accident(date(2026, 1, 1), date(2026, 1, 28))
        period_id = self._period(delsi, date(2026, 1, 29), date(2026, 2, 26))
        jedno = vypocitat_povinnosti_prohlidek(delsi, rozhodny_den=ROZHODNY)
        self.assertEqual(len(jedno.povinnosti), 1)
        self.assertEqual(jedno.povinnosti[0].delka_dnu, 57)
        self.assertTrue(jedno.povinnosti[0].vyzadovana)
        self.assertTrue(jedno.povinnosti[0].duvod_delky)
        self.assertEqual(jedno.povinnosti[0].period_id, period_id)
        self.assertFalse(jedno.povinnosti[0].splnena)

    def test_prodlouzeni_zachova_historickou_prohlidku_a_nesplni_dalsi_navrat(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 2, 20))
        ulozit_navrat(
            accident_id,
            None,
            datum_navratu=date(2026, 2, 21),
            zpusob_navratu=RETURN_MODE_SAME,
            datum_prohlidky=date(2026, 2, 23),
            vysledek_prohlidky="zdravotně způsobilý",
            duvod_prohlidky="po prvním úseku",
            kategorie_prace=None,
            profesni_riziko=None,
        )
        pred = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(len(pred.povinnosti), 1)
        self.assertEqual(pred.povinnosti[0].delka_dnu, 51)
        self.assertTrue(pred.povinnosti[0].splnena)
        self.assertIsNone(pred.povinnosti[0].historicka_prohlidka)

        otevrene = self._period(accident_id, date(2026, 2, 21), None)
        behem = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=date(2026, 3, 1))
        self.assertEqual(behem.povinnosti, ())
        self.assertEqual(self._navrat(accident_id, None)["exam_date"], "2026-02-23")

        accident_episode_service.upravit_opakovane_dpn(
            accident_id,
            otevrene,
            date(2026, 2, 21),
            date(2026, 3, 20),
            rozhodny_den=ROZHODNY,
        )
        po = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(len(po.povinnosti), 1)
        self.assertEqual(po.povinnosti[0].period_id, otevrene)
        self.assertGreater(po.povinnosti[0].delka_dnu, 56)
        self.assertTrue(po.povinnosti[0].vyzadovana)
        self.assertFalse(po.povinnosti[0].splnena)
        self.assertIsNone(po.povinnosti[0].datum_prohlidky)
        self.assertEqual(po.povinnosti[0].historicka_prohlidka, date(2026, 2, 23))
        self.assertEqual(self._navrat(accident_id, None)["exam_date"], "2026-02-23")
        self.assertEqual(self._navrat(accident_id, None)["exam_reason"], "po prvním úseku")

    def test_vyjimka_lhuta_a_individualni_kategorie(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 2, 26))
        ulozit_spolecne_udaje(
            accident_id,
            kategorie_prace="1",
            profesni_riziko=EXAM_REQUIRED_NO,
            tezke_nasledky=None,
            bezvedomi_nebo_tezka_ujma=None,
            predpoklad_zmeny_zpusobilosti=None,
        )
        ulozit_navrat(
            accident_id,
            None,
            datum_navratu=NAVRA,
            zpusob_navratu=RETURN_MODE_SAME,
            datum_prohlidky=None,
            vysledek_prohlidky=None,
            duvod_prohlidky=None,
            kategorie_prace=None,
            profesni_riziko=None,
        )
        vyjimka = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(len(vyjimka.povinnosti), 1)
        polozka = vyjimka.povinnosti[0]
        self.assertEqual(polozka.delka_dnu, 57)
        self.assertFalse(polozka.vyzadovana)
        self.assertTrue(polozka.vyjimka_kategorie_1_bez_rizika)
        self.assertEqual(polozka.kategorie_prace, "1")
        self.assertTrue(polozka.kategorie_ze_spolecnych_udaju)
        self.assertTrue(polozka.riziko_ze_spolecnych_udaju)
        self.assertIsNone(polozka.lhuta)

        ulozit_navrat(
            accident_id,
            None,
            datum_navratu=NAVRA,
            zpusob_navratu=RETURN_MODE_SAME,
            datum_prohlidky=None,
            vysledek_prohlidky=None,
            duvod_prohlidky=None,
            kategorie_prace="3",
            profesni_riziko=None,
        )
        individualni = vypocitat_povinnosti_prohlidek(
            accident_id, rozhodny_den=ROZHODNY
        ).povinnosti[0]
        self.assertEqual(individualni.kategorie_prace, "3")
        self.assertFalse(individualni.kategorie_ze_spolecnych_udaju)
        self.assertEqual(individualni.profesni_riziko, EXAM_REQUIRED_NO)
        self.assertTrue(individualni.riziko_ze_spolecnych_udaju)
        self.assertTrue(individualni.vyzadovana)
        self.assertFalse(individualni.vyjimka_kategorie_1_bez_rizika)
        self.assertEqual(individualni.lhuta, date(2026, 4, 27))

        ulozit_navrat(
            accident_id,
            None,
            datum_navratu=NAVRA,
            zpusob_navratu=RETURN_MODE_NOT_STARTED,
            datum_prohlidky=None,
            vysledek_prohlidky=None,
            duvod_prohlidky=None,
            kategorie_prace="3",
            profesni_riziko=None,
        )
        bez_nastupu = vypocitat_povinnosti_prohlidek(
            accident_id, rozhodny_den=ROZHODNY
        ).povinnosti[0]
        self.assertTrue(bez_nastupu.vyzadovana)
        self.assertIsNone(bez_nastupu.lhuta)

        ulozit_spolecne_udaje(
            accident_id,
            kategorie_prace="1",
            profesni_riziko=EXAM_REQUIRED_NO,
            tezke_nasledky=EXAM_REQUIRED_YES,
            bezvedomi_nebo_tezka_ujma=None,
            predpoklad_zmeny_zpusobilosti=None,
        )
        ulozit_navrat(
            accident_id,
            None,
            datum_navratu=None,
            zpusob_navratu=RETURN_MODE_SAME,
            datum_prohlidky=None,
            vysledek_prohlidky=None,
            duvod_prohlidky=None,
            kategorie_prace=None,
            profesni_riziko=None,
        )
        kvuli_nasledkum = vypocitat_povinnosti_prohlidek(
            accident_id, rozhodny_den=ROZHODNY
        ).povinnosti[0]
        self.assertTrue(kvuli_nasledkum.vyzadovana)
        self.assertTrue(kvuli_nasledkum.vyjimka_kategorie_1_bez_rizika)
        self.assertFalse(kvuli_nasledkum.duvod_delky)
        self.assertIsNone(kvuli_nasledkum.lhuta)

    def test_neplatna_kategorie_a_cizi_obdobi_se_odmitnou(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        with self.assertRaises(PeceNavratChyba):
            ulozit_spolecne_udaje(
                accident_id,
                kategorie_prace="9",
                profesni_riziko=None,
                tezke_nasledky=None,
                bezvedomi_nebo_tezka_ujma=None,
                predpoklad_zmeny_zpusobilosti=None,
            )
        with self.assertRaises(PeceNavratChyba):
            ulozit_navrat(
                accident_id,
                9999,
                datum_navratu=None,
                zpusob_navratu=None,
                datum_prohlidky=None,
                vysledek_prohlidky=None,
                duvod_prohlidky=None,
                kategorie_prace=None,
                profesni_riziko=None,
            )

    def test_nasledna_prohlidka_vyporada_jen_starsí_povinnosti(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        ulozit_spolecne_udaje(
            accident_id,
            kategorie_prace=None,
            profesni_riziko=None,
            tezke_nasledky=EXAM_REQUIRED_YES,
            bezvedomi_nebo_tezka_ujma=None,
            predpoklad_zmeny_zpusobilosti=None,
        )
        self._zapis_navrat(accident_id, None, date(2026, 1, 12))
        druhe = self._period(accident_id, date(2026, 1, 20), date(2026, 1, 28))
        self._zapis_navrat(accident_id, druhe, date(2026, 1, 30), date(2026, 2, 2))

        prvni, druha = vypocitat_povinnosti_prohlidek(
            accident_id, rozhodny_den=ROZHODNY
        ).povinnosti
        self.assertTrue(prvni.splnena)
        self.assertTrue(prvni.splnena_naslednou)
        self.assertIsNone(prvni.datum_prohlidky)
        self.assertEqual(prvni.nasledna_prohlidka, date(2026, 2, 2))
        self.assertIsNotNone(prvni.lhuta)
        self.assertTrue(druha.splnena)
        self.assertFalse(druha.splnena_naslednou)
        self.assertEqual(druha.datum_prohlidky, date(2026, 2, 2))
        self.assertIsNone(self._navrat(accident_id, None)["exam_date"])

        self._zapis_navrat(accident_id, druhe, date(2026, 1, 30), date(2026, 1, 5))
        brzy = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertFalse(brzy.povinnosti[0].splnena)
        self.assertTrue(brzy.povinnosti[1].splnena)
        self.assertFalse(brzy.povinnosti[1].splnena_naslednou)

        self._zapis_navrat(accident_id, druhe, date(2026, 1, 30), None)
        bez = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertFalse(bez.povinnosti[0].splnena)
        self.assertFalse(bez.povinnosti[1].splnena)

        self._zapis_navrat(accident_id, None, date(2026, 1, 12), date(2026, 1, 15))
        self._zapis_navrat(accident_id, druhe, date(2026, 1, 30), date(2026, 3, 1))
        vlastni = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(vlastni.povinnosti[0].datum_prohlidky, date(2026, 1, 15))
        self.assertFalse(vlastni.povinnosti[0].splnena_naslednou)
        self.assertIsNone(vlastni.povinnosti[0].nasledna_prohlidka)

        self._zapis_navrat(accident_id, None, date(2026, 1, 12), None)
        self._zapis_navrat(accident_id, druhe, date(2026, 1, 30), date(2026, 2, 2))
        treti = self._period(accident_id, date(2026, 4, 1), date(2026, 4, 10))
        self._zapis_navrat(accident_id, treti, date(2026, 4, 13), None)
        po_vzniku = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertTrue(po_vzniku.povinnosti[0].splnena_naslednou)
        self.assertEqual(po_vzniku.povinnosti[0].nasledna_prohlidka, date(2026, 2, 2))
        self.assertFalse(po_vzniku.povinnosti[2].splnena)

        ctvrte = self._period(accident_id, date(2026, 5, 1), date(2026, 5, 10))
        self._zapis_navrat(accident_id, ctvrte, date(2026, 5, 11), date(2026, 5, 20))
        nejblizsi = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(nejblizsi.povinnosti[0].nasledna_prohlidka, date(2026, 2, 2))
        self.assertTrue(nejblizsi.povinnosti[2].splnena_naslednou)
        self.assertEqual(nejblizsi.povinnosti[2].nasledna_prohlidka, date(2026, 5, 20))
        self.assertIsNone(self._navrat(accident_id, treti)["exam_date"])
        self.assertFalse(nejblizsi.povinnosti[1].splnena_naslednou)

    def test_prekryv_povinnost_nevypocte(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_dpn_periods(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2026-01-10', '2026-01-25')",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()
        vysledek = vypocitat_povinnosti_prohlidek(accident_id, rozhodny_den=ROZHODNY)
        self.assertFalse(vysledek.lze_vypocitat)
        self.assertEqual(vysledek.povinnosti, ())

    def test_start_aplikace_prenese_peci_jednou(self) -> None:
        from core.database.database_initializer import run_kniha_urazu_release_4_3_1_updates

        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 15))
        raw = json.dumps(
            {
                "dpn_care_return": {
                    "exam_date": "2026-01-20",
                    "return_mode": RETURN_MODE_SAME,
                }
            },
            ensure_ascii=False,
        )
        self._json(accident_id, raw)
        run_kniha_urazu_release_4_3_1_updates()
        self.assertTrue(self._priznak())
        self.assertEqual(self._navrat(accident_id, None)["exam_date"], "2026-01-20")
        self.assertEqual(self._json_text(accident_id), raw)
        run_kniha_urazu_release_4_3_1_updates()
        self.assertEqual(self._pocet_navratu(accident_id), 1)
        self.assertEqual(self._json_text(accident_id), raw)

    def _accident(self, dpn_od: date, dpn_do: date) -> int:
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = Accident(
                number="1/2026",
                year=2026,
                jmeno_prijmeni="Jan Novák",
                dpn_od=dpn_od,
                dpn_do=dpn_do,
            )
            session.add(accident)
            session.flush()
            return int(accident.id)

    def _json(self, accident_id: int, raw: str) -> None:
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        with self.session.transaction() as session:
            session.add(
                AccidentInvestigation(
                    accident_id=accident_id,
                    zajisteni_dukazu_json=raw,
                )
            )

    def _zapis_navrat(
        self,
        accident_id: int,
        period_id: int | None,
        navrat: date,
        prohlidka: date | None = None,
    ) -> None:
        ulozit_navrat(
            accident_id,
            period_id,
            datum_navratu=navrat,
            zpusob_navratu=RETURN_MODE_SAME,
            datum_prohlidky=prohlidka,
            vysledek_prohlidky=None,
            duvod_prohlidky=None,
            kategorie_prace=None,
            profesni_riziko=None,
        )

    def _period(self, accident_id: int, zahajeni: date, ukonceni: date | None) -> int:
        prehled = accident_episode_service.pridat_opakovane_dpn(
            accident_id,
            zahajeni,
            ukonceni,
            rozhodny_den=ROZHODNY,
        )
        return int(prehled.obdobi[-1].period_id)

    def _navrat(self, accident_id: int, period_id: int | None) -> dict:
        connection = sqlite3.connect(str(self.database))
        try:
            if period_id is None:
                row = connection.execute(
                    "SELECT exam_date, return_date, return_mode, exam_reason, "
                    "work_category FROM accident_dpn_care_returns "
                    "WHERE accident_id = ? AND period_id IS NULL AND poradi = 1",
                    (accident_id,),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT exam_date, return_date, return_mode, exam_reason, "
                    "work_category FROM accident_dpn_care_returns "
                    "WHERE accident_id = ? AND period_id = ? AND poradi = 1",
                    (accident_id, period_id),
                ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return {
            "exam_date": row[0],
            "return_date": row[1],
            "return_mode": row[2],
            "exam_reason": row[3],
            "work_category": row[4],
        }

    def _shared(self, accident_id: int) -> dict:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT work_category, professional_risk, severe_consequences "
                "FROM accident_dpn_care_shared WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return {
            "work_category": row[0],
            "professional_risk": row[1],
            "severe_consequences": row[2],
        }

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

    def _pocet_navratu(self, accident_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_dpn_care_returns "
                    "WHERE accident_id = ?",
                    (accident_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _priznak(self) -> bool:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT 1 FROM data_migration_flags WHERE name = ?",
                (MIGRACE_PECE_NAVRATU,),
            ).fetchone()
        finally:
            connection.close()
        return row is not None

    def _smazat_priznak(self) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "DELETE FROM data_migration_flags WHERE name = ?",
                (MIGRACE_PECE_NAVRATU,),
            )
            connection.commit()
        finally:
            connection.close()

    def _column(self, table: str, name: str) -> dict:
        connection = sqlite3.connect(str(self.database))
        try:
            for row in connection.execute(f"PRAGMA table_info({table})"):
                if row[1] == name:
                    return {"notnull": row[3]}
        finally:
            connection.close()
        self.fail(f"Chybí sloupec {name}")
        return {}
