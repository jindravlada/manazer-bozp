"""Rozložení koláče a svislých sloupců ve společném GrafPrehledu.

Pracuje jen v dočasném prostředí Qt. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import os
import unittest
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QApplication, QSizePolicy

from core.version import APP_VERSION
from moduly.statistiky.jadro.export_model import (
    PREHLED_ANALYZY,
    PREHLED_SOUHRN,
    BodGrafuExportu,
    FiltryExportu,
    GrafExportu,
    JEDNOTKA_POCET,
    MetodikaExportu,
    MistniVolbyExportu,
    PrehledExportu,
    RadaGrafuExportu,
    SnimekExportuStatistik,
    TYP_GRAFU_KOLAC,
    TYP_GRAFU_PARETO,
    TYP_GRAFU_SLOUPCE_SVISLE,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.prehled import STAV_UPLNY_ZOBRAZENI
from moduly.statistiky.ui.grafy import GrafPrehledu
from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf
from moduly.statistiky.ui.vykresleni_grafu_exportu import (
    _sestavit_widget,
    vykreslit_graf_exportu,
)

_STREDNI = "Organizační jednotka"


def _snimek(graf: GrafExportu, klic: str) -> tuple[PrehledExportu, SnimekExportuStatistik]:
    profil = STANDARDNI_STATISTIKA
    filtry = FiltryExportu(
        date(2026, 1, 1),
        date(2026, 12, 19),
        date(2026, 12, 19),
        "spolecna",
        MetodikaExportu(profil.identifikator, profil.nazev, profil.otisk()),
        date(2026, 12, 19),
        date(2026, 12, 19),
    )
    prehled = PrehledExportu(
        klic,
        "Přehled",
        "rozlozeni",
        "Rozložení",
        MistniVolbyExportu(),
        False,
        date(2026, 12, 19),
        (),
        (),
        (graf,),
        "",
        STAV_UPLNY_ZOBRAZENI,
        (),
    )
    return prehled, SnimekExportuStatistik(filtry, (), (prehled,))


def _graf(sirka: int, vyska: int) -> GrafPrehledu:
    graf = GrafPrehledu("Graf")
    graf.setMaximumHeight(16777215)
    graf.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    graf.resize(sirka, vyska)
    graf.show()
    QApplication.processEvents()
    return graf


def _kolize(prvni: QRectF, druhy: QRectF) -> bool:
    return prvni.intersects(druhy) and prvni.intersected(druhy).width() > 0.5 and prvni.intersected(
        druhy
    ).height() > 0.5


class StatistikyGrafRozlozeniTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_verze_zustava(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")

    def test_jednoduchy_kolac_vyplni_plochu_bez_posuvu(self) -> None:
        graf = _graf(900, 480)
        graf.nastavit_kolac((("Muž", 4), ("Žena", 2), ("Nezjištěno", 1)))
        QApplication.processEvents()
        self._kolac_je_cely(graf, posuv=False)
        self.assertFalse(graf._vlastni_legenda_kolace)
        self.assertTrue(graf.chart().legend().isVisible())
        graf.deleteLater()

    def test_vysoky_kolac_nema_mezeru_nad_vysecemi(self) -> None:
        graf = _graf(420, 700)
        graf.nastavit_kolac((("Muž", 4), ("Žena", 2)))
        QApplication.processEvents()
        chart = graf.chart()
        plot = chart.plotArea()
        rada = next(series for series in chart.series() if series.pieSize() > 0)
        self.assertGreater(plot.height(), plot.width() + 24)
        polomer = min(plot.width(), plot.height()) * rada.pieSize() / 2
        stred_y = plot.top() + plot.height() * rada.verticalPosition()
        self.assertLessEqual(stred_y - polomer - plot.top(), 20)
        self._kolac_je_cely(graf, posuv=False)
        graf.deleteLater()

    def test_rozsahly_kolac_posouva_jen_kdyz_se_legenda_nevejde(self) -> None:
        nazvy = tuple((f"Kategorie {index:02d} s delším názvem", (index % 5) + 1) for index in range(36))
        graf = _graf(520, 360)
        graf.setMaximumHeight(360)
        graf.resize(520, 360)
        QApplication.processEvents()
        graf.nastavit_kolac(nazvy)
        QApplication.processEvents()
        self.assertTrue(graf._vlastni_legenda_kolace)
        self.assertGreater(graf._pohled.minimumHeight(), graf._scroll.viewport().height())
        self.assertGreater(graf._scroll.verticalScrollBar().maximum(), 0)
        texty = {polozka.text() for polozka in graf._legenda_kolace if hasattr(polozka, "text")}
        self.assertEqual(texty, {nazev for nazev, _pocet in nazvy})
        self._kolac_je_cely(graf, posuv=True)
        graf.setMaximumHeight(16777215)
        graf.resize(520, 900)
        QApplication.processEvents()
        if graf._pohled.minimumHeight() <= graf._scroll.viewport().height():
            self.assertEqual(graf._scroll.verticalScrollBar().maximum(), 0)
        graf.deleteLater()

    def test_svisle_popisky_se_nataceji_jen_kdyz_je_to_potreba(self) -> None:
        skupiny = tuple((f"{_STREDNI} {index}", index + 1) for index in range(4))
        graf = _graf(380, 460)
        graf.nastavit_svisle_sloupce(skupiny, uplne=True, nazev_rady="Počet")
        QApplication.processEvents()
        self.assertFalse(graf._svisle_popisky_vodorovne)
        self.assertTrue(all(polozka.rotation() == -90 for polozka in graf._popisky_kategorii))
        self._popisky_se_nekryji_s_legendou(graf)
        self.assertEqual(
            {polozka.toPlainText() for polozka in graf._popisky_kategorii},
            {nazev for nazev, _pocet in skupiny},
        )

        graf.resize(1200, 460)
        QApplication.processEvents()
        self.assertTrue(graf._svisle_popisky_vodorovne)
        self.assertTrue(all(polozka.rotation() == 0 for polozka in graf._popisky_kategorii))
        self._popisky_se_nekryji_s_legendou(graf)
        self.assertEqual(graf._scroll.horizontalScrollBar().maximum(), 0)
        graf.deleteLater()

    def test_kratke_svisle_popisky_zustanou_vodorovne(self) -> None:
        graf = _graf(900, 420)
        graf.nastavit_svisle_sloupce((("A", 3), ("B", 5), ("C", 2)), uplne=True)
        QApplication.processEvents()
        self.assertTrue(graf._svisle_popisky_vodorovne)
        self.assertEqual(graf._scroll.horizontalScrollBar().maximum(), 0)
        self.assertEqual(graf._scroll.verticalScrollBar().maximum(), 0)
        self._popisky_se_nekryji_s_legendou(graf)
        graf.deleteLater()

    def test_pareto_drzi_legendu_mimo_popisky(self) -> None:
        graf = _graf(900, 460)
        skupiny = tuple((f"{_STREDNI} {index}", index + 2) for index in range(6))
        graf.nastavit_pareto(skupiny, tuple(float(index + 1) * 10 for index in range(6)))
        QApplication.processEvents()
        self.assertEqual(len(graf._popisky_kategorii), 6)
        self._popisky_se_nekryji_s_legendou(graf)
        self.assertEqual(
            graf.chart().legend().alignment(),
            Qt.AlignmentFlag.AlignTop,
        )
        plot = graf.chart().plotArea()
        self.assertGreater(plot.height(), 180)
        self.assertLess(graf.chart().margins().bottom(), 60)
        self.assertTrue(
            all(polozka.rotation() == 0 for polozka in graf._pohled._popisky_kategorii)
        )
        graf.deleteLater()

    def test_maximalizace_a_schranka_zachovaji_rozlozeni(self) -> None:
        graf = _graf(900, 480)
        graf.nastavit_kolac((("Muž", 4), ("Žena", 1)))
        QApplication.processEvents()
        okno = otevrit_maximalizovany_graf(graf)
        okno.resize(1100, 760)
        okno.show()
        QApplication.processEvents()
        self._kolac_je_cely(okno.graf, posuv=False)
        snimek = okno.pixmap_grafu()
        self.assertFalse(snimek.isNull())
        self.assertGreaterEqual(snimek.height(), okno.graf._pohled.height())
        schranka = graf.pixmap_bez_ovladani()
        self.assertFalse(schranka.isNull())
        self.assertGreaterEqual(schranka.width(), graf._pohled.width())
        okno.close()

        graf.nastavit_svisle_sloupce((("A", 3), ("B", 5), ("C", 1)), uplne=True)
        QApplication.processEvents()
        self._popisky_se_nekryji_s_legendou(graf)
        snimek = graf.pixmap_bez_ovladani()
        self.assertGreaterEqual(snimek.width(), graf._pohled.width())
        graf.deleteLater()

    def test_export_png_a_odt_drzi_kolac_i_svisle_sloupce(self) -> None:
        kolac = GrafExportu(
            "kolac",
            "Koláč",
            TYP_GRAFU_KOLAC,
            JEDNOTKA_POCET,
            (
                RadaGrafuExportu(
                    "Počet",
                    (
                        BodGrafuExportu("Muž", 4, STAV_UPLNY_ZOBRAZENI),
                        BodGrafuExportu("Žena", 1, STAV_UPLNY_ZOBRAZENI),
                    ),
                ),
            ),
        )
        svisle = GrafExportu(
            "svisle",
            "Svislé",
            TYP_GRAFU_SLOUPCE_SVISLE,
            JEDNOTKA_POCET,
            (
                RadaGrafuExportu(
                    "Počet",
                    tuple(
                        BodGrafuExportu(f"{_STREDNI} {index}", index + 1, STAV_UPLNY_ZOBRAZENI)
                        for index in range(4)
                    ),
                ),
            ),
        )
        pareto = GrafExportu(
            "pareto",
            "Pareto",
            TYP_GRAFU_PARETO,
            JEDNOTKA_POCET,
            (
                RadaGrafuExportu(
                    "Počet",
                    tuple(
                        BodGrafuExportu(f"A{index}", index + 1, STAV_UPLNY_ZOBRAZENI)
                        for index in range(4)
                    ),
                ),
            ),
            kumulativni=(25.0, 50.0, 75.0, 100.0),
        )
        for graf, klic in (
            (kolac, PREHLED_ANALYZY),
            (svisle, PREHLED_SOUHRN),
            (pareto, PREHLED_SOUHRN),
        ):
            prehled, snimek = _snimek(graf, klic)
            widget = _sestavit_widget(graf, prehled, snimek, 1400, 800)
            try:
                if graf.typ == TYP_GRAFU_KOLAC:
                    self._kolac_je_cely(widget, posuv=False)
                else:
                    self.assertEqual(len(widget._popisky_kategorii), 4)
                    self._popisky_se_nekryji_s_legendou(widget)
            finally:
                widget.close()
                widget.deleteLater()
            png = vykreslit_graf_exportu(graf, prehled, snimek)
            odt = vykreslit_graf_exportu(graf, prehled, snimek, pro_odt=True)
            self.assertFalse(png.isNull(), graf.typ)
            self.assertFalse(odt.isNull(), graf.typ)
            self.assertGreater(png.width(), 400, graf.typ)
            self.assertGreater(png.height(), 200, graf.typ)
            self.assertGreater(odt.width(), 400, graf.typ)
            self.assertGreater(odt.height(), 200, graf.typ)

    def _kolac_je_cely(self, graf: GrafPrehledu, *, posuv: bool) -> None:
        chart = graf.chart()
        self.assertIsNotNone(chart)
        rada = next(series for series in chart.series() if series.pieSize() > 0)
        plot = chart.plotArea()
        self.assertGreater(plot.width(), 40)
        self.assertGreater(plot.height(), 40)
        mensi = min(plot.width(), plot.height())
        self.assertGreaterEqual(rada.pieSize() * mensi, mensi * 0.62)
        self.assertTrue(any("%" in text for text in (polozka.text() for polozka in graf._popisky_hodnot)))
        hranice = QRectF(chart.rect()).adjusted(-2, -2, 2, 2)
        for polozka in graf._popisky_hodnot:
            self.assertTrue(hranice.contains(polozka.mapRectToScene(polozka.boundingRect())))
        if not posuv:
            self.assertEqual(graf._scroll.verticalScrollBar().maximum(), 0)
            self.assertEqual(graf._scroll.horizontalScrollBar().maximum(), 0)
        if graf._vlastni_legenda_kolace:
            self.assertTrue(graf._legenda_kolace)
        else:
            legenda = chart.legend().geometry()
            self.assertGreater(legenda.height(), 0)
            self.assertLessEqual(legenda.bottom(), chart.rect().bottom() + 1)

    def _popisky_se_nekryji_s_legendou(self, graf: GrafPrehledu) -> None:
        chart = graf.chart()
        legenda = chart.mapRectToScene(chart.legend().geometry())
        self.assertGreater(legenda.height(), 0)
        self.assertLess(legenda.bottom(), chart.plotArea().top() + 1)
        for polozka in graf._popisky_kategorii:
            rect = polozka.sceneBoundingRect()
            self.assertFalse(_kolize(rect, legenda), polozka.toPlainText())
            self.assertLessEqual(rect.right(), chart.rect().right() + 2)
            self.assertGreaterEqual(rect.left(), chart.rect().left() - 2)
            self.assertLessEqual(rect.bottom(), chart.rect().bottom() + 2)
