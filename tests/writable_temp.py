"""Zapisovatelný dočasný adresář pro testy uvnitř izolace.

Projektový strom, včetně ``.test-tmp`` na původní cestě, zůstává ve schránce
jen pro čtení. Adresář vzniká pod dočasným úložištěm procesu. Spouštěč ho
navazuje na pracovní adresář daného běhu a po skončení ho smaže s ním.
"""

from __future__ import annotations

import os
import re
import stat
import tempfile
from pathlib import Path

from core.testing.isolation import (
    SUPPORTED_LAUNCH,
    TestIsolationError,
    account_home,
    conventional_user_data_dir,
)

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _fail(message: str) -> TestIsolationError:
    return TestIsolationError(
        f"{message} Podporované spuštění je: {SUPPORTED_LAUNCH}"
    )


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _reject_protected(path: Path) -> None:
    try:
        real = Path(os.path.realpath(path))
        project = Path(os.path.realpath(_project_root()))
        user_data = Path(os.path.realpath(conventional_user_data_dir()))
        home = Path(os.path.realpath(account_home()))
    except OSError as exc:
        raise _fail("Dočasný adresář testu nelze ověřit.") from exc
    if real == project or real.is_relative_to(project):
        raise _fail("Dočasný adresář testu nesmí ležet v adresáři projektu.")
    if real == user_data or real.is_relative_to(user_data):
        raise _fail("Dočasný adresář testu nesmí ležet v uživatelských datech.")
    if real in {Path(os.path.realpath("/")), home}:
        raise _fail(
            "Dočasný adresář testu nesmí být kořen souborového systému ani domov."
        )


def _assert_real_directory(path: Path) -> None:
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise _fail("Dočasný adresář testu nelze ověřit.") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise _fail("Dočasný adresář testu nesmí být symbolický odkaz.")


def writable_test_directory(name: str) -> Path:
    """Vrátí zapisovatelný adresář ``name`` mimo projekt i uživatelská data."""
    if _NAME_RE.fullmatch(name) is None:
        raise _fail("Neplatný název dočasného adresáře testu.")
    base = Path(tempfile.gettempdir())
    parent = base / "manazer-bozp-tests"
    target = parent / name
    _reject_protected(parent)
    _reject_protected(target)
    try:
        parent.mkdir(mode=0o700, exist_ok=True)
    except OSError as exc:
        raise _fail("Zapisovatelný dočasný adresář testu nelze založit.") from exc
    _assert_real_directory(parent)
    _reject_protected(parent)
    try:
        target.mkdir(mode=0o700, exist_ok=True)
    except OSError as exc:
        raise _fail("Zapisovatelný dočasný adresář testu nelze založit.") from exc
    _assert_real_directory(target)
    _reject_protected(target)
    return target
