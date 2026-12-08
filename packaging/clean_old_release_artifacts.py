#!/usr/bin/env python3
"""Úklid artefaktů sestavení starého AppImage.

Maže jen pevně vyjmenované názvy v kořeni sestavení. Symbolický odkaz
odstraní jako odkaz a do jeho cíle nevstoupí. Adresář na jiném zařízení
nebo připojený souborový systém ponechá celé sestavení beze změny.
"""

from __future__ import annotations

import argparse
import errno
import os
import stat
import sys
import tempfile
from pathlib import Path

ALLOWED_ARTIFACTS = (
    "build",
    "dist",
    "AppDir",
    "squashfs-root",
    ".venv-oldlinux",
    "ManagerBOZP-oldlinux.AppImage",
)

_READ_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_READ_ENTRY = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC


class CleanupError(Exception):
    """Úklid by mohl zasáhnout mimo určený artefakt."""


def unescape_mountinfo(value: str) -> str:
    output: list[str] = []
    index = 0
    while index < len(value):
        if (
            value[index] == "\\"
            and index + 4 <= len(value)
            and value[index + 1 : index + 4].isdigit()
        ):
            output.append(chr(int(value[index + 1 : index + 4], 8)))
            index += 4
            continue
        output.append(value[index])
        index += 1
    return "".join(output)


def mount_points_from_mountinfo(text: str) -> set[str]:
    points: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        left, _separator, _right = line.partition(" - ")
        fields = left.split()
        if len(fields) < 5:
            continue
        points.add(unescape_mountinfo(fields[4]))
    return points


def read_mount_points(path: Path = Path("/proc/self/mountinfo")) -> set[str]:
    return mount_points_from_mountinfo(path.read_text(encoding="utf-8"))


def _contains_mount(path: Path, mounts: set[str]) -> bool:
    current = os.path.abspath(path)
    prefix = current + os.sep
    for mount in mounts:
        candidate = os.path.abspath(mount)
        if candidate == current or candidate.startswith(prefix):
            return True
    return False


def _validate_name(name: str) -> str:
    if name not in ALLOWED_ARTIFACTS:
        raise CleanupError(f"Název nepatří mezi sestavovací artefakty: {name}")
    return name


def _validate_root(root: Path) -> Path:
    if root.is_symlink():
        raise CleanupError("Kořen sestavení je symbolický odkaz.")
    if not root.is_dir():
        raise CleanupError("Kořen sestavení není adresář.")
    return root


def _validate_temp(path: Path) -> Path:
    if not path.is_absolute():
        raise CleanupError("Dočasný adresář musí mít absolutní cestu.")
    if path.is_symlink():
        raise CleanupError("Dočasný adresář je symbolický odkaz.")
    temp_root = Path(tempfile.gettempdir()).resolve()
    parent = path.parent.resolve()
    if parent != temp_root:
        raise CleanupError("Dočasný adresář není přímo v systémovém dočasném adresáři.")
    if path.resolve() == temp_root:
        raise CleanupError("Nelze smazat samotný systémový dočasný adresář.")
    return path


def _scan_directory(directory_fd: int, base_device: int, mounts: set[str], logical: Path) -> None:
    if _contains_mount(logical, mounts):
        raise CleanupError(f"Připojený souborový systém: {logical}")
    info = os.fstat(directory_fd)
    if info.st_dev != base_device:
        raise CleanupError(f"Jiný souborový systém: {logical}")
    for name in os.listdir(directory_fd):
        child_path = logical / name
        try:
            child_fd = os.open(name, _READ_ENTRY, dir_fd=directory_fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                continue
            raise
        try:
            child_info = os.fstat(child_fd)
            if stat.S_ISDIR(child_info.st_mode):
                _scan_directory(child_fd, base_device, mounts, child_path)
        finally:
            os.close(child_fd)


def _remove_directory(directory_fd: int, base_device: int, mounts: set[str], logical: Path) -> None:
    if _contains_mount(logical, mounts):
        raise CleanupError(f"Připojený souborový systém: {logical}")
    info = os.fstat(directory_fd)
    if info.st_dev != base_device:
        raise CleanupError(f"Jiný souborový systém: {logical}")
    for name in os.listdir(directory_fd):
        child_path = logical / name
        try:
            child_fd = os.open(name, _READ_ENTRY, dir_fd=directory_fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                os.unlink(name, dir_fd=directory_fd)
                continue
            raise
        try:
            child_info = os.fstat(child_fd)
            if stat.S_ISDIR(child_info.st_mode):
                _remove_directory(child_fd, base_device, mounts, child_path)
                os.rmdir(name, dir_fd=directory_fd)
                continue
        finally:
            os.close(child_fd)
        os.unlink(name, dir_fd=directory_fd)


def _scan_artifact(
    root_fd: int,
    root: Path,
    name: str,
    base_device: int,
    mounts: set[str],
) -> str:
    path = root / name
    if not os.path.lexists(path):
        return "missing"
    if path.is_symlink():
        return "symlink"
    try:
        descriptor = os.open(name, _READ_ENTRY, dir_fd=root_fd)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return "symlink"
        raise
    try:
        info = os.fstat(descriptor)
        if info.st_dev != base_device or _contains_mount(path, mounts):
            raise CleanupError(f"Artefakt {name} je připojený souborový systém.")
        if stat.S_ISDIR(info.st_mode):
            _scan_directory(descriptor, base_device, mounts, path)
            return "directory"
        return "file"
    finally:
        os.close(descriptor)


def _remove_artifact(root_fd: int, root: Path, name: str, kind: str, base_device: int, mounts: set[str]) -> None:
    if kind == "missing":
        return
    if kind == "symlink":
        os.unlink(name, dir_fd=root_fd)
        return
    descriptor = os.open(name, _READ_ENTRY, dir_fd=root_fd)
    try:
        info = os.fstat(descriptor)
        if info.st_dev != base_device or _contains_mount(root / name, mounts):
            raise CleanupError(f"Artefakt {name} je připojený souborový systém.")
        if kind == "directory":
            _remove_directory(descriptor, base_device, mounts, root / name)
            os.rmdir(name, dir_fd=root_fd)
            return
    finally:
        os.close(descriptor)
    os.unlink(name, dir_fd=root_fd)


def _scan_temp(path: Path, mounts: set[str]) -> int:
    path = _validate_temp(path)
    if not os.path.lexists(path):
        return -1
    if path.is_symlink():
        raise CleanupError("Dočasný adresář je symbolický odkaz.")
    descriptor = os.open(path, _READ_DIR)
    try:
        info = os.fstat(descriptor)
        parent_device = path.parent.stat().st_dev
        if info.st_dev != parent_device or _contains_mount(path, mounts):
            raise CleanupError(f"Dočasný adresář je připojený souborový systém: {path}")
        _scan_directory(descriptor, info.st_dev, mounts, path)
        return info.st_dev
    finally:
        os.close(descriptor)


def _remove_temp(path: Path, base_device: int, mounts: set[str]) -> None:
    if not os.path.lexists(path):
        return
    descriptor = os.open(path, _READ_DIR)
    try:
        _remove_directory(descriptor, base_device, mounts, path)
    finally:
        os.close(descriptor)
    os.rmdir(path)


def clean_artifacts(
    root: Path,
    *,
    only: tuple[str, ...] | None = None,
    temps: tuple[Path, ...] = (),
    mounts: set[str] | None = None,
) -> None:
    root = _validate_root(root)
    names = ALLOWED_ARTIFACTS if not only else tuple(_validate_name(name) for name in only)
    mount_points = read_mount_points() if mounts is None else set(mounts)
    root_fd = os.open(root, _READ_DIR)
    try:
        base_device = os.fstat(root_fd).st_dev
        kinds = [
            (name, _scan_artifact(root_fd, root, name, base_device, mount_points))
            for name in names
        ]
        temp_devices = [(path, _scan_temp(path, mount_points)) for path in temps]
        for name, kind in kinds:
            _remove_artifact(root_fd, root, name, kind, base_device, mount_points)
        for path, device in temp_devices:
            if device >= 0:
                _remove_temp(path, device, mount_points)
    finally:
        os.close(root_fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bezpečný úklid artefaktů sestavení starého AppImage.")
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--temp", action="append", default=[], type=Path)
    args = parser.parse_args(argv)
    try:
        clean_artifacts(
            args.root,
            only=tuple(args.only) or None,
            temps=tuple(args.temp),
        )
    except CleanupError as exc:
        print(f"CHYBA: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
