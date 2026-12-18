"""Databázový základ dalších DPN a hospitalizací.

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
from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    STAV_HOSPITALIZACE_NEZJISTENO,
)

_EPISODE_TABLES = (
    "accident_dpn_periods",
    "accident_hospitalizations",
    "accident_dpn_record_updates",
    "accident_dpn_care_returns",
    "accident_dpn_sickness_sends",
)
_TRIGGERS = (
    "accidents_stav_hospitalizace_insert",
    "accidents_stav_hospitalizace_update",
    "accidents_delete_episodes",
    "accident_dpn_periods_delete_evidence",
    "accident_dpn_periods_accident_insert",
    "accident_dpn_periods_accident_update",
    "accident_hospitalizations_accident_insert",
    "accident_hospitalizations_accident_update",
    "accident_dpn_record_updates_accident_insert",
    "accident_dpn_record_updates_accident_update",
    "accident_dpn_care_returns_accident_insert",
    "accident_dpn_care_returns_accident_update",
    "accident_dpn_record_updates_missing_period_insert",
    "accident_dpn_record_updates_missing_period_update",
    "accident_dpn_record_updates_foreign_period_insert",
    "accident_dpn_record_updates_foreign_period_update",
    "accident_dpn_care_returns_missing_period_insert",
    "accident_dpn_care_returns_missing_period_update",
    "accident_dpn_care_returns_foreign_period_insert",
    "accident_dpn_care_returns_foreign_period_update",
    "accident_dpn_sickness_sends_accident_insert",
    "accident_dpn_sickness_sends_accident_update",
    "accident_dpn_sickness_sends_missing_period_insert",
    "accident_dpn_sickness_sends_missing_period_update",
    "accident_dpn_sickness_sends_foreign_period_insert",
    "accident_dpn_sickness_sends_foreign_period_update",
    "accident_dpn_periods_foreign_evidence_update",
)
_MISSING_ACCIDENT = {
    "accident_dpn_periods": "Období DPN nelze přiřadit k neexistujícímu úrazu.",
    "accident_hospitalizations": "Hospitalizaci nelze přiřadit k neexistujícímu úrazu.",
    "accident_dpn_record_updates": (
        "Aktualizaci záznamu nelze přiřadit k neexistujícímu úrazu."
    ),
    "accident_dpn_care_returns": "Evidenci péče nelze přiřadit k neexistujícímu úrazu.",
    "accident_dpn_sickness_sends": (
        "Podklady k nemocenskému nelze přiřadit k neexistujícímu úrazu."
    ),
}
_STORED_LENGTH_COLUMNS = ("delka", "delka_dnu", "pocet_dnu")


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


class AccidentEpisodesSchemaTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-episodes-"))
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

    def test_nova_databaze_ma_tabulky_bez_ulozenych_delek(self) -> None:
        tables = _tables(self.database)
        for name in _EPISODE_TABLES:
            self.assertIn(name, tables)
            columns = _columns(self.database, name)
            if name in {"accident_dpn_periods", "accident_hospitalizations"}:
                self.assertIn("zahajeni", columns)
                self.assertIn("ukonceni", columns)
            for length_name in _STORED_LENGTH_COLUMNS:
                self.assertNotIn(length_name, columns)
        accident_columns = _columns(self.database, "accidents")
        self.assertIn("dpn_od", accident_columns)
        self.assertIn("dpn_do", accident_columns)
        self.assertIn("stav_hospitalizace", accident_columns)
        self.assertTrue(set(_TRIGGERS) <= _triggers(self.database))
        connection = sqlite3.connect(str(self.database))
        try:
            indexes = {
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index'"
                )
            }
        finally:
            connection.close()
        self.assertIn("uq_accident_dpn_record_update_primary", indexes)
        self.assertIn("uq_accident_dpn_care_return_period", indexes)
        for name in _EPISODE_TABLES:
            self.assertIn(name, _HISTORICAL_USER_TABLES)

    def test_inicializace_je_opakovatelna_a_prvotni_dpn_se_nekopiruje(self) -> None:
        from core.database.database_initializer import initialize_database
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        evidence = {
            "dpn_record_update": {"portal_suip_done": True},
            "dpn_care_return": {"return_mode": "návrat na dosavadní práci"},
            "dpn_employer_responsibility": {"note": "beze změny"},
        }
        with self.session.get_session() as session:
            accident = Accident(
                number="1/2026",
                year=2026,
                jmeno_prijmeni="Jan Novák",
                dpn_od=date(2026, 3, 1),
                dpn_do=date(2026, 3, 10),
            )
            session.add(accident)
            session.flush()
            session.add(
                AccidentInvestigation(
                    accident_id=accident.id,
                    zajisteni_dukazu_json=json.dumps(evidence, ensure_ascii=False),
                )
            )
            session.commit()
            accident_id = accident.id

        initialize_database()

        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT dpn_od, dpn_do, stav_hospitalizace FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
            saved_json = connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
            period_count = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_periods"
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual(row[0], "2026-03-01")
        self.assertEqual(row[1], "2026-03-10")
        self.assertEqual(row[2], STAV_HOSPITALIZACE_NEZJISTENO)
        self.assertEqual(json.loads(saved_json), evidence)
        self.assertEqual(period_count, 0)

    def test_databaze_verze_431_doplni_strukturu_bez_zmeny_dat(self) -> None:
        from core.database.database_initializer import initialize_database

        self._insert_legacy_accident()
        self._strip_episode_schema()
        initialize_database()

        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT dpn_od, dpn_do, stav_hospitalizace, popis_urazoveho_deje "
                "FROM accidents WHERE id = 1"
            ).fetchone()
            saved_json = connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = 1"
            ).fetchone()[0]
            counts = {
                name: connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                for name in _EPISODE_TABLES
            }
        finally:
            connection.close()

        self.assertEqual(row[0], "2024-05-02")
        self.assertEqual(row[1], "2024-05-08")
        self.assertEqual(row[2], STAV_HOSPITALIZACE_NEZJISTENO)
        self.assertEqual(row[3], "Původní popis")
        self.assertEqual(json.loads(saved_json)["dpn_care_return"]["exam_result"], "beze změny")
        self.assertTrue(set(_EPISODE_TABLES) <= _tables(self.database))
        self.assertTrue(set(_TRIGGERS) <= _triggers(self.database))
        self.assertEqual(counts, {name: 0 for name in _EPISODE_TABLES})

    def test_smazani_urazu_odstrani_podrizene_zaznamy(self) -> None:
        accident_id = self._insert_legacy_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_dpn_periods(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2024-06-01', '2024-06-04')",
                (accident_id,),
            )
            period_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
            connection.execute(
                "INSERT INTO accident_hospitalizations(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2024-05-02', '2024-05-03')",
                (accident_id,),
            )
            connection.execute(
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, NULL, 1)",
                (accident_id,),
            )
            connection.execute(
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, ?, 1)",
                (accident_id, period_id),
            )
            connection.execute(
                "INSERT INTO accident_dpn_care_returns(accident_id, period_id, poradi) "
                "VALUES (?, ?, 1)",
                (accident_id, period_id),
            )
            connection.execute("DELETE FROM accident_dpn_periods WHERE id = ?", (period_id,))
            remaining_updates = connection.execute(
                "SELECT period_id FROM accident_dpn_record_updates ORDER BY id"
            ).fetchall()
            self.assertEqual(remaining_updates, [(None,)])
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM accident_dpn_care_returns").fetchone()[0],
                0,
            )
            connection.execute("DELETE FROM accidents WHERE id = ?", (accident_id,))
            connection.commit()
            for name in _EPISODE_TABLES:
                self.assertEqual(
                    connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0],
                    0,
                )
        finally:
            connection.close()

    def test_podrizene_zaznamy_vyzaduji_existujici_uraz(self) -> None:
        accident_id = self._insert_legacy_accident()
        missing_id = accident_id + 1000
        connection = sqlite3.connect(str(self.database))
        try:
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 0)
            self._reject(
                connection,
                "INSERT INTO accident_dpn_periods(accident_id, poradi) VALUES (?, 1)",
                (missing_id,),
                _MISSING_ACCIDENT["accident_dpn_periods"],
            )
            self._reject(
                connection,
                "INSERT INTO accident_hospitalizations(accident_id, poradi) "
                "VALUES (?, 1)",
                (missing_id,),
                _MISSING_ACCIDENT["accident_hospitalizations"],
            )
            self._reject(
                connection,
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, NULL, 1)",
                (missing_id,),
                _MISSING_ACCIDENT["accident_dpn_record_updates"],
            )
            self._reject(
                connection,
                "INSERT INTO accident_dpn_care_returns(accident_id, period_id, poradi) "
                "VALUES (?, NULL, 1)",
                (missing_id,),
                _MISSING_ACCIDENT["accident_dpn_care_returns"],
            )
            period_id = self._insert_period(connection, accident_id)
            hospitalization_id = self._insert_row(
                connection,
                "INSERT INTO accident_hospitalizations(accident_id, poradi) VALUES (?, 1)",
                (accident_id,),
            )
            update_id = self._insert_row(
                connection,
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, NULL, 1)",
                (accident_id,),
            )
            care_id = self._insert_row(
                connection,
                "INSERT INTO accident_dpn_care_returns(accident_id, period_id, poradi) "
                "VALUES (?, NULL, 1)",
                (accident_id,),
            )
            connection.commit()
            for table, row_id in (
                ("accident_dpn_periods", period_id),
                ("accident_hospitalizations", hospitalization_id),
                ("accident_dpn_record_updates", update_id),
                ("accident_dpn_care_returns", care_id),
            ):
                self._reject(
                    connection,
                    f"UPDATE {table} SET accident_id = ? WHERE id = ?",
                    (missing_id, row_id),
                    _MISSING_ACCIDENT[table],
                )
            connection.execute(
                "UPDATE accident_dpn_periods SET zahajeni = '2024-06-02' WHERE id = ?",
                (period_id,),
            )
            connection.commit()
            stored = connection.execute(
                "SELECT accident_id, zahajeni FROM accident_dpn_periods WHERE id = ?",
                (period_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(stored, (accident_id, "2024-06-02"))

    def test_evidence_patri_jen_k_obdobi_stejneho_urazu(self) -> None:
        first_id = self._insert_legacy_accident()
        second_id = self._insert_legacy_accident("4/2024")
        third_id = self._insert_legacy_accident("5/2024")
        connection = sqlite3.connect(str(self.database))
        try:
            own_period = self._insert_period(connection, first_id)
            foreign_period = self._insert_period(connection, second_id)
            connection.commit()
            for table, label in (
                ("accident_dpn_record_updates", "Aktualizaci záznamu"),
                ("accident_dpn_care_returns", "Evidenci péče"),
            ):
                self._reject(
                    connection,
                    f"INSERT INTO {table}(accident_id, period_id, poradi) VALUES (?, ?, 1)",
                    (first_id, 99999),
                    f"{label} nelze přiřadit k neexistujícímu období DPN.",
                )
                self._reject(
                    connection,
                    f"INSERT INTO {table}(accident_id, period_id, poradi) VALUES (?, ?, 1)",
                    (first_id, foreign_period),
                    f"{label} nelze přiřadit k období DPN jiného úrazu.",
                )
            update_id = self._insert_row(
                connection,
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, ?, 2)",
                (first_id, own_period),
            )
            care_id = self._insert_row(
                connection,
                "INSERT INTO accident_dpn_care_returns(accident_id, period_id, poradi) "
                "VALUES (?, ?, 1)",
                (first_id, own_period),
            )
            primary_id = self._insert_row(
                connection,
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, NULL, 1)",
                (first_id,),
            )
            connection.commit()
            for table, row_id in (
                ("accident_dpn_record_updates", update_id),
                ("accident_dpn_care_returns", care_id),
            ):
                label = (
                    "Aktualizaci záznamu"
                    if table == "accident_dpn_record_updates"
                    else "Evidenci péče"
                )
                self._reject(
                    connection,
                    f"UPDATE {table} SET period_id = ? WHERE id = ?",
                    (99999, row_id),
                    f"{label} nelze přiřadit k neexistujícímu období DPN.",
                )
                self._reject(
                    connection,
                    f"UPDATE {table} SET period_id = ? WHERE id = ?",
                    (foreign_period, row_id),
                    f"{label} nelze přiřadit k období DPN jiného úrazu.",
                )
                self._reject(
                    connection,
                    f"UPDATE {table} SET accident_id = ? WHERE id = ?",
                    (second_id, row_id),
                    f"{label} nelze přiřadit k období DPN jiného úrazu.",
                )
            connection.execute(
                "UPDATE accident_dpn_record_updates SET period_id = NULL WHERE id = ?",
                (update_id,),
            )
            connection.execute(
                "UPDATE accident_dpn_record_updates SET accident_id = ?, period_id = ? "
                "WHERE id = ?",
                (second_id, foreign_period, primary_id),
            )
            connection.commit()
            self._reject(
                connection,
                "UPDATE accident_dpn_periods SET accident_id = ? WHERE id = ?",
                (second_id, own_period),
                "Období DPN nelze přesunout k jinému úrazu, "
                "dokud k němu patří aktualizace nebo péče.",
            )
            connection.execute(
                "DELETE FROM accident_dpn_care_returns WHERE period_id = ?",
                (own_period,),
            )
            connection.execute(
                "UPDATE accident_dpn_periods SET accident_id = ? WHERE id = ?",
                (third_id, own_period),
            )
            connection.commit()
            moved = connection.execute(
                "SELECT accident_id FROM accident_dpn_periods WHERE id = ?",
                (own_period,),
            ).fetchone()[0]
            rebound = connection.execute(
                "SELECT accident_id, period_id FROM accident_dpn_record_updates "
                "WHERE id = ?",
                (primary_id,),
            ).fetchone()
            cleared = connection.execute(
                "SELECT accident_id, period_id FROM accident_dpn_record_updates "
                "WHERE id = ?",
                (update_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(moved, third_id)
        self.assertEqual(rebound, (second_id, foreign_period))
        self.assertEqual(cleared, (first_id, None))

    def test_castecne_jedinecne_indexy_zustavaji_funkcni(self) -> None:
        accident_id = self._insert_legacy_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            first_period = self._insert_period(connection, accident_id, 1)
            second_period = self._insert_period(connection, accident_id, 2)
            for table in (
                "accident_dpn_record_updates",
                "accident_dpn_care_returns",
            ):
                self._insert_row(
                    connection,
                    f"INSERT INTO {table}(accident_id, period_id, poradi) "
                    "VALUES (?, NULL, 1)",
                    (accident_id,),
                )
                self._reject_unique(
                    connection,
                    f"INSERT INTO {table}(accident_id, period_id, poradi) "
                    "VALUES (?, NULL, 1)",
                    (accident_id,),
                )
                self._insert_row(
                    connection,
                    f"INSERT INTO {table}(accident_id, period_id, poradi) "
                    "VALUES (?, NULL, 2)",
                    (accident_id,),
                )
                self._insert_row(
                    connection,
                    f"INSERT INTO {table}(accident_id, period_id, poradi) "
                    "VALUES (?, ?, 1)",
                    (accident_id, first_period),
                )
                self._reject_unique(
                    connection,
                    f"INSERT INTO {table}(accident_id, period_id, poradi) "
                    "VALUES (?, ?, 1)",
                    (accident_id, first_period),
                )
                self._insert_row(
                    connection,
                    f"INSERT INTO {table}(accident_id, period_id, poradi) "
                    "VALUES (?, ?, 1)",
                    (accident_id, second_period),
                )
            connection.commit()
            primary_count = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_record_updates WHERE period_id IS NULL"
            ).fetchone()[0]
            period_count = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_care_returns WHERE period_id IS NOT NULL"
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(primary_count, 2)
        self.assertEqual(period_count, 2)

    def test_stav_hospitalizace_prijima_jen_tri_hodnoty(self) -> None:
        accident_id = self._insert_legacy_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            for value in (STAV_HOSPITALIZACE_NE, STAV_HOSPITALIZACE_ANO):
                connection.execute(
                    "UPDATE accidents SET stav_hospitalizace = ? WHERE id = ?",
                    (value, accident_id),
                )
            connection.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE accidents SET stav_hospitalizace = ? WHERE id = ?",
                    ("možná", accident_id),
                )
            stored = connection.execute(
                "SELECT stav_hospitalizace FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(stored, STAV_HOSPITALIZACE_ANO)

    def test_zaloha_a_obnova_vrati_nova_obdobi(self) -> None:
        accident_id = self._insert_legacy_accident()
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_hospitalizations(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2024-05-02', '2024-05-06')",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()
        self.session.dispose_database_engine()

        package = self.home / "epizody.mbbackup"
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
            count = snapshot.execute(
                "SELECT COUNT(*) FROM accident_hospitalizations"
            ).fetchone()[0]
        finally:
            snapshot.close()
        self.assertEqual(count, 1)
        self.assertTrue(
            _has_historical_user_data(self.database, self.storage.attachments_dir)
        )

        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute("DELETE FROM accident_hospitalizations")
            connection.execute(
                "UPDATE accidents SET dpn_do = '2024-05-20' WHERE id = ?",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()

        restore_instance_backup(
            package,
            workspace_root=self.storage.base,
            settings_path=self.settings,
        )
        connection = sqlite3.connect(str(self.database))
        try:
            restored_end = connection.execute(
                "SELECT dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
            restored_count = connection.execute(
                "SELECT COUNT(*) FROM accident_hospitalizations"
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(restored_end, "2024-05-08")
        self.assertEqual(restored_count, 1)

    def test_prazdne_nove_tabulky_nejsou_historicka_data(self) -> None:
        self.assertFalse(
            _has_historical_user_data(self.database, self.storage.attachments_dir)
        )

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

    def _insert_period(
        self,
        connection: sqlite3.Connection,
        accident_id: int,
        poradi: int = 1,
    ) -> int:
        return self._insert_row(
            connection,
            "INSERT INTO accident_dpn_periods(accident_id, poradi, zahajeni, ukonceni) "
            "VALUES (?, ?, '2024-06-01', '2024-06-04')",
            (accident_id, poradi),
        )

    def _insert_row(
        self,
        connection: sqlite3.Connection,
        sql: str,
        params: tuple,
    ) -> int:
        connection.execute(sql, params)
        return int(connection.execute("SELECT last_insert_rowid()").fetchone()[0])

    def _insert_legacy_accident(self, number: str = "3/2024") -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        evidence = json.dumps(
            {"dpn_care_return": {"exam_result": "beze změny"}},
            ensure_ascii=False,
        )
        with self.session.get_session() as session:
            accident = Accident(
                number=number,
                year=2024,
                jmeno_prijmeni="Eva Malá",
                dpn_od=date(2024, 5, 2),
                dpn_do=date(2024, 5, 8),
                popis_urazoveho_deje="Původní popis",
            )
            session.add(accident)
            session.flush()
            session.add(
                AccidentInvestigation(
                    accident_id=accident.id,
                    zajisteni_dukazu_json=evidence,
                )
            )
            session.commit()
            return int(accident.id)

    def _strip_episode_schema(self) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            for name in _TRIGGERS:
                connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            for name in (
                "accident_dpn_record_updates",
                "accident_dpn_care_returns",
                "accident_dpn_periods",
                "accident_hospitalizations",
            ):
                connection.execute(f'DROP TABLE IF EXISTS "{name}"')
            connection.execute("ALTER TABLE accidents DROP COLUMN stav_hospitalizace")
            connection.commit()
        finally:
            connection.close()
