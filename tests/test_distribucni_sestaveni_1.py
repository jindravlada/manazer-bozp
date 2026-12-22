"""Kontrola sestavovacích skriptů a úplnosti distribučního balíčku.

Ověřuje jen sestavovací mechanismy. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECKER = PROJECT_ROOT / "packaging" / "overit_distribucni_balicek.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "overit_distribucni_balicek",
        CHECKER,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _touch(path: Path, payload: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


class DistribucniSestaveni1TestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.checker = _load_checker()
        self.tmp = Path(tempfile.mkdtemp(prefix="distribucni-sestaveni-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_skripty_kontroluji_qtcharts_odt_a_xlsx(self) -> None:
        release = (PROJECT_ROOT / "build_release.sh").read_text(encoding="utf-8")
        oldlinux = (PROJECT_ROOT / "build_old_release.sh").read_text(encoding="utf-8")
        windows = (PROJECT_ROOT / "build_windows.bat").read_text(encoding="utf-8")
        for text in (release, oldlinux, windows):
            self.assertIn("overit_distribucni_balicek.py", text)
        self.assertIn("--hidden-import PySide6.QtCharts", release)
        self.assertIn("--hidden-import PySide6.QtCharts", oldlinux)
        self.assertIn("libQt6Charts.so.6", release)
        self.assertIn("libQt6Charts.so.6", oldlinux)
        self.assertIn("--hidden-import openpyxl", oldlinux)
        self.assertIn("--hidden-import et_xmlfile", oldlinux)

    def test_zdroj_ma_tricet_sablon_vcetne_statisticke_zpravy(self) -> None:
        sablony = self.checker.zdrojove_odt(PROJECT_ROOT)
        self.assertEqual(len(sablony), 30)
        self.assertIn(self.checker.STATISTICKA_SABLONA, sablony)
        schema = (PROJECT_ROOT / self.checker.IMPORTNI_SCHEMA).read_text(encoding="utf-8")
        self.assertIn("cas_urazu", schema)
        self.assertIn("misto_urazu", schema)

    def test_uplny_linuxovy_strom_projde_kontrolou_odt_a_qtcharts(self) -> None:
        zdroj, balicek = self._pripravit_strom(windows=False)
        koren = self.checker.koren_balicku(balicek)
        self.assertEqual(self.checker.chybejici_qtcharts(koren, windows=False), [])
        self.assertEqual(self.checker.chybejici_odt(koren, zdroj), [])
        self.assertEqual(self.checker.chybejici_importni_schema(koren, zdroj), [])
        self.assertEqual(self.checker.nalezene_provozni_soubory(koren), [])

    def test_chybejici_sablona_qtcharts_nebo_provozni_data_kontrolu_zastavi(self) -> None:
        zdroj, balicek = self._pripravit_strom(windows=False)
        koren = self.checker.koren_balicku(balicek)
        (koren / self.checker.STATISTICKA_SABLONA).unlink()
        self.assertTrue(self.checker.chybejici_odt(koren, zdroj))
        (koren / "PySide6/Qt/lib/libQt6Charts.so.6").unlink()
        self.assertIn(
            "PySide6/Qt/lib/libQt6Charts.so.6",
            self.checker.chybejici_qtcharts(koren, windows=False),
        )
        _touch(koren / "databaze" / "manager_bozp.db")
        nalezene = self.checker.nalezene_provozni_soubory(koren)
        self.assertTrue(any(item.endswith("manager_bozp.db") for item in nalezene))
        self.assertIn("databaze", nalezene)

    def test_aktualni_sestaveny_strom_obsahuje_xlsx_moduly(self) -> None:
        dist = PROJECT_ROOT / "dist" / "ManazerBOZP"
        if not (dist / "ManazerBOZP").is_file():
            self.skipTest("Sestavený linuxový strom zatím není k dispozici.")
        koren = self.checker.koren_balicku(dist)
        missing = self.checker.chybejici_xlsx_moduly(dist / "ManazerBOZP", koren)
        self.assertEqual(missing, [])

    def _pripravit_strom(self, windows: bool) -> tuple[Path, Path]:
        zdroj = self.tmp / "zdroj"
        balicek = self.tmp / "balicek"
        koren = balicek / "_internal"
        for relative in self.checker.zdrojove_odt(PROJECT_ROOT):
            _touch(zdroj / relative, (PROJECT_ROOT / relative).read_bytes())
            _touch(koren / relative, (PROJECT_ROOT / relative).read_bytes())
        schema = PROJECT_ROOT / self.checker.IMPORTNI_SCHEMA
        _touch(zdroj / self.checker.IMPORTNI_SCHEMA, schema.read_bytes())
        _touch(koren / self.checker.IMPORTNI_SCHEMA, schema.read_bytes())
        if windows:
            _touch(balicek / "ManazerBOZP.exe")
            for relative in self.checker.WINDOWS_QTCHARTS:
                _touch(koren / relative)
        else:
            _touch(balicek / "ManazerBOZP")
            for relative in self.checker.LINUX_QTCHARTS:
                _touch(koren / relative)
        return zdroj, balicek


if __name__ == "__main__":
    unittest.main()
