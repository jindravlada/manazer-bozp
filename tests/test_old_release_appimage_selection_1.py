"""Výběr AppImage vytvořené právě probíhajícím starším sestavením."""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT_ROOT / "build_old_release.sh"
START = "# --- vyber-vystupni-appimage ---"
END = "# --- konec-vyber-vystupni-appimage ---"
OLDER = (
    "Manazer-BOZP-4.1.0-x86_64.AppImage",
    "Manazer-BOZP-4.2.0-x86_64.AppImage",
    "ManagerBOZP.AppImage",
    "ManagerBOZP-4.3.0.AppImage",
    "linuxdeploy-x86_64.AppImage",
)


def _selection_functions() -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    start = text.index(START)
    end = text.index(END, start)
    return text[start:end]


def _run(directory: Path, body: str) -> subprocess.CompletedProcess[str]:
    script = "set -euo pipefail\n" + _selection_functions() + "\n" + body
    return subprocess.run(
        ["bash", "-c", script],
        cwd=directory,
        capture_output=True,
        text=True,
        check=False,
    )


def _snapshot_pair(directory: Path) -> tuple[Path, Path]:
    before = directory / "before.txt"
    after = directory / "after.txt"
    completed = _run(
        directory,
        f'snapshot_appimages "{before}"\n',
    )
    if completed.returncode != 0:
        raise AssertionError(completed.stderr or completed.stdout)
    return before, after


class OldReleaseAppImageSelectionTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="old-release-appimage-")
        self.root = Path(self._tmp.name)
        self.originals: dict[str, bytes] = {}
        for name in OLDER:
            path = self.root / name
            payload = f"starší balíček {name}\n".encode()
            path.write_bytes(payload)
            path.chmod(0o755)
            self.originals[name] = payload

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _older_unchanged(self) -> None:
        for name, payload in self.originals.items():
            path = self.root / name
            self.assertTrue(path.is_file(), name)
            self.assertEqual(path.read_bytes(), payload, name)

    def test_new_package_is_renamed_and_older_packages_stay(self) -> None:
        before, after = _snapshot_pair(self.root)
        created = self.root / "Manažer_BOZP_4.3.0-x86_64.AppImage"
        created.write_bytes("nové sestavení\n".encode())
        os.utime(self.root / "linuxdeploy-x86_64.AppImage", None)
        completed = _run(
            self.root,
            "\n".join(
                (
                    f'snapshot_appimages "{after}"',
                    f'publish_built_appimage "{before}" "{after}"',
                )
            ),
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        result = self.root / "ManagerBOZP-oldlinux.AppImage"
        self.assertEqual(result.read_bytes(), "nové sestavení\n".encode())
        self.assertFalse(created.exists())
        self.assertEqual(stat.S_IMODE(result.stat().st_mode), 0o755)
        self._older_unchanged()

    def test_several_older_packages_without_new_output_are_not_touched(self) -> None:
        before, after = _snapshot_pair(self.root)
        os.utime(self.root / "linuxdeploy-x86_64.AppImage", None)
        completed = _run(
            self.root,
            "\n".join(
                (
                    f'snapshot_appimages "{after}"',
                    f'publish_built_appimage "{before}" "{after}"',
                )
            ),
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("nebyl vytvořen", completed.stdout)
        self.assertFalse((self.root / "ManagerBOZP-oldlinux.AppImage").exists())
        self._older_unchanged()

    def test_ambiguous_new_packages_stop_without_renaming(self) -> None:
        before, after = _snapshot_pair(self.root)
        first = self.root / "Manažer_BOZP_4.3.0-x86_64.AppImage"
        second = self.root / "ManagerBOZP-novy.AppImage"
        first.write_bytes("první\n".encode())
        second.write_bytes("druhý\n".encode())
        completed = _run(
            self.root,
            "\n".join(
                (
                    f'snapshot_appimages "{after}"',
                    f'publish_built_appimage "{before}" "{after}"',
                )
            ),
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("nelze určit", completed.stdout)
        self.assertTrue(first.is_file())
        self.assertTrue(second.is_file())
        self.assertFalse((self.root / "ManagerBOZP-oldlinux.AppImage").exists())
        self._older_unchanged()


if __name__ == "__main__":
    unittest.main()
