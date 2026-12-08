"""Otisk uživatelské databáze pro obal regrese.

Cesta jde přes ``conventional_user_data_dir`` a stejné umístění souboru,
jaké používá ``StorageService``. Modul soubor jen čte a adresáře nezakládá.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

if __name__ == "__main__" and __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.testing.isolation import conventional_user_data_dir


DATABASE_DIR = "databaze"
DATABASE_NAME = "manager_bozp.db"
_STAT = re.compile(r"\d+ \d+ \d+ \d+")
_SHA = re.compile(r"[0-9a-f]{64}")


class FingerprintError(Exception):
    """Otisk nelze přečíst."""


@dataclass(frozen=True)
class Fingerprint:
    device: int
    inode: int
    size: int
    mtime: int
    sha256: str

    def stat_text(self) -> str:
        return f"{self.device} {self.inode} {self.size} {self.mtime}"

    def text(self) -> str:
        return f"{self.stat_text()}\n{self.sha256}\n"


def user_database_path() -> Path:
    """Skutečná databáze účtu, bez ohledu na přesměrované ``HOME``."""
    return conventional_user_data_dir() / DATABASE_DIR / DATABASE_NAME


def read_fingerprint(path: Path) -> Fingerprint:
    """Přečte otisk běžného souboru. Chybějící i nečitelný soubor selže."""
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise FingerprintError("soubor") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise FingerprintError("soubor")
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise FingerprintError("cteni") from exc
    return Fingerprint(
        info.st_dev,
        info.st_ino,
        info.st_size,
        int(info.st_mtime),
        digest.hexdigest(),
    )


def load_fingerprint(text: str) -> Fingerprint:
    """Načte dříve uložený otisk. Neúplný záznam selže."""
    lines = text.splitlines()
    if len(lines) != 2 or _STAT.fullmatch(lines[0]) is None or _SHA.fullmatch(lines[1]) is None:
        raise FingerprintError("zaznam")
    device, inode, size, mtime = (int(part) for part in lines[0].split())
    return Fingerprint(device, inode, size, mtime, lines[1])


def compare(start: Fingerprint | None, end: Fingerprint | None) -> str:
    """Chybějící otisk není shoda, ani když chybí oba."""
    if start is None:
        return "nespustit"
    if end is None:
        return "bezpecnost"
    if start != end:
        return "rozdil"
    return "shoda"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    read = sub.add_parser("cti")
    read.add_argument("--soubor", type=Path)
    read.add_argument("--vystup", type=Path, required=True)
    check = sub.add_parser("porovnej")
    check.add_argument("--vychozi", type=Path, required=True)
    check.add_argument("--soubor", type=Path)
    check.add_argument("--vystup", type=Path)
    args = parser.parse_args(argv)
    if args.command == "cti":
        return _read_command(args.soubor, args.vystup)
    return _compare_command(args.vychozi, args.soubor, args.vystup)


def _database(path: Path | None) -> Path:
    return user_database_path() if path is None else path


def _read_command(path: Path | None, output: Path) -> int:
    try:
        fingerprint = read_fingerprint(_database(path))
    except FingerprintError as exc:
        print("otisk_stav: nespustit", file=sys.stderr)
        print(f"otisk_duvod: {exc}", file=sys.stderr)
        return 3
    output.write_text(fingerprint.text(), encoding="utf-8")
    print(fingerprint.stat_text())
    print(fingerprint.sha256)
    return 0


def _compare_command(saved: Path, path: Path | None, output: Path | None) -> int:
    try:
        start = load_fingerprint(saved.read_text(encoding="utf-8"))
    except (OSError, FingerprintError):
        start = None
    try:
        end = read_fingerprint(_database(path)) if start is not None else None
    except FingerprintError:
        end = None
    verdict = compare(start, end)
    lines = [
        f"otisk_vychozi: {start.stat_text() if start is not None else 'neprecten'}",
        f"otisk_sha_vychozi: {start.sha256 if start is not None else 'neprecten'}",
        f"otisk_konec: {end.stat_text() if end is not None else 'neprecten'}",
        f"otisk_sha_konec: {end.sha256 if end is not None else 'neprecten'}",
        f"otisk_shoda: {'ano' if verdict == 'shoda' else 'ne'}",
        f"otisk_stav: {verdict}",
    ]
    text = "\n".join(lines) + "\n"
    if output is not None:
        output.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return {"shoda": 0, "rozdil": 1, "bezpecnost": 2, "nespustit": 3}[verdict]


if __name__ == "__main__":
    sys.exit(main())
