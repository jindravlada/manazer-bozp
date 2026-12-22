"""Modul Statistiky a přehledy a stránka Souhrnný přehled.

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

from PySide6.QtCharts import QHorizontalBarSeries
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core.modules.module_manager import ModuleManager
from core.packaging.qtcharts_dostupnost import overit_qtcharts, windows_povinne_soubory
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.sluzby.prehled import (
    PREDNASTAVENI_AKTUALNI_ROK,
    obdobi_prednastaveni,
    vychozi_obdobi,
)


class StatistikyUiTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-ui-"))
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
        import moduly.statistiky.sluzby.prehled as prehled_module
        import moduly.statistiky.ui.grafy as grafy_module

        importlib.reload(prehled_module)
        importlib.reload(grafy_module)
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
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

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

    def test_modul_je_v_manazerovi(self) -> None:
        klice = [modul.key for modul in ModuleManager().get_modules()]
        self.assertIn("statistiky", klice)
        modul = next(item for item in ModuleManager().get_modules() if item.key == "statistiky")
        self.assertEqual(modul.name, "Statistiky a přehledy")

    def test_kniha_urazu_ma_primy_pristup(self) -> None:
        from moduly.kniha_urazu.ui.kniha_urazu_page import KnihaUrazuPage

        otevreno = []
        page = KnihaUrazuPage(open_statistiky_callback=lambda: otevreno.append(True))
        self.assertTrue(page.statistiky_btn.isEnabled())
        page.statistiky_btn.click()
        self.assertEqual(otevreno, [True])
        page.deleteLater()

    def test_vychozi_obdobi_je_aktualni_rok_do_dnes(self) -> None:
        obdobi = vychozi_obdobi(self.dnes)
        self.assertEqual(obdobi.zacatek, date(2026, 1, 1))
        self.assertEqual(obdobi.konec, self.dnes)
        predvolba = obdobi_prednastaveni(PREDNASTAVENI_AKTUALNI_ROK, self.dnes)
        self.assertEqual(predvolba, obdobi)

    def test_souhrn_ukaze_skutecne_udaje_a_chybejici_jako_nedostupne(self) -> None:
        self._create()
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        self.assertIsNone(page._parametry)
        self.assertFalse(page._runner.is_running())
        self.assertEqual(page._karty[0].hodnota.text(), "—")
        page.refresh()
        self.assertEqual(page.od.date().toPython(), date(2026, 1, 1))
        self.assertEqual(page.do.date().toPython(), self.dnes)
        self.assertEqual(page.rozhodny.date().toPython(), self.dnes)
        self.assertEqual(
            [karta.nazev.text() for karta in page._karty],
            [
                "Pracovní úrazy celkem",
                "Bez DPN",
                "S DPN",
                "S DPN delší než 3 dny",
                "Závažné",
                "Smrtelné",
            ],
        )
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        self.assertEqual(page._karty[2].hodnota.text(), "1")
        self.assertEqual(page._karty[3].hodnota.text(), "1")
        self.assertEqual(
            [karta.nazev.text() for karta in page._dalsi],
            [
                "Četnost všech úrazů",
                "Četnost úrazů s DPN",
                "Četnost úrazů s DPN delší než 3 dny",
                "LTIFR",
                "LTISR",
                "Celkový počet dnů DPN",
                "Průměrná délka ukončené DPN",
                "Doba od posledního pracovního úrazu",
                "Doba od posledního úrazu s DPN",
            ],
        )
        for karta in page._dalsi[:5]:
            self.assertEqual(karta.hodnota.text(), "Nedostupné")
            self.assertNotEqual(karta.hodnota.text(), "0")
        self.assertEqual(page._dalsi[7].hodnota.text(), "187")
        self.assertEqual(page._dalsi[8].hodnota.text(), "187")
        self.assertNotEqual(page._dalsi[7].hodnota.text(), "0")
        self.assertNotEqual(page._dalsi[8].hodnota.text(), "0")
        self.assertEqual(page.graf_urazu._nadpis, "Vývoj pracovní úrazovosti v čase")
        self.assertEqual(
            page.graf_cetnosti._nadpis,
            "Kumulativní četnost všech pracovních úrazů",
        )
        self.assertEqual(page.graf_dnu._nadpis, "Vývoj počtu dnů DPN")
        self.assertEqual(
            page.graf_organizace._nadpis,
            "Pracovní úrazy podle organizačního zařazení",
        )
        self.assertGreater(len(page.graf_urazu.chart().series()), 0)
        self.assertGreater(page.graf_urazu.chart().series()[0].count(), 0)
        self.assertGreater(len(page.graf_organizace.chart().series()), 0)
        self.assertIsInstance(page.graf_organizace.chart().series()[0], QHorizontalBarSeries)
        kategorie = []
        for osa in page.graf_organizace.chart().axes():
            categories = getattr(osa, "categories", None)
            if callable(categories):
                kategorie.extend(list(categories()))
        self.assertIn("Hala A", kategorie)
        osa_poctu = [
            osa
            for osa in page.graf_urazu.chart().axes(Qt.Orientation.Vertical)
        ]
        self.assertTrue(osa_poctu)
        self.assertEqual(osa_poctu[0].labelFormat(), "%d")
        page.resize(520, 700)
        page._rozmistnit()
        self.assertEqual(page._karty_mrizka.itemAtPosition(0, 1), None)
        page.deleteLater()

    def test_graf_kumulativni_cetnosti_sjednoti_nazev_a_cil_vsech_urazu(self) -> None:
        from moduly.statistiky.jadro.modely import SledovaneObdobi
        from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
        from moduly.statistiky.sluzby.prehled import (
            NAZEV_GRAFU_KUMULATIVNI_CETNOSTI,
            sestavit_souhrnny_prehled,
        )
        from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_SPOLECNA
        from moduly.statistiky.sluzby.statisticke_zazemi import (
            ulozit_mesicni_vstup,
            ulozit_rocni_cil,
        )
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        self._create()
        for mesic in range(1, 13):
            ulozit_mesicni_vstup(
                2026,
                mesic,
                prumerny_pocet_zamestnancu=Decimal("10"),
                odpracovane_hodiny=1600,
            )
        ulozit_rocni_cil(
            2026,
            cetnost_vsech=Decimal("4.5"),
            cetnost_s_dpn=Decimal("9.9"),
            cetnost_dpn_delsi_nez_3=Decimal("1.1"),
        )
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        self.assertEqual(page.graf_cetnosti._nadpis, NAZEV_GRAFU_KUMULATIVNI_CETNOSTI)
        self.assertEqual(page.graf_cetnosti.chart().title(), NAZEV_GRAFU_KUMULATIVNI_CETNOSTI)
        self.assertEqual(page.graf_cetnosti._cil, 4.5)
        self.assertEqual(page.graf_urazu._nadpis, "Vývoj pracovní úrazovosti v čase")
        self.assertEqual(page.graf_dnu._nadpis, "Vývoj počtu dnů DPN")
        prehled = sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(prehled.cil_cetnosti, Decimal("4.5"))
        self.assertNotEqual(prehled.cil_cetnosti, Decimal("9.9"))
        self.assertNotEqual(prehled.cil_cetnosti, Decimal("1.1"))
        okno = otevrit_maximalizovany_graf(page.graf_cetnosti)
        QApplication.processEvents()
        self.assertEqual(okno.windowTitle(), NAZEV_GRAFU_KUMULATIVNI_CETNOSTI)
        self.assertEqual(okno.graf._nadpis, NAZEV_GRAFU_KUMULATIVNI_CETNOSTI)
        self.assertEqual(okno.graf.chart().title(), NAZEV_GRAFU_KUMULATIVNI_CETNOSTI)
        self.assertEqual(okno.graf._cil, 4.5)
        okno.close()
        page.deleteLater()

    def test_qtcharts_je_dostupne_pro_linux_i_windows_balicek(self) -> None:
        overit_qtcharts()
        from core.packaging.windows_qt_bundle import REQUIRED_PYSIDE_DLLS

        self.assertIn("Qt6Charts.dll", REQUIRED_PYSIDE_DLLS)
        self.assertEqual(
            windows_povinne_soubory(),
            ("PySide6/QtCharts.pyd", "PySide6/Qt6Charts.dll"),
        )
        linux = Path(__file__).resolve().parents[1] / "build_release.sh"
        text = linux.read_text(encoding="utf-8")
        self.assertIn("PySide6.QtCharts", text)
        self.assertIn("libQt6Charts.so.6", text)
        oldlinux = Path(__file__).resolve().parents[1] / "build_old_release.sh"
        old_text = oldlinux.read_text(encoding="utf-8")
        self.assertIn("PySide6.QtCharts", old_text)
        self.assertIn("libQt6Charts.so.6", old_text)
