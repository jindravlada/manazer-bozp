"""Novinky BOZP v úplné záloze instance. Jen dočasné workspace, bez ostrých dat."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from core.backup import (
    BACKUP_EXTENSION,
    BACKUP_WORKSPACE_ROOTS,
    METADATA_FILENAME,
    create_instance_backup,
    restore_instance_backup,
)
from core.backup.completeness import VERDICT_COMPLETE


def _workspace(root: Path, *, novinky: bool) -> tuple[Path, Path, Path]:
    workspace = root / "workspace"
    db_dir = workspace / "databaze"
    db_dir.mkdir(parents=True)
    db_path = db_dir / "manager_bozp.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, note TEXT)")
        conn.execute("INSERT INTO demo(note) VALUES ('novinky')")
        conn.commit()
    finally:
        conn.close()
    (workspace / "prilohy").mkdir()
    (workspace / "prilohy" / "a.txt").write_text("priloha", encoding="utf-8")
    for name in ("control_results", "ciselniky", "templates", "konfigurace", "zalohy"):
        (workspace / name).mkdir()
    settings = root / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    if novinky:
        _write_news(workspace / "novinky", marker="zaloha")
    return workspace, db_path, settings


def _write_news(folder: Path, *, marker: str) -> None:
    (folder / "current" / "prehledy").mkdir(parents=True)
    (folder / "previous" / "prehledy").mkdir(parents=True)
    (folder / "current" / "index.json").write_text(f'{{"marker":"{marker}"}}\n', encoding="utf-8")
    (folder / "current" / "prehledy" / "2026-W46.json").write_text(
        f'{{"week":"W46","marker":"{marker}"}}\n', encoding="utf-8"
    )
    (folder / "previous" / "index.json").write_text(
        f'{{"previous":"{marker}"}}\n', encoding="utf-8"
    )
    (folder / "stav.json").write_text(f'{{"sequence":1,"marker":"{marker}"}}\n', encoding="utf-8")
    (folder / "precteno.json").write_text(
        f'{{"weeks":["2026-W45"],"marker":"{marker}"}}\n', encoding="utf-8"
    )
    (folder / "automaticka-kontrola.json").write_text(
        f'{{"povoleno":true,"marker":"{marker}"}}\n', encoding="utf-8"
    )
    (folder / "rozlozeni.json").write_text(f'{{"sizes":[1,2],"marker":"{marker}"}}\n', encoding="utf-8")


def _paths(package: Path) -> set[str]:
    with zipfile.ZipFile(package, "r") as archive:
        return set(archive.namelist())


def test_novinky_is_a_backup_root() -> None:
    assert "novinky" in BACKUP_WORKSPACE_ROOTS
    assert "novinky" not in ("zalohy", "import", "logy", "export", "databaze")
    worker = (
        Path(__file__).resolve().parents[1]
        / "moduly/sprava_dat/sluzby/instance_backup_create_operation.py"
    ).read_text(encoding="utf-8")
    assert "include_dirs" not in worker


def test_backup_stores_the_whole_news_folder(tmp_path: Path) -> None:
    workspace, db_path, settings = _workspace(tmp_path, novinky=True)
    outside = tmp_path / "mimo.txt"
    outside.write_text("tajne", encoding="utf-8")
    (workspace / "novinky" / "current" / "odkaz.txt").symlink_to(outside)
    package = tmp_path / f"slozka{BACKUP_EXTENSION}"
    result = create_instance_backup(
        package,
        workspace_root=workspace,
        database_path=db_path,
        settings_path=settings,
    )
    assert result.coverage_verdict == VERDICT_COMPLETE
    assert result.unknown_workspace_roots == ()
    assert "novinky" in (result.metadata.included_workspace_roots or [])
    names = _paths(package)
    expected = {
        "workspace/novinky/current/index.json",
        "workspace/novinky/current/prehledy/2026-W46.json",
        "workspace/novinky/previous/index.json",
        "workspace/novinky/stav.json",
        "workspace/novinky/precteno.json",
        "workspace/novinky/automaticka-kontrola.json",
        "workspace/novinky/rozlozeni.json",
    }
    assert expected <= names
    assert "workspace/novinky/current/odkaz.txt" not in names
    with zipfile.ZipFile(package, "r") as archive:
        blob = archive.read(METADATA_FILENAME)
        raw = b"".join(archive.read(name) for name in sorted(expected))
    assert b"tajne" not in blob
    assert b"tajne" not in raw


def test_restore_replaces_news_and_drops_later_files(tmp_path: Path) -> None:
    workspace, db_path, settings = _workspace(tmp_path / "src", novinky=True)
    package = tmp_path / f"puvodni{BACKUP_EXTENSION}"
    create_instance_backup(
        package,
        workspace_root=workspace,
        database_path=db_path,
        settings_path=settings,
    )
    live, _, live_settings = _workspace(tmp_path / "live", novinky=False)
    _write_news(live / "novinky", marker="puvodni-live")
    later = live / "novinky" / "current" / "prehledy" / "2026-W99.json"
    later.write_text('{"week":"W99","marker":"po-zaloge"}\n', encoding="utf-8")
    (live / "novinky" / "previous" / "prehledy" / "navic.json").write_text(
        "pozdejsi\n", encoding="utf-8"
    )
    (live / "novinky" / "precteno.json").write_text(
        '{"weeks":["2026-W99"]}\n', encoding="utf-8"
    )

    result = restore_instance_backup(
        package, workspace_root=live, settings_path=live_settings
    )
    assert result.restored is True
    assert result.post_check_ok is True
    news = live / "novinky"
    assert (news / "current" / "index.json").read_text(encoding="utf-8") == '{"marker":"zaloha"}\n'
    assert (news / "current" / "prehledy" / "2026-W46.json").read_text(encoding="utf-8").startswith(
        '{"week":"W46"'
    )
    assert not later.exists()
    assert not (news / "previous" / "prehledy" / "navic.json").exists()
    assert "2026-W99" not in (news / "precteno.json").read_text(encoding="utf-8")
    assert "zaloha" in (news / "stav.json").read_text(encoding="utf-8")
    assert "zaloha" in (news / "automaticka-kontrola.json").read_text(encoding="utf-8")
    assert not any(path.name == "2026-W99.json" for path in news.rglob("*"))


def test_missing_news_folder_backups_and_restore_removes_later_data(tmp_path: Path) -> None:
    workspace, db_path, settings = _workspace(tmp_path / "src", novinky=False)
    assert not (workspace / "novinky").exists()
    package = tmp_path / f"bez{BACKUP_EXTENSION}"
    result = create_instance_backup(
        package,
        workspace_root=workspace,
        database_path=db_path,
        settings_path=settings,
    )
    assert result.coverage_verdict == VERDICT_COMPLETE
    assert result.unknown_workspace_roots == ()
    assert not any(name.startswith("workspace/novinky/") for name in _paths(package))

    live, _, live_settings = _workspace(tmp_path / "live", novinky=False)
    _write_news(live / "novinky", marker="test-po-zaloge")
    (live / "novinky" / "current" / "prehledy" / "2026-W99.json").write_text(
        "nemazat-by-merge\n", encoding="utf-8"
    )
    restore_instance_backup(package, workspace_root=live, settings_path=live_settings)
    assert not (live / "novinky").exists()
    assert (live / "prilohy" / "a.txt").read_text(encoding="utf-8") == "priloha"
    leftovers = [path for path in live.rglob("*") if "W99" in path.name or "test-po-zaloge" in path.name]
    assert leftovers == []


def test_older_package_without_news_still_restores(tmp_path: Path) -> None:
    workspace, db_path, settings = _workspace(tmp_path / "src", novinky=False)
    old_roots = tuple(name for name in BACKUP_WORKSPACE_ROOTS if name != "novinky")
    package = tmp_path / f"stary{BACKUP_EXTENSION}"
    result = create_instance_backup(
        package,
        workspace_root=workspace,
        database_path=db_path,
        settings_path=settings,
        include_dirs=old_roots,
    )
    assert "novinky" not in (result.metadata.included_workspace_roots or [])
    with zipfile.ZipFile(package, "r") as archive:
        meta = json.loads(archive.read(METADATA_FILENAME))
    assert "novinky" not in meta.get("included_workspace_roots", [])
    assert not any(name.startswith("workspace/novinky/") for name in _paths(package))

    live, _, live_settings = _workspace(tmp_path / "live", novinky=False)
    _write_news(live / "novinky", marker="po-starem-balicku")
    restored = restore_instance_backup(
        package, workspace_root=live, settings_path=live_settings
    )
    assert restored.restored is True
    assert restored.database_integrity == "ok"
    assert not (live / "novinky").exists()
    assert (live / "prilohy" / "a.txt").is_file()
