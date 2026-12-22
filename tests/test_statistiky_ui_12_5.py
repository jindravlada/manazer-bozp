"""Analýzy úrazovosti.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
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

from PySide6.QtCharts import QBarCategoryAxis, QPieSeries, QValueAxis
from PySide6.QtCore import QDate, QPointF
from PySide6.QtWidgets import QApplication, QGraphicsSimpleTextItem, QScrollArea

from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3, DRUH_SMRTELNY
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.analyzy_urazovosti import (
    CLENENI,
    CLENENI_CAST_TELA,
    CLENENI_DELKA,
    CLENENI_DEN,
    CLENENI_HODINA,
    CLENENI_CHARAKTERISTIKA,
    CLENENI_ORGANIZACE,
    CLENENI_POHLAVI,
    CLENENI_PROFESE,
    CLENENI_VEK,
    CLENENI_ZDROJ,
    NEZJISTENO,
    UKAZATEL_CELKEM,
    UKAZATEL_SMRTELNE,
    ZOBRAZENI_KOLAC,
    ZOBRAZENI_KOMBINACE,
    ZOBRAZENI_PARETO,
    ZOBRAZENI_SLOUPCE,
    povolena_zobrazeni,
    sestavit_analyzu_urazovosti,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    KLASIFIKACE_KNIHY_ZDROJU,
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
)
from moduly.statistiky.ui.statistiky_page import ZALOZKY


class StatistikyUi125Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-ui-125-"))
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
        import moduly.statistiky.sluzby.analyzy_urazovosti as analyzy_module
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.sluzby.ziva_evidence as ziva_module
        import moduly.statistiky.ui.analyzy_urazovosti as analyzy_ui
        import moduly.statistiky.ui.grafy as grafy_module
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(ziva_module)
        importlib.reload(analyzy_module)
        importlib.reload(grafy_module)
        importlib.reload(analyzy_ui)
        importlib.reload(page_module)
        self.accident_service = accident_module.accident_service
        self.analyzy = analyzy_module
        self.historicka = historicka
        self.zazemi = zazemi
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)
        self.zazemi.zajistit_doporucene_kategorie_pri_prvnim_pouziti()

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": "12345",
            "accident_date": date(2026, 6, 15),
            "accident_time": "08:30",
            "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
            "dpn_od": date(2026, 6, 16),
            "dpn_do": date(2026, 6, 20),
            "workplace_name": "Hala A",
            "pohlavi": "Muž",
            "cz_isco_kod": "7223",
            "cz_isco_nazev": "Seřizovači a obsluha obráběcích strojů",
            "zdroj_urazu": "12 Stroje",
            "misto_urazu": "Dílna",
            "charakteristika_pracoviste": "Výrobní prostory",
            "datum_narozeni": date(1990, 1, 1),
            "den_vzniku_pravniho_vztahu": date(2020, 1, 1),
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=self.dnes,
        ):
            return self.accident_service.create_accident(**data)

    def _analyza(self, **kwargs):
        parametry = dict(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_ORGANIZACE,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        parametry.update(kwargs)
        return sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            **parametry,
        )

    def _radek(self, analyza, kategorie, sloupec=0):
        return next(radek for radek in analyza.radky if radek[sloupec] == kategorie)

    def test_cleneni_obsahuje_casova_doplneni(self) -> None:
        nazvy = [nazev for _klic, nazev in CLENENI]
        self.assertIn("Měsíc v roce", nazvy)
        self.assertIn("Doba od začátku směny", nazvy)
        self.assertIn("Charakteristika pracoviště", nazvy)
        self.assertNotIn("Místo úrazu", nazvy)
        self.assertEqual(len(CLENENI), 16)
        self.assertNotIn(ZOBRAZENI_KOLAC, povolena_zobrazeni(CLENENI_ZDROJ))
        self.assertIn(ZOBRAZENI_KOLAC, povolena_zobrazeni(CLENENI_POHLAVI))

    def test_chybejici_zarazeni_je_nezjisteno(self) -> None:
        self._create(workplace_name="", pracoviste="", pohlavi="")
        analyza = self._analyza(cleneni=CLENENI_POHLAVI)
        self.assertEqual(self._radek(analyza, NEZJISTENO)[1], "1")
        self.assertNotIn("0", [radek[1] for radek in analyza.radky if radek[0] != NEZJISTENO])
        self.assertIn("Chybějící zařazení není nula.", self._radek(analyza, NEZJISTENO)[4])

    def test_profese_skupuje_podle_kodu_cz_isco(self) -> None:
        self._create(cz_isco_kod="7223", cz_isco_nazev="Obráběč")
        self._create(
            osobni_cislo="2",
            cz_isco_kod="7223",
            cz_isco_nazev="Seřizovač",
        )
        self._create(osobni_cislo="3", cz_isco_kod="", cz_isco_nazev="")
        analyza = self._analyza(cleneni=CLENENI_PROFESE)
        self.assertEqual(
            {radek[0]: radek[1] for radek in analyza.radky},
            {"7223": "2", NEZJISTENO: "1"},
        )

    def test_vicenasobne_zarazeni_a_pareto(self) -> None:
        self._create(zdroj_urazu="12 Stroje; 14 Dopravní prostředky")
        self._create(osobni_cislo="2", zdroj_urazu="12 Stroje")
        analyza = self._analyza(cleneni=CLENENI_ZDROJ, zobrazeni=ZOBRAZENI_PARETO)
        self.assertEqual(analyza.pocet_urazu, 2)
        self.assertEqual(analyza.pocet_zarazeni, 3)
        self.assertFalse(analyza.kolac_povolen)
        stroje = self._radek(analyza, f"12 Stroje [{KLASIFIKACE_KNIHY_ZDROJU}]")
        self.assertEqual(stroje[1], "2")
        self.assertEqual(stroje[2], "100,00 %")
        self.assertIn("celkového počtu zařazení", analyza.informace)
        self.assertIn("nikoli z počtu unikátních úrazů", analyza.informace)
        self.assertEqual(analyza.kumulativni[-1], analyza.kumulativni[-1].__class__("100.00"))
        self.assertEqual(str(analyza.kumulativni[0]), "66.67")

    def test_vekova_kategorie_cte_uzivatelske_nastaveni(self) -> None:
        self.zazemi.ulozit_vekove_kategorie(
            (self.zazemi.KategorieRozsahu("dospělí", 18, None),)
        )
        self._create(datum_narozeni=date(1990, 6, 15))
        analyza = self._analyza(cleneni=CLENENI_VEK)
        self.assertEqual(self._radek(analyza, "dospělí")[1], "1")

    def test_historicka_charakteristika_a_hodina_jsou_nezjistene(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("bez charakteristiky")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2025,
            datum_vzniku=date(2025, 3, 10),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            dpn_stav="Ano",
            dpn_od=date(2025, 3, 11),
            dpn_do=date(2025, 3, 20),
            misto_urazu="sklad materiálu",
        )
        charakteristika = sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_CHARAKTERISTIKA,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        hodina = sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_HODINA,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        self.assertEqual(self._radek(charakteristika, NEZJISTENO)[1], "1")
        self.assertFalse(
            any(radek[0] == "sklad materiálu" for radek in charakteristika.radky)
        )
        self.assertEqual(
            charakteristika.nazev_grafu,
            "Pracovní úrazy podle charakteristiky pracoviště",
        )
        self.assertEqual(self._radek(hodina, NEZJISTENO)[1], "1")

    def test_charakteristika_pracoviste_cte_zivou_i_historickou_evidenci(self) -> None:
        self._create(
            charakteristika_pracoviste="Výrobní prostory",
            misto_urazu="Dílna",
            workplace_name="Hala A",
        )
        ziva = self._analyza(cleneni=CLENENI_CHARAKTERISTIKA)
        self.assertEqual(self._radek(ziva, "Výrobní prostory")[1], "1")
        self.assertFalse(any(radek[0] == "Dílna" for radek in ziva.radky))
        self.assertFalse(any(radek[0] == "Hala A" for radek in ziva.radky))
        self.assertEqual(
            ziva.nazev_grafu,
            "Pracovní úrazy podle charakteristiky pracoviště",
        )

        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("s charakteristikou a časem")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2025,
            datum_vzniku=date(2025, 3, 10),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            dpn_stav="Ano",
            dpn_od=date(2025, 3, 11),
            dpn_do=date(2025, 3, 20),
            pracoviste="Hala A",
            charakteristika_pracoviste="výrobní hala",
            misto_urazu="sklad materiálu",
            cas_urazu="08:30",
            doba_od_zacatku_smeny="02:15",
        )
        obdobi = SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31))
        charakteristika = sestavit_analyzu_urazovosti(
            obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_CHARAKTERISTIKA,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        hodina = sestavit_analyzu_urazovosti(
            obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_HODINA,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        organizace = sestavit_analyzu_urazovosti(
            obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_ORGANIZACE,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        self.assertEqual(self._radek(charakteristika, "výrobní hala")[1], "1")
        self.assertFalse(any(radek[0] == "Hala A" for radek in charakteristika.radky))
        self.assertFalse(
            any(radek[0] == "sklad materiálu" for radek in charakteristika.radky)
        )
        self.assertEqual(self._radek(hodina, "08")[1], "1")
        self.assertEqual(self._radek(hodina, "02")[1], "0")
        self.assertEqual(self._radek(organizace, "Hala A")[1], "1")

        spolecne = sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2025, 1, 1), date(2026, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_CHARAKTERISTIKA,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        self.assertEqual(self._radek(spolecne, "Výrobní prostory")[1], "1")
        self.assertEqual(self._radek(spolecne, "výrobní hala")[1], "1")

    def test_delka_zamestnani_cte_uzivatelske_nastaveni(self) -> None:
        self.zazemi.ulozit_kategorie_delky_zamestnani(
            (self.zazemi.KategorieRozsahu("déle než rok", 12, None),)
        )
        self._create(den_vzniku_pravniho_vztahu=date(2020, 1, 1))
        analyza = self._analyza(cleneni=CLENENI_DELKA)
        self.assertEqual(self._radek(analyza, "déle než rok")[1], "1")

    def test_hodina_a_den_v_tydnu(self) -> None:
        self._create(accident_date=date(2026, 6, 15), accident_time="08:30")
        hodina = self._analyza(cleneni=CLENENI_HODINA)
        den = self._analyza(cleneni=CLENENI_DEN)
        self.assertEqual(self._radek(hodina, "08")[1], "1")
        self.assertEqual(self._radek(den, "Pondělí")[1], "1")

    def test_ukazatel_smrtelne_a_historicky_souhrn(self) -> None:
        self._create(druh_urazu=DRUH_SMRTELNY, dpn_od=None, dpn_do=None)
        self._create(osobni_cislo="2")
        analyza = self._analyza(ukazatel=UKAZATEL_SMRTELNE)
        self.assertEqual(analyza.pocet_urazu, 1)
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("souhrn")
        self.historicka.ulozit_souhrnny_udaj(
            davka_id=davka,
            rok=2025,
            pocet_celkem=4,
            pocet_bez_dpn=4,
            pocet_s_dpn=0,
            pocet_dpn_delsi_nez_3=0,
            pocet_zavaznych=0,
            pocet_smrtelnych=0,
        )
        historicka = sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_ORGANIZACE,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        self.assertEqual(historicka.pocet_urazu, 0)
        self.assertEqual(historicka.souhrny_mimo_cleneni, 4)
        self.assertIn("do kategorií se nerozdělují", historicka.informace)
        self.assertFalse(historicka.radky)

    def test_neslucitelne_ciselniky_zustanou_oddelene(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("starsi ciselnik")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2025,
            datum_vzniku=date(2025, 3, 10),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            dpn_stav="Ano",
            dpn_od=date(2025, 3, 11),
            dpn_do=date(2025, 3, 20),
            zdroj_urazu="12 Stroje",
            klasifikace_zdroju="starší číselník zdrojů",
        )
        analyza = sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_ZDROJ,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        self.assertEqual(analyza.radky[0][0], "12 Stroje [starší číselník zdrojů]")

    def test_historicky_a_soucasny_ciselnik_zustanou_oddelene(self) -> None:
        self._create(zdroj_urazu="12 Stroje")
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("starsi ciselnik")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2025,
            datum_vzniku=date(2025, 3, 10),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            dpn_stav="Ano",
            dpn_od=date(2025, 3, 11),
            dpn_do=date(2025, 3, 20),
            zdroj_urazu="12 Stroje",
            klasifikace_zdroju="starší číselník zdrojů",
        )
        analyza = sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2025, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_ZDROJ,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        kategorie = [radek[0] for radek in analyza.radky]
        self.assertIn(f"12 Stroje [{KLASIFIKACE_KNIHY_ZDROJU}]", kategorie)
        self.assertIn("12 Stroje [starší číselník zdrojů]", kategorie)
        self.assertEqual(len(kategorie), 2)

    def test_nadpis_poradi_osa_kolac_a_metodika(self) -> None:
        self._create(workplace_name="Hala A")
        self._create(osobni_cislo="2", workplace_name="Hala A")
        self._create(osobni_cislo="3", workplace_name="Hala A")
        self._create(osobni_cislo="4", workplace_name="Hala A")
        self._create(osobni_cislo="5", workplace_name="Hala B", pohlavi="Žena")
        organizace = self._analyza(cleneni=CLENENI_ORGANIZACE)
        self.assertEqual(
            organizace.nazev_grafu,
            "Pracovní úrazy podle organizačního zařazení",
        )
        self.assertEqual([radek[0] for radek in organizace.radky], ["Hala A", "Hala B"])
        self.assertIn("mírou rizikovosti", organizace.informace)
        vek = self._analyza(cleneni=CLENENI_VEK)
        self.assertEqual(vek.nazev_grafu, "Pracovní úrazy podle věkových kategorií")
        self.assertNotIn("mírou rizikovosti", vek.informace)
        from moduly.statistiky.ui.grafy import GrafPrehledu

        graf = GrafPrehledu(organizace.nazev_grafu)
        graf.resize(800, 400)
        graf.nastavit_sloupce(organizace.skupiny, uplne=True)
        graf.show()
        QApplication.processEvents()
        osa_kategorii = next(
            osa
            for osa in graf.chart().axes()
            if isinstance(osa, QBarCategoryAxis)
        )
        self.assertEqual(list(osa_kategorii.categories())[-1], "Hala A")
        osa_poctu = next(
            osa for osa in graf.chart().axes() if isinstance(osa, QValueAxis)
        )
        self.assertEqual(osa_poctu.tickInterval(), 1)
        self.assertEqual(osa_poctu.labelFormat(), "%d")
        rada = graf.chart().series()[0]
        x4 = graf.chart().mapToPosition(QPointF(4, 0), rada).x()
        x5 = graf.chart().mapToPosition(QPointF(5, 0), rada).x()
        self.assertGreater(x5, x4)
        kombinace = GrafPrehledu("kombinace")
        kombinace.resize(800, 400)
        kombinace.nastavit_skupiny_rad(
            (("Hala A", (("Muž", 4), ("Žena", 0))), ("Hala B", (("Žena", 1),)))
        )
        kombinace.show()
        QApplication.processEvents()
        osa_kombinace = next(
            osa
            for osa in kombinace.chart().axes()
            if isinstance(osa, QValueAxis)
        )
        self.assertEqual(osa_kombinace.max(), 5)
        self.assertEqual(osa_kombinace.tickInterval(), 1)
        kombinace.nastavit_skupiny_rad(
            (
                ("Hala A", (("Žena", 3), ("Muž", 1))),
                ("Hala B", (("Muž", 5), ("Žena", 1))),
            )
        )
        QApplication.processEvents()
        rada_skupin = kombinace.chart().series()[0]
        self.assertEqual(
            [sada.label() for sada in rada_skupin.barSets()],
            ["Žena", "Muž"],
        )
        self.assertTrue(kombinace.chart().legend().reverseMarkers())
        self.assertEqual(
            rada_skupin.barSets()[-1].color().name(),
            "#1d4ed8",
        )
        obrazek = kombinace.grab().toImage()
        plot = kombinace.chart().plotArea()
        radky = []
        for y in range(int(plot.top()), int(plot.bottom()) + 1):
            pocty = {}
            for x in range(int(plot.left()) + 2, int(plot.left()) + 40):
                barva = obrazek.pixelColor(x, y)
                if barva.name() in {"#1d4ed8", "#b45309"}:
                    pocty[barva.name()] = pocty.get(barva.name(), 0) + 1
            if pocty:
                radky.append((y, max(pocty, key=pocty.get)))
        shluky = []
        for y, barva in radky:
            if not shluky or y > shluky[-1][-1][0] + 1:
                shluky.append([(y, barva)])
            else:
                shluky[-1].append((y, barva))
        horni_barvy = [shluk[len(shluk) // 2][1] for shluk in shluky]
        self.assertGreaterEqual(len(horni_barvy), 2)
        self.assertEqual(horni_barvy[0], "#1d4ed8")
        self.assertEqual(horni_barvy[1], "#b45309")
        self.assertEqual(horni_barvy[2], "#1d4ed8")
        legendarni = []
        y_legendy = int(kombinace.chart().legend().geometry().center().y())
        for x in range(obrazek.width()):
            barva = obrazek.pixelColor(x, y_legendy).name()
            if barva in {"#1d4ed8", "#b45309"} and (
                not legendarni or legendarni[-1] != barva
            ):
                legendarni.append(barva)
        self.assertGreaterEqual(len(legendarni), 2)
        self.assertEqual(legendarni[0], "#1d4ed8")
        self.assertEqual(legendarni[1], "#b45309")
        kolac = GrafPrehledu("kolac")
        kolac.resize(640, 360)
        kolac.nastavit_kolac((("Muž", 4), ("Žena", 1)))
        kolac.show()
        QApplication.processEvents()
        rada_kolace = next(
            rada for rada in kolac.chart().series() if isinstance(rada, QPieSeries)
        )
        self.assertLessEqual(rada_kolace.pieSize(), 0.75)
        popisky = [
            item.text()
            for item in kolac.chart().childItems()
            if isinstance(item, QGraphicsSimpleTextItem)
        ]
        self.assertTrue(any("%" in text for text in popisky))
        graf.deleteLater()
        kombinace.deleteLater()
        kolac.deleteLater()

    def test_zalozka_graf_tabulka_a_maximalizace(self) -> None:
        self._create()
        self._create(osobni_cislo="2", pohlavi="Žena", workplace_name="Hala B")
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 12, 19))
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Analýzy úrazovosti"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        panel = page.analyzy
        self.assertTrue(panel.graf.isVisible())
        self.assertGreater(panel.tabulka.rowCount(), 0)
        self.assertLessEqual(panel.graf.maximumHeight(), 480)
        self.assertEqual(
            panel.graf._nadpis,
            "Pracovní úrazy podle organizačního zařazení",
        )
        self.assertEqual(
            panel.tabulka.item(0, 0).toolTip(),
            panel.tabulka.item(0, 0).text(),
        )
        panel.cleneni.setCurrentIndex(panel.cleneni.findData(CLENENI_POHLAVI))
        panel.zobrazeni.setCurrentIndex(panel.zobrazeni.findData(ZOBRAZENI_KOLAC))
        QApplication.processEvents()
        self.assertTrue(
            any(isinstance(rada, QPieSeries) for rada in panel.graf.chart().series())
        )
        panel.cleneni.setCurrentIndex(panel.cleneni.findData(CLENENI_ZDROJ))
        QApplication.processEvents()
        self.assertEqual(panel.zobrazeni.findData(ZOBRAZENI_KOLAC), -1)
        panel.zobrazeni.setCurrentIndex(panel.zobrazeni.findData(ZOBRAZENI_KOMBINACE))
        QApplication.processEvents()
        self.assertTrue(panel.druhe_cleneni.isVisible())
        self.assertGreater(panel.tabulka.columnCount(), 5)
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(panel.graf)
        QApplication.processEvents()
        self.assertIsNot(okno.graf, panel.graf)
        okno.close()
        scroll.deleteLater()
        page.deleteLater()
