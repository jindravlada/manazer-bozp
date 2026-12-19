"""Skutečný převod ODT do PDF pro testy. Aplikaci nemění."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from tests.writable_temp import writable_test_directory

_CONVERT_TIMEOUT = 120
_PDFTOTEXT_TIMEOUT = 30
_NATIVE_NAMES = ("libreoffice", "soffice")
_NATIVE_DIRS = (Path("/usr/bin"), Path("/usr/local/bin"))
_SNAP_ROOT = Path("/snap/libreoffice/current")
_GLIBC_PREFIXES = (
    "libc.so",
    "libc-",
    "libpthread",
    "libm.so",
    "libdl.so",
    "librt.so",
    "libresolv",
    "libutil.so",
    "libanl.so",
    "ld-linux",
    "libBrokenLocale",
    "libthread_db",
    "libnsl",
    "libnss_dns",
    "libnss_files",
    "libnss_compat",
)
_ARCH_TRIPLETS = {
    "x86_64": "x86_64-linux-gnu",
    "amd64": "x86_64-linux-gnu",
    "aarch64": "aarch64-linux-gnu",
    "arm64": "aarch64-linux-gnu",
    "armv7l": "arm-linux-gnueabihf",
    "armhf": "arm-linux-gnueabihf",
    "ppc64le": "powerpc64le-linux-gnu",
    "ppc64el": "powerpc64le-linux-gnu",
}
_SNAP_ARCH = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
    "armv7l": "armhf",
    "armhf": "armhf",
    "ppc64le": "ppc64el",
    "ppc64el": "ppc64el",
}


class LibreOfficePdfError(AssertionError):
    """Převod ODT do PDF v testu nešel provést."""


def pdf_page_count(odt_path: Path) -> int:
    """Vrátí počet stran skutečně převedeného PDF."""
    with _converted_pdf(
        odt_path,
        missing_libreoffice="LibreOffice není k dispozici pro ověření počtu stran.",
        convert_error="ODT se nepodařilo otevřít v LibreOffice.",
    ) as pdf_path:
        pages = len(re.findall(rb"/Type\s*/Page(?!s)", pdf_path.read_bytes()))
        if pages <= 0:
            raise LibreOfficePdfError("PDF přehledu neobsahuje žádnou stranu.")
        return pages


def pdf_bytes(odt_path: Path) -> bytes:
    """Vrátí bajty skutečně převedeného PDF."""
    with _converted_pdf(
        odt_path,
        missing_libreoffice="LibreOffice není k dispozici pro převod do PDF.",
        convert_error="ODT se nepodařilo převést do PDF.",
    ) as pdf_path:
        data = pdf_path.read_bytes()
        if not data:
            raise LibreOfficePdfError("Převedené PDF je prázdné.")
        return data


def pdf_plain_text(odt_path: Path) -> str:
    """Vrátí text skutečně převedeného PDF."""
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        raise LibreOfficePdfError("LibreOffice nebo pdftotext není k dispozici.")
    with _converted_pdf(
        odt_path,
        missing_libreoffice="LibreOffice nebo pdftotext není k dispozici.",
        convert_error="ODT se nepodařilo převést do PDF.",
    ) as pdf_path:
        extracted = subprocess.run(
            [pdftotext, "-enc", "UTF-8", "-layout", str(pdf_path), "-"],
            check=False,
            capture_output=True,
            timeout=_PDFTOTEXT_TIMEOUT,
        )
        if extracted.returncode != 0:
            detail = (extracted.stderr or b"").decode("utf-8", errors="replace")[-500:]
            raise LibreOfficePdfError(f"Z PDF nešlo přečíst text.\n{detail}")
        return extracted.stdout.decode("utf-8")


@contextmanager
def _converted_pdf(
    odt_path: Path,
    *,
    missing_libreoffice: str,
    convert_error: str,
) -> Iterator[Path]:
    work = _make_work_dir()
    try:
        source = work / odt_path.name
        shutil.copy2(odt_path, source)
        pdf_path = work / f"{source.stem}.pdf"
        completed = _run_conversion(source, work, missing_libreoffice)
        if completed.returncode != 0 or not pdf_path.exists():
            detail = _process_detail(completed)
            raise LibreOfficePdfError(f"{convert_error}\n{detail}")
        yield pdf_path
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _make_work_dir() -> Path:
    parent = writable_test_directory("manazer-bozp-lo-pdf")
    return Path(tempfile.mkdtemp(prefix="prevod-", dir=parent))


def _run_conversion(
    source: Path,
    work: Path,
    missing_libreoffice: str,
) -> subprocess.CompletedProcess[bytes]:
    native = _native_libreoffice()
    if native is not None:
        return _run_native(native, source, work)
    snap_root = _snap_libreoffice_root()
    if snap_root is not None:
        return _run_snap(snap_root, source, work)
    raise LibreOfficePdfError(
        f"{missing_libreoffice}\n"
        "Není dostupná nativní instalace LibreOffice ani snap libreoffice."
    )


def _native_libreoffice() -> Path | None:
    seen: set[str] = set()
    candidates: list[Path] = []
    for directory in _NATIVE_DIRS:
        for name in _NATIVE_NAMES:
            candidates.append(directory / name)
    for name in _NATIVE_NAMES:
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if not candidate.exists():
            continue
        if _is_snap_binary(candidate):
            continue
        return candidate
    return None


def _is_snap_binary(path: Path) -> bool:
    texts = [str(path)]
    try:
        texts.append(str(path.resolve()))
    except OSError:
        pass
    if path.is_symlink():
        try:
            texts.append(os.readlink(path))
        except OSError:
            pass
    return any("/snap/" in text or Path(text).name == "snap" for text in texts)


def _snap_libreoffice_root() -> Path | None:
    if not _SNAP_ROOT.exists():
        return None
    try:
        root = _SNAP_ROOT.resolve()
    except OSError:
        return None
    wrapper = root / "libreoffice.wrapper"
    binary = root / "lib" / "libreoffice" / "program" / "soffice.bin"
    if wrapper.is_file() and binary.is_file():
        return root
    return None


def _run_native(
    binary: Path,
    source: Path,
    work: Path,
) -> subprocess.CompletedProcess[bytes]:
    home = work / "home"
    profile = work / "profile"
    home.mkdir(mode=0o700, exist_ok=True)
    profile.mkdir(mode=0o700, exist_ok=True)
    env = _base_env(home)
    command = [
        str(binary),
        "--headless",
        "--norestore",
        "--nolockcheck",
        "--convert-to",
        "pdf",
        "--outdir",
        str(work),
        f"-env:UserInstallation={profile.resolve().as_uri()}",
        str(source),
    ]
    return _run_with_restart(command, env)


def _run_snap(
    snap_root: Path,
    source: Path,
    work: Path,
) -> subprocess.CompletedProcess[bytes]:
    assembled = _assemble_snap_tree(snap_root, work)
    wrapper = assembled / "libreoffice.wrapper"
    if not wrapper.is_file():
        raise LibreOfficePdfError(
            "Snap LibreOffice nemá spouštěcí wrapper libreoffice.wrapper."
        )
    home = work / "home"
    user_data = work / "snap-user"
    user_common = work / "snap-common"
    for directory in (home, user_data, user_common):
        directory.mkdir(mode=0o700, exist_ok=True)
    library_path = _snap_library_path(assembled, work)
    env = _base_env(home)
    env.update(
        {
            "SNAP": str(assembled),
            "SNAP_NAME": "libreoffice",
            "SNAP_INSTANCE_NAME": "libreoffice",
            "SNAP_VERSION": _snap_version(snap_root),
            "SNAP_REVISION": snap_root.name,
            "SNAP_ARCH": _snap_arch(),
            "SNAP_USER_DATA": str(user_data),
            "SNAP_USER_COMMON": str(user_common),
            "SNAP_REAL_HOME": str(home),
            "LD_LIBRARY_PATH": library_path,
        }
    )
    command = [
        str(wrapper),
        "--headless",
        "--norestore",
        "--nolockcheck",
        "--convert-to",
        "pdf",
        "--outdir",
        str(work),
        str(source),
    ]
    return _run_with_restart(command, env)


def _assemble_snap_tree(snap_root: Path, work: Path) -> Path:
    assembled = work / "snap"
    assembled.mkdir(mode=0o700, exist_ok=True)
    plugs = _content_plugs(snap_root)
    nested_parents = {
        Path(target).parts[0]
        for _plug, target, _provider in plugs
        if len(Path(target).parts) > 1
    }
    for item in snap_root.iterdir():
        destination = assembled / item.name
        if destination.exists() or destination.is_symlink():
            continue
        if item.name in nested_parents and item.is_dir() and not item.is_symlink():
            _copy_directory_links(item, destination)
            continue
        destination.symlink_to(item)
    missing_providers: list[str] = []
    for plug_name, target, provider in plugs:
        provider_root = Path("/snap") / provider / "current"
        if not provider_root.exists():
            missing_providers.append(f"{plug_name} ({provider})")
            continue
        destination = assembled / target
        _materialize_parents(assembled, destination.parent)
        if destination.is_symlink() or destination.is_file():
            destination.unlink()
        elif destination.is_dir():
            shutil.rmtree(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.symlink_to(provider_root.resolve())
    if missing_providers and not (assembled / "gnome-platform").exists():
        raise LibreOfficePdfError(
            "Snap LibreOffice nemá připojené obsahové balíčky: "
            + ", ".join(missing_providers)
        )
    return assembled


def _copy_directory_links(source: Path, destination: Path) -> None:
    destination.mkdir(mode=0o700, exist_ok=True)
    for item in source.iterdir():
        target = destination / item.name
        if target.exists() or target.is_symlink():
            continue
        target.symlink_to(item)


def _materialize_parents(assembled: Path, parent: Path) -> None:
    if parent == assembled or assembled not in parent.parents:
        return
    relative = parent.relative_to(assembled)
    current = assembled
    source_root = None
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            source_root = current.resolve()
            current.unlink()
            _copy_directory_links(source_root, current)
        elif not current.exists():
            current.mkdir(mode=0o700, exist_ok=True)


def _content_plugs(snap_root: Path) -> list[tuple[str, str, str]]:
    yaml_path = snap_root / "meta" / "snap.yaml"
    if not yaml_path.is_file():
        raise LibreOfficePdfError(
            f"Snap LibreOffice nemá meta/snap.yaml v {snap_root}."
        )
    plugs: list[tuple[str, str, str]] = []
    in_plugs = False
    current_name = ""
    current_interface = ""
    current_target = ""
    current_provider = ""

    def _flush() -> None:
        if current_name and current_interface == "content" and current_provider:
            relative = current_target.removeprefix("$SNAP/").lstrip("/")
            if relative:
                plugs.append((current_name, relative, current_provider))

    for raw in yaml_path.read_text(encoding="utf-8").splitlines():
        if raw == "plugs:":
            in_plugs = True
            continue
        if in_plugs and raw and not raw.startswith(" ") and not raw.startswith("\t"):
            _flush()
            break
        if not in_plugs:
            continue
        if re.match(r"^  [^ ].*:$", raw):
            _flush()
            current_name = raw.strip()[:-1]
            current_interface = ""
            current_target = ""
            current_provider = ""
            continue
        stripped = raw.strip()
        if stripped.startswith("interface:"):
            current_interface = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("target:"):
            current_target = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("default-provider:"):
            current_provider = stripped.split(":", 1)[1].strip()
    else:
        _flush()
    return plugs


def _snap_library_path(assembled: Path, work: Path) -> str:
    program = assembled / "lib" / "libreoffice" / "program"
    if not (program / "soffice.bin").is_file():
        raise LibreOfficePdfError(
            "Snap LibreOffice nemá program/soffice.bin pro převod dokumentů."
        )
    extra = work / "libs"
    extra.mkdir(mode=0o700, exist_ok=True)
    search_dirs = _library_dirs(assembled)
    path_parts = [str(program), *[str(path) for path in search_dirs], str(extra)]
    unresolved: list[str] = []
    for _attempt in range(32):
        missing = _missing_libraries(program / "soffice.bin", path_parts)
        if not missing:
            return ":".join(path_parts)
        progress = False
        for soname in missing:
            if soname in unresolved:
                continue
            found = _find_shared_library(soname)
            if found is None:
                unresolved.append(soname)
                continue
            link = extra / soname
            if not link.exists():
                link.symlink_to(found)
            progress = True
        if unresolved:
            raise LibreOfficePdfError(
                "Pro snap LibreOffice chybí knihovny: " + ", ".join(unresolved)
            )
        if not progress:
            break
    still_missing = _missing_libraries(program / "soffice.bin", path_parts)
    raise LibreOfficePdfError(
        "Pro snap LibreOffice se nepodařilo doplnit knihovny: "
        + ", ".join(still_missing or ["neznámá knihovna"])
    )


def _library_dirs(assembled: Path) -> list[Path]:
    triplet = _arch_triplet()
    candidates = [
        assembled / "usr" / "lib" / triplet,
        assembled / "lib" / triplet,
        assembled / "usr" / "lib",
        assembled / "lib",
        assembled / "gnome-platform" / "usr" / "lib" / triplet,
        assembled / "gnome-platform" / "lib" / triplet,
        assembled / "gnome-platform" / "usr" / "lib",
        assembled / "gnome-platform" / "lib",
    ]
    result: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        if not path.is_dir():
            continue
        if _contains_glibc(path):
            continue
        key = str(path.resolve())
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
    return result


def _contains_glibc(path: Path) -> bool:
    return (path / "libc.so.6").exists() or (path / "libc.so").exists()


def _missing_libraries(binary: Path, path_parts: list[str]) -> list[str]:
    linker = _dynamic_linker()
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = ":".join(path_parts)
    completed = subprocess.run(
        [str(linker), "--list", str(binary)],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    output = (completed.stdout or "") + (completed.stderr or "")
    missing = re.findall(r"^\s*(\S+) => not found\s*$", output, flags=re.MULTILINE)
    missing.extend(
        re.findall(
            r"error while loading shared libraries: (\S+): cannot open shared object file",
            output,
        )
    )
    if completed.returncode != 0 and not missing:
        detail = output.strip()[-500:] or f"návratový kód {completed.returncode}"
        raise LibreOfficePdfError(
            "Nelze ověřit knihovny snap LibreOffice.\n" + detail
        )
    unique: list[str] = []
    for name in missing:
        if name not in unique:
            unique.append(name)
    return unique


def _find_shared_library(soname: str) -> Path | None:
    if soname.startswith(_GLIBC_PREFIXES):
        return None
    search_roots = [Path("/snap"), Path("/usr/lib"), Path("/lib")]
    triplet = _arch_triplet()
    search_roots.extend(
        [
            Path("/usr/lib") / triplet,
            Path("/lib") / triplet,
        ]
    )
    for root in search_roots:
        if not root.exists():
            continue
        direct = root / soname
        if direct.is_file():
            return direct
        if root == Path("/snap"):
            for current in sorted(root.glob("*/current")):
                found = _search_snap_library(current, soname)
                if found is not None:
                    return found
            continue
        try:
            matches = sorted(root.rglob(soname))
        except OSError:
            continue
        for match in matches:
            if match.is_file():
                return match
    return None


def _search_snap_library(snap_current: Path, soname: str) -> Path | None:
    triplet = _arch_triplet()
    relative_dirs = (
        Path("usr/lib") / triplet,
        Path("lib") / triplet,
        Path("usr/lib"),
        Path("lib"),
        Path("lib/libreoffice/program"),
    )
    for relative in relative_dirs:
        candidate = snap_current / relative / soname
        if candidate.is_file():
            return candidate
    try:
        matches = sorted(snap_current.glob(f"**/{soname}"))
    except OSError:
        return None
    for match in matches:
        if match.is_file():
            return match
    return None


def _dynamic_linker() -> Path:
    triplet = _arch_triplet()
    candidates = [
        Path("/lib64"),
        Path("/lib") / triplet,
        Path("/lib"),
        Path("/usr/lib") / triplet,
    ]
    for directory in candidates:
        if not directory.is_dir():
            continue
        matches = sorted(directory.glob("ld-linux*.so*"))
        for match in matches:
            if match.is_file():
                return match
    raise LibreOfficePdfError(
        "V systému chybí dynamický linker potřebný k ověření knihoven LibreOffice."
    )


def _run_with_restart(
    command: list[str],
    env: dict[str, str],
) -> subprocess.CompletedProcess[bytes]:
    completed = _run_command(command, env)
    if completed.returncode == 81:
        completed = _run_command(command, env)
    return completed


def _run_command(
    command: list[str],
    env: dict[str, str],
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            command,
            check=False,
            capture_output=True,
            timeout=_CONVERT_TIMEOUT,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        detail = ""
        if exc.stderr:
            detail = exc.stderr.decode("utf-8", errors="replace")[-500:]
        raise LibreOfficePdfError(
            "Převod ODT do PDF v LibreOffice vypršel.\n" + detail
        ) from exc
    except OSError as exc:
        raise LibreOfficePdfError(
            f"LibreOffice nelze spustit: {exc}"
        ) from exc


def _base_env(home: Path) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "TMPDIR": str(home.parent),
        "TEMP": str(home.parent),
        "TMP": str(home.parent),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "LC_ALL": os.environ.get("LC_ALL", os.environ.get("LANG", "C.UTF-8")),
    }
    for key in ("LC_CTYPE", "LANGUAGE"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    return env


def _process_detail(completed: subprocess.CompletedProcess[bytes]) -> str:
    stdout = (completed.stdout or b"").decode("utf-8", errors="replace")[-500:]
    stderr = (completed.stderr or b"").decode("utf-8", errors="replace")[-500:]
    detail = (stdout + stderr).strip()
    if detail:
        return detail
    return f"návratový kód {completed.returncode}"


def _snap_version(snap_root: Path) -> str:
    yaml_path = snap_root / "meta" / "snap.yaml"
    if yaml_path.is_file():
        for line in yaml_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("version:"):
                return line.split(":", 1)[1].strip()
    return snap_root.name


def _arch_triplet() -> str:
    machine = platform.machine()
    triplet = _ARCH_TRIPLETS.get(machine)
    if triplet:
        return triplet
    return f"{machine}-linux-gnu"


def _snap_arch() -> str:
    machine = platform.machine()
    return _SNAP_ARCH.get(machine, machine)
