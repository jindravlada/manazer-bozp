"""Popisky hodnot ve společné komponentě statistických grafů.

Pracuje jen v dočasném prostředí Qt. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import os
import unittest
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCharts import QLineSeries
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsLineItem,
    QGraphicsSimpleTextItem,
)

from core.widgets.persistent_tooltips import TOOLTIP_DISPLAY_MS
from moduly.statistiky.sluzby.prehled import (
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
)
from moduly.statistiky.ui.grafy import GrafPrehledu, _usecka_protina_obdelnik
from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf


def _texty_popisku(graf: GrafPrehledu) -> tuple[str, ...]:
    chart = graf.chart()
    if chart is None:
        return ()
    return tuple(
        item.text()
        for item in chart.childItems()
        if isinstance(item, QGraphicsSimpleTextItem)
    )


def _polozky_popisku(graf: GrafPrehledu) -> tuple[QGraphicsSimpleTextItem, ...]:
    chart = graf.chart()
    if chart is None:
        return ()
    return tuple(
        item
        for item in chart.childItems()
        if isinstance(item, QGraphicsSimpleTextItem)
    )


def _odkazove_cary(graf: GrafPrehledu) -> tuple[QGraphicsLineItem, ...]:
    return tuple(graf._odkazove_cary)


class StatistikyGrafHodnotyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _graf(self, nazev: str = "Graf") -> GrafPrehledu:
        graf = GrafPrehledu(nazev)
        graf.resize(720, 420)
        graf.show()
        QApplication.processEvents()
        return graf

    def test_vodorovne_sloupce_maji_hodnoty_a_lze_je_vypnout(self) -> None:
        graf = self._graf("Organizace")
        graf.nastavit_sloupce((("Hala A", 4), ("Hala B", 2)), uplne=True)
        QApplication.processEvents()
        self.assertTrue(graf._hodnoty_prepinac.isChecked())
        self.assertIn("4", _texty_popisku(graf))
        self.assertIn("2", _texty_popisku(graf))
        graf._hodnoty_prepinac.setChecked(False)
        QApplication.processEvents()
        self.assertEqual(_texty_popisku(graf), ())
        graf.deleteLater()

    def test_svisle_sloupce_maji_hodnoty_nad_sloupcem(self) -> None:
        graf = self._graf("Svisle")
        graf.nastavit_svisle_sloupce((("A", 3), ("B", 5)), uplne=True)
        QApplication.processEvents()
        self.assertIn("3", _texty_popisku(graf))
        self.assertIn("5", _texty_popisku(graf))
        graf.deleteLater()

    def test_spojnice_ukaze_hodnotu_a_neuplne_minimum(self) -> None:
        graf = self._graf("Vývoj")
        graf.nastavit_caru(
            (
                BodGrafu("1", 5, STAV_NEUPLNY_ZOBRAZENI, dolni_hranice=True),
                BodGrafu("2", 7, STAV_UPLNY_ZOBRAZENI),
            ),
            nazev="Počet úrazů",
            cele=True,
        )
        QApplication.processEvents()
        texty = _texty_popisku(graf)
        self.assertIn("≥ 5", texty)
        self.assertIn("7", texty)
        graf.deleteLater()

    def test_kolac_ukaze_absolutni_hodnotu_i_podil(self) -> None:
        graf = self._graf("Koláč")
        graf.nastavit_kolac((("Muž", 4), ("Žena", 1)))
        QApplication.processEvents()
        popisky = _texty_popisku(graf)
        self.assertTrue(any(text.startswith("4") and "%" in text for text in popisky))
        self.assertTrue(any(text.startswith("1") and "%" in text for text in popisky))
        graf._hodnoty_prepinac.setChecked(False)
        QApplication.processEvents()
        self.assertEqual(_texty_popisku(graf), ())
        self.assertEqual(_odkazove_cary(graf), ())
        graf.deleteLater()

    def test_popisky_hodnot_jsou_vetsi_a_tucne(self) -> None:
        graf = self._graf("Písmo")
        graf.nastavit_sloupce((("Hala A", 4),), uplne=True)
        QApplication.processEvents()
        polozky = _polozky_popisku(graf)
        self.assertTrue(polozky)
        for polozka in polozky:
            self.assertGreaterEqual(polozka.font().pointSize(), 11)
            self.assertTrue(polozka.font().bold())
        graf.deleteLater()

    def test_spojnice_neprekryvaji_hodnoty(self) -> None:
        graf = self._graf("Spojnice")
        graf.nastavit_caru(
            (
                BodGrafu("1", 2, STAV_UPLNY_ZOBRAZENI),
                BodGrafu("2", 8, STAV_UPLNY_ZOBRAZENI),
                BodGrafu("3", 3, STAV_UPLNY_ZOBRAZENI),
                BodGrafu("4", 7, STAV_UPLNY_ZOBRAZENI),
            ),
            nazev="Počet",
            cele=True,
        )
        QApplication.processEvents()
        chart = graf.chart()
        rada = next(series for series in chart.series() if isinstance(series, QLineSeries))
        body = [
            chart.mapToPosition(QPointF(rada.at(index).x(), rada.at(index).y()), rada)
            for index in range(rada.count())
        ]
        usecky = tuple(zip(body, body[1:]))
        for polozka in _polozky_popisku(graf):
            rect = QRectF(polozka.pos(), polozka.boundingRect().size())
            self.assertFalse(
                any(_usecka_protina_obdelnik(a, b, rect) for a, b in usecky),
                polozka.text(),
            )
        graf.deleteLater()

    def test_mala_vysec_ma_popisek_s_odkazovou_carou(self) -> None:
        graf = self._graf("Malé výseče")
        graf.nastavit_kolac((("A", 20), ("B", 1), ("C", 1)))
        QApplication.processEvents()
        popisky = _texty_popisku(graf)
        self.assertTrue(any(text.startswith("1") and "%" in text for text in popisky))
        self.assertEqual(sum(1 for text in popisky if text.startswith("1")), 2)
        cary = _odkazove_cary(graf)
        self.assertEqual(len(cary), 2)
        for cara in cary:
            self.assertTrue(
                any(
                    QRectF(polozka.pos(), polozka.boundingRect().size())
                    .adjusted(-3, -3, 3, 3)
                    .contains(cara.line().p2())
                    or QRectF(polozka.pos(), polozka.boundingRect().size())
                    .adjusted(-3, -3, 3, 3)
                    .contains(cara.line().p1())
                    for polozka in _polozky_popisku(graf)
                )
            )
        graf.deleteLater()

    def test_neuplny_kolac_uvede_podil_ze_znamych_udaju(self) -> None:
        graf = self._graf("Neúplný koláč")
        graf.nastavit_kolac((("Muž", 4), ("Žena", 1)), uplne=False)
        QApplication.processEvents()
        poznamka = graf._poznamka_kolace.toPlainText() if graf._poznamka_kolace else ""
        self.assertIn("známých údajů", poznamka)
        self.assertIn("nikoli ze všech evidovaných případů", poznamka)
        self.assertTrue(any(text.startswith("≥") for text in _texty_popisku(graf)))
        graf.deleteLater()

    def test_neuplne_sloupce_zachovaji_znama_minima(self) -> None:
        graf = self._graf("Neúplné")
        graf.nastavit_sloupce((("Hala A", 5),), uplne=False)
        QApplication.processEvents()
        self.assertIn("≥ 5", _texty_popisku(graf))
        graf.deleteLater()

    def test_maximalizace_kopie_a_export_zachovaji_hodnoty(self) -> None:
        graf = self._graf("Kopie")
        graf.nastavit_caru(
            (BodGrafu("1", Decimal("2"), STAV_UPLNY_ZOBRAZENI),),
            nazev="Počet",
            cele=True,
        )
        QApplication.processEvents()
        kopie = graf.vytvorit_kopii()
        kopie.resize(720, 420)
        kopie.show()
        QApplication.processEvents()
        self.assertIn("2", _texty_popisku(kopie))
        export = graf.vytvorit_kopii()
        export.pripravit_pro_export()
        export.nastavit_caru(
            (BodGrafu("1", Decimal("2"), STAV_UPLNY_ZOBRAZENI),),
            nazev="Počet",
            cele=True,
        )
        export.resize(720, 420)
        export.show()
        QApplication.processEvents()
        self.assertFalse(export._hodnoty_prepinac.isVisible())
        self.assertIn("2", _texty_popisku(export))
        export.deleteLater()
        okno = otevrit_maximalizovany_graf(graf)
        QApplication.processEvents()
        self.assertIn("2", _texty_popisku(okno.graf))
        self.assertTrue(okno.graf._hodnoty_prepinac.isVisible())
        s_prepinacem = okno.graf.grab()
        pixmap = okno.pixmap_grafu()
        self.assertFalse(pixmap.isNull())
        self.assertTrue(okno.graf._hodnoty_prepinac.isVisible())
        okno.graf._hodnoty_prepinac.hide()
        bez_prepinace = okno.graf.grab()
        okno.graf._hodnoty_prepinac.show()
        self.assertEqual(pixmap.toImage(), bez_prepinace.toImage())
        self.assertNotEqual(s_prepinacem.toImage(), pixmap.toImage())
        okno.close()
        kopie.deleteLater()
        graf.deleteLater()

    def test_tooltip_zustane_behem_najeti(self) -> None:
        from unittest.mock import patch

        graf = self._graf("Tooltip")
        graf.nastavit_caru(
            (BodGrafu("1", 1, STAV_UPLNY_ZOBRAZENI),),
            nazev="Počet",
            cele=True,
        )
        with patch("core.widgets.persistent_tooltips.QToolTip.showText") as show_text:
            graf._tooltip_bodu(QPointF(0, 1), True)
            self.assertTrue(show_text.called)
            self.assertEqual(show_text.call_args.args[4], TOOLTIP_DISPLAY_MS)
        graf.deleteLater()
