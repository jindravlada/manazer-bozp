"""Čitelné kategorie společných statistických grafů.

Pracuje jen v dočasném prostředí Qt. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import os
import unittest
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCharts import QBarCategoryAxis
from PySide6.QtWidgets import QApplication

from core.version import APP_VERSION
from moduly.statistiky.jadro.export_model import (
    PREHLED_STRUKTURA,
    BodGrafuExportu,
    FiltryExportu,
    GrafExportu,
    JEDNOTKA_POCET,
    MetodikaExportu,
    MistniVolbyExportu,
    PrehledExportu,
    RadaGrafuExportu,
    SnimekExportuStatistik,
    TYP_GRAFU_PARETO,
    TYP_GRAFU_SLOUPCE,
    TYP_GRAFU_SLOUPCE_SVISLE,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.prehled import STAV_UPLNY_ZOBRAZENI
from moduly.statistiky.sluzby.analyzy_urazovosti import kratke_popisky_pareto
from moduly.statistiky.ui.grafy import GrafPrehledu
from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf
from moduly.statistiky.ui.vykresleni_grafu_exportu import (
    _sestavit_widget,
    vykreslit_graf_exportu,
)

_DLOUHY = (
    "Specialisté v oblasti výchovy a vzdělávání kromě učitelů a lektoři dalšího vzdělávání"
)


def _nazev(index: int) -> str:
    return f"{index:03d} {_DLOUHY} {index}"


def _skupiny(pocet: int) -> tuple[tuple[str, int], ...]:
    return tuple((_nazev(index), (index % 7) + 1) for index in range(pocet))


def _texty_kategorii(graf: GrafPrehledu) -> tuple[str, ...]:
    return tuple(polozka.toPlainText().replace("\n", " ") for polozka in graf._popisky_kategorii)


def _snimek(graf: GrafExportu) -> tuple[PrehledExportu, SnimekExportuStatistik]:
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
        PREHLED_STRUKTURA,
        "Struktura",
        "profese",
        "Profese",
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


class StatistikyGrafKategorieTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _graf(self) -> GrafPrehledu:
        graf = GrafPrehledu("Profese")
        graf.setMaximumHeight(480)
        graf.resize(900, 480)
        graf.show()
        QApplication.processEvents()
        return graf

    def _overit_kategorie(self, graf: GrafPrehledu, pocet: int) -> None:
        texty = _texty_kategorii(graf)
        self.assertEqual(len(texty), pocet)
        if graf._rezim == "pareto":
            self.assertEqual(len(graf._pareto), pocet)
        elif graf._rezim == "skupiny_rad":
            self.assertEqual(len(graf._skupiny_rad), pocet)
        else:
            self.assertEqual(len(graf._skupiny), pocet)
        ocekavane = (
            set(kratke_popisky_pareto(tuple(_nazev(index) for index in range(pocet))))
            if graf._rezim == "pareto"
            else {_nazev(index) for index in range(pocet)}
        )
        self.assertEqual(set(texty), ocekavane)
        for text in texty:
            self.assertNotIn("...", text)
            self.assertNotIn("…", text)
        for osa in graf.chart().axes():
            if isinstance(osa, QBarCategoryAxis):
                self.assertFalse(osa.labelsVisible())
                self.assertEqual(len(osa.categories()), pocet)

    def test_verze_zustava(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")

    def test_vodorovne_kategorie_zustanou_citelne(self) -> None:
        for pocet in (10, 40, 100):
            graf = self._graf()
            graf.nastavit_sloupce(_skupiny(pocet), uplne=True, nazev_rady="Počet")
            QApplication.processEvents()
            self._overit_kategorie(graf, pocet)
            self.assertLessEqual(graf.height(), 480)
            self.assertGreaterEqual(graf._pohled.minimumHeight(), 78 + 26 * pocet)
            if pocet >= 40:
                self.assertGreater(graf._pohled.height(), graf.height())
                self.assertGreater(graf._scroll.verticalScrollBar().maximum(), 0)
            snimek = graf.pixmap_bez_ovladani()
            self.assertGreaterEqual(snimek.height(), graf._pohled.height())
            self.assertGreater(snimek.width(), 400)
            graf._hodnoty_prepinac.setChecked(False)
            QApplication.processEvents()
            self.assertEqual(graf._popisky_hodnot, [])
            graf._hodnoty_prepinac.setChecked(True)
            QApplication.processEvents()
            self.assertTrue(graf._popisky_hodnot)
            graf.deleteLater()
            QApplication.processEvents()

    def test_malo_kategorii_nema_zbytecnou_vysku_obsahu(self) -> None:
        graf = self._graf()
        graf.nastavit_sloupce(_skupiny(2), uplne=True)
        QApplication.processEvents()
        self._overit_kategorie(graf, 2)
        self.assertLess(graf._pohled.minimumHeight(), 240)
        graf.deleteLater()

    def test_svisle_a_pareto_ukazou_cele_nazvy(self) -> None:
        skupiny = _skupiny(10)
        graf = self._graf()
        graf.nastavit_svisle_sloupce(skupiny, uplne=True)
        QApplication.processEvents()
        self._overit_kategorie(graf, 10)
        graf.nastavit_pareto(skupiny, tuple(float(index + 1) * 10 for index in range(10)))
        QApplication.processEvents()
        self._overit_kategorie(graf, 10)
        self.assertTrue(all(polozka.rotation() == 0 for polozka in graf._pohled._popisky_kategorii))
        graf.deleteLater()

    def test_pareto_pouzije_kody_a_pomocne_identifikatory(self) -> None:
        skupiny = (
            ("12 Stroje [současný číselník zdrojů Knihy úrazů]", 8),
            ("14 Dopravní prostředky [současný číselník zdrojů Knihy úrazů]", 5),
            ("Specialisté v oblasti výchovy a vzdělávání kromě učitelů", 3),
            ("Nezjištěno", 1),
        )
        self.assertEqual(
            kratke_popisky_pareto(tuple(nazev for nazev, _pocet in skupiny)),
            ("12", "14", "P3", "Nezjištěno"),
        )
        graf = self._graf()
        graf.nastavit_pareto(skupiny, (47.1, 76.5, 94.1, 100.0))
        QApplication.processEvents()
        texty = _texty_kategorii(graf)
        self.assertEqual(texty, ("12", "14", "P3", "Nezjištěno"))
        self.assertTrue(all("číselník" not in text for text in texty))
        self.assertTrue(all(len(text) <= 12 for text in texty))
        graf.deleteLater()

    def test_maximalizace_a_schranka_neorezou_kategorie(self) -> None:
        graf = self._graf()
        graf.nastavit_sloupce(_skupiny(40), uplne=True, nazev_rady="Počet")
        QApplication.processEvents()
        okno = otevrit_maximalizovany_graf(graf)
        QApplication.processEvents()
        self._overit_kategorie(okno.graf, 40)
        self.assertTrue(okno.graf._hodnoty_prepinac.isVisible())
        snimek = okno.pixmap_grafu()
        self.assertGreaterEqual(snimek.height(), okno.graf._pohled.minimumHeight())
        self.assertGreaterEqual(snimek.height(), 78 + 26 * 40)
        okno.close()
        graf.deleteLater()

    def test_export_png_a_odt_zachova_vsechny_kategorie(self) -> None:
        for pocet in (10, 40, 100):
            body = tuple(
                BodGrafuExportu(_nazev(index), (index % 7) + 1, STAV_UPLNY_ZOBRAZENI)
                for index in range(pocet)
            )
            graf = GrafExportu(
                "profese",
                "Profese",
                TYP_GRAFU_SLOUPCE,
                JEDNOTKA_POCET,
                (RadaGrafuExportu("Počet", body),),
            )
            prehled, snimek = _snimek(graf)
            widget = _sestavit_widget(graf, prehled, snimek, 1600, 1100)
            try:
                self._overit_kategorie(widget, pocet)
                self.assertFalse(widget._hodnoty_prepinac.isVisible())
                self.assertGreaterEqual(widget._pohled.height(), widget._pohled.minimumHeight())
                self.assertGreaterEqual(widget.width(), widget._pohled.width())
            finally:
                widget.close()
                widget.deleteLater()
            png = vykreslit_graf_exportu(graf, prehled, snimek)
            odt = vykreslit_graf_exportu(graf, prehled, snimek, pro_odt=True)
            self.assertFalse(png.isNull())
            self.assertFalse(odt.isNull())
            self.assertGreaterEqual(png.height(), 2 * (78 + 26 * pocet))
            self.assertGreater(odt.height(), png.height() // 2)

        body = tuple(
            BodGrafuExportu(_nazev(index), index + 1, STAV_UPLNY_ZOBRAZENI)
            for index in range(10)
        )
        for typ in (TYP_GRAFU_SLOUPCE_SVISLE, TYP_GRAFU_PARETO):
            graf = GrafExportu(
                "osa",
                "Osa",
                typ,
                JEDNOTKA_POCET,
                (RadaGrafuExportu("Počet", body),),
                kumulativni=tuple(float(index + 1) * 10 for index in range(10))
                if typ == TYP_GRAFU_PARETO
                else (),
            )
            prehled, snimek = _snimek(graf)
            widget = _sestavit_widget(graf, prehled, snimek, 1600, 1100)
            try:
                self._overit_kategorie(widget, 10)
            finally:
                widget.close()
                widget.deleteLater()
            obrazek = vykreslit_graf_exportu(graf, prehled, snimek)
            self.assertFalse(obrazek.isNull())
