"""Databáze a uložení anonymní evidence nemocí souvisejících s prací.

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
from pathlib import Path
from unittest.mock import patch

from moduly.statistiky.jadro.dny_dpn import STAV_NEUPLNY, STAV_PRUBEZNY, STAV_UPLNY
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nemoci import (
    DUVOD_NEZJISTENA_DPN,
    STAV_ANO,
    STAV_NE,
    STAV_NEZJISTENO,
    ObdobiDpnNemoci,
)

_SLOUPCE_PRIPADU = {
    "id",
    "datum_uznani",
    "dpn_stav",
    "zsu_stav",
    "zsu_datum",
    "umrti_stav",
    "umrti_datum",
}
_SLOUPCE_DPN = {"id", "nemoc_id", "poradi", "zahajeni", "ukonceni"}
_OSOBNI = ("jmeno", "osobni_cislo", "diagnoza", "odskodneni", "dokumentace")


def _pripojit(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(str(path))


class NemociEvidenceTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="nemoci-souvisejici-"))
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
        import moduly.statistiky.sluzby.nemoci_souvisejici as sluzba

        importlib.reload(sluzba)
        self.sluzba = sluzba

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_nova_databaze_ma_jen_anonymni_sloupce_a_pojistky(self) -> None:
        self.assertEqual(_sloupce(self.database, "nemoci_souvisejici_s_praci"), _SLOUPCE_PRIPADU)
        self.assertEqual(_sloupce(self.database, "nemoc_dpn_obdobi"), _SLOUPCE_DPN)
        for nazev in _OSOBNI:
            self.assertNotIn(nazev, _sloupce(self.database, "nemoci_souvisejici_s_praci"))
            self.assertNotIn(nazev, _sloupce(self.database, "nemoc_dpn_obdobi"))
        self.assertNotIn("delka", _sloupce(self.database, "nemoc_dpn_obdobi"))
        triggers = _triggers(self.database)
        self.assertIn("nemoci_zsu_stav_insert", triggers)
        self.assertIn("nemoci_dpn_stav_insert", triggers)
        self.assertIn("nemoci_umrti_datum_bez_ano_update", triggers)
        self.assertIn("nemoci_souvisejici_s_praci_delete_dpn", triggers)
        self.assertIn("nemoc_dpn_obdobi_nemoc_insert", triggers)
        self.assertIn("nemoc_dpn_obdobi_ukonceni_update", triggers)
        from core.database.release_4_3_1_update_backup import _HISTORICAL_USER_TABLES

        self.assertIn("nemoci_souvisejici_s_praci", _HISTORICAL_USER_TABLES)
        self.assertIn("nemoc_dpn_obdobi", _HISTORICAL_USER_TABLES)
        self.assertEqual(_pocet(self.database, "nemoci_souvisejici_s_praci"), 0)

    def test_ulozeni_je_atomicke_a_opakovatelna_migrace_data_nedoplnuje(self) -> None:
        prvni = self.sluzba.ulozit_nemoc(
            datum_uznani=date(2024, 6, 15),
            rozhodny_den=date(2024, 6, 30),
            dpn_stav=STAV_ANO,
            zsu_stav=STAV_ANO,
            zsu_datum=date(2024, 5, 20),
            umrti_stav=STAV_NE,
            obdobi_dpn=(
                ObdobiDpnNemoci(date(2024, 5, 28), date(2024, 6, 2)),
                ObdobiDpnNemoci(date(2024, 6, 20), None),
            ),
        )
        with self.assertRaises(self.sluzba.NemocChyba) as prekryv:
            self.sluzba.ulozit_nemoc(
                nemoc_id=prvni,
                datum_uznani=date(2024, 6, 15),
                rozhodny_den=date(2024, 6, 30),
                obdobi_dpn=(
                    ObdobiDpnNemoci(date(2024, 6, 1), date(2024, 6, 10)),
                    ObdobiDpnNemoci(date(2024, 6, 10), date(2024, 6, 12)),
                ),
            )
        self.assertEqual(str(prekryv.exception), self.sluzba.CHYBA_DPN_PREKRYV)
        self.assertEqual(_obdobi(self.database, prvni), [
            ("2024-05-28", "2024-06-02"),
            ("2024-06-20", None),
        ])
        with self.assertRaises(self.sluzba.NemocChyba):
            self.sluzba.ulozit_nemoc(
                datum_uznani=date(2024, 7, 1),
                rozhodny_den=date(2024, 6, 30),
            )
        self.assertEqual(_pocet(self.database, "nemoci_souvisejici_s_praci"), 1)

        self._znovu_inicializovat_po_vypusteni_data()
        row = _radek(self.database, prvni)
        self.assertEqual(row["datum_uznani"], "2024-06-15")
        self.assertEqual(row["dpn_stav"], STAV_ANO)
        self.assertEqual(row["zsu_stav"], STAV_ANO)
        self.assertIsNone(row["zsu_datum"])
        self.assertEqual(row["umrti_stav"], STAV_NE)
        self.assertIsNone(row["umrti_datum"])
        self.assertEqual(_pocet(self.database, "nemoci_souvisejici_s_praci"), 1)

    def test_pojistky_odmitnou_spatny_stav_a_cizi_obdobi(self) -> None:
        connection = _pripojit(self.database)
        try:
            with self.assertRaises(sqlite3.IntegrityError) as stav:
                connection.execute(
                    "INSERT INTO nemoci_souvisejici_s_praci("
                    "datum_uznani, zsu_stav, umrti_stav) VALUES ('2024-06-01', 'Mozna', 'Ne')"
                )
            self.assertIn("Neplatný stav ztížení společenského uplatnění.", str(stav.exception))
            connection.rollback()
            with self.assertRaises(sqlite3.IntegrityError) as datum:
                connection.execute(
                    "INSERT INTO nemoci_souvisejici_s_praci("
                    "datum_uznani, zsu_stav, zsu_datum, umrti_stav) "
                    "VALUES ('2024-06-01', 'Ne', '2024-06-02', 'Nezjištěno')"
                )
            self.assertIn("Datum prokázání lze uložit jen při stavu Ano.", str(datum.exception))
            connection.rollback()
            with self.assertRaises(sqlite3.IntegrityError) as cizi:
                connection.execute(
                    "INSERT INTO nemoc_dpn_obdobi(nemoc_id, poradi, zahajeni) "
                    "VALUES (99, 1, '2024-06-01')"
                )
            self.assertIn("Období DPN nelze přiřadit k neexistující nemoci.", str(cizi.exception))
            connection.rollback()
        finally:
            connection.close()
        self.assertEqual(_pocet(self.database, "nemoci_souvisejici_s_praci"), 0)
        self.assertEqual(_pocet(self.database, "nemoc_dpn_obdobi"), 0)

    def test_sluzba_odmitne_neukoncenou_dpn_ktera_neni_posledni_a_datum_bez_ano(self) -> None:
        with self.assertRaises(self.sluzba.NemocChyba) as otevrena:
            self.sluzba.ulozit_nemoc(
                datum_uznani=date(2024, 6, 15),
                rozhodny_den=date(2024, 6, 30),
                obdobi_dpn=(
                    ObdobiDpnNemoci(date(2024, 6, 1), None),
                    ObdobiDpnNemoci(date(2024, 6, 20), date(2024, 6, 21)),
                ),
            )
        self.assertEqual(str(otevrena.exception), self.sluzba.CHYBA_DPN_OTEVRENE)
        with self.assertRaises(self.sluzba.NemocChyba) as umrti:
            self.sluzba.ulozit_nemoc(
                datum_uznani=date(2024, 6, 15),
                rozhodny_den=date(2024, 6, 30),
                umrti_stav=STAV_NEZJISTENO,
                umrti_datum=date(2024, 6, 16),
            )
        self.assertEqual(str(umrti.exception), self.sluzba.CHYBA_UMRTI_DATUM)
        with self.assertRaises(ValueError):
            ObdobiDpnNemoci(date(2024, 6, 10), date(2024, 6, 9))
        self.assertEqual(_pocet(self.database, "nemoci_souvisejici_s_praci"), 0)

    def test_vypocet_z_evidence_a_smazani_nechava_knihu_urazu_nedotcenou(self) -> None:
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        uraz = accident_service.create_accident(
            jmeno_prijmeni="Jiná evidence",
            accident_date=date(2024, 6, 1),
            druh_urazu="pracovní úraz s pracovní neschopností delší než 3 kalendářní dny",
        )
        ukoly = _pocet(self.database, "tasks")
        urazy = _pocet(self.database, "accidents")
        povinnosti = _pocet(self.database, "accident_record_obligations")
        identifikator = self.sluzba.ulozit_nemoc(
            datum_uznani=date(2024, 6, 15),
            rozhodny_den=date(2024, 6, 30),
            dpn_stav=STAV_ANO,
            zsu_stav=STAV_ANO,
            zsu_datum=date(2024, 6, 18),
            umrti_stav=STAV_ANO,
            umrti_datum=date(2024, 6, 20),
            obdobi_dpn=(ObdobiDpnNemoci(date(2024, 5, 28), date(2024, 6, 2)),),
        )
        self.assertEqual(_pocet(self.database, "tasks"), ukoly)
        self.assertEqual(_pocet(self.database, "accidents"), urazy)
        self.assertEqual(_pocet(self.database, "accident_record_obligations"), povinnosti)
        vysledek = self.sluzba.spocitat_evidenci(
            SledovaneObdobi(date(2024, 6, 1), date(2024, 6, 30)),
            rozhodny_den=date(2024, 6, 30),
        )
        self.assertEqual(vysledek.pocet_uznanych.hodnota, 1)
        self.assertEqual(vysledek.pocet_uznanych.stav, STAV_UPLNY)
        self.assertEqual(vysledek.pocet_zsu.hodnota, 1)
        self.assertEqual(vysledek.pocet_umrti.hodnota, 1)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.hodnota, 6)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 2)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_UPLNY)

        self.sluzba.smazat_nemoc(identifikator)
        self.assertEqual(_pocet(self.database, "nemoci_souvisejici_s_praci"), 0)
        self.assertEqual(_pocet(self.database, "nemoc_dpn_obdobi"), 0)
        self.assertEqual(_pocet(self.database, "accidents"), urazy)
        connection = _pripojit(self.database)
        try:
            druh = connection.execute(
                "SELECT druh_urazu FROM accidents WHERE id = ?",
                (uraz.id,),
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(
            druh,
            "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny",
        )

    def test_otevrene_obdobi_z_evidence_je_prubezne_a_prazdna_evidence_je_nula(self) -> None:
        self.sluzba.ulozit_nemoc(
            datum_uznani=date(2024, 6, 10),
            rozhodny_den=date(2024, 6, 12),
            dpn_stav=STAV_ANO,
            obdobi_dpn=(ObdobiDpnNemoci(date(2024, 6, 11), None),),
        )
        vysledek = self.sluzba.spocitat_evidenci(
            SledovaneObdobi(date(2024, 6, 1), date(2024, 6, 30)),
            rozhodny_den=date(2024, 6, 12),
        )
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 2)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_PRUBEZNY)
        self.sluzba.smazat_nemoc(self.sluzba.nacti_nemoci()[0].id)
        prazdne = self.sluzba.spocitat_evidenci(
            SledovaneObdobi(date(2024, 6, 1), date(2024, 6, 30)),
            rozhodny_den=date(2024, 6, 12),
        )
        self.assertEqual(prazdne.pocet_uznanych.hodnota, 0)
        self.assertEqual(prazdne.pocet_uznanych.stav, STAV_UPLNY)
        self.assertEqual(prazdne.dny_dpn_ve_sledovanem_obdobi.hodnota, 0)

    def test_prazdny_seznam_neni_potvrzena_nepritomnost_dpn(self) -> None:
        obdobi = SledovaneObdobi(date(2024, 6, 1), date(2024, 6, 30))
        nezjisteno = self.sluzba.ulozit_nemoc(
            datum_uznani=date(2024, 6, 15),
            rozhodny_den=date(2024, 6, 30),
        )
        self.assertEqual(_radek(self.database, nezjisteno)["dpn_stav"], STAV_NEZJISTENO)
        self.assertEqual(_obdobi(self.database, nezjisteno), [])
        nezname = self.sluzba.spocitat_evidenci(obdobi, rozhodny_den=date(2024, 6, 30))
        self.assertEqual(nezname.dny_dpn_ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(nezname.dny_dpn_ve_sledovanem_obdobi.stav, STAV_NEUPLNY)
        self.assertEqual(nezname.dny_dpn_ve_sledovanem_obdobi.duvod, DUVOD_NEZJISTENA_DPN)
        with self.assertRaises(self.sluzba.NemocChyba) as chyba:
            self.sluzba.ulozit_nemoc(
                nemoc_id=nezjisteno,
                datum_uznani=date(2024, 6, 15),
                rozhodny_den=date(2024, 6, 30),
                dpn_stav=STAV_NE,
                obdobi_dpn=(ObdobiDpnNemoci(date(2024, 6, 1), date(2024, 6, 2)),),
            )
        self.assertEqual(str(chyba.exception), self.sluzba.CHYBA_DPN_PRI_NE)
        self.assertEqual(_radek(self.database, nezjisteno)["dpn_stav"], STAV_NEZJISTENO)
        self.assertEqual(_obdobi(self.database, nezjisteno), [])
        self.sluzba.ulozit_nemoc(
            nemoc_id=nezjisteno,
            datum_uznani=date(2024, 6, 15),
            rozhodny_den=date(2024, 6, 30),
            dpn_stav=STAV_NE,
        )
        potvrzene = self.sluzba.spocitat_evidenci(obdobi, rozhodny_den=date(2024, 6, 30))
        self.assertEqual(potvrzene.dny_dpn_ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(potvrzene.dny_dpn_ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertIsNone(potvrzene.dny_dpn_ve_sledovanem_obdobi.duvod)

    def test_modul_je_nezavisly_na_knize_urazu_a_povinnostech(self) -> None:
        import moduly.statistiky.jadro.nemoci as vypocet
        import moduly.statistiky.modely.nemoc_souvisejici as model

        text = "\n".join(
            inspect.getsource(modul)
            for modul in (vypocet, model, self.sluzba)
        )
        self.assertNotIn("kniha_urazu", text)
        self.assertNotIn("applicable_obligations", text)
        self.assertNotIn("Task(", text)

    def _znovu_inicializovat_po_vypusteni_data(self) -> None:
        connection = _pripojit(self.database)
        try:
            names = [
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                    "AND (name LIKE 'nemoci_%' OR name LIKE 'nemoc_dpn_%')"
                )
            ]
            for name in names:
                connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            connection.execute(
                "ALTER TABLE nemoci_souvisejici_s_praci DROP COLUMN zsu_datum"
            )
            connection.commit()
        finally:
            connection.close()
        from core.database.database_initializer import initialize_database

        initialize_database()


def _sloupce(path: Path, table: str) -> set[str]:
    connection = _pripojit(path)
    try:
        return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")}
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


def _pocet(path: Path, table: str) -> int:
    connection = _pripojit(path)
    try:
        row = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    finally:
        connection.close()
    return int(row[0])


def _obdobi(path: Path, nemoc_id: int) -> list[tuple[str, str | None]]:
    connection = _pripojit(path)
    try:
        rows = connection.execute(
            "SELECT zahajeni, ukonceni FROM nemoc_dpn_obdobi "
            "WHERE nemoc_id = ? ORDER BY poradi",
            (nemoc_id,),
        ).fetchall()
    finally:
        connection.close()
    return [(str(row[0]), None if row[1] is None else str(row[1])) for row in rows]


def _radek(path: Path, nemoc_id: int) -> sqlite3.Row:
    connection = _pripojit(path)
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute(
            "SELECT * FROM nemoci_souvisejici_s_praci WHERE id = ?",
            (nemoc_id,),
        ).fetchone()
    finally:
        connection.close()
    return row
