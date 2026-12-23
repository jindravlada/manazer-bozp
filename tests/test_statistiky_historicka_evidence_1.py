"""Databáze a služba historické evidence pracovních úrazů.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import inspect
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from moduly.statistiky.jadro.nemoci import STAV_ANO, STAV_NE, STAV_NEZJISTENO

_TABULKY = (
    "historicke_importni_davky",
    "historicke_pracovni_urazy",
    "historicke_uraz_dpn_obdobi",
    "historicke_uraz_hospitalizace",
    "historicke_souhrnne_udaje",
    "historicke_statisticke_vstupy",
    "historicka_uplnost_evidence",
)
_OSOBNI = (
    "jmeno",
    "jmeno_prijmeni",
    "osobni_cislo",
    "datum_narozeni",
    "adresa",
    "telefon",
    "email",
)


def _pripojit(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(str(path))


def _sloupce(path: Path, table: str) -> set[str]:
    connection = _pripojit(path)
    try:
        return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


def _pocet(path: Path, table: str) -> int:
    connection = _pripojit(path)
    try:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        connection.close()


def _triggers(path: Path) -> set[str]:
    connection = _pripojit(path)
    try:
        return {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger'"
            )
        }
    finally:
        connection.close()


class HistorickaEvidenceTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="historicka-evidence-"))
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
        import moduly.kniha_urazu.sluzby.accident_service as accident_module
        import moduly.statistiky.sluzby.historicka_evidence as sluzba
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi

        importlib.reload(accident_module)
        importlib.reload(sluzba)
        importlib.reload(zazemi)
        self.accident_service = accident_module.accident_service
        self.sluzba = sluzba
        self.zazemi = zazemi

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_nova_databaze_je_anonymni_a_oddelena_od_knihy(self) -> None:
        for tabulka in _TABULKY:
            sloupce = _sloupce(self.database, tabulka)
            self.assertTrue(sloupce)
            for nazev in _OSOBNI:
                self.assertNotIn(nazev, sloupce)
            self.assertEqual(_pocet(self.database, tabulka), 0)
        urazy = _sloupce(self.database, "historicke_pracovni_urazy")
        self.assertIn("rok_vzniku", urazy)
        self.assertIn("klasifikace_zdroju", urazy)
        self.assertIn("klasifikace_pricin", urazy)
        self.assertIn("cas_urazu", urazy)
        self.assertIn("misto_urazu", urazy)
        self.assertIn("davka_id", urazy)
        self.assertNotIn("accident_id", urazy)
        triggers = _triggers(self.database)
        self.assertIn("historicke_importni_davky_delete", triggers)
        self.assertIn("historicke_pracovni_urazy_delete", triggers)
        from core.database.release_4_3_1_update_backup import _HISTORICAL_USER_TABLES

        for tabulka in _TABULKY:
            self.assertIn(tabulka, _HISTORICAL_USER_TABLES)
        zdroj = inspect.getsource(self.sluzba)
        self.assertNotIn("PySide", zdroj)
        self.assertNotIn("open(", zdroj)
        self.assertNotIn("csv", zdroj)
        self.assertEqual(_pocet(self.database, "accidents"), 0)

    def test_rok_je_povinny_a_chybejici_udaj_neni_nula_ani_fiktivni_datum(self) -> None:
        davka = self.sluzba.zalozit_davku("archiv 2018")
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as chyba:
            self.sluzba.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=None)
        self.assertEqual(str(chyba.exception), self.sluzba.CHYBA_ROK)
        uraz_id = self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            zdroj_urazu="12",
            klasifikace_zdroju="starší číselník zdrojů",
            pricina_urazu="31",
            klasifikace_pricin="starší číselník příčin",
        )
        ulozeny = self.sluzba.nacti_historicke_urazy(davka)[0]
        self.assertEqual(ulozeny.id, uraz_id)
        self.assertEqual(ulozeny.rok_vzniku, 2018)
        self.assertIsNone(ulozeny.mesic_vzniku)
        self.assertIsNone(ulozeny.datum_vzniku)
        self.assertIsNone(ulozeny.znama_delka_dpn)
        self.assertIsNone(ulozeny.vek_let)
        self.assertEqual(ulozeny.dpn_stav, STAV_NEZJISTENO)
        self.assertEqual(ulozeny.dpn_delsi_nez_3, STAV_NEZJISTENO)
        self.assertEqual(ulozeny.zdroj_urazu, "12")
        self.assertEqual(ulozeny.klasifikace_zdroju, "starší číselník zdrojů")
        self.assertEqual(ulozeny.pricina_urazu, "31")
        self.assertEqual(ulozeny.klasifikace_pricin, "starší číselník příčin")
        self.assertIsNone(ulozeny.cas_urazu)
        self.assertIsNone(ulozeny.misto_urazu)
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as klasifikace:
            self.sluzba.ulozit_historicky_uraz(
                davka_id=davka,
                rok_vzniku=2017,
                zdroj_urazu="stroj",
            )
        self.assertEqual(str(klasifikace.exception), self.sluzba.CHYBA_KLASIFIKACE_ZDROJ)
        souhrn_id = self.sluzba.ulozit_souhrnny_udaj(
            davka_id=davka,
            rok=2016,
            pocet_celkem=0,
            pocet_s_dpn=None,
        )
        souhrn = self.sluzba.nacti_souhrnne_udaje(davka)[0]
        self.assertEqual(souhrn.id, souhrn_id)
        self.assertEqual(souhrn.pocet_celkem, 0)
        self.assertIsNone(souhrn.pocet_s_dpn)
        self.assertIsNone(souhrn.mesic)
        self.assertIsNone(souhrn.dny_dpn)

    def test_hranice_prekryv_a_davka_drzi_celistvost(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2020, 6, 15))
        davka = self.sluzba.zalozit_davku("dávka A")
        druha = self.sluzba.zalozit_davku("dávka B")
        self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2019,
            mesic_vzniku=5,
            datum_vzniku=date(2019, 5, 20),
        )
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as hranice:
            self.sluzba.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2020)
        self.assertEqual(str(hranice.exception), self.sluzba.CHYBA_HRANICE)
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as den:
            self.sluzba.ulozit_historicky_uraz(
                davka_id=davka,
                rok_vzniku=2020,
                datum_vzniku=date(2020, 6, 15),
            )
        self.assertEqual(str(den.exception), self.sluzba.CHYBA_HRANICE)
        self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2020,
            datum_vzniku=date(2020, 6, 14),
        )
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as souhrn:
            self.sluzba.ulozit_souhrnny_udaj(
                davka_id=druha,
                rok=2019,
                pocet_celkem=3,
            )
        self.assertEqual(str(souhrn.exception), self.sluzba.CHYBA_PREKRYV_URAZ)
        self.sluzba.ulozit_souhrnny_udaj(davka_id=druha, rok=2018, pocet_celkem=4)
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as mesic:
            self.sluzba.ulozit_souhrnny_udaj(
                davka_id=druha,
                rok=2018,
                mesic=3,
                pocet_celkem=1,
            )
        self.assertEqual(str(mesic.exception), self.sluzba.CHYBA_PREKRYV_SOUHRN)
        self.sluzba.ulozit_historicky_vstup(
            davka_id=davka,
            rok=2017,
            prumerny_pocet_zamestnancu=Decimal("10.5"),
            odpracovane_hodiny=0,
        )
        vstup = self.sluzba.nacti_historicke_vstupy(davka)[0]
        self.assertEqual(vstup.prumerny_pocet_zamestnancu, Decimal("10.50"))
        self.assertEqual(vstup.odpracovane_hodiny, 0)
        self.assertIsNone(vstup.mesic)
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as vstup_mesic:
            self.sluzba.ulozit_historicky_vstup(
                davka_id=davka,
                rok=2017,
                mesic=1,
                odpracovane_hodiny=100,
            )
        self.assertEqual(str(vstup_mesic.exception), self.sluzba.CHYBA_PREKRYV_VSTUP)
        self.zazemi.ulozit_mesicni_vstup(2016, 4, odpracovane_hodiny=80)
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as zivy:
            self.sluzba.ulozit_historicky_vstup(
                davka_id=davka,
                rok=2016,
                mesic=4,
                odpracovane_hodiny=90,
            )
        self.assertEqual(str(zivy.exception), self.sluzba.CHYBA_PREKRYV_ZIVY)
        self.sluzba.ulozit_historicky_vstup(
            davka_id=davka,
            rok=2015,
            mesic=2,
            odpracovane_hodiny=70,
        )
        with self.assertRaises(self.zazemi.ZazemiChyba):
            self.zazemi.ulozit_mesicni_vstup(2015, 2, odpracovane_hodiny=10)
        with self.assertRaises(self.zazemi.ZazemiChyba):
            self.zazemi.ulozit_hranici_zive_evidence(date(2019, 1, 1))
        self.assertEqual(self.zazemi.nacti_hranici_zive_evidence(), date(2020, 6, 15))

        pred_kniha = _pocet(self.database, "accidents")
        self.sluzba.odstranit_davku(davka)
        self.assertEqual(_pocet(self.database, "historicke_pracovni_urazy"), 0)
        self.assertEqual(_pocet(self.database, "historicke_statisticke_vstupy"), 0)
        self.assertEqual(len(self.sluzba.nacti_souhrnne_udaje()), 1)
        self.assertEqual(self.sluzba.nacti_souhrnne_udaje()[0].davka_id, druha)
        self.assertEqual(_pocet(self.database, "accidents"), pred_kniha)
        self.assertEqual(len(self.sluzba.nacti_davky()), 1)

    def test_kniha_urazu_zabrani_dvojimu_zapocteni_a_migrace_nedoplnuje(self) -> None:
        davka = self.sluzba.zalozit_davku("před knihou")
        self.sluzba.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2014)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=date(2024, 12, 31),
        ):
            self.accident_service.create_accident(
                jmeno_prijmeni="Jan Novák",
                accident_date=date(2013, 4, 2),
            )
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as kniha:
            self.sluzba.ulozit_souhrnny_udaj(davka_id=davka, rok=2013, pocet_celkem=2)
        self.assertEqual(str(kniha.exception), self.sluzba.CHYBA_KNIHA)
        self.assertEqual(_pocet(self.database, "historicke_souhrnne_udaje"), 0)

        connection = _pripojit(self.database)
        try:
            names = [
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                    "AND name LIKE 'historicke_%'"
                )
            ]
            for name in names:
                connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            connection.execute(
                "ALTER TABLE historicke_pracovni_urazy DROP COLUMN klasifikace_zdroju"
            )
            connection.commit()
        finally:
            connection.close()
        from core.database.database_initializer import initialize_database

        initialize_database()
        ulozeny = self.sluzba.nacti_historicke_urazy(davka)[0]
        self.assertEqual(ulozeny.rok_vzniku, 2014)
        self.assertIsNone(ulozeny.datum_vzniku)
        self.assertIsNone(ulozeny.klasifikace_zdroju)
        self.assertIsNone(ulozeny.znama_delka_dpn)
        self.assertEqual(_pocet(self.database, "historicke_pracovni_urazy"), 1)
        self.assertEqual(_pocet(self.database, "accidents"), 1)

        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba):
            self.sluzba.ulozit_historicky_uraz(
                davka_id=davka,
                rok_vzniku=2012,
                dpn_stav=STAV_NE,
                znama_delka_dpn=5,
            )
        self.assertEqual(_pocet(self.database, "historicke_pracovni_urazy"), 1)
        self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2012,
            dpn_stav=STAV_ANO,
            znama_delka_dpn=0,
            zsu_stav=STAV_NE,
        )
        ulozeny_nula = [
            polozka
            for polozka in self.sluzba.nacti_historicke_urazy(davka)
            if polozka.rok_vzniku == 2012
        ][0]
        self.assertEqual(ulozeny_nula.znama_delka_dpn, 0)
        self.assertIsNone(ulozeny_nula.datum_vzniku)

    def test_dpn_nad_tri_bez_delky_a_migrace_neodvozuje_z_dpn_ano(self) -> None:
        davka = self.sluzba.zalozit_davku("nad tři")
        uraz_id = self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            dpn_stav=STAV_ANO,
            dpn_delsi_nez_3=STAV_ANO,
        )
        ulozeny = self.sluzba.nacti_historicke_urazy(davka)[0]
        self.assertEqual(ulozeny.id, uraz_id)
        self.assertEqual(ulozeny.dpn_stav, STAV_ANO)
        self.assertEqual(ulozeny.dpn_delsi_nez_3, STAV_ANO)
        self.assertIsNone(ulozeny.znama_delka_dpn)
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as stav:
            self.sluzba.ulozit_historicky_uraz(
                davka_id=davka,
                rok_vzniku=2017,
                dpn_stav=STAV_NE,
                dpn_delsi_nez_3=STAV_ANO,
            )
        self.assertEqual(str(stav.exception), self.sluzba.CHYBA_DPN_NAD3_STAV)
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as delka:
            self.sluzba.ulozit_historicky_uraz(
                davka_id=davka,
                rok_vzniku=2017,
                dpn_stav=STAV_ANO,
                dpn_delsi_nez_3=STAV_ANO,
                znama_delka_dpn=2,
            )
        self.assertEqual(str(delka.exception), self.sluzba.CHYBA_DPN_NAD3_DELKA)
        with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as druh:
            self.sluzba.ulozit_historicky_uraz(
                davka_id=davka,
                rok_vzniku=2017,
                dpn_stav=STAV_ANO,
                dpn_delsi_nez_3=STAV_NE,
                druh_urazu="pracovní úraz s pracovní neschopností delší než 3 kalendářní dny",
            )
        self.assertEqual(str(druh.exception), self.sluzba.CHYBA_DPN_NAD3_DRUH)

        self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2016,
            dpn_stav=STAV_ANO,
        )
        connection = _pripojit(self.database)
        try:
            names = [
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                    "AND name LIKE 'historicke_%'"
                )
            ]
            for name in names:
                connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            connection.execute(
                "ALTER TABLE historicke_pracovni_urazy DROP COLUMN dpn_delsi_nez_3"
            )
            connection.commit()
        finally:
            connection.close()
        from core.database.database_initializer import initialize_database
        from core.database.upgrade_guard import needs_release_440_schema

        self.assertTrue(needs_release_440_schema(self.database))
        initialize_database()
        po_migraci = {
            polozka.rok_vzniku: polozka
            for polozka in self.sluzba.nacti_historicke_urazy(davka)
        }
        self.assertEqual(po_migraci[2016].dpn_stav, STAV_ANO)
        self.assertEqual(po_migraci[2016].dpn_delsi_nez_3, STAV_NEZJISTENO)
        self.assertIsNone(po_migraci[2016].znama_delka_dpn)
        self.assertEqual(po_migraci[2018].dpn_delsi_nez_3, STAV_NEZJISTENO)
        self.assertFalse(needs_release_440_schema(self.database))

    def test_cas_a_misto_jsou_nepovinne_a_migrace_je_nedoplnuje(self) -> None:
        davka = self.sluzba.zalozit_davku("čas a místo")
        ulozeny_id = self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            pracoviste="Hala A",
            charakteristika_pracoviste="výrobní hala",
            doba_od_zacatku_smeny="13:00",
            cas_urazu="08:30",
            misto_urazu="sklad materiálu",
        )
        ulozeny = self.sluzba.nacti_historicke_urazy(davka)[0]
        self.assertEqual(ulozeny.id, ulozeny_id)
        self.assertEqual(ulozeny.cas_urazu, "08:30")
        self.assertEqual(ulozeny.misto_urazu, "sklad materiálu")
        self.assertEqual(ulozeny.pracoviste, "Hala A")
        self.assertEqual(ulozeny.charakteristika_pracoviste, "výrobní hala")
        self.assertEqual(ulozeny.doba_od_zacatku_smeny, "13:00")

        self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2017,
            pracoviste="Hala B",
            charakteristika_pracoviste="sklad",
            doba_od_zacatku_smeny="02:15",
        )
        bez_udaju = [
            polozka
            for polozka in self.sluzba.nacti_historicke_urazy(davka)
            if polozka.rok_vzniku == 2017
        ][0]
        self.assertIsNone(bez_udaju.cas_urazu)
        self.assertIsNone(bez_udaju.misto_urazu)
        self.assertEqual(bez_udaju.pracoviste, "Hala B")
        self.assertEqual(bez_udaju.doba_od_zacatku_smeny, "02:15")

        for neplatny in ("8:30", "24:00", "23:60", "08:30:00", "13"):
            with self.assertRaises(self.sluzba.HistorickaEvidenceChyba) as chyba:
                self.sluzba.ulozit_historicky_uraz(
                    davka_id=davka,
                    rok_vzniku=2016,
                    cas_urazu=neplatny,
                )
            self.assertEqual(str(chyba.exception), self.sluzba.CHYBA_CAS_URAZU)

        self.sluzba.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2016,
            cas_urazu="00:00",
            misto_urazu="  ",
        )
        pulnoc = [
            polozka
            for polozka in self.sluzba.nacti_historicke_urazy(davka)
            if polozka.rok_vzniku == 2016
        ][0]
        self.assertEqual(pulnoc.cas_urazu, "00:00")
        self.assertIsNone(pulnoc.misto_urazu)

        connection = _pripojit(self.database)
        try:
            names = [
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                    "AND name LIKE 'historicke_%'"
                )
            ]
            for name in names:
                connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            connection.execute(
                "ALTER TABLE historicke_pracovni_urazy DROP COLUMN cas_urazu"
            )
            connection.execute(
                "ALTER TABLE historicke_pracovni_urazy DROP COLUMN misto_urazu"
            )
            connection.commit()
        finally:
            connection.close()
        from core.database.database_initializer import initialize_database
        from core.database.upgrade_guard import needs_release_440_schema

        self.assertTrue(needs_release_440_schema(self.database))
        initialize_database()
        po_migraci = {
            polozka.rok_vzniku: polozka
            for polozka in self.sluzba.nacti_historicke_urazy(davka)
        }
        self.assertEqual(po_migraci[2018].pracoviste, "Hala A")
        self.assertEqual(po_migraci[2018].doba_od_zacatku_smeny, "13:00")
        self.assertIsNone(po_migraci[2018].cas_urazu)
        self.assertIsNone(po_migraci[2018].misto_urazu)
        self.assertIsNone(po_migraci[2017].cas_urazu)
        self.assertIsNone(po_migraci[2017].misto_urazu)
        self.assertEqual(po_migraci[2017].pracoviste, "Hala B")
        self.assertFalse(needs_release_440_schema(self.database))
        self.assertEqual(_pocet(self.database, "accidents"), 0)
