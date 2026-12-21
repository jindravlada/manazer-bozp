"""Rozložení maximalizovaného okna statistických grafů.

Pracuje jen v dočasném prostředí Qt. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import os
import unittest
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QSizePolicy

from core.version import APP_VERSION
from moduly.statistiky.sluzby.prehled import STAV_UPLNY_ZOBRAZENI, BodGrafu
from moduly.statistiky.ui.grafy import GrafPrehledu
from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

_DLOUHY = (
    "Specialisté v oblasti výchovy a vzdělávání kromě učitelů a lektoři dalšího vzdělávání"
)


def _nazev(index: int) -> str:
    return f"{index:03d} {_DLOUHY} {index}"


def _skupiny(pocet: int) -> tuple[tuple[str, int], ...]:
    return tuple((_nazev(index), (index % 7) + 1) for index in range(pocet))


def _body(pocet: int) -> tuple[BodGrafu, ...]:
    return tuple(
        BodGrafu(f"{index + 1:02d}", Decimal(index + 1), STAV_UPLNY_ZOBRAZENI)
        for index in range(pocet)
    )


class StatistikyGrafMaximalizaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _hlavni_graf(self) -> GrafPrehledu:
        graf = GrafPrehledu("Graf")
        graf.setMaximumHeight(480)
        graf.resize(900, 480)
        graf.show()
        QApplication.processEvents()
        return graf

    def _okno(self, graf: GrafPrehledu):
        okno = otevrit_maximalizovany_graf(graf)
        QApplication.processEvents()
        okno.showMaximized()
        QApplication.processEvents()
        return okno

    def _overit_rozlozeni(self, okno) -> None:
        self.assertLessEqual(okno.kontext.height(), okno.kontext.heightForWidth(okno.kontext.width()) + 4)
        self.assertLessEqual(okno.kontext.height(), 48)
        self.assertEqual(
            okno.graf.y(),
            okno.kontext.y() + okno.kontext.height() + okno.layout().spacing(),
        )
        self.assertGreater(okno.graf.height(), okno.kontext.height() * 4)
        self.assertEqual(
            okno.ulozit_btn.y(),
            okno.graf.y() + okno.graf.height() + okno.layout().spacing(),
        )
        for tlacitko in (okno.ulozit_btn, okno.kopirovat_btn, okno.zavrit_btn):
            self.assertTrue(tlacitko.isVisible())
            self.assertGreaterEqual(tlacitko.y(), 0)
            self.assertLessEqual(tlacitko.y() + tlacitko.height(), okno.height())
        self.assertLessEqual(okno.height(), QApplication.primaryScreen().availableGeometry().height())
        self.assertLessEqual(okno.minimumHeight(), okno.height())
        self.assertEqual(okno.graf.sizePolicy().verticalPolicy(), QSizePolicy.Policy.Expanding)

    def test_verze_zustava(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")

    def test_hlavni_okno_grafu_zustane_beze_zmeny(self) -> None:
        graf = self._hlavni_graf()
        graf.nastavit_sloupce(_skupiny(40), uplne=True, nazev_rady="Počet")
        QApplication.processEvents()
        self.assertEqual(graf.sizePolicy().verticalPolicy(), QSizePolicy.Policy.Maximum)
        self.assertLessEqual(graf.height(), 480)
        self.assertGreater(graf._pohled.height(), graf.height())
        self.assertGreater(graf._scroll.verticalScrollBar().maximum(), 0)
        graf.deleteLater()

    def test_spojnicovy_graf_vyplni_maximalizovane_okno(self) -> None:
        graf = self._hlavni_graf()
        graf.nastavit_caru(_body(12), nazev="Počet", cele=True)
        QApplication.processEvents()
        okno = self._okno(graf)
        self._overit_rozlozeni(okno)
        self.assertGreaterEqual(okno.graf._pohled.height(), okno.graf._scroll.viewport().height())
        snimek = okno.pixmap_grafu()
        self.assertGreaterEqual(snimek.height(), okno.graf._pohled.height())
        okno.close()
        graf.deleteLater()

    def test_vodorovne_kategorie_posouvaji_obsah_uvnitr_okna(self) -> None:
        for pocet in (3, 10, 40, 100):
            graf = self._hlavni_graf()
            graf.nastavit_sloupce(_skupiny(pocet), uplne=True, nazev_rady="Počet")
            QApplication.processEvents()
            okno = self._okno(graf)
            self._overit_rozlozeni(okno)
            self.assertEqual(len(okno.graf._popisky_kategorii), pocet)
            self.assertGreaterEqual(okno.graf._pohled.minimumHeight(), 78 + 26 * pocet)
            if okno.graf._pohled.minimumHeight() > okno.graf._scroll.viewport().height():
                self.assertGreater(okno.graf._pohled.height(), okno.graf.height())
                self.assertGreater(okno.graf._scroll.verticalScrollBar().maximum(), 0)
            else:
                self.assertGreaterEqual(
                    okno.graf._pohled.height(),
                    okno.graf._scroll.viewport().height(),
                )
            snimek = okno.pixmap_grafu()
            self.assertGreaterEqual(snimek.height(), okno.graf._pohled.height())
            self.assertGreaterEqual(snimek.height(), okno.graf._pohled.minimumHeight())
            okno.close()
            graf.deleteLater()
            QApplication.processEvents()

    def test_svisle_sloupce_a_kolac_zustanou_v_okne(self) -> None:
        for pocet in (3, 10, 40, 100):
            graf = self._hlavni_graf()
            graf.nastavit_svisle_sloupce(_skupiny(pocet), uplne=True, nazev_rady="Počet")
            QApplication.processEvents()
            okno = self._okno(graf)
            self._overit_rozlozeni(okno)
            self.assertEqual(len(okno.graf._popisky_kategorii), pocet)
            if okno.graf._pohled.minimumWidth() > okno.graf._scroll.viewport().width():
                self.assertGreater(okno.graf._scroll.horizontalScrollBar().maximum(), 0)
            snimek = okno.pixmap_grafu()
            self.assertGreaterEqual(snimek.width(), okno.graf._pohled.width())
            okno.close()
            graf.deleteLater()

            graf = self._hlavni_graf()
            graf.nastavit_kolac(tuple((f"K{index}", index + 1) for index in range(pocet)))
            QApplication.processEvents()
            okno = self._okno(graf)
            self._overit_rozlozeni(okno)
            snimek = okno.pixmap_grafu()
            self.assertGreaterEqual(snimek.height(), okno.graf._pohled.height())
            self.assertGreaterEqual(snimek.width(), okno.graf._pohled.width())
            okno.close()
            graf.deleteLater()
            QApplication.processEvents()
