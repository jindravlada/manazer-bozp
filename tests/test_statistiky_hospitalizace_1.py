"""Hospitalizace: skutečné dny, metodika profilu a nezávislost na DPN."""

from __future__ import annotations

import inspect
import unittest
from datetime import date

from moduly.statistiky.jadro import hospitalizace as hospitalizace_modul
from moduly.statistiky.jadro.dny_dpn import STAV_NEUPLNY, STAV_PRUBEZNY, STAV_UPLNY, spocitat_dny_dpn
from moduly.statistiky.jadro.druhy import DRUH_ZAVAZNY
from moduly.statistiky.jadro.hospitalizace import (
    DUVOD_DELKA_HOSPITALIZACE_BEZ_POTVRZENI,
    DUVOD_HISTORICKA_DELKA_HOSPITALIZACE_BEZ_ROZLOZENI,
    DUVOD_NELZE_VYLOUCIT_DEN_HOSPITALIZACE,
    DUVOD_NEZNAMA_HOSPITALIZACE,
    DUVOD_NEZNAMY_STAV_HISTORICKE_HOSPITALIZACE,
    DUVOD_ROZPOR_HOSPITALIZACE,
    DUVOD_VICENASOBNA_HISTORICKA_DELKA,
    METODA_DNU_HOSPITALIZACE_A,
    METODA_DNU_HOSPITALIZACE_B,
    spocitat_hospitalizaci,
)
from moduly.statistiky.jadro.ltif import spocitat_ltif
from moduly.statistiky.jadro.modely import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    Hospitalizace,
    MesicniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.profil import (
    METODA_DNU_DPN_B,
    STANDARDNI_STATISTIKA,
    StatistickyProfil,
    spocitat_podle_profilu,
)
from moduly.statistiky.jadro.vypocet import (
    klasifikovat_pracovni_uraz,
    spocitat_absolutni_ukazatele,
)

LEDEN = SledovaneObdobi(date(2024, 1, 1), date(2024, 1, 31))
BREZEN = SledovaneObdobi(date(2024, 3, 1), date(2024, 3, 31))
PROSINEC = SledovaneObdobi(date(2025, 12, 1), date(2025, 12, 31))
LEDEN_2026 = SledovaneObdobi(date(2026, 1, 1), date(2026, 1, 31))


def _uraz(**kwargs) -> AnonymizovanyPracovniUraz:
    data = {"datum_vzniku": date(2024, 1, 10), "zdroj": ZDROJ_KNIHA_URAZU}
    data.update(kwargs)
    return AnonymizovanyPracovniUraz(**data)


def _h(zacatek: date, konec: date | None = None) -> Hospitalizace:
    if konec is None:
        konec = zacatek
    return Hospitalizace(zahajeni=zacatek, ukonceni=konec)


def _spocitat(urazy, obdobi, rozhodny, **kwargs):
    return spocitat_hospitalizaci(urazy, obdobi, rozhodny_den=rozhodny, **kwargs)


class HospitalizaceTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_modul_nepouziva_systemove_datum(self) -> None:
        zdroj = inspect.getsource(hospitalizace_modul)
        self.assertNotIn(".today(", zdroj)
        self.assertNotIn(".now(", zdroj)

    def test_standardni_profil_ma_vychozi_parametry_hospitalizace(self) -> None:
        profil = STANDARDNI_STATISTIKA
        self.assertEqual(profil.minimalni_delka_hospitalizace, 1)
        self.assertTrue(profil.zahrnout_den_vzniku_hospitalizace)
        self.assertEqual(profil.metoda_dnu_hospitalizace, METODA_DNU_HOSPITALIZACE_A)
        with self.assertRaises(ValueError):
            StatistickyProfil("p", "P", minimalni_delka_hospitalizace=0)
        with self.assertRaises(ValueError):
            StatistickyProfil("p", "P", metoda_dnu_hospitalizace="c")
        with self.assertRaises(TypeError):
            StatistickyProfil("p", "P", zahrnout_den_vzniku_hospitalizace="ano")  # type: ignore[arg-type]

    def test_prazdny_vstup_a_potvrzena_absence(self) -> None:
        prazdne = _spocitat([], LEDEN, date(2024, 1, 31))
        self.assertEqual(prazdne.pocet_urazu.hodnota, 0)
        self.assertEqual(prazdne.pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(prazdne.skutecne_dny.stav, STAV_UPLNY)
        bez = _spocitat(
            [_uraz(stav_hospitalizace=STAV_HOSPITALIZACE_NE, druh_urazu=DRUH_ZAVAZNY)],
            LEDEN,
            date(2024, 1, 31),
        )
        self.assertEqual(bez.pocet_urazu.hodnota, 0)
        self.assertEqual(bez.skutecne_dny.hodnota, 0)
        self.assertEqual(bez.metodicke_dny.hodnota, 0)
        self.assertEqual(bez.pocet_urazu.stav, STAV_UPLNY)
        self.assertNotEqual(bez.skutecne_dny.hodnota, 6)

    def test_neznamy_stav_neni_absence_a_zavazny_druh_neda_delku(self) -> None:
        vysledek = _spocitat(
            [_uraz(druh_urazu=DRUH_ZAVAZNY)],
            LEDEN,
            date(2024, 1, 31),
        )
        self.assertEqual(vysledek.pocet_urazu.hodnota, 0)
        self.assertEqual(vysledek.pocet_urazu.stav, STAV_NEUPLNY)
        self.assertIn(DUVOD_NEZNAMA_HOSPITALIZACE, vysledek.pocet_urazu.duvod or "")
        self.assertEqual(vysledek.skutecne_dny.hodnota, 0)
        self.assertEqual(vysledek.skutecne_dny.stav, STAV_NEUPLNY)
        self.assertNotEqual(vysledek.metodicke_dny.hodnota, 6)

    def test_jednodenni_a_vice_hospitalizaci_vcetne_prekryvu(self) -> None:
        jeden_den = _spocitat(
            [_uraz(stav_hospitalizace=STAV_HOSPITALIZACE_ANO, hospitalizace=(_h(date(2024, 1, 10)),))],
            LEDEN,
            date(2024, 1, 31),
        )
        self.assertEqual(jeden_den.pocet_urazu.hodnota, 1)
        self.assertEqual(jeden_den.skutecne_dny.hodnota, 1)
        self.assertEqual(jeden_den.metodicke_dny.hodnota, 1)
        self.assertEqual(jeden_den.pocet_urazu.stav, STAV_UPLNY)

        vice = _uraz(
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(
                _h(date(2024, 1, 1), date(2024, 1, 2)),
                _h(date(2024, 1, 10), date(2024, 1, 12)),
            ),
        )
        prekryv = _uraz(
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(
                _h(date(2024, 1, 1), date(2024, 1, 10)),
                _h(date(2024, 1, 8), date(2024, 1, 12)),
            ),
        )
        oddelene = _spocitat([vice], LEDEN, date(2024, 1, 31))
        spolecne = _spocitat([prekryv], LEDEN, date(2024, 1, 31))
        self.assertEqual(oddelene.pocet_urazu.hodnota, 1)
        self.assertEqual(oddelene.skutecne_dny.hodnota, 5)
        self.assertEqual(spolecne.pocet_urazu.hodnota, 1)
        self.assertEqual(spolecne.skutecne_dny.hodnota, 12)
        self.assertEqual(spolecne.metodicke_dny.hodnota, 12)
        dva_lide = _spocitat([vice, prekryv], LEDEN, date(2024, 1, 31))
        self.assertEqual(dva_lide.pocet_urazu.hodnota, 2)
        self.assertEqual(dva_lide.skutecne_dny.hodnota, 17)

    def test_probihajici_hospitalizace_a_konec_obdobi(self) -> None:
        otevrene = _uraz(
            datum_vzniku=date(2024, 3, 1),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(Hospitalizace(zahajeni=date(2024, 3, 1)),),
        )
        v_mesici = _spocitat([otevrene], BREZEN, date(2024, 3, 3))
        self.assertEqual(v_mesici.pocet_urazu.hodnota, 1)
        self.assertEqual(v_mesici.pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(v_mesici.skutecne_dny.hodnota, 3)
        self.assertEqual(v_mesici.skutecne_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(v_mesici.metodicke_dny.hodnota, 3)
        self.assertEqual(v_mesici.metodicke_dny.stav, STAV_PRUBEZNY)

        po_konci = _spocitat([otevrene], BREZEN, date(2024, 4, 10))
        metoda_b = _spocitat(
            [otevrene],
            BREZEN,
            date(2024, 4, 10),
            metoda=METODA_DNU_HOSPITALIZACE_B,
        )
        self.assertEqual(po_konci.skutecne_dny.hodnota, 31)
        self.assertEqual(po_konci.skutecne_dny.stav, STAV_UPLNY)
        self.assertEqual(po_konci.metodicke_dny.hodnota, 31)
        self.assertEqual(po_konci.metodicke_dny.stav, STAV_UPLNY)
        self.assertEqual(metoda_b.skutecne_dny.hodnota, 31)
        self.assertEqual(metoda_b.metodicke_dny.hodnota, 41)
        self.assertEqual(metoda_b.metodicke_dny.stav, STAV_PRUBEZNY)

    def test_prechod_mesice_a_roku_a_obe_metody(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2025, 12, 21),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2025, 12, 21), date(2026, 1, 15)),),
        )
        rozhodny = date(2026, 1, 15)
        prosinec_a = _spocitat([uraz], PROSINEC, rozhodny)
        prosinec_b = _spocitat([uraz], PROSINEC, rozhodny, metoda=METODA_DNU_HOSPITALIZACE_B)
        leden_a = _spocitat([uraz], LEDEN_2026, rozhodny)
        leden_b = _spocitat([uraz], LEDEN_2026, rozhodny, metoda=METODA_DNU_HOSPITALIZACE_B)
        self.assertEqual(prosinec_a.pocet_urazu.hodnota, 1)
        self.assertEqual(prosinec_a.skutecne_dny.hodnota, 11)
        self.assertEqual(prosinec_a.metodicke_dny.hodnota, 11)
        self.assertEqual(prosinec_b.metodicke_dny.hodnota, 26)
        self.assertEqual(prosinec_b.skutecne_dny.hodnota, 11)
        self.assertEqual(leden_a.pocet_urazu.hodnota, 0)
        self.assertEqual(leden_a.skutecne_dny.hodnota, 15)
        self.assertEqual(leden_a.metodicke_dny.hodnota, 15)
        self.assertEqual(leden_b.metodicke_dny.hodnota, 0)
        self.assertEqual(leden_b.pocet_urazu.hodnota, 0)

    def test_den_vzniku_a_minimalni_delka(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 1, 10),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 1, 10), date(2024, 1, 14)),),
        )
        vcetne = _spocitat([uraz], LEDEN, date(2024, 1, 31))
        bez_dne = _spocitat([uraz], LEDEN, date(2024, 1, 31), zahrnout_den_vzniku=False)
        mimo = _spocitat(
            [
                _uraz(
                    datum_vzniku=date(2024, 1, 1),
                    stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                    hospitalizace=(_h(date(2024, 1, 3), date(2024, 1, 5)),),
                )
            ],
            LEDEN,
            date(2024, 1, 31),
            zahrnout_den_vzniku=False,
        )
        self.assertEqual(vcetne.skutecne_dny.hodnota, 5)
        self.assertEqual(vcetne.metodicke_dny.hodnota, 5)
        self.assertEqual(bez_dne.skutecne_dny.hodnota, 5)
        self.assertEqual(bez_dne.metodicke_dny.hodnota, 4)
        self.assertEqual(bez_dne.pocet_urazu.hodnota, 1)
        self.assertEqual(mimo.metodicke_dny.hodnota, 3)

        tri = _uraz(
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 1, 10), date(2024, 1, 12)),),
        )
        hranice = _spocitat([tri], LEDEN, date(2024, 1, 31), minimalni_delka=3)
        nad = _spocitat([tri], LEDEN, date(2024, 1, 31), minimalni_delka=4)
        self.assertEqual(hranice.metodicke_dny.hodnota, 3)
        self.assertEqual(hranice.skutecne_dny.hodnota, 3)
        self.assertEqual(nad.metodicke_dny.hodnota, 0)
        self.assertEqual(nad.metodicke_dny.stav, STAV_UPLNY)
        self.assertEqual(nad.skutecne_dny.hodnota, 3)
        self.assertEqual(nad.pocet_urazu.hodnota, 1)

    def test_minimum_u_probihajici_hospitalizace(self) -> None:
        otevrene = _uraz(
            datum_vzniku=date(2024, 3, 1),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(Hospitalizace(zahajeni=date(2024, 3, 1)),),
        )
        pod = _spocitat([otevrene], BREZEN, date(2024, 3, 2), minimalni_delka=4)
        self.assertEqual(pod.metodicke_dny.hodnota, 0)
        self.assertEqual(pod.metodicke_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(pod.skutecne_dny.hodnota, 2)
        self.assertEqual(pod.pocet_urazu.hodnota, 1)

        znamy = _uraz(
            datum_vzniku=date(2024, 3, 1),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 3, 1), date(2024, 3, 3)),),
        )
        nestihne = _spocitat([znamy], BREZEN, date(2024, 3, 2), minimalni_delka=5)
        stihne = _spocitat([znamy], BREZEN, date(2024, 3, 2), minimalni_delka=3)
        self.assertEqual(nestihne.metodicke_dny.hodnota, 0)
        self.assertEqual(nestihne.metodicke_dny.stav, STAV_UPLNY)
        self.assertEqual(nestihne.skutecne_dny.stav, STAV_PRUBEZNY)
        self.assertEqual(stihne.metodicke_dny.hodnota, 0)
        self.assertEqual(stihne.metodicke_dny.stav, STAV_PRUBEZNY)

    def test_historie_a_neuplne_udaje(self) -> None:
        historicky = _uraz(
            datum_vzniku=date(2024, 3, 1),
            zdroj=ZDROJ_HISTORICKY,
            hospitalizace=(
                Hospitalizace(znama_delka=12, znama_delka_plati_k_rozhodnemu_dni=True),
            ),
        )
        rozhodny = date(2024, 3, 31)
        metoda_b = _spocitat([historicky], BREZEN, rozhodny, metoda=METODA_DNU_HOSPITALIZACE_B)
        metoda_a = _spocitat([historicky], BREZEN, rozhodny)
        self.assertEqual(metoda_b.pocet_urazu.hodnota, 1)
        self.assertEqual(metoda_b.pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(metoda_b.skutecne_dny.hodnota, 0)
        self.assertEqual(metoda_b.skutecne_dny.stav, STAV_NEUPLNY)
        self.assertIn(
            DUVOD_HISTORICKA_DELKA_HOSPITALIZACE_BEZ_ROZLOZENI,
            metoda_b.skutecne_dny.duvod or "",
        )
        self.assertEqual(metoda_a.metodicke_dny.hodnota, 0)
        self.assertEqual(metoda_a.metodicke_dny.stav, STAV_NEUPLNY)
        self.assertEqual(metoda_b.metodicke_dny.hodnota, 12)
        self.assertEqual(metoda_b.metodicke_dny.stav, STAV_NEUPLNY)
        self.assertIn(
            DUVOD_NEZNAMY_STAV_HISTORICKE_HOSPITALIZACE,
            metoda_b.metodicke_dny.duvod or "",
        )

        bez_priznaku = _spocitat(
            [
                _uraz(
                    datum_vzniku=date(2024, 3, 1),
                    zdroj=ZDROJ_HISTORICKY,
                    hospitalizace=(Hospitalizace(znama_delka=12),),
                )
            ],
            BREZEN,
            rozhodny,
            metoda=METODA_DNU_HOSPITALIZACE_B,
        )
        self.assertEqual(bez_priznaku.metodicke_dny.hodnota, 0)
        self.assertNotEqual(bez_priznaku.metodicke_dny.hodnota, 12)
        self.assertIn(
            DUVOD_DELKA_HOSPITALIZACE_BEZ_POTVRZENI,
            bez_priznaku.pocet_urazu.duvod or "",
        )

        bez_vylouceni = _spocitat(
            [historicky],
            BREZEN,
            rozhodny,
            metoda=METODA_DNU_HOSPITALIZACE_B,
            zahrnout_den_vzniku=False,
        )
        self.assertEqual(bez_vylouceni.metodicke_dny.hodnota, 0)
        self.assertIn(
            DUVOD_NELZE_VYLOUCIT_DEN_HOSPITALIZACE,
            bez_vylouceni.metodicke_dny.duvod or "",
        )
        self.assertNotEqual(bez_vylouceni.metodicke_dny.hodnota, 11)

        pod_minimem = _spocitat(
            [historicky],
            BREZEN,
            rozhodny,
            metoda=METODA_DNU_HOSPITALIZACE_B,
            minimalni_delka=20,
        )
        self.assertEqual(pod_minimem.metodicke_dny.hodnota, 0)
        self.assertEqual(pod_minimem.metodicke_dny.stav, STAV_UPLNY)
        self.assertEqual(pod_minimem.pocet_urazu.hodnota, 1)

        dve = _uraz(
            datum_vzniku=date(2024, 3, 1),
            zdroj=ZDROJ_HISTORICKY,
            hospitalizace=(
                Hospitalizace(znama_delka=5, znama_delka_plati_k_rozhodnemu_dni=True),
                Hospitalizace(znama_delka=7, znama_delka_plati_k_rozhodnemu_dni=True),
            ),
        )
        nesoucet = _spocitat([dve], BREZEN, rozhodny, metoda=METODA_DNU_HOSPITALIZACE_B)
        self.assertEqual(nesoucet.pocet_urazu.hodnota, 1)
        self.assertEqual(nesoucet.metodicke_dny.hodnota, 0)
        self.assertIn(DUVOD_VICENASOBNA_HISTORICKA_DELKA, nesoucet.metodicke_dny.duvod or "")
        self.assertNotEqual(nesoucet.metodicke_dny.hodnota, 12)

        neplatne = _spocitat(
            [
                _uraz(
                    datum_vzniku=date(2024, 3, 5),
                    stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                    hospitalizace=(Hospitalizace(zahajeni=date(2024, 3, 5), ukonceni=date(2024, 3, 1)),),
                )
            ],
            BREZEN,
            rozhodny,
        )
        self.assertEqual(neplatne.pocet_urazu.hodnota, 0)
        self.assertEqual(neplatne.pocet_urazu.stav, STAV_NEUPLNY)
        self.assertEqual(neplatne.skutecne_dny.hodnota, 0)

        rozpor = _spocitat(
            [
                _uraz(
                    datum_vzniku=date(2024, 3, 1),
                    stav_hospitalizace=STAV_HOSPITALIZACE_NE,
                    hospitalizace=(_h(date(2024, 3, 1), date(2024, 3, 4)),),
                )
            ],
            BREZEN,
            rozhodny,
        )
        self.assertEqual(rozpor.pocet_urazu.hodnota, 0)
        self.assertEqual(rozpor.pocet_urazu.stav, STAV_NEUPLNY)
        self.assertIn(DUVOD_ROZPOR_HOSPITALIZACE, rozpor.pocet_urazu.duvod or "")
        self.assertEqual(rozpor.skutecne_dny.hodnota, 4)
        self.assertEqual(rozpor.skutecne_dny.stav, STAV_NEUPLNY)

    def test_parametry_hospitalizace_jsou_nezavisle_na_dpn(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 3, 1),
            dpn_od=date(2024, 3, 1),
            dpn_do=date(2024, 3, 5),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 3, 1), date(2024, 3, 4)),),
        )
        bez_udaje = AnonymizovanyPracovniUraz(
            datum_vzniku=date(2024, 3, 1),
            dpn_od=date(2024, 3, 1),
            dpn_do=date(2024, 3, 5),
            zdroj=ZDROJ_KNIHA_URAZU,
        )
        rozhodny = date(2024, 3, 31)
        vstupy = [MesicniStatistickyVstup(2024, 3, None, 8_000)]
        self.assertEqual(
            klasifikovat_pracovni_uraz(uraz, BREZEN, rozhodny_den=rozhodny),
            klasifikovat_pracovni_uraz(bez_udaje, BREZEN, rozhodny_den=rozhodny),
        )
        self.assertEqual(
            spocitat_absolutni_ukazatele([uraz], BREZEN, rozhodny_den=rozhodny),
            spocitat_absolutni_ukazatele([bez_udaje], BREZEN, rozhodny_den=rozhodny),
        )
        self.assertEqual(
            spocitat_dny_dpn([uraz], BREZEN, rozhodny_den=rozhodny),
            spocitat_dny_dpn([bez_udaje], BREZEN, rozhodny_den=rozhodny),
        )
        self.assertEqual(
            spocitat_ltif([uraz], BREZEN, vstupy, rozhodny_den=rozhodny),
            spocitat_ltif([bez_udaje], BREZEN, vstupy, rozhodny_den=rozhodny),
        )

        hosp = StatistickyProfil(
            "h",
            "Hospitalizace",
            minimalni_delka_hospitalizace=10,
            zahrnout_den_vzniku_hospitalizace=False,
            metoda_dnu_hospitalizace=METODA_DNU_HOSPITALIZACE_B,
        )
        dpn = StatistickyProfil(
            "d",
            "DPN",
            minimalni_delka_dpn_soucet=10,
            zahrnout_den_vzniku_urazu=False,
            metoda_dnu_dpn=METODA_DNU_DPN_B,
        )
        podle_hosp = spocitat_podle_profilu(
            [uraz], BREZEN, vstupy, rozhodny_den=rozhodny, profil=hosp
        )
        podle_dpn = spocitat_podle_profilu(
            [uraz], BREZEN, vstupy, rozhodny_den=rozhodny, profil=dpn
        )
        standard = spocitat_podle_profilu(
            [uraz], BREZEN, vstupy, rozhodny_den=rozhodny, profil=STANDARDNI_STATISTIKA
        )
        self.assertEqual(podle_hosp.metodicke_dny, standard.metodicke_dny)
        self.assertEqual(podle_hosp.ltifr.hodnota, standard.ltifr.hodnota)
        self.assertEqual(podle_hosp.hospitalizace.pocet_urazu.hodnota, 1)
        self.assertEqual(podle_hosp.hospitalizace.skutecne_dny.hodnota, 4)
        self.assertEqual(podle_hosp.hospitalizace.metodicke_dny.hodnota, 0)
        self.assertEqual(podle_dpn.hospitalizace.skutecne_dny.hodnota, 4)
        self.assertEqual(podle_dpn.hospitalizace.metodicke_dny.hodnota, 4)
        self.assertEqual(podle_dpn.metodicke_dny.hodnota, 0)
        self.assertNotEqual(podle_dpn.metodicke_dny, standard.metodicke_dny)

    def test_otisk_hospitalizace_se_po_zmene_profilu_nemeni(self) -> None:
        uraz = _uraz(
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 1, 10), date(2024, 1, 13)),),
        )
        profil = StatistickyProfil("p", "P", minimalni_delka_hospitalizace=1)
        vstupy = [MesicniStatistickyVstup(2024, 1, None, 1_000)]
        prvni = spocitat_podle_profilu(
            [uraz], LEDEN, vstupy, rozhodny_den=date(2024, 1, 31), profil=profil
        )
        profil.zmenit(minimalni_delka_hospitalizace=10, metoda_dnu_hospitalizace=METODA_DNU_HOSPITALIZACE_B)
        druhy = spocitat_podle_profilu(
            [uraz], LEDEN, vstupy, rozhodny_den=date(2024, 1, 31), profil=profil
        )
        self.assertEqual(prvni.otisk.minimalni_delka_hospitalizace, 1)
        self.assertEqual(prvni.hospitalizace.metodicke_dny.hodnota, 4)
        self.assertEqual(druhy.otisk.minimalni_delka_hospitalizace, 10)
        self.assertEqual(druhy.otisk.metoda_dnu_hospitalizace, METODA_DNU_HOSPITALIZACE_B)
        self.assertEqual(druhy.hospitalizace.metodicke_dny.hodnota, 0)
        self.assertEqual(prvni.hospitalizace.skutecne_dny, druhy.hospitalizace.skutecne_dny)

    def test_metodicky_pocet_je_nezavisly_na_skutecnem_poctu(self) -> None:
        pet = _uraz(
            datum_vzniku=date(2024, 1, 10),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 1, 10), date(2024, 1, 14)),),
        )
        jeden = _uraz(
            datum_vzniku=date(2024, 1, 20),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 1, 20)),),
        )
        rozhodny = date(2024, 1, 31)
        zaklad = _spocitat([pet, jeden], LEDEN, rozhodny)
        self.assertEqual(zaklad.pocet_urazu.hodnota, 2)
        self.assertEqual(zaklad.metodicky_pocet_urazu.hodnota, 2)
        self.assertEqual(zaklad.metodicky_pocet_urazu.stav, STAV_UPLNY)

        bez_dne = _spocitat([jeden], LEDEN, rozhodny, zahrnout_den_vzniku=False)
        self.assertEqual(bez_dne.pocet_urazu.hodnota, 1)
        self.assertEqual(bez_dne.metodicky_pocet_urazu.hodnota, 0)
        self.assertEqual(bez_dne.metodicky_pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(bez_dne.skutecne_dny.hodnota, 1)

        nad_minimem = _spocitat([pet], LEDEN, rozhodny, minimalni_delka=5)
        pod_minimem = _spocitat([pet], LEDEN, rozhodny, minimalni_delka=6)
        po_vylouceni = _spocitat(
            [pet],
            LEDEN,
            rozhodny,
            zahrnout_den_vzniku=False,
            minimalni_delka=5,
        )
        self.assertEqual(nad_minimem.pocet_urazu.hodnota, 1)
        self.assertEqual(nad_minimem.metodicky_pocet_urazu.hodnota, 1)
        self.assertEqual(pod_minimem.metodicky_pocet_urazu.hodnota, 0)
        self.assertEqual(pod_minimem.metodicky_pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(pod_minimem.pocet_urazu.hodnota, 1)
        self.assertEqual(po_vylouceni.metodicky_pocet_urazu.hodnota, 0)
        self.assertEqual(po_vylouceni.pocet_urazu.hodnota, 1)

        otevrene = _uraz(
            datum_vzniku=date(2024, 3, 1),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(Hospitalizace(zahajeni=date(2024, 3, 1)),),
        )
        jeste_ne = _spocitat([otevrene], BREZEN, date(2024, 3, 2), minimalni_delka=4)
        uz_ano = _spocitat([otevrene], BREZEN, date(2024, 3, 4), minimalni_delka=4)
        self.assertEqual(jeste_ne.pocet_urazu.hodnota, 1)
        self.assertEqual(jeste_ne.pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(jeste_ne.metodicky_pocet_urazu.hodnota, 0)
        self.assertEqual(jeste_ne.metodicky_pocet_urazu.stav, STAV_PRUBEZNY)
        self.assertEqual(uz_ano.metodicky_pocet_urazu.hodnota, 1)
        self.assertEqual(uz_ano.metodicky_pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(uz_ano.metodicke_dny.stav, STAV_PRUBEZNY)

        dosahne = _uraz(
            datum_vzniku=date(2024, 3, 1),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 3, 1), date(2024, 3, 5)),),
        )
        nedosahne = _uraz(
            datum_vzniku=date(2024, 3, 1),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2024, 3, 1), date(2024, 3, 3)),),
        )
        bude = _spocitat([dosahne], BREZEN, date(2024, 3, 2), minimalni_delka=4)
        nebude = _spocitat([nedosahne], BREZEN, date(2024, 3, 2), minimalni_delka=5)
        self.assertEqual(bude.metodicky_pocet_urazu.hodnota, 0)
        self.assertEqual(bude.metodicky_pocet_urazu.stav, STAV_PRUBEZNY)
        self.assertEqual(bude.pocet_urazu.hodnota, 1)
        self.assertEqual(nebude.metodicky_pocet_urazu.hodnota, 0)
        self.assertEqual(nebude.metodicky_pocet_urazu.stav, STAV_UPLNY)

        pres_rok = _uraz(
            datum_vzniku=date(2025, 12, 21),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(_h(date(2025, 12, 21), date(2026, 1, 15)),),
        )
        prosinec = _spocitat([pres_rok], PROSINEC, date(2026, 1, 15))
        leden = _spocitat(
            [pres_rok],
            LEDEN_2026,
            date(2026, 1, 15),
            metoda=METODA_DNU_HOSPITALIZACE_B,
        )
        self.assertEqual(prosinec.metodicky_pocet_urazu.hodnota, 1)
        self.assertEqual(leden.pocet_urazu.hodnota, 0)
        self.assertEqual(leden.metodicky_pocet_urazu.hodnota, 0)
        self.assertEqual(leden.skutecne_dny.hodnota, 15)
        self.assertEqual(leden.metodicke_dny.hodnota, 0)

        historicky = _uraz(
            datum_vzniku=date(2024, 3, 1),
            zdroj=ZDROJ_HISTORICKY,
            hospitalizace=(
                Hospitalizace(znama_delka=12, znama_delka_plati_k_rozhodnemu_dni=True),
            ),
        )
        historie = _spocitat([historicky], BREZEN, date(2024, 3, 31))
        self.assertEqual(historie.pocet_urazu.hodnota, 1)
        self.assertEqual(historie.metodicky_pocet_urazu.hodnota, 1)
        self.assertEqual(historie.metodicky_pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(historie.metodicke_dny.hodnota, 0)
        self.assertEqual(historie.metodicke_dny.stav, STAV_NEUPLNY)
        bez_dne_historie = _spocitat(
            [historicky],
            BREZEN,
            date(2024, 3, 31),
            zahrnout_den_vzniku=False,
        )
        self.assertEqual(bez_dne_historie.pocet_urazu.hodnota, 1)
        self.assertEqual(bez_dne_historie.metodicky_pocet_urazu.hodnota, 0)
        self.assertEqual(bez_dne_historie.metodicky_pocet_urazu.stav, STAV_NEUPLNY)
        self.assertIn(
            DUVOD_NELZE_VYLOUCIT_DEN_HOSPITALIZACE,
            bez_dne_historie.metodicky_pocet_urazu.duvod or "",
        )

    def test_jeste_nezacata_hospitalizace_se_nezapocita(self) -> None:
        uraz = _uraz(
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=(Hospitalizace(zahajeni=date(2024, 2, 1), ukonceni=date(2024, 2, 3)),),
        )
        vysledek = _spocitat([uraz], LEDEN, date(2024, 1, 31))
        self.assertEqual(vysledek.pocet_urazu.hodnota, 0)
        self.assertEqual(vysledek.pocet_urazu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.skutecne_dny.hodnota, 0)
        self.assertEqual(vysledek.skutecne_dny.stav, STAV_UPLNY)
