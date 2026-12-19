"""Opakovaná období DPN jednoho pracovního úrazu ve výpočetním jádře."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from moduly.statistiky.jadro.dny_dpn import STAV_PRUBEZNY, STAV_UPLNY, spocitat_dny_dpn
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.ltif import spocitat_ltif
from moduly.statistiky.jadro.modely import (
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    ObdobiDpn,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.profil import StatistickyProfil, spocitat_podle_profilu
from moduly.statistiky.jadro.relativni import spocitat_zakladni_ukazatele
from moduly.statistiky.jadro.vypocet import klasifikovat_pracovni_uraz, spocitat_absolutni_ukazatele

ROK = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
KVETEN = SledovaneObdobi(date(2024, 5, 1), date(2024, 5, 31))
KONEC = date(2024, 12, 31)
V_KVETNU = date(2024, 5, 10)


def _vstupy() -> tuple[MesicniStatistickyVstup, ...]:
    return tuple(
        MesicniStatistickyVstup(2024, mesic, Decimal("100"), 1000)
        for mesic in range(1, 13)
    )


def _kontrolni(**kwargs) -> AnonymizovanyPracovniUraz:
    data = {
        "datum_vzniku": date(2024, 3, 1),
        "dpn_od": date(2024, 3, 1),
        "dpn_do": date(2024, 3, 10),
        "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
        "zdroj": ZDROJ_KNIHA_URAZU,
        "dalsi_obdobi_dpn": (
            ObdobiDpn(date(2024, 4, 1), date(2024, 4, 10)),
            ObdobiDpn(date(2024, 5, 1), date(2024, 5, 20)),
        ),
    }
    data.update(kwargs)
    return AnonymizovanyPracovniUraz(**data)


class OpakovanaDpnTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_tri_obdobi_daji_40_dnu_a_jeden_uraz(self) -> None:
        uraz = _kontrolni()
        klasifikace = klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=KONEC)
        absolutni = spocitat_absolutni_ukazatele((uraz,), ROK, rozhodny_den=KONEC)
        zakladni = spocitat_zakladni_ukazatele((uraz,), ROK, _vstupy(), rozhodny_den=KONEC)
        dny = spocitat_dny_dpn((uraz,), ROK, rozhodny_den=KONEC)
        ltif = spocitat_ltif((uraz,), ROK, _vstupy(), rozhodny_den=KONEC)
        profil = spocitat_podle_profilu(
            (uraz,),
            ROK,
            _vstupy(),
            rozhodny_den=KONEC,
            profil=StatistickyProfil("kontrola", "Kontrola"),
        )

        self.assertEqual(klasifikace.delka_dpn_k_rozhodnemu_dni, 40)
        self.assertEqual(klasifikace.celkova_delka_ukoncene_dpn, 40)
        self.assertTrue(klasifikace.s_dpn)
        self.assertTrue(klasifikace.dpn_delsi_nez_3_kalendarni_dny)
        self.assertEqual(absolutni.celkem, 1)
        self.assertEqual(absolutni.s_dpn, 1)
        self.assertEqual(absolutni.dpn_delsi_nez_3_kalendarni_dny, 1)
        self.assertEqual(zakladni.prumerna_delka_ukoncene_dpn.hodnota, Decimal(40))
        self.assertEqual(dny.ve_sledovanem_obdobi.hodnota, 40)
        self.assertEqual(dny.podle_vzniku_urazu.hodnota, 40)
        self.assertEqual(dny.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(ltif.ltifr_a.citatel, 1)
        self.assertEqual(ltif.ltifr_b.citatel, 1)
        self.assertEqual(ltif.ltisr_a.citatel, 40)
        self.assertEqual(ltif.ltisr_b.citatel, 40)
        self.assertEqual(profil.metodicke_dny.hodnota, 40)
        self.assertEqual(profil.ltisr.citatel, 40)
        self.assertEqual(profil.zakladni.absolutni.celkem, 1)

    def test_k_10_kvetnu_je_30_dnu_a_pripad_probiha(self) -> None:
        uraz = _kontrolni()
        klasifikace = klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=V_KVETNU)
        zakladni = spocitat_zakladni_ukazatele(
            (uraz,), ROK, _vstupy(), rozhodny_den=V_KVETNU
        )
        dny = spocitat_dny_dpn((uraz,), ROK, rozhodny_den=V_KVETNU)

        self.assertEqual(klasifikace.delka_dpn_k_rozhodnemu_dni, 30)
        self.assertEqual(klasifikace.celkova_delka_ukoncene_dpn, 40)
        self.assertIsNone(zakladni.prumerna_delka_ukoncene_dpn.hodnota)
        self.assertEqual(zakladni.pocet_probihajici_dpn.hodnota, 1)
        self.assertEqual(dny.ve_sledovanem_obdobi.hodnota, 30)
        self.assertEqual(dny.podle_vzniku_urazu.hodnota, 30)
        self.assertEqual(dny.ve_sledovanem_obdobi.stav, STAV_PRUBEZNY)
        self.assertEqual(dny.podle_vzniku_urazu.stav, STAV_PRUBEZNY)

    def test_kvetnovy_pohled_a_je_20_a_b_je_0(self) -> None:
        uraz = _kontrolni()
        dny = spocitat_dny_dpn((uraz,), KVETEN, rozhodny_den=KONEC)
        absolutni = spocitat_absolutni_ukazatele((uraz,), KVETEN, rozhodny_den=KONEC)

        self.assertEqual(dny.ve_sledovanem_obdobi.hodnota, 20)
        self.assertEqual(dny.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(absolutni.celkem, 0)

    def test_dva_a_tri_dny_jsou_jeden_uraz_delší_nez_3_dny(self) -> None:
        uraz = AnonymizovanyPracovniUraz(
            datum_vzniku=date(2024, 6, 1),
            dpn_od=date(2024, 6, 1),
            dpn_do=date(2024, 6, 2),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            zdroj=ZDROJ_KNIHA_URAZU,
            dalsi_obdobi_dpn=(ObdobiDpn(date(2024, 6, 10), date(2024, 6, 12)),),
        )
        klasifikace = klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=KONEC)
        absolutni = spocitat_absolutni_ukazatele((uraz,), ROK, rozhodny_den=KONEC)
        ltif = spocitat_ltif((uraz,), ROK, _vstupy(), rozhodny_den=KONEC)

        self.assertEqual(klasifikace.delka_dpn_k_rozhodnemu_dni, 5)
        self.assertTrue(klasifikace.dpn_delsi_nez_3_kalendarni_dny)
        self.assertEqual(absolutni.celkem, 1)
        self.assertEqual(absolutni.dpn_delsi_nez_3_kalendarni_dny, 1)
        self.assertEqual(ltif.ltifr_b.citatel, 1)

    def test_neukoncene_dalsi_obdobi_necha_pripad_probihajici(self) -> None:
        uraz = _kontrolni(
            dalsi_obdobi_dpn=(
                ObdobiDpn(date(2024, 4, 1), date(2024, 4, 10)),
                ObdobiDpn(date(2024, 5, 1), None),
            )
        )
        klasifikace = klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=V_KVETNU)
        zakladni = spocitat_zakladni_ukazatele(
            (uraz,), ROK, _vstupy(), rozhodny_den=V_KVETNU
        )
        dny = spocitat_dny_dpn((uraz,), ROK, rozhodny_den=V_KVETNU)

        self.assertEqual(klasifikace.delka_dpn_k_rozhodnemu_dni, 30)
        self.assertIsNone(klasifikace.celkova_delka_ukoncene_dpn)
        self.assertEqual(zakladni.pocet_probihajici_dpn.hodnota, 1)
        self.assertIsNone(zakladni.prumerna_delka_ukoncene_dpn.hodnota)
        self.assertEqual(dny.podle_vzniku_urazu.stav, STAV_PRUBEZNY)

    def test_metodicky_strop_plati_pro_cely_pripad(self) -> None:
        uraz = _kontrolni()
        profil = StatistickyProfil(
            "strop",
            "Strop",
            maximalni_delka_dpn=25,
            metoda_dnu_dpn="b",
        )
        vysledek = spocitat_podle_profilu(
            (uraz,),
            ROK,
            _vstupy(),
            rozhodny_den=KONEC,
            profil=profil,
        )
        self.assertEqual(vysledek.metodicke_dny.hodnota, 25)
        self.assertEqual(vysledek.zakladni.prumerna_delka_ukoncene_dpn.hodnota, Decimal(40))
        self.assertEqual(
            klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=KONEC).delka_dpn_k_rozhodnemu_dni,
            40,
        )

    def test_jeden_interval_zustane_stejny(self) -> None:
        uraz = AnonymizovanyPracovniUraz(
            datum_vzniku=date(2024, 6, 15),
            dpn_od=date(2024, 6, 15),
            dpn_do=date(2024, 6, 24),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            zdroj=ZDROJ_KNIHA_URAZU,
        )
        klasifikace = klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=KONEC)
        dny = spocitat_dny_dpn((uraz,), ROK, rozhodny_den=KONEC)
        self.assertEqual(klasifikace.delka_dpn_k_rozhodnemu_dni, 10)
        self.assertEqual(klasifikace.celkova_delka_ukoncene_dpn, 10)
        self.assertEqual(dny.podle_vzniku_urazu.hodnota, 10)
