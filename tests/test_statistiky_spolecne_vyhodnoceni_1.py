"""Společné vyhodnocení živé a historické evidence.

Čisté výpočty neotevírají databázi. Integrační část pracuje jen
v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import inspect
import shutil
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    RocniStatistickyVstup,
    SledovaneObdobi,
    SouhrnnyStatistickyUdaj,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA, spocitat_podle_profilu
from moduly.statistiky.jadro.relativni import sestavit_vstupy_obdobi
from moduly.statistiky.jadro.souhrny import doplnit_vysledek_souhrny
from moduly.statistiky.jadro.vypocet import (
    spocitat_absolutni_ukazatele,
    uraz_muze_patrit_do_obdobi,
    uraz_patri_do_obdobi,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    KLASIFIKACE_KNIHY_ZDROJU,
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
)

KIND_NAD_3 = DRUH_S_DPN_DELSI_NEZ_3
ROK_2018 = SledovaneObdobi(date(2018, 1, 1), date(2018, 12, 31))
CERVEN_2018 = SledovaneObdobi(date(2018, 6, 1), date(2018, 6, 30))
ROK_2024 = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
VICELETI = SledovaneObdobi(date(2018, 1, 1), date(2024, 12, 31))
ROZHODNY = date(2024, 12, 31)


def _mesicni_2024() -> tuple[MesicniStatistickyVstup, ...]:
    return tuple(
        MesicniStatistickyVstup(2024, mesic, Decimal("200"), 20000)
        for mesic in range(1, 13)
    )


class SpolecneJadroTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_uraz_jen_s_rokem_se_zapocte_jen_v_celem_roce(self) -> None:
        uraz = AnonymizovanyPracovniUraz(
            datum_vzniku=None,
            rok_vzniku=2018,
            zdroj=ZDROJ_HISTORICKY,
            druh_urazu=KIND_NAD_3,
            dpn_od=date(2018, 6, 2),
            dpn_do=date(2018, 6, 10),
        )
        self.assertIsNone(uraz.datum_vzniku)
        self.assertTrue(uraz_patri_do_obdobi(uraz, ROK_2018, date(2018, 12, 31)))
        self.assertFalse(uraz_patri_do_obdobi(uraz, CERVEN_2018, date(2018, 12, 31)))
        self.assertTrue(uraz_muze_patrit_do_obdobi(uraz, CERVEN_2018, date(2018, 12, 31)))
        rocni = spocitat_absolutni_ukazatele([uraz], ROK_2018, rozhodny_den=date(2018, 12, 31))
        mesicni = spocitat_absolutni_ukazatele(
            [uraz], CERVEN_2018, rozhodny_den=date(2018, 12, 31)
        )
        self.assertEqual(rocni.celkem, 1)
        self.assertEqual(mesicni.celkem, 0)

    def test_rok_bez_konce_k_rozhodnemu_dni_zustane_neurceny(self) -> None:
        uraz = AnonymizovanyPracovniUraz(
            datum_vzniku=None,
            rok_vzniku=2018,
            zdroj=ZDROJ_HISTORICKY,
        )
        self.assertFalse(uraz_patri_do_obdobi(uraz, ROK_2018, date(2018, 6, 1)))
        self.assertTrue(uraz_muze_patrit_do_obdobi(uraz, ROK_2018, date(2018, 6, 1)))
        vysledek = spocitat_absolutni_ukazatele(
            [uraz], ROK_2018, rozhodny_den=date(2018, 6, 1)
        )
        self.assertEqual(vysledek.celkem, 0)

    def test_rocni_vstup_se_nerozdeli_do_mesicu(self) -> None:
        rocni = (RocniStatistickyVstup(2018, Decimal("100"), 180000),)
        cely_rok = sestavit_vstupy_obdobi(ROK_2018, (), rocni)
        self.assertEqual(cely_rok.prumerny_pocet_zamestnancu.hodnota, Decimal("100"))
        self.assertEqual(cely_rok.odpracovane_hodiny.hodnota, 180000)
        self.assertEqual(cely_rok.chybejici_mesice, ())
        mesic = sestavit_vstupy_obdobi(CERVEN_2018, (), rocni)
        self.assertFalse(mesic.prumerny_pocet_zamestnancu.dostupny)
        self.assertIsNone(mesic.prumerny_pocet_zamestnancu.hodnota)
        self.assertFalse(mesic.odpracovane_hodiny.dostupny)
        self.assertIsNone(mesic.odpracovane_hodiny.hodnota)

    def test_rocni_souhrn_se_nezapocte_v_mesici_a_chybejici_udaj_neni_nula(self) -> None:
        souhrn = SouhrnnyStatistickyUdaj(
            rok=2018,
            pocet_celkem=4,
            pocet_s_dpn=None,
            pocet_bez_dpn=1,
            dny_dpn=20,
        )
        prazdny = spocitat_podle_profilu(
            (),
            ROK_2018,
            (),
            rozhodny_den=date(2018, 12, 31),
            profil=STANDARDNI_STATISTIKA,
            rocni_vstupy=(RocniStatistickyVstup(2018, Decimal("100"), 180000),),
        )
        rocni, prispevek = doplnit_vysledek_souhrny(
            prazdny,
            (souhrn,),
            ROK_2018,
            rozhodny_den=date(2018, 12, 31),
        )
        self.assertEqual(rocni.zakladni.absolutni.celkem, 4)
        self.assertEqual(prispevek.pocet_s_dpn, 0)
        self.assertFalse(prispevek.s_dpn_uplny)
        self.assertFalse(rocni.zakladni.cetnost_s_dpn.uplny)
        mesicni_zaklad = spocitat_podle_profilu(
            (),
            CERVEN_2018,
            (),
            rozhodny_den=date(2018, 12, 31),
            profil=STANDARDNI_STATISTIKA,
            rocni_vstupy=(RocniStatistickyVstup(2018, Decimal("100"), 180000),),
        )
        mesicni, mesicni_prispevek = doplnit_vysledek_souhrny(
            mesicni_zaklad,
            (souhrn,),
            CERVEN_2018,
            rozhodny_den=date(2018, 12, 31),
        )
        self.assertEqual(mesicni.zakladni.absolutni.celkem, 0)
        self.assertEqual(mesicni_prispevek.zapoctene, 0)
        self.assertEqual(mesicni_prispevek.neurcene, 1)

    def test_cetnost_pouzije_spolecny_citatel_a_jmenovatel(self) -> None:
        historicky = AnonymizovanyPracovniUraz(
            datum_vzniku=date(2018, 3, 1),
            zdroj=ZDROJ_HISTORICKY,
            druh_urazu=KIND_NAD_3,
            dpn_od=date(2018, 3, 2),
            dpn_do=date(2018, 3, 8),
        )
        zivy = AnonymizovanyPracovniUraz(
            datum_vzniku=date(2024, 6, 15),
            druh_urazu=KIND_NAD_3,
            dpn_od=date(2024, 6, 16),
            dpn_do=date(2024, 6, 20),
        )
        rocni = tuple(
            RocniStatistickyVstup(rok, Decimal("100"), 180000) for rok in range(2018, 2024)
        )
        vysledek = spocitat_podle_profilu(
            (historicky, zivy),
            VICELETI,
            _mesicni_2024(),
            rozhodny_den=ROZHODNY,
            profil=STANDARDNI_STATISTIKA,
            rocni_vstupy=rocni,
        )
        dny_2018_2023 = (date(2023, 12, 31) - date(2018, 1, 1)).days + 1
        dny_2024 = 366
        prumer = (
            Decimal("100") * dny_2018_2023 + Decimal("200") * dny_2024
        ) / Decimal(dny_2018_2023 + dny_2024)
        self.assertEqual(vysledek.zakladni.absolutni.celkem, 2)
        self.assertEqual(vysledek.zakladni.vstupy.prumerny_pocet_zamestnancu.hodnota, prumer)
        self.assertEqual(
            vysledek.zakladni.cetnost_vsech.hodnota,
            Decimal(2) * Decimal(100) / prumer,
        )
        jen_2018 = spocitat_podle_profilu(
            (historicky,),
            ROK_2018,
            (),
            rozhodny_den=ROZHODNY,
            profil=STANDARDNI_STATISTIKA,
            rocni_vstupy=(RocniStatistickyVstup(2018, Decimal("100"), 180000),),
        )
        jen_2024 = spocitat_podle_profilu(
            (zivy,),
            ROK_2024,
            _mesicni_2024(),
            rozhodny_den=ROZHODNY,
            profil=STANDARDNI_STATISTIKA,
        )
        prumer_dilcich = (
            jen_2018.zakladni.cetnost_vsech.hodnota + jen_2024.zakladni.cetnost_vsech.hodnota
        ) / Decimal(2)
        self.assertNotEqual(vysledek.zakladni.cetnost_vsech.hodnota, prumer_dilcich)


class SpolecneVyhodnoceniTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-spolecne-"))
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
        import moduly.statistiky.sluzby.ziva_evidence as ziva
        import moduly.statistiky.sluzby.spolecne_vyhodnoceni as sluzba

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(ziva)
        importlib.reload(sluzba)
        self.accident_service = accident_module.accident_service
        self.historicka = historicka
        self.zazemi = zazemi
        self.sluzba = sluzba

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": "12345",
            "telefon_email": "777111222 jan@example.test",
            "adresa_pobytu": "Ulice 1",
            "zdravotni_pojistovna": "Pojišťovna",
            "svedci": "Svědek",
            "accident_date": date(2024, 6, 15),
            "druh_urazu": KIND_NAD_3,
            "dpn_od": date(2024, 6, 16),
            "dpn_do": date(2024, 6, 20),
            "zdroj_urazu": "Stroj",
            "pricina_urazu": "Uklouznutí",
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=ROZHODNY,
        ):
            return self.accident_service.create_accident(**data)

    def _pripravit_vicelete(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2024, 1, 1))
        davka = self.historicka.zalozit_davku("archiv")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            druh_urazu=KIND_NAD_3,
            dpn_stav="Ne",
            zdroj_urazu="12",
            klasifikace_zdroju="starší číselník zdrojů",
            pricina_urazu="31",
            klasifikace_pricin="starší číselník příčin",
        )
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2017,
            mesic_vzniku=5,
            datum_vzniku=date(2017, 5, 4),
            druh_urazu=KIND_NAD_3,
            dpn_stav="Ano",
            dpn_od=date(2017, 5, 5),
            dpn_do=date(2017, 5, 12),
            zdroj_urazu="12",
            klasifikace_zdroju="starší číselník zdrojů",
            pricina_urazu="31",
            klasifikace_pricin="starší číselník příčin",
        )
        for rok in range(2017, 2024):
            self.historicka.ulozit_historicky_vstup(
                davka_id=davka,
                rok=rok,
                prumerny_pocet_zamestnancu="100",
                odpracovane_hodiny=180000,
            )
        for mesic in range(1, 13):
            self.zazemi.ulozit_mesicni_vstup(
                2024,
                mesic,
                prumerny_pocet_zamestnancu="200",
                odpracovane_hodiny=20000,
            )
        self._create()

    def test_sluzba_je_bez_ui_a_pouziva_existujici_jadro(self) -> None:
        zdroj = inspect.getsource(self.sluzba)
        self.assertNotIn("PySide", zdroj)
        self.assertIn("spocitat_podle_profilu", zdroj)
        self.assertIn("doplnit_vysledek_souhrny", zdroj)

    def test_tri_rezimy_a_hranice_zive_evidence(self) -> None:
        self._pripravit_vicelete()
        self._create(accident_date=date(2023, 4, 2), dpn_od=date(2023, 4, 3), dpn_do=date(2023, 4, 10))
        obdobi = SledovaneObdobi(date(2017, 1, 1), date(2024, 12, 31))
        ziva = self.sluzba.spocitat_spolecne_vyhodnoceni(
            obdobi, rozhodny_den=ROZHODNY, rezim=REZIM_ZIVA
        )
        historicka = self.sluzba.spocitat_spolecne_vyhodnoceni(
            obdobi, rozhodny_den=ROZHODNY, rezim=REZIM_HISTORICKA
        )
        spolecna = self.sluzba.spocitat_spolecne_vyhodnoceni(
            obdobi, rozhodny_den=ROZHODNY, rezim=REZIM_SPOLECNA
        )
        self.assertEqual(ziva.podle_profilu.zakladni.absolutni.celkem, 1)
        self.assertEqual(historicka.podle_profilu.zakladni.absolutni.celkem, 3)
        self.assertEqual(spolecna.podle_profilu.zakladni.absolutni.celkem, 4)
        self.assertTrue(all(uraz.datum_vzniku != date(2018, 1, 1) for uraz in spolecna.jednotlive_urazy))
        self.assertEqual(
            sum(1 for uraz in spolecna.jednotlive_urazy if uraz.datum_vzniku is None),
            1,
        )

    def test_vicelety_prehled_neslucuje_klasifikace_a_neprumeruje_cetnosti(self) -> None:
        self._pripravit_vicelete()
        obdobi = SledovaneObdobi(date(2017, 1, 1), date(2024, 12, 31))
        vysledek = self.sluzba.spocitat_spolecne_vyhodnoceni(
            obdobi, rozhodny_den=ROZHODNY, rezim=REZIM_SPOLECNA
        )
        self.assertEqual(vysledek.podle_profilu.zakladni.absolutni.celkem, 3)
        nazvy_zdroju = {skupina.klasifikace for skupina in vysledek.zdroje}
        self.assertIn("starší číselník zdrojů", nazvy_zdroju)
        self.assertIn(KLASIFIKACE_KNIHY_ZDROJU, nazvy_zdroju)
        starsi = next(
            skupina for skupina in vysledek.zdroje if skupina.klasifikace == "starší číselník zdrojů"
        )
        kniha = next(
            skupina for skupina in vysledek.zdroje if skupina.klasifikace == KLASIFIKACE_KNIHY_ZDROJU
        )
        self.assertEqual(starsi.pocty, (("12", 2),))
        self.assertEqual(kniha.pocty, (("Stroj", 1),))
        dny_historie = (date(2023, 12, 31) - date(2017, 1, 1)).days + 1
        dny_2024 = 366
        prumer = (
            Decimal("100") * dny_historie + Decimal("200") * dny_2024
        ) / Decimal(dny_historie + dny_2024)
        self.assertEqual(
            vysledek.podle_profilu.zakladni.vstupy.prumerny_pocet_zamestnancu.hodnota,
            prumer,
        )
        self.assertEqual(
            vysledek.podle_profilu.zakladni.cetnost_vsech.hodnota,
            Decimal(3) * Decimal(100) / prumer,
        )
        self.assertTrue(vysledek.informace.dostupne)

    def test_mesicni_pohled_nezapocte_rocni_udaje_a_neuplne_zustanou_neuplne(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2024, 1, 1))
        davka = self.historicka.zalozit_davku("souhrn")
        self.historicka.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2018)
        self.historicka.ulozit_souhrnny_udaj(
            davka_id=davka,
            rok=2016,
            pocet_celkem=0,
            pocet_s_dpn=None,
        )
        self.historicka.ulozit_historicky_vstup(
            davka_id=davka,
            rok=2018,
            prumerny_pocet_zamestnancu="90",
            odpracovane_hodiny=0,
        )
        cerven = self.sluzba.spocitat_spolecne_vyhodnoceni(
            CERVEN_2018, rozhodny_den=ROZHODNY, rezim=REZIM_HISTORICKA
        )
        self.assertEqual(cerven.podle_profilu.zakladni.absolutni.celkem, 0)
        self.assertEqual(cerven.informace.neurcene_urazy, 1)
        self.assertFalse(cerven.informace.uplne)
        self.assertFalse(
            cerven.podle_profilu.zakladni.vstupy.prumerny_pocet_zamestnancu.dostupny
        )
        rok_2016 = self.sluzba.spocitat_spolecne_vyhodnoceni(
            SledovaneObdobi(date(2016, 1, 1), date(2016, 12, 31)),
            rozhodny_den=ROZHODNY,
            rezim=REZIM_HISTORICKA,
        )
        self.assertEqual(rok_2016.podle_profilu.zakladni.absolutni.celkem, 0)
        self.assertEqual(rok_2016.prispevek_souhrnu.zapoctene, 1)
        self.assertFalse(rok_2016.prispevek_souhrnu.s_dpn_uplny)
        self.assertFalse(rok_2016.informace.uplne)
        self.assertEqual(rok_2016.informace.zapoctene_jednotlive_urazy, 0)
        self.assertEqual(len(rok_2016.jednotlive_urazy), 1)
        self.assertIsNone(rok_2016.jednotlive_urazy[0].datum_vzniku)

    def test_rozhodny_den_omezi_historicky_rok(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2024, 1, 1))
        davka = self.historicka.zalozit_davku("rok")
        self.historicka.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2018)
        vysledek = self.sluzba.spocitat_spolecne_vyhodnoceni(
            ROK_2018,
            rozhodny_den=date(2018, 6, 15),
            rezim=REZIM_HISTORICKA,
        )
        self.assertEqual(vysledek.podle_profilu.zakladni.absolutni.celkem, 0)
        self.assertEqual(vysledek.informace.neurcene_urazy, 1)
        self.assertFalse(vysledek.informace.uplne)
