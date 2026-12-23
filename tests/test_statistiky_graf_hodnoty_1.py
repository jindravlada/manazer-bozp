"""Popisky hodnot ve společné komponentě statistických grafů.

Pracuje jen v dočasném prostředí Qt. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import os
import unittest
from datetime import date
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCharts import QLineSeries
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsLineItem,
    QGraphicsSimpleTextItem,
)

from core.widgets.persistent_tooltips import TOOLTIP_DISPLAY_MS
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
    TYP_GRAFU_CARA,
    TYP_GRAFU_KOLAC,
    TYP_GRAFU_KOMBINACE,
    TYP_GRAFU_PARETO,
    TYP_GRAFU_RADY,
    TYP_GRAFU_SLOUPCE,
    TYP_GRAFU_SLOUPCE_SVISLE,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.prehled import (
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
)
from moduly.statistiky.ui.grafy import GrafPrehledu, _text_hodnoty, _usecka_protina_obdelnik
from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf
from moduly.statistiky.ui.vykresleni_grafu_exportu import (
    _rozmer_grafu,
    _sestavit_widget,
    vykreslit_graf_exportu,
)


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


def _snimek_exportu(graf: GrafExportu, prehled_klic: str = PREHLED_SOUHRN) -> tuple:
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
        prehled_klic,
        "Přehled",
        "",
        "",
        MistniVolbyExportu(),
        True,
        date(2026, 12, 19),
        (),
        (),
        (graf,),
        "",
        STAV_UPLNY_ZOBRAZENI,
        (),
    )
    return prehled, SnimekExportuStatistik(filtry, (), (prehled,))


def _obraz_sceny(widget: GrafPrehledu, sirka: int, vyska: int) -> QImage:
    obrazek = QImage(sirka, vyska, QImage.Format.Format_ARGB32)
    obrazek.fill(QColor("#ffffff"))
    painter = QPainter(obrazek)
    widget.scene().render(painter, QRectF(0, 0, sirka, vyska), QRectF(0, 0, sirka, vyska))
    painter.end()
    return obrazek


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

    def test_popisky_zaokrouhli_na_dve_desetinna_mista(self) -> None:
        self.assertEqual(_text_hodnoty(Decimal("12.3456"), False), "12,35")
        self.assertEqual(_text_hodnoty(Decimal("12.3400"), False), "12,34")
        self.assertEqual(_text_hodnoty(Decimal("12.3"), False), "12,3")
        self.assertEqual(_text_hodnoty(Decimal("12.0"), False), "12")
        self.assertEqual(_text_hodnoty(Decimal("0.105"), False), "0,11")
        graf = self._graf("Četnost")
        graf.nastavit_caru(
            (
                BodGrafu("1", Decimal("12.3456"), STAV_UPLNY_ZOBRAZENI),
                BodGrafu("2", Decimal("0.105"), STAV_UPLNY_ZOBRAZENI),
            ),
            nazev="Četnost",
            cele=False,
        )
        QApplication.processEvents()
        texty = _texty_popisku(graf)
        self.assertIn("12,35", texty)
        self.assertIn("0,11", texty)
        self.assertNotIn("12,3456", texty)
        graf.deleteLater()

    def test_nuly_spojnice_neprekryvaji_popisky_osy(self) -> None:
        graf = self._graf("Nuly")
        graf.nastavit_caru(
            (
                BodGrafu("01/2026", 0, STAV_UPLNY_ZOBRAZENI),
                BodGrafu("02/2026", 3, STAV_UPLNY_ZOBRAZENI),
                BodGrafu("03/2026", 0, STAV_UPLNY_ZOBRAZENI),
                BodGrafu("04/2026", 5, STAV_UPLNY_ZOBRAZENI),
            ),
            nazev="Počet",
            cele=True,
        )
        QApplication.processEvents()
        plot = graf.chart().plotArea()
        osy = graf._oblasti_popisku_os()
        nuly = [polozka for polozka in _polozky_popisku(graf) if polozka.text() == "0"]
        self.assertEqual(len(nuly), 2)
        for polozka in _polozky_popisku(graf):
            rect = QRectF(polozka.pos(), polozka.boundingRect().size())
            self.assertLess(rect.bottom(), plot.bottom() + 1, polozka.text())
            self.assertFalse(any(rect.intersects(osa) for osa in osy), polozka.text())
        graf.deleteLater()

    def test_export_respektuje_prepinac_hodnot(self) -> None:
        graf = self._graf("Export")
        graf.nastavit_kolac((("Muž", 4), ("Žena", 1)))
        QApplication.processEvents()
        export = graf.vytvorit_kopii()
        export.pripravit_pro_export()
        export.nastavit_kolac((("Muž", 4), ("Žena", 1)))
        export.resize(720, 420)
        export.show()
        QApplication.processEvents()
        self.assertFalse(export._hodnoty_prepinac.isVisible())
        self.assertTrue(_texty_popisku(export))
        graf._hodnoty_prepinac.setChecked(False)
        QApplication.processEvents()
        vypnuto = graf.vytvorit_kopii()
        vypnuto.pripravit_pro_export()
        vypnuto.nastavit_kolac((("Muž", 4), ("Žena", 1)))
        vypnuto.resize(720, 420)
        vypnuto.show()
        QApplication.processEvents()
        self.assertFalse(vypnuto._zobrazit_hodnoty)
        self.assertEqual(_texty_popisku(vypnuto), ())
        export.deleteLater()
        vypnuto.deleteLater()
        graf.deleteLater()

    def test_exportovane_obrazky_obsahuji_hodnoty_vsech_typu(self) -> None:
        body = (
            BodGrafuExportu("A", 4, STAV_UPLNY_ZOBRAZENI),
            BodGrafuExportu("B", 1, STAV_UPLNY_ZOBRAZENI),
            BodGrafuExportu("C", 0, STAV_UPLNY_ZOBRAZENI),
        )
        grafy = (
            GrafExportu("cara", "Čára", TYP_GRAFU_CARA, JEDNOTKA_POCET, (RadaGrafuExportu("Počet", body),)),
            GrafExportu(
                "rady",
                "Řady",
                TYP_GRAFU_RADY,
                JEDNOTKA_POCET,
                (
                    RadaGrafuExportu("A", body),
                    RadaGrafuExportu("B", body),
                ),
            ),
            GrafExportu("sloupce", "Sloupce", TYP_GRAFU_SLOUPCE, JEDNOTKA_POCET, (RadaGrafuExportu("Počet", body),)),
            GrafExportu(
                "svisle",
                "Svislé",
                TYP_GRAFU_SLOUPCE_SVISLE,
                JEDNOTKA_POCET,
                (RadaGrafuExportu("Počet", body),),
            ),
            GrafExportu("kolac", "Koláč", TYP_GRAFU_KOLAC, JEDNOTKA_POCET, (RadaGrafuExportu("Počet", body),)),
            GrafExportu(
                "pareto",
                "Pareto",
                TYP_GRAFU_PARETO,
                JEDNOTKA_POCET,
                (RadaGrafuExportu("Počet", body),),
                kumulativni=(Decimal("57.1"), Decimal("71.4"), Decimal("71.4")),
            ),
            GrafExportu(
                "kombinace",
                "Kombinace",
                TYP_GRAFU_KOMBINACE,
                JEDNOTKA_POCET,
                (
                    RadaGrafuExportu("A", body),
                    RadaGrafuExportu("B", body),
                ),
            ),
        )
        for graf in grafy:
            prehled, snimek = _snimek_exportu(
                graf,
                PREHLED_ANALYZY if graf.typ == TYP_GRAFU_KOLAC else PREHLED_SOUHRN,
            )
            sirka, vyska = _rozmer_grafu(graf)
            widget = _sestavit_widget(graf, prehled, snimek, sirka, vyska)
            try:
                self.assertFalse(widget._hodnoty_prepinac.isVisible(), graf.typ)
                self.assertTrue(widget._zobrazit_hodnoty, graf.typ)
                self.assertTrue(_texty_popisku(widget), graf.typ)
                if graf.typ == TYP_GRAFU_KOLAC:
                    self.assertTrue(any("%" in text for text in _texty_popisku(widget)))
                s_hodnotami = _obraz_sceny(widget, sirka, vyska)
                widget._zobrazit_hodnoty = False
                widget._obnovit_popisky_hodnot()
                QApplication.processEvents()
                bez_hodnot = _obraz_sceny(widget, sirka, vyska)
                self.assertNotEqual(s_hodnotami, bez_hodnot, graf.typ)
            finally:
                widget.close()
                widget.deleteLater()
            png = vykreslit_graf_exportu(graf, prehled, snimek)
            odt = vykreslit_graf_exportu(graf, prehled, snimek, pro_odt=True)
            self.assertFalse(png.isNull(), graf.typ)
            self.assertFalse(odt.isNull(), graf.typ)
            self.assertGreater(png.width(), 0, graf.typ)
            self.assertGreater(odt.width(), 0, graf.typ)

    def test_schranka_kolace_respektuje_hodnoty_bez_prepinace(self) -> None:
        graf = self._graf("Koláč schránka")
        graf.nastavit_kolac((("Muž", 4), ("Žena", 1), ("Nezjištěno", 1)))
        QApplication.processEvents()
        okno = otevrit_maximalizovany_graf(graf)
        QApplication.processEvents()
        self.assertTrue(any("%" in text for text in _texty_popisku(okno.graf)))
        s_hodnotami = okno.pixmap_grafu()
        okno.graf._hodnoty_prepinac.setChecked(False)
        QApplication.processEvents()
        bez_hodnot = okno.pixmap_grafu()
        self.assertNotEqual(s_hodnotami.toImage(), bez_hodnot.toImage())
        okno.graf._hodnoty_prepinac.setChecked(True)
        QApplication.processEvents()
        pixmap = okno.pixmap_grafu()
        self.assertTrue(okno.graf._hodnoty_prepinac.isVisible())
        okno.graf._hodnoty_prepinac.hide()
        bez_prepinace = okno.graf.grab()
        okno.graf._hodnoty_prepinac.show()
        self.assertEqual(pixmap.toImage(), bez_prepinace.toImage())
        okno.close()
        graf.deleteLater()

    def test_pareto_popisky_hodnot_se_neprekryvaji(self) -> None:
        graf = self._graf("Pareto hodnoty")
        graf.nastavit_pareto(
            (
                ("12 Stroje [současný číselník zdrojů Knihy úrazů]", 9),
                ("14 Dopravní prostředky [současný číselník zdrojů Knihy úrazů]", 6),
                ("31 Elektrická energie [současný číselník zdrojů Knihy úrazů]", 3),
            ),
            (50.0, 83.3, 100.0),
        )
        QApplication.processEvents()
        polozky = _polozky_popisku(graf)
        obdelniky = [polozka.sceneBoundingRect() for polozka in polozky]
        for index, prvni in enumerate(obdelniky):
            for druhy in obdelniky[index + 1 :]:
                self.assertFalse(
                    prvni.intersects(druhy)
                    and prvni.intersected(druhy).width() > 0.5
                    and prvni.intersected(druhy).height() > 0.5
                )
        osa_podilu = next(
            osa
            for osa in graf.chart().axes()
            if osa.orientation() == Qt.Orientation.Vertical
            and osa.alignment() == Qt.AlignmentFlag.AlignRight
        )
        self.assertEqual(osa_podilu.min(), 0)
        self.assertEqual(osa_podilu.max(), 100)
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
