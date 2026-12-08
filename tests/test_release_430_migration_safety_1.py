"""Předmigrační záloha 4.2.1 → 4.3.0 a opakovatelný převod prověrek.

Test pracuje jen v dočasném domovském adresáři. Provozní databázi
ani uživatelské katalogy v domovském adresáři neotevírá.
"""

from __future__ import annotations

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
from core.database.upgrade_guard import (
    MigrationGuardError,
    PreMigrationBackupError,
    RELEASE_420_TRANSITION_ID,
    RELEASE_421_TRANSITION_ID,
    RELEASE_430_TRANSITION_ID,
    is_migration_in_progress,
    is_transition_complete,
    needs_release_430_schema,
    prepare_database_for_startup,
    write_migration_state,
)

_SETTLEMENT_COLUMNS = (
    "task_due_date",
    "task_responsible_person",
    "task_completed_date",
    "task_completion_captured",
    "task_assignment_captured",
)

_USER_OBLASTI = {
    "verze": 1,
    "oblasti": [
        {
            "id": "bozp",
            "nazev": "Vlastní BOZP",
            "popis": "Uživatelský popis.",
            "poradi": 10,
            "aktivni": True,
            "soubor_znalosti": "bozp_obecne.json",
        }
    ],
}

_USER_KNOWLEDGE = {
    "verze": 1,
    "id": "bozp",
    "nazev": "Vlastní BOZP",
    "popis": "Uživatelský popis oblasti.",
    "sekce": [
        {
            "id": "organizace",
            "nazev": "Vlastní organizace",
            "popis": "Původní popis podoblasti",
            "poradi": 10,
            "aktivni": True,
            "sekce": [],
            "kontrolni_body": [
                {
                    "id": "odpovednosti",
                    "nazev": "Uživatelský název otázky",
                    "popis": "Uživatelská otázka",
                    "poradi": 10,
                    "aktivni": True,
                }
            ],
        }
    ],
}


def _columns(path: Path, table: str) -> set[str]:
    connection = sqlite3.connect(str(path))
    try:
        return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})")}
    finally:
        connection.close()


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


def _dump(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


class Release430BackupTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="release-430-backup-"))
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
        self.catalog_dir = self.workspace / "ciselniky" / "proverky"
        session_module.reconfigure_database_engine(force=True)
        from core.database.database_initializer import initialize_database

        initialize_database()
        self.session.dispose_database_engine()

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _prepare(self):
        self.session.reconfigure_database_engine(force=True)
        return prepare_database_for_startup(
            workspace_root=self.workspace,
            database_path=self.database,
        )

    def _backups(self, transition_id: str) -> list[Path]:
        return sorted((self.workspace / "zalohy").glob(f"pre-migration-{transition_id}-*.mbbackup"))

    def _snapshot(self, backup: Path) -> Path:
        target = self.home / f"snapshot-{backup.stem}.db"
        with zipfile.ZipFile(backup) as archive:
            target.write_bytes(archive.read("database/manager_bozp.db"))
        return target

    def _write_user_catalog(self) -> dict[Path, bytes]:
        self.catalog_dir.mkdir(parents=True, exist_ok=True)
        areas = self.catalog_dir / "oblasti.json"
        knowledge = self.catalog_dir / "bozp_obecne.json"
        areas.write_text(_dump(_USER_OBLASTI), encoding="utf-8")
        knowledge.write_text(_dump(_USER_KNOWLEDGE), encoding="utf-8")
        return {areas: areas.read_bytes(), knowledge: knowledge.read_bytes()}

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
            placeholders = ", ".join("?" for _ in names)
            cursor = connection.execute(
                f"INSERT INTO {table} ({', '.join(names)}) VALUES ({placeholders})",
                params,
            )
            connection.commit()
            return int(cursor.lastrowid)
        finally:
            connection.close()

    def _strip_430_schema(self) -> None:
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

    def _seed_421_database(self) -> tuple[int, int, dict[Path, bytes]]:
        catalogs = self._write_user_catalog()
        self._strip_430_schema()
        contract_id = self._insert(
            "ozo_contracts",
            {
                "employer_name": "Zaměstnavatel Alfa",
                "valid_from": "2026-01-01",
                "indefinite": 1,
                "notify_before_value": 30,
                "notify_before_unit": "days",
                "active": 1,
            },
        )
        finished_id = self._insert(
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
        planned_id = self._insert(
            "bozp_inspections",
            {
                "number": "P-2",
                "title": "Jen plán",
                "status": "Plánováno",
                "inspection_type": "Řádná",
                "started_at": None,
                "finished_at": None,
            },
        )
        self._insert(
            "control_results",
            {
                "entity_type": "proverky",
                "entity_id": finished_id,
                "source_area_id": "bozp",
                "source_area_label": "Vlastní BOZP",
                "source_section_id": "organizace",
                "source_section_label": "Vlastní organizace",
                "source_control_point_id": "odpovednosti",
                "source_control_point_label": "Uživatelský název otázky",
                "result": "vyhovuje",
                "note": "Původní poznámka výsledku",
                "shared_experience": 0,
            },
        )
        self.finished_id = finished_id
        self.planned_id = planned_id
        self.contract_id = contract_id
        return finished_id, planned_id, catalogs

    def _inspection(self, inspection_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT title, status, started_at, finished_at, silne_stranky "
                "FROM bozp_inspections WHERE id = ?",
                (inspection_id,),
            ).fetchone()
        finally:
            connection.close()

    def _result_note(self) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT note, result, source_control_point_label FROM control_results"
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return row

    def _contract(self) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT employer_name, valid_from, indefinite, terminated_on "
                "FROM ozo_contracts"
            ).fetchone()
        finally:
            connection.close()

    def _snapshot_row(self, inspection_id: int) -> tuple | None:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT payload_json, content_hash FROM bozp_inspection_methodology_snapshots "
                "WHERE inspection_id = ?",
                (inspection_id,),
            ).fetchone()
        finally:
            connection.close()

    def test_public_421_is_backed_up_before_inspection_migration(self) -> None:
        _finished_id, _planned_id, catalogs = self._seed_421_database()
        self.assertTrue(needs_release_430_schema(self.database))
        self.assertNotIn("bozp_inspection_methodology_snapshots", _tables(self.database))

        self._prepare()

        backups = self._backups(RELEASE_430_TRANSITION_ID)
        self.assertEqual(len(backups), 1)
        self.assertEqual(self._backups(RELEASE_421_TRANSITION_ID), [])
        self.assertEqual(self._backups(RELEASE_420_TRANSITION_ID), [])
        self.assertTrue(inspect_backup_integrity(backups[0]).ok)
        self.assertTrue(is_transition_complete(self.workspace, RELEASE_430_TRANSITION_ID))
        self.assertFalse(is_migration_in_progress(self.workspace, RELEASE_430_TRANSITION_ID))

        archived = self._snapshot(backups[0])
        self.assertTrue(needs_release_430_schema(archived))
        self.assertNotIn("bozp_inspection_methodology_snapshots", _tables(archived))
        self.assertNotIn("terminated_on", _columns(archived, "ozo_contracts"))
        self.assertNotIn("task_due_date", _columns(archived, "finding_settlement_overview_items"))
        archived_connection = sqlite3.connect(str(archived))
        try:
            archived_row = archived_connection.execute(
                "SELECT title, silne_stranky FROM bozp_inspections WHERE number = 'P-1'"
            ).fetchone()
        finally:
            archived_connection.close()
        self.assertEqual(archived_row, ("Jarní prověrka", "Původní silné stránky"))

        self.assertFalse(needs_release_430_schema(self.database))
        self.assertIn("bozp_inspection_methodology_snapshots", _tables(self.database))
        self.assertIn("bozp_inspection_scope_selections", _tables(self.database))
        self.assertIn("terminated_on", _columns(self.database, "ozo_contracts"))
        self.assertIn("task_completed_date", _columns(self.database, "finding_settlement_overview_items"))
        self.assertEqual(
            self._inspection(self.finished_id),
            ("Jarní prověrka", "Dokončeno", "2026-03-01", "2026-03-02", "Původní silné stránky"),
        )
        self.assertEqual(
            self._inspection(self.planned_id),
            ("Jen plán", "Plánováno", None, None, ""),
        )
        self.assertEqual(
            self._result_note(),
            ("Původní poznámka výsledku", "vyhovuje", "Uživatelský název otázky"),
        )
        self.assertEqual(self._contract(), ("Zaměstnavatel Alfa", "2026-01-01", 1, None))
        for path, payload in catalogs.items():
            self.assertEqual(path.read_bytes(), payload)

        finished_snapshot = self._snapshot_row(self.finished_id)
        self.assertIsNotNone(finished_snapshot)
        assert finished_snapshot is not None
        self.assertIn("Uživatelský název otázky", finished_snapshot[0])
        self.assertIsNone(self._snapshot_row(self.planned_id))
        original_hash = finished_snapshot[1]

        knowledge = self.catalog_dir / "bozp_obecne.json"
        edited = json.loads(knowledge.read_text(encoding="utf-8"))
        edited["sekce"][0]["kontrolni_body"][0]["nazev"] = "Nový název po migraci"
        knowledge.write_text(_dump(edited), encoding="utf-8")
        edited_bytes = knowledge.read_bytes()

        self._prepare()

        self.assertEqual(self._backups(RELEASE_430_TRANSITION_ID), backups)
        repeated = self._snapshot_row(self.finished_id)
        self.assertIsNotNone(repeated)
        assert repeated is not None
        self.assertEqual(repeated[1], original_hash)
        self.assertIn("Uživatelský název otázky", repeated[0])
        self.assertNotIn("Nový název po migraci", repeated[0])
        self.assertEqual(knowledge.read_bytes(), edited_bytes)
        self.assertEqual(
            self._result_note(),
            ("Původní poznámka výsledku", "vyhovuje", "Uživatelský název otázky"),
        )
        self.assertIsNone(self._snapshot_row(self.planned_id))

    def test_failed_backup_does_not_change_schema_or_catalog(self) -> None:
        _finished_id, _planned_id, catalogs = self._seed_421_database()
        with patch(
            "core.database.upgrade_guard.create_verified_pre_migration_backup",
            side_effect=PreMigrationBackupError("disk je plný"),
        ):
            with self.assertRaises(PreMigrationBackupError):
                self._prepare()
        self.assertTrue(needs_release_430_schema(self.database))
        self.assertNotIn("bozp_inspection_methodology_snapshots", _tables(self.database))
        self.assertNotIn("terminated_on", _columns(self.database, "ozo_contracts"))
        self.assertEqual(self._inspection(self.finished_id)[0], "Jarní prověrka")
        self.assertEqual(self._result_note()[0], "Původní poznámka výsledku")
        for path, payload in catalogs.items():
            self.assertEqual(path.read_bytes(), payload)
        self.assertFalse(is_migration_in_progress(self.workspace, RELEASE_430_TRANSITION_ID))
        self.assertFalse(is_transition_complete(self.workspace, RELEASE_430_TRANSITION_ID))
        self.assertEqual(self._backups(RELEASE_430_TRANSITION_ID), [])

    def test_interrupted_transition_does_not_continue_or_add_backup(self) -> None:
        self._seed_421_database()
        backup = self.workspace / "zalohy" / (
            f"pre-migration-{RELEASE_430_TRANSITION_ID}-preruseno.mbbackup"
        )
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(b"puvodni-zaloha")
        write_migration_state(
            self.workspace,
            {
                "in_progress": {
                    "transition_id": RELEASE_430_TRANSITION_ID,
                    "started_at": "2026-11-26T10:00:00",
                    "pre_migration_backup": str(backup),
                },
                "completed_transitions": [],
            },
        )
        with self.assertRaises(MigrationGuardError):
            self._prepare()
        self.assertTrue(needs_release_430_schema(self.database))
        self.assertNotIn("bozp_inspection_methodology_snapshots", _tables(self.database))
        self.assertEqual(self._backups(RELEASE_430_TRANSITION_ID), [backup])
        self.assertEqual(backup.read_bytes(), b"puvodni-zaloha")
        self.assertTrue(is_migration_in_progress(self.workspace, RELEASE_430_TRANSITION_ID))
        self.assertEqual((self.catalog_dir / "oblasti.json").is_file(), True)

    def test_current_schema_does_not_create_backup(self) -> None:
        self._insert(
            "bozp_inspections",
            {
                "number": "P-9",
                "title": "Už převedená",
                "status": "Dokončeno",
                "inspection_type": "Řádná",
                "started_at": "2026-04-01",
                "finished_at": "2026-04-02",
            },
        )
        self.assertFalse(needs_release_430_schema(self.database))

        self._prepare()
        self._prepare()

        self.assertEqual(self._backups(RELEASE_430_TRANSITION_ID), [])
        self.assertEqual(self._backups(RELEASE_421_TRANSITION_ID), [])


if __name__ == "__main__":
    unittest.main()
