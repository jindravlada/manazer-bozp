"""Rozhodnutí, kam smí testovací proces uložit data.

Bubblewrap se odsud nespouští a není závislostí aplikace. Spouštěč testů
jen předá prostředí, ve kterém tato pravidla projdou. Když neprojdou,
úložiště se nezaloží.
"""

from __future__ import annotations

import os
import platform
import re
import stat
import sys
from collections.abc import Mapping
from pathlib import Path

APP_NAME = "manazer-bozp"
ENV_TESTING = "MANAZER_BOZP_TESTING"
ENV_DATA_ROOT = "MANAZER_BOZP_DATA_ROOT"
ENV_REAL_DATA_ID = "MANAZER_BOZP_REAL_DATA_ID"
ENV_TEST_TMP = "MANAZER_BOZP_TEST_TMP"
SUPPORTED_LAUNCH = "python -m tests"

_ESCAPE = re.compile(r"\\([0-7]{3})")


class TestIsolationError(RuntimeError):
    """Test by sáhl na data bez prokázané izolace procesu."""


class Mount:
    """Jeden záznam z ``/proc/self/mountinfo``."""

    def __init__(self, point: str, fstype: str, readonly: bool) -> None:
        self.point = point
        self.fstype = fstype
        self.readonly = readonly


def _fail(message: str) -> TestIsolationError:
    return TestIsolationError(
        f"{message} Podporované spuštění je: {SUPPORTED_LAUNCH}"
    )


def _module_invocation(argv0: str) -> str | None:
    """Vrátí modul z ``python -m modul`` (Python 3.14 dává tento text do argv[0])."""
    marker = " -m "
    if marker not in argv0:
        return None
    return argv0.rsplit(marker, 1)[1].strip()


def launch_is_runner(argv: list[str] | None = None) -> bool:
    """True jen pro proces ``python -m tests``, ještě před Bubblewrapem."""
    args = sys.argv if argv is None else argv
    if not args:
        return False
    if _module_invocation(args[0]) == "tests":
        return True
    path = Path(args[0])
    return path.name == "__main__.py" and path.parent.name == "tests"


def launch_is_test(
    argv: list[str] | None = None,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Signál testovacího spuštění. Načtený modul ``unittest`` jím není."""
    env = os.environ if environ is None else environ
    args = sys.argv if argv is None else argv
    if env.get(ENV_TESTING) == "1":
        return True
    if not args:
        return False
    module = _module_invocation(args[0]) or ""
    if module in {"unittest", "pytest"} or module.startswith(("unittest ", "pytest ")):
        return True
    program = Path(args[0])
    if program.name == "__main__.py" and program.parent.name in {"unittest", "pytest"}:
        return True
    if program.name in {"pytest", "py.test"}:
        return True
    if program.name.startswith("test_") and program.suffix == ".py":
        return program.parent.name == "tests"
    return False


def production_storage_base() -> Path:
    """Stejná cesta jako dosud při běžném spuštění aplikace."""
    if platform.system() == "Windows":
        return Path(os.environ["LOCALAPPDATA"]) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def account_home() -> Path:
    """Domovský adresář účtu ze systémové databáze, ne z ``HOME``."""
    import pwd

    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def conventional_user_data_dir() -> Path:
    """Skutečné umístění dat uživatele, nezávislé na přesměrování v testu."""
    if platform.system() == "Windows":
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise _fail("Nelze určit místní datový adresář Windows.")
        return Path(local) / APP_NAME
    return account_home() / ".local" / "share" / APP_NAME


def user_data_mount_paths() -> list[Path]:
    """Logická cesta dat a její kanonický cíl, pokud se liší."""
    logical = conventional_user_data_dir()
    paths = [logical]
    canonical = Path(os.path.realpath(logical))
    if canonical != logical:
        paths.append(canonical)
    return paths


def host_data_identity(path: Path | None = None) -> str:
    """Identita ``zařízení:inode`` existujícího adresáře, jinak ``-``."""
    target = conventional_user_data_dir() if path is None else path
    try:
        info = os.stat(target)
    except OSError:
        return "-"
    if not stat.S_ISDIR(info.st_mode):
        return "-"
    return f"{info.st_dev}:{info.st_ino}"


def _unescape_mount(value: str) -> str:
    return _ESCAPE.sub(lambda match: chr(int(match.group(1), 8)), value)


def parse_mountinfo(text: str) -> list[Mount]:
    mounts: list[Mount] = []
    for line in text.splitlines():
        if " - " not in line:
            continue
        left, right = line.split(" - ", 1)
        left_fields = left.split()
        right_fields = right.split()
        if len(left_fields) < 6 or not right_fields:
            continue
        options = left_fields[5].split(",")
        mounts.append(
            Mount(
                point=_unescape_mount(left_fields[4]),
                fstype=right_fields[0],
                readonly="ro" in options,
            )
        )
    return mounts


def _covers(path: str, point: str) -> bool:
    if point == "/":
        return path.startswith("/")
    return path == point or path.startswith(point + "/")


def covering_mount(path: Path, mounts: list[Mount]) -> Mount | None:
    """Vrátí připojení, které cesta skutečně vidí.

    Pozdější záznam se stejným nebo bližším bodem překryje starší.
    Pozdější předek zakryje i delší dřívější bod.
    """
    text = os.path.abspath(path)
    best: Mount | None = None
    for mount in mounts:
        if not _covers(text, mount.point):
            continue
        if best is None or len(mount.point) >= len(best.point) or _covers(
            best.point, mount.point
        ):
            best = mount
    return best


def filesystem_isolation_failure(
    mounts: list[Mount],
    data_path: Path,
    host_id: str,
    seen_id: str | None,
    data_exists: bool,
) -> str | None:
    """Důvod odmítnutí izolace souborů, nebo None.

    Zakrytí datového adresáře pomocí tmpfs a souborový systém jen pro
    čtení jsou hlavní důkaz. Shoda zařízení a inode je doplňková pojistka.
    """
    if not host_id:
        return "Chybí doplňková identita chráněného datového adresáře."
    root = covering_mount(Path("/"), mounts)
    if root is None or not root.readonly:
        return "Kořen souborového systému ve schránce není jen pro čtení."
    covered = covering_mount(data_path, mounts)
    if data_exists:
        if covered is None or covered.fstype != "tmpfs":
            return "Chráněný datový adresář není ve schránce nepřístupný."
        if host_id != "-" and seen_id == host_id:
            return "Skutečný datový adresář je ve schránce stále dostupný."
        return None
    if covered is None or not covered.readonly:
        return "Chráněný datový adresář by šlo ve schránce vytvořit."
    return None


def sandbox_pid1_is_bwrap() -> bool:
    """True, když proces vidí Bubblewrap jako PID 1 své schránky."""
    try:
        raw = Path("/proc/1/cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    if not raw or not raw[0]:
        return False
    return Path(raw[0].decode(errors="replace")).name == "bwrap"


def sandbox_parent_is_bwrap() -> bool:
    """Přímý potomek Bubblewrapu v jeho PID prostoru."""
    return os.getppid() == 1 and sandbox_pid1_is_bwrap()


def _nested_launch_is_unsupported(argv: list[str] | None = None) -> bool:
    """Nové ``python -m unittest``, ``python -m pytest`` nebo ``tests/test_*.py`` z podprocesu."""
    args = sys.argv if argv is None else argv
    if not args:
        return False
    module = _module_invocation(args[0]) or ""
    if module in {"unittest", "pytest"} or module.startswith(("unittest ", "pytest ")):
        return True
    program = Path(args[0])
    if program.name == "__main__.py" and program.parent.name in {"unittest", "pytest"}:
        return True
    if program.name in {"pytest", "py.test"}:
        return True
    return (
        program.name.startswith("test_")
        and program.suffix == ".py"
        and program.parent.name == "tests"
    )


def _seen_identity(path: Path) -> tuple[str | None, bool]:
    try:
        info = os.stat(path)
    except OSError:
        return None, False
    if not stat.S_ISDIR(info.st_mode):
        return None, True
    return f"{info.st_dev}:{info.st_ino}", True


def assert_process_isolated() -> None:
    """Ověří schránku dřív, než se založí jakýkoli datový adresář."""
    if platform.system() == "Windows" or os.name == "nt":
        raise _fail("Na Windows není izolace testovacího procesu k dispozici.")
    if not sandbox_pid1_is_bwrap():
        raise _fail("Proces testu neběží v izolaci Bubblewrap.")
    if os.getppid() != 1 and _nested_launch_is_unsupported():
        raise _fail("Proces testu neběží v izolaci Bubblewrap.")
    data_path = conventional_user_data_dir()
    try:
        mounts = parse_mountinfo(Path("/proc/self/mountinfo").read_text(encoding="utf-8"))
    except OSError as exc:
        raise _fail("Nelze přečíst připojené souborové systémy schránky.") from exc
    seen_id, data_exists = _seen_identity(data_path)
    reason = filesystem_isolation_failure(
        mounts,
        data_path,
        os.environ.get(ENV_REAL_DATA_ID, ""),
        seen_id,
        data_exists,
    )
    if reason:
        raise _fail(reason)


def _is_symlink(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(info.st_mode)


def _same_or_nested(left: Path, right: Path) -> bool:
    if left == right:
        return True
    return left.is_relative_to(right) or right.is_relative_to(left)


def assert_storage_target_allowed(base: Path) -> None:
    """Odmítne skutečná uživatelská data, včetně cesty přes symbolický odkaz."""
    if _is_symlink(base):
        raise _fail("Kořen dat testu nesmí být symbolický odkaz.")
    try:
        real = Path(os.path.realpath(base))
        conventional = Path(os.path.realpath(conventional_user_data_dir()))
    except OSError as exc:
        raise _fail("Cestu dat testu nelze ověřit.") from exc
    if _same_or_nested(real, conventional):
        raise _fail("Test nesmí používat skutečný uživatelský datový adresář.")
    host_id = os.environ.get(ENV_REAL_DATA_ID, "")
    if host_id and host_id != "-":
        seen_id, _exists = _seen_identity(real)
        if seen_id is not None and seen_id == host_id:
            raise _fail(
                "Cesta dat testu má identitu skutečného uživatelského adresáře."
            )


def _redirected_posix_base() -> Path | None:
    """Vlastní dočasný domov testu, pokud se liší od domova účtu."""
    try:
        current = Path(os.path.realpath(Path.home()))
        account = Path(os.path.realpath(account_home()))
    except OSError as exc:
        raise _fail("Domovský adresář testu nelze ověřit.") from exc
    if current == account:
        return None
    return Path.home() / ".local" / "share" / APP_NAME


def resolve_storage_base() -> Path:
    """Cesta dat aplikace. Při testu buď izolovaná, nebo výjimka před zápisem."""
    if launch_is_runner():
        raise _fail("Spouštěč testů nesmí otevírat uživatelská data.")
    if platform.system() == "Windows" or os.name == "nt":
        if launch_is_test():
            raise _fail(
                "Na Windows není izolace testovacího procesu k dispozici."
            )
        return production_storage_base()
    if not launch_is_test():
        return production_storage_base()
    assert_process_isolated()
    redirected = _redirected_posix_base()
    if redirected is not None:
        assert_storage_target_allowed(redirected)
        return redirected
    raw = os.environ.get(ENV_DATA_ROOT, "")
    if not raw:
        raise _fail("Chybí izolovaný datový adresář testu.")
    root = Path(raw)
    if not root.is_absolute():
        raise _fail("MANAZER_BOZP_DATA_ROOT musí být absolutní cesta.")
    assert_storage_target_allowed(root)
    return root


def enforce_supported_test_launch() -> None:
    """Zastaví nepodporované spuštění ještě před importem aplikace."""
    if launch_is_runner() or not launch_is_test():
        return
    assert_process_isolated()
