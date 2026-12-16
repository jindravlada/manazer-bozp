"""Statistický profil a metodické výpočty, které z něj čtou."""

from __future__ import annotations

import inspect
import unittest
from datetime import date, timedelta
from decimal import Decimal

from moduly.statistiky.jadro import profil as profil_modul
from moduly.statistiky.jadro.dny_dpn import (
    ROZSAH_POUZE_PROBIHAJICI_DPN,
    ROZSAH_POUZE_UKONCENE_DPN,
    ROZSAH_VSECHNY_DPN,
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
    spocitat_dny_dpn,
    spocitat_dny_od_posledniho_urazu,
)
from moduly.statistiky.jadro.druhy import DRUH_SMRTELNY
from moduly.statistiky.jadro.ltif import spocitat_ltif
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.profil import (
    DUVOD_HISTORIE_NEUPOZNI_PRAVIDLO,
    METODA_DNU_DPN_A,
    METODA_DNU_DPN_B,
    NEOMEZENA_DELKA_DPN,
    STANDARDNI_STATISTIKA,
    NeomezenaDelkaDpn,
    StatistickyProfil,
    spocitat_podle_profilu,
)
from moduly.statistiky.jadro.relativni import spocitat_zakladni_ukazatele
from moduly.statistiky.jadro.vypocet import (
    klasifikovat_pracovni_uraz,
    spocitat_absolutni_ukazatele,
)

LEDEN = SledovaneObdobi(date(2024, 1, 1), date(2024, 1, 31))
BREZEN = SledovaneObdobi(date(2024, 3, 1), date(2024, 3, 31))
ROK_2024 = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))


def _mesice(rok: int, hodiny_ledna: int) -> list[MesicniStatistickyVstup]:
    return [
        MesicniStatistickyVstup(
            rok,
            mesic,
            Decimal(10),
            hodiny_ledna if mesic == 1 else 0,
        )
        for mesic in range(1, 13)
    ]


def _uraz(den: date, dny: int | None, **kwargs) -> AnonymizovanyPracovniUraz:
    data = {
        "datum_vzniku": den,
        "zdroj": ZDROJ_KNIHA_URAZU,
        "dpn_od": den if dny is not None else None,
        "dpn_do": None if dny is None else den + timedelta(days=dny - 1),
    }
    data.update(kwargs)
    return AnonymizovanyPracovniUraz(**data)


def _profil(**kwargs) -> StatistickyProfil:
    data = {"identifikator": "pokus", "nazev": "Pokus"}
    data.update(kwargs)
    return StatistickyProfil(**data)


def _spocitat(urazy, obdobi, vstupy, rozhodny, profil):
    return spocitat_podle_profilu(
        urazy,
        obdobi,
        vstupy,
        rozhodny_den=rozhodny,
        profil=profil,
    )


class ProfilTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_modul_nepouziva_systemove_datum(self) -> None:
        zdroj = inspect.getsource(profil_modul)
        self.assertNotIn(".today(", zdroj)
        self.assertNotIn(".now(", zdroj)

    def test_standardni_profil_ma_vychozi_parametry_a_nelze_ho_menit(self) -> None:
        profil = STANDARDNI_STATISTIKA
        self.assertEqual(profil.nazev, "Standardní statistika")
        self.assertEqual(profil.koeficient_cetnosti, Decimal(100))
        self.assertEqual(profil.koeficient_ltifr, Decimal(1_000_000))
        self.assertEqual(profil.koeficient_ltisr, Decimal(1_000_000))
        self.assertEqual(profil.minimalni_delka_dpn_ltifr, 1)
        self.assertTrue(profil.zahrnout_smrtelne_do_ltifr)
        self.assertEqual(profil.minimalni_delka_dpn_soucet, 1)
        self.assertTrue(profil.zahrnout_den_vzniku_urazu)
        self.assertIs(profil.maximalni_delka_dpn, NEOMEZENA_DELKA_DPN)
        self.assertIsInstance(profil.maximalni_delka_dpn, NeomezenaDelkaDpn)
        self.assertEqual(profil.metoda_dnu_dpn, METODA_DNU_DPN_A)
        self.assertEqual(profil.rozsah_dpn, ROZSAH_VSECHNY_DPN)
        with self.assertRaises(ValueError):
            profil.zmenit(koeficient_cetnosti=200)
        with self.assertRaises(AttributeError):
            profil.koeficient_ltifr = Decimal(1)

    def test_validace_parametru(self) -> None:
        with self.assertRaises(ValueError):
            _profil(identifikator="  ")
        with self.assertRaises(ValueError):
            _profil(nazev="")
        with self.assertRaises(ValueError):
            _profil(koeficient_cetnosti=0)
        with self.assertRaises(ValueError):
            _profil(koeficient_ltifr=-1)
        with self.assertRaises(TypeError):
            _profil(koeficient_ltisr=True)
        with self.assertRaises(ValueError):
            _profil(minimalni_delka_dpn_ltifr=0)
        with self.assertRaises(ValueError):
            _profil(minimalni_delka_dpn_soucet=-2)
        with self.assertRaises(TypeError):
            _profil(maximalni_delka_dpn=False)
        with self.assertRaises(ValueError):
            _profil(maximalni_delka_dpn=0)
        with self.assertRaises(ValueError):
            _profil(metoda_dnu_dpn="c")
        with self.assertRaises(ValueError):
            _profil(rozsah_dpn="jiny")
        neomezeny = _profil(maximalni_delka_dpn=NeomezenaDelkaDpn())
        self.assertIs(neomezeny.maximalni_delka_dpn, NEOMEZENA_DELKA_DPN)

    def test_standardni_profil_se_shoduje_s_dosavadnimi_vypocty(self) -> None:
        urazy = [
            _uraz(date(2024, 1, 1), 100),
            _uraz(date(2024, 3, 1), 80),
        ]
        rozhodny = date(2024, 12, 31)
        vstupy = _mesice(2024, 500_000)
        podle_profilu = _spocitat(urazy, ROK_2024, vstupy, rozhodny, STANDARDNI_STATISTIKA)
        ltif = spocitat_ltif(urazy, ROK_2024, vstupy, rozhodny_den=rozhodny)
        zakladni = spocitat_zakladni_ukazatele(
            urazy,
            ROK_2024,
            vstupy,
            rozhodny_den=rozhodny,
        )
        dny = spocitat_dny_dpn(urazy, ROK_2024, rozhodny_den=rozhodny)
        self.assertEqual(podle_profilu.ltifr.hodnota, ltif.ltifr_a.hodnota)
        self.assertEqual(podle_profilu.ltifr.citatel, ltif.ltifr_a.citatel)
        self.assertEqual(podle_profilu.ltifr.hodnota, Decimal(4))
        self.assertEqual(podle_profilu.ltisr.hodnota, ltif.ltisr_a.hodnota)
        self.assertEqual(podle_profilu.ltisr.citatel, 180)
        self.assertEqual(podle_profilu.ltisr.hodnota, Decimal(360))
        self.assertEqual(podle_profilu.metodicke_dny, dny.ve_sledovanem_obdobi)
        self.assertEqual(podle_profilu.zakladni.cetnost_vsech, zakladni.cetnost_vsech)
        self.assertEqual(podle_profilu.zakladni.absolutni, zakladni.absolutni)
        self.assertEqual(
            podle_profilu.zakladni.prumerna_delka_ukoncene_dpn,
            zakladni.prumerna_delka_ukoncene_dpn,
        )
        self.assertEqual(podle_profilu.otisk.identifikator, STANDARDNI_STATISTIKA.identifikator)
        self.assertEqual(podle_profilu.otisk, STANDARDNI_STATISTIKA.otisk())

    def test_nezavisle_profily_a_vlastni_koeficienty(self) -> None:
        urazy = [_uraz(date(2024, 1, 10), 4)]
        vstupy = [MesicniStatistickyVstup(2024, 1, Decimal(10), 1_000_000)]
        rozhodny = date(2024, 1, 31)
        jemny = _profil(koeficient_cetnosti=100, koeficient_ltifr=1_000_000, koeficient_ltisr=1_000_000)
        hruby = _profil(
            identifikator="hruby",
            koeficient_cetnosti=1_000,
            koeficient_ltifr=2_000_000,
            koeficient_ltisr=3_000_000,
        )
        prvni = _spocitat(urazy, LEDEN, vstupy, rozhodny, jemny)
        druhy = _spocitat(urazy, LEDEN, vstupy, rozhodny, hruby)
        self.assertEqual(prvni.zakladni.cetnost_vsech.hodnota, Decimal(10))
        self.assertEqual(druhy.zakladni.cetnost_vsech.hodnota, Decimal(100))
        self.assertEqual(prvni.ltifr.hodnota, Decimal(1))
        self.assertEqual(druhy.ltifr.hodnota, Decimal(2))
        self.assertEqual(prvni.ltisr.hodnota, Decimal(4))
        self.assertEqual(druhy.ltisr.hodnota, Decimal(12))
        self.assertEqual(prvni.otisk.koeficient_ltifr, Decimal(1_000_000))
        self.assertEqual(prvni.zakladni.absolutni, druhy.zakladni.absolutni)

    def test_smrtelne_urazy_lze_z_ltifr_vynechat(self) -> None:
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 1_000_000)]
        rozhodny = date(2024, 1, 31)
        smrtelny_bez = _uraz(
            date(2024, 1, 4),
            None,
            druh_urazu=DRUH_SMRTELNY,
            bez_pracovni_neschopnosti=True,
        )
        smrtelny_s_dpn = _uraz(date(2024, 1, 8), 10, druh_urazu=DRUH_SMRTELNY)
        se_smrtelnymi = _spocitat(
            [smrtelny_bez, smrtelny_s_dpn],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(),
        )
        bez_smrtelnych = _spocitat(
            [smrtelny_bez, smrtelny_s_dpn],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(zahrnout_smrtelne_do_ltifr=False),
        )
        self.assertEqual(se_smrtelnymi.ltifr.citatel, 2)
        self.assertEqual(bez_smrtelnych.ltifr.citatel, 1)

    def test_den_vzniku_se_zahrne_nebo_vylouci(self) -> None:
        uraz = _uraz(date(2024, 1, 10), 5)
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 1_000_000)]
        rozhodny = date(2024, 1, 31)
        vcetne = _spocitat( [uraz], LEDEN, vstupy, rozhodny, _profil())
        bez_dne = _spocitat(
            [uraz],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(zahrnout_den_vzniku_urazu=False),
        )
        mimo_interval = _uraz(date(2024, 1, 1), None, dpn_od=date(2024, 1, 3), dpn_do=date(2024, 1, 5))
        beze_zmeny = _spocitat(
            [mimo_interval],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(zahrnout_den_vzniku_urazu=False),
        )
        self.assertEqual(vcetne.metodicke_dny.hodnota, 5)
        self.assertEqual(bez_dne.metodicke_dny.hodnota, 4)
        self.assertEqual(bez_dne.ltifr.citatel, 1)
        self.assertEqual(beze_zmeny.metodicke_dny.hodnota, 3)

    def test_minimalni_delka_a_jeji_hranice_jsou_nezavisle(self) -> None:
        tri = _uraz(date(2024, 1, 10), 3)
        ctyri = _uraz(date(2024, 1, 20), 4)
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 1_000_000)]
        rozhodny = date(2024, 1, 31)
        hranice = _spocitat(
            [tri],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(minimalni_delka_dpn_ltifr=3, minimalni_delka_dpn_soucet=3),
        )
        nad_hranici = _spocitat(
            [tri],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(minimalni_delka_dpn_ltifr=4, minimalni_delka_dpn_soucet=4),
        )
        nezavisle = _spocitat(
            [ctyri],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(minimalni_delka_dpn_ltifr=1, minimalni_delka_dpn_soucet=10),
        )
        opacne = _spocitat(
            [ctyri],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(minimalni_delka_dpn_ltifr=10, minimalni_delka_dpn_soucet=1),
        )
        self.assertEqual(hranice.ltifr.citatel, 1)
        self.assertEqual(hranice.metodicke_dny.hodnota, 3)
        self.assertEqual(nad_hranici.ltifr.citatel, 0)
        self.assertEqual(nad_hranici.metodicke_dny.hodnota, 0)
        self.assertTrue(nad_hranici.metodicke_dny.stav == STAV_UPLNY)
        self.assertEqual(nezavisle.ltifr.citatel, 1)
        self.assertEqual(nezavisle.metodicke_dny.hodnota, 0)
        self.assertEqual(opacne.ltifr.citatel, 0)
        self.assertEqual(opacne.metodicke_dny.hodnota, 4)

    def test_maximalni_limit_se_neobnovuje_na_hranici_roku(self) -> None:
        uraz = _uraz(date(2024, 12, 20), 50)
        profil = _profil(maximalni_delka_dpn=40, metoda_dnu_dpn=METODA_DNU_DPN_B)
        prosinec = _spocitat(
            [uraz],
            SledovaneObdobi(date(2024, 12, 1), date(2024, 12, 31)),
            [MesicniStatistickyVstup(2024, 12, None, 10_000)],
            date(2025, 2, 28),
            _profil(maximalni_delka_dpn=40),
        )
        leden = _spocitat(
            [uraz],
            SledovaneObdobi(date(2025, 1, 1), date(2025, 1, 31)),
            [MesicniStatistickyVstup(2025, 1, None, 10_000)],
            date(2025, 2, 28),
            _profil(maximalni_delka_dpn=40),
        )
        unor = _spocitat(
            [uraz],
            SledovaneObdobi(date(2025, 2, 1), date(2025, 2, 28)),
            [MesicniStatistickyVstup(2025, 2, None, 10_000)],
            date(2025, 2, 28),
            _profil(maximalni_delka_dpn=40),
        )
        cela = _spocitat(
            [uraz],
            SledovaneObdobi(date(2024, 12, 1), date(2025, 2, 28)),
            [
                MesicniStatistickyVstup(2024, 12, None, 10_000),
                MesicniStatistickyVstup(2025, 1, None, 10_000),
                MesicniStatistickyVstup(2025, 2, None, 10_000),
            ],
            date(2025, 2, 28),
            profil,
        )
        self.assertEqual(prosinec.metodicke_dny.hodnota, 12)
        self.assertEqual(leden.metodicke_dny.hodnota, 28)
        self.assertEqual(unor.metodicke_dny.hodnota, 0)
        self.assertEqual(cela.metodicke_dny.hodnota, 40)
        self.assertEqual(prosinec.metodicke_dny.hodnota + leden.metodicke_dny.hodnota, 40)

    def test_kombinace_pravidel_a_probihajici_dpn(self) -> None:
        dlouha = _uraz(date(2024, 3, 1), 20)
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 1_000_000)]
        kombinace = _spocitat(
            [dlouha],
            BREZEN,
            vstupy,
            date(2024, 3, 31),
            _profil(
                zahrnout_den_vzniku_urazu=False,
                minimalni_delka_dpn_soucet=3,
                maximalni_delka_dpn=10,
                minimalni_delka_dpn_ltifr=10,
            ),
        )
        self.assertEqual(kombinace.metodicke_dny.hodnota, 10)
        self.assertEqual(kombinace.ltifr.citatel, 1)

        otevrene = _uraz(date(2024, 3, 1), 1, dpn_do=None)
        splnene = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            date(2024, 3, 3),
            _profil(minimalni_delka_dpn_soucet=3, maximalni_delka_dpn=10),
        )
        nesplnene = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            date(2024, 3, 3),
            _profil(minimalni_delka_dpn_soucet=4),
        )
        strop = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            date(2024, 3, 10),
            _profil(maximalni_delka_dpn=4),
        )
        self.assertEqual(splnene.metodicke_dny.hodnota, 3)
        self.assertEqual(splnene.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(nesplnene.metodicke_dny.hodnota, 0)
        self.assertEqual(nesplnene.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(nesplnene.ltifr.citatel, 1)
        self.assertFalse(nesplnene.ltifr.prubezny)
        self.assertEqual(strop.metodicke_dny.hodnota, 4)
        self.assertEqual(strop.metodicke_dny.stav, STAV_UPLNY)
        self.assertFalse(strop.ltisr.prubezny)

    def test_metoda_a_b_a_tri_rozsahy(self) -> None:
        urazy = [
            _uraz(date(2024, 3, 1), 5),
            _uraz(date(2024, 3, 10), 11),
        ]
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 10_000)]
        rozhodny = date(2024, 3, 12)
        metoda_a = _spocitat(urazy, BREZEN, vstupy, rozhodny, _profil(metoda_dnu_dpn=METODA_DNU_DPN_A))
        metoda_b = _spocitat(urazy, BREZEN, vstupy, rozhodny, _profil(metoda_dnu_dpn=METODA_DNU_DPN_B))
        ukoncene = _spocitat(
            urazy,
            BREZEN,
            vstupy,
            rozhodny,
            _profil(rozsah_dpn=ROZSAH_POUZE_UKONCENE_DPN),
        )
        probihajici = _spocitat(
            urazy,
            BREZEN,
            vstupy,
            rozhodny,
            _profil(rozsah_dpn=ROZSAH_POUZE_PROBIHAJICI_DPN),
        )
        self.assertEqual(metoda_a.metodicke_dny.hodnota, 8)
        self.assertEqual(metoda_a.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(metoda_b.metodicke_dny.hodnota, 8)
        self.assertEqual(ukoncene.metodicke_dny.hodnota, 5)
        self.assertEqual(ukoncene.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(probihajici.metodicke_dny.hodnota, 3)
        self.assertEqual(probihajici.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(metoda_a.ltifr.citatel, metoda_b.ltifr.citatel)

    def test_historicky_udaj_bez_intervalu_se_neodhadi(self) -> None:
        uraz = AnonymizovanyPracovniUraz(
            datum_vzniku=date(2024, 3, 1),
            zdroj=ZDROJ_HISTORICKY,
            znama_delka_dpn=12,
            znama_delka_dpn_plati_k_rozhodnemu_dni=True,
        )
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 1_000_000)]
        rozhodny = date(2024, 3, 31)
        bez_dne = _spocitat(
            [uraz],
            BREZEN,
            vstupy,
            rozhodny,
            _profil(zahrnout_den_vzniku_urazu=False, metoda_dnu_dpn=METODA_DNU_DPN_B),
        )
        pod_limitem = _spocitat(
            [uraz],
            BREZEN,
            vstupy,
            rozhodny,
            _profil(minimalni_delka_dpn_soucet=20, metoda_dnu_dpn=METODA_DNU_DPN_B),
        )
        se_stropem = _spocitat(
            [uraz],
            BREZEN,
            vstupy,
            rozhodny,
            _profil(maximalni_delka_dpn=8, metoda_dnu_dpn=METODA_DNU_DPN_B),
        )
        self.assertEqual(bez_dne.metodicke_dny.hodnota, 0)
        self.assertEqual(bez_dne.metodicke_dny.stav, STAV_NEUPLNY)
        self.assertIn(DUVOD_HISTORIE_NEUPOZNI_PRAVIDLO, bez_dne.metodicke_dny.duvod or "")
        self.assertNotEqual(bez_dne.metodicke_dny.hodnota, 11)
        self.assertEqual(pod_limitem.metodicke_dny.hodnota, 0)
        self.assertEqual(pod_limitem.metodicke_dny.stav, STAV_UPLNY)
        self.assertEqual(se_stropem.metodicke_dny.hodnota, 8)
        self.assertEqual(se_stropem.metodicke_dny.stav, STAV_NEUPLNY)

    def test_skutecne_hodnoty_profil_nemeni(self) -> None:
        uraz = _uraz(date(2024, 3, 1), 20)
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 8_000)]
        rozhodny = date(2024, 3, 31)
        profil = _profil(
            zahrnout_den_vzniku_urazu=False,
            minimalni_delka_dpn_ltifr=10,
            minimalni_delka_dpn_soucet=5,
            maximalni_delka_dpn=6,
            zahrnout_smrtelne_do_ltifr=False,
            koeficient_cetnosti=1_000,
        )
        pred = klasifikovat_pracovni_uraz(uraz, BREZEN, rozhodny_den=rozhodny)
        absolutni = spocitat_absolutni_ukazatele([uraz], BREZEN, rozhodny_den=rozhodny)
        prumer = spocitat_zakladni_ukazatele(
            [uraz],
            BREZEN,
            vstupy,
            rozhodny_den=rozhodny,
        ).prumerna_delka_ukoncene_dpn
        odstup = spocitat_dny_od_posledniho_urazu(
            [uraz],
            rozhodny_den=rozhodny,
            evidence_posledniho_urazu_od=date(2024, 3, 1),
            evidence_posledniho_urazu_s_dpn_od=date(2024, 3, 1),
        )
        _spocitat([uraz], BREZEN, vstupy, rozhodny, profil)
        po = klasifikovat_pracovni_uraz(uraz, BREZEN, rozhodny_den=rozhodny)
        self.assertEqual(pred, po)
        self.assertEqual(pred.delka_dpn_k_rozhodnemu_dni, 20)
        self.assertEqual(pred.celkova_delka_ukoncene_dpn, 20)
        self.assertEqual(
            spocitat_absolutni_ukazatele([uraz], BREZEN, rozhodny_den=rozhodny),
            absolutni,
        )
        self.assertEqual(
            spocitat_zakladni_ukazatele(
                [uraz],
                BREZEN,
                vstupy,
                rozhodny_den=rozhodny,
            ).prumerna_delka_ukoncene_dpn,
            prumer,
        )
        self.assertEqual(
            spocitat_dny_od_posledniho_urazu(
                [uraz],
                rozhodny_den=rozhodny,
                evidence_posledniho_urazu_od=date(2024, 3, 1),
                evidence_posledniho_urazu_s_dpn_od=date(2024, 3, 1),
            ),
            odstup,
        )
        self.assertEqual(uraz.dpn_od, date(2024, 3, 1))
        self.assertEqual(uraz.dpn_do, date(2024, 3, 20))
        self.assertNotIn("profil", inspect.signature(spocitat_absolutni_ukazatele).parameters)
        self.assertNotIn("profil", inspect.signature(klasifikovat_pracovni_uraz).parameters)
        self.assertNotIn("profil", inspect.signature(spocitat_dny_od_posledniho_urazu).parameters)

    def test_otisk_vysledku_se_po_zmene_profilu_nemeni(self) -> None:
        uraz = _uraz(date(2024, 1, 10), 4)
        vstupy = [MesicniStatistickyVstup(2024, 1, Decimal(10), 1_000_000)]
        rozhodny = date(2024, 1, 31)
        profil = _profil(koeficient_ltifr=1_000_000, nazev="Původní")
        prvni = _spocitat([uraz], LEDEN, vstupy, rozhodny, profil)
        profil.zmenit(koeficient_ltifr=2_000_000, nazev="Nový")
        druhy = _spocitat([uraz], LEDEN, vstupy, rozhodny, profil)
        self.assertEqual(prvni.otisk.koeficient_ltifr, Decimal(1_000_000))
        self.assertEqual(prvni.otisk.nazev, "Původní")
        self.assertEqual(prvni.ltifr.hodnota, Decimal(1))
        self.assertEqual(druhy.otisk.koeficient_ltifr, Decimal(2_000_000))
        self.assertEqual(druhy.otisk.nazev, "Nový")
        self.assertEqual(druhy.ltifr.hodnota, Decimal(2))
        self.assertEqual(prvni.otisk.identifikator, druhy.otisk.identifikator)

    def test_standardni_profil_zachova_prubeznost_a_nejednoznacnost(self) -> None:
        otevrene = _uraz(date(2024, 3, 1), 1, dpn_do=None)
        neplatne = _uraz(date(2024, 3, 5), 1, dpn_do=date(2024, 3, 1))
        rozhodny = date(2024, 3, 10)
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 1_000_000)]
        podle = _spocitat([otevrene, neplatne], BREZEN, vstupy, rozhodny, STANDARDNI_STATISTIKA)
        dny = spocitat_dny_dpn([otevrene, neplatne], BREZEN, rozhodny_den=rozhodny)
        ltif = spocitat_ltif([otevrene, neplatne], BREZEN, vstupy, rozhodny_den=rozhodny)
        self.assertEqual(podle.metodicke_dny, dny.ve_sledovanem_obdobi)
        self.assertEqual(podle.metodicke_dny.stav, STAV_NEUPLNY)
        self.assertEqual(podle.ltifr.citatel, ltif.ltifr_a.citatel)
        self.assertEqual(podle.ltifr.citatel, 2)
        self.assertFalse(podle.ltifr.uplny)
        self.assertFalse(podle.ltifr.prubezny)
        self.assertEqual(podle.ltifr.duvod, ltif.ltifr_a.duvod)

    def test_minimum_ltifr_je_po_vylouceni_dne_a_pred_stropem(self) -> None:
        uraz = _uraz(date(2024, 1, 10), 10)
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 1_000_000)]
        rozhodny = date(2024, 1, 31)
        profil = _profil(
            zahrnout_den_vzniku_urazu=False,
            minimalni_delka_dpn_ltifr=9,
            minimalni_delka_dpn_soucet=1,
            maximalni_delka_dpn=3,
        )
        vysledek = _spocitat([uraz], LEDEN, vstupy, rozhodny, profil)
        self.assertEqual(vysledek.metodicke_dny.hodnota, 3)
        self.assertEqual(vysledek.ltifr.citatel, 1)
        self.assertTrue(vysledek.ltifr.uplny)
        self.assertFalse(vysledek.ltifr.prubezny)

        kratsi = _spocitat(
            [_uraz(date(2024, 1, 10), 5)],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(zahrnout_den_vzniku_urazu=False, minimalni_delka_dpn_ltifr=5),
        )
        self.assertEqual(kratsi.metodicke_dny.hodnota, 4)
        self.assertEqual(kratsi.ltifr.citatel, 0)
        self.assertTrue(kratsi.ltifr.uplny)

        nezavisle = _spocitat(
            [uraz],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(
                zahrnout_den_vzniku_urazu=False,
                minimalni_delka_dpn_ltifr=5,
                minimalni_delka_dpn_soucet=10,
            ),
        )
        opacne = _spocitat(
            [uraz],
            LEDEN,
            vstupy,
            rozhodny,
            _profil(
                zahrnout_den_vzniku_urazu=False,
                minimalni_delka_dpn_ltifr=10,
                minimalni_delka_dpn_soucet=1,
            ),
        )
        self.assertEqual(nezavisle.ltifr.citatel, 1)
        self.assertEqual(nezavisle.metodicke_dny.hodnota, 0)
        self.assertEqual(opacne.ltifr.citatel, 0)
        self.assertEqual(opacne.metodicke_dny.hodnota, 9)

    def test_nedosazene_minimum_je_prubezne_jen_kdyz_se_vysledek_muze_zmenit(self) -> None:
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 1_000_000)]
        otevrene = _uraz(date(2024, 3, 1), 1, dpn_do=None)
        ve_mesici = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            date(2024, 3, 3),
            _profil(minimalni_delka_dpn_soucet=4),
        )
        self.assertEqual(ve_mesici.metodicke_dny.hodnota, 0)
        self.assertEqual(ve_mesici.metodicke_dny.stav, STAV_PRUBEZNY)

        po_obdobi = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            date(2024, 4, 2),
            _profil(minimalni_delka_dpn_soucet=40, metoda_dnu_dpn=METODA_DNU_DPN_A),
        )
        metoda_b = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            date(2024, 4, 2),
            _profil(minimalni_delka_dpn_soucet=40, metoda_dnu_dpn=METODA_DNU_DPN_B),
        )
        self.assertEqual(po_obdobi.metodicke_dny.hodnota, 0)
        self.assertEqual(po_obdobi.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(metoda_b.metodicke_dny.hodnota, 0)
        self.assertEqual(metoda_b.metodicke_dny.stav, STAV_PRUBEZNY)

        mimo_obdobi = _uraz(date(2024, 4, 2), 1, dpn_do=None)
        beze_zmeny = _spocitat(
            [mimo_obdobi],
            BREZEN,
            vstupy,
            date(2024, 4, 5),
            _profil(minimalni_delka_dpn_soucet=10, metoda_dnu_dpn=METODA_DNU_DPN_A),
        )
        self.assertEqual(beze_zmeny.metodicke_dny.hodnota, 0)
        self.assertEqual(beze_zmeny.metodicke_dny.stav, STAV_UPLNY)

        ukoncene = _spocitat(
            [_uraz(date(2024, 3, 1), 3)],
            BREZEN,
            vstupy,
            date(2024, 3, 31),
            _profil(minimalni_delka_dpn_soucet=4),
        )
        self.assertEqual(ukoncene.metodicke_dny.hodnota, 0)
        self.assertEqual(ukoncene.metodicke_dny.stav, STAV_UPLNY)

        znamy_konec = _uraz(date(2024, 3, 1), 1, dpn_do=date(2024, 3, 3))
        nestihne = _spocitat(
            [znamy_konec],
            BREZEN,
            vstupy,
            date(2024, 3, 2),
            _profil(minimalni_delka_dpn_soucet=4, minimalni_delka_dpn_ltifr=4),
        )
        stihne = _spocitat(
            [znamy_konec],
            BREZEN,
            vstupy,
            date(2024, 3, 2),
            _profil(minimalni_delka_dpn_soucet=3, minimalni_delka_dpn_ltifr=4),
        )
        self.assertEqual(nestihne.metodicke_dny.hodnota, 0)
        self.assertEqual(nestihne.metodicke_dny.stav, STAV_UPLNY)
        self.assertEqual(nestihne.ltifr.citatel, 0)
        self.assertFalse(nestihne.ltifr.prubezny)
        self.assertEqual(stihne.metodicke_dny.hodnota, 0)
        self.assertEqual(stihne.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(stihne.ltifr.citatel, 0)
        self.assertFalse(stihne.ltifr.prubezny)

    def test_strop_sam_o_sobe_neurcuje_prubeznost(self) -> None:
        otevrene = _uraz(date(2024, 3, 1), 1, dpn_do=None)
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 100_000)]
        rozhodny = date(2024, 3, 20)
        kombinace = (
            (METODA_DNU_DPN_A, ROZSAH_VSECHNY_DPN, 4, STAV_UPLNY),
            (METODA_DNU_DPN_B, ROZSAH_VSECHNY_DPN, 4, STAV_UPLNY),
            (METODA_DNU_DPN_A, ROZSAH_POUZE_UKONCENE_DPN, 0, STAV_PRUBEZNY),
            (METODA_DNU_DPN_B, ROZSAH_POUZE_UKONCENE_DPN, 0, STAV_PRUBEZNY),
            (METODA_DNU_DPN_A, ROZSAH_POUZE_PROBIHAJICI_DPN, 4, STAV_PRUBEZNY),
            (METODA_DNU_DPN_B, ROZSAH_POUZE_PROBIHAJICI_DPN, 4, STAV_PRUBEZNY),
        )
        for metoda, rozsah, hodnota, stav in kombinace:
            with self.subTest(metoda=metoda, rozsah=rozsah):
                vysledek = _spocitat(
                    [otevrene],
                    BREZEN,
                    vstupy,
                    rozhodny,
                    _profil(metoda_dnu_dpn=metoda, rozsah_dpn=rozsah, maximalni_delka_dpn=4),
                )
                self.assertEqual(vysledek.metodicke_dny.hodnota, hodnota)
                self.assertEqual(vysledek.metodicke_dny.stav, stav)
                self.assertEqual(vysledek.ltifr.citatel, 1)
                self.assertEqual(vysledek.ltisr.prubezny, stav == STAV_PRUBEZNY)

        pod_minimem = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            rozhodny,
            _profil(maximalni_delka_dpn=4, minimalni_delka_dpn_soucet=30),
        )
        self.assertEqual(pod_minimem.metodicke_dny.hodnota, 0)
        self.assertEqual(pod_minimem.metodicke_dny.stav, STAV_PRUBEZNY)

        po_konci = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            date(2024, 4, 30),
            _profil(
                maximalni_delka_dpn=4,
                metoda_dnu_dpn=METODA_DNU_DPN_A,
                rozsah_dpn=ROZSAH_POUZE_PROBIHAJICI_DPN,
            ),
        )
        self.assertEqual(po_konci.metodicke_dny.hodnota, 4)
        self.assertEqual(po_konci.metodicke_dny.stav, STAV_PRUBEZNY)

    def test_kombinace_minima_vylouceni_dne_stropu_metody_a_rozsahu(self) -> None:
        otevrene = _uraz(date(2024, 3, 1), 1, dpn_do=None)
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 1_000_000)]
        rozhodny = date(2024, 3, 3)
        profil = _profil(
            zahrnout_den_vzniku_urazu=False,
            minimalni_delka_dpn_ltifr=3,
            minimalni_delka_dpn_soucet=2,
            maximalni_delka_dpn=2,
            metoda_dnu_dpn=METODA_DNU_DPN_A,
            rozsah_dpn=ROZSAH_VSECHNY_DPN,
        )
        vsechny = _spocitat([otevrene], BREZEN, vstupy, rozhodny, profil)
        self.assertEqual(vsechny.metodicke_dny.hodnota, 2)
        self.assertEqual(vsechny.metodicke_dny.stav, STAV_UPLNY)
        self.assertEqual(vsechny.ltifr.citatel, 0)
        self.assertTrue(vsechny.ltifr.prubezny)

        ukoncene = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            rozhodny,
            _profil(
                zahrnout_den_vzniku_urazu=False,
                minimalni_delka_dpn_soucet=2,
                maximalni_delka_dpn=2,
                rozsah_dpn=ROZSAH_POUZE_UKONCENE_DPN,
            ),
        )
        probihajici = _spocitat(
            [otevrene],
            BREZEN,
            vstupy,
            rozhodny,
            _profil(
                zahrnout_den_vzniku_urazu=False,
                minimalni_delka_dpn_soucet=2,
                maximalni_delka_dpn=2,
                metoda_dnu_dpn=METODA_DNU_DPN_B,
                rozsah_dpn=ROZSAH_POUZE_PROBIHAJICI_DPN,
            ),
        )
        self.assertEqual(ukoncene.metodicke_dny.hodnota, 0)
        self.assertEqual(ukoncene.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(probihajici.metodicke_dny.hodnota, 2)
        self.assertEqual(probihajici.metodicke_dny.stav, STAV_PRUBEZNY)

        hotove = _spocitat(
            [_uraz(date(2024, 3, 1), 3)],
            BREZEN,
            vstupy,
            date(2024, 3, 31),
            _profil(
                zahrnout_den_vzniku_urazu=False,
                minimalni_delka_dpn_ltifr=3,
                maximalni_delka_dpn=2,
            ),
        )
        self.assertEqual(hotove.metodicke_dny.hodnota, 2)
        self.assertEqual(hotove.ltifr.citatel, 0)
        self.assertFalse(hotove.ltifr.prubezny)
        self.assertEqual(hotove.metodicke_dny.stav, STAV_UPLNY)
