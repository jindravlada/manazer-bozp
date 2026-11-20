"""Záložka Novinky BOZP. Síť jen na místní zkušební server, bez databáze aplikace."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QSplitter

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from moduly.novinky_bozp.constants import (
    ACTION_CHECK,
    COL_KIND,
    COL_READ,
    ORDINARY_LABEL,
    READ_LABEL,
    STATUS_EMPTY,
    STATUS_KEPT,
    STATUS_STORED,
    TAB_NOVINKY,
    UNREAD_LABEL,
)
from moduly.novinky_bozp.sluzby.prijem import AI_NOTICE, TRANSPORT_LOOPBACK, nacti_prehledy, oznac_precteno, prijmi
from moduly.novinky_bozp.ui.novinky_tab import NovinkyTab

TODAY = date(2026, 11, 18)
ROOT = Path(__file__).resolve().parents[1]


def _dokument(week_id: str, start: str, end: str, issued: str, body: dict) -> dict:
    document = {
        "format": "manazer-bozp-novinky-prehled",
        "format_version": 1,
        "id": week_id,
        "issued_at": issued,
        "period": {"start": start, "end": end},
        "ai_notice": AI_NOTICE,
    }
    document.update(body)
    return document


def _balik(documents: list[dict]) -> tuple[bytes, dict[str, bytes]]:
    reviews = []
    files: dict[str, bytes] = {}
    for document in documents:
        raw = json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
        name = f"prehledy/{document['id']}.json"
        files[name] = raw
        reviews.append(
            {
                "id": document["id"],
                "issued_at": document["issued_at"],
                "period_start": document["period"]["start"],
                "period_end": document["period"]["end"],
                "file": name,
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        )
    index = {
        "format": "manazer-bozp-novinky-index",
        "format_version": 1,
        "feed": "manazer-bozp-novinky",
        "sequence": 1,
        "issued_at": "2026-11-18",
        "expires_at": "2027-02-16",
        "reviews": reviews,
    }
    return json.dumps(index, ensure_ascii=False, indent=2).encode("utf-8") + b"\n", files


W44 = _dokument(
    "2026-W44",
    "2026-10-26",
    "2026-11-01",
    "2026-11-02",
    {
        "status": "novinky",
        "items": [
            {
                "id": "2026-W44-001",
                "category": "ostatni",
                "title": "Běžná zkušební položka",
                "text": "Text běžného přehledu.",
                "source": {
                    "name": "Zkušební zdroj",
                    "url": "https://invalid.test/novinky/44",
                    "published_at": "2026-10-26",
                },
                "effective_at": None,
                "practical_meaning": "Význam.",
                "recommendation": "Doporučení.",
            }
        ],
    },
)
W45 = _dokument(
    "2026-W45",
    "2026-11-02",
    "2026-11-08",
    "2026-11-09",
    {
        "status": "bez_podstatnych_novinek",
        "summary": "Ve sledovaném období nebyly zjištěny žádné podstatné novinky. Jde o fiktivní zkušební záznam, ne o skutečné zjištění.",
        "items": [],
    },
)
W46 = _dokument(
    "2026-W46",
    "2026-11-09",
    "2026-11-15",
    "2026-11-16",
    {
        "status": "novinky",
        "items": [
            {
                "id": "2026-W46-001",
                "category": "pravni_predpis",
                "title": "Fiktivní záznam: zkušební vyhláška č. 9999/2026 Sb.",
                "text": "Tento záznam je smyšlený a slouží jen k technické zkoušce stažení. Žádná taková vyhláška neexistuje a nezakládá žádnou povinnost.",
                "source": {
                    "name": "Fiktivní zdroj pro technickou zkoušku",
                    "url": "https://example.com/manazer-bozp-novinky/fiktivni-zdroj",
                    "published_at": "2026-11-12",
                },
                "effective_at": "2027-01-01",
                "practical_meaning": "V ostrém přehledu by zde byl praktický dopad na evidenci BOZP.",
                "recommendation": "Nic nezavádějte. Údaj není skutečná povinnost.",
            }
        ],
    },
)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        delay = getattr(self.server, "delay", 0)
        if delay:
            time.sleep(delay)
        path = urllib.parse.urlsplit(self.path).path
        self.server.seen.append(path)
        route = self.server.routes.get(path)
        status, body = (404, b"") if route is None else route
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


class _Server:
    def __init__(self, routes: dict[str, tuple[int, bytes]], delay: float = 0):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.routes = routes
        self.httpd.seen = []
        self.httpd.delay = delay
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{port}/index.json"

    @property
    def seen(self):
        return self.httpd.seen

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        return False


class NovinkyZalozkaTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Path(self._tmp.name)
        self.tabs: list[NovinkyTab] = []

    def tearDown(self) -> None:
        for tab in self.tabs:
            tab.close()
            tab.deleteLater()
        QApplication.processEvents()
        self._tmp.cleanup()

    def test_list_detail_splitter_read_state_and_fictional_mark(self) -> None:
        index_raw, files = _balik([W44, W45, W46])
        with _Server({"/index.json": (200, index_raw), **{"/" + name: (200, raw) for name, raw in files.items()}}) as server:
            self.assertEqual(
                prijmi(self.store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK).stav,
                "ulozeno",
            )
            server.seen.clear()
            tab = self._tab(server.url)
            self.assertEqual(server.seen, [])
            self.assertTrue(tab.check_btn.isEnabled())
            self.assertEqual(tab.check_btn.text(), ACTION_CHECK)
            self.assertEqual(
                [item.week_id for item in nacti_prehledy(self.store)],
                ["2026-W46", "2026-W45", "2026-W44"],
            )
            self.assertEqual(
                [tab.table.item(row, 0).text() for row in range(tab.table.rowCount())],
                ["44. týden 2026"],
            )
            self.assertEqual(tab.table.item(0, COL_KIND).text(), ORDINARY_LABEL)
            self.assertEqual(tab.table.item(0, COL_READ).text(), UNREAD_LABEL)
            self.assertTrue(tab.table.item(0, 0).font().bold())

            tab.resize(800, 600)
            tab.show()
            QApplication.processEvents()
            tab.splitter.setSizes([160, 420])
            QApplication.processEvents()
            self.assertIsInstance(tab.splitter, QSplitter)
            self.assertEqual(tab.splitter.orientation(), Qt.Orientation.Vertical)
            self.assertFalse(tab.splitter.childrenCollapsible())
            self.assertGreater(tab.splitter.sizes()[1], tab.splitter.sizes()[0])

            tab.table.selectRow(0)
            QApplication.processEvents()
            self.assertFalse(tab.banner.isVisible())
            text = tab.browser.toPlainText()
            self.assertIn(AI_NOTICE, text)
            self.assertIn("Běžná zkušební položka", text)
            self.assertNotIn("fiktivní", text.casefold())
            self.assertEqual(tab.table.item(0, COL_READ).text(), READ_LABEL)
            self.assertFalse(tab.table.item(0, 0).font().bold())

        again = self._tab(None)
        again.resize(800, 500)
        again.show()
        QApplication.processEvents()
        self.assertEqual(again.table.rowCount(), 1)
        self.assertEqual(again.table.item(0, COL_READ).text(), READ_LABEL)
        again.table.selectRow(0)
        QApplication.processEvents()
        self.assertFalse(again.banner.isVisible())
        self.assertIn("Běžná zkušební položka", again.browser.toPlainText())
        self.assertTrue((self.store / "precteno.json").is_file())
        self.assertFalse((self.store / "current" / "precteno.json").exists())

    def test_real_replacement_drops_fictional_label_and_keeps_read_state(self) -> None:
        index_raw, files = _balik([W45])
        with _Server({"/index.json": (200, index_raw), **{"/" + name: (200, raw) for name, raw in files.items()}}) as server:
            self.assertEqual(
                prijmi(self.store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK).stav,
                "ulozeno",
            )
        tab = self._tab(None)
        tab.resize(800, 500)
        tab.show()
        QApplication.processEvents()
        self.assertEqual(tab.table.rowCount(), 0)
        self.assertTrue((self.store / "current" / "prehledy" / "2026-W45.json").is_file())
        oznac_precteno(self.store, "2026-W45")

        real = json.loads(json.dumps(W45))
        real["summary"] = "Ve sledovaném období nebyly zjištěny žádné podstatné novinky."
        raw = json.dumps(real, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
        index = json.loads(index_raw)
        index["sequence"] = 2
        index["reviews"][0]["sha256"] = hashlib.sha256(raw).hexdigest()
        updated = json.dumps(index, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
        with _Server({"/index.json": (200, updated), "/prehledy/2026-W45.json": (200, raw)}) as server:
            replaced = self._tab(server.url)
            replaced.check_btn.click()
            self.assertTrue(self._wait(lambda: replaced.check_btn.isEnabled(), 3))
        self.assertEqual(replaced.status.text(), STATUS_STORED)
        self.assertEqual(replaced.table.item(0, COL_KIND).text(), ORDINARY_LABEL)
        self.assertEqual(replaced.table.item(0, COL_READ).text(), READ_LABEL)
        replaced.resize(800, 500)
        replaced.show()
        QApplication.processEvents()
        replaced.table.selectRow(0)
        QApplication.processEvents()
        self.assertFalse(replaced.banner.isVisible())
        self.assertNotIn("fiktivní", replaced.browser.toPlainText().casefold())

    def test_manual_check_stays_responsive_and_keeps_last_copy(self) -> None:
        index_raw, files = _balik([W45, W46])
        routes = {"/index.json": (200, index_raw)}
        routes.update({"/" + name: (200, raw) for name, raw in files.items()})
        with _Server(routes, delay=0.6) as server:
            tab = self._tab(server.url, timeout=3)
            ticks: list[str] = []
            QTimer.singleShot(40, lambda: ticks.append("tik"))
            tab.check_btn.click()
            self.assertFalse(tab.check_btn.isEnabled())
            deadline = time.monotonic() + 0.4
            while time.monotonic() < deadline and not ticks:
                QApplication.processEvents()
            self.assertEqual(ticks, ["tik"])
            self.assertFalse(tab.check_btn.isEnabled())
            self.assertTrue(self._wait(lambda: tab.check_btn.isEnabled(), 4))
            self.assertEqual(tab.status.text(), STATUS_EMPTY)
            self.assertEqual(tab.table.rowCount(), 0)
            stored = (self.store / "current" / "prehledy" / "2026-W46.json").read_bytes()

        offline = self._tab("http://127.0.0.1:9/index.json", timeout=0.2)
        offline.check_btn.click()
        self.assertTrue(self._wait(lambda: offline.check_btn.isEnabled(), 3))
        self.assertEqual(offline.status.text(), STATUS_KEPT)
        self.assertEqual(offline.table.rowCount(), 0)
        self.assertEqual((self.store / "current" / "prehledy" / "2026-W46.json").read_bytes(), stored)

        index = json.loads(index_raw)
        index["sequence"] = 2
        index["reviews"][1]["sha256"] = "0" * 64
        bad = json.dumps(index, ensure_ascii=False).encode("utf-8") + b"\n"
        with _Server({"/index.json": (200, bad), "/prehledy/2026-W46.json": (200, b"{}\n")}) as server:
            broken = self._tab(server.url)
            broken.check_btn.click()
            self.assertTrue(self._wait(lambda: broken.check_btn.isEnabled(), 3))
            self.assertEqual(broken.status.text(), STATUS_KEPT)
            self.assertEqual((self.store / "current" / "prehledy" / "2026-W46.json").read_bytes(), stored)
            self.assertEqual(broken.table.rowCount(), 0)

    def test_detail_ukazuje_strukturu_a_skryva_puvodni_text(self) -> None:
        novinky = json.loads(json.dumps(W44))
        novinky["content_markdown"] = (
            "Běžná zkušební položka\n\n"
            "Doplňkový přepis zdroje se v detailu nezobrazuje."
        )
        novinky["items"][0]["effective_at"] = "2026-12-01"
        prazdny = json.loads(json.dumps(W45))
        prazdny["summary"] = "Ve sledovaném období nebyly zjištěny žádné podstatné novinky."
        prazdny["content_markdown"] = "Souhrnný přepis zůstává jen v uložených datech."
        index_raw, files = _balik([novinky, prazdny])
        with _Server({"/index.json": (200, index_raw), **{"/" + name: (200, raw) for name, raw in files.items()}}) as server:
            self.assertEqual(
                prijmi(self.store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK).stav,
                "ulozeno",
            )
        ulozeno = {
            item.week_id: item.content_markdown for item in nacti_prehledy(self.store)
        }
        self.assertEqual(
            ulozeno["2026-W44"],
            "Běžná zkušební položka\n\nDoplňkový přepis zdroje se v detailu nezobrazuje.",
        )
        self.assertEqual(ulozeno["2026-W45"], "Souhrnný přepis zůstává jen v uložených datech.")
        self.assertIn(
            b'"content_markdown"',
            (self.store / "current" / "prehledy" / "2026-W44.json").read_bytes(),
        )

        tab = self._tab(None)
        tab.resize(800, 500)
        tab.show()
        QApplication.processEvents()
        self.assertEqual(
            [tab.table.item(row, 0).text() for row in range(tab.table.rowCount())],
            ["45. týden 2026", "44. týden 2026"],
        )
        tab.table.selectRow(1)
        QApplication.processEvents()
        detail = tab.browser.toPlainText()
        self.assertIn(AI_NOTICE, detail)
        self.assertIn("Běžná zkušební položka", detail)
        self.assertIn("Text běžného přehledu.", detail)
        self.assertIn("Zkušební zdroj", detail)
        self.assertIn("https://invalid.test/novinky/44", detail)
        self.assertIn("26.10.2026", detail)
        self.assertIn("01.12.2026", detail)
        self.assertIn("Význam.", detail)
        self.assertIn("Doporučení.", detail)
        self.assertNotIn("Původní text", detail)
        self.assertNotIn("Doplňkový přepis", detail)
        self.assertNotIn("Shrnutí", detail)

        tab.table.selectRow(0)
        QApplication.processEvents()
        souhrn = tab.browser.toPlainText()
        self.assertIn(AI_NOTICE, souhrn)
        self.assertIn("nebyly zjištěny žádné podstatné novinky", souhrn)
        self.assertNotIn("Původní text", souhrn)
        self.assertNotIn("Souhrnný přepis", souhrn)

    def test_agenda_tab_is_present_without_scheduler(self) -> None:
        source = (ROOT / "moduly" / "novinky_bozp" / "ui" / "novinky_tab.py").read_text(encoding="utf-8")
        self.assertNotIn("dashboard", source.casefold())
        self.assertNotIn("QMessageBox", source)
        tab = self._tab(None)
        self.assertFalse(tab._timer.isActive())
        self.assertFalse(tab._plan_aktivni)
        completed = subprocess.run(
            [sys.executable, "-c", _AGENDA_PROBE],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn(f"OK {TAB_NOVINKY}", completed.stdout)

    def _tab(self, url: str | None, timeout: float = 2) -> NovinkyTab:
        tab = NovinkyTab(
            uloziste=self.store,
            url=url,
            transport=None if url is None else TRANSPORT_LOOPBACK,
            timeout=timeout,
            today=TODAY,
        )
        self.tabs.append(tab)
        return tab

    def _wait(self, predicate, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            QApplication.processEvents()
            if predicate():
                return True
            time.sleep(0.02)
        QApplication.processEvents()
        return predicate()


_AGENDA_PROBE = r"""
import importlib
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
tmp = Path(tempfile.mkdtemp())
with patch.object(Path, "home", return_value=tmp):
    import core.services.storage_service as storage_module
    importlib.reload(storage_module)
    import core.database.session as session_module
    importlib.reload(session_module)
    from core.database.database_initializer import initialize_database
    initialize_database()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from moduly.agenda.ui.agenda_page import AgendaPage
    from moduly.novinky_bozp.constants import TAB_NOVINKY
    from moduly.novinky_bozp.ui.novinky_tab import NovinkyTab
    page = AgendaPage()
    labels = [page.tabs.tabText(i) for i in range(page.tabs.count())]
    assert labels[-1] == TAB_NOVINKY, labels
    assert page.tabs.count() == 5
    assert isinstance(page.novinky_tab, NovinkyTab)
    assert page.novinky_tab.check_btn.text() == "Zkontrolovat novinky"
    page.close()
    print("OK", TAB_NOVINKY)
"""


if __name__ == "__main__":
    unittest.main()
