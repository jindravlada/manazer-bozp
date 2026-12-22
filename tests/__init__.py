"""Testovací balíček. Izolace procesu se ověří dřív než import aplikace."""

from __future__ import annotations

import sys

from core.testing.isolation import TestIsolationError, enforce_supported_test_launch, launch_is_runner


def _launch_is_regression_controller(argv: list[str]) -> bool:
    """Proces řadiče jen zakládá další ``python -m tests``. Aplikaci nenačítá."""
    if not argv:
        return False
    argv0 = argv[0]
    marker = " -m "
    if marker in argv0 and argv0.rsplit(marker, 1)[1].strip() == "tests.regression_runner":
        return True
    normalized = argv0.replace("\\", "/")
    return normalized.endswith("/tests/regression_runner.py")


if launch_is_runner(sys.argv) or _launch_is_regression_controller(sys.argv):
    # Spouštěč v tests/__main__.py teprve zakládá schránku. Aplikaci nenačítá.
    pass
else:
    try:
        enforce_supported_test_launch()
    except TestIsolationError as exc:
        print(f"Testy se nespouštějí: {exc}", file=sys.stderr)
        raise SystemExit(2) from None

    import faulthandler
    import os
    import unittest

    faulthandler.enable(file=sys.stderr, all_threads=True)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # Zapne ensure_current_schema_if_needed() v db_isolation (pouze testy).
    os.environ["MANAGER_BOZP_TEST_AUTO_SCHEMA"] = "1"

    _original_testcase_run = unittest.TestCase.run

    def _run_with_schema_guard(self: unittest.TestCase, result=None):
        """Před a po každém testu zajistí aktuální schéma na aktivní testovací DB."""
        from tests.db_isolation import ensure_current_schema_if_needed

        if not getattr(self, "bozp_skip_schema_guard", False):
            try:
                ensure_current_schema_if_needed()
            except TestIsolationError:
                raise
            except Exception:
                pass

        outcome = _original_testcase_run(self, result)

        if not getattr(self, "bozp_skip_schema_guard", False):
            try:
                ensure_current_schema_if_needed()
            except TestIsolationError:
                raise
            except Exception:
                pass

        return outcome

    unittest.TestCase.run = _run_with_schema_guard  # type: ignore[method-assign]
