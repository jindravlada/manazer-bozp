"""Selhání zápisu nesmí rozbít poslední platnou kopii. Jen dočasná složka."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from moduly.novinky_bozp.sluzby import prijem
from tests.test_novinky_bozp_prijem import TODAY, W45, W46, _balik


class UlozeniTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.store = self.root / "novinky"
        self.source = self.root / "zdroj"
        self._env = patch.dict(os.environ, {prijem.ENV_MISTNI_ZDROJ: str(self.source)}, clear=False)
        self._env.start()
        self._install([W45], 1)
        first = prijem.prijmi(self.store, today=TODAY)
        self.assertEqual(first.stav, prijem.STAV_ULOZENO)
        self.good = (self.store / "current" / "prehledy" / "2026-W45.json").read_bytes()

    def tearDown(self) -> None:
        self._env.stop()
        self._tmp.cleanup()

    def test_selhani_zapisu_docasne_slozky(self) -> None:
        self._install([W45, W46], 2)
        real = prijem._zapis

        def zapis(path, data):
            if ".staging" in path.parts and path.name != "index.json":
                raise OSError("docasny zapis")
            return real(path, data)

        with patch.object(prijem, "_zapis", side_effect=zapis):
            result = prijem.prijmi(self.store, today=TODAY)
        self._zustala_puvodni(result)

    def test_selhani_presunu_aktualni_kopie(self) -> None:
        self._install([W45, W46], 2)
        real = os.replace

        def replace(src, dst):
            if Path(src).name == "current" and Path(dst).name == "previous":
                raise OSError("presun")
            return real(src, dst)

        with patch("os.replace", side_effect=replace):
            result = prijem.prijmi(self.store, today=TODAY)
        self._zustala_puvodni(result)

    def test_selhani_vymeny_za_novou_kopii(self) -> None:
        self._install([W45, W46], 2)
        real = os.replace

        def replace(src, dst):
            if Path(src).name == ".staging" and Path(dst).name == "current":
                raise OSError("vymena")
            return real(src, dst)

        with patch("os.replace", side_effect=replace):
            result = prijem.prijmi(self.store, today=TODAY)
        self._zustala_puvodni(result)

    def test_selhani_zapisu_stavu(self) -> None:
        self._install([W45, W46], 2)
        real = prijem._zapis

        def zapis(path, data):
            if path.name == "stav.json":
                raise OSError("stav")
            return real(path, data)

        with patch.object(prijem, "_zapis", side_effect=zapis):
            result = prijem.prijmi(self.store, today=TODAY)
        self._zustala_puvodni(result)
        self.assertEqual(json.loads((self.store / "stav.json").read_text(encoding="utf-8"))["sequence"], 1)
        self.assertFalse((self.store / "current" / "prehledy" / "2026-W46.json").exists())

    def test_dalsi_cteni_opravi_nedokoncenou_vymenu(self) -> None:
        current = self.store / "current"
        shutil.copytree(current, self.store / "previous")
        (current / "index.json").write_bytes(b'{"rozbite": true}\n')
        (current / "prehledy" / "2026-W46.json").write_bytes(b"{}\n")
        prehledy = prijem.nacti_prehledy(self.store)
        self.assertEqual([item.week_id for item in prehledy], ["2026-W45"])
        self.assertEqual((self.store / "current" / "prehledy" / "2026-W45.json").read_bytes(), self.good)
        self.assertFalse((self.store / "current" / "prehledy" / "2026-W46.json").exists())
        self.assertFalse((self.store / ".nedokoncene").exists())
        self.assertFalse((self.store / ".staging").exists())

    def test_prazdny_seznam_pri_vypadku_zustane_a_po_zapisu_se_nevrati(self) -> None:
        self._install([W45, W46], 2)
        self.assertEqual(prijem.prijmi(self.store, today=TODAY).stav, prijem.STAV_ULOZENO)
        self._install([], 3)
        real = prijem._zapis

        def zapis(path, data):
            if path.name == "stav.json":
                raise OSError("stav")
            return real(path, data)

        with patch.object(prijem, "_zapis", side_effect=zapis):
            failed = prijem.prijmi(self.store, today=TODAY)
        self.assertEqual(failed.stav, prijem.STAV_ZACHOVAN)
        self.assertEqual(
            [item.week_id for item in prijem.nacti_prehledy(self.store)],
            ["2026-W46", "2026-W45"],
        )
        self.assertEqual(json.loads((self.store / "stav.json").read_text(encoding="utf-8"))["sequence"], 2)

        cleared = prijem.prijmi(self.store, today=TODAY)
        self.assertEqual(cleared.stav, prijem.STAV_ULOZENO)
        self.assertEqual(cleared.tydny, ())
        fiction = (self.store / "previous" / "prehledy" / "2026-W45.json").read_bytes()
        self.assertTrue((self.store / "previous" / "prehledy" / "2026-W46.json").is_file())

        current = self.store / "current"
        (current / "index.json").write_bytes(b'{"rozbite": true}\n')
        self.assertEqual(prijem.nacti_prehledy(self.store), ())
        self.assertEqual(prijem.nacti(self.store).tydny, ())
        self.assertFalse((current / "prehledy" / "2026-W45.json").exists())
        self.assertFalse((current / "prehledy" / "2026-W46.json").exists())
        self.assertEqual((self.store / "previous" / "prehledy" / "2026-W45.json").read_bytes(), fiction)
        self.assertFalse((self.store / ".nedokoncene").exists())
        self.assertFalse((self.store / ".staging").exists())

    def test_dokoncena_aktualizace_se_nevraci(self) -> None:
        self._install([W45, W46], 2)
        result = prijem.prijmi(self.store, today=TODAY)
        self.assertEqual(result.stav, prijem.STAV_ULOZENO)
        self.assertEqual([item.week_id for item in prijem.nacti_prehledy(self.store)], ["2026-W46", "2026-W45"])
        again = prijem.prijmi(self.store, today=TODAY)
        self.assertEqual(again.stav, prijem.STAV_BEZE_ZMENY)
        self.assertEqual([item.week_id for item in prijem.nacti_prehledy(self.store)], ["2026-W46", "2026-W45"])

    def _install(self, documents, sequence: int) -> None:
        index_raw, files = _balik(documents, sequence=sequence)
        if self.source.exists():
            shutil.rmtree(self.source)
        self.source.mkdir()
        (self.source / "index.json").write_bytes(index_raw)
        for name, raw in files.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)

    def _zustala_puvodni(self, result: prijem.Vysledek) -> None:
        self.assertEqual(result.stav, prijem.STAV_ZACHOVAN)
        self.assertEqual(result.tydny, ("2026-W45",))
        self.assertEqual((self.store / "current" / "prehledy" / "2026-W45.json").read_bytes(), self.good)
        self.assertEqual([item.week_id for item in prijem.nacti_prehledy(self.store)], ["2026-W45"])
        self.assertFalse((self.store / ".staging").exists())
        self.assertFalse((self.store / ".nedokoncene").exists())


if __name__ == "__main__":
    unittest.main()
