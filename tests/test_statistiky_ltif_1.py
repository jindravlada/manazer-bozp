"""LTIFR a LTISR ze souhrnných hodin a existujících čitatelů."""

from __future__ import annotations

import inspect
import unittest
from datetime import date, timedelta
from decimal import Decimal

from moduly.statistiky.jadro import ltif
from moduly.statistiky.jadro.dny_dpn import (
    ROZSAH_POUZE_PROBIHAJICI_DPN,
    ROZSAH_POUZE_UKONCENE_DPN,
    ROZSAH_VSECHNY_DPN,
)
from moduly.statistiky.jadro.druhy import (
    DRUH_S_DPN_DELSI_NEZ_3,
    DRUH_S_DPN_NEPRESAHUJICI_3,
    DRUH_SMRTELNY,
)
from moduly.statistiky.jadro.ltif import (
    DUVOD_NULOVE_HODINY,
    METODIKA_LTIFR_A,
    METODIKA_LTIFR_B,
    METODIKA_LTISR_A,
    METODIKA_LTISR_B,
    VYCHOZI_KOEFICIENT_LTIF,
    spocitat_ltif,
)
from moduly.statistiky.jadro.modely import (
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_HODINY,
    DUVOD_HODINY_NEUPLNEHO_OBDOBI,
    DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    DUVOD_ZADNY_UPLNY_MESIC,
)

LEDEN = SledovaneObdobi(date(2024, 1, 1), date(2024, 1, 31))
BREZEN = SledovaneObdobi(date(2024, 3, 1), date(2024, 3, 31))
ROK_2024 = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
ROK_2025 = SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31))
ROK_2026 = SledovaneObdobi(date(2026, 1, 1), date(2026, 12, 31))


def _mesice(rok: int, hodiny_ledna: int, ostatni: int = 0) -> list[MesicniStatistickyVstup]:
    return [
        MesicniStatistickyVstup(rok, mesic, None, hodiny_ledna if mesic == 1 else ostatni)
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


def _spocitat(urazy, obdobi, vstupy, rozhodny, **kwargs):
    return spocitat_ltif(urazy, obdobi, vstupy, rozhodny_den=rozhodny, **kwargs)


class LtifTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_vypocet_nepouziva_systemove_datum(self) -> None:
        zdroj = inspect.getsource(ltif)
        self.assertNotIn(".today(", zdroj)
        self.assertNotIn(".now(", zdroj)

    def test_kontrolni_priklad(self) -> None:
        urazy = [
            _uraz(date(2024, 1, 1), 100),
            _uraz(date(2024, 3, 1), 80),
        ]
        vysledek = _spocitat(urazy, ROK_2024, _mesice(2024, 500_000), date(2024, 12, 31))
        self.assertEqual(vysledek.koeficient, Decimal(1_000_000))
        self.assertEqual(vysledek.rozsah, ROZSAH_VSECHNY_DPN)
        for ukazatel in (vysledek.ltifr_a, vysledek.ltifr_b):
            self.assertEqual(ukazatel.hodnota, Decimal(4))
            self.assertEqual(ukazatel.citatel, 2)
            self.assertEqual(ukazatel.jmenovatel, 500_000)
            self.assertTrue(ukazatel.dostupny)
            self.assertTrue(ukazatel.uplny)
            self.assertFalse(ukazatel.prubezny)
        for ukazatel in (vysledek.ltisr_a, vysledek.ltisr_b):
            self.assertEqual(ukazatel.hodnota, Decimal(360))
            self.assertEqual(ukazatel.citatel, 180)
            self.assertEqual(ukazatel.jmenovatel, 500_000)
            self.assertTrue(ukazatel.uplny)
            self.assertEqual(ukazatel.rozsah, ROZSAH_VSECHNY_DPN)
        self.assertEqual(vysledek.ltifr_a.metodika, METODIKA_LTIFR_A)
        self.assertEqual(vysledek.ltifr_b.metodika, METODIKA_LTIFR_B)
        self.assertEqual(vysledek.ltisr_a.metodika, METODIKA_LTISR_A)
        self.assertEqual(vysledek.ltisr_b.metodika, METODIKA_LTISR_B)

    def test_vychozi_a_vlastni_koeficient(self) -> None:
        urazy = [_uraz(date(2024, 1, 10), 1)]
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 500_000)]
        vychozi = _spocitat(urazy, LEDEN, vstupy, date(2024, 1, 31))
        vlastni = _spocitat(
            urazy,
            LEDEN,
            vstupy,
            date(2024, 1, 31),
            koeficient=2_000_000,
        )
        self.assertEqual(vychozi.koeficient, Decimal(VYCHOZI_KOEFICIENT_LTIF))
        self.assertEqual(vychozi.ltifr_a.hodnota, Decimal(2))
        self.assertEqual(vlastni.ltifr_a.hodnota, Decimal(4))
        self.assertEqual(vlastni.koeficient, Decimal(2_000_000))
        with self.assertRaises(ValueError):
            _spocitat(urazy, LEDEN, vstupy, date(2024, 1, 31), koeficient=0)
        with self.assertRaises(ValueError):
            _spocitat(urazy, LEDEN, vstupy, date(2024, 1, 31), koeficient=-1)
        with self.assertRaises(TypeError):
            _spocitat(urazy, LEDEN, vstupy, date(2024, 1, 31), koeficient=True)

    def test_jednodenni_dpn_a_dpn_delsi_nez_tri_dny(self) -> None:
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 1_000_000)]
        jeden = _spocitat([_uraz(date(2024, 1, 10), 1)], LEDEN, vstupy, date(2024, 1, 31))
        self.assertEqual(jeden.ltifr_a.citatel, 1)
        self.assertEqual(jeden.ltifr_a.hodnota, Decimal(1))
        self.assertEqual(jeden.ltifr_b.citatel, 0)
        self.assertEqual(jeden.ltifr_b.hodnota, Decimal(0))
        self.assertTrue(jeden.ltifr_b.uplny)

        ctyri = _spocitat([_uraz(date(2024, 1, 10), 4)], LEDEN, vstupy, date(2024, 1, 31))
        self.assertEqual(ctyri.ltifr_a.citatel, 1)
        self.assertEqual(ctyri.ltifr_b.citatel, 1)
        self.assertEqual(ctyri.ltifr_b.hodnota, Decimal(1))

    def test_smrtelny_s_dpn_i_bez_dpn_se_pocita_jednou(self) -> None:
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 1_000_000)]
        s_dpn = _spocitat(
            [_uraz(date(2024, 1, 5), 10, druh_urazu=DRUH_SMRTELNY)],
            LEDEN,
            vstupy,
            date(2024, 1, 31),
        )
        self.assertEqual(s_dpn.ltifr_a.citatel, 1)
        self.assertEqual(s_dpn.ltifr_b.citatel, 1)
        self.assertEqual(s_dpn.ltifr_a.hodnota, Decimal(1))

        bez_a_jednodenni = _spocitat(
            [
                _uraz(
                    date(2024, 1, 4),
                    None,
                    druh_urazu=DRUH_SMRTELNY,
                    bez_pracovni_neschopnosti=True,
                ),
                _uraz(date(2024, 1, 8), 1),
            ],
            LEDEN,
            vstupy,
            date(2024, 1, 31),
        )
        self.assertEqual(bez_a_jednodenni.ltifr_a.citatel, 2)
        self.assertEqual(bez_a_jednodenni.ltifr_b.citatel, 1)
        self.assertEqual(bez_a_jednodenni.ltifr_b.hodnota, Decimal(1))
        self.assertTrue(bez_a_jednodenni.ltisr_a.uplny)
        self.assertEqual(bez_a_jednodenni.ltisr_a.citatel, 1)

    def test_probihajici_dpn_se_zahrne_podle_delky_k_rozhodnemu_dni(self) -> None:
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 1_000_000)]
        vysledek = _spocitat(
            [_uraz(date(2024, 3, 1), 1, dpn_do=None)],
            BREZEN,
            vstupy,
            date(2024, 3, 4),
        )
        self.assertEqual(vysledek.ltifr_a.citatel, 1)
        self.assertEqual(vysledek.ltifr_b.citatel, 1)
        self.assertEqual(vysledek.ltisr_a.citatel, 4)
        self.assertEqual(vysledek.ltisr_b.citatel, 4)
        self.assertTrue(vysledek.ltisr_a.prubezny)
        self.assertTrue(vysledek.ltisr_b.prubezny)
        self.assertFalse(vysledek.ltisr_a.uplny)
        self.assertTrue(vysledek.ltisr_a.dostupny)
        self.assertEqual(vysledek.ltisr_a.hodnota, Decimal(4))
        self.assertFalse(vysledek.ltifr_a.prubezny)

    def test_tri_rezimy_dnu_meni_jen_ltisr(self) -> None:
        urazy = [
            _uraz(date(2024, 3, 1), 5),
            _uraz(date(2024, 3, 10), 11),
        ]
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 10_000)]
        rozhodny = date(2024, 3, 12)
        vsechny = _spocitat(urazy, BREZEN, vstupy, rozhodny, rozsah=ROZSAH_VSECHNY_DPN)
        ukoncene = _spocitat(
            urazy,
            BREZEN,
            vstupy,
            rozhodny,
            rozsah=ROZSAH_POUZE_UKONCENE_DPN,
        )
        probihajici = _spocitat(
            urazy,
            BREZEN,
            vstupy,
            rozhodny,
            rozsah=ROZSAH_POUZE_PROBIHAJICI_DPN,
        )
        self.assertEqual(vsechny.ltisr_a.citatel, 8)
        self.assertTrue(vsechny.ltisr_a.prubezny)
        self.assertEqual(vsechny.ltisr_a.hodnota, Decimal(800))
        self.assertEqual(ukoncene.ltisr_b.citatel, 5)
        self.assertTrue(ukoncene.ltisr_b.uplny)
        self.assertFalse(ukoncene.ltisr_b.prubezny)
        self.assertEqual(ukoncene.ltisr_b.hodnota, Decimal(500))
        self.assertEqual(probihajici.ltisr_a.citatel, 3)
        self.assertTrue(probihajici.ltisr_a.prubezny)
        self.assertEqual(
            {vsechny.ltifr_a.citatel, ukoncene.ltifr_a.citatel, probihajici.ltifr_a.citatel},
            {2},
        )
        self.assertEqual(
            {vsechny.ltifr_b.citatel, ukoncene.ltifr_b.citatel, probihajici.ltifr_b.citatel},
            {1},
        )

    def test_prechod_roku_a_vicelete_obdobi_ze_souhrnu(self) -> None:
        uraz = _uraz(date(2025, 12, 21), 26)
        rozhodny = date(2026, 1, 15)
        hodiny_2025 = _mesice(2025, 100_000)
        hodiny_2026 = _mesice(2026, 300_000)
        rok_2025 = _spocitat([uraz], ROK_2025, hodiny_2025, rozhodny)
        rok_2026 = _spocitat([uraz], ROK_2026, hodiny_2026, rozhodny)
        oba = _spocitat(
            [uraz],
            SledovaneObdobi(date(2025, 1, 1), date(2026, 12, 31)),
            hodiny_2025 + hodiny_2026,
            rozhodny,
        )
        self.assertEqual(rok_2025.ltisr_a.citatel, 11)
        self.assertEqual(rok_2025.ltisr_a.hodnota, Decimal(110))
        self.assertEqual(rok_2025.ltisr_b.citatel, 26)
        self.assertEqual(rok_2025.ltisr_b.hodnota, Decimal(260))
        self.assertEqual(rok_2026.ltisr_a.citatel, 15)
        self.assertEqual(rok_2026.ltisr_a.hodnota, Decimal(50))
        self.assertEqual(rok_2026.ltisr_b.citatel, 0)
        self.assertEqual(rok_2026.ltisr_b.hodnota, Decimal(0))
        self.assertTrue(rok_2026.ltisr_b.uplny)
        self.assertEqual(oba.ltisr_a.citatel, 26)
        self.assertEqual(oba.ltisr_b.citatel, 26)
        self.assertEqual(oba.ltisr_a.hodnota, Decimal(65))
        self.assertEqual(oba.ltisr_a.jmenovatel, 400_000)
        prumer_rocnich = (rok_2025.ltisr_a.hodnota + rok_2026.ltisr_a.hodnota) / 2
        self.assertNotEqual(oba.ltisr_a.hodnota, prumer_rocnich)
        self.assertEqual(oba.ltifr_a.citatel, 1)
        self.assertEqual(oba.ltifr_a.hodnota, Decimal("2.5"))
        self.assertNotEqual(
            oba.ltifr_a.hodnota,
            (rok_2025.ltifr_a.hodnota + rok_2026.ltifr_a.hodnota) / 2,
        )

    def test_vice_urazu_ve_dvou_letech_neni_prumer_mesicnich_ani_rocnich_sazeb(self) -> None:
        urazy = [
            _uraz(date(2024, 6, 1), 1),
            _uraz(date(2025, 6, 1), 1),
        ]
        rozhodny = date(2025, 12, 31)
        rok_2024 = _spocitat(urazy, ROK_2024, _mesice(2024, 100_000), rozhodny)
        rok_2025 = _spocitat(urazy, ROK_2025, _mesice(2025, 300_000), rozhodny)
        oba = _spocitat(
            urazy,
            SledovaneObdobi(date(2024, 1, 1), date(2025, 12, 31)),
            _mesice(2024, 100_000) + _mesice(2025, 300_000),
            rozhodny,
        )
        self.assertEqual(rok_2024.ltifr_a.hodnota, Decimal(10))
        self.assertEqual(rok_2025.ltifr_a.hodnota, Decimal(1_000_000) / Decimal(300_000))
        self.assertEqual(oba.ltifr_a.citatel, 2)
        self.assertEqual(oba.ltifr_a.hodnota, Decimal(5))
        self.assertNotEqual(
            oba.ltifr_a.hodnota,
            (rok_2024.ltifr_a.hodnota + rok_2025.ltifr_a.hodnota) / 2,
        )
        self.assertNotEqual(
            rok_2025.ltifr_a.hodnota,
            rok_2025.ltifr_a.hodnota.quantize(Decimal("0.01")),
        )

    def test_mezivysledek_se_nezaokrouhluje(self) -> None:
        vysledek = _spocitat(
            [_uraz(date(2024, 1, 10), 1)],
            LEDEN,
            [MesicniStatistickyVstup(2024, 1, None, 300_000)],
            date(2024, 1, 31),
        )
        self.assertEqual(
            vysledek.ltifr_a.hodnota,
            Decimal(1_000_000) / Decimal(300_000),
        )
        self.assertNotEqual(
            vysledek.ltifr_a.hodnota,
            vysledek.ltifr_a.hodnota.quantize(Decimal("0.01")),
        )

    def test_nulovy_citatel_je_skutecna_nula(self) -> None:
        bez = _uraz(
            date(2024, 1, 10),
            None,
            druh_urazu=DRUH_S_DPN_NEPRESAHUJICI_3,
        )
        vysledek = _spocitat(
            [bez],
            LEDEN,
            [MesicniStatistickyVstup(2024, 1, None, 80_000)],
            date(2024, 1, 31),
        )
        self.assertEqual(vysledek.ltifr_a.hodnota, Decimal(0))
        self.assertEqual(vysledek.ltifr_b.hodnota, Decimal(0))
        self.assertEqual(vysledek.ltisr_a.hodnota, Decimal(0))
        self.assertEqual(vysledek.ltisr_b.hodnota, Decimal(0))
        self.assertTrue(vysledek.ltifr_a.uplny)
        self.assertTrue(vysledek.ltisr_a.uplny)
        self.assertEqual(vysledek.ltifr_a.citatel, 0)

    def test_nulovy_chybejici_a_neuplny_jmenovatel(self) -> None:
        uraz = [_uraz(date(2024, 1, 10), 4)]
        nulovy = _spocitat(
            uraz,
            LEDEN,
            [MesicniStatistickyVstup(2024, 1, None, 0)],
            date(2024, 1, 31),
        )
        self.assertIsNone(nulovy.ltifr_a.hodnota)
        self.assertFalse(nulovy.ltifr_a.dostupny)
        self.assertIsNone(nulovy.ltifr_a.jmenovatel)
        self.assertEqual(nulovy.ltifr_a.duvod, DUVOD_NULOVE_HODINY)
        self.assertEqual(nulovy.ltifr_a.citatel, 1)
        self.assertIsNone(nulovy.ltisr_b.hodnota)

        chybejici = _spocitat(
            uraz,
            LEDEN,
            [MesicniStatistickyVstup(2024, 1, None, None)],
            date(2024, 1, 31),
        )
        self.assertIsNone(chybejici.ltifr_a.hodnota)
        self.assertEqual(chybejici.ltifr_a.duvod, DUVOD_CHYBEJICI_HODINY)

        bez_mesice = _spocitat(
            uraz,
            SledovaneObdobi(date(2024, 1, 1), date(2024, 1, 15)),
            [MesicniStatistickyVstup(2024, 1, None, 500_000)],
            date(2024, 1, 15),
        )
        self.assertIsNone(bez_mesice.ltifr_b.hodnota)
        self.assertEqual(bez_mesice.ltifr_b.duvod, DUVOD_ZADNY_UPLNY_MESIC)

        neuplne = _spocitat(
            uraz,
            SledovaneObdobi(date(2024, 1, 1), date(2024, 2, 15)),
            [
                MesicniStatistickyVstup(2024, 1, None, 400_000),
                MesicniStatistickyVstup(2024, 2, None, 100_000),
            ],
            date(2024, 2, 15),
        )
        self.assertIsNone(neuplne.ltifr_a.hodnota)
        self.assertIsNone(neuplne.ltifr_a.jmenovatel)
        self.assertEqual(neuplne.ltifr_a.duvod, DUVOD_HODINY_NEUPLNEHO_OBDOBI)
        self.assertIsNone(neuplne.ltisr_a.hodnota)
        self.assertNotEqual(neuplne.ltifr_a.hodnota, Decimal(1) * Decimal(1_000_000) / Decimal(400_000))

    def test_neuplny_citatel_neni_uplny_vysledek(self) -> None:
        nejasny = _uraz(date(2024, 1, 12), None, druh_urazu=DRUH_S_DPN_DELSI_NEZ_3)
        jasny = _uraz(date(2024, 1, 3), 2)
        neplatny = _uraz(date(2024, 1, 20), 2, dpn_do=date(2024, 1, 19))
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 1_000_000)]
        ltifr = _spocitat([jasny, nejasny], LEDEN, vstupy, date(2024, 1, 31))
        self.assertEqual(ltifr.ltifr_a.citatel, 1)
        self.assertEqual(ltifr.ltifr_a.hodnota, Decimal(1))
        self.assertTrue(ltifr.ltifr_a.dostupny)
        self.assertFalse(ltifr.ltifr_a.uplny)
        self.assertFalse(ltifr.ltifr_a.citatel_uplny)
        self.assertEqual(ltifr.ltifr_a.duvod, DUVOD_NEJEDNOZNACNA_KLASIFIKACE)
        self.assertEqual(ltifr.ltifr_b.citatel, 0)
        self.assertEqual(ltifr.ltifr_b.hodnota, Decimal(0))
        self.assertFalse(ltifr.ltifr_b.uplny)

        ltisr = _spocitat([jasny, neplatny], LEDEN, vstupy, date(2024, 1, 31))
        self.assertEqual(ltisr.ltisr_a.citatel, 2)
        self.assertEqual(ltisr.ltisr_a.hodnota, Decimal(2))
        self.assertFalse(ltisr.ltisr_a.uplny)
        self.assertFalse(ltisr.ltisr_a.citatel_uplny)
        self.assertTrue(ltisr.ltisr_a.dostupny)
