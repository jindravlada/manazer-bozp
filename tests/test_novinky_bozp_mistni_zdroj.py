"""Místní zdroj novinek jen ve vývojovém běhu. Na GitHub ani do ostrých dat nesahá."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from moduly.novinky_bozp.sluzby import prijem
from tests.test_novinky_bozp_prijem import TODAY, W45, _balik

FEED = "https://jindravlada.github.io/manazer-bozp-novinky/index.json"


class MistniZdrojTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Path(self._tmp.name) / "uloziste"
        self.zdroj = Path(self._tmp.name) / "zdroj"
        index_raw, files = _balik([W45], sequence=1)
        self.zdroj.mkdir()
        (self.zdroj / "index.json").write_bytes(index_raw)
        for name, raw in files.items():
            path = self.zdroj / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self._env = patch.dict(os.environ, {prijem.ENV_MISTNI_ZDROJ: str(self.zdroj)}, clear=False)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_vyvoj_cte_slozku_a_nesaha_na_sit(self) -> None:
        with self._env, patch.object(prijem, "_stahni", side_effect=AssertionError("sit")):
            vysledek = prijem.prijmi(self.store, today=TODAY)
        self.assertEqual(vysledek.stav, prijem.STAV_ULOZENO)
        self.assertEqual(vysledek.tydny, ("2026-W45",))
        self.assertTrue((self.store / "current" / "prehledy" / "2026-W45.json").is_file())

    def test_vyvoj_odmitne_spatny_otisk(self) -> None:
        (self.zdroj / "prehledy" / "2026-W45.json").write_bytes(b'{"poskozeno":true}\n')
        with self._env, patch.object(prijem, "_stahni", side_effect=AssertionError("sit")):
            poskozeny = prijem.prijmi(self.store, today=TODAY)
        self.assertEqual(poskozeny.stav, prijem.STAV_ZACHOVAN)
        self.assertFalse((self.store / "current").exists())

    def test_symbolicky_odkaz_se_neprijme(self) -> None:
        review = self.zdroj / "prehledy" / "2026-W45.json"
        outside = Path(self._tmp.name) / "mimo.json"
        outside.write_bytes(review.read_bytes())
        review.unlink()
        review.symlink_to(outside)
        with self._env, patch.object(prijem, "_stahni", side_effect=AssertionError("sit")):
            vysledek = prijem.prijmi(self.store, today=date(2026, 11, 18))
        self.assertEqual(vysledek.stav, prijem.STAV_ZACHOVAN)
        self.assertFalse((self.store / "current").exists())

    def test_distribuce_i_jina_adresa_mistni_slozku_ignoruji(self) -> None:
        self.assertEqual(prijem.FEED_INDEX_URL, FEED)
        called: list[str] = []

        def _odmitni(url, transport, timeout, limit):
            called.append(url)
            raise prijem.SitError("server novinek je nedostupný")

        for marker in ({"frozen": True},):
            with self.subTest(frozen=True):
                with (
                    self._env,
                    patch.object(sys, "frozen", True, create=True),
                    patch.object(prijem, "_stahni", side_effect=_odmitni),
                ):
                    vysledek = prijem.prijmi(self.store, today=TODAY)
                self.assertEqual(vysledek.stav, prijem.STAV_ZACHOVAN)
                self.assertEqual(called, [FEED])
                self.assertFalse((self.store / "current").exists())
                called.clear()

        for key in ("APPIMAGE", "APPDIR"):
            with self.subTest(key=key):
                with (
                    self._env,
                    patch.dict(os.environ, {key: "/tmp/ManazerBOZP.AppImage"}, clear=False),
                    patch.object(prijem, "_stahni", side_effect=_odmitni),
                ):
                    vysledek = prijem.prijmi(self.store, today=TODAY)
                self.assertIsNone(prijem.mistni_zdroj())
                self.assertEqual(vysledek.stav, prijem.STAV_ZACHOVAN)
                self.assertEqual(called, [FEED])
                called.clear()

        with self._env, patch.object(prijem, "_stahni", side_effect=_odmitni) as stazeni:
            prijem.prijmi(
                self.store,
                url="http://127.0.0.1:9/index.json",
                transport=prijem.TRANSPORT_LOOPBACK,
                today=TODAY,
            )
        self.assertEqual(stazeni.call_args.args[0], "http://127.0.0.1:9/index.json")

    def test_chybejici_slozka_se_neprepne_na_verejnou_adresu(self) -> None:
        missing = str(Path(self._tmp.name) / "neni")
        with (
            patch.dict(os.environ, {prijem.ENV_MISTNI_ZDROJ: missing}, clear=False),
            patch.object(prijem, "_stahni", side_effect=AssertionError("sit")),
        ):
            vysledek = prijem.prijmi(self.store, today=TODAY)
        self.assertEqual(vysledek.stav, prijem.STAV_ZACHOVAN)
        self.assertFalse(self.store.exists())


if __name__ == "__main__":
    unittest.main()
