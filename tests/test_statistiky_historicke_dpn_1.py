"""Historická DPN bez data, známé minimum a úplnost po ukazatelích."""

from __future__ import annotations

import importlib
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from moduly.statistiky.jadro.ltif import spocitat_ltif
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    SledovaneObdobi,
    SouhrnnyStatistickyUdaj,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA, spocitat_podle_profilu
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_DELKA_DPN,
    DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    spocitat_zakladni_ukazatele,
)
from moduly.statistiky.jadro.souhrny import doplnit_vysledek_souhrny, sestavit_prispevek_souhrnu
from moduly.statistiky.jadro.vypocet import (
    klasifikovat_pracovni_uraz,
    spocitat_absolutni_ukazatele,
)

ROK_2018 = SledovaneObdobi(date(2018, 1, 1), date(2018, 12, 31))
ROZHODNY = date(2018, 12, 31)
KIND_NAD_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
KIND_DO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"


def _historicky(**kwargs) -> AnonymizovanyPracovniUraz:
    data = {
        "datum_vzniku": date(2018, 6, 15),
        "zdroj": ZDROJ_HISTORICKY,
        "druh_urazu": "pracovní úraz",
    }
    data.update(kwargs)
    return AnonymizovanyPracovniUraz(**data)


class HistorickaKlasifikaceDpnTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_historicke_ano_bez_data_je_uraz_s_dpn(self) -> None:
        uraz = _historicky(s_pracovni_neschopnosti=True)
        vysledek = klasifikovat_pracovni_uraz(uraz, ROK_2018, rozhodny_den=ROZHODNY)
        self.assertTrue(vysledek.s_dpn)
        self.assertFalse(vysledek.bez_dpn)
        self.assertTrue(vysledek.dpn_urceno)
        self.assertFalse(vysledek.nad_tri_urceno)
        self.assertFalse(vysledek.dpn_delsi_nez_3_kalendarni_dny)
        self.assertIsNone(uraz.dpn_od)
        self.assertIsNone(uraz.dpn_do)

    def test_znama_delka_urci_hranici_nad_tri_dny(self) -> None:
        nad = klasifikovat_pracovni_uraz(
            _historicky(s_pracovni_neschopnosti=True, znama_delka_dpn=12),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        do_tri = klasifikovat_pracovni_uraz(
            _historicky(s_pracovni_neschopnosti=True, znama_delka_dpn=3),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        self.assertTrue(nad.s_dpn)
        self.assertTrue(nad.nad_tri_urceno)
        self.assertTrue(nad.dpn_delsi_nez_3_kalendarni_dny)
        self.assertTrue(do_tri.s_dpn)
        self.assertTrue(do_tri.nad_tri_urceno)
        self.assertFalse(do_tri.dpn_delsi_nez_3_kalendarni_dny)

    def test_historicke_ne_zustane_bez_dpn(self) -> None:
        vysledek = klasifikovat_pracovni_uraz(
            _historicky(bez_pracovni_neschopnosti=True, znama_delka_dpn=0),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        self.assertTrue(vysledek.bez_dpn)
        self.assertFalse(vysledek.s_dpn)
        self.assertTrue(vysledek.dpn_urceno)
        self.assertTrue(vysledek.nad_tri_urceno)

    def test_potvrzene_nad_tri_bez_delky_neurcuje_dny(self) -> None:
        uraz = _historicky(s_pracovni_neschopnosti=True, dpn_delsi_nez_3=True)
        vysledek = klasifikovat_pracovni_uraz(uraz, ROK_2018, rozhodny_den=ROZHODNY)
        self.assertTrue(vysledek.s_dpn)
        self.assertTrue(vysledek.dpn_urceno)
        self.assertTrue(vysledek.nad_tri_urceno)
        self.assertTrue(vysledek.dpn_delsi_nez_3_kalendarni_dny)
        self.assertIsNone(vysledek.delka_dpn_k_rozhodnemu_dni)
        self.assertIsNone(uraz.znama_delka_dpn)
        absolutni = spocitat_absolutni_ukazatele(
            (uraz,),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(absolutni.dpn_delsi_nez_3_kalendarni_dny, 1)
        self.assertTrue(absolutni.nad_tri_uplny)
        profil = spocitat_podle_profilu(
            (uraz,),
            ROK_2018,
            (),
            rozhodny_den=ROZHODNY,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(profil.metodicke_dny.hodnota, 0)
        self.assertNotEqual(profil.metodicke_dny.stav, "uplny")
        ltif = spocitat_ltif(
            (uraz,),
            ROK_2018,
            (MesicniStatistickyVstup(2018, 6, 100, 10_000),),
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(ltif.ltifr_b.citatel, 1)
        self.assertTrue(ltif.ltifr_b.citatel_uplny)

        ne = klasifikovat_pracovni_uraz(
            _historicky(s_pracovni_neschopnosti=True, dpn_delsi_nez_3=False),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        self.assertTrue(ne.s_dpn)
        self.assertTrue(ne.nad_tri_urceno)
        self.assertFalse(ne.dpn_delsi_nez_3_kalendarni_dny)

    def test_ziva_klasifikace_zustava_podle_intervalu_a_druhu(self) -> None:
        bez_data = klasifikovat_pracovni_uraz(
            AnonymizovanyPracovniUraz(
                datum_vzniku=date(2018, 6, 15),
                zdroj=ZDROJ_KNIHA_URAZU,
                druh_urazu=KIND_DO_3,
            ),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        s_intervalem = klasifikovat_pracovni_uraz(
            AnonymizovanyPracovniUraz(
                datum_vzniku=date(2018, 6, 15),
                zdroj=ZDROJ_KNIHA_URAZU,
                druh_urazu=KIND_NAD_3,
                dpn_od=date(2018, 6, 16),
                dpn_do=date(2018, 6, 20),
            ),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        kniha_s_priznakem = klasifikovat_pracovni_uraz(
            AnonymizovanyPracovniUraz(
                datum_vzniku=date(2018, 6, 15),
                zdroj=ZDROJ_KNIHA_URAZU,
                druh_urazu=KIND_DO_3,
                dpn_delsi_nez_3=True,
            ),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        self.assertTrue(bez_data.bez_dpn)
        self.assertFalse(bez_data.s_dpn)
        self.assertTrue(s_intervalem.s_dpn)
        self.assertTrue(s_intervalem.dpn_delsi_nez_3_kalendarni_dny)
        self.assertTrue(kniha_s_priznakem.bez_dpn)
        self.assertFalse(kniha_s_priznakem.s_dpn)
        self.assertFalse(kniha_s_priznakem.dpn_delsi_nez_3_kalendarni_dny)

    def test_souhrn_nad_tri_je_dolni_hranici_poctu_s_dpn(self) -> None:
        souhrn = SouhrnnyStatistickyUdaj(
            rok=2018,
            pocet_celkem=5,
            pocet_s_dpn=None,
            pocet_dpn_delsi_nez_3=3,
        )
        prispevek = sestavit_prispevek_souhrnu(
            (souhrn,),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(prispevek.pocet_s_dpn, 3)
        self.assertFalse(prispevek.s_dpn_uplny)
        self.assertEqual(prispevek.pocet_dpn_delsi_nez_3, 3)
        self.assertTrue(prispevek.nad_tri_uplny)
        prazdny = spocitat_podle_profilu(
            (),
            ROK_2018,
            (),
            rozhodny_den=ROZHODNY,
            profil=STANDARDNI_STATISTIKA,
        )
        vysledek, _prispevek = doplnit_vysledek_souhrny(
            prazdny,
            (souhrn,),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(vysledek.zakladni.absolutni.s_dpn, 3)
        self.assertFalse(vysledek.zakladni.absolutni.s_dpn_uplny)
        self.assertEqual(vysledek.zakladni.absolutni.dpn_delsi_nez_3_kalendarni_dny, 3)

    def test_neuplny_pocet_s_dpn_neni_skutecna_nula(self) -> None:
        vysledek = spocitat_absolutni_ukazatele(
            (_historicky(s_pracovni_neschopnosti=True),),
            ROK_2018,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(vysledek.s_dpn, 1)
        self.assertTrue(vysledek.s_dpn_uplny)
        self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 0)
        self.assertFalse(vysledek.nad_tri_uplny)

    def test_chybejici_delka_dela_cetnost_a_ltifr_b_neuplne(self) -> None:
        uraz = _historicky(s_pracovni_neschopnosti=True)
        vstupy = (MesicniStatistickyVstup(2018, 6, 100, 10_000),)
        zaklad = spocitat_zakladni_ukazatele(
            (uraz,),
            SledovaneObdobi(date(2018, 6, 1), date(2018, 6, 30)),
            vstupy,
            rozhodny_den=date(2018, 6, 30),
        )
        self.assertEqual(zaklad.cetnost_s_dpn.hodnota, 1)
        self.assertTrue(zaklad.cetnost_s_dpn.uplny)
        self.assertFalse(zaklad.cetnost_dpn_delsi_nez_3.uplny)
        self.assertEqual(zaklad.cetnost_dpn_delsi_nez_3.duvod, DUVOD_CHYBEJICI_DELKA_DPN)
        self.assertNotEqual(
            zaklad.cetnost_dpn_delsi_nez_3.duvod,
            DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
        )
        ltif = spocitat_ltif(
            (uraz,),
            SledovaneObdobi(date(2018, 6, 1), date(2018, 6, 30)),
            vstupy,
            rozhodny_den=date(2018, 6, 30),
        )
        self.assertEqual(ltif.ltifr_b.citatel, 0)
        self.assertFalse(ltif.ltifr_b.citatel_uplny)
        self.assertFalse(ltif.ltifr_b.uplny)
        self.assertEqual(ltif.ltifr_b.duvod, DUVOD_CHYBEJICI_DELKA_DPN)

    def test_metodicke_dny_bez_pouzitelne_delky_nejsou_skutecna_nula(self) -> None:
        uraz = _historicky(s_pracovni_neschopnosti=True, znama_delka_dpn=12)
        vysledek = spocitat_podle_profilu(
            (uraz,),
            ROK_2018,
            (),
            rozhodny_den=ROZHODNY,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(vysledek.metodicke_dny.hodnota, 0)
        self.assertNotEqual(vysledek.metodicke_dny.stav, "uplny")
        self.assertTrue(vysledek.metodicke_dny.duvod)


class HistorickeDpnPrehledTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-historicke-dpn-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.database.session as session_module
        import core.services.storage_service as storage_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.session = session_module
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.statistiky.sluzby.casove_analyzy as casove
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.prehled as prehled
        import moduly.statistiky.sluzby.spolecne_vyhodnoceni as sluzba
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi

        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(sluzba)
        importlib.reload(prehled)
        importlib.reload(casove)
        self.historicka = historicka
        self.zazemi = zazemi
        self.sluzba = sluzba
        self.prehled = prehled
        self.casove = casove

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_prehled_a_casova_analyza_ukazou_zname_minimum(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2019, 1, 1))
        davka = self.historicka.zalozit_davku("dpn")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            mesic_vzniku=6,
            dpn_stav="Ne",
            znama_delka_dpn=0,
        )
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            mesic_vzniku=7,
            dpn_stav="Ano",
            znama_delka_dpn=12,
        )
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            mesic_vzniku=8,
            dpn_stav="Ano",
        )
        self.historicka.ulozit_souhrnny_udaj(
            davka_id=davka,
            rok=2017,
            mesic=1,
            pocet_celkem=4,
            pocet_dpn_delsi_nez_3=2,
        )
        obdobi = SledovaneObdobi(date(2017, 1, 1), date(2018, 12, 31))
        prehled = self.prehled.sestavit_souhrnny_prehled(
            obdobi,
            rozhodny_den=date(2019, 1, 2),
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
        )
        karty = {karta.nazev: karta for karta in prehled.karty}
        self.assertEqual(karty["Pracovní úrazy celkem"].hodnota, "7")
        self.assertEqual(karty["Pracovní úrazy celkem"].stav, "uplny")
        self.assertEqual(karty["Bez DPN"].hodnota, "nejméně 1")
        self.assertEqual(karty["Bez DPN"].stav, "neuplny")
        self.assertEqual(karty["S DPN"].hodnota, "nejméně 4")
        self.assertEqual(karty["S DPN"].stav, "neuplny")
        self.assertEqual(karty["S DPN delší než 3 dny"].hodnota, "nejméně 3")
        self.assertEqual(karty["S DPN delší než 3 dny"].stav, "neuplny")
        analyza = self.casove.sestavit_casovou_analyzu(
            obdobi,
            rozhodny_den=date(2019, 1, 2),
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=self.casove.CLENENI_ROCNI,
            ukazatel=self.casove.UKAZATEL_S_DPN,
            zobrazeni=self.casove.ZOBRAZENI_VYVOJ,
        )
        hodnoty = {bod.popisek: (bod.hodnota, bod.stav, bod.dolni_hranice) for bod in analyza.rady[0].body}
        self.assertEqual(hodnoty["2017"], (2, "neuplny", True))
        self.assertEqual(hodnoty["2018"], (2, "uplny", False))
        self.assertIn("nejméně 2", analyza.radky[0][2])
        dny = prehled.dalsi[5]
        self.assertNotEqual(dny.hodnota, "0")


class HistorickeDpnRoky2024Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-historicke-dpn-2024-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.database.session as session_module
        import core.services.storage_service as storage_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.session = session_module
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.statistiky.sluzby.analyzy_urazovosti as analyzy
        import moduly.statistiky.sluzby.casove_analyzy as casove
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.prehled as prehled
        import moduly.statistiky.sluzby.spolecne_vyhodnoceni as sluzba
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi

        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(sluzba)
        importlib.reload(prehled)
        importlib.reload(casove)
        importlib.reload(analyzy)
        importlib.reload(export)
        self.historicka = historicka
        self.zazemi = zazemi
        self.sluzba = sluzba
        self.prehled = prehled
        self.casove = casove
        self.analyzy = analyzy
        self.export = export

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _pripravit(self, *, se_vstupy: bool) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2025, 1, 1))
        davka = self.historicka.zalozit_davku("2024")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2024,
            mesic_vzniku=1,
            dpn_stav="Ne",
            znama_delka_dpn=0,
        )
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2024,
            mesic_vzniku=2,
            dpn_stav="Ano",
        )
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2024,
            mesic_vzniku=7,
            dpn_stav="Ne",
            znama_delka_dpn=0,
        )
        if se_vstupy:
            for mesic in range(1, 13):
                self.historicka.ulozit_historicky_vstup(
                    davka_id=davka,
                    rok=2024,
                    mesic=mesic,
                    prumerny_pocet_zamestnancu="100",
                    odpracovane_hodiny=10_000,
                )

    def test_nula_zustane_nulou_a_neznama_delka_zustane_minimem(self) -> None:
        self._pripravit(se_vstupy=True)
        obdobi = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
        rozhodny = date(2025, 1, 2)
        prehled = self.prehled.sestavit_souhrnny_prehled(
            obdobi,
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
        )
        karty = {karta.nazev: karta for karta in (*prehled.karty, *prehled.dalsi)}
        self.assertEqual(karty["S DPN"].hodnota, "1")
        self.assertEqual(karty["S DPN"].stav, "uplny")
        self.assertEqual(karty["S DPN delší než 3 dny"].hodnota, "nejméně 0")
        self.assertEqual(karty["S DPN delší než 3 dny"].stav, "neuplny")
        cetnost = karty["Četnost úrazů s DPN delší než 3 dny"]
        self.assertEqual(cetnost.hodnota, "nejméně 0,00")
        self.assertEqual(cetnost.stav, "neuplny")
        self.assertEqual(cetnost.duvod, DUVOD_CHYBEJICI_DELKA_DPN)
        self.assertFalse(prehled.vyhodnoceni.informace.uplne)

        pocty = self.casove.sestavit_casovou_analyzu(
            obdobi,
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=self.casove.CLENENI_MESICNI,
            ukazatel=self.casove.UKAZATEL_NAD_TRI,
            zobrazeni=self.casove.ZOBRAZENI_VYVOJ,
        )
        radky = {radek[0]: radek for radek in pocty.radky}
        self.assertEqual(radky["01/2024"][2], "0")
        self.assertEqual(radky["01/2024"][3], "Úplný")
        self.assertEqual(radky["02/2024"][2], "nejméně 0")
        self.assertEqual(radky["02/2024"][3], "Neúplný")
        self.assertEqual(radky["05/2024"][2], "Nedostupné")
        self.assertEqual(radky["07/2024"][2], "0")
        self.assertEqual(radky["07/2024"][3], "Úplný")

        kumul = self.casove.sestavit_casovou_analyzu(
            obdobi,
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=self.casove.CLENENI_MESICNI,
            ukazatel=self.casove.UKAZATEL_NAD_TRI,
            zobrazeni=self.casove.ZOBRAZENI_KUMULATIVNI,
        )
        kumul_radky = {radek[0]: radek for radek in kumul.radky}
        self.assertEqual(kumul_radky["01/2024"][2], "0")
        self.assertEqual(kumul_radky["02/2024"][2], "nejméně 0")
        self.assertEqual(kumul_radky["12/2024"][2], "nejméně 0")

        cetnosti = self.casove.sestavit_casovou_analyzu(
            obdobi,
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=self.casove.CLENENI_MESICNI,
            ukazatel=self.casove.UKAZATEL_CETNOST_NAD_TRI,
            zobrazeni=self.casove.ZOBRAZENI_VYVOJ,
        )
        cetnost_radky = {radek[0]: radek for radek in cetnosti.radky}
        self.assertEqual(cetnost_radky["01/2024"][2], "0,00")
        self.assertEqual(cetnost_radky["01/2024"][3], "Úplný")
        self.assertEqual(cetnost_radky["02/2024"][2], "nejméně 0,00")
        self.assertEqual(cetnost_radky["02/2024"][3], "Neúplný")
        self.assertEqual(cetnost_radky["05/2024"][2], "Nedostupné")
        self.assertEqual(cetnost_radky["07/2024"][2], "0,00")
        self.assertTrue(cetnosti.rady[0].body[1].dolni_hranice)
        self.assertFalse(cetnosti.rady[0].body[0].dolni_hranice)

        kumul_cetnost = self.casove.sestavit_casovou_analyzu(
            obdobi,
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=self.casove.CLENENI_MESICNI,
            ukazatel=self.casove.UKAZATEL_CETNOST_NAD_TRI,
            zobrazeni=self.casove.ZOBRAZENI_KUMULATIVNI,
        )
        kumul_cetnost_radky = {radek[0]: radek for radek in kumul_cetnost.radky}
        self.assertEqual(kumul_cetnost_radky["01/2024"][2], "0,00")
        self.assertEqual(kumul_cetnost_radky["02/2024"][2], "nejméně 0,00")
        self.assertEqual(kumul_cetnost_radky["12/2024"][2], "nejméně 0,00")

        analyza = self.analyzy.sestavit_analyzu_urazovosti(
            obdobi,
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=self.analyzy.CLENENI_MESIC,
            ukazatel=self.analyzy.UKAZATEL_NAD_TRI,
            zobrazeni=self.analyzy.ZOBRAZENI_SLOUPCE,
        )
        self.assertEqual(analyza.stav, "neuplny")
        self.assertEqual(analyza.pocet_urazu, 0)
        self.assertIn("Známé minimum je 0.", analyza.informace)
        self.assertNotIn("nejsou dostupné žádné jednotlivé úrazy", analyza.informace)

        from moduly.statistiky.jadro.export_model import (
            PREHLED_ANALYZY,
            PREHLED_CASOVE,
            PREHLED_SOUHRN,
            MistniVolbyExportu,
            VyberPrehleduExportu,
        )

        snimek = self.export.sestavit_snimek_exportu(
            zacatek=date(2024, 1, 1),
            konec=date(2024, 12, 31),
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            den_struktury=rozhodny,
            vyber=(
                VyberPrehleduExportu(PREHLED_SOUHRN),
                VyberPrehleduExportu(
                    PREHLED_CASOVE,
                    volby=MistniVolbyExportu(
                        zobrazeni=self.casove.ZOBRAZENI_VYVOJ,
                        ukazatel=self.casove.UKAZATEL_CETNOST_NAD_TRI,
                        cleneni=self.casove.CLENENI_MESICNI,
                    ),
                ),
                VyberPrehleduExportu(
                    PREHLED_ANALYZY,
                    volby=MistniVolbyExportu(
                        zobrazeni=self.analyzy.ZOBRAZENI_SLOUPCE,
                        ukazatel=self.analyzy.UKAZATEL_NAD_TRI,
                        cleneni=self.analyzy.CLENENI_MESIC,
                    ),
                ),
            ),
        )
        souhrn = next(polozka for polozka in snimek.prehledy if polozka.klic == PREHLED_SOUHRN)
        export_karty = {karta.nazev: karta.hodnota for karta in souhrn.karty}
        self.assertTrue(export_karty["S DPN delší než 3 dny"].dolni_hranice)
        self.assertEqual(export_karty["S DPN delší než 3 dny"].hodnota, 0)
        self.assertTrue(export_karty["Četnost úrazů s DPN delší než 3 dny"].dolni_hranice)
        self.assertEqual(souhrn.stav, "neuplny")
        cas = next(polozka for polozka in snimek.prehledy if polozka.klic == PREHLED_CASOVE)
        export_body = {bod.popisek: bod for bod in cas.grafy[0].rady[0].body}
        self.assertEqual(export_body["01/2024"].hodnota, 0)
        self.assertFalse(export_body["01/2024"].dolni_hranice)
        self.assertTrue(export_body["02/2024"].dolni_hranice)
        self.assertIsNone(export_body["05/2024"].hodnota)
        analyza_export = next(
            polozka for polozka in snimek.prehledy if polozka.klic == PREHLED_ANALYZY
        )
        self.assertEqual(analyza_export.stav, "neuplny")

    def test_bez_jmenovatele_neni_cetnost_zname_minimum(self) -> None:
        self._pripravit(se_vstupy=False)
        prehled = self.prehled.sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31)),
            rozhodny_den=date(2025, 1, 2),
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
        )
        cetnost = {karta.nazev: karta for karta in prehled.dalsi}[
            "Četnost úrazů s DPN delší než 3 dny"
        ]
        self.assertEqual(cetnost.hodnota, "Nedostupné")
        self.assertEqual(cetnost.stav, "nedostupny")
        self.assertNotIn("nejméně", cetnost.hodnota)

    def test_potvrzene_nad_tri_je_uplne_v_prehledu_analyze_i_exportu(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2025, 1, 1))
        davka = self.historicka.zalozit_davku("2024 nad tři")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2024,
            mesic_vzniku=2,
            dpn_stav="Ano",
            dpn_delsi_nez_3="Ano",
        )
        for mesic in range(1, 13):
            self.historicka.ulozit_historicky_vstup(
                davka_id=davka,
                rok=2024,
                mesic=mesic,
                prumerny_pocet_zamestnancu="100",
                odpracovane_hodiny=10_000,
            )
        obdobi = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
        rozhodny = date(2025, 1, 2)
        prehled = self.prehled.sestavit_souhrnny_prehled(
            obdobi,
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
        )
        karty = {karta.nazev: karta for karta in (*prehled.karty, *prehled.dalsi)}
        self.assertEqual(karty["S DPN delší než 3 dny"].hodnota, "1")
        self.assertEqual(karty["S DPN delší než 3 dny"].stav, "uplny")
        self.assertEqual(karty["Četnost úrazů s DPN delší než 3 dny"].stav, "uplny")
        self.assertNotIn("nejméně", karty["Četnost úrazů s DPN delší než 3 dny"].hodnota)
        dny = karty["Celkový počet dnů DPN"]
        self.assertNotEqual(dny.stav, "uplny")
        ulozeny = self.historicka.nacti_historicke_urazy(davka)[0]
        self.assertIsNone(ulozeny.znama_delka_dpn)

        analyza = self.analyzy.sestavit_analyzu_urazovosti(
            obdobi,
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=self.analyzy.CLENENI_MESIC,
            ukazatel=self.analyzy.UKAZATEL_NAD_TRI,
            zobrazeni=self.analyzy.ZOBRAZENI_SLOUPCE,
        )
        self.assertEqual(analyza.pocet_urazu, 1)
        self.assertEqual(analyza.stav, "uplny")

        from moduly.statistiky.jadro.export_model import (
            PREHLED_SOUHRN,
            VyberPrehleduExportu,
        )

        snimek = self.export.sestavit_snimek_exportu(
            zacatek=date(2024, 1, 1),
            konec=date(2024, 12, 31),
            rozhodny_den=rozhodny,
            rezim=self.sluzba.REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            den_struktury=rozhodny,
            vyber=(VyberPrehleduExportu(PREHLED_SOUHRN),),
        )
        souhrn = next(polozka for polozka in snimek.prehledy if polozka.klic == PREHLED_SOUHRN)
        export_karty = {karta.nazev: karta.hodnota for karta in souhrn.karty}
        self.assertEqual(export_karty["S DPN delší než 3 dny"].hodnota, 1)
        self.assertFalse(export_karty["S DPN delší než 3 dny"].dolni_hranice)
