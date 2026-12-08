"""Sekvenční řadič regresní sady.

Každý testovací modul spouští znovu přes ``python -m tests``, tedy ve vlastní
schránce Bubblewrap. ``python -m tests`` bez tohoto řadiče zůstává jeden proces.

Pád kompletního běhu v jednom procesu zůstává nevyřešený. Tento řadič ho
neprokazuje a neopravuje.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Callable, TextIO
from unittest.loader import VALID_MODULE_NAME

from tests.sandbox_runner import (
    assert_work_parent_safe,
    removal_is_allowed,
    remove_owned_workdir,
    work_parent,
)

DISCOVER_PATTERN = "test*.py"
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_ISOLATION = 2
DEFAULT_MODULE_TIMEOUT_SECONDS = 300
ENV_MODULE_TIMEOUT = "MANAZER_BOZP_MODULE_TIMEOUT"
_WORK_PREFIX = "manazer-bozp-test-"

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_RAN_RE = re.compile(r"^Ran (\d+) tests? in [0-9.]+s$", re.MULTILINE)
_RESULT_RE = re.compile(r"^(OK|FAILED)(?: \(([^)]*)\))?$", re.MULTILINE)
_NO_TESTS_RE = re.compile(r"^NO TESTS RAN$", re.MULTILINE)
_PYTEST_RESULT_RE = re.compile(
    r"^(?:(\d+) failed(?:, )?)?(?:(\d+) errors?(?:, )?)?"
    r"(?:(\d+) skipped(?:, )?)?(?:(\d+) passed)?"
    r"(?:, \d+ warnings?)? in [\d.]+s$",
    re.MULTILINE,
)
_PYTEST_NONE_RE = re.compile(r"^no tests ran in [\d.]+s$", re.MULTILINE)
_ISOLATION_MARKERS = (
    "Bubblewrap není k dispozici, testy se nespouštějí.",
    "Izolace Bubblewrap selhala, testy se nespustily.",
    "Na Windows není izolace testovacího procesu k dispozici.",
    "Pracovní adresář testu nelze bezpečně založit.",
    "Pracovní adresář testů nesmí ležet v uživatelských datech.",
    "Pracovní adresář testů nesmí být kořen souborového systému ani domov.",
)

class SafetyStop(RuntimeError):
    """Modul nelze bezpečně ukončit nebo uklidit. Celý běh se zastaví."""


@dataclass
class Execution:
    returncode: int
    output: str
    timed_out: bool = False


Execute = Callable[[str], Execution | tuple[int, str]]


@dataclass
class Summary:
    ran: int
    failures: int = 0
    errors: int = 0
    skipped: int = 0
    expected_failures: int = 0
    unexpected_successes: int = 0
    ok: bool = False

    @property
    def unsuccessful(self) -> int:
        return self.failures + self.errors + self.unexpected_successes

    @property
    def successful(self) -> int:
        return (
            self.ran
            - self.failures
            - self.errors
            - self.skipped
            - self.expected_failures
            - self.unexpected_successes
        )


@dataclass
class ModuleResult:
    name: str
    status: str
    returncode: int
    summary: Summary | None = None


@dataclass
class RunReport:
    results: list[ModuleResult] = field(default_factory=list)
    not_started: list[str] = field(default_factory=list)
    stopped_for_isolation: bool = False
    safety_stop: str = ""

    @property
    def exit_code(self) -> int:
        if self.stopped_for_isolation or self.safety_stop:
            return EXIT_ISOLATION
        if any(
            item.status in {"failed", "interrupted", "timed_out"}
            for item in self.results
        ):
            return EXIT_FAILED
        return EXIT_OK


def list_test_modules(
    start_dir: Path | None = None,
    top_level: Path | None = None,
    pattern: str = DISCOVER_PATTERN,
) -> list[str]:
    """Jména modulů ve stejném pořadí, v jakém je vybírá ``unittest discover``."""
    start = os.path.abspath(start_dir or (_PROJECT_ROOT / "tests"))
    top = os.path.abspath(top_level or _PROJECT_ROOT)
    names: list[str] = []

    def module_name(path: str) -> str:
        relative = os.path.splitext(os.path.normpath(os.path.relpath(path, top)))[0]
        return relative.replace(os.path.sep, ".")

    def walk(directory: str) -> None:
        for entry in sorted(os.listdir(directory)):
            full = os.path.join(directory, entry)
            if os.path.isfile(full):
                if not VALID_MODULE_NAME.match(entry):
                    continue
                if not fnmatch(entry, pattern):
                    continue
                names.append(module_name(full))
            elif os.path.isdir(full) and os.path.isfile(os.path.join(full, "__init__.py")):
                walk(full)

    walk(start)
    return names


def parse_summary(output: str) -> Summary | None:
    ran_matches = list(_RAN_RE.finditer(output))
    if ran_matches and _NO_TESTS_RE.search(output) and int(ran_matches[-1].group(1)) == 0:
        return Summary(ran=0, ok=True)
    result_matches = list(_RESULT_RE.finditer(output))
    if not ran_matches or not result_matches:
        return _parse_pytest_summary(output)
    counts = {
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "expected failures": 0,
        "unexpected successes": 0,
    }
    detail = result_matches[-1].group(2) or ""
    if detail:
        for part in detail.split(", "):
            key, value = part.split("=", 1)
            counts[key] = int(value)
    summary = Summary(
        ran=int(ran_matches[-1].group(1)),
        failures=counts["failures"],
        errors=counts["errors"],
        skipped=counts["skipped"],
        expected_failures=counts["expected failures"],
        unexpected_successes=counts["unexpected successes"],
        ok=result_matches[-1].group(1) == "OK",
    )
    if summary.successful < 0:
        return None
    return summary


def _parse_pytest_summary(output: str) -> Summary | None:
    if _PYTEST_NONE_RE.search(output):
        return Summary(ran=0, ok=True)
    matches = list(_PYTEST_RESULT_RE.finditer(output))
    if not matches:
        return None
    failed, errors, skipped, passed = matches[-1].groups()
    failures = int(failed or 0)
    error_count = int(errors or 0)
    skipped_count = int(skipped or 0)
    passed_count = int(passed or 0)
    ran = failures + error_count + skipped_count + passed_count
    if ran == 0:
        return None
    return Summary(
        ran=ran,
        failures=failures,
        errors=error_count,
        skipped=skipped_count,
        ok=failures == 0 and error_count == 0,
    )


def isolation_failed(output: str, returncode: int) -> bool:
    if parse_summary(output) is not None:
        return False
    if any(marker in output for marker in _ISOLATION_MARKERS):
        return True
    if returncode < 0 or returncode >= 128:
        return False
    return any(line.startswith("bwrap:") for line in output.splitlines())


def classify(returncode: int, output: str) -> tuple[str, Summary | None]:
    if isolation_failed(output, returncode):
        return "isolation", None
    summary = parse_summary(output)
    if summary is None:
        return "interrupted", None
    if summary.ok and summary.ran == 0 and returncode in {0, 5}:
        return "not_executed", summary
    if not summary.ok or returncode != 0:
        if summary.ok and returncode != 0:
            return "interrupted", None
        return "failed", summary
    return "ok", summary


def module_timeout_seconds() -> int:
    """Kladný limit jednoho modulu v sekundách. Výchozí hodnota je 300."""
    raw = os.environ.get(ENV_MODULE_TIMEOUT, str(DEFAULT_MODULE_TIMEOUT_SECONDS))
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise SafetyStop(
            f"{ENV_MODULE_TIMEOUT} musí být kladný počet sekund."
        ) from exc
    if value <= 0:
        raise SafetyStop(f"{ENV_MODULE_TIMEOUT} musí být kladný počet sekund.")
    return value


def _join_output(stdout: str | None, stderr: str | None) -> str:
    return f"{stdout or ''}{stderr or ''}"


def _process_alive(pid: int) -> bool:
    """Běžící proces. Ukončený proces čekající na wait je už mrtvý."""
    try:
        text = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    except OSError:
        return False
    for line in text.splitlines():
        if line.startswith("State:"):
            return not line.split()[1].startswith("Z")
    return False


def _direct_children(pid: int) -> list[int]:
    children: list[int] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return children
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            text = (entry / "status").read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            if line.startswith("PPid:"):
                if int(line.split()[1]) == pid:
                    children.append(int(entry.name))
                break
    return children


def _process_tree(pid: int) -> list[int]:
    nodes = [pid]
    for child in _direct_children(pid):
        nodes.extend(_process_tree(child))
    return nodes


def _signal_tree(pid: int, sig: int) -> None:
    for victim in reversed(_process_tree(pid)):
        try:
            os.kill(victim, sig)
        except ProcessLookupError:
            continue
    try:
        pgid = os.getpgid(pid)
    except ProcessLookupError:
        return
    if pgid == pid:
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            return


def _tree_alive(pid: int) -> bool:
    return any(_process_alive(item) for item in _process_tree(pid))


def _terminate_module_tree(pid: int) -> None:
    """Ukončí modul a jeho potomky. Cizí skupinu procesů nezasáhne."""
    if not _process_alive(pid):
        return
    for sig, pause in ((signal.SIGTERM, 5.0), (signal.SIGKILL, 5.0)):
        _signal_tree(pid, sig)
        deadline = time.monotonic() + pause
        while time.monotonic() < deadline:
            if not _tree_alive(pid):
                return
            time.sleep(0.05)
    if _tree_alive(pid):
        raise SafetyStop("Proces modulu ani jeho potomky se nepodařilo ukončit.")


def _cleanup_module_workdir(pid: int) -> None:
    """Smaže jen pracovní adresář tohoto modulu. Jiný adresář zůstane."""
    try:
        parent = work_parent()
        assert_work_parent_safe(parent)
    except Exception as exc:
        raise SafetyStop("Pracovní adresář modulu nelze bezpečně určit.") from exc
    if not parent.is_dir():
        return
    prefix = f"{_WORK_PREFIX}{pid}-"
    matches = [
        path
        for path in parent.iterdir()
        if path.name.startswith(prefix)
    ]
    if not matches:
        return
    if len(matches) != 1:
        raise SafetyStop("Pracovní adresář modulu nelze jednoznačně určit.")
    work = matches[0]
    try:
        info = os.lstat(work)
    except OSError as exc:
        raise SafetyStop("Pracovní adresář modulu nelze bezpečně smazat.") from exc
    if not removal_is_allowed(work, work.name, info.st_dev, info.st_ino):
        raise SafetyStop("Pracovní adresář modulu nelze bezpečně smazat.")
    remove_owned_workdir(work, work.name, info.st_dev, info.st_ino)
    if work.exists() or work.is_symlink():
        raise SafetyStop("Pracovní adresář modulu po ukončení zůstal.")


def pytest_module_file(module: str) -> str | None:
    """Soubor pytestu, pokud modul nemá třídu ``unittest.TestCase``."""
    if not module.startswith("tests.") or module.count(".") != 1:
        return None
    relative = Path("tests") / f"{module.split('.', 1)[1]}.py"
    path = _PROJECT_ROOT / relative
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if "unittest.TestCase" in text:
        return None
    if re.search(r"(?m)^def test_", text) is None:
        return None
    return relative.as_posix()


def execute_module(module: str) -> Execution:
    """Jeden modul v samostatném procesu stávajícího izolovaného spouštěče."""
    timeout = module_timeout_seconds()
    pytest_file = pytest_module_file(module)
    if pytest_file is not None:
        command = [sys.executable, "-m", "tests", "pytest", pytest_file]
    else:
        command = [sys.executable, "-m", "tests", module]
    process = subprocess.Popen(
        command,
        cwd=_PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            _terminate_module_tree(process.pid)
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired as exc:
                raise SafetyStop(
                    "Výstup modulu se po ukončení nepodařilo převzít."
                ) from exc
            _cleanup_module_workdir(process.pid)
        except SafetyStop:
            if process.poll() is None:
                _signal_tree(process.pid, signal.SIGKILL)
            try:
                process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            raise
        code = process.returncode if process.returncode is not None else -9
        return Execution(code, _join_output(stdout, stderr), timed_out=True)
    return Execution(int(process.returncode or 0), _join_output(stdout, stderr))


def _coerce_execution(value: Execution | tuple[int, str]) -> Execution:
    if isinstance(value, Execution):
        return value
    code, text = value
    return Execution(code, text)


def run_sequence(
    modules: list[str],
    execute: Execute = execute_module,
    stream: TextIO | None = None,
) -> RunReport:
    output = stream if stream is not None else sys.stdout
    report = RunReport()
    total = len(modules)
    for index, module in enumerate(modules, start=1):
        print(f"=== [{index}/{total}] {module} ===", file=output, flush=True)
        try:
            outcome = _coerce_execution(execute(module))
        except SafetyStop as exc:
            report.results.append(ModuleResult(module, "safety", -1))
            report.safety_stop = str(exc)
            report.not_started = modules[index:]
            print(f"--- {module}: {_status_line('safety', -1, None)}", file=output, flush=True)
            print(str(exc), file=output, flush=True)
            if report.not_started:
                print(
                    "Bezpečné ukončení selhalo. Zbývající moduly se nespouštějí.",
                    file=output,
                    flush=True,
                )
            break
        if outcome.output:
            print(
                outcome.output,
                end="" if outcome.output.endswith("\n") else "\n",
                file=output,
                flush=True,
            )
        if outcome.timed_out:
            status, summary = "timed_out", None
        else:
            status, summary = classify(outcome.returncode, outcome.output)
        report.results.append(
            ModuleResult(module, status, outcome.returncode, summary)
        )
        print(
            f"--- {module}: {_status_line(status, outcome.returncode, summary)}",
            file=output,
            flush=True,
        )
        if status == "isolation":
            report.stopped_for_isolation = True
            report.not_started = modules[index:]
            if report.not_started:
                print(
                    "Izolace selhala. Zbývající moduly se nespouštějí.",
                    file=output,
                    flush=True,
                )
            break
    _print_report(report, output)
    return report


def _status_line(status: str, returncode: int, summary: Summary | None) -> str:
    if status == "ok" and summary is not None:
        return (
            "úspěch, "
            f"testy {summary.ran} "
            f"(úspěšné {summary.successful}, neúspěšné {summary.unsuccessful}, "
            f"přeskočené {summary.skipped})"
        )
    if status == "failed" and summary is not None:
        return (
            "neúspěch, "
            f"testy {summary.ran} "
            f"(úspěšné {summary.successful}, neúspěšné {summary.unsuccessful}, "
            f"přeskočené {summary.skipped})"
        )
    if status == "not_executed":
        return "testy neprovedeny"
    if status == "timed_out":
        return "nedokončeno, časový limit"
    if status == "safety":
        return "nelze bezpečně ukončit"
    if status == "isolation":
        return f"selhání izolace, kód {returncode}"
    return f"přerušeno, kód {returncode}"


def _print_report(report: RunReport, stream: TextIO) -> None:
    ok = sum(1 for item in report.results if item.status == "ok")
    failed = sum(1 for item in report.results if item.status == "failed")
    interrupted = sum(1 for item in report.results if item.status == "interrupted")
    timed_out = [item.name for item in report.results if item.status == "timed_out"]
    not_executed = [item.name for item in report.results if item.status == "not_executed"]
    successful = unsuccessful = skipped = 0
    expected = unexpected = 0
    for item in report.results:
        if item.summary is None or item.status in {"not_executed", "timed_out"}:
            continue
        successful += item.summary.successful
        unsuccessful += item.summary.unsuccessful
        skipped += item.summary.skipped
        expected += item.summary.expected_failures
        unexpected += item.summary.unexpected_successes
    print(
        "Moduly: "
        f"úspěšné {ok}, neúspěšné {failed}, přerušené {interrupted}, "
        f"nedokončené {len(timed_out)}, nespouštěné {len(report.not_started)}",
        file=stream,
        flush=True,
    )
    line = (
        "Testy: "
        f"úspěšné {successful}, neúspěšné {unsuccessful}, přeskočené {skipped}"
    )
    if expected or unexpected:
        line += f", očekávané neúspěchy {expected}, neočekávané úspěchy {unexpected}"
    print(line, file=stream, flush=True)
    print(
        f"Moduly bez provedených testů: {len(not_executed)}",
        file=stream,
        flush=True,
    )
    for name in not_executed:
        print(f"  {name}", file=stream, flush=True)
    print(f"Nedokončené moduly: {len(timed_out)}", file=stream, flush=True)
    for name in timed_out:
        print(f"  {name}", file=stream, flush=True)
    if report.safety_stop:
        verdict = "zastaveno, bezpečnost"
    elif report.stopped_for_isolation:
        verdict = "zastaveno, izolace"
    elif report.exit_code == EXIT_OK:
        verdict = "úspěch"
    else:
        verdict = "neúspěch"
    print(f"Výsledek: {verdict}", file=stream, flush=True)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if any(arg.startswith("-") for arg in args):
        print(
            "Řadič přijímá jen jména modulů. Bez argumentů spustí celou sadu.",
            file=sys.stderr,
        )
        return EXIT_FAILED
    modules = args or list_test_modules()
    if not modules:
        print("Seznam testovacích modulů je prázdný.", file=sys.stderr)
        return EXIT_FAILED
    try:
        timeout = module_timeout_seconds()
    except SafetyStop as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ISOLATION
    print(
        "Původní pád kompletního běhu v jednom procesu zůstává nevyřešený.",
        flush=True,
    )
    print(f"Časový limit modulu: {timeout} s", flush=True)
    report = run_sequence(modules)
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
