"""Automatická kontrola novinek. Na GitHub nesahá a databázi aplikace nemění."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from moduly.novinky_bozp.constants import SETTINGS_AUTO_LABEL
from moduly.novinky_bozp.sluzby.plan import (
    PRAGUE,
    automaticka_kontrola_povolena,
    brana,
    cekani_po_kontrole,
    nastav_automatickou_kontrolu,
    ocekavany_tyden,
    rozhodni,
)
from moduly.novinky_bozp.sluzby.prijem import STAV_ULOZENO, TRANSPORT_LOOPBACK, Vysledek, prijmi
from moduly.novinky_bozp.ui.novinky_nastaveni_tab import NovinkyNastaveniTab
from moduly.novinky_bozp.ui.novinky_tab import NovinkyTab
from tests.test_novinky_bozp_zalozka import W44, W45, W46, _Server, _balik

TODAY = date(2026, 11, 18)
WEDNESDAY = datetime(2026, 11, 18, 12, 0, tzinfo=PRAGUE)
MONDAY_BEFORE = datetime(2026, 11, 23, 8, 30, tzinfo=PRAGUE)
MONDAY_AFTER = datetime(2026, 11, 23, 9, 5, tzinfo=PRAGUE)


class PlanCasTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_pondelni_brana_a_zmeskane_tydny(self) -> None:
        self.assertEqual(brana(WEDNESDAY), datetime(2026, 11, 16, 9, 0, tzinfo=PRAGUE))
        self.assertEqual(ocekavany_tyden(WEDNESDAY), "2026-W46")
        self.assertEqual(ocekavany_tyden(MONDAY_BEFORE), "2026-W46")
        self.assertEqual(ocekavany_tyden(MONDAY_AFTER), "2026-W47")

        self.assertTrue(rozhodni(WEDNESDAY, povoleno=True, ulozene_tydny=set()).kontrolovat)
        self.assertFalse(
            rozhodni(MONDAY_BEFORE, povoleno=True, ulozene_tydny={"2026-W46"}).kontrolovat
        )
        self.assertTrue(
            rozhodni(MONDAY_BEFORE, povoleno=True, ulozene_tydny=set()).kontrolovat
        )
        self.assertTrue(
            rozhodni(MONDAY_AFTER, povoleno=True, ulozene_tydny={"2026-W46"}).kontrolovat
        )
        vypnuto = rozhodni(WEDNESDAY, povoleno=False, ulozene_tydny=set())
        self.assertFalse(vypnuto.kontrolovat)
        self.assertEqual(vypnuto.cekat_sekund, 0)

        self.assertEqual(
            cekani_po_kontrole(
                MONDAY_AFTER,
                povoleno=True,
                ulozene_tydny={"2026-W46"},
                stazeno=True,
                opakovani=0,
            ),
            15 * 60,
        )
        self.assertEqual(
            cekani_po_kontrole(
                MONDAY_AFTER,
                povoleno=True,
                ulozene_tydny={"2026-W46"},
                stazeno=False,
                opakovani=1,
            ),
            30 * 60,
        )
        self.assertGreater(
            cekani_po_kontrole(
                WEDNESDAY,
                povoleno=True,
                ulozene_tydny={"2026-W46"},
                stazeno=True,
                opakovani=0,
            ),
            24 * 3600,
        )

    def test_prijem_doplni_chybejici_tydny_a_necha_stare(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            first_index, first_files = _balik([W44])
            with _Server(
                {"/index.json": (200, first_index), **{"/" + name: (200, raw) for name, raw in first_files.items()}}
            ) as server:
                self.assertEqual(
                    prijmi(store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK).stav,
                    "ulozeno",
                )
            full_index, full_files = _balik([W44, W45, W46])
            payload = json.loads(full_index)
            payload["sequence"] = 2
            full_index = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
            kept = (store / "current" / "prehledy" / "2026-W44.json").read_bytes()
            with _Server(
                {"/index.json": (200, full_index), **{"/" + name: (200, raw) for name, raw in full_files.items()}}
            ) as server:
                result = prijmi(store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK)
                self.assertEqual(result.tydny, ("2026-W44", "2026-W45", "2026-W46"))
                self.assertEqual(server.seen, ["/index.json", "/prehledy/2026-W45.json", "/prehledy/2026-W46.json"])
            self.assertEqual((store / "current" / "prehledy" / "2026-W44.json").read_bytes(), kept)
            self.assertTrue((store / "current" / "prehledy" / "2026-W46.json").is_file())


class PlanUiTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Path(self._tmp.name)
        self.widgets = []

    def tearDown(self) -> None:
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        QApplication.processEvents()
        self._tmp.cleanup()

    def test_start_po_devate_bezi_mimo_vlakno_a_pred_devatou_ceka(self) -> None:
        index_raw, files = _balik([W46])
        routes = {"/index.json": (200, index_raw), **{"/" + name: (200, raw) for name, raw in files.items()}}
        with _Server(routes) as server:
            self.assertEqual(
                prijmi(self.store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK).stav,
                "ulozeno",
            )
            server.seen.clear()
            tab = self._tab(server.url)
            tab.spustit_plan(now=lambda: MONDAY_BEFORE)
            QApplication.processEvents()
            self.assertEqual(server.seen, [])
            self.assertTrue(tab._timer.isActive())
            self.assertAlmostEqual(tab._timer.interval(), 30 * 60 * 1000, delta=2000)

            clock = {"now": MONDAY_AFTER}
            tab._cas = lambda: clock["now"]
            tab._tik()
            self.assertTrue(self._wait(lambda: tab.check_btn.isEnabled() and server.seen, 3))
            self.assertIn("/index.json", server.seen)
            self.assertFalse(tab._timer.isActive() and tab._timer.interval() == 30 * 60 * 1000)
            self.assertEqual(tab._timer.interval(), 15 * 60 * 1000)
            self.assertIsNone(QApplication.activeModalWidget())

    def test_vypinac_v_nastaveni_necha_rucni_kontrolu(self) -> None:
        tab = self._tab(None)
        settings = NovinkyNastaveniTab(uloziste=self.store)
        self.widgets.append(settings)
        self.assertEqual(settings.auto_check.text(), SETTINGS_AUTO_LABEL)
        self.assertTrue(settings.auto_check.isChecked())
        settings.auto_check.setChecked(False)
        QApplication.processEvents()
        self.assertFalse(tab.auto_check.isChecked())
        self.assertFalse(automaticka_kontrola_povolena(self.store))
        tab.auto_check.setChecked(True)
        self.assertTrue(settings.auto_check.isChecked())
        nastav_automatickou_kontrolu(self.store, False)

        threads: list[QThread] = []

        def slow(*_args, **_kwargs):
            threads.append(QThread.currentThread())
            time.sleep(0.4)
            return Vysledek(STAV_ULOZENO, ("2026-W46",))

        with patch("moduly.novinky_bozp.ui.novinky_tab.prijmi", slow):
            tab.spustit_plan(now=lambda: WEDNESDAY)
            QApplication.processEvents()
            self.assertEqual(threads, [])
            ticks: list[str] = []
            QTimer.singleShot(30, lambda: ticks.append("tik"))
            tab.check_btn.click()
            self.assertFalse(tab.check_btn.isEnabled())
            deadline = time.monotonic() + 0.3
            while time.monotonic() < deadline and not ticks:
                QApplication.processEvents()
            self.assertEqual(ticks, ["tik"])
            self.assertTrue(self._wait(lambda: bool(threads), 2))
            self.assertIsNot(threads[0], QThread.currentThread())
            self.assertTrue(self._wait(lambda: tab.check_btn.isEnabled(), 2))
        self.assertIsNone(QApplication.activeModalWidget())
        self.assertFalse(any(isinstance(widget, QMessageBox) for widget in QApplication.topLevelWidgets()))

    def test_neplatna_data_a_vypadek_nechaji_posledni_prehled(self) -> None:
        index_raw, files = _balik([W46])
        with _Server(
            {"/index.json": (200, index_raw), **{"/" + name: (200, raw) for name, raw in files.items()}}
        ) as server:
            prijmi(self.store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK)
        stored = (self.store / "current" / "prehledy" / "2026-W46.json").read_bytes()
        payload = json.loads(index_raw)
        payload["sequence"] = 2
        payload["reviews"][0]["sha256"] = "0" * 64
        bad = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
        with _Server({"/index.json": (200, bad), "/prehledy/2026-W46.json": (200, b"{}\n")}) as server:
            tab = self._tab(server.url, timeout=2)
            tab.spustit_plan(now=lambda: WEDNESDAY)
            self.assertTrue(self._wait(lambda: tab.check_btn.isEnabled() and server.seen, 3))
        self.assertEqual((self.store / "current" / "prehledy" / "2026-W46.json").read_bytes(), stored)
        offline = self._tab("http://127.0.0.1:9/index.json", timeout=0.2)
        offline.spustit_plan(now=lambda: WEDNESDAY)
        self.assertTrue(self._wait(lambda: offline.check_btn.isEnabled(), 3))
        self.assertEqual((self.store / "current" / "prehledy" / "2026-W46.json").read_bytes(), stored)
        self.assertIsNone(QApplication.activeModalWidget())

    def test_spusteni_aplikace_kontrolu_zapina_az_po_okne(self) -> None:
        main = Path(__file__).resolve().parents[1] / "main.py"
        window = Path(__file__).resolve().parents[1] / "core" / "windows" / "main_window.py"
        self.assertIn("spustit_automaticke_novinky()", main.read_text(encoding="utf-8"))
        source = window.read_text(encoding="utf-8")
        self.assertIn("def spustit_automaticke_novinky", source)
        self.assertNotIn("dashboard", (Path(__file__).resolve().parents[1] / "moduly" / "novinky_bozp" / "sluzby" / "plan.py").read_text(encoding="utf-8").casefold())

    def _tab(self, url: str | None, timeout: float = 2) -> NovinkyTab:
        tab = NovinkyTab(
            uloziste=self.store,
            url=url,
            transport=None if url is None else TRANSPORT_LOOPBACK,
            timeout=timeout,
            today=TODAY,
        )
        self.widgets.append(tab)
        return tab

    def _wait(self, predicate, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            QApplication.processEvents()
            if predicate():
                return True
            time.sleep(0.02)
        QApplication.processEvents()
        return bool(predicate())
