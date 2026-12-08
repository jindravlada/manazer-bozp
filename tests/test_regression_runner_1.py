"""Řadič regresní sady: pořadí discover, souhrn a pokračování po pádu modulu."""

from __future__ import annotations

import os
import sys
import tempfile
import textwrap
import unittest
import uuid
from fnmatch import fnmatch
from pathlib import Path

from tests.regression_runner import (
    ENV_MODULE_TIMEOUT,
    EXIT_FAILED,
    EXIT_ISOLATION,
    EXIT_OK,
    Execution,
    SafetyStop,
    _cleanup_module_workdir,
    classify,
    list_test_modules,
    module_timeout_seconds,
    run_sequence,
)


def _write(path: Path, source: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(source), encoding="utf-8")


class RegressionRunner1TestCase(unittest.TestCase):
    def test_module_order_matches_unittest_discover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "sampletests"
            _write(package / "__init__.py", "")
            _write(package / "ignore_me.py", "VALUE = 1\n")
            _write(package / "test-bad.py", "import unittest\n")
            _write(
                package / "plain" / "test_skip.py",
                "import unittest\nclass T(unittest.TestCase):\n    def test_skip(self): pass\n",
            )
            _write(package / "sub" / "__init__.py", "")
            _write(
                package / "sub" / "test_c.py",
                "import unittest\nclass T(unittest.TestCase):\n    def test_c(self): pass\n",
            )
            _write(
                package / "test_b.py",
                "import unittest\nclass T(unittest.TestCase):\n    def test_b(self): pass\n",
            )
            _write(
                package / "test_a.py",
                "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n",
            )
            sys.path.insert(0, str(root))
            try:
                found = list_test_modules(package, root)
                suite = unittest.defaultTestLoader.discover(
                    str(package),
                    pattern="test*.py",
                    top_level_dir=str(root),
                )
                discovered = _modules_in_suite(suite)
            finally:
                sys.path.remove(str(root))
                for name in list(sys.modules):
                    if name == "sampletests" or name.startswith("sampletests."):
                        del sys.modules[name]
        self.assertEqual(
            found,
            [
                "sampletests.sub.test_c",
                "sampletests.test_a",
                "sampletests.test_b",
            ],
        )
        self.assertEqual(found, discovered)

    def test_real_suite_uses_discover_file_rules(self) -> None:
        root = Path(__file__).resolve().parents[1]
        found = list_test_modules(root / "tests", root)
        selected: list[str] = []
        for entry in sorted(os.listdir(root / "tests")):
            path = root / "tests" / entry
            if not path.is_file():
                continue
            if unittest.loader.VALID_MODULE_NAME.match(entry) and fnmatch(entry, "test*.py"):
                selected.append(f"tests.{entry[:-3]}")
        self.assertEqual(found, selected)
        self.assertGreater(len(found), 0)
        self.assertEqual(len(found), len(set(found)))

    def test_failure_is_counted_and_interrupt_continues(self) -> None:
        calls: list[str] = []

        def execute(module: str) -> tuple[int, str]:
            calls.append(module)
            if module.endswith("bad"):
                return 1, "ERROR: boom\n\nRan 1 test in 0.001s\n\nFAILED (errors=1)\n"
            if module.endswith("die"):
                return -9, ""
            if module.endswith("skip"):
                return 0, ".\n\nRan 2 tests in 0.002s\n\nOK (skipped=1)\n"
            return 0, ".\n\nRan 1 test in 0.001s\n\nOK\n"

        report = run_sequence(
            [
                "tests.test_ok",
                "tests.test_bad",
                "tests.test_die",
                "tests.test_skip",
            ],
            execute,
            stream=_Silent(),
        )
        self.assertEqual(
            calls,
            [
                "tests.test_ok",
                "tests.test_bad",
                "tests.test_die",
                "tests.test_skip",
            ],
        )
        self.assertEqual(
            [item.status for item in report.results],
            ["ok", "failed", "interrupted", "ok"],
        )
        self.assertEqual(report.exit_code, EXIT_FAILED)
        successful = sum(item.summary.successful for item in report.results if item.summary)
        unsuccessful = sum(
            item.summary.unsuccessful for item in report.results if item.summary
        )
        skipped = sum(item.summary.skipped for item in report.results if item.summary)
        self.assertEqual((successful, unsuccessful, skipped), (2, 1, 1))

    def test_zero_tests_are_not_counted_as_success(self) -> None:
        def execute(module: str) -> tuple[int, str]:
            if module.endswith("pytest_mod"):
                return 5, "\n\n----------------------------------------------------------------------\nRan 0 tests in 0.000s\n\nNO TESTS RAN\n"
            return 0, ".\n\nRan 2 tests in 0.001s\n\nOK\n"

        report = run_sequence(
            ["tests.test_ok", "tests.test_pytest_mod"],
            execute,
            stream=_Silent(),
        )
        self.assertEqual([item.status for item in report.results], ["ok", "not_executed"])
        self.assertEqual(report.exit_code, EXIT_OK)
        successful = sum(
            item.summary.successful
            for item in report.results
            if item.summary is not None and item.status == "ok"
        )
        self.assertEqual(successful, 2)

    def test_timeout_is_incomplete_and_run_continues(self) -> None:
        calls: list[str] = []

        def execute(module: str) -> Execution | tuple[int, str]:
            calls.append(module)
            if module.endswith("slow"):
                return Execution(-9, "", timed_out=True)
            return 0, ".\n\nRan 1 test in 0.001s\n\nOK\n"

        report = run_sequence(
            ["tests.test_slow", "tests.test_ok"],
            execute,
            stream=_Silent(),
        )
        self.assertEqual(calls, ["tests.test_slow", "tests.test_ok"])
        self.assertEqual([item.status for item in report.results], ["timed_out", "ok"])
        self.assertEqual(report.exit_code, EXIT_FAILED)
        successful = sum(
            item.summary.successful
            for item in report.results
            if item.summary is not None and item.status == "ok"
        )
        self.assertEqual(successful, 1)

    def test_unsafe_termination_stops_the_sequence(self) -> None:
        calls: list[str] = []

        def execute(module: str) -> tuple[int, str]:
            calls.append(module)
            raise SafetyStop("Proces modulu ani jeho potomky se nepodařilo ukončit.")

        report = run_sequence(
            ["tests.test_a", "tests.test_b"],
            execute,
            stream=_Silent(),
        )
        self.assertEqual(calls, ["tests.test_a"])
        self.assertEqual(report.results[0].status, "safety")
        self.assertEqual(report.not_started, ["tests.test_b"])
        self.assertEqual(report.exit_code, EXIT_ISOLATION)

    def test_timeout_setting_defaults_to_300_seconds(self) -> None:
        previous = os.environ.pop(ENV_MODULE_TIMEOUT, None)
        try:
            self.assertEqual(module_timeout_seconds(), 300)
            os.environ[ENV_MODULE_TIMEOUT] = "15"
            self.assertEqual(module_timeout_seconds(), 15)
            os.environ[ENV_MODULE_TIMEOUT] = "0"
            with self.assertRaises(SafetyStop):
                module_timeout_seconds()
        finally:
            if previous is None:
                os.environ.pop(ENV_MODULE_TIMEOUT, None)
            else:
                os.environ[ENV_MODULE_TIMEOUT] = previous

    def test_cleanup_removes_only_the_module_directory(self) -> None:
        pid = 424242
        owned = f"manazer-bozp-test-{pid}-{uuid.uuid4().hex}"
        other = f"manazer-bozp-test-{pid + 1}-{uuid.uuid4().hex}"
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            work = parent / owned
            work.mkdir()
            (work / "soubor.txt").write_text("x", encoding="utf-8")
            kept = parent / other
            kept.mkdir()
            previous = os.environ.get("MANAZER_BOZP_TEST_TMP")
            os.environ["MANAZER_BOZP_TEST_TMP"] = str(parent)
            try:
                _cleanup_module_workdir(pid)
            finally:
                if previous is None:
                    os.environ.pop("MANAZER_BOZP_TEST_TMP", None)
                else:
                    os.environ["MANAZER_BOZP_TEST_TMP"] = previous
            self.assertFalse(work.exists())
            self.assertTrue(kept.is_dir())

    def test_cleanup_refuses_a_symlink(self) -> None:
        pid = 424243
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            target = parent / "cil"
            target.mkdir()
            link = parent / f"manazer-bozp-test-{pid}-{'ab' * 16}"
            link.symlink_to(target, target_is_directory=True)
            previous = os.environ.get("MANAZER_BOZP_TEST_TMP")
            os.environ["MANAZER_BOZP_TEST_TMP"] = str(parent)
            try:
                with self.assertRaises(SafetyStop):
                    _cleanup_module_workdir(pid)
            finally:
                if previous is None:
                    os.environ.pop("MANAZER_BOZP_TEST_TMP", None)
                else:
                    os.environ["MANAZER_BOZP_TEST_TMP"] = previous
            self.assertTrue(link.is_symlink())
            self.assertTrue(target.is_dir())

    def test_isolation_failure_stops_the_sequence(self) -> None:
        calls: list[str] = []

        def execute(module: str) -> tuple[int, str]:
            calls.append(module)
            return 1, "Bubblewrap není k dispozici, testy se nespouštějí.\n"

        report = run_sequence(
            ["tests.test_a", "tests.test_b"],
            execute,
            stream=_Silent(),
        )
        self.assertEqual(calls, ["tests.test_a"])
        self.assertEqual(report.results[0].status, "isolation")
        self.assertEqual(report.not_started, ["tests.test_b"])
        self.assertEqual(report.exit_code, EXIT_ISOLATION)

    def test_completed_failure_is_not_an_isolation_failure(self) -> None:
        output = (
            "Testy se nespouštějí: Proces testu neběží v izolaci Bubblewrap.\n"
            "\nRan 1 test in 0.010s\n\nOK\n"
        )
        status, summary = classify(0, output)
        self.assertEqual(status, "ok")
        self.assertIsNotNone(summary)
        self.assertEqual(EXIT_OK, 0)


def _modules_in_suite(suite: unittest.TestSuite) -> list[str]:
    names: list[str] = []

    def visit(item: unittest.TestSuite | unittest.TestCase) -> None:
        if isinstance(item, unittest.TestSuite):
            for child in item:
                visit(child)
            return
        kind = type(item).__name__
        if kind in {"_FailedTest", "ModuleSkipped"}:
            module = item._testMethodName
        else:
            module = type(item).__module__
        if module not in names:
            names.append(module)

    visit(suite)
    return names


class _Silent:
    def write(self, text: str) -> int:
        return len(text)

    def flush(self) -> None:
        return None
