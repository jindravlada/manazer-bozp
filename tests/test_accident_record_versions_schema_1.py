"""Databázový základ verzí záznamu o pracovním úrazu.

Test pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from core.backup.package_create import DATABASE_ARCHIVE_NAME, create_instance_backup
from core.backup.package_restore import restore_instance_backup
from core.database.release_4_3_1_update_backup import (
    _HISTORICAL_USER_TABLES,
    _has_historical_user_data,
)

_TABLES = (
    "accident_record_versions",
    "accident_record_version_reasons",
    "accident_record_obligations",
)
_TRIGGERS = (
    "accident_record_versions_accident_insert",
    "accident_record_versions_poradi_update",
    "accident_record_versions_accident_id_update",
    "accident_record_versions_druh_update",
    "accident_record_versions_self_link_insert",
    "accident_record_versions_self_link_update",
    "accident_record_versions_missing_origin_insert",
    "accident_record_versions_missing_origin_update",
    "accident_record_versions_missing_target_insert",
    "accident_record_versions_missing_target_update",
    "accident_record_versions_keep_history",
    "accident_record_version_reasons_version_insert",
    "accident_record_version_reasons_version_update",
    "accident_record_version_reasons_keep_history",
    "accident_record_obligations_version_insert",
    "accident_record_obligations_version_update",
    "accident_record_obligations_keep_history",
    "accidents_delete_record_versions",
)
_VERSION_COLUMNS = {
    "id",
    "accident_id",
    "poradi",
    "druh",
    "stav",
    "datum_zjisteni",
    "poznamka_zjisteni",
    "zalozeno",
    "vznik_migraci",
    "puvodni_verze_id",
    "puvodni_accident_id",
    "puvodni_poradi",
    "cilova_verze_id",
    "cilovy_accident_id",
    "cilove_poradi",
    "datum_presunu",
    "cas_presunu",
    "datum_zruseni",
    "cas_zruseni",
    "duvod_zruseni",
}
_LEGACY_EVIDENCE = {
    "dpn_record_update": {
        "portal_suip_done": True,
        "portal_suip_date": "2026-03-12",
    },
    "admin_zaslani": [
        {
            "key": "aktualizace_zp",
            "datum": "2026-03-14",
            "lhuta": "2026-03-16",
            "predano": True,
        }
    ],
}


def _tables(path: Path) -> set[str]:
    connection = sqlite3.connect(str(path))
    try:
        return {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    finally:
        connection.close()


def _columns(path: Path, table: str) -> set[str]:
    connection = sqlite3.connect(str(path))
    try:
        return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


def _triggers(path: Path) -> set[str]:
    connection = sqlite3.connect(str(path))
    try:
        return {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger'"
            )
        }
    finally:
        connection.close()


class AccidentRecordVersionsSchemaTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-versions-"))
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
        self.settings = self.home / "settings.json"
        self.settings.write_text("{}\n", encoding="utf-8")
        from core.database.database_initializer import initialize_database

        initialize_database()

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_nova_databaze_ma_prazdne_tabulky_a_ochranu(self) -> None:
        tables = _tables(self.database)
        for name in _TABLES:
            self.assertIn(name, tables)
            self.assertIn(name, _HISTORICAL_USER_TABLES)
        self.assertTrue(_VERSION_COLUMNS <= _columns(self.database, "accident_record_versions"))
        self.assertNotIn("period_id", _columns(self.database, "accident_record_versions"))
        self.assertIn("period_id", _columns(self.database, "accident_dpn_record_updates"))
        self.assertTrue(set(_TRIGGERS) <= _triggers(self.database))
        connection = sqlite3.connect(str(self.database))
        try:
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 0)
            indexes = {
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index'"
                )
            }
            counts = {
                name: connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                for name in _TABLES
            }
        finally:
            connection.close()
        self.assertIn("uq_accident_record_version_poradi", indexes)
        self.assertIn("uq_accident_record_obligation_klic", indexes)
        self.assertEqual(counts, {name: 0 for name in _TABLES})
        self.assertFalse(
            _has_historical_user_data(self.database, self.storage.attachments_dir)
        )

    def test_opakovaná_inicializace_zachova_json_a_nezalozi_verze(self) -> None:
        from core.database.database_initializer import initialize_database

        accident_id = self._insert_accident()
        initialize_database()
        initialize_database()

        connection = sqlite3.connect(str(self.database))
        try:
            saved = connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
            trigger_count = connection.execute(
                "SELECT COUNT(*) FROM sqlite_master "
                "WHERE type = 'trigger' AND name = 'accidents_delete_record_versions'"
            ).fetchone()[0]
            counts = {
                name: connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                for name in _TABLES
            }
            legacy = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_record_updates"
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual(json.loads(saved), _LEGACY_EVIDENCE)
        self.assertEqual(trigger_count, 1)
        self.assertEqual(counts, {name: 0 for name in _TABLES})
        self.assertEqual(legacy, 0)

    def test_existujici_databaze_doplni_tabulky_bez_zmeny_dat(self) -> None:
        from core.database.database_initializer import initialize_database

        accident_id = self._insert_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_dpn_periods(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2026-04-01', '2026-04-03')",
                (accident_id,),
            )
            connection.execute(
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, NULL, 1)",
                (accident_id,),
            )
            connection.commit()
            for name in _TRIGGERS:
                connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            for name in _TABLES:
                connection.execute(f'DROP TABLE IF EXISTS "{name}"')
            connection.commit()
        finally:
            connection.close()

        initialize_database()

        connection = sqlite3.connect(str(self.database))
        try:
            saved = connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
            dpn = connection.execute(
                "SELECT dpn_od, dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
            periods = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_periods"
            ).fetchone()[0]
            legacy_updates = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_record_updates"
            ).fetchone()[0]
            counts = {
                name: connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                for name in _TABLES
            }
        finally:
            connection.close()

        self.assertEqual(json.loads(saved), _LEGACY_EVIDENCE)
        self.assertEqual(dpn, ("2026-02-02", "2026-02-10"))
        self.assertEqual(periods, 1)
        self.assertEqual(legacy_updates, 1)
        self.assertEqual(counts, {name: 0 for name in _TABLES})
        self.assertTrue(set(_TRIGGERS) <= _triggers(self.database))

    def test_poradi_je_jedinecne_a_nemenne(self) -> None:
        first_id = self._insert_accident()
        second_id = self._insert_accident("4/2026")
        connection = sqlite3.connect(str(self.database))
        try:
            initial_id = self._insert_version(connection, first_id, 0, "prvotni")
            update_id = self._insert_version(
                connection, first_id, 1, "aktualizace", "2026-03-01"
            )
            self._insert_version(connection, second_id, 1, "aktualizace", "2026-03-02")
            self._reject_unique(
                connection,
                "INSERT INTO accident_record_versions(accident_id, poradi, druh) "
                "VALUES (?, 0, 'prvotni')",
                (first_id,),
            )
            self._reject_check(
                connection,
                "INSERT INTO accident_record_versions(accident_id, poradi, druh) "
                "VALUES (?, 2, 'prvotni')",
                (first_id,),
                "ck_accident_record_version_druh_poradi",
            )
            without_discovery = self._insert_version(
                connection, first_id, 2, "aktualizace"
            )
            self._reject_check(
                connection,
                "UPDATE accident_record_versions SET poznamka_zjisteni = ? "
                "WHERE id = ?",
                ("x" * 201, without_discovery),
                "ck_accident_record_version_poznamka",
            )
            self._reject(
                connection,
                "UPDATE accident_record_versions SET poradi = 3 WHERE id = ?",
                (update_id,),
                "Pořadové číslo verze záznamu nelze změnit.",
            )
            self._reject(
                connection,
                "UPDATE accident_record_versions SET accident_id = ? WHERE id = ?",
                (second_id, update_id),
                "Úraz verze záznamu nelze změnit.",
            )
            self._reject(
                connection,
                "UPDATE accident_record_versions SET druh = 'prvotni' WHERE id = ?",
                (update_id,),
                "Druh verze záznamu nelze změnit.",
            )
            self._reject_check(
                connection,
                "UPDATE accident_record_versions SET stav = 'zrusena' WHERE id = ?",
                (update_id,),
                "ck_accident_record_version_zruseni",
            )
            connection.execute(
                """
                UPDATE accident_record_versions
                SET stav = 'zrusena', datum_zruseni = '2026-04-02',
                    cas_zruseni = '09:15:00', duvod_zruseni = 'Chybně založená'
                WHERE id = ?
                """,
                (update_id,),
            )
            self._reject_check(
                connection,
                "UPDATE accident_record_versions SET duvod_zruseni = 'nelze' WHERE id = ?",
                (without_discovery,),
                "ck_accident_record_version_zruseni",
            )
            connection.commit()
            self._reject_unique(
                connection,
                "INSERT INTO accident_record_versions("
                "accident_id, poradi, druh, datum_zjisteni) "
                "VALUES (?, 1, 'aktualizace', '2026-04-01')",
                (first_id,),
            )
            stored = connection.execute(
                "SELECT poradi, druh, stav FROM accident_record_versions WHERE id = ?",
                (initial_id,),
            ).fetchone()
            cancelled = connection.execute(
                "SELECT poradi, stav FROM accident_record_versions WHERE id = ?",
                (update_id,),
            ).fetchone()
            optional = connection.execute(
                "SELECT datum_zjisteni, poznamka_zjisteni, zalozeno, vznik_migraci "
                "FROM accident_record_versions WHERE id = ?",
                (without_discovery,),
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(stored, (0, "prvotni", "neodeslana"))
        self.assertEqual(cancelled, (1, "zrusena"))
        self.assertEqual(optional, (None, "", None, 0))

    def test_stare_schema_doplni_sloupce_a_uvolni_datum_zjisteni(self) -> None:
        from core.database.database_initializer import (
            _ensure_accident_record_version_shape,
        )

        accident_id = self._insert_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            for name in _TRIGGERS:
                if "accident_record_version" in name:
                    connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            connection.execute("DROP TABLE accident_record_versions")
            connection.execute(
                """
                CREATE TABLE accident_record_versions (
                    id INTEGER PRIMARY KEY,
                    accident_id INTEGER NOT NULL,
                    poradi INTEGER NOT NULL,
                    druh VARCHAR(20) NOT NULL,
                    stav VARCHAR(20) NOT NULL DEFAULT 'neodeslana',
                    datum_zjisteni DATE,
                    puvodni_verze_id INTEGER,
                    puvodni_accident_id INTEGER,
                    puvodni_poradi INTEGER,
                    cilova_verze_id INTEGER,
                    cilovy_accident_id INTEGER,
                    cilove_poradi INTEGER,
                    CONSTRAINT ck_accident_record_version_druh_poradi CHECK (
                        (druh = 'prvotni' AND poradi = 0)
                        OR (druh = 'aktualizace' AND poradi >= 1)
                    ),
                    CONSTRAINT ck_accident_record_version_zjisteni CHECK (
                        druh <> 'aktualizace' OR datum_zjisteni IS NOT NULL
                    )
                )
                """
            )
            connection.execute(
                "INSERT INTO accident_record_versions("
                "accident_id, poradi, druh, datum_zjisteni, stav) "
                "VALUES (?, 1, 'aktualizace', '2026-05-01', 'odeslana')",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()

        _ensure_accident_record_version_shape()
        _ensure_accident_record_version_shape()

        connection = sqlite3.connect(str(self.database))
        try:
            create_sql = connection.execute(
                "SELECT sql FROM sqlite_master WHERE name = 'accident_record_versions'"
            ).fetchone()[0]
            kept = connection.execute(
                "SELECT poradi, datum_zjisteni, poznamka_zjisteni, zalozeno, "
                "vznik_migraci FROM accident_record_versions"
            ).fetchone()
            connection.execute(
                "INSERT INTO accident_record_versions(accident_id, poradi, druh) "
                "VALUES (?, 2, 'aktualizace')",
                (accident_id,),
            )
            connection.commit()
            added = connection.execute(
                "SELECT datum_zjisteni FROM accident_record_versions WHERE poradi = 2"
            ).fetchone()
            zruseni = connection.execute(
                "SELECT datum_zruseni, cas_zruseni, duvod_zruseni "
                "FROM accident_record_versions WHERE poradi = 1"
            ).fetchone()
        finally:
            connection.close()
        self.assertNotIn("ck_accident_record_version_zjisteni", create_sql)
        self.assertIn("ck_accident_record_version_zruseni", create_sql)
        self.assertEqual(kept, (1, "2026-05-01", "", None, 0))
        self.assertEqual(zruseni, (None, "", ""))
        self.assertEqual(added, (None,))

    def test_doplni_udaje_zruseni_a_ponecha_dosavadni_radky(self) -> None:
        from core.database.database_initializer import (
            _ensure_accident_record_version_shape,
        )

        accident_id = self._insert_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            for name in _TRIGGERS:
                if (
                    "accident_record_version" in name
                    or name == "accidents_delete_record_versions"
                ):
                    connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            connection.execute("DROP TABLE accident_record_versions")
            connection.execute(
                """
                CREATE TABLE accident_record_versions (
                    id INTEGER PRIMARY KEY,
                    accident_id INTEGER NOT NULL,
                    poradi INTEGER NOT NULL,
                    druh VARCHAR(20) NOT NULL,
                    stav VARCHAR(20) NOT NULL DEFAULT 'neodeslana',
                    datum_zjisteni DATE,
                    poznamka_zjisteni VARCHAR(200) NOT NULL DEFAULT '',
                    zalozeno DATETIME,
                    vznik_migraci INTEGER NOT NULL DEFAULT 0,
                    puvodni_verze_id INTEGER,
                    puvodni_accident_id INTEGER,
                    puvodni_poradi INTEGER,
                    cilova_verze_id INTEGER,
                    cilovy_accident_id INTEGER,
                    cilove_poradi INTEGER
                )
                """
            )
            connection.execute(
                """
                INSERT INTO accident_record_versions(
                    accident_id, poradi, druh, stav, datum_zjisteni,
                    poznamka_zjisteni, zalozeno, vznik_migraci
                ) VALUES (?, 1, 'aktualizace', 'odeslana', '2026-05-01',
                          'poznámka', '2026-05-01 10:00:00', 0)
                """,
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()

        _ensure_accident_record_version_shape()
        _ensure_accident_record_version_shape()

        connection = sqlite3.connect(str(self.database))
        try:
            create_sql = connection.execute(
                "SELECT sql FROM sqlite_master WHERE name = 'accident_record_versions'"
            ).fetchone()[0]
            kept = connection.execute(
                """
                SELECT poradi, stav, datum_zjisteni, poznamka_zjisteni, zalozeno,
                       datum_zruseni, cas_zruseni, duvod_zruseni
                FROM accident_record_versions
                """
            ).fetchone()
        finally:
            connection.close()
        self.assertIn("ck_accident_record_version_zruseni", create_sql)
        self.assertEqual(
            kept,
            (
                1,
                "odeslana",
                "2026-05-01",
                "poznámka",
                "2026-05-01 10:00:00",
                None,
                "",
                "",
            ),
        )

    def test_povinnosti_verzi_jsou_nezavisle_a_duvodu_muze_byt_vic(self) -> None:
        accident_id = self._insert_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            first_id = self._insert_version(
                connection, accident_id, 1, "aktualizace", "2026-03-01"
            )
            second_id = self._insert_version(
                connection, accident_id, 2, "aktualizace", "2026-04-01"
            )
            self._insert_row(
                connection,
                "INSERT INTO accident_record_version_reasons(version_id, puvod, duvod) "
                "VALUES (?, 'dpn', 'Ukončení prvotní DPN')",
                (first_id,),
            )
            self._insert_row(
                connection,
                "INSERT INTO accident_record_version_reasons(version_id, puvod, duvod) "
                "VALUES (?, 'druh_urazu', 'Změna druhu úrazu')",
                (first_id,),
            )
            self._reject_check(
                connection,
                "INSERT INTO accident_record_version_reasons(version_id, puvod, duvod) "
                "VALUES (?, 'dpn', '   ')",
                (first_id,),
                "ck_accident_record_reason_duvod",
            )
            self._insert_row(
                connection,
                "INSERT INTO accident_record_obligations("
                "version_id, klic, datum, lhuta, predano) "
                "VALUES (?, 'aktualizace_zp', '2026-03-02', '2026-03-02', 1)",
                (first_id,),
            )
            self._insert_row(
                connection,
                "INSERT INTO accident_record_obligations("
                "version_id, klic, datum, lhuta, predano) "
                "VALUES (?, 'aktualizace_zp', '', '2026-04-02', 0)",
                (second_id,),
            )
            self._reject_unique(
                connection,
                "INSERT INTO accident_record_obligations(version_id, klic) "
                "VALUES (?, 'aktualizace_zp')",
                (first_id,),
            )
            self._insert_row(
                connection,
                "INSERT INTO accident_record_version_reasons(version_id, puvod, duvod) "
                "VALUES (?, 'hospitalizace', 'Doplnění hospitalizace')",
                (first_id,),
            )
            connection.commit()
            reasons = connection.execute(
                "SELECT COUNT(*) FROM accident_record_version_reasons WHERE version_id = ?",
                (first_id,),
            ).fetchone()[0]
            duties = connection.execute(
                "SELECT version_id, datum, lhuta, predano "
                "FROM accident_record_obligations ORDER BY version_id"
            ).fetchall()
        finally:
            connection.close()
        self.assertEqual(reasons, 3)
        self.assertEqual(
            duties,
            [
                (first_id, "2026-03-02", "2026-03-02", 1),
                (second_id, "", "2026-04-02", 0),
            ],
        )

    def test_vazby_odmitnou_neexistujici_uraz_nebo_verzi(self) -> None:
        accident_id = self._insert_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            version_id = self._insert_version(connection, accident_id, 0, "prvotni")
            connection.commit()
            self._reject(
                connection,
                "INSERT INTO accident_record_versions(accident_id, poradi, druh) "
                "VALUES (?, 0, 'prvotni')",
                (accident_id + 1000,),
                "Verzi záznamu nelze přiřadit k neexistujícímu úrazu.",
            )
            self._reject(
                connection,
                "INSERT INTO accident_record_version_reasons(version_id, puvod, duvod) "
                "VALUES (99999, 'rucni', 'Ruční důvod')",
                (),
                "Důvod verze záznamu nelze přiřadit k neexistující verzi.",
            )
            self._reject(
                connection,
                "INSERT INTO accident_record_obligations(version_id, klic) "
                "VALUES (99999, 'aktualizace_zp')",
                (),
                "Povinnost verze záznamu nelze přiřadit k neexistující verzi.",
            )
            self._reject(
                connection,
                "UPDATE accident_record_versions SET cilova_verze_id = id WHERE id = ?",
                (version_id,),
                "Verze záznamu nemůže odkazovat sama na sebe.",
            )
            self._reject(
                connection,
                "UPDATE accident_record_versions SET puvodni_verze_id = 99999 WHERE id = ?",
                (version_id,),
                "Původní umístění přesunu neexistuje.",
            )
            self._reject(
                connection,
                "DELETE FROM accident_record_versions WHERE id = ?",
                (version_id,),
                "Verzi záznamu nelze smazat. Zrušení se eviduje stavem.",
            )
        finally:
            connection.close()

    def test_smazani_obdobi_dpn_ponecha_historii_verzi(self) -> None:
        accident_id = self._insert_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_dpn_periods(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2026-04-01', '2026-04-05')",
                (accident_id,),
            )
            period_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
            connection.execute(
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, ?, 1)",
                (accident_id, period_id),
            )
            version_id = self._insert_version(
                connection, accident_id, 1, "aktualizace", "2026-04-06"
            )
            self._insert_row(
                connection,
                "INSERT INTO accident_record_version_reasons(version_id, puvod, duvod) "
                "VALUES (?, 'dpn', 'Ukončení dalšího období')",
                (version_id,),
            )
            self._insert_row(
                connection,
                "INSERT INTO accident_record_obligations(version_id, klic, lhuta) "
                "VALUES (?, 'aktualizace_oip_obu_portal', '2026-04-07')",
                (version_id,),
            )
            connection.execute(
                "DELETE FROM accident_dpn_periods WHERE id = ?",
                (period_id,),
            )
            connection.commit()
            legacy = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_record_updates"
            ).fetchone()[0]
            version = connection.execute(
                "SELECT poradi, datum_zjisteni FROM accident_record_versions WHERE id = ?",
                (version_id,),
            ).fetchone()
            reason = connection.execute(
                "SELECT duvod FROM accident_record_version_reasons WHERE version_id = ?",
                (version_id,),
            ).fetchone()[0]
            duty = connection.execute(
                "SELECT lhuta FROM accident_record_obligations WHERE version_id = ?",
                (version_id,),
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(legacy, 0)
        self.assertEqual(version, (1, "2026-04-06"))
        self.assertEqual(reason, "Ukončení dalšího období")
        self.assertEqual(duty, "2026-04-07")

    def test_presun_ponecha_cislo_a_smaze_se_jen_s_urazem(self) -> None:
        source_id = self._insert_accident("3/2026")
        target_id = self._insert_accident("8/2026")
        connection = sqlite3.connect(str(self.database))
        try:
            source_version = self._insert_version(
                connection, source_id, 1, "aktualizace", "2026-05-01"
            )
            reason_id = self._insert_row(
                connection,
                "INSERT INTO accident_record_version_reasons(version_id, puvod, duvod) "
                "VALUES (?, 'rucni', 'Chybně založeno')",
                (source_version,),
            )
            duty_id = self._insert_row(
                connection,
                "INSERT INTO accident_record_obligations("
                "version_id, klic, datum, lhuta, predano) "
                "VALUES (?, 'aktualizace_zp', '2026-05-02', '2026-05-04', 1)",
                (source_version,),
            )
            target_version = self._insert_version(
                connection,
                target_id,
                1,
                "aktualizace",
                "2026-05-01",
                puvodni_verze_id=source_version,
                puvodni_accident_id=source_id,
                puvodni_poradi=1,
            )
            connection.execute(
                "UPDATE accident_record_versions SET stav = 'presunuta', "
                "cilova_verze_id = ?, cilovy_accident_id = ?, cilove_poradi = 1 "
                "WHERE id = ?",
                (target_version, target_id, source_version),
            )
            connection.execute(
                "UPDATE accident_record_version_reasons SET version_id = ? WHERE id = ?",
                (target_version, reason_id),
            )
            connection.execute(
                "UPDATE accident_record_obligations SET version_id = ? WHERE id = ?",
                (target_version, duty_id),
            )
            connection.commit()
            self._reject_unique(
                connection,
                "INSERT INTO accident_record_versions("
                "accident_id, poradi, druh, datum_zjisteni) "
                "VALUES (?, 1, 'aktualizace', '2026-06-01')",
                (source_id,),
            )
            self._reject_check(
                connection,
                "UPDATE accident_record_versions SET stav = 'presunuta', "
                "cilovy_accident_id = NULL WHERE id = ?",
                (source_version,),
                "ck_accident_record_version_presun",
            )
            connection.execute("DELETE FROM accidents WHERE id = ?", (source_id,))
            connection.commit()
            source_left = connection.execute(
                "SELECT COUNT(*) FROM accident_record_versions WHERE accident_id = ?",
                (source_id,),
            ).fetchone()[0]
            target_row = connection.execute(
                "SELECT poradi, puvodni_verze_id, puvodni_accident_id, puvodni_poradi, "
                "datum_zjisteni FROM accident_record_versions WHERE id = ?",
                (target_version,),
            ).fetchone()
            duty = connection.execute(
                "SELECT version_id, datum, lhuta, predano "
                "FROM accident_record_obligations WHERE id = ?",
                (duty_id,),
            ).fetchone()
            reason = connection.execute(
                "SELECT version_id, duvod FROM accident_record_version_reasons WHERE id = ?",
                (reason_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(source_left, 0)
        self.assertEqual(target_row, (1, None, source_id, 1, "2026-05-01"))
        self.assertEqual(duty, (target_version, "2026-05-02", "2026-05-04", 1))
        self.assertEqual(reason, (target_version, "Chybně založeno"))

    def test_zaloha_a_obnova_vrati_verze(self) -> None:
        accident_id = self._insert_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            version_id = self._insert_version(
                connection, accident_id, 1, "aktualizace", "2026-03-20"
            )
            connection.execute(
                "INSERT INTO accident_record_obligations(version_id, klic, lhuta) "
                "VALUES (?, 'aktualizace_zp', '2026-03-21')",
                (version_id,),
            )
            connection.commit()
        finally:
            connection.close()
        self.session.dispose_database_engine()
        self.assertTrue(
            _has_historical_user_data(self.database, self.storage.attachments_dir)
        )

        package = self.home / "verze.mbbackup"
        create_instance_backup(
            package,
            workspace_root=self.storage.base,
            database_path=self.database,
            settings_path=self.settings,
        )
        with zipfile.ZipFile(package) as archive:
            snapshot_path = self.home / "snapshot.db"
            snapshot_path.write_bytes(archive.read(DATABASE_ARCHIVE_NAME))
        snapshot = sqlite3.connect(str(snapshot_path))
        try:
            archived = snapshot.execute(
                "SELECT klic, lhuta FROM accident_record_obligations"
            ).fetchone()
        finally:
            snapshot.close()
        self.assertEqual(archived, ("aktualizace_zp", "2026-03-21"))

        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute("DELETE FROM accidents WHERE id = ?", (accident_id,))
            connection.commit()
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_record_versions"
                ).fetchone()[0],
                0,
            )
        finally:
            connection.close()

        restore_instance_backup(
            package,
            workspace_root=self.storage.base,
            settings_path=self.settings,
        )
        connection = sqlite3.connect(str(self.database))
        try:
            restored = connection.execute(
                "SELECT druh, poradi, datum_zjisteni FROM accident_record_versions"
            ).fetchone()
            duty = connection.execute(
                "SELECT klic, lhuta FROM accident_record_obligations"
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(restored, ("aktualizace", 1, "2026-03-20"))
        self.assertEqual(duty, ("aktualizace_zp", "2026-03-21"))

    def _reject(
        self,
        connection: sqlite3.Connection,
        sql: str,
        params: tuple,
        message: str,
    ) -> None:
        connection.execute("SAVEPOINT integrity_check")
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            connection.execute(sql, params)
        self.assertIn(message, str(caught.exception))
        connection.execute("ROLLBACK TO integrity_check")
        connection.execute("RELEASE integrity_check")

    def _reject_unique(
        self,
        connection: sqlite3.Connection,
        sql: str,
        params: tuple,
    ) -> None:
        connection.execute("SAVEPOINT integrity_check")
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            connection.execute(sql, params)
        self.assertIn("UNIQUE constraint failed", str(caught.exception))
        connection.execute("ROLLBACK TO integrity_check")
        connection.execute("RELEASE integrity_check")

    def _reject_check(
        self,
        connection: sqlite3.Connection,
        sql: str,
        params: tuple,
        constraint: str,
    ) -> None:
        connection.execute("SAVEPOINT integrity_check")
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            connection.execute(sql, params)
        self.assertIn(constraint, str(caught.exception))
        connection.execute("ROLLBACK TO integrity_check")
        connection.execute("RELEASE integrity_check")

    def _insert_row(
        self,
        connection: sqlite3.Connection,
        sql: str,
        params: tuple,
    ) -> int:
        connection.execute(sql, params)
        return int(connection.execute("SELECT last_insert_rowid()").fetchone()[0])

    def _insert_version(
        self,
        connection: sqlite3.Connection,
        accident_id: int,
        poradi: int,
        druh: str,
        datum_zjisteni: str | None = None,
        *,
        puvodni_verze_id: int | None = None,
        puvodni_accident_id: int | None = None,
        puvodni_poradi: int | None = None,
    ) -> int:
        return self._insert_row(
            connection,
            "INSERT INTO accident_record_versions("
            "accident_id, poradi, druh, datum_zjisteni, "
            "puvodni_verze_id, puvodni_accident_id, puvodni_poradi) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                accident_id,
                poradi,
                druh,
                datum_zjisteni,
                puvodni_verze_id,
                puvodni_accident_id,
                puvodni_poradi,
            ),
        )

    def _insert_accident(self, number: str = "3/2026") -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        with self.session.get_session() as session:
            accident = Accident(
                number=number,
                year=2026,
                jmeno_prijmeni="Jan Novák",
                accident_date=date(2026, 2, 1),
                dpn_od=date(2026, 2, 2),
                dpn_do=date(2026, 2, 10),
            )
            session.add(accident)
            session.flush()
            session.add(
                AccidentInvestigation(
                    accident_id=accident.id,
                    zajisteni_dukazu_json=json.dumps(
                        _LEGACY_EVIDENCE,
                        ensure_ascii=False,
                    ),
                )
            )
            session.commit()
            return int(accident.id)
