"""Struktura zaměstnanců.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Nemění evidenci zaměstnanců, Knihu úrazů ani měsíční statistické vstupy.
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

from PySide6.QtCharts import QPieSeries
from PySide6.QtWidgets import QAbstractItemView, QApplication

from moduly.nastaveni.constants.workplace_hierarchy_constants import (
    WORKPLACE_ITEM_TYPE_OPERATION,
    WORKPLACE_ITEM_TYPE_WORKPLACE,
)
from moduly.statistiky.jadro.struktura_zamestnancu import (
    NEZJISTENO,
    KategorieStruktury,
    ZamestnanecProStrukturu,
    spocitat_strukturu_zamestnancu,
)
from moduly.statistiky.ui.statistiky_page import ZALOZKY

CZ_ISCO = "7223 – Seřizovači a obsluha obráběcích strojů (kromě dřevoobráběcích)"
CZ_ISCO_JINY = "3115 – Strojírenští technici"


class StatistikyStrukturaZamestnancu128BTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-struktura-128b-"))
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
        import moduly.nastaveni.sluzby.settings_service as settings_module
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.sluzby.struktura_zamestnancu as sluzba
        import moduly.statistiky.ui.grafy as grafy_module
        import moduly.statistiky.ui.statistiky_page as page_module
        import moduly.statistiky.ui.struktura_zamestnancu as ui_module

        importlib.reload(settings_module)
        importlib.reload(zazemi)
        importlib.reload(sluzba)
        importlib.reload(grafy_module)
        importlib.reload(ui_module)
        importlib.reload(page_module)
        self.settings = settings_module.settings_service
        self.zazemi = zazemi
        self.sluzba = sluzba
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_jadro_pocita_vek_delku_a_nezjisteno(self) -> None:
        vysledek = spocitat_strukturu_zamestnancu(
            (
                ZamestnanecProStrukturu(
                    "Muž",
                    date(1990, 12, 19),
                    date(2020, 12, 19),
                    "7223",
                    "Seřizovači a obsluha obráběcích strojů (kromě dřevoobráběcích)",
                    "Hala A",
                ),
                ZamestnanecProStrukturu(
                    "Žena",
                    date(1990, 12, 20),
                    date(2026, 12, 20),
                    None,
                    None,
                    None,
                ),
                ZamestnanecProStrukturu(None, None, None, None, None, None),
            ),
            rozhodny_den=self.dnes,
            vekove_kategorie=(
                KategorieStruktury("do 35 let", 0, 35),
                KategorieStruktury("36 let a více", 36, None),
            ),
            kategorie_delky=(
                KategorieStruktury("méně než 12 měsíců", 0, 12),
                KategorieStruktury("12 měsíců a více", 12, None),
            ),
        )
        self.assertEqual(vysledek.celkem, 3)
        self.assertEqual(vysledek.muzi, 1)
        self.assertEqual(vysledek.zeny, 1)
        self.assertEqual(vysledek.prumerny_vek.zapocteno, 2)
        self.assertEqual(vysledek.prumerny_vek.hodnota, 35.5)
        self.assertEqual(vysledek.prumerna_delka.zapocteno, 1)
        self.assertEqual(vysledek.prumerna_delka.hodnota, 72)
        skupiny_veku = {item.nazev: item.pocet for item in vysledek.vek}
        self.assertEqual(skupiny_veku["do 35 let"], 1)
        self.assertEqual(skupiny_veku["36 let a více"], 1)
        self.assertEqual(skupiny_veku[NEZJISTENO], 1)
        skupiny_delky = {item.nazev: item.pocet for item in vysledek.delka}
        self.assertEqual(skupiny_delky["12 měsíců a více"], 1)
        self.assertEqual(skupiny_delky[NEZJISTENO], 2)
        profese = {item.nazev: item.pocet for item in vysledek.profese}
        self.assertEqual(profese[CZ_ISCO], 1)
        self.assertEqual(profese[NEZJISTENO], 2)
        self.assertIn(NEZJISTENO, {item.nazev for item in vysledek.organizace})

    def test_sluzba_cte_jen_aktivni_a_skutecne_zarazeni(self) -> None:
        provoz = self.settings.save_workplace(
            name="Provoz Sever",
            item_type=WORKPLACE_ITEM_TYPE_OPERATION,
        )
        hala = self.settings.save_workplace(
            name="Hala A",
            item_type=WORKPLACE_ITEM_TYPE_WORKPLACE,
            parent_id=provoz.id,
        )
        self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            pohlavi="Muž",
            birth_date=date(1986, 12, 19),
            employment_start_date=date(2016, 12, 19),
            cz_isco=CZ_ISCO,
            workplace_id=hala.id,
            active=True,
        )
        self.settings.save_worker(
            first_name="Eva",
            last_name="Nováková",
            pohlavi="Žena",
            birth_date=date(1996, 6, 1),
            employment_start_date=date(2026, 1, 19),
            cz_isco=CZ_ISCO_JINY,
            workplace_id=provoz.id,
            active=True,
        )
        self.settings.save_worker(
            first_name="Petr",
            last_name="Neaktivní",
            pohlavi="Muž",
            birth_date=date(1970, 1, 1),
            active=False,
        )
        pred = self.settings.get_workers(include_inactive=True)
        vysledek = self.sluzba.sestavit_strukturu_zamestnancu(self.dnes)
        po = self.settings.get_workers(include_inactive=True)
        self.assertEqual(len(pred), len(po))
        self.assertEqual(vysledek.celkem, 2)
        self.assertEqual(vysledek.muzi, 1)
        self.assertEqual(vysledek.zeny, 1)
        organizace = {item.nazev: item.pocet for item in vysledek.organizace}
        self.assertEqual(organizace["Hala A"], 1)
        self.assertEqual(organizace["Provoz Sever"], 1)
        self.assertNotIn("Provoz Sever / Hala A", organizace)
        self.assertEqual(self.zazemi.nacti_mesicni_vstupy(), ())

    def test_zalozka_je_jen_ke_cteni_a_zneaktivni_filtry(self) -> None:
        self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            pohlavi="Muž",
            birth_date=date(1986, 12, 19),
            employment_start_date=date(2016, 12, 19),
            cz_isco=CZ_ISCO,
        )
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        page.show()
        self._app.processEvents()
        page.tabs.setCurrentIndex(ZALOZKY.index("Struktura zaměstnanců"))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        self.assertFalse(page.ovladani.isEnabled())
        self.assertFalse(page.prepocitat_btn.isEnabled())
        panel = page.struktura
        self.assertIn("19.12.2026", panel.stav.text())
        self.assertEqual(panel.karty[0].hodnota.text(), "1")
        self.assertEqual(panel.karty[1].hodnota.text(), "1")
        self.assertEqual(panel.zobrazeni.count(), 7)
        self.assertEqual(
            panel.tabulka.editTriggers(),
            QAbstractItemView.EditTrigger.NoEditTriggers,
        )
        panel.zobrazeni.setCurrentIndex(0)
        self._app.processEvents()
        self.assertEqual(panel.graf._rezim, "kolac")
        panel.zobrazeni.setCurrentIndex(5)
        self._app.processEvents()
        self.assertEqual(panel.graf._rezim, "sloupce")
        self.assertFalse(panel.graf._sloupce_cele)
        page.deleteLater()

    def test_uzivatelske_kategorie_se_pouziji(self) -> None:
        self.zazemi.ulozit_vekove_kategorie(
            [self.zazemi.KategorieRozsahu("mladší", 0, 39), self.zazemi.KategorieRozsahu("starší", 40, None)]
        )
        self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            birth_date=date(1980, 1, 1),
        )
        vysledek = self.sluzba.sestavit_strukturu_zamestnancu(self.dnes)
        self.assertEqual(vysledek.vek[0].nazev, "starší")
        self.assertEqual(vysledek.vek[0].pocet, 1)

    def test_karty_pohlavi_a_delka_v_letech(self) -> None:
        self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            pohlavi="Muž",
            birth_date=date(1986, 12, 19),
            employment_start_date=date(2016, 12, 19),
        )
        self.settings.save_worker(
            first_name="Eva",
            last_name="Nováková",
            birth_date=date(1996, 6, 1),
            employment_start_date=date(2026, 6, 19),
        )
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        page.show()
        self._app.processEvents()
        page.tabs.setCurrentIndex(ZALOZKY.index("Struktura zaměstnanců"))
        self._app.processEvents()
        panel = page.struktura
        self.assertEqual(panel.karty[1].hodnota.text(), "1")
        self.assertEqual(panel.karty[2].hodnota.text(), "0")
        self.assertEqual(panel.karty[1].property("stav"), "neuplny")
        self.assertEqual(panel.karty[2].property("stav"), "neuplny")
        self.assertIn("Zahrnuto 1 z 2 zaměstnanců", panel.karty[1].stav.text())
        self.assertIn("úplnost 50,0 %", panel.karty[1].stav.text())
        self.assertIn("úplnost 50,0 %", panel.karty[2].stav.text())
        self.assertEqual(
            panel.karty[4].hodnota.text(),
            f"{(63 / 12):.1f} let".replace(".", ","),
        )
        page.deleteLater()

    def test_kolac_legenda_nezjisteno_a_tooltip_cz_isco(self) -> None:
        self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            pohlavi="Muž",
            cz_isco=CZ_ISCO,
        )
        self.settings.save_worker(
            first_name="Eva",
            last_name="Nováková",
            pohlavi="Žena",
            cz_isco=CZ_ISCO_JINY,
        )
        self.settings.save_worker(first_name="Petr", last_name="BezÚdajů")
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        page.resize(1200, 800)
        page.show()
        self._app.processEvents()
        page.tabs.setCurrentIndex(ZALOZKY.index("Struktura zaměstnanců"))
        self._app.processEvents()
        panel = page.struktura
        self.assertLessEqual(
            panel.zobrazeni.width(),
            panel.zobrazeni.sizeHint().width() + 12,
        )
        panel.zobrazeni.setCurrentIndex(0)
        self._app.processEvents()
        rada = next(
            item for item in panel.graf.chart().series() if isinstance(item, QPieSeries)
        )
        legendy = [marker.label() for marker in panel.graf.chart().legend().markers(rada)]
        self.assertEqual(legendy, ["Muž", "Žena", "Nezjištěno"])
        self.assertTrue(all("%" not in text for text in legendy))
        self.assertEqual(rada.slices()[2].color().name(), "#9ca3af")
        kopie = panel.graf.vytvorit_kopii()
        rada_kopie = next(
            item for item in kopie.chart().series() if isinstance(item, QPieSeries)
        )
        self.assertEqual(
            [marker.label() for marker in kopie.chart().legend().markers(rada_kopie)],
            ["Muž", "Žena", "Nezjištěno"],
        )
        self.assertEqual(rada_kopie.slices()[2].color().name(), "#9ca3af")
        panel.zobrazeni.setCurrentIndex(3)
        self._app.processEvents()
        self.assertIn("#9ca3af", panel.graf._barvy_sloupcu)
        self.assertEqual(
            panel.graf._barvy_sloupcu[panel.graf._skupiny.index(("Nezjištěno", 1))],
            "#9ca3af",
        )
        nazvy = [panel.tabulka.item(radek, 0).text() for radek in range(panel.tabulka.rowCount())]
        self.assertIn(CZ_ISCO, nazvy)
        radek = nazvy.index(CZ_ISCO)
        self.assertEqual(panel.tabulka.item(radek, 0).toolTip(), CZ_ISCO)
        kopie_sloupcu = panel.graf.vytvorit_kopii()
        self.assertEqual(
            kopie_sloupcu._barvy_sloupcu[kopie_sloupcu._skupiny.index(("Nezjištěno", 1))],
            "#9ca3af",
        )
        kopie.deleteLater()
        kopie_sloupcu.deleteLater()
        page.deleteLater()

    def test_barvy_pohlavi_v_grafech_legende_a_kopii(self) -> None:
        self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            pohlavi="Muž",
            birth_date=date(1986, 12, 19),
        )
        self.settings.save_worker(
            first_name="Eva",
            last_name="Nováková",
            pohlavi="Žena",
            birth_date=date(1996, 6, 1),
        )
        self.settings.save_worker(
            first_name="Petr",
            last_name="BezÚdajů",
            birth_date=date(1990, 1, 1),
        )
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        page.show()
        self._app.processEvents()
        page.tabs.setCurrentIndex(ZALOZKY.index("Struktura zaměstnanců"))
        self._app.processEvents()
        panel = page.struktura
        styl_muzu = panel.karty[1].styleSheet()
        styl_zen = panel.karty[2].styleSheet()
        self.assertNotIn("#db2777", styl_muzu.casefold())
        self.assertNotIn("#db2777", styl_zen.casefold())

        panel.zobrazeni.setCurrentIndex(0)
        self._app.processEvents()
        rada = next(
            item for item in panel.graf.chart().series() if isinstance(item, QPieSeries)
        )
        self.assertEqual(
            [vysec.color().name() for vysec in rada.slices()],
            ["#1d4ed8", "#db2777", "#9ca3af"],
        )
        markery = panel.graf.chart().legend().markers(rada)
        self.assertEqual(
            [marker.brush().color().name() for marker in markery],
            ["#1d4ed8", "#db2777", "#9ca3af"],
        )
        kopie = panel.graf.vytvorit_kopii()
        rada_kopie = next(
            item for item in kopie.chart().series() if isinstance(item, QPieSeries)
        )
        self.assertEqual(
            [vysec.color().name() for vysec in rada_kopie.slices()],
            ["#1d4ed8", "#db2777", "#9ca3af"],
        )
        self.assertEqual(
            [marker.brush().color().name() for marker in kopie.chart().legend().markers(rada_kopie)],
            ["#1d4ed8", "#db2777", "#9ca3af"],
        )

        panel.zobrazeni.setCurrentIndex(5)
        self._app.processEvents()
        self.assertEqual(panel.graf._rezim, "sloupce")
        podle_nazvu = {
            nazev: barva
            for (nazev, _hodnota), barva in zip(panel.graf._skupiny, panel.graf._barvy_sloupcu)
        }
        self.assertEqual(podle_nazvu["Muž"], "#1d4ed8")
        self.assertEqual(podle_nazvu["Žena"], "#DB2777")
        self.assertEqual(podle_nazvu["Nezjištěno"], "#9ca3af")
        kopie_veku = panel.graf.vytvorit_kopii()
        podle_nazvu_kopie = {
            nazev: barva
            for (nazev, _hodnota), barva in zip(
                kopie_veku._skupiny,
                kopie_veku._barvy_sloupcu,
            )
        }
        self.assertEqual(podle_nazvu_kopie["Muž"], "#1d4ed8")
        self.assertEqual(podle_nazvu_kopie["Žena"], "#DB2777")
        self.assertEqual(podle_nazvu_kopie["Nezjištěno"], "#9ca3af")

        panel.zobrazeni.setCurrentIndex(1)
        self._app.processEvents()
        self.assertNotIn("#DB2777", panel.graf._barvy_sloupcu)
        self.assertNotIn("#db2777", panel.graf._barvy_sloupcu)
        kopie.deleteLater()
        kopie_veku.deleteLater()
        page.deleteLater()
