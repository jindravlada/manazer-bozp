"""Zkoušky místního příjmu novinek. Na GitHub ani do databáze aplikace nesahají."""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import unittest
import urllib.parse
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from moduly.novinky_bozp.sluzby import prijem

TODAY = date(2026, 11, 18)
AI = prijem.AI_NOTICE


def _tyden(week_id: str, start: str, end: str, issued: str, title: str) -> dict:
    return {
        "format": prijem.FORMAT_REVIEW,
        "format_version": 1,
        "id": week_id,
        "issued_at": issued,
        "period": {"start": start, "end": end},
        "status": "novinky",
        "ai_notice": AI,
        "items": [
            {
                "id": f"{week_id}-001",
                "category": "ostatni",
                "title": title,
                "text": "Zkušební text položky.",
                "source": {
                    "name": "Zkušební zdroj",
                    "url": "https://invalid.test/novinky/1",
                    "published_at": start,
                },
                "effective_at": None,
                "practical_meaning": "Zkušební význam.",
                "recommendation": "Zkušební doporučení.",
            }
        ],
    }


def _balik(documents: list[dict], *, sequence: int, issued: str = "2026-11-18") -> tuple[bytes, dict[str, bytes]]:
    reviews = []
    files: dict[str, bytes] = {}
    for document in documents:
        raw = json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
        files[f"prehledy/{document['id']}.json"] = raw
        reviews.append(
            {
                "id": document["id"],
                "issued_at": document["issued_at"],
                "period_start": document["period"]["start"],
                "period_end": document["period"]["end"],
                "file": f"prehledy/{document['id']}.json",
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        )
    index = {
        "format": prijem.FORMAT_INDEX,
        "format_version": 1,
        "feed": prijem.FEED_ID,
        "sequence": sequence,
        "issued_at": issued,
        "expires_at": "2027-02-16",
        "reviews": reviews,
    }
    return json.dumps(index, ensure_ascii=False, indent=2).encode("utf-8") + b"\n", files


def _prehled(
    summary: str,
    *,
    ai_notice: str = AI,
    content_markdown: str = "",
    items: tuple[prijem.Polozka, ...] = (),
) -> prijem.Prehled:
    return prijem.Prehled(
        week_id="2026-W45",
        issued_at="2026-11-09",
        period_start="2026-11-02",
        period_end="2026-11-08",
        status="bez_podstatnych_novinek",
        summary=summary,
        ai_notice=ai_notice,
        content_markdown=content_markdown,
        items=items,
    )


W45 = _tyden("2026-W45", "2026-11-02", "2026-11-08", "2026-11-09", "První zkušební položka")
W46 = _tyden("2026-W46", "2026-11-09", "2026-11-15", "2026-11-16", "Druhá zkušební položka")


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        self.server.seen.append(path)
        route = self.server.routes.get(path)
        if route is None:
            status, body = 404, b""
        else:
            status, body = route
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


class PrijemTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_downloads_only_new_week_and_skips_known_bytes(self):
        first_index, first_files = _balik([W45], sequence=1)
        with self._server(first_index, first_files) as server:
            result = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
            self.assertEqual(result.stav, prijem.STAV_ULOZENO)
            self.assertEqual(result.tydny, ("2026-W45",))
            self.assertEqual(server.seen, ["/index.json", "/prehledy/2026-W45.json"])
            stored = (self.store / "current" / "prehledy" / "2026-W45.json").read_bytes()
            server.seen.clear()
            again = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
            self.assertEqual(again.stav, prijem.STAV_BEZE_ZMENY)
            self.assertEqual(server.seen, ["/index.json"])
            self.assertEqual((self.store / "current" / "prehledy" / "2026-W45.json").read_bytes(), stored)

        second_index, second_files = _balik([W45, W46], sequence=2)
        with self._server(second_index, second_files) as server:
            result = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
            self.assertEqual(result.stav, prijem.STAV_ULOZENO)
            self.assertEqual(result.tydny, ("2026-W45", "2026-W46"))
            self.assertEqual(server.seen, ["/index.json", "/prehledy/2026-W46.json"])
            self.assertEqual((self.store / "current" / "prehledy" / "2026-W45.json").read_bytes(), stored)

    def test_offline_and_invalid_data_keep_last_valid_copy(self):
        index_raw, files = _balik([W45], sequence=1)
        with self._server(index_raw, files) as server:
            self.assertEqual(
                prijem.prijmi(
                    self.store,
                    url=server.url,
                    today=TODAY,
                    transport=prijem.TRANSPORT_LOOPBACK,
                ).stav,
                prijem.STAV_ULOZENO,
            )
        before = (self.store / "current" / "index.json").read_bytes()
        week = (self.store / "current" / "prehledy" / "2026-W45.json").read_bytes()
        offline = prijem.prijmi(
            self.store,
            url="http://127.0.0.1:9/manazer-bozp-novinky/index.json",
            today=TODAY,
            transport=prijem.TRANSPORT_LOOPBACK,
            timeout=0.2,
        )
        self.assertEqual(offline.stav, prijem.STAV_ZACHOVAN)
        self.assertEqual(offline.tydny, ("2026-W45",))
        self.assertEqual((self.store / "current" / "index.json").read_bytes(), before)

        index = json.loads(index_raw)
        index["sequence"] = 2
        index["reviews"][0]["sha256"] = "0" * 64
        bad_hash = json.dumps(index, ensure_ascii=False).encode("utf-8") + b"\n"
        with self._server(bad_hash, {"prehledy/2026-W45.json": b'{"format": "jiny"}\n'}) as server:
            result = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
        self.assertEqual(result.stav, prijem.STAV_ZACHOVAN)
        self.assertIn("otisk", result.duvod)
        self.assertEqual((self.store / "current" / "prehledy" / "2026-W45.json").read_bytes(), week)
        self.assertEqual(prijem.nacti(self.store, today=TODAY).tydny, ("2026-W45",))

        unknown = json.loads(files["prehledy/2026-W45.json"])
        unknown["items"][0]["category"] = "neznama_kategorie"
        raw = json.dumps(unknown, ensure_ascii=False).encode("utf-8") + b"\n"
        index = json.loads(index_raw)
        index["sequence"] = 2
        index["reviews"][0]["sha256"] = hashlib.sha256(raw).hexdigest()
        bad_index = json.dumps(index, ensure_ascii=False).encode("utf-8") + b"\n"
        with self._server(bad_index, {"prehledy/2026-W45.json": raw}) as server:
            result = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
        self.assertEqual(result.stav, prijem.STAV_ZACHOVAN)
        self.assertIn("kategorie", result.duvod)
        self.assertEqual((self.store / "current" / "index.json").read_bytes(), before)

    def test_empty_index_clears_local_weeks_and_rejects_older_sequence(self):
        index_raw, files = _balik([W45, W46], sequence=1)
        with self._server(index_raw, files) as server:
            stored = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
        self.assertEqual(stored.stav, prijem.STAV_ULOZENO)
        self.assertEqual(self._neprectene(), ["2026-W46", "2026-W45"])

        empty_index, empty_files = _balik([], sequence=2)
        with self._server(empty_index, empty_files) as server:
            cleared = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
            self.assertEqual(cleared.stav, prijem.STAV_ULOZENO)
            self.assertEqual(cleared.tydny, ())
            self.assertEqual(server.seen, ["/index.json"])
            repeated = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
            self.assertEqual(repeated.stav, prijem.STAV_BEZE_ZMENY)
            self.assertEqual(server.seen, ["/index.json", "/index.json"])
        self._aktivni_evidence_je_prazdna()

        same = json.loads(empty_index)
        same["issued_at"] = "2026-11-17"
        same_raw = json.dumps(same, ensure_ascii=False).encode("utf-8") + b"\n"
        with self._server(same_raw, {}) as server:
            rejected_same = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
        self.assertEqual(rejected_same.stav, prijem.STAV_ZACHOVAN)
        self.assertIn("stejné pořadí", rejected_same.duvod)
        self._aktivni_evidence_je_prazdna()

        with self._server(index_raw, files) as server:
            older = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
        self.assertEqual(older.stav, prijem.STAV_ZACHOVAN)
        self.assertIn("starší", older.duvod)
        self._aktivni_evidence_je_prazdna()
        self.assertTrue((self.store / "previous" / "prehledy" / "2026-W45.json").is_file())
        self.assertTrue((self.store / "previous" / "prehledy" / "2026-W46.json").is_file())

    def test_reviews_must_stay_a_list(self):
        empty_index, _files = _balik([], sequence=1)
        with self._server(empty_index, {}) as server:
            self.assertEqual(
                prijem.prijmi(
                    self.store,
                    url=server.url,
                    today=TODAY,
                    transport=prijem.TRANSPORT_LOOPBACK,
                ).stav,
                prijem.STAV_ULOZENO,
            )
        broken = json.loads(empty_index)
        broken["sequence"] = 2
        broken["reviews"] = {}
        raw = json.dumps(broken, ensure_ascii=False).encode("utf-8") + b"\n"
        with self._server(raw, {}) as server:
            result = prijem.prijmi(
                self.store,
                url=server.url,
                today=TODAY,
                transport=prijem.TRANSPORT_LOOPBACK,
            )
        self.assertEqual(result.stav, prijem.STAV_ZACHOVAN)
        self.assertIn("seznam", result.duvod)
        self.assertEqual(prijem.nacti(self.store).tydny, ())

    def test_fictional_mark_follows_content_not_week_number(self):
        fictional = _prehled("Jde o fiktivní zkušební záznam, ne o skutečné zjištění.")
        ordinary = _prehled("Ve sledovaném období nebyly zjištěny žádné podstatné novinky.")
        self.assertEqual(fictional.week_id, "2026-W45")
        self.assertTrue(prijem.je_fiktivni_prehled(fictional))
        self.assertFalse(prijem.je_fiktivni_prehled(ordinary))
        self.assertEqual(prijem.viditelne_prehledy((fictional, ordinary)), (ordinary,))
        self.assertFalse(prijem.je_fiktivni_prehled(_prehled("Běžný souhrn.", ai_notice=prijem.AI_NOTICE)))
        markdown = _prehled("Běžný souhrn.", content_markdown="Interní poznámka: fiktivní zkušební text.")
        self.assertTrue(prijem.je_fiktivni_prehled(markdown))
        titled = _prehled(
            "Běžný souhrn.",
            items=(
                prijem.Polozka(
                    id="2026-W46-001",
                    category="ostatni",
                    title="Fiktivní záznam: zkušební pokyn",
                    text="Text položky.",
                    source_name="Zkušební zdroj",
                    source_url="https://invalid.test/novinky/1",
                    published_at="2026-11-09",
                    effective_at=None,
                    practical_meaning="Význam.",
                    recommendation="Doporučení.",
                ),
            ),
        )
        self.assertTrue(prijem.je_fiktivni_prehled(titled))

    def test_does_not_import_interface_database_or_scheduler(self):
        source = Path(prijem.__file__).read_text(encoding="utf-8")
        self.assertNotIn("PyQt", source)
        self.assertNotIn("sqlite", source)
        self.assertNotIn("QTimer", source)
        self.assertNotIn("Thread(", source)
        self.assertEqual(
            prijem.prijmi(
                self.store,
                url="https://example.com/index.json",
                today=TODAY,
            ).stav,
            prijem.STAV_ZACHOVAN,
        )

    def _neprectene(self) -> list[str]:
        prectene = prijem.prectene_tydny(self.store)
        return [item.week_id for item in prijem.nacti_prehledy(self.store) if item.week_id not in prectene]

    def _aktivni_evidence_je_prazdna(self) -> None:
        self.assertEqual(self._neprectene(), [])
        self.assertEqual(prijem.nacti(self.store).tydny, ())
        self.assertEqual(prijem.nacti_prehledy(self.store), ())
        self.assertFalse((self.store / "current" / "prehledy" / "2026-W45.json").exists())
        self.assertFalse((self.store / "current" / "prehledy" / "2026-W46.json").exists())

    def _server(self, index_raw: bytes, files: dict[str, bytes]):
        routes = {"/index.json": (200, index_raw)}
        for name, raw in files.items():
            routes["/" + name] = (200, raw)
        return _Server(routes)


class _Server:
    def __init__(self, routes: dict[str, tuple[int, bytes]]):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.routes = routes
        self.httpd.seen = []
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{port}/index.json"

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        return False

    @property
    def seen(self):
        return self.httpd.seen


if __name__ == "__main__":
    unittest.main()
