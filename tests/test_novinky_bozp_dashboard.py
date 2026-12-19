"""Karta novinek na pracovní ploše. Nestahuje data a nemění databázi."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.dashboard.widget_days_without_accident import DaysWithoutAccidentWidget
from core.dashboard.widget_novinky import (
    EMPTY_AVAILABLE,
    EMPTY_DISABLED,
    NovinkyDashboardCard,
)
from moduly.novinky_bozp.sluzby.plan import nastav_automatickou_kontrolu
from moduly.novinky_bozp.sluzby.prijem import TRANSPORT_LOOPBACK, prijmi
from moduly.novinky_bozp.ui.novinky_tab import NovinkyTab
from tests.test_novinky_bozp_zalozka import W45, W46, _Server, _balik

TODAY = date(2026, 11, 18)
ROOT = Path(__file__).resolve().parents[1]


class NovinkyKartaTests(unittest.TestCase):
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

    def test_ukazuje_datum_neprectene_a_prazdny_stav(self) -> None:
        index_raw, files = _balik([W45, W46])
        with _Server(
            {"/index.json": (200, index_raw), **{"/" + name: (200, raw) for name, raw in files.items()}}
        ) as server:
            self.assertEqual(
                prijmi(self.store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK).stav,
                "ulozeno",
            )
        opened: list[str] = []
        card = self._card(lambda: opened.append("klik"))
        self.assertEqual(card.value_label.text(), "—")
        self.assertEqual(card.subtitle_label.text(), EMPTY_AVAILABLE)
        self.assertNotIn("nepřečten", card.subtitle_label.text())
        self.assertTrue((self.store / "current" / "prehledy" / "2026-W46.json").is_file())

        again = self._card()
        self.assertEqual(again.value_label.text(), "—")
        self.assertEqual(again.subtitle_label.text(), EMPTY_AVAILABLE)

        tab = NovinkyTab(uloziste=self.store, today=TODAY)
        self.widgets.append(tab)
        tab.resize(800, 500)
        tab.show()
        QApplication.processEvents()
        self.assertEqual(tab.table.rowCount(), 0)

        QTest.mouseClick(card, Qt.MouseButton.LeftButton)
        self.assertEqual(opened, ["klik"])

        empty_dir = self.store / "prazdne"
        empty_dir.mkdir()
        empty = self._card(uloziste=empty_dir)
        self.assertEqual(empty.value_label.text(), "—")
        self.assertEqual(empty.subtitle_label.text(), EMPTY_AVAILABLE)
        nastav_automatickou_kontrolu(empty_dir, False)
        self.assertEqual(empty.subtitle_label.text(), EMPTY_DISABLED)
        nastav_automatickou_kontrolu(empty_dir, True)
        self.assertEqual(empty.subtitle_label.text(), EMPTY_AVAILABLE)

    def test_stejne_cislo_tydne_bez_fiktivniho_textu_nema_stitiek(self) -> None:
        document = json.loads(json.dumps(W46))
        for item in document["items"]:
            item["title"] = "Metodická informace k hlášení úrazů"
            item["text"] = "Ověřený text položky."
            item["source"]["name"] = "Státní úřad inspekce práce"
            item["practical_meaning"] = "Praktický dopad na evidenci úrazů."
            item["recommendation"] = "Ověřte údaj v oficiálním zdroji."
        index_raw, files = _balik([document])
        with _Server(
            {"/index.json": (200, index_raw), **{"/" + name: (200, raw) for name, raw in files.items()}}
        ) as server:
            self.assertEqual(
                prijmi(self.store, url=server.url, today=TODAY, transport=TRANSPORT_LOOPBACK).stav,
                "ulozeno",
            )
        card = self._card()
        self.assertEqual(card.value_label.text(), "16.11.2026")
        self.assertNotIn("Fiktivní", card.subtitle_label.text())
        self.assertIn("1 nepřečtený týden", card.subtitle_label.text())

    def test_karta_urazu_se_da_zuzit(self) -> None:
        from moduly.statistiky.jadro.dny_dpn import DnyOdPoslednihoUrazu, VysledekPoctuDnu, STAV_UPLNY

        odstup = DnyOdPoslednihoUrazu(
            od_posledniho_urazu=VysledekPoctuDnu(16, STAV_UPLNY, None),
            od_posledniho_urazu_s_dpn=VysledekPoctuDnu(16, STAV_UPLNY, None),
            evidence_posledniho_urazu_od=None,
            evidence_posledniho_urazu_s_dpn_od=None,
            datum_posledniho_urazu=date(2026, 1, 15),
            datum_posledniho_urazu_s_dpn=date(2026, 1, 15),
        )
        with patch.object(DaysWithoutAccidentWidget, "_odstup", return_value=odstup):
            widget = DaysWithoutAccidentWidget(compact=True)
        self.widgets.append(widget)
        self.assertEqual(widget.minimumSizeHint().width(), 0)
        self.assertIn("Poslední úraz", widget.content.text())
        self.assertIn("15.01.2026", widget.content.text())
        self.assertIn("bez pracovního úrazu", widget.content.text())
        widget.resize(150, 100)
        widget.show()
        QApplication.processEvents()
        self.assertLessEqual(widget.width(), 150)
        self.assertGreater(widget.content.height(), 0)

    def test_horni_rada_drzi_poradi_a_sirku(self) -> None:
        completed = subprocess.run(
            [sys.executable, "-c", _LAYOUT_PROBE],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
        self.assertIn("OK novinky-dashboard", completed.stdout)

    def _card(self, callback=None, uloziste: Path | None = None) -> NovinkyDashboardCard:
        card = NovinkyDashboardCard(callback, uloziste=self.store if uloziste is None else uloziste)
        self.widgets.append(card)
        card.show()
        return card


_LAYOUT_PROBE = r"""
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
    app = QApplication.instance() or QApplication([])
    from moduly.agenda.ui.agenda_page import AgendaPage
    from moduly.dashboard.ui.dashboard_page import DashboardPage
    from moduly.novinky_bozp.constants import TAB_NOVINKY

    opened = []
    page = DashboardPage(open_novinky_callback=lambda: opened.append("novinky"))
    agenda = AgendaPage()
    agenda.open_novinky()
    assert agenda.tabs.tabText(agenda.tabs.currentIndex()) == TAB_NOVINKY, agenda.tabs.tabText(agenda.tabs.currentIndex())

    content = page.scroll_area.widget()
    row = content.layout().itemAt(0).layout()
    widgets = []
    for index in range(row.count()):
        widget = row.itemAt(index).widget()
        if widget is not None:
            widgets.append(widget)
    assert widgets == [page.header, page.novinky, page.days_without_accident, page.quick_actions]
    from PySide6.QtWidgets import QLabel, QPushButton
    titles = [label.text() for label in page.header.findChildren(QLabel)]
    assert "Pracovní plocha" in titles
    assert page.novinky.title_label.text() == "Novinky BOZP"
    buttons = [button.text() for button in page.quick_actions.findChildren(QPushButton)]
    assert buttons[:5] == ["+ Úraz", "Nový úkol", "Nová událost", "💾 Záloha", "♻ Obnova"]

    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    page.resize(1280, 760)
    page.show()
    app.processEvents()
    QTest.mouseClick(page.novinky, Qt.MouseButton.LeftButton)
    assert opened == ["novinky"]

    def widths(window_width):
        page.resize(window_width, 760)
        app.processEvents()
        return [widget.width() for widget in widgets], [widget.x() for widget in widgets]

    def frame_edge(widget):
        image = widget.grab().toImage()
        return image.pixelColor(max(image.width() // 2, 0), 0).name()

    from PySide6.QtGui import QFontMetrics

    def text_fits(label):
        if not label.text():
            return True
        need = QFontMetrics(label.font()).horizontalAdvance(label.text())
        if label.wordWrap():
            return label.height() + 2 >= label.heightForWidth(max(label.width(), 1))
        return label.width() + 1 >= need

    for width in (1100, 1280, 1440, 1680):
        sizes, xs = widths(width)
        assert xs == sorted(xs), (width, xs)
        assert all(item > 70 for item in sizes), (width, sizes)
        rights = [widget.geometry().right() for widget in widgets]
        for earlier, later in zip(rights, xs[1:]):
            assert earlier <= later, (width, rights, xs)
        assert widgets[-1].geometry().right() <= content.width() + 1, (width, widgets[-1].geometry().right(), content.width())
        edges = [frame_edge(widget) for widget in widgets]
        assert edges == ["#d6dce5"] * 4, (width, edges)
        assert page.novinky.layout().contentsMargins().left() > 0
        assert page._applied_icon_size == 60, (width, page._applied_icon_size)
        assert "font-size: 28px" in page._header_title.styleSheet(), page._header_title.styleSheet()
        title = page.header.findChild(QLabel, "PageTitle")
        assert text_fits(title), (
            width,
            title.width(),
            title.font().pixelSize(),
            QFontMetrics(title.font()).horizontalAdvance(title.text()),
            page.header.width(),
        )
        info = next(label for label in page.header.findChildren(QLabel) if label.objectName() == "InfoText")
        assert text_fits(info), (width, info.width(), info.height(), info.text())
        assert page.novinky.title_label.font().pixelSize() >= 16
        assert text_fits(page.novinky.title_label)
        assert text_fits(page.novinky.value_label)
        assert text_fits(page.novinky.subtitle_label), (width, page.novinky.subtitle_label.geometry().getRect())
        for button in page.quick_actions.findChildren(QPushButton):
            advance = QFontMetrics(button.font()).horizontalAdvance(button.text())
            assert button.width() >= advance, (width, button.text(), button.width(), advance)
    narrow, wide = widths(1100)[0], widths(1680)[0]
    assert wide[1] > narrow[1]
    assert wide[2] > narrow[2]
    page.close()
    agenda.close()
    print("OK novinky-dashboard")
"""


if __name__ == "__main__":
    unittest.main()
