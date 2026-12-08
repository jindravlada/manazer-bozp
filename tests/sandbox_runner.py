"""Spouštěč testů v Bubblewrapu. Aplikaci neimportuje a data uživatele neotvírá."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import uuid
from pathlib import Path

from core.testing.isolation import (
    ENV_DATA_ROOT,
    ENV_REAL_DATA_ID,
    ENV_TEST_TMP,
    ENV_TESTING,
    TestIsolationError,
    account_home,
    conventional_user_data_dir,
    host_data_identity,
    user_data_mount_paths,
)

_NAME_PREFIX = "manazer-bozp-test-"
_NAME_RE = re.compile(rf"^{_NAME_PREFIX}[0-9]+-[0-9a-f]{{32}}$")
_BWRAP_ENV = "MANAZER_BOZP_BWRAP"


def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def work_parent() -> Path:
    override = os.environ.get(ENV_TEST_TMP)
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        return Path(os.path.realpath(path))
    return project_root() / ".test-tmp"


def assert_work_parent_safe(parent: Path) -> None:
    real_parent = Path(os.path.realpath(parent))
    user_data = Path(os.path.realpath(conventional_user_data_dir()))
    home = Path(os.path.realpath(account_home()))
    if real_parent == user_data or real_parent.is_relative_to(user_data):
        raise TestIsolationError(
            "Pracovní adresář testů nesmí ležet v uživatelských datech."
        )
    if real_parent in {Path(os.path.realpath("/")), home}:
        raise TestIsolationError(
            "Pracovní adresář testů nesmí být kořen souborového systému ani domov."
        )


def removal_is_allowed(work: Path, name: str, device: int, inode: int) -> bool:
    """True jen pro adresář založený tímto procesem, ne pro odkaz."""
    if work.name != name or _NAME_RE.fullmatch(name) is None:
        return False
    try:
        info = os.lstat(work)
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        return False
    if (info.st_dev, info.st_ino) != (device, inode):
        return False
    try:
        if Path(os.path.realpath(work)) != Path(os.path.abspath(work)):
            followed = os.stat(work)
            if (followed.st_dev, followed.st_ino) != (device, inode):
                return False
    except OSError:
        return False
    return True


def remove_owned_workdir(work: Path, name: str, device: int, inode: int) -> None:
    """Smaže jen vlastní adresář. Cizí adresář ani symbolický odkaz nemaže."""
    if not removal_is_allowed(work, name, device, inode):
        return
    flags = os.O_RDONLY | os.O_DIRECTORY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(work, flags)
    except OSError:
        return
    try:
        info = os.fstat(descriptor)
        if (info.st_dev, info.st_ino) != (device, inode) or not stat.S_ISDIR(
            info.st_mode
        ):
            return
    finally:
        os.close(descriptor)
    shutil.rmtree(work)


def _existing_mount_paths(paths: list[Path]) -> list[Path]:
    existing: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        if not path.exists() and not path.is_symlink():
            continue
        text = str(path)
        if text in seen:
            continue
        seen.add(text)
        existing.append(path)
    return existing


def _resolv_bind() -> list[str]:
    """Vrátí jen soubor DNS, pokud leží pod ``/run`` zakrytým tmpfs."""
    resolv = Path("/etc/resolv.conf")
    try:
        target = Path(os.path.realpath(resolv))
    except OSError:
        return []
    if not target.is_file() or not target.is_relative_to("/run"):
        return []
    args: list[str] = []
    current = Path("/")
    for part in target.parent.parts[1:]:
        current = current / part
        if current == Path("/run"):
            continue
        args.extend(["--dir", str(current)])
    args.extend(["--ro-bind", str(target), str(target)])
    return args


def sandbox_environment(data_identity: str) -> dict[str, str]:
    """Prostředí schránky. Hostitelské služby a cizí proměnné se nepředávají."""
    home = str(account_home())
    values = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": home,
        "TMPDIR": "/tmp",
        "TEMP": "/tmp",
        "TMP": "/tmp",
        "XDG_CACHE_HOME": "/tmp/cache",
        "XDG_CONFIG_HOME": "/tmp/config",
        "XDG_DATA_HOME": "/tmp/data-root",
        "XDG_RUNTIME_DIR": "/tmp/runtime",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "QT_QPA_PLATFORM": "offscreen",
        ENV_TESTING: "1",
        ENV_DATA_ROOT: "/tmp/data-root",
        ENV_REAL_DATA_ID: data_identity,
    }
    for key in ("LANG", "LC_ALL", "LC_CTYPE", "LANGUAGE", "PYTHONPATH", "VIRTUAL_ENV"):
        if os.environ.get(key):
            values[key] = os.environ[key]
    if "PYTHONUTF8" in os.environ:
        values["PYTHONUTF8"] = os.environ["PYTHONUTF8"]
    return values


def bwrap_argv(
    command: list[str],
    work: Path,
    protected_paths: list[Path],
    environment: dict[str, str],
    binary: str,
) -> list[str]:
    argv = [
        binary,
        "--unshare-user",
        "--unshare-pid",
        "--unshare-ipc",
        "--disable-userns",
        "--die-with-parent",
        "--clearenv",
        "--ro-bind",
        "/",
        "/",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/run",
        "--tmpfs",
        "/dev/shm",
    ]
    if Path("/var/tmp").exists():
        argv.extend(["--tmpfs", "/var/tmp"])
    argv.extend(_resolv_bind())
    argv.extend(["--tmpfs", "/tmp", "--bind", str(work), "/tmp"])
    for protected in _existing_mount_paths(protected_paths):
        argv.extend(["--tmpfs", str(protected)])
    argv.extend(["--chdir", str(project_root())])
    for key, value in environment.items():
        argv.extend(["--setenv", key, value])
    argv.append("--")
    argv.extend(command)
    return argv


def _prepare_work(work: Path) -> None:
    for name in ("data-root", "cache", "config", "runtime"):
        (work / name).mkdir(mode=0o700)


def _bwrap_binary() -> str:
    binary = os.environ.get(_BWRAP_ENV, "bwrap")
    if shutil.which(binary) or Path(binary).is_file():
        return binary
    raise TestIsolationError(
        "Bubblewrap není k dispozici, testy se nespouštějí. "
        "Podporované spuštění je: python -m tests"
    )


def _pytest_command(paths: list[str]) -> list[str]:
    """Pytest jen pro soubor v ``tests``. Přepínače volajícího se nepřebírají."""
    root = project_root().resolve()
    tests_dir = (root / "tests").resolve()
    if not paths:
        raise TestIsolationError(
            "Pytest se spouští jen se souborem v adresáři tests. "
            "Podporované spuštění je: python -m tests"
        )
    safe: list[str] = []
    for item in paths:
        if (
            item.startswith("-")
            or item.startswith("/")
            or "\\" in item
            or ".." in Path(item).parts
        ):
            raise TestIsolationError(
                "Pytest se spouští jen se souborem v adresáři tests. "
                "Podporované spuštění je: python -m tests"
            )
        candidate = (root / item).resolve()
        if (
            not candidate.is_relative_to(tests_dir)
            or candidate.suffix != ".py"
            or not candidate.is_file()
        ):
            raise TestIsolationError(
                "Pytest se spouští jen se souborem v adresáři tests. "
                "Podporované spuštění je: python -m tests"
            )
        safe.append(candidate.relative_to(root).as_posix())
    return [
        sys.executable,
        "-m",
        "pytest",
        *safe,
        "-q",
        "--tb=line",
        "-p",
        "no:cacheprovider",
    ]


def main(unittest_args: list[str]) -> int:
    if os.name == "nt" or sys.platform.startswith("win"):
        print(
            "Na Windows není izolace testovacího procesu k dispozici. "
            "Testy se nespouštějí.",
            file=sys.stderr,
        )
        return 1
    try:
        binary = _bwrap_binary()
        parent = work_parent()
        assert_work_parent_safe(parent)
    except TestIsolationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    parent.mkdir(parents=True, exist_ok=True)
    name = f"{_NAME_PREFIX}{os.getpid()}-{uuid.uuid4().hex}"
    work = parent / name
    os.mkdir(work, 0o700)
    info = os.lstat(work)
    try:
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            print("Pracovní adresář testu nelze bezpečně založit.", file=sys.stderr)
            return 1
        _prepare_work(work)
        protected = user_data_mount_paths()
        identity = host_data_identity()
        environment = sandbox_environment(identity)
        if unittest_args and unittest_args[0] == "pytest":
            command = _pytest_command(unittest_args[1:])
        else:
            command = [sys.executable, "-m", "unittest"]
            if unittest_args:
                command.extend(unittest_args)
            else:
                command.extend(["discover", "-s", "tests", "-t", str(project_root())])
        argv = bwrap_argv(command, work, protected, environment, binary)
        completed = subprocess.run(argv, close_fds=True)
        if completed.returncode != 0 and Path(binary).name != "bwrap":
            print(
                "Izolace Bubblewrap selhala, testy se nespustily.",
                file=sys.stderr,
            )
        return int(completed.returncode)
    except TestIsolationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        remove_owned_workdir(work, name, info.st_dev, info.st_ino)
