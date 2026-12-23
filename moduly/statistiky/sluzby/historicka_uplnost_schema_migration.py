"""Prázdná tabulka potvrzení úplnosti historické evidence.

Migrace jen vytvoří tabulku. Existující historická evidence zůstane
nepotvrzená. Žádné potvrzení se z importu ani z úplnosti záznamů neodvozuje.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core.backup.constants import BACKUP_EXTENSION
from core.database.upgrade_guard import (
    MigrationGuardError,
    PreMigrationBackupError,
    create_verified_pre_migration_backup,
    is_migration_in_progress,
    is_transition_complete,
    mark_migration_complete,
    mark_migration_failed,
    mark_migration_in_progress,
    read_migration_state,
)

logger = logging.getLogger(__name__)

TRANSITION_ID = "historicka-uplnost-evidence-1"
BACKUP_NAME_PREFIX = "pre_historicka_uplnost_evidence_1"
TABLE_NAME = "historicka_uplnost_evidence"

_CREATE_SQL = """
CREATE TABLE IF NOT EXISTS historicka_uplnost_evidence (
    id INTEGER NOT NULL PRIMARY KEY,
    obdobi_od DATE NOT NULL,
    obdobi_do DATE NOT NULL,
    potvrzeno_dne DATETIME NOT NULL,
    poznamka TEXT,
    CONSTRAINT ck_historicka_uplnost_obdobi CHECK (obdobi_od <= obdobi_do)
)
"""


@dataclass(frozen=True)
class HistorickaUplnostSchemaResult:
    migrated: bool
    pre_migration_backup_path: Path | None
    skipped_reason: str | None = None


def allocate_historicka_uplnost_backup_path(
    backups_dir: Path,
    *,
    when: datetime | None = None,
) -> Path:
    root = Path(backups_dir)
    root.mkdir(parents=True, exist_ok=True)
    stamp = (when or datetime.now()).strftime("%Y%m%d_%H%M%S")
    base = f"{BACKUP_NAME_PREFIX}_{stamp}{BACKUP_EXTENSION}"
    candidate = root / base
    if not candidate.exists():
        return candidate
    for index in range(2, 1000):
        alt = root / f"{BACKUP_NAME_PREFIX}_{stamp}_{index}{BACKUP_EXTENSION}"
        if not alt.exists():
            return alt
    raise MigrationGuardError(
        "Nelze přidělit unikátní název zálohy před doplněním potvrzení úplnosti."
    )


def needs_historicka_uplnost_schema(db_path: Path) -> bool:
    path = Path(db_path)
    if not path.is_file():
        return False
    connection = sqlite3.connect(str(path.resolve()))
    try:
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "historicke_importni_davky" not in tables:
            return False
        return TABLE_NAME not in tables
    finally:
        connection.close()


def schema_is_present(db_path: Path) -> bool:
    path = Path(db_path)
    if not path.is_file():
        return False
    return not needs_historicka_uplnost_schema(path)


def apply_historicka_uplnost_schema_ddl(db_path: Path) -> None:
    """Vytvoří prázdnou tabulku. Existující údaje nemění."""
    path = Path(db_path)
    connection = sqlite3.connect(str(path.resolve()))
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(_CREATE_SQL)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def prepare_historicka_uplnost_schema(
    *,
    workspace_root: Path,
    database_path: Path,
    settings_path: Path | None = None,
) -> HistorickaUplnostSchemaResult:
    workspace_root = Path(workspace_root)
    database_path = Path(database_path)
    backups_dir = workspace_root / "zalohy"

    if is_migration_in_progress(workspace_root, TRANSITION_ID):
        state = read_migration_state(workspace_root)
        backup = (state.get("in_progress") or {}).get("pre_migration_backup")
        raise MigrationGuardError(
            "Předchozí migrace potvrzení úplnosti historické evidence nebyla dokončena.\n"
            f"Záloha: {backup or '(nenalezena)'}"
        )

    if is_transition_complete(workspace_root, TRANSITION_ID) and schema_is_present(
        database_path
    ):
        return HistorickaUplnostSchemaResult(
            migrated=False,
            pre_migration_backup_path=None,
            skipped_reason="already_complete",
        )

    if not database_path.is_file():
        return HistorickaUplnostSchemaResult(
            migrated=False,
            pre_migration_backup_path=None,
            skipped_reason="no_database",
        )

    if not needs_historicka_uplnost_schema(database_path):
        mark_migration_complete(
            workspace_root,
            backup_path=None,
            transition_id=TRANSITION_ID,
        )
        return HistorickaUplnostSchemaResult(
            migrated=False,
            pre_migration_backup_path=None,
            skipped_reason="schema_present",
        )

    target = allocate_historicka_uplnost_backup_path(backups_dir)
    try:
        backup_path = create_verified_pre_migration_backup(
            target_path=target,
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )
    except PreMigrationBackupError as exc:
        raise MigrationGuardError(
            "Nepodařilo se vytvořit zálohu před doplněním potvrzení úplnosti evidence."
        ) from exc

    mark_migration_in_progress(
        workspace_root,
        backup_path=backup_path,
        transition_id=TRANSITION_ID,
    )
    try:
        apply_historicka_uplnost_schema_ddl(database_path)
    except Exception as exc:
        mark_migration_failed(
            workspace_root,
            backup_path=backup_path,
            error=str(exc),
            transition_id=TRANSITION_ID,
        )
        raise MigrationGuardError(
            "Migrace potvrzení úplnosti historické evidence selhala. Obnovte data ze zálohy."
        ) from exc

    if not schema_is_present(database_path):
        mark_migration_failed(
            workspace_root,
            backup_path=backup_path,
            error="schema_not_present_after_ddl",
            transition_id=TRANSITION_ID,
        )
        raise MigrationGuardError(
            "Migrace potvrzení úplnosti nedokončila schéma. Obnovte data ze zálohy."
        )

    connection = sqlite3.connect(str(database_path.resolve()))
    try:
        pocet = int(
            connection.execute(
                "SELECT COUNT(*) FROM historicka_uplnost_evidence"
            ).fetchone()[0]
        )
    finally:
        connection.close()
    if pocet != 0:
        mark_migration_failed(
            workspace_root,
            backup_path=backup_path,
            error="confirmation_table_not_empty",
            transition_id=TRANSITION_ID,
        )
        raise MigrationGuardError(
            "Migrace potvrzení úplnosti nesmí zapsat žádné potvrzení."
        )

    mark_migration_complete(
        workspace_root,
        backup_path=backup_path,
        transition_id=TRANSITION_ID,
    )
    logger.info("Potvrzení úplnosti historické evidence: schéma OK, záloha %s", backup_path)
    return HistorickaUplnostSchemaResult(
        migrated=True,
        pre_migration_backup_path=backup_path,
    )
