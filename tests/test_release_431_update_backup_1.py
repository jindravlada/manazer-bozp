"""Úplná záloha před jednorázovými kroky 4.3.1.

Test pracuje jen v dočasném domovském adresáři. Provozní databázi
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
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from core.backup.package_create import InstanceBackupError
from core.backup.package_integrity import (
    INTEGRITY_INVALID,
    BackupIntegrityIssue,
    BackupIntegrityReport,
    inspect_backup_integrity,
)
from core.backup.package_restore import restore_instance_backup
from core.database.release_4_3_1_update_backup import (
    RELEASE_431_UPDATE_BACKUP_PREFIX,
    RELEASE_431_UPDATE_BACKUP_STATE_KEY,
    Release431UpdateBackupError,
)
from core.database.upgrade_guard import (
    RELEASE_420_TRANSITION_ID,
    RELEASE_421_TRANSITION_ID,
    RELEASE_430_TRANSITION_ID,
    needs_release_430_schema,
    prepare_database_for_startup,
)

EASTER_START = date(2026, 3, 17)
OLD_RECORD_DUE = date(2026, 4, 7)
NEW_RECORD_DUE = date(2026, 4, 9)
NOTICE_DUE = date(2026, 3, 18)
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
ATTACHMENT_NAME = "overeni-431.txt"
ATTACHMENT_TEXT = "historicka priloha 4.3.0\n"
EMPLOYER_NAME = "Historický zaměstnavatel 4.3.0"
_SETTLEMENT_COLUMNS = (
    "task_due_date",
    "task_responsible_person",
    "task_completed_date",
    "task_completion_captured",
    "task_assignment_captured",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Release431UpdateBackupTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="release-431-update-backup-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        self.session = session_module
        self.storage = storage_module.storage_service
        self.workspace = self.storage.base
        self.database = self.storage.database_path
        session_module.reconfigure_database_engine(force=True)
        from core.database.database_initializer import (
            REPORTING_CZECH_WORKDAY_MIGRATION as workday_flag,
            VERIFY_KIND_SHORT_DPN_MIGRATION as verify_flag,
            initialize_database,
        )

        global REPORTING_CZECH_WORKDAY_MIGRATION, VERIFY_KIND_SHORT_DPN_MIGRATION
        REPORTING_CZECH_WORKDAY_MIGRATION = workday_flag
        VERIFY_KIND_SHORT_DPN_MIGRATION = verify_flag
        initialize_database()
        session_module.dispose_database_engine()

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _open_engine(self) -> None:
        self.session.reconfigure_database_engine(force=True)
        self._publish_session()

    def _publish_session(self) -> None:
        import sys

        from sqlalchemy.orm import sessionmaker as sessionmaker_cls

        current = self.session.SessionLocal
        for module in list(sys.modules.values()):
            if module is None or module is self.session:
                continue
            bound = getattr(module, "SessionLocal", None)
            if isinstance(bound, sessionmaker_cls) and bound is not current:
                module.SessionLocal = current

    def _flags(self) -> set[str]:
        connection = sqlite3.connect(f"file:{self.database.resolve()}?mode=ro", uri=True)
        try:
            table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                ("data_migration_flags",),
            ).fetchone()
            if table is None:
                return set()
            return {
                str(row[0])
                for row in connection.execute("SELECT name FROM data_migration_flags")
            }
        finally:
            connection.close()

    def _clear_release_flags(self) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "DELETE FROM data_migration_flags WHERE name IN (?, ?)",
                (REPORTING_CZECH_WORKDAY_MIGRATION, VERIFY_KIND_SHORT_DPN_MIGRATION),
            )
            connection.commit()
        finally:
            connection.close()

    def _update_backups(self) -> list[Path]:
        return sorted(
            (self.workspace / "zalohy").glob(
                f"{RELEASE_431_UPDATE_BACKUP_PREFIX}-*.mbbackup"
            )
        )

    def _schema_backups(self, transition_id: str) -> list[Path]:
        return sorted(
            (self.workspace / "zalohy").glob(f"pre-migration-{transition_id}-*.mbbackup")
        )

    def _plant_older_backup(self) -> Path:
        path = self.workspace / "zalohy" / "rucni-starsi-zaloha.mbbackup"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"puvodni-rucni-zaloha")
        return path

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

    def _write_attachment(self) -> None:
        path = self.workspace / "prilohy" / ATTACHMENT_NAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(ATTACHMENT_TEXT, encoding="utf-8")

    def _seed_employer(self) -> None:
        self._insert("employers", {"name": EMPLOYER_NAME, "active": 1})

    def _run_updates(self) -> None:
        self._open_engine()
        from core.database.database_initializer import run_kniha_urazu_release_4_3_1_updates

        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ):
            run_kniha_urazu_release_4_3_1_updates()

    def _seed_historical_case(self) -> None:
        self._open_engine()
        from core.shared.constants import ENTITY_ACCIDENT
        from moduly.kniha_urazu.sluzby.accident_reporting_obligations import SECTION_OHLASENI
        from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
            ZAZNAM_TASK_TITLE_PREFIX,
            accident_reporting_task_service,
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service
        from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
        from moduly.ukoly.sluzby.task_service import task_service

        self._seed_employer()
        self._write_attachment()
        data = {
            "jmeno_prijmeni": "Eva Malá",
            "pohlavi": "Žena",
            "datum_narozeni": date(1992, 5, 5),
            "druh_urazu": KIND_OVER_3,
            "accident_date": EASTER_START,
            "accident_time": "10:00",
            "popis_urazoveho_deje": "Pád",
            "dpn_od": EASTER_START,
            "dpn_do": date(2026, 3, 27),
            "vrchni_dozor": "OIP",
        }
        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ):
            accident = accident_service.create_accident(**data)
            raw = investigation_service.get_or_create(accident.id).zajisteni_dukazu_json or ""
            saved = json.loads(raw) if str(raw).strip() else {}
            saved["admin_ohlaseni"] = [
                {
                    "key": "oo_ohlaseni",
                    "section": SECTION_OHLASENI,
                    "datum": "2026-03-18",
                    "lhuta": NOTICE_DUE.isoformat(),
                }
            ]
            investigation_service.save_zajisteni_dukazu(
                accident.id,
                json.dumps(saved, ensure_ascii=False),
            )
            accident_reporting_task_service.sync_for_accident(accident, saved_data=saved)
        record = [
            task
            for task in task_service.list_by_source(ENTITY_ACCIDENT, accident.id)
            if (task.title or "").startswith(ZAZNAM_TASK_TITLE_PREFIX)
        ][0]
        stored = task_service.repository.get_by_id(record.id)
        stored.due_date = OLD_RECORD_DUE
        stored.note = "nechat u úkolu"
        task_service.repository.update(stored)
        self.session.dispose_database_engine()
        self._clear_release_flags()

    def _record_due(self) -> str:
        connection = sqlite3.connect(f"file:{self.database.resolve()}?mode=ro", uri=True)
        try:
            row = connection.execute(
                "SELECT due_date FROM tasks WHERE note = ?",
                ("nechat u úkolu",),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return str(row[0])[:10]

    def _archived_database(self, backup: Path) -> Path:
        target = self.home / f"{backup.stem}.db"
        with zipfile.ZipFile(backup) as archive:
            target.write_bytes(archive.read("database/manager_bozp.db"))
            self.assertEqual(
                archive.read(f"workspace/prilohy/{ATTACHMENT_NAME}").decode("utf-8"),
                ATTACHMENT_TEXT,
            )
        return target

    def test_current_schema_backs_up_before_change_and_restores(self) -> None:
        older = self._plant_older_backup()
        self._seed_historical_case()
        self.assertEqual(self._record_due(), OLD_RECORD_DUE.isoformat())
        self.assertNotIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        self.assertFalse(needs_release_430_schema(self.database))

        self._run_updates()

        backups = self._update_backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual(self._schema_backups(RELEASE_430_TRANSITION_ID), [])
        self.assertTrue(inspect_backup_integrity(backups[0]).ok)
        self.assertEqual(older.read_bytes(), b"puvodni-rucni-zaloha")
        archived = self._archived_database(backups[0])
        connection = sqlite3.connect(str(archived))
        try:
            due = connection.execute(
                "SELECT due_date FROM tasks WHERE note = ?",
                ("nechat u úkolu",),
            ).fetchone()
            employer = connection.execute(
                "SELECT name FROM employers WHERE name = ?",
                (EMPLOYER_NAME,),
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(str(due[0])[:10], OLD_RECORD_DUE.isoformat())
        self.assertEqual(employer[0], EMPLOYER_NAME)
        self.assertEqual(self._record_due(), NEW_RECORD_DUE.isoformat())
        self.assertIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        self.assertIn(VERIFY_KIND_SHORT_DPN_MIGRATION, self._flags())
        original_hash = _sha256(backups[0])

        self._run_updates()
        self.assertEqual(self._update_backups(), backups)
        self.assertEqual(_sha256(backups[0]), original_hash)
        self.assertEqual(self._record_due(), NEW_RECORD_DUE.isoformat())

        self.session.dispose_database_engine()
        restore_instance_backup(
            backups[0],
            workspace_root=self.workspace,
            settings_path=self.home / "ui-settings.json",
        )
        self.assertEqual((self.workspace / "prilohy" / ATTACHMENT_NAME).read_text(encoding="utf-8"), ATTACHMENT_TEXT)
        self.assertEqual(self._record_due(), OLD_RECORD_DUE.isoformat())
        self.assertEqual(_sha256(self._update_backups()[0]), original_hash)
        connection = sqlite3.connect(f"file:{self.database.resolve()}?mode=ro", uri=True)
        try:
            name = connection.execute(
                "SELECT name FROM employers WHERE name = ?",
                (EMPLOYER_NAME,),
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(name[0], EMPLOYER_NAME)
        self.assertNotIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())

        self._run_updates()
        self.assertEqual(len(self._update_backups()), 1)
        self.assertEqual(_sha256(self._update_backups()[0]), original_hash)
        self.assertEqual(self._record_due(), NEW_RECORD_DUE.isoformat())

    def test_interruption_resumes_without_another_backup(self) -> None:
        self._seed_historical_case()
        self._open_engine()
        from core.database.database_initializer import run_kniha_urazu_release_4_3_1_updates

        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ), patch(
            "core.database.database_initializer._run_verify_kind_short_dpn_completion_once",
            side_effect=RuntimeError("přerušeno"),
        ):
            with self.assertRaises(RuntimeError):
                run_kniha_urazu_release_4_3_1_updates()

        backups = self._update_backups()
        self.assertEqual(len(backups), 1)
        digest = _sha256(backups[0])
        self.assertIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        self.assertNotIn(VERIFY_KIND_SHORT_DPN_MIGRATION, self._flags())
        self.assertEqual(self._record_due(), NEW_RECORD_DUE.isoformat())

        self._run_updates()
        self.assertEqual(self._update_backups(), backups)
        self.assertEqual(_sha256(backups[0]), digest)
        self.assertIn(VERIFY_KIND_SHORT_DPN_MIGRATION, self._flags())
        self.assertEqual(self._record_due(), NEW_RECORD_DUE.isoformat())

    def test_creation_failure_blocks_steps_and_keeps_older_backup(self) -> None:
        older = self._plant_older_backup()
        self._seed_historical_case()
        with patch(
            "core.backup.safety_backup.create_instance_backup",
            side_effect=InstanceBackupError("disk plný"),
        ):
            with self.assertRaises(Release431UpdateBackupError) as caught:
                self._run_updates()
        self.assertIn("nepodařilo vytvořit úplnou zálohu", str(caught.exception))
        self.assertIn("neproběhly", str(caught.exception))
        self.assertEqual(self._update_backups(), [])
        self.assertEqual(older.read_bytes(), b"puvodni-rucni-zaloha")
        self.assertNotIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        self.assertNotIn(VERIFY_KIND_SHORT_DPN_MIGRATION, self._flags())
        self.assertEqual(self._record_due(), OLD_RECORD_DUE.isoformat())

    def test_integrity_failure_blocks_steps_and_removes_only_new_file(self) -> None:
        older = self._plant_older_backup()
        self._seed_historical_case()
        report = BackupIntegrityReport(
            status=INTEGRITY_INVALID,
            issues=[BackupIntegrityIssue("checksum", "kontrolní součet nesedí")],
        )

        def fake_create(target, **_kwargs):
            Path(target).write_bytes(b"neoverena")
            return type("Result", (), {"path": Path(target), "coverage_verdict": "COMPLETE"})()

        with patch("core.backup.safety_backup.create_instance_backup", side_effect=fake_create), patch(
            "core.backup.safety_backup.inspect_backup_integrity",
            return_value=report,
        ):
            with self.assertRaises(Release431UpdateBackupError) as caught:
                self._run_updates()
        self.assertIn("nepodařilo ověřit úplnou zálohu", str(caught.exception))
        self.assertEqual(self._update_backups(), [])
        self.assertEqual(older.read_bytes(), b"puvodni-rucni-zaloha")
        self.assertNotIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        self.assertEqual(self._record_due(), OLD_RECORD_DUE.isoformat())

    def test_recorded_backup_that_fails_verification_is_kept(self) -> None:
        self._seed_employer()
        self._run_updates()
        backup = self._update_backups()[0]
        digest_before = _sha256(backup)
        self.assertTrue(inspect_backup_integrity(backup).ok)
        self._clear_release_flags()
        backup.write_bytes(b"poskozena-zaloha")

        with self.assertRaises(Release431UpdateBackupError) as caught:
            self._run_updates()

        self.assertIn("nepodařilo znovu ověřit", str(caught.exception))
        self.assertEqual(backup.read_bytes(), b"poskozena-zaloha")
        self.assertNotEqual(_sha256(backup), digest_before)
        self.assertEqual(self._update_backups(), [backup])
        self.assertNotIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        self.assertNotIn(VERIFY_KIND_SHORT_DPN_MIGRATION, self._flags())
        state_path = self.workspace / "konfigurace" / "migration_state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(state[RELEASE_431_UPDATE_BACKUP_STATE_KEY], str(backup.resolve()))

    def test_unrecorded_backup_is_reused_after_interrupted_record(self) -> None:
        self._seed_employer()
        with patch(
            "core.database.release_4_3_1_update_backup.write_migration_state",
            side_effect=OSError("disk plný"),
        ):
            with self.assertRaises(Release431UpdateBackupError) as caught:
                self._run_updates()
        self.assertIn("nepodařilo se uložit její záznam", str(caught.exception))
        backups = self._update_backups()
        self.assertEqual(len(backups), 1)
        digest = _sha256(backups[0])
        self.assertNotIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())

        self._run_updates()
        self.assertEqual(self._update_backups(), backups)
        self.assertEqual(_sha256(backups[0]), digest)
        self.assertIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        self.assertIn(VERIFY_KIND_SHORT_DPN_MIGRATION, self._flags())

    def test_empty_database_does_not_create_update_backup(self) -> None:
        self.assertEqual(self._update_backups(), [])
        self._run_updates()
        self._run_updates()
        self.assertEqual(self._update_backups(), [])
        self.assertEqual(self._schema_backups(RELEASE_430_TRANSITION_ID), [])
        self.assertIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        self.assertIn(VERIFY_KIND_SHORT_DPN_MIGRATION, self._flags())
        connection = sqlite3.connect(f"file:{self.database.resolve()}?mode=ro", uri=True)
        try:
            employers = connection.execute("SELECT COUNT(*) FROM employers").fetchone()[0]
            accidents = connection.execute("SELECT COUNT(*) FROM accidents").fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(employers, 0)
        self.assertEqual(accidents, 0)

    def test_schema_migration_keeps_its_backup_and_adds_update_backup(self) -> None:
        older = self._plant_older_backup()
        self._write_attachment()
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute("DROP TABLE IF EXISTS bozp_inspection_methodology_snapshots")
            connection.execute("DROP TABLE IF EXISTS bozp_inspection_scope_selections")
            connection.execute("ALTER TABLE ozo_contracts DROP COLUMN termination_reason")
            connection.execute("ALTER TABLE ozo_contracts DROP COLUMN terminated_on")
            for name in _SETTLEMENT_COLUMNS:
                connection.execute(
                    f"ALTER TABLE finding_settlement_overview_items DROP COLUMN {name}"
                )
            connection.commit()
        finally:
            connection.close()
        self._insert(
            "bozp_inspections",
            {
                "number": "P-1",
                "title": "Jarní prověrka",
                "status": "Dokončeno",
                "inspection_type": "Řádná",
                "started_at": "2026-03-01",
                "finished_at": "2026-03-02",
                "silne_stranky": "Původní silné stránky",
            },
        )
        self.assertTrue(needs_release_430_schema(self.database))

        self._open_engine()
        prepare_database_for_startup(
            workspace_root=self.workspace,
            database_path=self.database,
        )

        schema_backups = self._schema_backups(RELEASE_430_TRANSITION_ID)
        update_backups = self._update_backups()
        self.assertEqual(len(schema_backups), 1)
        self.assertEqual(len(update_backups), 1)
        self.assertEqual(self._schema_backups(RELEASE_421_TRANSITION_ID), [])
        self.assertEqual(self._schema_backups(RELEASE_420_TRANSITION_ID), [])
        self.assertTrue(inspect_backup_integrity(schema_backups[0]).ok)
        self.assertTrue(inspect_backup_integrity(update_backups[0]).ok)
        self.assertEqual(older.read_bytes(), b"puvodni-rucni-zaloha")
        schema_db = self.home / "schema.db"
        update_db = self.home / "update.db"
        with zipfile.ZipFile(schema_backups[0]) as archive:
            schema_db.write_bytes(archive.read("database/manager_bozp.db"))
            self.assertEqual(
                archive.read(f"workspace/prilohy/{ATTACHMENT_NAME}").decode("utf-8"),
                ATTACHMENT_TEXT,
            )
        with zipfile.ZipFile(update_backups[0]) as archive:
            update_db.write_bytes(archive.read("database/manager_bozp.db"))
            self.assertEqual(
                archive.read(f"workspace/prilohy/{ATTACHMENT_NAME}").decode("utf-8"),
                ATTACHMENT_TEXT,
            )
        self.assertTrue(needs_release_430_schema(schema_db))
        self.assertFalse(needs_release_430_schema(update_db))
        for path in (schema_db, update_db):
            check = sqlite3.connect(str(path))
            try:
                title = check.execute(
                    "SELECT title, silne_stranky FROM bozp_inspections WHERE number = 'P-1'"
                ).fetchone()
            finally:
                check.close()
            self.assertEqual(title, ("Jarní prověrka", "Původní silné stránky"))
        self.assertFalse(needs_release_430_schema(self.database))
        live = sqlite3.connect(f"file:{self.database.resolve()}?mode=ro", uri=True)
        try:
            snapshots = live.execute(
                "SELECT COUNT(*) FROM bozp_inspection_methodology_snapshots"
            ).fetchone()[0]
        finally:
            live.close()
        self.assertEqual(snapshots, 1)
        self.assertIn(REPORTING_CZECH_WORKDAY_MIGRATION, self._flags())
        schema_hash = _sha256(schema_backups[0])
        update_hash = _sha256(update_backups[0])

        self._open_engine()
        prepare_database_for_startup(
            workspace_root=self.workspace,
            database_path=self.database,
        )
        self.assertEqual(self._schema_backups(RELEASE_430_TRANSITION_ID), schema_backups)
        self.assertEqual(self._update_backups(), update_backups)
        self.assertEqual(_sha256(schema_backups[0]), schema_hash)
        self.assertEqual(_sha256(update_backups[0]), update_hash)
        self.assertEqual(older.read_bytes(), b"puvodni-rucni-zaloha")


if __name__ == "__main__":
    unittest.main()
