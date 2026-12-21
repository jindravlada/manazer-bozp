"""Prezentace diagnostických informací ve Statistikách.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Výpočty, metodiku ani import nemění.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication

from core.version import APP_VERSION
from moduly.statistiky.jadro.kvalita_dat import (
    NalezKvality,
    sloucene_mesicni_nalezy,
    strucny_duvod,
    text_intervalu_mesicu,
)
from moduly.statistiky.jadro.relativni import DUVOD_CHYBEJICI_HODINY
from moduly.statistiky.sluzby.prehled import _seznam_mesicu
from moduly.statistiky.ui.statistiky_page import ZALOZKY


class StatistikyDiagnostikaKaretTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_verze_zustava_4_4_0(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")

    def test_souvisle_mesice_se_slouci_do_intervalu(self) -> None:
        mesice = []
        rok, mesic = 2011, 1
        while (rok, mesic) <= (2026, 11):
            mesice.append((rok, mesic))
            if mesic == 12:
                rok += 1
                mesic = 1
            else:
                mesic += 1
        self.assertEqual(text_intervalu_mesicu(mesice), "01/2011–11/2026")
        self.assertEqual(_seznam_mesicu(mesice), "01/2011–11/2026")
        self.assertEqual(
            text_intervalu_mesicu([(2011, 1), (2011, 2), (2011, 4), (2012, 1)]),
            "01/2011–02/2011, 04/2011, 01/2012",
        )
        self.assertEqual(text_intervalu_mesicu([(2026, 6)]), "06/2026")

    def test_strucny_duvod_zustane_kratky(self) -> None:
        self.assertEqual(strucny_duvod(DUVOD_CHYBEJICI_HODINY), "Chybí odpracované hodiny")
        self.assertEqual(
            strucny_duvod("Chybí odpracované hodiny za 01/2011–12/2025."),
            "Chybí odpracované hodiny",
        )
        self.assertEqual(
            strucny_duvod("Zobrazené číslo je známé minimum."),
            "Známé minimum",
        )

    def test_mesicni_nalezy_se_pro_zobrazeni_slouci(self) -> None:
        nalezy = (
            NalezKvality("01/2011", "Neúplný", (DUVOD_CHYBEJICI_HODINY,)),
            NalezKvality("02/2011", "Neúplný", (DUVOD_CHYBEJICI_HODINY,)),
            NalezKvality("04/2011", "Neúplný", (DUVOD_CHYBEJICI_HODINY,)),
        )
        slouceny = sloucene_mesicni_nalezy(nalezy)
        self.assertEqual(
            [nalez.identifikace for nalez in slouceny],
            ["01/2011–02/2011", "04/2011"],
        )
        self.assertEqual(slouceny[0].duvody, (DUVOD_CHYBEJICI_HODINY,))


class StatistikyDiagnostikaKaretUiTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-diagnostika-karet-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.session = session_module
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.statistiky.ui.statistiky_page as page_module

        self.page_module = importlib.reload(page_module)
        self.dnes = date(2026, 6, 20)

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _page(self):
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(QDate(2011, 1, 1))
        page.do.setDate(QDate(2026, 5, 31))
        page.rozhodny.setDate(QDate(2026, 6, 20))
        page.refresh()
        page.resize(1200, 900)
        page.show()
        self._app.processEvents()
        return page

    def test_karta_ukaze_strucny_duvod_a_podrobnosti_v_tooltipu(self) -> None:
        page = self._page()
        karta = next(
            polozka
            for polozka in page._dalsi
            if polozka.nazev.text() == "LTIFR"
        )
        self.assertIn("Nedostupný", karta.stav.text())
        self.assertIn("Chybí odpracované hodiny", karta.stav.text())
        self.assertNotIn("01/2011", karta.stav.text())
        self.assertTrue(karta.toolTip())
        self.assertNotEqual(karta.stav.text(), karta.toolTip())
        page.deleteLater()

    def test_souhrn_neopakuje_duvody_karet(self) -> None:
        page = self._page()
        banner = page.stav_prehledu.text()
        self.assertIn("nejsou úplné", banner)
        self.assertNotIn("Chybí odpracované hodiny", banner)
        self.assertNotIn("Známé minimum", banner)
        self.assertTrue(page.stav_prehledu.toolTip())
        page.deleteLater()

    def test_karty_v_rade_maji_stejnou_vysku(self) -> None:
        page = self._page()
        page._rozmistnit()
        self._app.processEvents()
        prvni_rada = page._karty[:3]
        vysky = {karta.height() for karta in prvni_rada}
        self.assertEqual(len(vysky), 1)
        self.assertGreater(prvni_rada[0].height(), 0)
        dalsi = page._dalsi[:3]
        self.assertEqual(len({karta.height() for karta in dalsi}), 1)
        page.deleteLater()

    def test_kvalita_vstupu_slouci_souvisle_chybejici_mesice(self) -> None:
        page = self._page()
        page.tabs.setCurrentIndex(ZALOZKY.index("Kvalita dat"))
        self._app.processEvents()
        panel = page.kvalita
        panel.oblast.setCurrentIndex(panel.oblast.findData("vstupy"))
        self._app.processEvents()
        self.assertGreater(int(panel.karty[0].hodnota.text()), 1)
        self.assertEqual(panel.tabulka.rowCount(), 1)
        self.assertEqual(panel.tabulka.item(0, 0).text(), "01/2011–05/2026")
        self.assertIn("Chybí", panel.tabulka.item(0, 2).text())
        self.assertTrue(panel.tabulka.item(0, 2).toolTip())
        page.deleteLater()

    def test_struktura_a_nemoci_ukazou_strucny_duvod(self) -> None:
        page = self._page()
        page.tabs.setCurrentIndex(ZALOZKY.index("Struktura zaměstnanců"))
        self._app.processEvents()
        karta = page.struktura.karty[0]
        self.assertNotIn("Pouze aktivní záznamy centrální evidence.", karta.stav.text())
        if karta.toolTip():
            self.assertIn("aktivní", karta.toolTip())
        page.tabs.setCurrentIndex(ZALOZKY.index("Nemoci související s prací"))
        self._app.processEvents()
        self.assertNotIn(
            panel_informace := page.nemoci.prehled.stav.text(),
            page.nemoci.prehled.karty[0].toolTip(),
        )
        self.assertTrue(panel_informace)
        page.deleteLater()
