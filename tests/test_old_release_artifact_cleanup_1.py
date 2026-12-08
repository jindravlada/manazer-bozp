"""Úklid artefaktů starého sestavení nesmí opustit určený prostor."""

from __future__ import annotations

import importlib.util
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CLEANER = PROJECT_ROOT / "packaging" / "clean_old_release_artifacts.py"


def _cleaner():
    spec = importlib.util.spec_from_file_location("clean_old_release_artifacts", CLEANER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(CLEANER), "--root", str(root), *args],
        check=False,
        capture_output=True,
        text=True,
    )


class OldReleaseArtifactCleanupTestCase(unittest.TestCase):
    def test_named_directory_is_removed_and_bytecode_outside_stays(self) -> None:
        with tempfile.TemporaryDirectory(prefix="old-release-clean-") as raw:
            root = Path(raw)
            outside = root / "mimo"
            outside.mkdir()
            secret = outside / "tajny.txt"
            secret.write_text("zůstává", encoding="utf-8")
            bytecode = root / "core" / "__pycache__"
            bytecode.mkdir(parents=True)
            pyc = bytecode / "version.cpython-310.pyc"
            pyc.write_bytes(b"bytecode")
            linked_core = outside / "jiny-core"
            linked_core.mkdir()
            foreign_pyc = linked_core / "version.cpython-310.pyc"
            foreign_pyc.write_bytes(b"cizi")
            (root / "core-link").symlink_to(linked_core, target_is_directory=True)
            artifact = root / "build"
            artifact.mkdir()
            (artifact / "vystup.dat").write_text("smazat", encoding="utf-8")
            outside_link = outside / "odkaz"
            outside_link.symlink_to(secret)
            link_mode = outside_link.lstat().st_mode

            result = _run(root)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(artifact.exists())
            self.assertEqual(secret.read_text(encoding="utf-8"), "zůstává")
            self.assertEqual(pyc.read_bytes(), b"bytecode")
            self.assertEqual(foreign_pyc.read_bytes(), b"cizi")
            self.assertTrue((root / "core-link").is_symlink())
            self.assertEqual(outside_link.lstat().st_mode, link_mode)
            self.assertEqual(os.readlink(outside_link), str(secret))

    def test_symlink_artifact_is_unlinked_without_its_target(self) -> None:
        with tempfile.TemporaryDirectory(prefix="old-release-link-") as raw:
            root = Path(raw)
            target = root / "mimo"
            target.mkdir()
            secret = target / "tajny.txt"
            secret.write_text("cil", encoding="utf-8")
            link = root / "dist"
            link.symlink_to(target, target_is_directory=True)
            target_mode = secret.stat().st_mode

            result = _run(root)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(os.path.lexists(link))
            self.assertTrue(target.is_dir())
            self.assertEqual(secret.read_text(encoding="utf-8"), "cil")
            self.assertEqual(secret.stat().st_mode, target_mode)

    def test_symlink_inside_artifact_does_not_delete_target(self) -> None:
        with tempfile.TemporaryDirectory(prefix="old-release-inner-") as raw:
            root = Path(raw)
            outside = root / "mimo"
            outside.mkdir()
            secret = outside / "knihovna.so"
            secret.write_bytes(b"so")
            secret_mode = secret.lstat().st_mode
            artifact = root / "AppDir"
            artifact.mkdir()
            inner = artifact / "knihovna.so"
            inner.symlink_to(secret)

            result = _run(root)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(artifact.exists())
            self.assertEqual(secret.read_bytes(), b"so")
            self.assertEqual(secret.lstat().st_mode, secret_mode)

    def test_mountpoint_aborts_before_any_deletion(self) -> None:
        with tempfile.TemporaryDirectory(prefix="old-release-mount-") as raw:
            root = Path(raw)
            build = root / "build"
            nested = build / "pripojene"
            nested.mkdir(parents=True)
            (build / "vystup.dat").write_text("zustat", encoding="utf-8")
            (nested / "cizi.dat").write_text("cizi", encoding="utf-8")
            dist = root / "dist"
            dist.mkdir()
            (dist / "druhy.dat").write_text("druhy", encoding="utf-8")
            outside = root / "mimo.txt"
            outside.write_text("mimo", encoding="utf-8")

            clean_artifacts = _cleaner().clean_artifacts

            with self.assertRaises(Exception) as caught:
                clean_artifacts(root, mounts={str(nested)})
            self.assertIn("připojený souborový systém", str(caught.exception))
            self.assertEqual((build / "vystup.dat").read_text(encoding="utf-8"), "zustat")
            self.assertEqual((nested / "cizi.dat").read_text(encoding="utf-8"), "cizi")
            self.assertEqual((dist / "druhy.dat").read_text(encoding="utf-8"), "druhy")
            self.assertEqual(outside.read_text(encoding="utf-8"), "mimo")

    def test_artifact_mount_and_unrelated_prefix_are_distinct(self) -> None:
        _contains_mount = _cleaner()._contains_mount

        with tempfile.TemporaryDirectory(prefix="old-release-prefix-") as raw:
            root = Path(raw)
            build = root / "build"
            extra = root / "build-extra"
            self.assertTrue(_contains_mount(build, {str(build)}))
            self.assertFalse(_contains_mount(build, {str(extra)}))

    def test_mountinfo_escape_and_nested_mount_are_recognized(self) -> None:
        mount_points_from_mountinfo = _cleaner().mount_points_from_mountinfo

        text = (
            "36 35 98:0 / / rw - ext4 /dev/root rw\n"
            "50 36 98:0 /data /tmp/projekt/build\\040data rw - ext4 /dev/sdb rw\n"
            "51 36 99:0 / /tmp/projekt/dist rw - tmpfs tmpfs rw\n"
        )
        points = mount_points_from_mountinfo(text)
        self.assertIn("/tmp/projekt/build data", points)
        self.assertIn("/tmp/projekt/dist", points)
        self.assertIn("/", points)

    def test_foreign_name_and_symlink_root_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="old-release-reject-") as raw:
            root = Path(raw)
            secret = root / "tajny.txt"
            secret.write_text("ne", encoding="utf-8")
            link = root / "odkaz-na-koren"
            link.symlink_to(root, target_is_directory=True)

            foreign = _run(root, "--only", "core")
            self.assertEqual(foreign.returncode, 1)
            self.assertEqual(secret.read_text(encoding="utf-8"), "ne")

            rooted = _run(link)
            self.assertEqual(rooted.returncode, 1)
            self.assertEqual(secret.read_text(encoding="utf-8"), "ne")

    def test_temp_symlink_and_directory_outside_temp_stay(self) -> None:
        with tempfile.TemporaryDirectory(prefix="old-release-temp-") as raw:
            workspace = Path(raw)
            workspace.mkdir(exist_ok=True)
            (workspace / "build").mkdir()
            outside = workspace / "mimo"
            outside.mkdir()
            secret = outside / "tajny.txt"
            secret.write_text("docasne", encoding="utf-8")
            temp_link = Path(tempfile.mkdtemp(prefix="old-release-link-parent-"))
            self.addCleanup(lambda: temp_link.rmdir() if temp_link.is_dir() and not any(temp_link.iterdir()) else None)
            link = Path(tempfile.gettempdir()) / f"old-release-temp-link-{os.getpid()}"
            link.symlink_to(outside, target_is_directory=True)
            self.addCleanup(lambda: link.unlink(missing_ok=True))

            rejected_temp = _run(workspace, "--temp", str(outside))
            self.assertEqual(rejected_temp.returncode, 1, rejected_temp.stderr)
            self.assertEqual(secret.read_text(encoding="utf-8"), "docasne")

            rejected_link = _run(workspace, "--temp", str(link))
            self.assertEqual(rejected_link.returncode, 1, rejected_link.stderr)
            self.assertEqual(secret.read_text(encoding="utf-8"), "docasne")
            self.assertTrue(link.is_symlink())

            real_temp = Path(tempfile.mkdtemp(prefix="old-release-real-temp-"))
            (real_temp / "rozbaleno.txt").write_text("pryc", encoding="utf-8")
            removed = _run(workspace, "--only", "squashfs-root", "--temp", str(real_temp))
            self.assertEqual(removed.returncode, 0, removed.stderr)
            self.assertFalse(real_temp.exists())
            self.assertEqual(secret.read_text(encoding="utf-8"), "docasne")
            self.assertTrue((workspace / "build").is_dir())

    def test_cleanup_does_not_chmod(self) -> None:
        source = CLEANER.read_text(encoding="utf-8")
        self.assertNotIn("chmod", source)
        self.assertNotIn("os.lchmod", source)
        with tempfile.TemporaryDirectory(prefix="old-release-mode-") as raw:
            root = Path(raw)
            artifact = root / ".venv-oldlinux"
            artifact.mkdir()
            inner = artifact / "odkaz"
            target = root / "cil.txt"
            target.write_text("x", encoding="utf-8")
            inner.symlink_to(target)
            target_mode = target.stat().st_mode
            link_mode = inner.lstat().st_mode
            self.assertTrue(stat.S_ISLNK(link_mode))
            result = _run(root, "--only", ".venv-oldlinux")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(artifact.exists())
            self.assertEqual(target.stat().st_mode, target_mode)


if __name__ == "__main__":
    unittest.main()
