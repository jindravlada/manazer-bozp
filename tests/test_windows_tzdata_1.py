"""Časová zóna Europe/Prague ve Windows balíčku bez systémové databáze."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, reset_tzpath

from core.packaging.windows_qt_bundle import pyinstaller_arguments

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PRAGUE_KEY = "Europe/Prague"


class WindowsTzdata1TestCase(unittest.TestCase):
    def test_windows_dependencies_and_pyinstaller_collect_tzdata(self) -> None:
        requirements = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("tzdata==2026.6", requirements)
        command = pyinstaller_arguments([])
        self.assertEqual(command[command.index("--collect-all") + 1], "tzdata")

        from PyInstaller.utils.hooks import collect_all

        datas, _binaries, hidden = collect_all("tzdata")
        self.assertIn("tzdata", hidden)
        self.assertIn("tzdata.zoneinfo.Europe", hidden)
        self.assertTrue(
            any(source.endswith("/zoneinfo/Europe/Prague") for source, _dest in datas)
        )

    def test_prague_without_system_timezone_database(self) -> None:
        reset_tzpath(to=[])
        ZoneInfo.clear_cache()
        try:
            prague = ZoneInfo(PRAGUE_KEY)
            self.assertEqual(prague.key, PRAGUE_KEY)
            self.assertEqual(
                datetime(2026, 1, 15, 12, tzinfo=prague).utcoffset(),
                timedelta(hours=1),
            )
            self.assertEqual(
                datetime(2026, 7, 15, 12, tzinfo=prague).utcoffset(),
                timedelta(hours=2),
            )
            self.assertEqual(
                datetime(2026, 3, 29, 1, 30, tzinfo=prague).utcoffset(),
                timedelta(hours=1),
            )
            self.assertEqual(
                datetime(2026, 3, 29, 3, 30, tzinfo=prague).utcoffset(),
                timedelta(hours=2),
            )
            self.assertEqual(
                datetime(2026, 10, 25, 2, 30, tzinfo=prague, fold=0).utcoffset(),
                timedelta(hours=2),
            )
            self.assertEqual(
                datetime(2026, 10, 25, 2, 30, tzinfo=prague, fold=1).utcoffset(),
                timedelta(hours=1),
            )
        finally:
            reset_tzpath()
            ZoneInfo.clear_cache()
