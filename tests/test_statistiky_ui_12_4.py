"""Časové analýzy statistik.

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

from PySide6.QtCharts import QCategoryAxis, QLineSeries
from PySide6.QtCore import QDate, QPointF, Qt
from PySide6.QtWidgets import QApplication, QScrollArea

from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.casove_analyzy import (
    CLENENI_MESICNI,
    CLENENI_ROCNI,
    UKAZATEL_CELKEM,
    UKAZATEL_CETNOST_VSECH,
    ZOBRAZENI_KUMULATIVNI,
    ZOBRAZENI_MEZIROCNI,
    ZOBRAZENI_R12,
    ZOBRAZENI_VYVOJ,
    ZPRAVA_JEDEN_ROK,
    povolena_zobrazeni,
    sestavit_casovou_analyzu,
)
from moduly.statistiky.sluzby.prehled import STAV_PRUBEZNY_ZOBRAZENI
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_HISTORICKA, REZIM_SPOLECNA
from moduly.statistiky.ui.statistiky_page import ZALOZKY


class StatistikyUi124Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-ui-124-"))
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
        import moduly.statistiky.sluzby.casove_analyzy as casove_module
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.prehled as prehled_module
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.ui.casove_analyzy as casove_ui
        import moduly.statistiky.ui.grafy as grafy_module
        import moduly.statistiky.ui.nastaveni_statistik as nastaveni_module
        import moduly.statistiky.ui.souhrnny_prehled as souhrn_module
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(prehled_module)
        importlib.reload(casove_module)
        importlib.reload(grafy_module)
        importlib.reload(souhrn_module)
        importlib.reload(casove_ui)
        importlib.reload(nastaveni_module)
        importlib.reload(page_module)
        self.accident_service = accident_module.accident_service
        self.casove = casove_module
        self.historicka = historicka
        self.zazemi = zazemi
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

    def _analyza(self, obdobi, **kwargs):
        parametry = dict(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_MESICNI,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_VYVOJ,
        )
        parametry.update(kwargs)
        return sestavit_casovou_analyzu(obdobi, **parametry)

    def _bod(self, analyza, popisek, rada=0):
        return next(bod for bod in analyza.rady[rada].body if bod.popisek == popisek)

    def test_povolene_kombinace_zobrazeni(self) -> None:
        self.assertIn(ZOBRAZENI_R12, povolena_zobrazeni(CLENENI_MESICNI))
        self.assertIn(ZOBRAZENI_MEZIROCNI, povolena_zobrazeni(CLENENI_MESICNI))
        self.assertNotIn(ZOBRAZENI_R12, povolena_zobrazeni(CLENENI_ROCNI))
        self.assertNotIn(ZOBRAZENI_MEZIROCNI, povolena_zobrazeni(CLENENI_ROCNI))
        self.assertIn(ZOBRAZENI_KUMULATIVNI, povolena_zobrazeni(CLENENI_ROCNI))

    def test_mesicni_vyvoj_a_neukonceny_mesic(self) -> None:
        self._create(accident_date=date(2026, 3, 10), dpn_od=date(2026, 3, 11), dpn_do=date(2026, 3, 15))
        self._create(
            osobni_cislo="2",
            accident_date=date(2026, 12, 2),
            dpn_od=date(2026, 12, 3),
            dpn_do=date(2026, 12, 8),
        )
        analyza = self._analyza(SledovaneObdobi(date(2026, 1, 1), self.dnes))
        self.assertEqual(self._bod(analyza, "03/2026").hodnota, 1)
        self.assertEqual(self._bod(analyza, "04/2026").hodnota, 0)
        prosinec = self._bod(analyza, "12/2026")
        self.assertEqual(prosinec.hodnota, 1)
        self.assertEqual(prosinec.stav, STAV_PRUBEZNY_ZOBRAZENI)
        self.assertNotIn("01/2027", [bod.popisek for bod in analyza.rady[0].body])

    def test_vicelety_vyvoj_neslucuje_stejne_mesice(self) -> None:
        self._create(
            accident_date=date(2025, 3, 10),
            dpn_od=date(2025, 3, 11),
            dpn_do=date(2025, 3, 15),
        )
        self._create(
            osobni_cislo="2",
            accident_date=date(2026, 3, 10),
            dpn_od=date(2026, 3, 11),
            dpn_do=date(2026, 3, 15),
        )
        self._create(
            osobni_cislo="3",
            accident_date=date(2026, 3, 20),
            dpn_od=date(2026, 3, 21),
            dpn_do=date(2026, 3, 25),
        )
        analyza = self._analyza(SledovaneObdobi(date(2025, 1, 1), date(2026, 3, 31)))
        self.assertEqual(self._bod(analyza, "03/2025").hodnota, 1)
        self.assertEqual(self._bod(analyza, "03/2026").hodnota, 2)
        self.assertEqual(len({bod.klic_osy for bod in analyza.rady[0].body}), len(analyza.rady[0].body))

    def test_kumulativni_cetnost_se_neprumeruje_z_mesicu(self) -> None:
        self._create(accident_date=date(2026, 1, 10), dpn_od=date(2026, 1, 11), dpn_do=date(2026, 1, 15))
        self._create(
            osobni_cislo="2",
            accident_date=date(2026, 2, 10),
            dpn_od=date(2026, 2, 11),
            dpn_do=date(2026, 2, 15),
        )
        self._create(
            osobni_cislo="3",
            accident_date=date(2026, 2, 20),
            dpn_od=date(2026, 2, 21),
            dpn_do=date(2026, 2, 25),
        )
        self.zazemi.ulozit_mesicni_vstup(2026, 1, prumerny_pocet_zamestnancu=100, odpracovane_hodiny=1000)
        self.zazemi.ulozit_mesicni_vstup(2026, 2, prumerny_pocet_zamestnancu=300, odpracovane_hodiny=1000)
        analyza = self._analyza(
            SledovaneObdobi(date(2026, 1, 1), date(2026, 2, 28)),
            ukazatel=UKAZATEL_CETNOST_VSECH,
            zobrazeni=ZOBRAZENI_KUMULATIVNI,
            rozhodny_den=date(2026, 3, 1),
        )
        leden = self._bod(analyza, "01/2026")
        unor = self._bod(analyza, "02/2026")
        self.assertEqual(leden.hodnota, Decimal(1) * Decimal(100) / Decimal(100))
        dny_ledna = 31
        dny_unora = 28
        prumer = (Decimal(100) * dny_ledna + Decimal(300) * dny_unora) / Decimal(dny_ledna + dny_unora)
        self.assertEqual(unor.hodnota, Decimal(3) * Decimal(100) / prumer)
        prumer_cetnosti = (leden.hodnota + (Decimal(2) * Decimal(100) / Decimal(300))) / Decimal(2)
        self.assertNotEqual(unor.hodnota, prumer_cetnosti)

    def test_r12_sahne_pred_filtr_a_uvede_obdobi_vypoctu(self) -> None:
        self._create(
            accident_date=date(2025, 12, 10),
            dpn_od=date(2025, 12, 11),
            dpn_do=date(2025, 12, 15),
        )
        self._create(
            osobni_cislo="2",
            accident_date=date(2026, 11, 10),
            dpn_od=date(2026, 11, 11),
            dpn_do=date(2026, 11, 15),
        )
        analyza = self._analyza(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            zobrazeni=ZOBRAZENI_R12,
        )
        popisky = [bod.popisek for bod in analyza.rady[0].body]
        self.assertIn("11/2026", popisky)
        self.assertNotIn("12/2026", popisky)
        listopad = self._bod(analyza, "11/2026")
        self.assertEqual(listopad.obdobi_vypoctu.zacatek, date(2025, 12, 1))
        self.assertEqual(listopad.obdobi_vypoctu.konec, date(2026, 11, 30))
        self.assertEqual(listopad.hodnota, 2)
        self.assertIn("01.12.2025–30.11.2026", " ".join(analyza.radky[-1]))
        self.assertTrue(any("před začátkem" in (bod.poznamka or "") for bod in analyza.rady[0].body))

    def test_mezirocni_neprida_roky_a_vynecha_budouci_mesice(self) -> None:
        self._create(
            accident_date=date(2025, 6, 10),
            dpn_od=date(2025, 6, 11),
            dpn_do=date(2025, 6, 15),
        )
        self._create(
            osobni_cislo="2",
            accident_date=date(2026, 3, 10),
            dpn_od=date(2026, 3, 11),
            dpn_do=date(2026, 3, 15),
        )
        jeden = self._analyza(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            zobrazeni=ZOBRAZENI_MEZIROCNI,
        )
        self.assertEqual([rada.nazev for rada in jeden.rady], ["2026"])
        self.assertIn(ZPRAVA_JEDEN_ROK, jeden.informace)
        dva = self._analyza(
            SledovaneObdobi(date(2025, 1, 1), date(2026, 12, 31)),
            rozhodny_den=date(2026, 6, 15),
            zobrazeni=ZOBRAZENI_MEZIROCNI,
        )
        self.assertEqual([rada.nazev for rada in dva.rady], ["2025", "2026"])
        rok_2026 = {bod.klic_osy: bod for bod in dva.rady[1].body}
        self.assertIn("06", rok_2026)
        self.assertEqual(rok_2026["06"].stav, STAV_PRUBEZNY_ZOBRAZENI)
        self.assertNotIn("07", rok_2026)
        self.assertNotEqual(rok_2026.get("07"), 0)
        self.assertEqual(dva.rady[0].body[-1].klic_osy, "12")
        self.assertEqual(self._bod(dva, "06/2025", rada=0).hodnota, 1)

    def test_rocni_souhrn_se_nerozdeli_do_mesicu(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2024, 1, 1))
        davka = self.historicka.zalozit_davku("rocni")
        self.historicka.ulozit_souhrnny_udaj(
            davka_id=davka,
            rok=2016,
            pocet_celkem=5,
            pocet_bez_dpn=5,
            pocet_s_dpn=0,
            pocet_dpn_delsi_nez_3=0,
            pocet_zavaznych=0,
            pocet_smrtelnych=0,
        )
        obdobi = SledovaneObdobi(date(2016, 1, 1), date(2016, 12, 31))
        mesicne = self._analyza(
            obdobi,
            rozhodny_den=date(2017, 1, 1),
            rezim=REZIM_HISTORICKA,
        )
        self.assertTrue(all(bod.hodnota is None for bod in mesicne.rady[0].body))
        self.assertTrue(all(bod.hodnota != 0 for bod in mesicne.rady[0].body))
        rocne = self._analyza(
            obdobi,
            rozhodny_den=date(2017, 1, 1),
            rezim=REZIM_HISTORICKA,
            cleneni=CLENENI_ROCNI,
        )
        self.assertEqual(rocne.rady[0].body[0].hodnota, 5)

    def test_zalozka_prepina_zobrazeni_a_zustane_stabilni(self) -> None:
        self._create()
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        self.assertFalse(page.ovladani.isHidden())
        self.assertEqual(page.casove.graf._nadpis, "Pracovní úrazy celkem")
        self.assertGreater(page.casove.tabulka.rowCount(), 0)
        self.assertNotIn(
            "Tato část bude doplněna v další etapě.",
            page.casove.stav.text(),
        )
        page.casove.zobrazeni.setCurrentIndex(page.casove.zobrazeni.findData(ZOBRAZENI_R12))
        self.assertIn("R12", page.casove.stav.text())
        page.casove.cleneni.setCurrentIndex(page.casove.cleneni.findData(CLENENI_ROCNI))
        nabidka = [
            page.casove.zobrazeni.itemData(index)
            for index in range(page.casove.zobrazeni.count())
        ]
        self.assertNotIn(ZOBRAZENI_R12, nabidka)
        self.assertNotIn(ZOBRAZENI_MEZIROCNI, nabidka)
        page.od.setDate(QDate(2025, 1, 1))
        page.do.setDate(QDate(2026, 12, 19))
        page.refresh()
        page.casove.cleneni.setCurrentIndex(page.casove.cleneni.findData(CLENENI_MESICNI))
        page.casove.zobrazeni.setCurrentIndex(page.casove.zobrazeni.findData(ZOBRAZENI_MEZIROCNI))
        self.assertEqual(page.casove.graf._rezim, "rady")
        self.assertGreaterEqual(len(page.casove.graf.chart().series()), 2)
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(page.casove.graf)
        self.assertEqual(okno.graf._rezim, "rady")
        okno.close()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        for _ in range(3):
            page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
            QApplication.processEvents()
            page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
            QApplication.processEvents()
            sirka = page.width()
            QApplication.processEvents()
            self.assertEqual(page.width(), sirka)
            scroll.resize(1100, 700)
            QApplication.processEvents()
            scroll.resize(1280, 800)
            QApplication.processEvents()
            self.assertEqual(page.tabs.tabText(2), "Časové analýzy")
            self.assertGreater(page.casove.graf.height(), 100)
        scroll.deleteLater()

    def _osa(self, graf):
        osa = graf.chart().axes(Qt.Orientation.Horizontal)[0]
        self.assertIsInstance(osa, QCategoryAxis)
        return osa

    def _je_seda_mrizka(self, barva) -> bool:
        return (
            200 <= barva.red() <= 245
            and abs(barva.red() - barva.green()) <= 12
            and abs(barva.green() - barva.blue()) <= 12
        )

    def _overit_mrizku_bodu(self, graf, obraz=None) -> None:
        osa = self._osa(graf)
        self.assertFalse(osa.isGridLineVisible())
        rada = next(
            series
            for series in graf.chart().series()
            if isinstance(series, QLineSeries) and series.pointsVisible() and series.points()
        )
        pocet = osa.count()
        self.assertGreater(pocet, 1)
        if obraz is None:
            obraz = graf.grab().toImage()
        plot = graf.chart().plotArea()
        horni = int(plot.top()) + 2
        dolni = int(plot.bottom()) - 2
        self.assertGreater(dolni, horni)

        def sloupec_ma_mrizku(x: float) -> bool:
            xi = int(round(x))
            nalezeno = 0
            for y in range(horni, dolni):
                if any(self._je_seda_mrizka(obraz.pixelColor(xi + dx, y)) for dx in (-1, 0, 1)):
                    nalezeno += 1
            return nalezeno >= max(4, (dolni - horni) // 3)

        xs = []
        for index in range(pocet):
            bod = graf.chart().mapToPosition(QPointF(float(index), 0.0), rada)
            pohled = graf.mapFromScene(graf.chart().mapToScene(bod))
            xs.append(pohled.x())
            self.assertTrue(sloupec_ma_mrizku(pohled.x()), f"mřížka chybí u bodu {index}")
            popisek = osa.categoriesLabels()[index]
            if popisek and not str(popisek).startswith("\u200b"):
                self.assertAlmostEqual(pohled.x(), xs[-1], delta=1.0)
        for levy, pravy in zip(xs, xs[1:]):
            self.assertFalse(
                sloupec_ma_mrizku((levy + pravy) / 2),
                "mřížka nesmí ležet mezi datovými body",
            )
        if len(xs) >= 3:
            krok = xs[1] - xs[0]
            for levy, pravy in zip(xs, xs[1:]):
                self.assertAlmostEqual(pravy - levy, krok, delta=1.5)

    def _body_rady(self, graf, nazev):
        body = []
        for series in graf.chart().series():
            if isinstance(series, QLineSeries) and series.name() == nazev:
                body.extend((bod.x(), bod.y()) for bod in series.points())
        return body

    def test_mezirocni_osa_zustane_cela_pri_rozdilne_dostupnosti(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("roky bez mesicu")
        self.historicka.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2024)
        self.historicka.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2025)
        self._create(
            accident_date=date(2026, 1, 10),
            dpn_od=date(2026, 1, 11),
            dpn_do=date(2026, 1, 15),
        )
        self._create(
            osobni_cislo="2",
            accident_date=date(2026, 11, 10),
            dpn_od=date(2026, 11, 11),
            dpn_do=date(2026, 11, 15),
        )
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(QDate(2024, 1, 1))
        page.do.setDate(QDate(2026, 12, 19))
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        page.casove.zobrazeni.setCurrentIndex(page.casove.zobrazeni.findData(ZOBRAZENI_MEZIROCNI))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        graf = page.casove.graf
        osa = self._osa(graf)
        self.assertEqual(osa.count(), 12)
        self.assertGreaterEqual(osa.max(), 11)
        self.assertEqual(list(osa.categoriesLabels())[0], "Leden")
        self.assertEqual(list(osa.categoriesLabels())[-1], "Prosinec")
        body_2026 = self._body_rady(graf, "2026")
        self.assertTrue(any(x == 10 for x, _y in body_2026))
        self.assertTrue(any(x == 11 for x, _y in body_2026))
        self.assertFalse(any(y == 0 and x in {0, 10} for x, y in self._body_rady(graf, "2024")))
        radky_2026 = [
            page.casove.tabulka.item(radek, 1).text()
            for radek in range(page.casove.tabulka.rowCount())
            if page.casove.tabulka.item(radek, 0).text() == "2026"
        ]
        self.assertIn("11/2026", radky_2026)
        graf.resize(360, 200)
        QApplication.processEvents()
        osa = self._osa(graf)
        self.assertEqual(osa.count(), 12)
        self.assertGreaterEqual(osa.max(), 11)
        self.assertTrue(any(x == 10 for x, _y in self._body_rady(graf, "2026")))
        scroll.deleteLater()

    def test_chybejici_hodnota_nepropoji_caru(self) -> None:
        from moduly.statistiky.sluzby.prehled import BodGrafu, STAV_NEDOSTUPNY_ZOBRAZENI, STAV_UPLNY_ZOBRAZENI
        from moduly.statistiky.ui.grafy import GrafPrehledu

        graf = GrafPrehledu("Meziroční")
        graf.resize(800, 240)
        graf.nastavit_rady(
            (
                (
                    "2026",
                    (
                        BodGrafu("Leden", 2, STAV_UPLNY_ZOBRAZENI),
                        BodGrafu("Únor", None, STAV_NEDOSTUPNY_ZOBRAZENI),
                        BodGrafu("Březen", 3, STAV_UPLNY_ZOBRAZENI),
                    ),
                    "#1d4ed8",
                ),
            ),
            popisky_osy=("Leden", "Únor", "Březen"),
            cele=True,
        )
        useky = [
            [(bod.x(), bod.y()) for bod in series.points()]
            for series in graf.chart().series()
            if isinstance(series, QLineSeries) and series.points()
        ]
        self.assertEqual(len(useky), 2)
        self.assertEqual(useky[0], [(0.0, 2.0)])
        self.assertEqual(useky[1], [(2.0, 3.0)])
        self.assertFalse(any(x == 1 for usek in useky for x, _y in usek))
        graf.deleteLater()

    def test_graf_necha_misto_tabulce_a_poznamka_ma_tooltip(self) -> None:
        self._create()
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        self.assertTrue(page.casove.graf.isVisible())
        self.assertLessEqual(page.casove.graf.height(), 480)
        self.assertGreaterEqual(page.casove.graf.height(), 160)
        tabulka_y = page.casove.tabulka.mapTo(scroll.viewport(), page.casove.tabulka.rect().topLeft()).y()
        self.assertLess(tabulka_y, scroll.viewport().height())
        self.assertGreater(page.casove.tabulka.height(), 80)
        sloupec = page.casove.tabulka.columnCount() - 1
        self.assertGreater(
            page.casove.tabulka.columnWidth(sloupec),
            page.casove.tabulka.columnWidth(3),
        )
        poznamka = next(
            page.casove.tabulka.item(radek, sloupec)
            for radek in range(page.casove.tabulka.rowCount())
            if page.casove.tabulka.item(radek, sloupec).text()
        )
        self.assertTrue(poznamka.toolTip())
        self.assertEqual(poznamka.toolTip(), poznamka.text())
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(page.casove.graf)
        self.assertGreater(okno.graf.maximumHeight(), 480)
        okno.close()
        scroll.deleteLater()

    def test_prazdny_graf_ustoupi_tabulce(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2024, 1, 1))
        davka = self.historicka.zalozit_davku("jen rok")
        self.historicka.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2018)
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.zdroj.setCurrentIndex(page.zdroj.findData(REZIM_HISTORICKA))
        page.od.setDate(QDate(2018, 1, 1))
        page.do.setDate(QDate(2018, 12, 31))
        page.rozhodny.setDate(QDate(2019, 1, 1))
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        self.assertFalse(page.casove.graf.isVisible())
        self.assertGreater(page.casove.tabulka.rowCount(), 0)
        hodnoty = [
            page.casove.tabulka.item(radek, 2).text()
            for radek in range(page.casove.tabulka.rowCount())
        ]
        self.assertTrue(hodnoty)
        self.assertTrue(all(hodnota == "Nedostupné" for hodnota in hodnoty))
        self.assertIn("Chybějící údaj", page.casove.stav.text())
        page.deleteLater()

    def test_vicelety_mesicni_osa_ma_dvouradkove_popisky(self) -> None:
        self._create(
            accident_date=date(2025, 3, 10),
            dpn_od=date(2025, 3, 11),
            dpn_do=date(2025, 3, 15),
        )
        analyza = self._analyza(SledovaneObdobi(date(2025, 1, 1), date(2026, 3, 31)))
        self.assertIn("03\n2025", analyza.popisky_osy)
        self.assertIn("01\n2026", analyza.popisky_osy)
        self.assertTrue(all("…" not in popisek and "..." not in popisek for popisek in analyza.popisky_osy))
        jeden = self._analyza(SledovaneObdobi(date(2026, 1, 1), self.dnes))
        self.assertIn("03/2026", jeden.popisky_osy)
        mezirocni = self._analyza(
            SledovaneObdobi(date(2025, 1, 1), date(2026, 3, 31)),
            zobrazeni=ZOBRAZENI_MEZIROCNI,
        )
        self.assertEqual(mezirocni.popisky_osy[0], "Leden")
        self.assertEqual(mezirocni.popisky_osy[1], "Únor")

        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(QDate(2025, 1, 1))
        page.do.setDate(QDate(2026, 3, 31))
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        graf = page.casove.graf
        graf.resize(420, 200)
        QApplication.processEvents()
        osa = self._osa(graf)
        viditelne = [
            popisek
            for popisek in osa.categoriesLabels()
            if popisek and not popisek.startswith("\u200b")
        ]
        self.assertTrue(viditelne)
        self.assertLess(len(viditelne), len(analyza.popisky_osy))
        for popisek in viditelne:
            self.assertRegex(popisek, r"^\d{2}\n\d{4}$")
            self.assertNotIn("…", popisek)
        self.assertFalse(osa.truncateLabels())
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(graf)
        okno.graf.resize(1100, 500)
        QApplication.processEvents()
        self.assertEqual(okno.graf._popisky_osy, graf._popisky_osy)
        osa_kopie = okno.graf.chart().axes(Qt.Orientation.Horizontal)[0]
        self.assertFalse(osa_kopie.truncateLabels())
        self.assertIn("03\n2025", okno.graf._popisky_osy)
        self.assertTrue(
            any(popisek == "03\n2025" for popisek in osa_kopie.categoriesLabels())
        )
        okno.close()
        page.deleteLater()

    def test_r12_nesnizi_urazovost_kvuli_rocznimu_souhrnu(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("r12 souhrny")
        self.historicka.ulozit_souhrnny_udaj(
            davka_id=davka,
            rok=2024,
            pocet_celkem=12,
            pocet_bez_dpn=12,
            pocet_s_dpn=0,
            pocet_dpn_delsi_nez_3=0,
            pocet_zavaznych=0,
            pocet_smrtelnych=0,
        )
        for mesic, pocet in ((1, 1), (2, 1), (3, 2), (4, 0), (5, 1), (6, 1)):
            self.historicka.ulozit_souhrnny_udaj(
                davka_id=davka,
                rok=2025,
                mesic=mesic,
                pocet_celkem=pocet,
                pocet_bez_dpn=pocet,
                pocet_s_dpn=0,
                pocet_dpn_delsi_nez_3=0,
                pocet_zavaznych=0,
                pocet_smrtelnych=0,
            )
        analyza = self._analyza(
            SledovaneObdobi(date(2024, 1, 1), date(2025, 12, 31)),
            rozhodny_den=date(2026, 1, 15),
            rezim=REZIM_HISTORICKA,
            zobrazeni=ZOBRAZENI_R12,
        )
        prosinec_2024 = self._bod(analyza, "12/2024")
        self.assertEqual(prosinec_2024.hodnota, 12)
        leden_2025 = self._bod(analyza, "01/2025")
        self.assertIsNone(leden_2025.hodnota)
        self.assertNotEqual(leden_2025.hodnota, 1)
        self.assertIn("pokles", leden_2025.poznamka or "")
        prosinec_2025 = self._bod(analyza, "12/2025")
        self.assertIsNone(prosinec_2025.hodnota)
        self.assertNotEqual(prosinec_2025.hodnota, 6)
        self.assertIn("12\n2024", analyza.popisky_osy)
        self.assertIn("01\n2025", analyza.popisky_osy)

    def test_spojnicove_grafy_maji_mrizku_v_datovych_bodech(self) -> None:
        self._create(
            accident_date=date(2025, 3, 10),
            dpn_od=date(2025, 3, 11),
            dpn_do=date(2025, 3, 15),
        )
        self._create(
            osobni_cislo="2",
            accident_date=date(2026, 3, 10),
            dpn_od=date(2026, 3, 11),
            dpn_do=date(2026, 3, 15),
        )
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(QDate(2025, 1, 1))
        page.do.setDate(QDate(2026, 3, 31))
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        graf = page.casove.graf
        graf.resize(420, 200)
        QApplication.processEvents()
        osa = self._osa(graf)
        viditelne = [
            popisek
            for popisek in osa.categoriesLabels()
            if popisek and not str(popisek).startswith("\u200b")
        ]
        self.assertLess(len(viditelne), osa.count())
        self.assertEqual(len(graf._body), osa.count())
        self._overit_mrizku_bodu(graf)
        obraz = graf.grab().toImage()
        osa_y = int(graf.chart().plotArea().bottom())
        bod = graf.chart().mapToPosition(QPointF(0.0, 0.0), next(
            series for series in graf.chart().series() if isinstance(series, QLineSeries) and series.points()
        ))
        pohled = graf.mapFromScene(graf.chart().mapToScene(bod))
        self.assertFalse(
            any(
                obraz.pixelColor(int(round(pohled.x())), osa_y + dy).red() == 156
                for dy in range(1, 7)
            )
        )

        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(graf)
        okno.graf.resize(1100, 500)
        QApplication.processEvents()
        self._overit_mrizku_bodu(okno.graf)
        self._overit_mrizku_bodu(okno.graf, okno.pixmap_grafu().toImage())
        okno.close()

        page.casove.zobrazeni.setCurrentIndex(page.casove.zobrazeni.findData(ZOBRAZENI_R12))
        QApplication.processEvents()
        if page.casove.graf.isVisible():
            page.casove.graf.resize(900, 220)
            QApplication.processEvents()
            self._overit_mrizku_bodu(page.casove.graf)

        page.casove.zobrazeni.setCurrentIndex(page.casove.zobrazeni.findData(ZOBRAZENI_MEZIROCNI))
        QApplication.processEvents()
        graf = page.casove.graf
        graf.resize(900, 220)
        QApplication.processEvents()
        self.assertEqual(self._osa(graf).categoriesLabels()[0], "Leden")
        self._overit_mrizku_bodu(graf)

        page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
        QApplication.processEvents()
        page.graf_urazu.resize(900, 240)
        QApplication.processEvents()
        self._overit_mrizku_bodu(page.graf_urazu)
        self.assertTrue(page.graf_organizace.chart().axes(Qt.Orientation.Horizontal))
        scroll.deleteLater()
        page.deleteLater()
