"""Otisk databáze na dočasných souborech. Skutečná databáze se nečte."""

from __future__ import annotations

import stat
import tempfile
import unittest
from pathlib import Path

from core.testing.isolation import conventional_user_data_dir
from tests.regression_fingerprint import (
    FingerprintError,
    compare,
    load_fingerprint,
    main,
    read_fingerprint,
    user_database_path,
)


class FingerprintTests(unittest.TestCase):
    def test_path_uses_the_account_data_directory(self) -> None:
        self.assertEqual(
            user_database_path(),
            conventional_user_data_dir() / "databaze" / "manager_bozp.db",
        )

    def test_same_temporary_file_matches(self) -> None:
        with self._file(b"stejny obsah\n") as path:
            start = read_fingerprint(path)
            end = read_fingerprint(path)
            self.assertEqual(compare(start, end), "shoda")
            self.assertEqual(load_fingerprint(start.text()), start)

    def test_changed_temporary_file_does_not_match(self) -> None:
        with self._file(b"puvodni\n") as path:
            start = read_fingerprint(path)
            path.write_bytes(b"jiny\n")
            end = read_fingerprint(path)
            self.assertEqual(compare(start, end), "rozdil")

    def test_missing_file_is_not_a_fingerprint(self) -> None:
        missing = Path(self.id().replace(".", "-"))
        with self.assertRaises(FingerprintError):
            read_fingerprint(Path("/tmp") / missing.name)

    def test_unreadable_file_is_not_a_fingerprint(self) -> None:
        with self._file(b"tajne\n") as path:
            path.chmod(0)
            try:
                with self.assertRaises(FingerprintError):
                    read_fingerprint(path)
            finally:
                path.chmod(stat.S_IRUSR | stat.S_IWUSR)

    def test_directory_is_not_a_fingerprint(self) -> None:
        with self.assertRaises(FingerprintError):
            read_fingerprint(Path("/tmp"))

    def test_two_missing_values_are_not_a_match(self) -> None:
        self.assertEqual(compare(None, None), "nespustit")

    def test_missing_end_is_a_security_failure(self) -> None:
        with self._file(b"zacatek\n") as path:
            start = read_fingerprint(path)
        self.assertEqual(compare(start, None), "bezpecnost")

    def test_placeholder_record_does_not_match(self) -> None:
        with self.assertRaises(FingerprintError):
            load_fingerprint("CHYBI\nCHYBI\n")
        self.assertEqual(compare(None, None), "nespustit")

    def test_command_accepts_a_temporary_file_and_rejects_a_missing_end(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "data.db"
            source.write_bytes(b"obsah\n")
            saved = root / "vychozi.txt"
            report = root / "souhrn.txt"
            self.assertEqual(main(["cti", "--soubor", str(source), "--vystup", str(saved)]), 0)
            self.assertEqual(
                main(["porovnej", "--vychozi", str(saved), "--soubor", str(source), "--vystup", str(report)]),
                0,
            )
            self.assertIn("otisk_shoda: ano\n", report.read_text(encoding="utf-8"))
            source.write_bytes(b"zmena\n")
            self.assertEqual(
                main(["porovnej", "--vychozi", str(saved), "--soubor", str(source)]),
                1,
            )
            source.unlink()
            self.assertEqual(
                main(["porovnej", "--vychozi", str(saved), "--soubor", str(source), "--vystup", str(report)]),
                2,
            )
            text = report.read_text(encoding="utf-8")
            self.assertIn("otisk_shoda: ne\n", text)
            self.assertIn("otisk_stav: bezpecnost\n", text)
            saved.write_text("CHYBI\nCHYBI\n", encoding="utf-8")
            self.assertEqual(
                main(["porovnej", "--vychozi", str(saved), "--soubor", str(source), "--vystup", str(report)]),
                3,
            )
            self.assertIn("otisk_shoda: ne\n", report.read_text(encoding="utf-8"))
            self.assertEqual(main(["cti", "--soubor", str(source), "--vystup", str(saved)]), 3)
            self.assertEqual(saved.read_text(encoding="utf-8"), "CHYBI\nCHYBI\n")

    def _file(self, content: bytes):
        from contextlib import contextmanager

        @contextmanager
        def opened():
            handle = tempfile.NamedTemporaryFile(delete=False)
            try:
                handle.write(content)
                handle.close()
                yield Path(handle.name)
            finally:
                path = Path(handle.name)
                if path.exists():
                    path.chmod(stat.S_IRUSR | stat.S_IWUSR)
                    path.unlink()

        return opened()


if __name__ == "__main__":
    unittest.main()
