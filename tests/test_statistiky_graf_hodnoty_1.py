"""Popisky hodnot ve společné komponentě statistických grafů.

Pracuje jen v dočasném prostředí Qt. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import os
import unittest
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCharts import QPieSeries
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication, QGraphicsSimpleTextItem

from core.widgets.persistent_tooltips import TOOLTIP_DISPLAY_MS
from moduly.statistiky.sluzby.prehled import (
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
)
from moduly.statistiky.ui.grafy import GrafPrehledu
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
        rada = next(series for series in graf.chart().series() if isinstance(series, QPieSeries))
        popisky = [vysec.label() for vysec in rada.slices() if vysec.isLabelVisible()]
        self.assertTrue(any(text.startswith("4") and "%" in text for text in popisky))
        self.assertTrue(any(text.startswith("1") and "%" in text for text in popisky))
        graf._hodnoty_prepinac.setChecked(False)
        QApplication.processEvents()
        rada = next(series for series in graf.chart().series() if isinstance(series, QPieSeries))
        self.assertTrue(all(not vysec.isLabelVisible() for vysec in rada.slices()))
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
        pixmap = okno.pixmap_grafu()
        self.assertFalse(pixmap.isNull())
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
