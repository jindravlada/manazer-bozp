"""Předmigrační záloha a ochrana při přechodu 3.1.0 → 3.2.0 (MIGRATION-0).

Před první změnou schématu vytvoří ověřený ``*.mbbackup``. Při selhání
zálohy migraci nespouští. Nedokončenou migraci detekuje markerem a odmítne
otevřít napůl změněná data (automatický rollback schématu zatím není).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

from core.backup import (
    BACKUP_EXTENSION,
    create_instance_backup,
    inspect_backup_integrity,
)
from core.backup.package_create import InstanceBackupError

UPGRADE_FROM_VERSION = "3.1.0"
UPGRADE_TO_VERSION = "3.2.0"
TRANSITION_ID = f"{UPGRADE_FROM_VERSION}-to-{UPGRADE_TO_VERSION}"
RELEASE_420_TRANSITION_ID = "4.1.3-to-4.2.0"
RELEASE_421_TRANSITION_ID = "4.2.0-to-4.2.1"
RELEASE_430_TRANSITION_ID = "4.2.1-to-4.3.0"
RELEASE_440_TRANSITION_ID = "4.3.1-to-4.4.0"
_RELEASE_420_CALENDAR_COLUMNS = (
    "calendar_start_year",
    "calendar_start_month",
    "calendar_interval_months",
    "calendar_setup_required",
)
# Pět tabulek rizik dodavatelů přidaných od veřejné 4.2.0.
_RELEASE_421_TABLES = (
    "supplier_risk_companies",
    "supplier_risk_documents",
    "coordination_supplier_risk_links",
    "coordination_risk_receipts",
    "coordination_risk_receipt_history",
)
_RELEASE_421_EVENT_COLUMNS = ("event_date", "event_time")
_RELEASE_430_TABLES = (
    "bozp_inspection_methodology_snapshots",
    "bozp_inspection_scope_selections",
)
_RELEASE_430_OZO_COLUMNS = ("terminated_on", "termination_reason")
_RELEASE_430_SETTLEMENT_COLUMNS = (
    "task_due_date",
    "task_responsible_person",
    "task_completed_date",
    "task_completion_captured",
    "task_assignment_captured",
)
# Tabulky a sloupce doplněné po veřejné 4.3.1.
_RELEASE_440_TABLES = (
    "accident_dpn_care_returns",
    "accident_dpn_care_shared",
    "accident_dpn_periods",
    "accident_dpn_record_updates",
    "accident_dpn_sickness_sends",
    "accident_hospitalizations",
    "accident_record_change_identities",
    "accident_record_obligation_recipients",
    "accident_record_obligations",
    "accident_record_version_reasons",
    "accident_record_versions",
    "historicke_importni_davky",
    "historicke_pracovni_urazy",
    "historicke_souhrnne_udaje",
    "historicke_statisticke_vstupy",
    "historicke_uraz_dpn_obdobi",
    "historicke_uraz_hospitalizace",
    "nemoc_dpn_obdobi",
    "nemoci_souvisejici_s_praci",
    "statisticke_kategorie_delky_zamestnani",
    "statisticke_mesicni_vstupy",
    "statisticke_nastaveni",
    "statisticke_profily",
    "statisticke_rocni_cile",
    "statisticke_vekove_kategorie",
)
_RELEASE_440_ACCIDENT_COLUMNS = (
    "stav_hospitalizace",
    "zsu_stav",
    "zsu_datum",
    "umrti_dusledek_stav",
    "umrti_dusledek_datum",
    "doba_od_zacatku_smeny",
)
_RELEASE_440_WORKER_COLUMNS = (
    "employment_start_date",
    "birth_date",
    "pohlavi",
    "cz_isco_kod",
    "cz_isco_nazev",
)
_RELEASE_440_ROLE_COLUMNS = ("cz_isco_kod", "cz_isco_nazev")

# Indikátor „pre-risk“ databáze z éry 3.1.0 (Registr rizik ještě neexistoval).
LEGACY_MISSING_TABLE = "hazard_identifications"

InitializeFn = Callable[[], None]


class MigrationGuardError(Exception):
    """Obecná chyba ochrany migrace – aplikaci nelze bezpečně spustit."""


class PreMigrationBackupError(MigrationGuardError):
    """Předmigrační záloha selhala – migrace se nespustila."""


class MigrationIncompleteError(MigrationGuardError):
    """Předchozí migrace nedokončena – DB může být napůl změněná."""


@dataclass(frozen=True)
class PrepareDatabaseResult:
    migrated: bool
    pre_migration_backup_path: Path | None
    skipped_reason: str | None = None


def migration_state_path(workspace_root: Path) -> Path:
    return Path(workspace_root) / "konfigurace" / "migration_state.json"


def read_migration_state(workspace_root: Path) -> dict:
    path = migration_state_path(workspace_root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_migration_state(workspace_root: Path, data: dict) -> None:
    path = migration_state_path(workspace_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def is_transition_complete(workspace_root: Path, transition_id: str = TRANSITION_ID) -> bool:
    state = read_migration_state(workspace_root)
    completed = state.get("completed_transitions") or []
    return transition_id in completed


def is_migration_in_progress(workspace_root: Path, transition_id: str = TRANSITION_ID) -> bool:
    state = read_migration_state(workspace_root)
    active = state.get("in_progress")
    return isinstance(active, dict) and active.get("transition_id") == transition_id


def _active_in_progress_payload(state: dict) -> object | None:
    if not isinstance(state, dict) or "in_progress" not in state:
        return None
    active = state.get("in_progress")
    if active is None:
        return None
    return active


def in_progress_owner_id(active: object) -> str:
    """Stabilní popisek vlastníka markeru pro diagnostiku (bez zápisu)."""
    if isinstance(active, dict):
        raw = active.get("transition_id")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
        return "(chybí transition_id)"
    return "(neplatný in_progress)"


def _owns_in_progress(active: object, transition_id: str) -> bool:
    if not isinstance(active, dict):
        return False
    raw = active.get("transition_id")
    return isinstance(raw, str) and raw.strip() == transition_id


def _release_440_covers_nested_transition(state: dict, transition_id: str) -> bool:
    """Dílčí startovní migrace smí běžet pod už označeným přechodem 4.4.0.

    Cizí in_progress jiného přechodu dál blokuje. Krytí platí jen tehdy,
    když aktivní marker patří přechodu 4.3.1 → 4.4.0.
    """
    if transition_id == RELEASE_440_TRANSITION_ID:
        return False
    return _owns_in_progress(
        _active_in_progress_payload(state),
        RELEASE_440_TRANSITION_ID,
    )


def require_no_active_in_progress(workspace_root: Path) -> None:
    """Odmítne start, pokud existuje jakýkoli nedokončený in_progress marker."""
    state = read_migration_state(workspace_root)
    active = _active_in_progress_payload(state)
    if active is None:
        return
    owner = in_progress_owner_id(active)
    backup = None
    if isinstance(active, dict):
        backup = active.get("pre_migration_backup")
    raise MigrationIncompleteError(
        "Předchozí upgrade databáze nebyl dokončen.\n\n"
        "Aplikace neotevře napůl migrovaná data.\n"
        "Obnovte data z předmigrační zálohy a kontaktujte podporu, "
        "pokud problém přetrvá.\n\n"
        f"Přechod: {owner}\n"
        f"Záloha: {backup or '(nenalezena)'}"
    )


def _reject_foreign_in_progress(
    state: dict,
    transition_id: str,
    *,
    completing: bool,
) -> None:
    active = _active_in_progress_payload(state)
    if active is None:
        return
    if _owns_in_progress(active, transition_id):
        return
    owner = in_progress_owner_id(active)
    if completing:
        raise MigrationGuardError(
            "Nelze dokončit přechod, protože probíhá jiná migrace.\n"
            f"Dokončovaný přechod: {transition_id}\n"
            f"Vlastník aktivního in_progress: {owner}"
        )
    raise MigrationGuardError(
        "Nelze zahájit přechod, protože probíhá jiná migrace.\n"
        f"Zahajovaný přechod: {transition_id}\n"
        f"Vlastník aktivního in_progress: {owner}"
    )


def mark_migration_in_progress(
    workspace_root: Path,
    *,
    backup_path: Path,
    transition_id: str = TRANSITION_ID,
) -> None:
    state = read_migration_state(workspace_root)
    if _release_440_covers_nested_transition(state, transition_id):
        return
    _reject_foreign_in_progress(state, transition_id, completing=False)
    state["in_progress"] = {
        "transition_id": transition_id,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "pre_migration_backup": str(backup_path),
    }
    write_migration_state(workspace_root, state)


def mark_migration_complete(
    workspace_root: Path,
    *,
    backup_path: Path | None,
    transition_id: str = TRANSITION_ID,
) -> None:
    """Označí přechod completed. Cizí in_progress nesmaže ani nepřepíše."""
    state = read_migration_state(workspace_root)
    if _release_440_covers_nested_transition(state, transition_id):
        return
    _reject_foreign_in_progress(state, transition_id, completing=True)
    completed = list(state.get("completed_transitions") or [])
    if transition_id not in completed:
        completed.append(transition_id)
    state["completed_transitions"] = completed
    state["in_progress"] = None
    state["last_failed"] = None
    state["last_completed"] = {
        "transition_id": transition_id,
        "completed_at": datetime.now().isoformat(timespec="seconds"),
        "pre_migration_backup": str(backup_path) if backup_path else None,
    }
    write_migration_state(workspace_root, state)


def clear_transition_complete(
    workspace_root: Path,
    transition_id: str = TRANSITION_ID,
) -> None:
    """Odstraní transition z completed (např. po obnově starší DB)."""
    state = read_migration_state(workspace_root)
    completed = [
        item
        for item in (state.get("completed_transitions") or [])
        if item != transition_id
    ]
    state["completed_transitions"] = completed
    last = state.get("last_completed")
    if isinstance(last, dict) and last.get("transition_id") == transition_id:
        state["last_completed"] = None
    write_migration_state(workspace_root, state)


def mark_migration_failed(
    workspace_root: Path,
    *,
    backup_path: Path | None,
    error: str,
    transition_id: str = TRANSITION_ID,
) -> None:
    """Označí migraci jako selhanou (ne dokončenou). Uvolní in_progress po rollbacku."""
    state = read_migration_state(workspace_root)
    active = state.get("in_progress")
    if isinstance(active, dict) and active.get("transition_id") == transition_id:
        state["in_progress"] = None
    state["last_failed"] = {
        "transition_id": transition_id,
        "failed_at": datetime.now().isoformat(timespec="seconds"),
        "pre_migration_backup": str(backup_path) if backup_path else None,
        "error": str(error or "").strip(),
    }
    write_migration_state(workspace_root, state)


def is_migration_failed(
    workspace_root: Path, transition_id: str = TRANSITION_ID
) -> bool:
    state = read_migration_state(workspace_root)
    failed = state.get("last_failed")
    return isinstance(failed, dict) and failed.get("transition_id") == transition_id


def sqlite_table_exists(db_path: Path, table_name: str) -> bool:
    if not Path(db_path).is_file():
        return False
    conn = sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
            (table_name,),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def needs_legacy_upgrade_to_risk_registry(db_path: Path) -> bool:
    """True, pokud DB existuje a ještě nemá tabulky Registru rizik (3.1.0)."""
    path = Path(db_path)
    if not path.is_file():
        return False
    return not sqlite_table_exists(path, LEGACY_MISSING_TABLE)


def allocate_pre_migration_backup_path(
    backups_dir: Path,
    *,
    when: datetime | None = None,
    transition_id: str = TRANSITION_ID,
) -> Path:
    """Jednoznačný název; nikdy nepřepisuje existující soubor."""
    backups_dir = Path(backups_dir)
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = (when or datetime.now()).strftime("%Y%m%d-%H%M%S")
    base = f"pre-migration-{transition_id}-{stamp}{BACKUP_EXTENSION}"
    candidate = backups_dir / base
    if not candidate.exists():
        return candidate
    for index in range(2, 1000):
        alt = backups_dir / (
            f"pre-migration-{transition_id}-{stamp}-{index}{BACKUP_EXTENSION}"
        )
        if not alt.exists():
            return alt
    raise PreMigrationBackupError(
        "Nelze přidělit unikátní název předmigrační zálohy."
    )


def needs_release_420_schema(db_path: Path) -> bool:
    """Databáze 4.1.3 ještě nemá kalendářní sloupce periodických činností."""
    path = Path(db_path)
    if not path.is_file():
        return False
    connection = sqlite3.connect(str(path.resolve()))
    try:
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "periodic_activities" not in tables:
            return False
        columns = {
            str(row[1])
            for row in connection.execute(
                "PRAGMA table_info(periodic_activities)"
            ).fetchall()
        }
        if any(name not in columns for name in _RELEASE_420_CALENDAR_COLUMNS):
            return True
        return "periodic_calendar_occurrences" not in tables
    finally:
        connection.close()


def needs_release_421_schema(db_path: Path) -> bool:
    """Veřejná 4.2.0 ještě nemá tabulky rizik dodavatelů nebo sloupce vzniku MU.

    Databáze, ve které pět tabulek už je a chybí jen ``event_date`` a
    ``event_time``, se zálohuje stejně. Soubor bez vyšetřování i bez těchto
    tabulek tímto přechodem neprochází: jde o čistou instalaci nebo o starší
    schéma, které kryje dřívější záloha.
    """
    path = Path(db_path)
    if not path.is_file():
        return False
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        missing_tables = any(name not in tables for name in _RELEASE_421_TABLES)
        if "mu_investigations" not in tables:
            return not missing_tables
        columns = {
            str(row[1])
            for row in connection.execute(
                "PRAGMA table_info(mu_investigations)"
            ).fetchall()
        }
        missing_columns = any(
            name not in columns for name in _RELEASE_421_EVENT_COLUMNS
        )
        return missing_tables or missing_columns
    finally:
        connection.close()


def needs_release_430_schema(db_path: Path) -> bool:
    """Veřejná 4.2.1 ještě nemá snímky prověrek, rozsah ani ukončení smlouvy OZO.

    Stejná záloha kryje i nové sloupce přehledu vypořádání. Databáze bez
    prověrek, smluv a přehledu vypořádání tímto přechodem neprochází: jde
    o čistou instalaci nebo o starší schéma, které kryje dřívější záloha.
    """
    path = Path(db_path)
    if not path.is_file():
        return False
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if not any(
            name in tables
            for name in (
                "bozp_inspections",
                "ozo_contracts",
                "finding_settlement_overview_items",
            )
        ):
            return False
        if any(name not in tables for name in _RELEASE_430_TABLES):
            return True
        if "ozo_contracts" in tables:
            columns = {
                str(row[1])
                for row in connection.execute("PRAGMA table_info(ozo_contracts)").fetchall()
            }
            if any(name not in columns for name in _RELEASE_430_OZO_COLUMNS):
                return True
        if "finding_settlement_overview_items" in tables:
            columns = {
                str(row[1])
                for row in connection.execute(
                    "PRAGMA table_info(finding_settlement_overview_items)"
                ).fetchall()
            }
            if any(name not in columns for name in _RELEASE_430_SETTLEMENT_COLUMNS):
                return True
        return False
    finally:
        connection.close()


def needs_release_440_schema(db_path: Path) -> bool:
    """Veřejná 4.3.1 ještě nemá schéma Knihy úrazů a statistik z přípravy 4.4.0.

    Vlastní záloha patří jen databázi, která už má schéma 4.3.0. Starší
    databáze kryje dřívější předmigrační záloha ve stejném startu. Čistá
    instalace bez databáze tímto přechodem neprochází.
    """
    path = Path(db_path)
    if not path.is_file():
        return False
    if needs_release_430_schema(path):
        return False
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "accidents" not in tables or "thp_workers" not in tables:
            return False
        if not any(name in tables for name in _RELEASE_430_TABLES):
            return False
        if any(name not in tables for name in _RELEASE_440_TABLES):
            return True
        accident_columns = {
            str(row[1])
            for row in connection.execute("PRAGMA table_info(accidents)").fetchall()
        }
        if any(name not in accident_columns for name in _RELEASE_440_ACCIDENT_COLUMNS):
            return True
        if "historicke_pracovni_urazy" in tables:
            historical_columns = {
                str(row[1])
                for row in connection.execute(
                    "PRAGMA table_info(historicke_pracovni_urazy)"
                ).fetchall()
            }
            if "doba_od_zacatku_smeny" not in historical_columns:
                return True
            if "dpn_delsi_nez_3" not in historical_columns:
                return True
            if "cas_urazu" not in historical_columns:
                return True
            if "misto_urazu" not in historical_columns:
                return True
        worker_columns = {
            str(row[1])
            for row in connection.execute("PRAGMA table_info(thp_workers)").fetchall()
        }
        if any(name not in worker_columns for name in _RELEASE_440_WORKER_COLUMNS):
            return True
        if "responsibility_roles" in tables:
            role_columns = {
                str(row[1])
                for row in connection.execute(
                    "PRAGMA table_info(responsibility_roles)"
                ).fetchall()
            }
            if any(name not in role_columns for name in _RELEASE_440_ROLE_COLUMNS):
                return True
        return False
    finally:
        connection.close()


def needs_release_440_priprava(db_path: Path) -> bool:
    """Schéma 4.4.0, nebo doplnění prázdného CZ-ISCO úrazu z druhu práce."""
    if needs_release_440_schema(db_path):
        return True
    from moduly.kniha_urazu.sluzby.cz_isco_urazu import potrebuje_doplnit_cz_isco_urazu

    return potrebuje_doplnit_cz_isco_urazu(db_path)


def create_verified_pre_migration_backup(
    *,
    target_path: Path,
    workspace_root: Path,
    database_path: Path,
    settings_path: Path | None = None,
) -> Path:
    """Vytvoří a ověří předmigrační ``*.mbbackup`` (SQLite backup API)."""
    target = Path(target_path)
    if target.exists():
        raise PreMigrationBackupError(
            f"Cíl předmigrační zálohy už existuje: {target}"
        )
    try:
        create_instance_backup(
            target,
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
            verify=True,
        )
    except (InstanceBackupError, OSError) as exc:
        raise PreMigrationBackupError(
            "Nepodařilo se vytvořit předmigrační zálohu. "
            "Migrace nebyla spuštěna, původní data zůstala beze změny.\n\n"
            f"Detail: {exc}"
        ) from exc

    report = inspect_backup_integrity(target)
    if not report.ok:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        details = "; ".join(issue.message for issue in report.issues[:5])
        raise PreMigrationBackupError(
            "Předmigrační záloha neprošla ověřením integrity. "
            "Migrace nebyla spuštěna, původní data zůstala beze změny.\n\n"
            f"Detail: {details or report.status}"
        )
    return target


def prepare_database_for_startup(
    *,
    workspace_root: Path | None = None,
    database_path: Path | None = None,
    settings_path: Path | None = None,
    initialize_fn: InitializeFn | None = None,
    transition_id: str = TRANSITION_ID,
) -> PrepareDatabaseResult:
    """
    Spouštěcí příprava DB: případná předmigrační záloha, pak ``initialize_database``.

    Pořadí:
    1. Odmítnout pokračování při jakémkoli ``in_progress`` markeru.
    2. AUDIT-SNAPSHOT-0: pokud chybí schema na existující DB → záloha + DDL.
    3. Pokud legacy DB bez Registru rizik → záloha + ověření + marker.
    4. Spustit migrace / ``create_all``.
    5. Dokončit AUDIT-SNAPSHOT-0 marker (čistá instalace).
    6. Označit přechod 3.1→3.2 jako dokončený (záloha se nemaže).
    """
    from core.database.database_initializer import initialize_database
    from core.services.storage_service import storage_service
    from moduly.audity.sluzby.audit_snapshot_schema_migration import (
        needs_audit_snapshot_schema,
        prepare_audit_snapshot_schema,
    )

    if workspace_root is None or database_path is None:
        storage_service.ensure_structure()
        workspace_root = workspace_root or storage_service.base
        database_path = database_path or storage_service.database_path

    workspace_root = Path(workspace_root)
    database_path = Path(database_path)
    backups_dir = workspace_root / "zalohy"
    init = initialize_fn or initialize_database

    require_no_active_in_progress(workspace_root)

    # Veřejná 4.3.1 se zálohuje ještě před dílčími úpravami schématu,
    # které start spouští před initialize_database.
    backup_440_early: Path | None = None
    dokonceni_440: dict[str, Path | bool | None] = {"zaloha": None, "oznacit": False}
    if database_path.is_file() and needs_release_440_priprava(database_path):
        target = allocate_pre_migration_backup_path(
            backups_dir,
            transition_id=RELEASE_440_TRANSITION_ID,
        )
        try:
            backup_440_early = create_verified_pre_migration_backup(
                target_path=target,
                workspace_root=workspace_root,
                database_path=database_path,
                settings_path=settings_path,
            )
        except PreMigrationBackupError as exc:
            raise PreMigrationBackupError(
                "Před změnou databáze na verzi 4.4.0 se nepodařilo vytvořit "
                "nebo ověřit zálohu. Migrace nebyla spuštěna a původní databáze "
                "zůstala na svém místě beze změny.\n\n"
                f"{exc}"
            ) from exc
        mark_migration_in_progress(
            workspace_root,
            backup_path=backup_440_early,
            transition_id=RELEASE_440_TRANSITION_ID,
        )

    # AUDIT-SNAPSHOT-0 před create_all — zabrání vzniku tabulky bez zálohy.
    if needs_audit_snapshot_schema(database_path):
        prepare_audit_snapshot_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_intro_schema_migration import (
        needs_audit_intro_schema,
        prepare_audit_intro_schema,
    )

    if needs_audit_intro_schema(database_path):
        prepare_audit_intro_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_extraordinary_schema_migration import (
        needs_audit_extraordinary_schema,
        prepare_audit_extraordinary_schema,
    )

    if needs_audit_extraordinary_schema(database_path):
        prepare_audit_extraordinary_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_extraordinary_2_schema_migration import (
        needs_audit_extraordinary_2_schema,
        prepare_audit_extraordinary_2_schema,
    )

    if needs_audit_extraordinary_2_schema(database_path):
        prepare_audit_extraordinary_2_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_extraordinary_3_schema_migration import (
        needs_audit_extraordinary_3_schema,
        prepare_audit_extraordinary_3_schema,
    )

    if needs_audit_extraordinary_3_schema(database_path):
        prepare_audit_extraordinary_3_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_conclusion_1_schema_migration import (
        needs_audit_conclusion_1_schema,
        prepare_audit_conclusion_1_schema,
    )

    if needs_audit_conclusion_1_schema(database_path):
        prepare_audit_conclusion_1_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_lead_recommendation_1_schema_migration import (
        needs_audit_lead_recommendation_1_schema,
        prepare_audit_lead_recommendation_1_schema,
    )

    if needs_audit_lead_recommendation_1_schema(database_path):
        prepare_audit_lead_recommendation_1_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_method_support_snapshot_1_schema_migration import (
        needs_method_support_snapshot_1_schema,
        prepare_method_support_snapshot_1_schema,
    )

    if needs_method_support_snapshot_1_schema(database_path):
        prepare_method_support_snapshot_1_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.externi_audity.sluzby.external_audit_ea_0_schema_migration import (
        needs_external_audit_ea_0_schema,
        prepare_external_audit_ea_0_schema,
    )

    if needs_external_audit_ea_0_schema(database_path):
        prepare_external_audit_ea_0_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.statni_dozor.sluzby.state_supervision_core_1_schema_migration import (
        needs_state_supervision_core_1_schema,
        prepare_state_supervision_core_1_schema,
    )

    if needs_state_supervision_core_1_schema(database_path):
        prepare_state_supervision_core_1_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.statni_dozor.sluzby.state_supervision_documents_core_2c0_schema_migration import (
        needs_state_supervision_documents_core_2c0_schema,
        prepare_state_supervision_documents_core_2c0_schema,
    )

    if needs_state_supervision_documents_core_2c0_schema(database_path):
        prepare_state_supervision_documents_core_2c0_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.statni_dozor.sluzby.state_supervision_timeline_core_3a0_schema_migration import (
        needs_state_supervision_timeline_core_3a0_schema,
        prepare_state_supervision_timeline_core_3a0_schema,
    )

    if needs_state_supervision_timeline_core_3a0_schema(database_path):
        prepare_state_supervision_timeline_core_3a0_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.statni_dozor.sluzby.state_supervision_participants_core_3c0_schema_migration import (
        needs_state_supervision_participants_core_3c0_schema,
        prepare_state_supervision_participants_core_3c0_schema,
    )

    if needs_state_supervision_participants_core_3c0_schema(database_path):
        prepare_state_supervision_participants_core_3c0_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.statni_dozor.sluzby.state_supervision_authority_catalog_core_8a0_schema_migration import (
        needs_state_supervision_authority_catalog_core_8a0_schema,
        prepare_state_supervision_authority_catalog_core_8a0_schema,
    )

    if needs_state_supervision_authority_catalog_core_8a0_schema(database_path):
        prepare_state_supervision_authority_catalog_core_8a0_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.statni_dozor.sluzby.state_supervision_authority_selection_core_8a2_schema_migration import (
        needs_state_supervision_authority_selection_core_8a2_schema,
        prepare_state_supervision_authority_selection_core_8a2_schema,
    )

    if needs_state_supervision_authority_selection_core_8a2_schema(database_path):
        prepare_state_supervision_authority_selection_core_8a2_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.nastaveni.sluzby.person_thp_separation_migration import (
        needs_person_thp_separation,
        prepare_person_thp_separation,
    )

    if needs_person_thp_separation(database_path):
        prepare_person_thp_separation(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_proverky_section_note_schema_migration import (
        needs_audit_proverky_section_note_schema,
        prepare_audit_proverky_section_note_schema,
    )

    if needs_audit_proverky_section_note_schema(database_path):
        prepare_audit_proverky_section_note_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.audity.sluzby.audit_expected_end_2_schema_migration import (
        needs_audit_expected_end_2_schema,
        prepare_audit_expected_end_2_schema,
    )

    if needs_audit_expected_end_2_schema(database_path):
        prepare_audit_expected_end_2_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.proverky.sluzby.inspection_expected_end_1_schema_migration import (
        needs_inspection_expected_end_1_schema,
        prepare_inspection_expected_end_1_schema,
    )

    if needs_inspection_expected_end_1_schema(database_path):
        prepare_inspection_expected_end_1_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    from moduly.statistiky.sluzby.historicka_uplnost_schema_migration import (
        needs_historicka_uplnost_schema,
        prepare_historicka_uplnost_schema,
    )

    if needs_historicka_uplnost_schema(database_path):
        prepare_historicka_uplnost_schema(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
        )

    result: PrepareDatabaseResult

    def init_with_release_420_backup() -> None:
        # Záloha 4.1.2 → 4.1.3 už kryje i následující zápis. Tady se zálohuje
        # jen databáze, která schéma 4.1.3 má a teprve dostane sloupce 4.2.0.
        # Stejně záloha 4.2.0 kryje tabulky rizik dodavatelů a sloupce vzniku MU,
        # pokud se obě změny zapisují v jednom startu.
        from moduly.nastaveni.sluzby.employee_central_413_schema_migration import (
            needs_employee_central_413_schema,
        )

        # Záloha 4.1.3 → 4.2.0 kryje i zápis 4.2.1 a 4.3.0 ve stejném startu.
        # Vlastní záloha 4.2.1 je jen pro databázi, která 4.2.0 už má.
        # Vlastní záloha 4.3.0 je jen pro databázi, která 4.2.1 už má.
        # Vlastní záloha 4.4.0 je jen pro databázi, která 4.3.1 už má.
        backup_420: Path | None = None
        if (
            database_path.is_file()
            and not needs_employee_central_413_schema(database_path)
            and needs_release_420_schema(database_path)
        ):
            if is_migration_in_progress(workspace_root, RELEASE_420_TRANSITION_ID):
                state = read_migration_state(workspace_root)
                backup = (state.get("in_progress") or {}).get("pre_migration_backup")
                raise MigrationGuardError(
                    "Předchozí migrace databáze na verzi 4.2.0 nebyla dokončena.\n\n"
                    "Aplikace nespustí další změnu schématu a zálohu nepřepíše.\n"
                    "Obnovte data z předmigrační zálohy.\n\n"
                    f"Záloha: {backup or '(nenalezena)'}"
                )
            target = allocate_pre_migration_backup_path(
                backups_dir,
                transition_id=RELEASE_420_TRANSITION_ID,
            )
            try:
                backup_420 = create_verified_pre_migration_backup(
                    target_path=target,
                    workspace_root=workspace_root,
                    database_path=database_path,
                    settings_path=settings_path,
                )
            except PreMigrationBackupError as exc:
                raise PreMigrationBackupError(
                    "Před změnou databáze na verzi 4.2.0 se nepodařilo vytvořit "
                    "nebo ověřit zálohu. Migrace nebyla spuštěna a původní databáze "
                    "zůstala na svém místě beze změny.\n\n"
                    f"{exc}"
                ) from exc
            mark_migration_in_progress(
                workspace_root,
                backup_path=backup_420,
                transition_id=RELEASE_420_TRANSITION_ID,
            )

        backup_421: Path | None = None
        if (
            database_path.is_file()
            and backup_420 is None
            and not needs_employee_central_413_schema(database_path)
            and not needs_release_420_schema(database_path)
            and needs_release_421_schema(database_path)
        ):
            if is_migration_in_progress(workspace_root, RELEASE_421_TRANSITION_ID):
                state = read_migration_state(workspace_root)
                backup = (state.get("in_progress") or {}).get("pre_migration_backup")
                raise MigrationGuardError(
                    "Předchozí migrace databáze na verzi 4.2.1 nebyla dokončena.\n\n"
                    "Aplikace nespustí další změnu schématu a zálohu nepřepíše.\n"
                    "Obnovte data z předmigrační zálohy.\n\n"
                    f"Záloha: {backup or '(nenalezena)'}"
                )
            target = allocate_pre_migration_backup_path(
                backups_dir,
                transition_id=RELEASE_421_TRANSITION_ID,
            )
            try:
                backup_421 = create_verified_pre_migration_backup(
                    target_path=target,
                    workspace_root=workspace_root,
                    database_path=database_path,
                    settings_path=settings_path,
                )
            except PreMigrationBackupError as exc:
                raise PreMigrationBackupError(
                    "Před změnou databáze na verzi 4.2.1 se nepodařilo vytvořit "
                    "nebo ověřit zálohu. Migrace nebyla spuštěna a původní databáze "
                    "zůstala na svém místě beze změny.\n\n"
                    f"{exc}"
                ) from exc
            mark_migration_in_progress(
                workspace_root,
                backup_path=backup_421,
                transition_id=RELEASE_421_TRANSITION_ID,
            )

        backup_430: Path | None = None
        if (
            database_path.is_file()
            and backup_420 is None
            and backup_421 is None
            and not needs_employee_central_413_schema(database_path)
            and not needs_release_420_schema(database_path)
            and not needs_release_421_schema(database_path)
            and needs_release_430_schema(database_path)
        ):
            if is_migration_in_progress(workspace_root, RELEASE_430_TRANSITION_ID):
                state = read_migration_state(workspace_root)
                backup = (state.get("in_progress") or {}).get("pre_migration_backup")
                raise MigrationGuardError(
                    "Předchozí migrace databáze na verzi 4.3.0 nebyla dokončena.\n\n"
                    "Aplikace nespustí další změnu schématu a zálohu nepřepíše.\n"
                    "Obnovte data z předmigrační zálohy.\n\n"
                    f"Záloha: {backup or '(nenalezena)'}"
                )
            target = allocate_pre_migration_backup_path(
                backups_dir,
                transition_id=RELEASE_430_TRANSITION_ID,
            )
            try:
                backup_430 = create_verified_pre_migration_backup(
                    target_path=target,
                    workspace_root=workspace_root,
                    database_path=database_path,
                    settings_path=settings_path,
                )
            except PreMigrationBackupError as exc:
                raise PreMigrationBackupError(
                    "Před změnou databáze na verzi 4.3.0 se nepodařilo vytvořit "
                    "nebo ověřit zálohu. Migrace nebyla spuštěna a původní databáze "
                    "zůstala na svém místě beze změny.\n\n"
                    f"{exc}"
                ) from exc
            mark_migration_in_progress(
                workspace_root,
                backup_path=backup_430,
                transition_id=RELEASE_430_TRANSITION_ID,
            )

        backup_440: Path | None = backup_440_early
        if backup_440 is not None:
            if not is_migration_in_progress(workspace_root, RELEASE_440_TRANSITION_ID):
                mark_migration_in_progress(
                    workspace_root,
                    backup_path=backup_440,
                    transition_id=RELEASE_440_TRANSITION_ID,
                )
        elif (
            database_path.is_file()
            and backup_420 is None
            and backup_421 is None
            and backup_430 is None
            and not needs_employee_central_413_schema(database_path)
            and not needs_release_420_schema(database_path)
            and not needs_release_421_schema(database_path)
            and not needs_release_430_schema(database_path)
            and needs_release_440_priprava(database_path)
        ):
            if is_migration_in_progress(workspace_root, RELEASE_440_TRANSITION_ID):
                state = read_migration_state(workspace_root)
                backup = (state.get("in_progress") or {}).get("pre_migration_backup")
                raise MigrationGuardError(
                    "Předchozí migrace databáze na verzi 4.4.0 nebyla dokončena.\n\n"
                    "Aplikace nespustí další změnu schématu a zálohu nepřepíše.\n"
                    "Obnovte data z předmigrační zálohy.\n\n"
                    f"Záloha: {backup or '(nenalezena)'}"
                )
            target = allocate_pre_migration_backup_path(
                backups_dir,
                transition_id=RELEASE_440_TRANSITION_ID,
            )
            try:
                backup_440 = create_verified_pre_migration_backup(
                    target_path=target,
                    workspace_root=workspace_root,
                    database_path=database_path,
                    settings_path=settings_path,
                )
            except PreMigrationBackupError as exc:
                raise PreMigrationBackupError(
                    "Před změnou databáze na verzi 4.4.0 se nepodařilo vytvořit "
                    "nebo ověřit zálohu. Migrace nebyla spuštěna a původní databáze "
                    "zůstala na svém místě beze změny.\n\n"
                    f"{exc}"
                ) from exc
            mark_migration_in_progress(
                workspace_root,
                backup_path=backup_440,
                transition_id=RELEASE_440_TRANSITION_ID,
            )
        try:
            init()
        except MigrationGuardError:
            raise
        except Exception as exc:
            if backup_440 is not None:
                raise MigrationGuardError(
                    "Migrace databáze na verzi 4.4.0 selhala.\n\n"
                    "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                    "Obnovte data z předmigrační zálohy.\n\n"
                    f"Záloha: {backup_440}\n"
                    f"Detail: {exc}"
                ) from exc
            if backup_430 is not None:
                raise MigrationGuardError(
                    "Migrace databáze na verzi 4.3.0 selhala.\n\n"
                    "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                    "Obnovte data z předmigrační zálohy.\n\n"
                    f"Záloha: {backup_430}\n"
                    f"Detail: {exc}"
                ) from exc
            if backup_421 is not None:
                raise MigrationGuardError(
                    "Migrace databáze na verzi 4.2.1 selhala.\n\n"
                    "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                    "Obnovte data z předmigrační zálohy.\n\n"
                    f"Záloha: {backup_421}\n"
                    f"Detail: {exc}"
                ) from exc
            if backup_420 is None:
                raise
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.2.0 selhala.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {backup_420}\n"
                f"Detail: {exc}"
            ) from exc
        if backup_420 is not None and needs_release_420_schema(database_path):
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.2.0 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {backup_420}"
            )
        if backup_421 is not None and needs_release_421_schema(database_path):
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.2.1 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {backup_421}"
            )
        if (
            backup_420 is not None
            and backup_421 is None
            and needs_release_421_schema(database_path)
        ):
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.2.1 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {backup_420}"
            )
        if backup_430 is not None and needs_release_430_schema(database_path):
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.3.0 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {backup_430}"
            )
        if backup_440 is not None and needs_release_440_priprava(database_path):
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.4.0 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {backup_440}"
            )
        covered_backup = backup_440 or backup_430 or backup_421 or backup_420
        if (
            covered_backup is not None
            and backup_440 is None
            and needs_release_440_priprava(database_path)
        ):
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.4.0 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {covered_backup}"
            )
        covered_backup = backup_430 or backup_421 or backup_420
        if (
            covered_backup is not None
            and backup_430 is None
            and needs_release_430_schema(database_path)
        ):
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.3.0 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {covered_backup}"
            )
        if backup_420 is not None:
            mark_migration_complete(
                workspace_root,
                backup_path=backup_420,
                transition_id=RELEASE_420_TRANSITION_ID,
            )
        if backup_421 is not None:
            mark_migration_complete(
                workspace_root,
                backup_path=backup_421,
                transition_id=RELEASE_421_TRANSITION_ID,
            )
        elif backup_420 is not None and not needs_release_421_schema(database_path):
            mark_migration_complete(
                workspace_root,
                backup_path=backup_420,
                transition_id=RELEASE_421_TRANSITION_ID,
            )
        if backup_430 is not None:
            mark_migration_complete(
                workspace_root,
                backup_path=backup_430,
                transition_id=RELEASE_430_TRANSITION_ID,
            )
        elif backup_421 is not None and not needs_release_430_schema(database_path):
            mark_migration_complete(
                workspace_root,
                backup_path=backup_421,
                transition_id=RELEASE_430_TRANSITION_ID,
            )
        elif backup_420 is not None and not needs_release_430_schema(database_path):
            mark_migration_complete(
                workspace_root,
                backup_path=backup_420,
                transition_id=RELEASE_430_TRANSITION_ID,
            )
        # Hlavní přechod 4.4.0 se dokončí až po všech dílčích migracích startu.
        if backup_440 is not None:
            dokonceni_440["zaloha"] = backup_440
            dokonceni_440["oznacit"] = True
        elif backup_430 is not None and not needs_release_440_priprava(database_path):
            dokonceni_440["zaloha"] = backup_430
            dokonceni_440["oznacit"] = True
        elif backup_421 is not None and not needs_release_440_priprava(database_path):
            dokonceni_440["zaloha"] = backup_421
            dokonceni_440["oznacit"] = True
        elif backup_420 is not None and not needs_release_440_priprava(database_path):
            dokonceni_440["zaloha"] = backup_420
            dokonceni_440["oznacit"] = True

    # Čistá instalace / už migrovaná DB. Schéma 4.1.3 se u existující
    # databáze zálohuje ještě před initialize_database.
    # Databáze 4.1.3 dostane před sloupci 4.2.0 vlastní předmigrační zálohu.
    if not needs_legacy_upgrade_to_risk_registry(database_path):
        from moduly.nastaveni.sluzby.employee_central_413_schema_migration import (
            guard_employee_central_413_migration,
        )

        guard_employee_central_413_migration(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
            migrate=init_with_release_420_backup,
        )
        if (
            database_path.is_file()
            and sqlite_table_exists(database_path, LEGACY_MISSING_TABLE)
            and not is_transition_complete(workspace_root, transition_id)
        ):
            # DB už má Registr rizik (např. vývojová instance) – označit bez nové zálohy.
            mark_migration_complete(
                workspace_root, backup_path=None, transition_id=transition_id
            )
        result = PrepareDatabaseResult(
            migrated=False,
            pre_migration_backup_path=None,
            skipped_reason="no_legacy_upgrade_needed",
        )
    elif (
        is_transition_complete(workspace_root, transition_id)
        and not needs_legacy_upgrade_to_risk_registry(database_path)
    ):
        # Defenzivní větev (prakticky nedosažitelná po prvním if).
        init()
        result = PrepareDatabaseResult(
            migrated=False,
            pre_migration_backup_path=None,
            skipped_reason="transition_already_complete",
        )
    elif is_transition_complete(workspace_root, transition_id):
        # Marker hotovo, ale legacy tabulka stále chybí → znovu zálohovat a migrovat.
        result = _run_legacy_upgrade(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
            backups_dir=backups_dir,
            init=init,
            transition_id=transition_id,
        )
    else:
        result = _run_legacy_upgrade(
            workspace_root=workspace_root,
            database_path=database_path,
            settings_path=settings_path,
            backups_dir=backups_dir,
            init=init,
            transition_id=transition_id,
        )

    # Po create_all (nová instalace) dokončit marker AUDIT-SNAPSHOT-0.
    prepare_audit_snapshot_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_intro_schema_migration import (
        prepare_audit_intro_schema,
    )

    prepare_audit_intro_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_extraordinary_schema_migration import (
        prepare_audit_extraordinary_schema,
    )

    prepare_audit_extraordinary_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_extraordinary_2_schema_migration import (
        prepare_audit_extraordinary_2_schema,
    )

    prepare_audit_extraordinary_2_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_extraordinary_3_schema_migration import (
        prepare_audit_extraordinary_3_schema,
    )

    prepare_audit_extraordinary_3_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_conclusion_1_schema_migration import (
        prepare_audit_conclusion_1_schema,
    )

    prepare_audit_conclusion_1_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_lead_recommendation_1_schema_migration import (
        prepare_audit_lead_recommendation_1_schema,
    )

    prepare_audit_lead_recommendation_1_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_method_support_snapshot_1_schema_migration import (
        prepare_method_support_snapshot_1_schema,
    )

    prepare_method_support_snapshot_1_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.externi_audity.sluzby.external_audit_ea_0_schema_migration import (
        prepare_external_audit_ea_0_schema,
    )

    prepare_external_audit_ea_0_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.statni_dozor.sluzby.state_supervision_core_1_schema_migration import (
        prepare_state_supervision_core_1_schema,
    )

    prepare_state_supervision_core_1_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.statni_dozor.sluzby.state_supervision_documents_core_2c0_schema_migration import (
        prepare_state_supervision_documents_core_2c0_schema,
    )

    prepare_state_supervision_documents_core_2c0_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.statni_dozor.sluzby.state_supervision_timeline_core_3a0_schema_migration import (
        prepare_state_supervision_timeline_core_3a0_schema,
    )

    prepare_state_supervision_timeline_core_3a0_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.statni_dozor.sluzby.state_supervision_participants_core_3c0_schema_migration import (
        prepare_state_supervision_participants_core_3c0_schema,
    )

    prepare_state_supervision_participants_core_3c0_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.statni_dozor.sluzby.state_supervision_authority_catalog_core_8a0_schema_migration import (
        prepare_state_supervision_authority_catalog_core_8a0_schema,
    )

    prepare_state_supervision_authority_catalog_core_8a0_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.statni_dozor.sluzby.state_supervision_authority_selection_core_8a2_schema_migration import (
        prepare_state_supervision_authority_selection_core_8a2_schema,
    )

    prepare_state_supervision_authority_selection_core_8a2_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.nastaveni.sluzby.person_thp_separation_migration import (
        prepare_person_thp_separation,
    )

    prepare_person_thp_separation(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_proverky_section_note_schema_migration import (
        prepare_audit_proverky_section_note_schema,
    )

    prepare_audit_proverky_section_note_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_expected_end_2_schema_migration import (
        prepare_audit_expected_end_2_schema,
    )

    prepare_audit_expected_end_2_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.proverky.sluzby.inspection_expected_end_1_schema_migration import (
        prepare_inspection_expected_end_1_schema,
    )

    prepare_inspection_expected_end_1_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.statistiky.sluzby.historicka_uplnost_schema_migration import (
        prepare_historicka_uplnost_schema,
    )

    prepare_historicka_uplnost_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.proverky.sluzby.proverky_planned_section_summary_migration import (
        prepare_proverky_planned_section_summary_migration,
    )

    prepare_proverky_planned_section_summary_migration(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_method_support_backfill_service import (
        prepare_method_support_backfill,
    )

    t_ms = time.perf_counter()
    prepare_method_support_backfill(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )
    method_support_backfill_ms = (time.perf_counter() - t_ms) * 1000

    from moduly.audity.sluzby.audit_method_support_integrity_guard import (
        prepare_method_support_integrity_guard,
    )

    t_ms = time.perf_counter()
    prepare_method_support_integrity_guard(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )
    method_support_integrity_ms = (time.perf_counter() - t_ms) * 1000

    from moduly.audity.sluzby.audit_snapshot_backfill_service import (
        prepare_audit_snapshot_backfill,
    )
    from moduly.audity.sluzby.audit_snapshot_schema_migration import (
        schema_is_present as audit_snapshot_schema_present,
    )
    from moduly.audity.sluzby.audit_snapshot_scope_migration import (
        ensure_scope_column,
        prepare_audit_snapshot_scope_fix,
    )

    # Sloupec is_in_scope musí existovat před zápisem backfillu.
    if audit_snapshot_schema_present(database_path):
        ensure_scope_column(database_path)

    # Klasifikace is_in_scope před zapečetěním (NULL by zablokovalo seal).
    prepare_audit_snapshot_scope_fix(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    from moduly.audity.sluzby.audit_snapshot_integrity_service import (
        prepare_audit_snapshot_integrity_seal,
    )

    # AUDIT-SNAPSHOT-URGENT-1: DB-only zapečetění před backfill guardem (bez live JSON).
    prepare_audit_snapshot_integrity_seal(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    t_ms = time.perf_counter()
    prepare_audit_snapshot_backfill(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )
    snapshot_backfill_ms = (time.perf_counter() - t_ms) * 1000

    # Idempotentní doběh klasifikace po backfillu.
    prepare_audit_snapshot_scope_fix(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )
    logger.info(
        "upgrade_guard: method_support_backfill=%.0fms "
        "method_support_integrity=%.0fms snapshot_backfill=%.0fms",
        method_support_backfill_ms,
        method_support_integrity_ms,
        snapshot_backfill_ms,
    )

    from moduly.audity.sluzby.audit_manual_scope_2_schema_migration import (
        prepare_audit_manual_scope_2_schema,
    )

    prepare_audit_manual_scope_2_schema(
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )

    try:
        from moduly.pravni_pozadavky.sluzby.legal_opendata_baseline_service import (
            legal_opendata_baseline_service,
        )

        legal_opendata_baseline_service.apply_if_needed()
    except Exception:
        logger.exception("Open Data baseline RPP se nepodařilo dokončit")

    from core.database.database_initializer import run_kniha_urazu_release_4_3_1_updates

    run_kniha_urazu_release_4_3_1_updates()

    if is_migration_in_progress(workspace_root, RELEASE_440_TRANSITION_ID):
        if database_path.is_file() and needs_release_440_priprava(database_path):
            state = read_migration_state(workspace_root)
            backup = (state.get("in_progress") or {}).get("pre_migration_backup")
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.4.0 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {backup or '(nenalezena)'}"
            )
        state = read_migration_state(workspace_root)
        backup = (state.get("in_progress") or {}).get("pre_migration_backup")
        mark_migration_complete(
            workspace_root,
            backup_path=Path(backup) if backup else backup_440_early,
            transition_id=RELEASE_440_TRANSITION_ID,
        )
    elif dokonceni_440["oznacit"]:
        if database_path.is_file() and needs_release_440_priprava(database_path):
            raise MigrationGuardError(
                "Migrace databáze na verzi 4.4.0 schéma nedokončila.\n\n"
                "Další spuštění zálohu nepřepíše a v migraci nebude pokračovat. "
                "Obnovte data z předmigrační zálohy.\n\n"
                f"Záloha: {dokonceni_440['zaloha'] or '(nenalezena)'}"
            )
        zaloha_440 = dokonceni_440["zaloha"]
        mark_migration_complete(
            workspace_root,
            backup_path=zaloha_440 if isinstance(zaloha_440, Path) else None,
            transition_id=RELEASE_440_TRANSITION_ID,
        )
    return result


def _run_legacy_upgrade(
    *,
    workspace_root: Path,
    database_path: Path,
    settings_path: Path | None,
    backups_dir: Path,
    init: InitializeFn,
    transition_id: str,
) -> PrepareDatabaseResult:
    target = allocate_pre_migration_backup_path(
        backups_dir, transition_id=transition_id
    )
    backup_path = create_verified_pre_migration_backup(
        target_path=target,
        workspace_root=workspace_root,
        database_path=database_path,
        settings_path=settings_path,
    )
    mark_migration_in_progress(
        workspace_root, backup_path=backup_path, transition_id=transition_id
    )

    try:
        init()
    except Exception:
        # Marker zůstává – další start odmítne napůl migrovaný stav.
        raise

    mark_migration_complete(
        workspace_root, backup_path=backup_path, transition_id=transition_id
    )
    return PrepareDatabaseResult(
        migrated=True,
        pre_migration_backup_path=backup_path,
        skipped_reason=None,
    )
