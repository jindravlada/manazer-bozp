"""Úplná záloha před jednorázovými datovými kroky verze 4.3.1.

Schéma se nemění, proto předmigrační záloha v tomto kroku nevzniká. Existující
data se přesto zálohují celá, včetně příloh, a záloha se ověří dřív, než se
první údaj změní. Nová databáze bez historických dat se nezálohuje. Další
spuštění už ověřenou zálohu nezakládá znovu a starší soubory nepřepisuje.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from core.backup.constants import BACKUP_EXTENSION
from core.backup.package_create import InstanceBackupError
from core.backup.package_integrity import inspect_backup_integrity
from core.backup.safety_backup import create_verified_application_safety_backup
from core.database.upgrade_guard import (
    MigrationGuardError,
    read_migration_state,
    write_migration_state,
)

RELEASE_431_UPDATE_BACKUP_PREFIX = "pred-aktualizaci-4.3.1"
RELEASE_431_UPDATE_BACKUP_STATE_KEY = "release_4_3_1_update_backup"

# Katalogy a výchozí číselníky se sem nepočítají. Řádek v některé z těchto
# tabulek, nebo soubor ve složce příloh, znamená existující uživatelská data.
_HISTORICAL_USER_TABLES = (
    "accidents",
    "accident_investigations",
    "accident_dpn_periods",
    "accident_hospitalizations",
    "accident_dpn_record_updates",
    "accident_dpn_care_returns",
    "accident_dpn_care_shared",
    "accident_dpn_sickness_sends",
    "accident_record_versions",
    "accident_record_version_reasons",
    "accident_record_obligations",
    "tasks",
    "employers",
    "persons",
    "workplaces",
    "thp_workers",
    "attachments",
    "audits",
    "bozp_inspections",
    "meetings",
    "periodic_activities",
    "controls",
    "mu_investigations",
    "ozo_contracts",
    "findings",
    "yearly_plan_items",
    "bozp_coordinations",
    "hazard_identifications",
    "supplier_risk_companies",
    "test_employees",
    "nemoci_souvisejici_s_praci",
    "nemoc_dpn_obdobi",
    # Vestavěný profil je katalog v každé databázi, proto statisticke_profily nejsou v seznamu.
    "statisticke_mesicni_vstupy",
    "statisticke_rocni_cile",
    "statisticke_vekove_kategorie",
    "statisticke_kategorie_delky_zamestnani",
    "statisticke_nastaveni",
    "historicke_importni_davky",
    "historicke_pracovni_urazy",
    "historicke_uraz_dpn_obdobi",
    "historicke_uraz_hospitalizace",
    "historicke_souhrnne_udaje",
    "historicke_statisticke_vstupy",
    "historicka_uplnost_evidence",
)

_CREATE_FAILED = (
    "Před aktualizací dat verze 4.3.1 se nepodařilo vytvořit úplnou zálohu. "
    "Přepočet lhůt a dokončení úkolu Ověřit druh pracovního úrazu neproběhly "
    "a příznaky jejich dokončení se nezapsaly."
)
_VERIFY_FAILED = (
    "Před aktualizací dat verze 4.3.1 se nepodařilo ověřit úplnou zálohu. "
    "Přepočet lhůt a dokončení úkolu Ověřit druh pracovního úrazu neproběhly "
    "a příznaky jejich dokončení se nezapsaly."
)
_RESUME_VERIFY_FAILED = (
    "Úplnou zálohu před aktualizací dat verze 4.3.1 se nepodařilo znovu ověřit. "
    "Přepočet lhůt a dokončení úkolu Ověřit druh pracovního úrazu nepokračují "
    "a chybějící příznaky dokončení se nezapsaly."
)
_MISSING_AFTER_PARTIAL = (
    "Úplná záloha před aktualizací dat verze 4.3.1 chybí. "
    "Aktualizace nepokračuje, aby se zbývající údaje dál neměnily."
)
_RECORD_FAILED = (
    "Úplná záloha před aktualizací dat verze 4.3.1 vznikla, ale nepodařilo se "
    "uložit její záznam. Přepočet lhůt a dokončení úkolu Ověřit druh pracovního "
    "úrazu neproběhly a příznaky jejich dokončení se nezapsaly."
)


class Release431UpdateBackupError(MigrationGuardError):
    """Záloha před kroky 4.3.1 chybí nebo neprošla kontrolou."""


def ensure_release_4_3_1_update_backup() -> Path | None:
    """Vrátí ověřenou zálohu, nebo ``None``, když záloha není potřeba.

    Při chybě vytvoření, ověření nebo chybějící záloze po částečné aktualizaci
    vyvolá ``Release431UpdateBackupError`` a nic v databázi nezmění.
    """
    from core.database.database_initializer import (
        REPORTING_CZECH_WORKDAY_MIGRATION,
        VERIFY_KIND_SHORT_DPN_MIGRATION,
    )
    from core.services.storage_service import storage_service

    storage_service.ensure_structure()
    database_path = storage_service.database_path
    flags = (
        REPORTING_CZECH_WORKDAY_MIGRATION,
        VERIFY_KIND_SHORT_DPN_MIGRATION,
    )
    applied = {name: _flag_applied(database_path, name) for name in flags}
    if all(applied.values()):
        return None
    if not _has_historical_user_data(database_path, storage_service.attachments_dir):
        return None

    workspace = storage_service.base
    backups_dir = storage_service.backups_dir
    partial = any(applied.values())
    recorded = _recorded_backup(workspace)
    if recorded is not None:
        if not _is_owned_backup(recorded, backups_dir):
            if partial:
                raise Release431UpdateBackupError(
                    f"{_MISSING_AFTER_PARTIAL}\n\nZáloha: {recorded}"
                )
        else:
            _require_verified(recorded, resume=True)
            return recorded

    existing = _verified_candidate(backups_dir)
    if existing is not None:
        _remember(workspace, existing)
        return existing
    if partial:
        raise Release431UpdateBackupError(_MISSING_AFTER_PARTIAL)

    try:
        path, _manifest = create_verified_application_safety_backup(
            filename_prefix=RELEASE_431_UPDATE_BACKUP_PREFIX,
            blocked_operation=(
                "Přepočet lhůt a dokončení úkolu Ověřit druh pracovního úrazu "
                "nebyly spuštěny."
            ),
            backups_dir=backups_dir,
        )
    except ValueError as exc:
        message = _VERIFY_FAILED if "ověřit" in str(exc) else _CREATE_FAILED
        raise Release431UpdateBackupError(f"{message}\n\n{exc}") from exc
    except InstanceBackupError as exc:
        raise Release431UpdateBackupError(f"{_CREATE_FAILED}\n\n{exc}") from exc

    if not _is_owned_backup(path, backups_dir):
        raise Release431UpdateBackupError(
            f"{_VERIFY_FAILED}\n\nZáloha: {path}"
        )
    _remember(workspace, path)
    return path


def _flag_applied(database_path: Path, name: str) -> bool:
    if not database_path.is_file():
        return False
    connection = sqlite3.connect(f"file:{database_path.resolve()}?mode=ro", uri=True)
    try:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            ("data_migration_flags",),
        ).fetchone()
        if table is None:
            return False
        row = connection.execute(
            "SELECT 1 FROM data_migration_flags WHERE name = ?",
            (name,),
        ).fetchone()
        return row is not None
    finally:
        connection.close()


def _has_historical_user_data(database_path: Path, attachments_dir: Path) -> bool:
    if _attachments_have_files(attachments_dir):
        return True
    if not database_path.is_file():
        return False
    connection = sqlite3.connect(f"file:{database_path.resolve()}?mode=ro", uri=True)
    try:
        for table in _HISTORICAL_USER_TABLES:
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            ).fetchone()
            if exists is None:
                continue
            row = connection.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone()
            if row is not None:
                return True
        return False
    finally:
        connection.close()


def _attachments_have_files(root: Path) -> bool:
    if not root.is_dir():
        return False
    for _dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        if filenames:
            return True
    return False


def _recorded_backup(workspace: Path) -> Path | None:
    state = read_migration_state(workspace)
    raw = state.get(RELEASE_431_UPDATE_BACKUP_STATE_KEY)
    if not isinstance(raw, str) or not raw.strip():
        return None
    return Path(raw)


def _is_owned_backup(path: Path, backups_dir: Path) -> bool:
    try:
        if path.is_symlink() or not path.is_file():
            return False
        resolved = path.resolve()
        resolved.relative_to(backups_dir.resolve())
    except (OSError, ValueError):
        return False
    name = path.name
    return name.startswith(
        f"{RELEASE_431_UPDATE_BACKUP_PREFIX}-"
    ) and name.endswith(BACKUP_EXTENSION)


def _verified_candidate(backups_dir: Path) -> Path | None:
    if not backups_dir.is_dir():
        return None
    candidates = sorted(
        (
            path
            for path in backups_dir.glob(
                f"{RELEASE_431_UPDATE_BACKUP_PREFIX}-*{BACKUP_EXTENSION}"
            )
            if _is_owned_backup(path, backups_dir)
        ),
        key=lambda path: path.name,
    )
    if not candidates:
        return None
    oldest = candidates[0]
    _require_verified(oldest, resume=True)
    return oldest


def _require_verified(path: Path, *, resume: bool) -> None:
    report = inspect_backup_integrity(path)
    if report.ok:
        return
    details = "; ".join(issue.message for issue in report.issues[:5])
    lead = _RESUME_VERIFY_FAILED if resume else _VERIFY_FAILED
    raise Release431UpdateBackupError(
        f"{lead}\n\nZáloha: {path}\n{details or report.status}"
    )


def _remember(workspace: Path, backup: Path) -> None:
    state = read_migration_state(workspace)
    state[RELEASE_431_UPDATE_BACKUP_STATE_KEY] = str(backup.resolve())
    try:
        write_migration_state(workspace, state)
    except OSError as exc:
        raise Release431UpdateBackupError(f"{_RECORD_FAILED}\n\nZáloha: {backup}") from exc
