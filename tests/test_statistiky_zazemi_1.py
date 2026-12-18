"""Databáze a služby vstupů a nastavení statistik.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import inspect
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from moduly.statistiky.jadro.dny_dpn import ROZSAH_POUZE_PROBIHAJICI_DPN
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import (
    NEOMEZENA_DELKA_DPN,
    STANDARDNI_STATISTIKA,
    StatistickyProfil,
    spocitat_podle_profilu,
)
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
    DUVOD_NULOVY_POCET_ZAMESTNANCU,
    spocitat_zakladni_ukazatele,
)


_SLOUPCE_MESICE = {
    "id",
    "rok",
    "mesic",
    "prumerny_pocet_zamestnancu",
    "odpracovane_hodiny",
}
_SLOUPCE_CILE = {
    "rok",
    "cetnost_vsech",
    "cetnost_s_dpn",
    "cetnost_dpn_delsi_nez_3",
    "ltifr",
    "ltisr",
    "pocet_celkem",
    "pocet_bez_dpn",
    "pocet_s_dpn",
    "pocet_dpn_delsi_nez_3",
    "pocet_zavaznych",
    "pocet_smrtelnych",
    "prumerna_delka_ukoncene_dpn",
}
_DELKA_ZAMESTNANI = (
    ("méně než 3 měsíce", 0, 3),
    ("3 až 6 měsíců", 3, 6),
    ("6 až 12 měsíců", 6, 12),
    ("1 až 3 roky", 12, 36),
    ("3 až 5 let", 36, 60),
    ("5 až 10 let", 60, 120),
    ("10 let a více", 120, None),
)
_SLOUPCE_KATEGORIE = {"id", "poradi", "nazev", "dolni_hranice", "horni_hranice"}
_OSOBNI = ("jmeno", "osobni_cislo", "datum_narozeni", "diagnoza")


def _sloupce(path: Path, table: str) -> set[str]:
    connection = sqlite3.connect(str(path))
    try:
        return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


def _pocet(path: Path, table: str) -> int:
    connection = sqlite3.connect(str(path))
    try:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        connection.close()


def _triggers(path: Path) -> set[str]:
    connection = sqlite3.connect(str(path))
    try:
        return {
            str(row[0])
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
        }
    finally:
        connection.close()


def _tabulky(path: Path) -> set[str]:
    connection = sqlite3.connect(str(path))
    try:
        return {
            str(row[0])
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    finally:
        connection.close()


class StatistickeZazemiTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statisticke-zazemi-"))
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
        self.storage = storage_module.storage_service
        self.database = self.storage.database_path
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.statistiky.sluzby.statisticke_zazemi as sluzba

        importlib.reload(sluzba)
        self.sluzba = sluzba

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_schema_oddeluje_vstupy_od_vysledku_a_urazu(self) -> None:
        self.assertEqual(_sloupce(self.database, "statisticke_mesicni_vstupy"), _SLOUPCE_MESICE)
        self.assertEqual(_sloupce(self.database, "statisticke_rocni_cile"), _SLOUPCE_CILE)
        self.assertEqual(
            _sloupce(self.database, "statisticke_vekove_kategorie"),
            _SLOUPCE_KATEGORIE,
        )
        self.assertEqual(
            _sloupce(self.database, "statisticke_kategorie_delky_zamestnani"),
            _SLOUPCE_KATEGORIE,
        )
        self.assertEqual(
            _sloupce(self.database, "statisticke_nastaveni"),
            {"id", "hranice_zive_evidence"},
        )
        from moduly.statistiky.jadro import profil as profil_jadro

        profil_sloupce = _sloupce(self.database, "statisticke_profily")
        for nazev in profil_jadro._PARAMETRY:
            if nazev == "maximalni_delka_dpn":
                self.assertIn("maximalni_delka_dpn", profil_sloupce)
                self.assertIn("maximalni_delka_neomezena", profil_sloupce)
            else:
                self.assertIn(nazev, profil_sloupce)
        self.assertIn("nemenny", profil_sloupce)
        self.assertNotIn("otisk", profil_sloupce)
        for tabulka in (
            "statisticke_mesicni_vstupy",
            "statisticke_profily",
            "statisticke_vekove_kategorie",
            "statisticke_kategorie_delky_zamestnani",
            "statisticke_nastaveni",
        ):
            for nazev in _OSOBNI:
                self.assertNotIn(nazev, _sloupce(self.database, tabulka))
            self.assertNotIn("cetnost_vsech", _sloupce(self.database, tabulka))
        tabulky = _tabulky(self.database)
        self.assertNotIn("statisticke_vysledky", tabulky)
        self.assertNotIn("anonymizovane_pracovni_urazy", tabulky)
        triggers = _triggers(self.database)
        self.assertIn("statisticke_mesicni_vstupy_udaj_insert", triggers)
        self.assertIn("statisticke_profily_nemenny_update", triggers)
        self.assertIn("statisticke_profily_nemenny_delete", triggers)
        self.assertIn("statisticke_vekove_kategorie_prekryv_insert", triggers)
        self.assertIn("statisticke_kategorie_delky_zamestnani_prekryv_insert", triggers)
        self.assertIn("statisticke_rocni_cile_udaj_insert", triggers)
        from core.database.release_4_3_1_update_backup import (
            _HISTORICAL_USER_TABLES,
            _has_historical_user_data,
        )

        for nazev in (
            "statisticke_mesicni_vstupy",
            "statisticke_rocni_cile",
            "statisticke_vekove_kategorie",
            "statisticke_kategorie_delky_zamestnani",
            "statisticke_nastaveni",
        ):
            self.assertIn(nazev, _HISTORICAL_USER_TABLES)
        self.assertNotIn("statisticke_profily", _HISTORICAL_USER_TABLES)
        self.assertFalse(
            _has_historical_user_data(self.database, self.storage.attachments_dir)
        )
        self.assertEqual(_pocet(self.database, "statisticke_mesicni_vstupy"), 0)
        self.assertEqual(_pocet(self.database, "statisticke_profily"), 1)
        self.assertEqual(_pocet(self.database, "accidents"), 0)
        zdroj_sluzby = inspect.getsource(self.sluzba)
        zdroj_modelu = inspect.getsource(
            importlib.import_module("moduly.statistiky.modely.statisticke_zazemi")
        )
        self.assertNotIn("kniha_urazu", zdroj_sluzby)
        self.assertNotIn("date.today", zdroj_sluzby)
        self.assertNotIn("kniha_urazu", zdroj_modelu)

    def test_mesicni_vstupy_rozlisuji_nulu_od_chybejiciho_udaje(self) -> None:
        self.sluzba.ulozit_mesicni_vstup(2024, 1, prumerny_pocet_zamestnancu=Decimal("0"))
        self.sluzba.ulozit_mesicni_vstup(2024, 1, odpracovane_hodiny=0)
        self.sluzba.ulozit_mesicni_vstup(2024, 2, odpracovane_hodiny=8)
        self.sluzba.ulozit_mesicni_vstup(2024, 3, prumerny_pocet_zamestnancu="10,50")
        self.assertEqual(_pocet(self.database, "statisticke_mesicni_vstupy"), 3)
        leden, unor, brezen = self.sluzba.nacti_mesicni_vstupy()
        self.assertEqual(leden.prumerny_pocet_zamestnancu, Decimal("0.00"))
        self.assertEqual(leden.odpracovane_hodiny, 0)
        self.assertIsNone(unor.prumerny_pocet_zamestnancu)
        self.assertEqual(unor.odpracovane_hodiny, 8)
        self.assertEqual(brezen.prumerny_pocet_zamestnancu, Decimal("10.50"))
        self.assertIsNone(brezen.odpracovane_hodiny)
        self.assertEqual(_surovy_mesic(self.database, 2024, 2), (None, 8))

        self.sluzba.ulozit_mesicni_vstup(2024, 1, prumerny_pocet_zamestnancu=None)
        self.assertEqual(_surovy_mesic(self.database, 2024, 1), (None, 0))
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_mesicni_vstup(2024, 2, prumerny_pocet_zamestnancu=Decimal("1.234"))
        self.assertEqual(_surovy_mesic(self.database, 2024, 2), (None, 8))
        with self.assertRaises(self.sluzba.ZazemiChyba) as chybi_vse:
            self.sluzba.ulozit_mesicni_vstup(2024, 2)
        self.assertEqual(str(chybi_vse.exception), self.sluzba.CHYBA_NIC_K_ULOZENI)
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_mesicni_vstup(2024, 2, odpracovane_hodiny=1.5)
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_mesicni_vstup(2024, 2, odpracovane_hodiny=-1)
        self.assertEqual(_surovy_mesic(self.database, 2024, 2), (None, 8))
        self.assertEqual(_pocet(self.database, "statisticke_mesicni_vstupy"), 3)

        self.sluzba.ulozit_mesicni_vstup(
            2024,
            1,
            prumerny_pocet_zamestnancu=None,
            odpracovane_hodiny=None,
        )
        self.assertIsNone(_surovy_mesic(self.database, 2024, 1))
        self.assertEqual(self.sluzba.nacti_mesicni_vstupy(2024)[0].mesic, 2)

        unor_vstupy = self.sluzba.nacti_mesicni_vstupy(2024)
        unor_obdobi = SledovaneObdobi(date(2024, 2, 1), date(2024, 2, 29))
        bez_zamestnancu = spocitat_zakladni_ukazatele(
            (),
            unor_obdobi,
            unor_vstupy,
            rozhodny_den=date(2024, 2, 29),
        )
        self.assertFalse(bez_zamestnancu.cetnost_vsech.dostupny)
        self.assertEqual(
            bez_zamestnancu.cetnost_vsech.duvod,
            DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
        )
        self.sluzba.ulozit_mesicni_vstup(2024, 2, prumerny_pocet_zamestnancu=0)
        nulovi = spocitat_zakladni_ukazatele(
            (),
            unor_obdobi,
            self.sluzba.nacti_mesicni_vstupy(2024),
            rozhodny_den=date(2024, 2, 29),
        )
        self.assertEqual(nulovi.vstupy.prumerny_pocet_zamestnancu.hodnota, Decimal("0.00"))
        self.assertTrue(nulovi.vstupy.prumerny_pocet_zamestnancu.dostupny)
        self.assertEqual(nulovi.cetnost_vsech.duvod, DUVOD_NULOVY_POCET_ZAMESTNANCU)
        self.assertEqual(_pocet(self.database, "accidents"), 0)

    def test_profil_zachova_vsechny_moznosti_jadra(self) -> None:
        vlastni = StatistickyProfil(
            "vlastni-metodika",
            "Vlastní metodika",
            popis="Popis metodiky",
            koeficient_cetnosti=Decimal("200.5"),
            koeficient_ltifr=1000,
            koeficient_ltisr=Decimal("1000000"),
            minimalni_delka_dpn_ltifr=4,
            zahrnout_smrtelne_do_ltifr=False,
            minimalni_delka_dpn_soucet=3,
            zahrnout_den_vzniku_urazu=False,
            maximalni_delka_dpn=20,
            metoda_dnu_dpn="b",
            rozsah_dpn=ROZSAH_POUZE_PROBIHAJICI_DPN,
            minimalni_delka_hospitalizace=2,
            zahrnout_den_vzniku_hospitalizace=False,
            metoda_dnu_hospitalizace="b",
        )
        neomezeny = StatistickyProfil(
            "neomezena-delka",
            "Bez stropu",
            maximalni_delka_dpn=NEOMEZENA_DELKA_DPN,
        )
        self.sluzba.ulozit_profil(vlastni)
        self.sluzba.ulozit_profil(neomezeny)
        nacteny = self.sluzba.nacti_profil("vlastni-metodika")
        nacteny_neomezeny = self.sluzba.nacti_profil("neomezena-delka")
        self.assertEqual(nacteny.otisk(), vlastni.otisk())
        self.assertFalse(nacteny.nemenny)
        self.assertEqual(nacteny.maximalni_delka_dpn, 20)
        self.assertIs(nacteny_neomezeny.maximalni_delka_dpn, NEOMEZENA_DELKA_DPN)
        self.assertEqual(nacteny_neomezeny.otisk(), neomezeny.otisk())
        vysledek = spocitat_podle_profilu(
            (),
            SledovaneObdobi(date(2024, 1, 1), date(2024, 1, 31)),
            (),
            rozhodny_den=date(2024, 1, 31),
            profil=nacteny,
        )
        self.assertEqual(vysledek.otisk, nacteny.otisk())
        self.assertEqual(_pocet(self.database, "statisticke_mesicni_vstupy"), 0)

        standardni = self.sluzba.nacti_profil(STANDARDNI_STATISTIKA.identifikator)
        self.assertEqual(standardni.otisk(), STANDARDNI_STATISTIKA.otisk())
        self.assertTrue(standardni.nemenny)
        self.assertIs(standardni.maximalni_delka_dpn, NEOMEZENA_DELKA_DPN)
        with self.assertRaises(ValueError):
            standardni.zmenit(nazev="Jiný název")
        with self.assertRaises(self.sluzba.ZazemiChyba) as vestaveny:
            self.sluzba.ulozit_profil(STANDARDNI_STATISTIKA)
        self.assertEqual(str(vestaveny.exception), self.sluzba.CHYBA_STANDARDNI)
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_profil(
                StatistickyProfil(STANDARDNI_STATISTIKA.identifikator, "Jiný název")
            )
        self.assertEqual(
            self.sluzba.nacti_profil(STANDARDNI_STATISTIKA.identifikator).nazev,
            "Standardní statistika",
        )
        with self.assertRaises(self.sluzba.ZazemiChyba) as nemenny:
            self.sluzba.ulozit_profil(
                StatistickyProfil("uzamceny", "Uzamčený", nemenny=True)
            )
        self.assertEqual(str(nemenny.exception), self.sluzba.CHYBA_PROFIL_NEMENNY)

        nacteny.zmenit(koeficient_cetnosti=300)
        self.assertEqual(
            self.sluzba.nacti_profil("vlastni-metodika").koeficient_cetnosti,
            Decimal("200.5"),
        )
        self.sluzba.ulozit_profil(nacteny)
        self.assertEqual(
            self.sluzba.nacti_profil("vlastni-metodika").koeficient_cetnosti,
            Decimal("300"),
        )
        self.sluzba.smazat_profil("vlastni-metodika")
        self.assertEqual(_pocet(self.database, "statisticke_profily"), 2)
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.smazat_profil(STANDARDNI_STATISTIKA.identifikator)
        self.assertEqual(
            {profil.identifikator for profil in self.sluzba.nacti_profily()},
            {STANDARDNI_STATISTIKA.identifikator, "neomezena-delka"},
        )

    def test_rocni_cile_a_kategorie_a_hranice_jsou_nastaveni(self) -> None:
        self.sluzba.ulozit_rocni_cil(2024, cetnost_vsech=0)
        self.sluzba.ulozit_rocni_cil(2024, ltifr="1,5")
        cil = self.sluzba.nacti_rocni_cile(2024)[0]
        self.assertEqual(cil.cetnost_vsech, Decimal("0"))
        self.assertEqual(cil.ltifr, Decimal("1.5"))
        self.assertIsNone(cil.cetnost_s_dpn)
        self.assertIsNone(cil.ltisr)
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_rocni_cil(2024, cetnost_vsech=-1)
        self.assertEqual(self.sluzba.nacti_rocni_cile(2024)[0].cetnost_vsech, Decimal("0"))
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_rocni_cil(2024, ltifr=1.5)
        self.sluzba.ulozit_rocni_cil(2024, cetnost_vsech=None)
        self.assertIsNone(self.sluzba.nacti_rocni_cile(2024)[0].cetnost_vsech)
        self.assertEqual(self.sluzba.nacti_rocni_cile(2024)[0].ltifr, Decimal("1.5"))
        self.sluzba.ulozit_rocni_cil(
            2024,
            cetnost_vsech=None,
            cetnost_s_dpn=None,
            cetnost_dpn_delsi_nez_3=None,
            ltifr=None,
            ltisr=None,
        )
        self.assertEqual(self.sluzba.nacti_rocni_cile(2024), ())
        self.assertEqual(_pocet(self.database, "statisticke_rocni_cile"), 0)

        puvodni = (
            self.sluzba.KategorieRozsahu("do 17 let", 0, 17),
            self.sluzba.KategorieRozsahu("18 až 24 let", 18, 24),
            self.sluzba.KategorieRozsahu("55 let a více", 55, None),
        )
        self.sluzba.ulozit_vekove_kategorie((puvodni[2], puvodni[0], puvodni[1]))
        self.assertEqual(self.sluzba.nacti_vekove_kategorie(), puvodni)
        with self.assertRaises(self.sluzba.ZazemiChyba) as prekryv:
            self.sluzba.ulozit_vekove_kategorie(
                (
                    self.sluzba.KategorieRozsahu("do 18 let", 0, 18),
                    self.sluzba.KategorieRozsahu("od 18 let", 18, None),
                )
            )
        self.assertEqual(str(prekryv.exception), self.sluzba.CHYBA_PREKRYV)
        self.assertEqual(self.sluzba.nacti_vekove_kategorie(), puvodni)
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_vekove_kategorie(
                (self.sluzba.KategorieRozsahu("záporný", -1, 10),)
            )
        self.sluzba.ulozit_kategorie_delky_zamestnani(
            (
                self.sluzba.KategorieRozsahu("méně než 3 měsíce", 0, 3),
                self.sluzba.KategorieRozsahu("3 až 6 měsíců", 3, 6),
            )
        )
        self.assertEqual(self.sluzba.nacti_vekove_kategorie(), puvodni)
        self.sluzba.ulozit_vekove_kategorie(())
        self.assertEqual(self.sluzba.nacti_vekove_kategorie(), ())
        self.assertEqual(len(self.sluzba.nacti_kategorie_delky_zamestnani()), 2)

        self.assertIsNone(self.sluzba.nacti_hranici_zive_evidence())
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_hranici_zive_evidence(datetime(2024, 1, 1))
        self.assertIsNone(self.sluzba.nacti_hranici_zive_evidence())
        self.sluzba.ulozit_hranici_zive_evidence(date(2020, 1, 1))
        self.assertEqual(self.sluzba.nacti_hranici_zive_evidence(), date(2020, 1, 1))
        self.assertEqual(_pocet(self.database, "accidents"), 0)
        self.assertEqual(_pocet(self.database, "nemoci_souvisejici_s_praci"), 0)

    def test_migrace_je_idempotentni_a_surovy_zasah_odmitne_poskozeni(self) -> None:
        self.sluzba.ulozit_mesicni_vstup(2024, 4, prumerny_pocet_zamestnancu=0)
        self.sluzba.ulozit_profil(StatistickyProfil("vlastni", "Vlastní"))
        self.sluzba.ulozit_rocni_cil(2025, ltisr=Decimal("2"))
        self.sluzba.ulozit_vekove_kategorie(
            (self.sluzba.KategorieRozsahu("dospělí", 18, None),)
        )
        self.sluzba.ulozit_hranici_zive_evidence(date(2019, 6, 1))
        from core.database.database_initializer import initialize_database

        initialize_database()
        initialize_database()
        self.assertEqual(_surovy_mesic(self.database, 2024, 4), ("0.00", None))
        self.assertEqual(_pocet(self.database, "statisticke_profily"), 2)
        cil = self.sluzba.nacti_rocni_cile(2025)[0]
        self.assertEqual(cil.ltisr, Decimal("2"))
        self.assertIsNone(cil.pocet_celkem)
        self.assertIsNone(cil.pocet_smrtelnych)
        self.assertIsNone(cil.prumerna_delka_ukoncene_dpn)
        self.assertEqual(self.sluzba.nacti_hranici_zive_evidence(), date(2019, 6, 1))
        self.assertEqual(self.sluzba.nacti_vekove_kategorie()[0].nazev, "dospělí")
        self.assertEqual(_pocet(self.database, "statisticke_mesicni_vstupy"), 1)
        self.assertEqual(_pocet(self.database, "accidents"), 0)

        connection = sqlite3.connect(str(self.database))
        try:
            with self.assertRaises(sqlite3.IntegrityError) as zmena:
                connection.execute(
                    "UPDATE statisticke_profily SET nazev = 'Jiny' "
                    "WHERE identifikator = 'standardni-statistika'"
                )
            self.assertIn("nelze měnit", str(zmena.exception))
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "DELETE FROM statisticke_profily "
                    "WHERE identifikator = 'standardni-statistika'"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO statisticke_mesicni_vstupy (rok, mesic) VALUES (2024, 5)"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO statisticke_mesicni_vstupy "
                    "(rok, mesic, odpracovane_hodiny) VALUES (2024, 5, -1)"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO statisticke_vekove_kategorie "
                    "(poradi, nazev, dolni_hranice, horni_hranice) "
                    "VALUES (2, 'prekryv', 18, 30)"
                )
            connection.rollback()
        finally:
            connection.close()
        self.assertEqual(_pocet(self.database, "statisticke_profily"), 2)
        self.assertEqual(self.sluzba.nacti_vekove_kategorie()[0].dolni, 18)

    def test_delka_zamestnani_je_v_mesicich_a_cile_poctu_jsou_volitelne(self) -> None:
        pasma = tuple(
            self.sluzba.KategorieRozsahu(nazev, dolni, horni)
            for nazev, dolni, horni in reversed(_DELKA_ZAMESTNANI)
        )
        self.sluzba.ulozit_kategorie_delky_zamestnani(pasma)
        self.assertEqual(
            self.sluzba.nacti_kategorie_delky_zamestnani(),
            tuple(
                self.sluzba.KategorieRozsahu(nazev, dolni, horni)
                for nazev, dolni, horni in _DELKA_ZAMESTNANI
            ),
        )
        with self.assertRaises(self.sluzba.ZazemiChyba) as prazdne:
            self.sluzba.ulozit_kategorie_delky_zamestnani(
                (self.sluzba.KategorieRozsahu("právě 3 měsíce", 3, 3),)
            )
        self.assertEqual(str(prazdne.exception), self.sluzba.CHYBA_MESICE)
        with self.assertRaises(self.sluzba.ZazemiChyba) as prekryv:
            self.sluzba.ulozit_kategorie_delky_zamestnani(
                (
                    self.sluzba.KategorieRozsahu("méně než 3 měsíce", 0, 3),
                    self.sluzba.KategorieRozsahu("od 2 měsíců", 2, 6),
                )
            )
        self.assertEqual(str(prekryv.exception), self.sluzba.CHYBA_PREKRYV)
        self.assertEqual(len(self.sluzba.nacti_kategorie_delky_zamestnani()), 7)
        self.sluzba.ulozit_vekove_kategorie(
            (self.sluzba.KategorieRozsahu("právě 40 let", 40, 40),)
        )
        self.assertEqual(self.sluzba.nacti_vekove_kategorie()[0].horni, 40)
        self.assertEqual(len(self.sluzba.nacti_kategorie_delky_zamestnani()), 7)

        self.sluzba.ulozit_rocni_cil(2024, pocet_celkem=0)
        self.sluzba.ulozit_rocni_cil(2024, prumerna_delka_ukoncene_dpn="4,5")
        self.sluzba.ulozit_rocni_cil(2024, pocet_smrtelnych=1, pocet_zavaznych="2")
        cil = self.sluzba.nacti_rocni_cile(2024)[0]
        self.assertEqual(cil.pocet_celkem, 0)
        self.assertEqual(cil.prumerna_delka_ukoncene_dpn, Decimal("4.5"))
        self.assertEqual(cil.pocet_smrtelnych, 1)
        self.assertEqual(cil.pocet_zavaznych, 2)
        self.assertIsNone(cil.pocet_bez_dpn)
        self.assertIsNone(cil.cetnost_vsech)
        self.assertIsNone(cil.ltifr)
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_rocni_cil(2024, pocet_s_dpn=Decimal("1.5"))
        with self.assertRaises(self.sluzba.ZazemiChyba):
            self.sluzba.ulozit_rocni_cil(2024, pocet_celkem=True)
        self.assertEqual(self.sluzba.nacti_rocni_cile(2024)[0].pocet_celkem, 0)
        self.assertIsNone(self.sluzba.nacti_rocni_cile(2024)[0].pocet_s_dpn)
        self.sluzba.ulozit_rocni_cil(2024, prumerna_delka_ukoncene_dpn=None)
        self.assertIsNone(self.sluzba.nacti_rocni_cile(2024)[0].prumerna_delka_ukoncene_dpn)
        self.assertEqual(self.sluzba.nacti_rocni_cile(2024)[0].pocet_smrtelnych, 1)
        self.sluzba.ulozit_rocni_cil(2026, prumerna_delka_ukoncene_dpn=0)
        nulova_delka = self.sluzba.nacti_rocni_cile(2026)[0]
        self.assertEqual(nulova_delka.prumerna_delka_ukoncene_dpn, Decimal("0"))
        self.assertIsNone(nulova_delka.pocet_celkem)

    def test_stara_evidence_cilu_doplni_nove_sloupce_bez_nul(self) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute("DROP TABLE statisticke_rocni_cile")
            connection.execute(
                """
                CREATE TABLE statisticke_rocni_cile (
                    rok INTEGER NOT NULL PRIMARY KEY,
                    cetnost_vsech VARCHAR(64),
                    cetnost_s_dpn VARCHAR(64),
                    cetnost_dpn_delsi_nez_3 VARCHAR(64),
                    ltifr VARCHAR(64),
                    ltisr VARCHAR(64),
                    CHECK (rok >= 1 AND rok <= 9999),
                    CHECK (
                        cetnost_vsech IS NOT NULL OR cetnost_s_dpn IS NOT NULL OR
                        cetnost_dpn_delsi_nez_3 IS NOT NULL OR ltifr IS NOT NULL OR
                        ltisr IS NOT NULL
                    )
                )
                """
            )
            connection.execute(
                "INSERT INTO statisticke_rocni_cile (rok, ltisr) VALUES (2025, '2')"
            )
            connection.execute(
                "DROP TRIGGER IF EXISTS statisticke_kategorie_delky_zamestnani_prekryv_insert"
            )
            connection.execute(
                """
                CREATE TRIGGER statisticke_kategorie_delky_zamestnani_prekryv_insert
                BEFORE INSERT ON statisticke_kategorie_delky_zamestnani
                FOR EACH ROW
                WHEN EXISTS (
                    SELECT 1 FROM statisticke_kategorie_delky_zamestnani AS jina
                    WHERE jina.id != IFNULL(NEW.id, -1) AND NOT (
                        (NEW.horni_hranice IS NOT NULL AND jina.dolni_hranice > NEW.horni_hranice)
                        OR (jina.horni_hranice IS NOT NULL
                            AND NEW.dolni_hranice > jina.horni_hranice)
                    )
                )
                BEGIN
                    SELECT RAISE(ABORT, 'Kategorie se nesmí překrývat.');
                END
                """
            )
            connection.commit()
        finally:
            connection.close()

        from core.database.database_initializer import initialize_database

        initialize_database()
        cil = self.sluzba.nacti_rocni_cile(2025)[0]
        self.assertEqual(cil.ltisr, Decimal("2"))
        self.assertIsNone(cil.pocet_celkem)
        self.assertIsNone(cil.prumerna_delka_ukoncene_dpn)
        self.sluzba.ulozit_rocni_cil(2026, pocet_celkem=0)
        self.assertEqual(self.sluzba.nacti_rocni_cile(2026)[0].pocet_celkem, 0)
        self.assertIsNone(self.sluzba.nacti_rocni_cile(2026)[0].ltisr)
        self.assertIsNone(self.sluzba.nacti_rocni_cile(2025)[0].pocet_celkem)
        self.sluzba.ulozit_kategorie_delky_zamestnani(
            tuple(
                self.sluzba.KategorieRozsahu(nazev, dolni, horni)
                for nazev, dolni, horni in _DELKA_ZAMESTNANI
            )
        )
        self.assertEqual(
            [(polozka.dolni, polozka.horni) for polozka in self.sluzba.nacti_kategorie_delky_zamestnani()],
            [(dolni, horni) for _nazev, dolni, horni in _DELKA_ZAMESTNANI],
        )
        self.assertEqual(_pocet(self.database, "accidents"), 0)


def _surovy_mesic(path: Path, rok: int, mesic: int) -> tuple[str | None, int | None] | None:
    connection = sqlite3.connect(str(path))
    try:
        row = connection.execute(
            "SELECT prumerny_pocet_zamestnancu, odpracovane_hodiny "
            "FROM statisticke_mesicni_vstupy WHERE rok = ? AND mesic = ?",
            (rok, mesic),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        return None
    return row[0], row[1]
