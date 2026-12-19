"""Předmigrační záloha veřejné 4.3.1 → připravovaná 4.4.0.

Test pracuje jen v dočasném domovském adresáři. Schéma výchozí databáze
pochází z izolovaného spuštění veřejné verze 4.3.1. Provozní databázi
ani uživatelské přílohy neotevírá.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from core.backup import inspect_backup_integrity
from core.backup.package_restore import restore_instance_backup
from core.database.upgrade_guard import (
    MigrationGuardError,
    PreMigrationBackupError,
    RELEASE_420_TRANSITION_ID,
    RELEASE_421_TRANSITION_ID,
    RELEASE_430_TRANSITION_ID,
    RELEASE_440_TRANSITION_ID,
    is_migration_in_progress,
    is_transition_complete,
    needs_release_440_schema,
    prepare_database_for_startup,
    write_migration_state,
)

_SCHEMA_DUMP = Path(__file__).resolve().parent / "data" / "schema_verejna_4_3_1.sql"
ATTACHMENT_NAME = "overeni-431.txt"
ATTACHMENT_TEXT = "historicka priloha 4.3.1\n"
EMPLOYER_NAME = "Historický zaměstnavatel 4.3.1"
WORKER_LAST_NAME = "Malá"
ACCIDENT_NAME = "Eva Malá"
TASK_TITLE = "Původní úkol 4.3.1"
SETTINGS_THEME = "původní-téma-431"
OLDER_SCHEMA_BACKUP = "starsi-predmigracni-430.mbbackup"
OLDER_UPDATE_BACKUP = "pred-aktualizaci-4.3.1-starsi.mbbackup"
_WORKDAY_FLAG = "accident_reporting_czech_workdays_4_3_1"
_VERIFY_FLAG = "verify_kind_short_dpn_completion_4_3_1"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tables(path: Path) -> set[str]:
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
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
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


class Release440BackupTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="release-440-backup-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        self.session = session_module
        self.workspace = storage_module.storage_service.base
        self.database = storage_module.storage_service.database_path
        self.settings_path = self.home / "settings.json"
        session_module.reconfigure_database_engine(force=True)

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _prepare(self):
        self.session.reconfigure_database_engine(force=True)
        return prepare_database_for_startup(
            workspace_root=self.workspace,
            database_path=self.database,
            settings_path=self.settings_path,
        )

    def _backups(self, transition_id: str) -> list[Path]:
        return sorted(
            (self.workspace / "zalohy").glob(f"pre-migration-{transition_id}-*.mbbackup")
        )

    def _snapshot(self, backup: Path) -> Path:
        target = self.home / f"snapshot-{backup.stem}.db"
        with zipfile.ZipFile(backup) as archive:
            target.write_bytes(archive.read("database/manager_bozp.db"))
        return target

    def _insert(self, table: str, overrides: dict) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            info = connection.execute(f"PRAGMA table_info({table})").fetchall()
            names: list[str] = []
            params: list[object] = []
            for _cid, name, coltype, notnull, _default, pk in info:
                if pk:
                    continue
                names.append(name)
                if name in overrides:
                    params.append(overrides[name])
                    continue
                if name in {"created_at", "updated_at"}:
                    params.append("2026-03-01 08:00:00")
                    continue
                kind = str(coltype or "").upper()
                if "INT" in kind or "BOOL" in kind:
                    params.append(0)
                elif notnull:
                    params.append("")
                else:
                    params.append(None)
            cursor = connection.execute(
                f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})",
                params,
            )
            connection.commit()
            return int(cursor.lastrowid)
        finally:
            connection.close()

    def _load_public_431_schema(self) -> None:
        self.session.dispose_database_engine()
        if self.database.exists():
            self.database.unlink()
        connection = sqlite3.connect(str(self.database))
        try:
            connection.executescript(_SCHEMA_DUMP.read_text(encoding="utf-8"))
        finally:
            connection.close()

    def _plant_older_backups(self) -> dict[Path, bytes]:
        zalohy = self.workspace / "zalohy"
        zalohy.mkdir(parents=True, exist_ok=True)
        planted = {
            zalohy / OLDER_SCHEMA_BACKUP: b"puvodni-predmigracni-zaloha-430",
            zalohy / OLDER_UPDATE_BACKUP: b"puvodni-zaloha-aktualizace-431",
        }
        for path, payload in planted.items():
            path.write_bytes(payload)
        return planted

    def _seed_431_database(self) -> dict[Path, bytes]:
        self._load_public_431_schema()
        planted = self._plant_older_backups()
        self.settings_path.write_text(
            json.dumps({"theme": SETTINGS_THEME, "language": "cs"}, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
        attachment = self.workspace / "prilohy" / ATTACHMENT_NAME
        attachment.parent.mkdir(parents=True, exist_ok=True)
        attachment.write_text(ATTACHMENT_TEXT, encoding="utf-8")
        self._insert(
            "employers",
            {
                "name": EMPLOYER_NAME,
                "ico": "12345678",
                "active": 1,
            },
        )
        self.worker_id = self._insert(
            "thp_workers",
            {
                "first_name": "Eva",
                "last_name": WORKER_LAST_NAME,
                "active": 1,
                "is_thp": 1,
            },
        )
        self.accident_id = self._insert(
            "accidents",
            {
                "number": "1/2026",
                "year": 2026,
                "jmeno_prijmeni": ACCIDENT_NAME,
                "employee_first_name": "Eva",
                "employee_last_name": WORKER_LAST_NAME,
                "accident_date": "2026-03-17",
                "druh_urazu": "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny",
                "popis_urazoveho_deje": "Pád ze žebříku",
                "dpn_od": "2026-03-17",
                "dpn_do": "2026-03-27",
            },
        )
        self._insert(
            "attachments",
            {
                "entity_type": "accident",
                "entity_id": self.accident_id,
                "original_path": ATTACHMENT_NAME,
                "stored_path": ATTACHMENT_NAME,
                "filename": ATTACHMENT_NAME,
            },
        )
        self.task_id = self._insert(
            "tasks",
            {
                "title": TASK_TITLE,
                "status": "Aktivní",
                "priority": "Normální",
                "completed": 0,
                "canceled": 0,
            },
        )
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT OR IGNORE INTO data_migration_flags (name, applied_at) VALUES (?, ?)",
                (_WORKDAY_FLAG, "2026-12-15 08:00:00"),
            )
            connection.execute(
                "INSERT OR IGNORE INTO data_migration_flags (name, applied_at) VALUES (?, ?)",
                (_VERIFY_FLAG, "2026-12-15 08:00:00"),
            )
            connection.commit()
        finally:
            connection.close()
        return planted

    def _accident_name(self, path: Path | None = None) -> str:
        connection = sqlite3.connect(str(path or self.database))
        try:
            row = connection.execute(
                "SELECT jmeno_prijmeni, popis_urazoveho_deje FROM accidents WHERE id = ?",
                (self.accident_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return row

    def _accident_shift_duration(self, path: Path | None = None):
        connection = sqlite3.connect(str(path or self.database))
        try:
            row = connection.execute(
                "SELECT doba_od_zacatku_smeny FROM accidents WHERE id = ?",
                (self.accident_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return row[0]

    def _worker_name(self) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT first_name, last_name FROM thp_workers WHERE id = ?",
                (self.worker_id,),
            ).fetchone()
        finally:
            connection.close()

    def _task_title(self) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT title FROM tasks WHERE id = ?",
                (self.task_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return str(row[0])

    def _employer_name(self) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT name FROM employers WHERE name = ?",
                (EMPLOYER_NAME,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return str(row[0])

    def test_public_431_is_backed_up_before_schema_change(self) -> None:
        planted = self._seed_431_database()
        self.assertTrue(needs_release_440_schema(self.database))
        self.assertNotIn("accident_dpn_periods", _tables(self.database))
        self.assertNotIn("pohlavi", _columns(self.database, "thp_workers"))
        original_db = _sha256(self.database)

        self._prepare()

        backups = self._backups(RELEASE_440_TRANSITION_ID)
        self.assertEqual(len(backups), 1)
        self.assertEqual(self._backups(RELEASE_430_TRANSITION_ID), [])
        self.assertEqual(self._backups(RELEASE_421_TRANSITION_ID), [])
        self.assertEqual(self._backups(RELEASE_420_TRANSITION_ID), [])
        self.assertTrue(inspect_backup_integrity(backups[0]).ok)
        self.assertTrue(is_transition_complete(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertFalse(is_migration_in_progress(self.workspace, RELEASE_440_TRANSITION_ID))

        archived = self._snapshot(backups[0])
        self.assertTrue(needs_release_440_schema(archived))
        self.assertNotIn("accident_dpn_periods", _tables(archived))
        self.assertNotIn("statisticke_profily", _tables(archived))
        self.assertNotIn("person_thp_separation_migration_map", _tables(archived))
        self.assertNotIn("pohlavi", _columns(archived, "thp_workers"))
        self.assertNotIn("doba_od_zacatku_smeny", _columns(archived, "accidents"))
        self.assertEqual(
            self._accident_name(archived),
            (ACCIDENT_NAME, "Pád ze žebříku"),
        )

        self.assertFalse(needs_release_440_schema(self.database))
        self.assertIn("accident_dpn_periods", _tables(self.database))
        self.assertIn("accident_record_versions", _tables(self.database))
        self.assertIn("statisticke_profily", _tables(self.database))
        self.assertIn("nemoci_souvisejici_s_praci", _tables(self.database))
        self.assertIn("pohlavi", _columns(self.database, "thp_workers"))
        self.assertIn("stav_hospitalizace", _columns(self.database, "accidents"))
        self.assertIn("doba_od_zacatku_smeny", _columns(self.database, "accidents"))
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        self.assertIn(
            self._accident_shift_duration(),
            (None, ""),
        )
        self.assertEqual(self._worker_name(), ("Eva", WORKER_LAST_NAME))
        self.assertEqual(self._task_title(), TASK_TITLE)
        self.assertEqual(self._employer_name(), EMPLOYER_NAME)
        self.assertEqual(
            (self.workspace / "prilohy" / ATTACHMENT_NAME).read_text(encoding="utf-8"),
            ATTACHMENT_TEXT,
        )
        self.assertEqual(
            json.loads(self.settings_path.read_text(encoding="utf-8"))["theme"],
            SETTINGS_THEME,
        )
        for path, payload in planted.items():
            self.assertEqual(path.read_bytes(), payload)
        self.assertNotEqual(_sha256(self.database), original_db)

        self._prepare()
        self.assertEqual(self._backups(RELEASE_440_TRANSITION_ID), backups)
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        for path, payload in planted.items():
            self.assertEqual(path.read_bytes(), payload)

        self.session.dispose_database_engine()
        restore_instance_backup(
            backups[0],
            workspace_root=self.workspace,
            settings_path=self.settings_path,
        )
        self.assertTrue(needs_release_440_schema(self.database))
        self.assertNotIn("accident_dpn_periods", _tables(self.database))
        self.assertNotIn("person_thp_separation_migration_map", _tables(self.database))
        self.assertNotIn("pohlavi", _columns(self.database, "thp_workers"))
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        self.assertEqual(self._worker_name(), ("Eva", WORKER_LAST_NAME))
        self.assertEqual(self._task_title(), TASK_TITLE)
        self.assertEqual(
            (self.workspace / "prilohy" / ATTACHMENT_NAME).read_text(encoding="utf-8"),
            ATTACHMENT_TEXT,
        )
        self.assertEqual(
            json.loads(self.settings_path.read_text(encoding="utf-8"))["theme"],
            SETTINGS_THEME,
        )
        for path, payload in planted.items():
            self.assertEqual(path.read_bytes(), payload)

    def test_failed_backup_does_not_change_schema_or_data(self) -> None:
        planted = self._seed_431_database()
        original_db = _sha256(self.database)
        with patch(
            "core.database.upgrade_guard.create_verified_pre_migration_backup",
            side_effect=PreMigrationBackupError("disk je plný"),
        ):
            with self.assertRaises(PreMigrationBackupError):
                self._prepare()
        self.assertTrue(needs_release_440_schema(self.database))
        self.assertNotIn("accident_dpn_periods", _tables(self.database))
        self.assertNotIn("pohlavi", _columns(self.database, "thp_workers"))
        self.assertEqual(_sha256(self.database), original_db)
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        self.assertEqual(
            (self.workspace / "prilohy" / ATTACHMENT_NAME).read_text(encoding="utf-8"),
            ATTACHMENT_TEXT,
        )
        self.assertEqual(
            json.loads(self.settings_path.read_text(encoding="utf-8"))["theme"],
            SETTINGS_THEME,
        )
        for path, payload in planted.items():
            self.assertEqual(path.read_bytes(), payload)
        self.assertFalse(is_migration_in_progress(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertFalse(is_transition_complete(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertEqual(self._backups(RELEASE_440_TRANSITION_ID), [])

    def test_interrupted_transition_does_not_continue_or_add_backup(self) -> None:
        planted = self._seed_431_database()
        backup = self.workspace / "zalohy" / (
            f"pre-migration-{RELEASE_440_TRANSITION_ID}-preruseno.mbbackup"
        )
        backup.write_bytes(b"puvodni-zaloha-440")
        write_migration_state(
            self.workspace,
            {
                "in_progress": {
                    "transition_id": RELEASE_440_TRANSITION_ID,
                    "started_at": "2026-12-19T10:00:00",
                    "pre_migration_backup": str(backup),
                },
                "completed_transitions": [],
            },
        )
        original_db = _sha256(self.database)
        with self.assertRaises(MigrationGuardError):
            self._prepare()
        self.assertTrue(needs_release_440_schema(self.database))
        self.assertNotIn("accident_dpn_periods", _tables(self.database))
        self.assertEqual(_sha256(self.database), original_db)
        self.assertEqual(self._backups(RELEASE_440_TRANSITION_ID), [backup])
        self.assertEqual(backup.read_bytes(), b"puvodni-zaloha-440")
        self.assertTrue(is_migration_in_progress(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        for path, payload in planted.items():
            self.assertEqual(path.read_bytes(), payload)

    def test_interruption_after_backup_does_not_continue_or_add_backup(self) -> None:
        planted = self._seed_431_database()
        with patch(
            "moduly.nastaveni.sluzby.person_thp_separation_migration.prepare_person_thp_separation",
            side_effect=RuntimeError("přerušeno po záloze"),
        ):
            with self.assertRaises(RuntimeError):
                self._prepare()
        backups = self._backups(RELEASE_440_TRANSITION_ID)
        self.assertEqual(len(backups), 1)
        self.assertTrue(inspect_backup_integrity(backups[0]).ok)
        archived = self._snapshot(backups[0])
        self.assertTrue(needs_release_440_schema(archived))
        self.assertNotIn("person_thp_separation_migration_map", _tables(archived))
        self.assertEqual(
            self._accident_name(archived),
            (ACCIDENT_NAME, "Pád ze žebříku"),
        )
        self.assertTrue(is_migration_in_progress(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertFalse(is_transition_complete(self.workspace, RELEASE_440_TRANSITION_ID))
        with self.assertRaises(MigrationGuardError):
            self._prepare()
        self.assertEqual(self._backups(RELEASE_440_TRANSITION_ID), backups)
        self.assertTrue(is_migration_in_progress(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        for path, payload in planted.items():
            self.assertEqual(path.read_bytes(), payload)

        self.session.dispose_database_engine()
        restore_instance_backup(
            backups[0],
            workspace_root=self.workspace,
            settings_path=self.settings_path,
        )
        self.assertTrue(needs_release_440_schema(self.database))
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        self.assertEqual(
            (self.workspace / "prilohy" / ATTACHMENT_NAME).read_text(encoding="utf-8"),
            ATTACHMENT_TEXT,
        )
        self.assertFalse(is_migration_in_progress(self.workspace, RELEASE_440_TRANSITION_ID))

        self._prepare()
        self.assertFalse(needs_release_440_schema(self.database))
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        self.assertTrue(is_transition_complete(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertEqual(len(self._backups(RELEASE_440_TRANSITION_ID)), 2)

    def test_failed_partial_migration_keeps_main_marker_and_backup(self) -> None:
        planted = self._seed_431_database()
        with patch(
            "moduly.audity.sluzby.audit_snapshot_backfill_service.prepare_audit_snapshot_backfill",
            side_effect=RuntimeError("dílčí migrace selhala"),
        ):
            with self.assertRaises(RuntimeError):
                self._prepare()
        backups = self._backups(RELEASE_440_TRANSITION_ID)
        self.assertEqual(len(backups), 1)
        self.assertTrue(inspect_backup_integrity(backups[0]).ok)
        archived = self._snapshot(backups[0])
        self.assertTrue(needs_release_440_schema(archived))
        self.assertEqual(
            self._accident_name(archived),
            (ACCIDENT_NAME, "Pád ze žebříku"),
        )
        self.assertTrue(is_migration_in_progress(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertFalse(is_transition_complete(self.workspace, RELEASE_440_TRANSITION_ID))
        with self.assertRaises(MigrationGuardError):
            self._prepare()
        self.assertEqual(self._backups(RELEASE_440_TRANSITION_ID), backups)
        self.assertTrue(is_migration_in_progress(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertFalse(is_transition_complete(self.workspace, RELEASE_440_TRANSITION_ID))
        self.assertEqual(self._accident_name(), (ACCIDENT_NAME, "Pád ze žebříku"))
        for path, payload in planted.items():
            self.assertEqual(path.read_bytes(), payload)

    def test_clean_install_does_not_create_backup(self) -> None:
        self.session.dispose_database_engine()
        if self.database.exists():
            self.database.unlink()
        self.assertFalse(self.database.exists())
        self.assertFalse(needs_release_440_schema(self.database))

        self._prepare()

        self.assertTrue(self.database.is_file())
        self.assertIn("accident_dpn_periods", _tables(self.database))
        self.assertIn("statisticke_profily", _tables(self.database))
        self.assertFalse(needs_release_440_schema(self.database))
        self.assertEqual(self._backups(RELEASE_440_TRANSITION_ID), [])
        self.assertEqual(self._backups(RELEASE_430_TRANSITION_ID), [])

        self._prepare()
        self.assertEqual(self._backups(RELEASE_440_TRANSITION_ID), [])

    def test_current_schema_does_not_create_backup(self) -> None:
        from core.database.database_initializer import initialize_database

        initialize_database()
        self.session.dispose_database_engine()
        self.assertFalse(needs_release_440_schema(self.database))

        self._prepare()
        self._prepare()

        self.assertEqual(self._backups(RELEASE_440_TRANSITION_ID), [])
        self.assertEqual(self._backups(RELEASE_430_TRANSITION_ID), [])


if __name__ == "__main__":
    unittest.main()
