"""Záložky modulu Statistiky a měsíční statistické vstupy.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.kvalita_dat import OBLAST_ZAMESTNANCI
from moduly.statistiky.ui.nastaveni_statistik import ZALOZKY_NASTAVENI
from moduly.statistiky.ui.statistiky_page import ZALOZKY


_CONFIRM = "moduly.statistiky.ui.statisticke_vstupy.confirm_unsaved_editor_close"
_WARNING = "moduly.statistiky.ui.statisticke_vstupy.QMessageBox.warning"
_INFO = "moduly.statistiky.ui.statisticke_vstupy.QMessageBox.information"


class StatistikyUi122Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-ui-122-"))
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
        import moduly.kniha_urazu.sluzby.accident_service as accident_module
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.ui.nastaveni_statistik as nastaveni_module
        import moduly.statistiky.ui.pripravena_zalozka as pripravena_module
        import moduly.statistiky.ui.souhrnny_prehled as souhrn_module
        import moduly.statistiky.ui.statisticke_vstupy as vstupy_module
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(pripravena_module)
        importlib.reload(souhrn_module)
        importlib.reload(vstupy_module)
        import moduly.statistiky.ui.metodicke_profily as profily_ui
        import moduly.statistiky.ui.rocni_cile as cile_ui
        import moduly.statistiky.ui.statisticke_kategorie as kategorie_ui
        import moduly.statistiky.ui.historicka_evidence as historie_ui

        importlib.reload(profily_ui)
        importlib.reload(cile_ui)
        importlib.reload(kategorie_ui)
        importlib.reload(historie_ui)
        importlib.reload(nastaveni_module)
        importlib.reload(page_module)
        self.accident_service = accident_module.accident_service
        self.zazemi = zazemi
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)
        self._info_patch = patch(_INFO)
        self.information = self._info_patch.start()

    def tearDown(self) -> None:
        self._info_patch.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _page(self):
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        return page

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": "12345",
            "accident_date": date(2026, 6, 15),
            "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
            "dpn_od": date(2026, 6, 16),
            "dpn_do": date(2026, 6, 20),
            "workplace_name": "Hala A",
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=self.dnes,
        ):
            return self.accident_service.create_accident(**data)

    def _vstupy(self, page):
        return page.nastaveni.vstupy

    def _bunka(self, page, radek: int, sloupec: int) -> str:
        return self._vstupy(page).tabulka.item(radek, sloupec).text()

    def _nastavit(self, page, radek: int, zamestnanci: str, hodiny: str) -> None:
        tabulka = self._vstupy(page).tabulka
        tabulka.item(radek, 1).setText(zamestnanci)
        tabulka.item(radek, 2).setText(hodiny)

    def test_zalozky_modulu_a_nastaveni(self) -> None:
        page = self._page()
        self.assertEqual(
            [page.tabs.tabText(index) for index in range(page.tabs.count())],
            list(ZALOZKY),
        )
        self.assertEqual(
            [
                page.nastaveni.tabs.tabText(index)
                for index in range(page.nastaveni.tabs.count())
            ],
            list(ZALOZKY_NASTAVENI),
        )
        self.assertEqual(page.tabs.tabText(0), "Souhrnný přehled")
        self.assertEqual(page._karty[0].nazev.text(), "Pracovní úrazy celkem")
        for index, nazev in enumerate(ZALOZKY):
            if nazev in {
                "Souhrnný přehled",
                "Nastavení",
                "Časové analýzy",
                "Analýzy úrazovosti",
                "Vyšetřování a opatření",
                "Nemoci související s prací",
                "Struktura zaměstnanců",
                "Kvalita dat",
            }:
                continue
            zalozka = page.tabs.widget(index)
            texty = [label.text() for label in zalozka.findChildren(QLabel)]
            self.assertIn(nazev, texty)
            self.assertIn("Tato část bude doplněna v další etapě.", texty)
        self.assertEqual(
            page.nastaveni.tabs.widget(ZALOZKY_NASTAVENI.index("Metodické profily")),
            page.nastaveni.profily,
        )
        self.assertEqual(
            page.nastaveni.tabs.widget(ZALOZKY_NASTAVENI.index("Roční cíle")),
            page.nastaveni.cile,
        )
        self.assertEqual(
            page.nastaveni.tabs.widget(ZALOZKY_NASTAVENI.index("Statistické kategorie")),
            page.nastaveni.kategorie,
        )
        self.assertEqual(
            page.nastaveni.tabs.widget(ZALOZKY_NASTAVENI.index("Historická evidence")),
            page.nastaveni.historie,
        )
        page.deleteLater()

    def test_filtry_zustanou_a_zneaktivni_se_na_nastaveni_a_strukture(self) -> None:
        page = self._page()
        page.resize(1200, 800)
        page.show()
        self._app.processEvents()
        page.zdroj.setCurrentIndex(1)
        page.od.setDate(page.od.date().addDays(3))
        od = page.od.date()
        zdroj = page.zdroj.currentData()
        y_zalozek = page.tabs.y()
        self.assertFalse(page.ovladani.isHidden())
        self.assertTrue(page.ovladani.isEnabled())
        self.assertTrue(page.prepocitat_btn.isEnabled())
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        self.assertTrue(page.ovladani.isEnabled())
        self.assertEqual(page.tabs.y(), y_zalozek)
        self.assertEqual(page.od.date(), od)
        self.assertEqual(page.zdroj.currentData(), zdroj)
        page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        self.assertFalse(page.ovladani.isEnabled())
        self.assertFalse(page.prepocitat_btn.isEnabled())
        self.assertEqual(page.tabs.y(), y_zalozek)
        self.assertEqual(page.od.date(), od)
        self.assertEqual(page.zdroj.currentData(), zdroj)
        page.tabs.setCurrentIndex(ZALOZKY.index("Struktura zaměstnanců"))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        self.assertFalse(page.ovladani.isEnabled())
        self.assertFalse(page.prepocitat_btn.isEnabled())
        self.assertEqual(page.tabs.y(), y_zalozek)
        self.assertIn("19.12.2026", page.struktura.stav.text())
        page.tabs.setCurrentIndex(ZALOZKY.index("Kvalita dat"))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        self.assertTrue(page.ovladani.isEnabled())
        self.assertTrue(page.prepocitat_btn.isEnabled())
        self.assertEqual(page.tabs.y(), y_zalozek)
        self.assertEqual(page.od.date(), od)
        self.assertEqual(page.zdroj.currentData(), zdroj)
        page.kvalita.oblast.setCurrentIndex(page.kvalita.oblast.findData(OBLAST_ZAMESTNANCI))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        self.assertFalse(page.ovladani.isEnabled())
        self.assertFalse(page.prepocitat_btn.isEnabled())
        self.assertEqual(page.tabs.y(), y_zalozek)
        self.assertEqual(page.od.date(), od)
        self.assertEqual(page.zdroj.currentData(), zdroj)
        page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
        self._app.processEvents()
        self.assertTrue(page.ovladani.isEnabled())
        self.assertTrue(page.prepocitat_btn.isEnabled())
        self.assertEqual(page.tabs.y(), y_zalozek)
        self.assertEqual(page.od.date(), od)
        page.deleteLater()

    def test_vstupy_rozlisi_prazdnou_hodnotu_a_nulu(self) -> None:
        page = self._page()
        vstupy = self._vstupy(page)
        self.assertEqual(vstupy.tabulka.rowCount(), 12)
        self.assertEqual(self._bunka(page, 0, 0), "Leden")
        self.assertEqual(self._bunka(page, 11, 0), "Prosinec")
        self.assertEqual(self._bunka(page, 0, 1), "")
        self.assertEqual(self._bunka(page, 0, 2), "")
        self._nastavit(page, 0, "0", "0")
        self._nastavit(page, 1, "12,5", "1600")
        self.assertTrue(vstupy.ulozit())
        ulozene = {
            vstup.mesic: vstup for vstup in self.zazemi.nacti_mesicni_vstupy(2026)
        }
        self.assertEqual(ulozene[1].prumerny_pocet_zamestnancu, Decimal("0"))
        self.assertEqual(ulozene[1].odpracovane_hodiny, 0)
        self.assertEqual(ulozene[2].prumerny_pocet_zamestnancu, Decimal("12.50"))
        self.assertEqual(ulozene[2].odpracovane_hodiny, 1600)
        self.assertNotIn(3, ulozene)
        page2 = self._page()
        self.assertEqual(self._bunka(page2, 0, 1), "0")
        self.assertEqual(self._bunka(page2, 0, 2), "0")
        self.assertEqual(self._bunka(page2, 1, 1), "12,5")
        self.assertEqual(self._bunka(page2, 2, 1), "")
        self._nastavit(page2, 0, "", "")
        self.assertTrue(self._vstupy(page2).ulozit())
        po_smazani = {
            vstup.mesic: vstup for vstup in self.zazemi.nacti_mesicni_vstupy(2026)
        }
        self.assertNotIn(1, po_smazani)
        self.assertEqual(self._bunka(page2, 0, 1), "")
        self.assertEqual(self._bunka(page2, 0, 2), "")
        self.information.assert_called()
        self.assertEqual(
            self.information.call_args.args[2],
            "Statistické vstupy byly úspěšně uloženy.",
        )
        page.deleteLater()
        page2.deleteLater()

    def test_ulozeni_vstupu_aktualizuje_souhrn(self) -> None:
        self._create()
        page = self._page()
        self.assertEqual(page._dalsi[0].hodnota.text(), "Nedostupné")
        for radek in range(12):
            self._nastavit(page, radek, "10", "1600")
        self.assertTrue(self._vstupy(page).ulozit())
        self.information.assert_called()
        self.assertEqual(
            self.information.call_args.args[2],
            "Statistické vstupy byly úspěšně uloženy.",
        )
        self.assertNotEqual(page._dalsi[0].hodnota.text(), "Nedostupné")
        self.assertNotEqual(page._dalsi[0].hodnota.text(), "0")
        self.assertRegex(page._dalsi[0].hodnota.text(), r"^\d+,\d{2}$")
        self.assertRegex(page._dalsi[3].hodnota.text(), r"^\d+,\d{2}$")
        self.assertEqual(page._dalsi[5].hodnota.text(), "5")
        self.assertEqual(page._dalsi[6].hodnota.text(), "5,00")
        page.deleteLater()

    def test_neulozene_zmeny_pri_zmene_roku_a_odchodu(self) -> None:
        page = self._page()
        vstupy = self._vstupy(page)
        self._nastavit(page, 0, "8", "100")
        self.assertTrue(vstupy.has_unsaved_changes())
        with patch(_CONFIRM, return_value="cancel"):
            vstupy.rok.setValue(2025)
        self.assertEqual(vstupy.rok.value(), 2026)
        self.assertEqual(self._bunka(page, 0, 1), "8")
        with patch(_CONFIRM, return_value="discard"):
            vstupy.rok.setValue(2025)
        self.assertEqual(vstupy.rok.value(), 2025)
        self.assertEqual(self._bunka(page, 0, 1), "")
        self.assertFalse(vstupy.has_unsaved_changes())
        vstupy.rok.setValue(2026)
        self._nastavit(page, 0, "9", "110")
        with patch(_CONFIRM, return_value="save"):
            self.assertTrue(page.confirm_leave())
        ulozene = {
            vstup.mesic: vstup for vstup in self.zazemi.nacti_mesicni_vstupy(2026)
        }
        self.assertEqual(ulozene[1].prumerny_pocet_zamestnancu, Decimal("9"))
        self.assertEqual(ulozene[1].odpracovane_hodiny, 110)
        self._nastavit(page, 0, "11", "120")
        page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
        with patch(_CONFIRM, return_value="cancel"):
            page.tabs.setCurrentIndex(0)
        self.assertEqual(page.tabs.currentIndex(), ZALOZKY.index("Nastavení"))
        self.assertEqual(self._bunka(page, 0, 1), "11")
        with patch(_CONFIRM, return_value="discard"):
            self.assertTrue(page.confirm_leave())
        self.assertEqual(self._bunka(page, 0, 1), "9")
        page.refresh()
        self._nastavit(page, 0, "15", "130")
        page.refresh()
        self.assertEqual(self._bunka(page, 0, 1), "15")
        self.assertTrue(page.has_unsaved_changes())
        page.deleteLater()

    def test_neplatny_vstup_zustane_neulozeny(self) -> None:
        page = self._page()
        self._nastavit(page, 0, "1,234", "10")
        with patch(_WARNING) as warning:
            self.assertFalse(self._vstupy(page).ulozit())
        warning.assert_called()
        self.assertEqual(self.zazemi.nacti_mesicni_vstupy(2026), ())
        self.assertEqual(self._bunka(page, 0, 1), "1,234")
        page.deleteLater()
