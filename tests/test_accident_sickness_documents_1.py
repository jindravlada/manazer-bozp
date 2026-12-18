"""Podklady k nemocenskému po souvislých úsecích DPN.

Ostrá databáze se neotevírá. Evidence splnění, rozhraní a upozornění se nemění.
"""

from __future__ import annotations

import importlib
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske import (
    vypocitat_podklady_nemocenskeho,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    ZDROJ_OPAKOVANE,
    ZDROJ_PRVOTNI,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    SITUACE_CIZI_ZAMESTNANEC_NA_NASEM,
    cssz_nemocenske_is_required,
)


ROZHODNY = date(2026, 6, 1)


class AccidentSicknessDocumentsTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-sickness-"))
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

        self.episode = accident_episode_service

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_hranice_15_dne_a_probihajici_usek(self) -> None:
        ctrnact = self._accident(date(2026, 3, 1), date(2026, 3, 14))
        kratky = vypocitat_podklady_nemocenskeho(
            ctrnact,
            rozhodny_den=date(2026, 3, 20),
        )
        self.assertTrue(kratky.lze_vypocitat)
        self.assertEqual(kratky.useky[0].delka_dnu, 14)
        self.assertFalse(kratky.useky[0].vyzadovana)
        self.assertEqual(kratky.useky[0].identita_zdroj, ZDROJ_PRVOTNI)
        self.assertIsNone(kratky.useky[0].identita_obdobi)

        patnact = self._accident(date(2026, 3, 1), date(2026, 3, 15))
        dlouhy = vypocitat_podklady_nemocenskeho(
            patnact,
            rozhodny_den=date(2026, 3, 20),
        )
        self.assertEqual(dlouhy.useky[0].delka_dnu, 15)
        self.assertTrue(dlouhy.useky[0].vyzadovana)

        probiha = self._accident(date(2026, 5, 1), None)
        pred = vypocitat_podklady_nemocenskeho(
            probiha,
            rozhodny_den=date(2026, 5, 14),
        )
        self.assertTrue(pred.useky[0].probiha)
        self.assertEqual(pred.useky[0].delka_dnu, 14)
        self.assertFalse(pred.useky[0].vyzadovana)
        po = vypocitat_podklady_nemocenskeho(
            probiha,
            rozhodny_den=date(2026, 5, 15),
        )
        self.assertEqual(po.useky[0].delka_dnu, 15)
        self.assertTrue(po.useky[0].vyzadovana)

        budouci_konec = self._accident(date(2026, 6, 10), date(2026, 8, 1))
        omezeny = vypocitat_podklady_nemocenskeho(
            budouci_konec,
            rozhodny_den=date(2026, 6, 10),
        )
        self.assertEqual(omezeny.useky[0].delka_dnu, 1)
        self.assertTrue(omezeny.useky[0].probiha)
        self.assertFalse(omezeny.useky[0].vyzadovana)

    def test_oddelene_useky_se_nescitaji_a_navazujici_ano(self) -> None:
        oddelene = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        self._period(oddelene, date(2026, 1, 20), date(2026, 1, 29))
        vysledek = vypocitat_podklady_nemocenskeho(oddelene, rozhodny_den=ROZHODNY)
        self.assertEqual(len(vysledek.useky), 2)
        self.assertEqual([usek.delka_dnu for usek in vysledek.useky], [10, 10])
        self.assertTrue(all(not usek.vyzadovana for usek in vysledek.useky))
        self.assertEqual(vysledek.useky[0].identita_zdroj, ZDROJ_PRVOTNI)
        self.assertEqual(vysledek.useky[1].identita_zdroj, ZDROJ_OPAKOVANE)

        jedno_dlouhe = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        druhe = self._period(jedno_dlouhe, date(2026, 2, 1), date(2026, 2, 20))
        casti = vypocitat_podklady_nemocenskeho(jedno_dlouhe, rozhodny_den=ROZHODNY)
        self.assertEqual([usek.vyzadovana for usek in casti.useky], [False, True])
        self.assertEqual(casti.useky[1].identita_obdobi, druhe)
        self.assertEqual(casti.useky[1].delka_dnu, 20)

        navazujici = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        self._period(navazujici, date(2026, 1, 11), date(2026, 1, 15))
        jeden = vypocitat_podklady_nemocenskeho(navazujici, rozhodny_den=ROZHODNY)
        self.assertEqual(len(jeden.useky), 1)
        self.assertEqual(jeden.useky[0].delka_dnu, 15)
        self.assertTrue(jeden.useky[0].vyzadovana)
        self.assertEqual(jeden.useky[0].zahajeni, date(2026, 1, 1))
        self.assertEqual(jeden.useky[0].ukonceni, date(2026, 1, 15))

    def test_prodlouzeni_zachova_identitu_prvniho_obdobi(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        pred = vypocitat_podklady_nemocenskeho(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(pred.useky[0].identita_zdroj, ZDROJ_PRVOTNI)
        self.assertFalse(pred.useky[0].vyzadovana)

        self._period(accident_id, date(2026, 1, 11), date(2026, 1, 20))
        po = vypocitat_podklady_nemocenskeho(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(len(po.useky), 1)
        self.assertEqual(po.useky[0].identita_zdroj, ZDROJ_PRVOTNI)
        self.assertIsNone(po.useky[0].identita_obdobi)
        self.assertEqual(po.useky[0].delka_dnu, 20)
        self.assertTrue(po.useky[0].vyzadovana)
        self.assertFalse(
            cssz_nemocenske_is_required(self._radek(accident_id), today=ROZHODNY)
        )

        samostatny = self._accident(date(2026, 1, 1), date(2026, 1, 5))
        prvni = self._period(samostatny, date(2026, 2, 1), date(2026, 2, 10))
        pred_prodlouzenim = vypocitat_podklady_nemocenskeho(
            samostatny,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(pred_prodlouzenim.useky[1].identita_obdobi, prvni)
        self.assertFalse(pred_prodlouzenim.useky[1].vyzadovana)
        self._period(samostatny, date(2026, 2, 11), date(2026, 2, 20))
        po_prodlouzeni = vypocitat_podklady_nemocenskeho(
            samostatny,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(len(po_prodlouzeni.useky), 2)
        self.assertEqual(po_prodlouzeni.useky[1].identita_obdobi, prvni)
        self.assertEqual(po_prodlouzeni.useky[1].delka_dnu, 20)
        self.assertTrue(po_prodlouzeni.useky[1].vyzadovana)
        self.assertNotEqual(po_prodlouzeni.useky[1].identita_obdobi, None)

    def test_cizi_zamestnanec_a_neplatny_usek_povinnost_nevytvori(self) -> None:
        accident_id = self._accident(
            date(2026, 1, 1),
            date(2026, 1, 20),
            dalsi_zamestnavatel_typ=SITUACE_CIZI_ZAMESTNANEC_NA_NASEM,
        )
        vysledek = vypocitat_podklady_nemocenskeho(accident_id, rozhodny_den=ROZHODNY)
        self.assertTrue(vysledek.lze_vypocitat)
        self.assertTrue(vysledek.vyjimka_cizi_zamestnanec)
        self.assertEqual(vysledek.useky[0].delka_dnu, 20)
        self.assertFalse(vysledek.useky[0].vyzadovana)

        neplatny = self._accident(date(2026, 1, 10), date(2026, 1, 1))
        nelze = vypocitat_podklady_nemocenskeho(neplatny, rozhodny_den=ROZHODNY)
        self.assertFalse(nelze.lze_vypocitat)
        self.assertEqual(nelze.useky, ())

        prekryv = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        self._vloz_prekryv(prekryv)
        kolize = vypocitat_podklady_nemocenskeho(prekryv, rozhodny_den=ROZHODNY)
        self.assertFalse(kolize.lze_vypocitat)
        self.assertEqual(kolize.useky, ())

    def _accident(self, dpn_od: date, dpn_do: date | None, **overrides) -> int:
        from moduly.kniha_urazu.modely.accident import Accident

        values = {
            "number": "1/2026",
            "year": 2026,
            "jmeno_prijmeni": "Jan Novák",
            "accident_date": dpn_od,
            "dpn_od": dpn_od,
            "dpn_do": dpn_do,
        }
        values.update(overrides)
        with self.session.transaction() as session:
            accident = Accident(**values)
            session.add(accident)
            session.flush()
            return int(accident.id)

    def _period(self, accident_id: int, zahajeni: date, ukonceni: date | None) -> int:
        prehled = self.episode.pridat_opakovane_dpn(
            accident_id,
            zahajeni,
            ukonceni,
            rozhodny_den=ROZHODNY,
        )
        return int(prehled.obdobi[-1].period_id)

    def _radek(self, accident_id: int):
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            return SimpleNamespace(
                dpn_od=accident.dpn_od,
                dpn_do=accident.dpn_do,
                dalsi_zamestnavatel_typ=accident.dalsi_zamestnavatel_typ,
            )

    def _vloz_prekryv(self, accident_id: int) -> None:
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


if __name__ == "__main__":
    unittest.main()
