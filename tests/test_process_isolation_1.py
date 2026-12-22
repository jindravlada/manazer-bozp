"""Trvalé zkoušky izolace testů. Pracují s umělými cestami a schránkou běhu."""

from __future__ import annotations

import importlib
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import core.testing.isolation as isolation
from tests.sandbox_runner import (
    assert_work_parent_safe,
    bwrap_argv,
    project_root,
    removal_is_allowed,
    remove_owned_workdir,
)


def _mounts(text: str) -> list[isolation.Mount]:
    return isolation.parse_mountinfo(text)


_DATA = "/home/user/.local/share/manazer-bozp"
_MOUNT_OK = """
22 1 8:1 / / ro - ext4 /dev/sda1 ro
23 22 0:45 / /home/user/.local/share/manazer-bozp rw - tmpfs tmpfs rw
24 22 8:1 / /tmp rw - ext4 /dev/sda1 rw
"""
_MOUNT_REAL = """
22 1 8:1 / / ro - ext4 /dev/sda1 ro
23 22 8:1 / /home/user/.local/share/manazer-bozp ro - ext4 /dev/sda1 ro
"""
_MOUNT_WRITABLE_ROOT = """
22 1 8:1 / / rw - ext4 /dev/sda1 rw
23 22 0:45 / /home/user/.local/share/manazer-bozp rw - tmpfs tmpfs rw
"""


class ProcessIsolationTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_isolated_process_enables_faulthandler(self) -> None:
        import faulthandler

        self.assertTrue(faulthandler.is_enabled())

    def test_imported_unittest_is_not_a_test_signal(self) -> None:
        self.assertIn("unittest", sys.modules)
        self.assertFalse(isolation.launch_is_test(["main.py"], {}))
        self.assertTrue(
            isolation.launch_is_test(
                ["/usr/lib/python3.14/unittest/__main__.py"],
                {},
            )
        )
        self.assertTrue(
            isolation.launch_is_test(["tests/test_process_isolation_1.py"], {})
        )
        self.assertTrue(
            isolation.launch_is_test(["python -m unittest"], {})
        )
        self.assertTrue(isolation.launch_is_runner(["python -m tests"]))
        self.assertTrue(isolation.launch_is_runner(["/tmp/tests/__main__.py"]))
        self.assertFalse(isolation.launch_is_test(["python -m tests"], {}))
        self.assertFalse(isolation.launch_is_test(["/tmp/tests/__main__.py"], {}))

    def test_later_mount_on_the_same_point_wins(self) -> None:
        mounts = _mounts(
            "1 0 8:1 / /tmp ro - tmpfs tmpfs rw\n"
            "2 1 0:2 / /tmp rw - tmpfs tmpfs rw\n"
        )
        mount = isolation.covering_mount(Path("/tmp"), mounts)
        self.assertIsNotNone(mount)
        assert mount is not None
        self.assertFalse(mount.readonly)

    def test_mountinfo_unescapes_spaces(self) -> None:
        mounts = _mounts(
            "1 0 0:1 / /home/user/My\\040data ro - tmpfs tmpfs ro\n"
        )
        self.assertEqual(mounts[0].point, "/home/user/My data")
        self.assertEqual(mounts[0].fstype, "tmpfs")
        self.assertTrue(mounts[0].readonly)

    def test_tmpfs_and_different_inode_is_enough(self) -> None:
        reason = isolation.filesystem_isolation_failure(
            _mounts(_MOUNT_OK),
            Path(_DATA),
            "8:1",
            "0:45",
            True,
        )
        self.assertIsNone(reason)

    def test_same_inode_is_rejected_even_on_tmpfs(self) -> None:
        reason = isolation.filesystem_isolation_failure(
            _mounts(_MOUNT_OK),
            Path(_DATA),
            "0:45",
            "0:45",
            True,
        )
        self.assertIn("stále dostupný", reason or "")

    def test_different_inode_on_real_filesystem_is_rejected(self) -> None:
        reason = isolation.filesystem_isolation_failure(
            _mounts(_MOUNT_REAL),
            Path(_DATA),
            "9:9",
            "8:1",
            True,
        )
        self.assertIn("není ve schránce nepřístupný", reason or "")

    def test_writable_root_is_rejected(self) -> None:
        reason = isolation.filesystem_isolation_failure(
            _mounts(_MOUNT_WRITABLE_ROOT),
            Path(_DATA),
            "8:1",
            "0:45",
            True,
        )
        self.assertIn("není jen pro čtení", reason or "")

    def test_missing_data_on_read_only_root_is_accepted(self) -> None:
        reason = isolation.filesystem_isolation_failure(
            _mounts("22 1 8:1 / / ro - ext4 /dev/sda1 ro\n"),
            Path(_DATA),
            "-",
            None,
            False,
        )
        self.assertIsNone(reason)

    def test_live_process_is_inside_bubblewrap(self) -> None:
        isolation.assert_process_isolated()
        self.assertTrue(isolation.sandbox_parent_is_bwrap())
        mounts = isolation.parse_mountinfo(
            Path("/proc/self/mountinfo").read_text(encoding="utf-8")
        )
        home_mount = isolation.covering_mount(isolation.account_home(), mounts)
        self.assertIsNotNone(home_mount)
        assert home_mount is not None
        self.assertTrue(home_mount.readonly)
        work_mount = isolation.covering_mount(Path("/tmp"), mounts)
        self.assertIsNotNone(work_mount)
        assert work_mount is not None
        self.assertFalse(work_mount.readonly)
        runtime_bus = Path("/run/user") / str(os.getuid()) / "bus"
        self.assertFalse(runtime_bus.exists())

    def test_redirected_home_stays_in_use(self) -> None:
        temporary = Path("/tmp/vlastni-domov-testu")
        with patch.object(isolation.Path, "home", return_value=temporary):
            base = isolation.resolve_storage_base()
        self.assertEqual(
            base,
            temporary / ".local" / "share" / "manazer-bozp",
        )

    def test_symlink_data_root_is_rejected(self) -> None:
        link = Path("/tmp/odkaz-na-data-testu")
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(isolation.conventional_user_data_dir())
        try:
            with patch.object(
                isolation.Path, "home", return_value=isolation.account_home()
            ):
                with patch.dict(os.environ, {isolation.ENV_DATA_ROOT: str(link)}):
                    with self.assertRaises(isolation.TestIsolationError):
                        isolation.resolve_storage_base()
        finally:
            if link.is_symlink() or link.exists():
                link.unlink()

    def test_relative_data_root_is_rejected(self) -> None:
        with patch.object(
            isolation.Path, "home", return_value=isolation.account_home()
        ):
            with patch.dict(os.environ, {isolation.ENV_DATA_ROOT: "relativni"}):
                with self.assertRaises(isolation.TestIsolationError):
                    isolation.resolve_storage_base()

    def test_production_formula_does_not_create_directories(self) -> None:
        self.assertFalse(isolation.launch_is_test(["main.py"], {}))
        base = isolation.production_storage_base()
        self.assertEqual(base, Path.home() / ".local" / "share" / isolation.APP_NAME)

    def test_work_parent_rejects_user_data(self) -> None:
        with self.assertRaises(isolation.TestIsolationError):
            assert_work_parent_safe(isolation.conventional_user_data_dir())

    def test_sandbox_profile_keeps_host_read_only(self) -> None:
        argv = bwrap_argv(
            ["python", "-m", "unittest", "tests.example"],
            Path("/tmp/work-profile"),
            isolation.user_data_mount_paths(),
            {"A": "b"},
            "bwrap",
        )
        self.assertIn("--clearenv", argv)
        self.assertIn("--disable-userns", argv)
        self.assertIn("--die-with-parent", argv)
        self.assertIn("--unshare-ipc", argv)
        self.assertNotIn("--forward-fd", argv)
        self.assertNotIn("--unshare-net", argv)
        self.assertNotIn("--dev-bind", argv)
        self.assertIn(str(isolation.conventional_user_data_dir()), argv)
        bind_at = argv.index("--ro-bind")
        self.assertEqual(argv[bind_at : bind_at + 3], ["--ro-bind", "/", "/"])
        self.assertEqual(
            argv[-5:],
            ["--", "python", "-m", "unittest", "tests.example"],
        )

    def test_cleanup_does_not_follow_symlink(self) -> None:
        root = Path(tempfile.mkdtemp())
        name = "manazer-bozp-test-9-" + ("a" * 32)
        owned = root / name
        owned.mkdir()
        info = owned.lstat()
        self.assertTrue(stat.S_ISDIR(info.st_mode))
        foreign = root / "cizi"
        foreign.mkdir()
        kept = foreign / "cizi.txt"
        kept.write_text("cizi\n", encoding="utf-8")
        self.assertTrue(removal_is_allowed(owned, name, info.st_dev, info.st_ino))
        owned.rename(root / "puvodni")
        link = root / name
        link.symlink_to(foreign, target_is_directory=True)
        self.assertFalse(removal_is_allowed(link, name, info.st_dev, info.st_ino))
        remove_owned_workdir(link, name, info.st_dev, info.st_ino)
        self.assertEqual(kept.read_text(encoding="utf-8"), "cizi\n")
        self.assertTrue(link.is_symlink())

    def test_direct_pytest_is_rejected(self) -> None:
        marker_dir = Path(tempfile.mkdtemp())
        marker = marker_dir / "marker"
        environment = os.environ.copy()
        environment["MANAZER_BOZP_REJECT_MARKER"] = str(marker)
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/isolation_reject_probe.py"],
            cwd=project_root(),
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("python -m tests", completed.stderr + completed.stdout)
        self.assertFalse(marker.exists())

    def test_direct_unittest_is_rejected(self) -> None:
        marker_dir = Path(tempfile.mkdtemp())
        marker = marker_dir / "marker"
        environment = os.environ.copy()
        environment["MANAZER_BOZP_REJECT_MARKER"] = str(marker)
        completed = subprocess.run(
            [sys.executable, "-m", "unittest", "tests.isolation_reject_probe"],
            cwd=project_root(),
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("python -m tests", completed.stderr)
        self.assertFalse(marker.exists())

    def test_storage_opens_isolated_root(self) -> None:
        import core.services.storage_service as storage_module

        with patch.object(
            isolation.Path, "home", return_value=isolation.account_home()
        ):
            importlib.reload(storage_module)
        base = Path(os.path.realpath(storage_module.storage_service.base))
        user_data = Path(os.path.realpath(isolation.conventional_user_data_dir()))
        self.assertNotEqual(base, user_data)
        self.assertFalse(base.is_relative_to(user_data))
        self.assertFalse(user_data.is_relative_to(base))
        self.assertTrue(
            str(storage_module.storage_service.base).startswith("/tmp/data-root")
        )
