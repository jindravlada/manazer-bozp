"""Dynamické rozložení pracovní plochy podle viditelnosti panelů."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

_TMP = Path(tempfile.mkdtemp())

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.dashboard.viditelnost_panelu import (
        DOLNI_LEVY,
        DOLNI_PRAVY,
        NastaveniPlochy,
        UsporadaniPanelu,
        nacti_nastaveni_plochy,
        nacti_usporadani_panelu,
        nacti_viditelnost_panelu,
        smaz_viditelnost_panelu,
        uloz_nastaveni_plochy,
        vychozi_viditelnost_panelu,
    )
    from moduly.dashboard.ui.dashboard_page import DashboardPage
    from moduly.dashboard.ui.nastaveni_plochy_dialog import NastaveniPlochyDialog


def _rect(page, widget) -> QRect:
    return QRect(widget.mapTo(page, widget.rect().topLeft()), widget.size())


class RozlozeniPlochyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        smaz_viditelnost_panelu()
        self.page = DashboardPage()
        self.identity = {
            name: widget
            for name, widget in self.page._panely_obsahu()
        }
        self.page.resize(1280, 900)
        self.page.show()
        self._settle()

    def tearDown(self) -> None:
        self.page.deleteLater()
        self._settle()

    def _settle(self) -> None:
        for _ in range(16):
            QApplication.processEvents()

    def _pouzit(self, volba: dict[str, bool]) -> None:
        self.page._pouzit_viditelnost_panelu(volba)
        self._settle()

    def _viditelne_dolni(self):
        return [
            widget
            for _name, widget in self.page._panely_obsahu()
            if widget in (
                self.page.today,
                self.page.calendar,
                self.page.stats,
                self.page.controls,
                self.page.accidents,
                self.page.activity,
                self.page.upcoming,
                self.page.accident_duties,
            )
            and not widget.isHidden()
        ]

    def _assert_bez_prekryvu(self) -> None:
        widgets = [
            self.page.header,
            self.page.novinky,
            self.page.days_without_accident,
            self.page.quick_actions,
            self.page.summary,
            self.page.exam_retraining,
            *self._viditelne_dolni(),
        ]
        rects = [_rect(self.page, widget) for widget in widgets if not widget.isHidden()]
        for index, first in enumerate(rects):
            for second in rects[index + 1 :]:
                intersection = first.intersected(second)
                self.assertFalse(
                    intersection.width() > 1 and intersection.height() > 1,
                    intersection,
                )

    def _assert_sloupec_bez_diry(self, layout) -> None:
        widgets = [
            layout.itemAt(index).widget()
            for index in range(layout.count())
            if layout.itemAt(index).widget() is not None
            and not layout.itemAt(index).widget().isHidden()
        ]
        widgets.sort(key=lambda widget: _rect(self.page, widget).y())
        for previous, current in zip(widgets, widgets[1:]):
            previous_rect = _rect(self.page, previous)
            current_rect = _rect(self.page, current)
            gap = current_rect.y() - previous_rect.bottom()
            self.assertGreaterEqual(gap, 8)
            self.assertLessEqual(gap, 22)

    def test_stejne_instance_po_preskladani(self) -> None:
        volba = vychozi_viditelnost_panelu()
        volba["statistiky"] = False
        volba["kalendar"] = False
        self._pouzit(volba)
        for name, widget in self.page._panely_obsahu():
            self.assertIs(widget, self.identity[name])

    def test_dva_velke_panely_sdileji_sirku_a_vyplni_vysku(self) -> None:
        volba = {key: False for key in vychozi_viditelnost_panelu()}
        volba["nadchazejici"] = True
        volba["povinnosti_urazu"] = True
        self._pouzit(volba)
        upcoming = _rect(self.page, self.page.upcoming)
        duties = _rect(self.page, self.page.accident_duties)
        lower = _rect(self.page, self.page._lower)
        self.assertTrue(self.page._column_left.isVisible())
        self.assertTrue(self.page._column_right.isVisible())
        self.assertLessEqual(abs(upcoming.width() - duties.width()), 8)
        self.assertGreaterEqual(upcoming.width() + duties.width() + 14, lower.width() - 4)
        self.assertGreaterEqual(upcoming.height(), 340)
        self.assertGreater(upcoming.height(), 340)
        self.assertEqual(upcoming.height(), duties.height())
        self.assertGreaterEqual(upcoming.bottom(), lower.bottom() - 4)
        self._assert_bez_prekryvu()

    def test_jediny_dolni_panel_bere_celou_sirku(self) -> None:
        volba = {key: False for key in vychozi_viditelnost_panelu()}
        volba["statistiky"] = True
        self._pouzit(volba)
        stats = _rect(self.page, self.page.stats)
        lower = _rect(self.page, self.page._lower)
        self.assertGreaterEqual(stats.width(), lower.width() - 4)
        self.assertTrue(self.page._column_left.isHidden())
        self.assertFalse(self.page._column_right.isHidden())
        self.assertTrue(self.page.upcoming.isHidden())
        self._assert_bez_prekryvu()

    def test_skryty_panel_nezabira_misto_a_zmena_je_hned(self) -> None:
        volba = vychozi_viditelnost_panelu()
        volba["statistiky"] = False
        volba["kontroly"] = False
        self._pouzit(volba)
        self.assertTrue(self.page.stats.isHidden())
        self.assertTrue(self.page.controls.isHidden())
        self.assertIs(self.page.stats.parent(), self.page._parking)
        self.assertIs(self.page.controls.parent(), self.page._parking)
        self._assert_sloupec_bez_diry(self.page._column_left_layout)
        self._assert_sloupec_bez_diry(self.page._column_right_layout)
        self._assert_bez_prekryvu()
        self.assertFalse(self.page.upcoming.isHidden())
        self.assertFalse(self.page.accident_duties.isHidden())

    def test_zmena_okna_drzi_dva_sloupce_bez_prekryvu(self) -> None:
        for width, height in ((1000, 760), (1500, 980)):
            self.page.resize(width, height)
            self._settle()
            self._assert_bez_prekryvu()
            self._assert_sloupec_bez_diry(self.page._column_left_layout)
            self._assert_sloupec_bez_diry(self.page._column_right_layout)
            upcoming = _rect(self.page, self.page.upcoming)
            duties = _rect(self.page, self.page.accident_duties)
            self.assertLessEqual(abs(upcoming.width() - duties.width()), 8)
            self.assertEqual(self.page.scroll_area.horizontalScrollBar().maximum(), 0)

    def test_skryti_vseho_ponecha_nastaveni(self) -> None:
        self._pouzit({key: False for key in vychozi_viditelnost_panelu()})
        self.assertTrue(self.page._lower.isHidden())
        self.assertTrue(self.page._indicators.isHidden())
        self.assertFalse(self.page.header.isHidden())
        self.assertFalse(self.page.settings_button.isHidden())
        self.assertTrue(self.page.settings_button.isEnabled())
        self._assert_bez_prekryvu()

    def _poradi(self, layout) -> list:
        widgets = []
        for index in range(layout.count()):
            widget = layout.itemAt(index).widget()
            if widget is not None:
                widgets.append(widget)
        return widgets

    def test_vychozi_sloupce_drzi_poradi(self) -> None:
        levy = self._poradi(self.page._column_left_layout)
        pravy = self._poradi(self.page._column_right_layout)
        self.assertEqual(
            levy,
            [self.page.today, self.page.upcoming, self.page.activity],
        )
        self.assertEqual(
            pravy,
            [
                self.page.calendar,
                self.page.accident_duties,
                self.page.stats,
                self.page.controls,
                self.page.accidents,
            ],
        )
        self.assertEqual(list(DOLNI_LEVY), ["pripominky", "nadchazejici", "posledni_aktivita"])
        self.assertEqual(
            list(DOLNI_PRAVY),
            ["kalendar", "povinnosti_urazu", "statistiky", "kontroly", "urazy"],
        )
        self._assert_sloupec_bez_diry(self.page._column_left_layout)
        self._assert_sloupec_bez_diry(self.page._column_right_layout)

    def test_nahoru_a_presun_sloupce_se_projevi_hned_a_po_restartu(self) -> None:
        dialog = NastaveniPlochyDialog(nacti_nastaveni_plochy())
        self.assertEqual(dialog._klice(dialog.seznam_levy), list(DOLNI_LEVY))
        dialog.seznam_levy.setCurrentRow(2)
        dialog.up_button.click()
        self.assertEqual(
            dialog._klice(dialog.seznam_levy),
            ["pripominky", "posledni_aktivita", "nadchazejici"],
        )
        dialog.seznam_pravy.setCurrentRow(0)
        dialog.left_button.click()
        self.assertEqual(dialog._klice(dialog.seznam_pravy)[0], "povinnosti_urazu")
        self.assertEqual(dialog._klice(dialog.seznam_levy)[-1], "kalendar")
        dialog.checkboxes["statistiky"].setChecked(False)
        self.page._pouzit_viditelnost_panelu(dialog.volba())
        self._settle()
        levy = self._poradi(self.page._column_left_layout)
        self.assertEqual(
            levy,
            [
                self.page.today,
                self.page.activity,
                self.page.upcoming,
                self.page.calendar,
            ],
        )
        self.assertTrue(self.page.stats.isHidden())
        self.assertIs(self.page.stats.parent(), self.page._parking)

        page2 = DashboardPage()
        self.assertTrue(page2.stats.isHidden())
        self.assertIs(page2.calendar.parent(), page2._column_left)
        poradi = self._poradi(page2._column_left_layout)
        self.assertEqual(
            poradi,
            [page2.today, page2.activity, page2.upcoming, page2.calendar],
        )
        page2.deleteLater()
        dialog.deleteLater()

    def test_opakovane_obnoveni_vychoziho_nesmaze_widgety(self) -> None:
        viditelnost = vychozi_viditelnost_panelu()
        viditelnost["statistiky"] = False
        usporadani = UsporadaniPanelu(
            levy=["nadchazejici", "pripominky", "posledni_aktivita"],
            pravy=["kalendar", "statistiky", "povinnosti_urazu", "kontroly", "urazy"],
        )
        uloz_nastaveni_plochy(NastaveniPlochy(viditelnost, usporadani))
        self._pouzit(viditelnost)
        self.assertTrue(self.page.stats.isHidden())

        dialog = NastaveniPlochyDialog(nacti_nastaveni_plochy())
        dialog.show()
        QTest.qWait(20)
        for _ in range(3):
            QTest.mouseClick(dialog.restore_button, Qt.MouseButton.LeftButton)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            QTest.qWait(20)
            for klic, box in dialog.checkboxes.items():
                self.assertTrue(shiboken6.isValid(box), klic)
                self.assertTrue(box.isChecked(), klic)
            self.assertEqual(dialog._klice(dialog.seznam_levy), list(DOLNI_LEVY))
            self.assertEqual(dialog._klice(dialog.seznam_pravy), list(DOLNI_PRAVY))
            self.assertFalse(nacti_viditelnost_panelu()["statistiky"])
            self.assertEqual(nacti_usporadani_panelu(), usporadani)
            self.assertTrue(self.page.stats.isHidden())
        dialog.deleteLater()

    def test_obnoveni_vrati_i_poradi(self) -> None:
        dialog = NastaveniPlochyDialog(nacti_nastaveni_plochy())
        dialog.seznam_levy.setCurrentRow(0)
        dialog.right_button.click()
        dialog.restore_button.click()
        self.assertEqual(dialog._klice(dialog.seznam_levy), list(DOLNI_LEVY))
        self.assertEqual(dialog._klice(dialog.seznam_pravy), list(DOLNI_PRAVY))
        self.assertTrue(all(box.isChecked() for box in dialog.checkboxes.values()))
        dialog.deleteLater()

    def test_opakovane_zmeny_nejsou_sirsi_nez_okno(self) -> None:
        volba = vychozi_viditelnost_panelu()
        for _ in range(4):
            volba["rychle_akce"] = False
            self._pouzit(volba)
            volba["rychle_akce"] = True
            self._pouzit(volba)
            self.assertEqual(self.page.scroll_area.horizontalScrollBar().maximum(), 0)
            content = self.page.scroll_area.widget()
            viewport = self.page.scroll_area.viewport()
            self.assertLessEqual(content.width(), viewport.width() + 2)
            self.assertFalse(self.page.quick_actions.isHidden())
        self._assert_bez_prekryvu()

    def test_skryti_kalendare_zachova_horniradu_a_viditelnost(self) -> None:
        viditelne = {
            "novinky",
            "dny_bez_urazu",
            "rychle_akce",
            "pripominky",
            "nadchazejici",
            "kalendar",
            "povinnosti_urazu",
        }
        volba = {klic: klic in viditelne for klic in vychozi_viditelnost_panelu()}
        self.page.resize(900, 800)
        self._pouzit(volba)
        self._assert_viditelnost_odpovida_ulozeni()
        self._assert_horni_rada_je_citelna()
        sirky_po_skryti = []
        for _ in range(3):
            volba["kalendar"] = False
            self._pouzit(volba)
            self._assert_viditelnost_odpovida_ulozeni()
            self._assert_horni_rada_je_citelna()
            self.assertIs(self.page.calendar.parent(), self.page._parking)
            sirky_po_skryti.append(self.page.novinky.width())
            volba["kalendar"] = True
            self._pouzit(volba)
            self._assert_viditelnost_odpovida_ulozeni()
            self._assert_horni_rada_je_citelna()
            self.assertIs(self.page.calendar.parent(), self.page._column_right)
        self.assertLessEqual(max(sirky_po_skryti) - min(sirky_po_skryti), 8)

    def test_horni_rada_nezavisi_na_souhrnu_ani_dolnich_panelech(self) -> None:
        horni = ("novinky", "dny_bez_urazu", "rychle_akce")
        dolni = (
            "pripominky",
            "nadchazejici",
            "posledni_aktivita",
            "kalendar",
            "povinnosti_urazu",
            "statistiky",
            "kontroly",
            "urazy",
        )
        for width in (900, 1100, 1280, 1440, 1680):
            self.page.resize(width, 800)
            hlavicky = []
            for mask in range(8):
                volba = vychozi_viditelnost_panelu()
                for bit, klic in enumerate(horni):
                    volba[klic] = bool(mask & (1 << bit))
                volba["souhrn"] = True
                volba["zkousky"] = True
                self._pouzit(volba)
                zaklad = self.page._sirky_horni_rady()
                hlavicky.append(zaklad[0])
                self._assert_citelnost_horni_rady(width)
                for klic in ("souhrn", "zkousky"):
                    volba[klic] = False
                    self._pouzit(volba)
                    self.assertEqual(
                        self.page._sirky_horni_rady(),
                        zaklad,
                        (width, mask, klic),
                    )
                    volba[klic] = True
                    self._pouzit(volba)
                    self.assertEqual(self.page._sirky_horni_rady(), zaklad)
            if width >= 1280:
                self.assertEqual(len(set(hlavicky)), 1, (width, hlavicky))
                self.assertEqual(self.page._applied_icon_size, 60)
                self.assertIn("font-size: 28px", self.page._header_title.styleSheet())

        self.page.resize(1280, 800)
        volba = vychozi_viditelnost_panelu()
        self._pouzit(volba)
        zaklad = self.page._sirky_horni_rady()
        for klic in dolni:
            volba[klic] = False
            self._pouzit(volba)
            self.assertEqual(self.page._sirky_horni_rady(), zaklad, klic)
            volba[klic] = True
            self._pouzit(volba)
            self.assertEqual(self.page._sirky_horni_rady(), zaklad, klic)
        self.assertEqual(self.page.scroll_area.horizontalScrollBar().maximum(), 0)
        content = self.page.scroll_area.widget()
        viewport = self.page.scroll_area.viewport()
        self.assertLessEqual(content.width(), viewport.width() + 160)

    def _assert_viditelnost_odpovida_ulozeni(self) -> None:
        ulozeno = nacti_viditelnost_panelu()
        for klic, widget in self.page._panely_obsahu():
            self.assertEqual(widget.isHidden(), not ulozeno[klic], klic)

    def _assert_citelnost_horni_rady(self, width: int) -> None:
        if not self.page.novinky.isHidden():
            self.assertGreater(self.page.novinky.width(), 70)
            self.assertTrue(self._text_se_vejde(self.page.novinky.title_label))
        if not self.page.days_without_accident.isHidden() and width >= 1100:
            self.assertGreater(self.page.days_without_accident.width(), 70)
        if not self.page.quick_actions.isHidden():
            for button in self.page._quick_buttons:
                need = QFontMetrics(button.font()).horizontalAdvance(button.text())
                self.assertGreaterEqual(button.width() + 1, need, button.text())
        if width >= 1100:
            self.assertEqual(self.page.scroll_area.horizontalScrollBar().maximum(), 0)
            content = self.page.scroll_area.widget()
            viewport = self.page.scroll_area.viewport()
            self.assertLessEqual(content.width(), viewport.width() + 2)
        if self.page._header_icon is not None and width >= 1280:
            self.assertEqual(self.page._applied_icon_size, 60)
            self.assertEqual(self.page._header_icon.width(), 60)
            self.assertIn("font-size: 28px", self.page._header_title.styleSheet())

    def _assert_horni_rada_je_citelna(self) -> None:
        self.assertFalse(self.page.novinky.isHidden())
        self.assertGreater(self.page.novinky.width(), 70)
        self.assertTrue(self._text_se_vejde(self.page.novinky.title_label))
        self.assertLess(
            self.page.header.width(),
            max(self.page.novinky.width(), 1) + self.page.scroll_area.viewport().width() // 2,
        )
        for button in self.page._quick_buttons:
            need = QFontMetrics(button.font()).horizontalAdvance(button.text())
            self.assertGreaterEqual(button.width() + 1, need, button.text())
        content = self.page.scroll_area.widget()
        viewport = self.page.scroll_area.viewport()
        self.assertLessEqual(content.minimumSizeHint().width(), viewport.width() + 160)

    def _text_se_vejde(self, label) -> bool:
        if label.wordWrap():
            return label.height() + 2 >= label.heightForWidth(max(label.width(), 1))
        need = QFontMetrics(label.font()).horizontalAdvance(label.text())
        return label.width() + 1 >= need
