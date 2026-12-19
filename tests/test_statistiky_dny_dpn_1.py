"""Dny DPN ve sledovaném období a odstup od posledního úrazu."""

from __future__ import annotations

import inspect
import unittest
from datetime import date, timedelta
from decimal import Decimal

from moduly.statistiky.jadro import dny_dpn
from moduly.statistiky.jadro.dny_dpn import (
    DUVOD_CHYBEJICI_UDAJE_DPN,
    DUVOD_DELKA_BEZ_POTVRZENE_POUZITELNOSTI,
    DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI,
    DUVOD_NELZE_POSLEDNI_URAZ,
    DUVOD_NELZE_POSLEDNI_URAZ_S_DPN,
    DUVOD_NEUPLNE_HISTORICKE_UDAJE,
    DUVOD_NEUPLNE_HISTORICKE_UDAJE_S_DPN,
    DUVOD_ZADNY_URAZ,
    DUVOD_ZADNY_URAZ_S_DPN,
    DUVOD_NEPLATNY_INTERVAL,
    DUVOD_NEZNAMY_STAV_HISTORICKE_DPN,
    DUVOD_PRUBEZNA_DPN,
    ROZSAH_POUZE_PROBIHAJICI_DPN,
    ROZSAH_POUZE_UKONCENE_DPN,
    ROZSAH_VSECHNY_DPN,
    STAV_NEDOSTUPNY,
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
    spocitat_dny_dpn,
    spocitat_dny_od_posledniho_urazu,
)
from moduly.statistiky.jadro.druhy import (
    DRUH_S_DPN_DELSI_NEZ_3,
    DRUH_S_DPN_NEPRESAHUJICI_3,
)
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.relativni import spocitat_zakladni_ukazatele
from moduly.statistiky.jadro.vypocet import spocitat_absolutni_ukazatele

ROK_2024 = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
ROK_2025 = SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31))
ROK_2026 = SledovaneObdobi(date(2026, 1, 1), date(2026, 12, 31))
BREZEN = SledovaneObdobi(date(2024, 3, 1), date(2024, 3, 31))
UNOR_2024 = SledovaneObdobi(date(2024, 2, 1), date(2024, 2, 29))


def _uraz(**kwargs) -> AnonymizovanyPracovniUraz:
    data = {"datum_vzniku": date(2024, 3, 10), "zdroj": ZDROJ_KNIHA_URAZU}
    data.update(kwargs)
    return AnonymizovanyPracovniUraz(**data)


EVIDENCE = date(2000, 1, 1)


def _dny(urazy, obdobi, rozhodny, rozsah=ROZSAH_VSECHNY_DPN):
    return spocitat_dny_dpn(urazy, obdobi, rozhodny_den=rozhodny, rozsah=rozsah)


def _odstup(urazy, rozhodny, *, od=EVIDENCE, od_dpn=EVIDENCE, obdobi=None):
    return spocitat_dny_od_posledniho_urazu(
        urazy,
        rozhodny_den=rozhodny,
        obdobi_pro_klasifikaci=obdobi,
        evidence_posledniho_urazu_od=od,
        evidence_posledniho_urazu_s_dpn_od=od_dpn,
    )


class DnyDpnTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_vypocet_nepouziva_systemove_datum(self) -> None:
        zdroj = inspect.getsource(dny_dpn)
        self.assertNotIn(".today(", zdroj)
        self.assertNotIn(".now(", zdroj)

    def test_jednodenni_dpn(self) -> None:
        vysledek = _dny(
            [_uraz(datum_vzniku=date(2024, 3, 10), dpn_od=date(2024, 3, 10), dpn_do=date(2024, 3, 10))],
            BREZEN,
            date(2024, 3, 31),
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 1)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 1)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_UPLNY)

    def test_dpn_uvnitr_obdobi(self) -> None:
        vysledek = _dny(
            [_uraz(dpn_od=date(2024, 3, 5), dpn_do=date(2024, 3, 9))],
            BREZEN,
            date(2024, 3, 31),
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 5)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 5)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_UPLNY)

    def test_dpn_zacina_pred_obdobim(self) -> None:
        vysledek = _dny(
            [
                _uraz(
                    datum_vzniku=date(2024, 2, 20),
                    dpn_od=date(2024, 2, 20),
                    dpn_do=date(2024, 3, 10),
                )
            ],
            BREZEN,
            date(2024, 3, 31),
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 10)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_UPLNY)

    def test_dpn_konci_po_obdobi(self) -> None:
        vysledek = _dny(
            [_uraz(dpn_od=date(2024, 3, 20), dpn_do=date(2024, 4, 10))],
            BREZEN,
            date(2024, 4, 30),
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 12)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 22)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_UPLNY)

    def test_dpn_pres_cely_mesic_a_rok(self) -> None:
        unor = _dny(
            [
                _uraz(
                    datum_vzniku=date(2024, 2, 1),
                    dpn_od=date(2024, 2, 1),
                    dpn_do=date(2024, 2, 29),
                )
            ],
            UNOR_2024,
            date(2024, 2, 29),
        )
        self.assertEqual(unor.ve_sledovanem_obdobi.hodnota, 29)
        rok = _dny(
            [
                _uraz(
                    datum_vzniku=date(2024, 1, 1),
                    dpn_od=date(2024, 1, 1),
                    dpn_do=date(2024, 12, 31),
                )
            ],
            ROK_2024,
            date(2024, 12, 31),
        )
        self.assertEqual(rok.ve_sledovanem_obdobi.hodnota, 366)
        self.assertEqual(rok.podle_vzniku_urazu.hodnota, 366)

    def test_prechod_kalendarnich_roku(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2025, 12, 21),
            dpn_od=date(2025, 12, 21),
            dpn_do=date(2026, 1, 15),
        )
        rozhodny = date(2026, 1, 15)
        rok_2025 = _dny([uraz], ROK_2025, rozhodny)
        rok_2026 = _dny([uraz], ROK_2026, rozhodny)
        oba = _dny(
            [uraz],
            SledovaneObdobi(date(2025, 1, 1), date(2026, 12, 31)),
            rozhodny,
        )
        self.assertEqual(rok_2025.ve_sledovanem_obdobi.hodnota, 11)
        self.assertEqual(rok_2026.ve_sledovanem_obdobi.hodnota, 15)
        self.assertEqual(oba.ve_sledovanem_obdobi.hodnota, 26)
        self.assertEqual(rok_2025.podle_vzniku_urazu.hodnota, 26)
        self.assertEqual(rok_2026.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(oba.podle_vzniku_urazu.hodnota, 26)
        self.assertEqual(rok_2025.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(rok_2026.podle_vzniku_urazu.stav, STAV_UPLNY)

    def test_prestupny_rok(self) -> None:
        prestupny = _dny(
            [
                _uraz(
                    datum_vzniku=date(2024, 2, 28),
                    dpn_od=date(2024, 2, 28),
                    dpn_do=date(2024, 3, 1),
                )
            ],
            SledovaneObdobi(date(2024, 2, 28), date(2024, 3, 1)),
            date(2024, 3, 1),
        )
        neprestupny = _dny(
            [
                _uraz(
                    datum_vzniku=date(2023, 2, 28),
                    dpn_od=date(2023, 2, 28),
                    dpn_do=date(2023, 3, 1),
                )
            ],
            SledovaneObdobi(date(2023, 2, 28), date(2023, 3, 1)),
            date(2023, 3, 1),
        )
        self.assertEqual(prestupny.ve_sledovanem_obdobi.hodnota, 3)
        self.assertEqual(neprestupny.ve_sledovanem_obdobi.hodnota, 2)

    def test_soubeh_vice_zamestnancu_se_scita(self) -> None:
        prvni = _uraz(dpn_od=date(2024, 3, 1), dpn_do=date(2024, 3, 5))
        druhy = _uraz(
            datum_vzniku=date(2024, 3, 2),
            dpn_od=date(2024, 3, 1),
            dpn_do=date(2024, 3, 5),
        )
        vysledek = _dny([prvni, druhy], BREZEN, date(2024, 3, 31))
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 10)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 10)

    def test_probihajici_dpn(self) -> None:
        vysledek = _dny(
            [_uraz(dpn_od=date(2024, 3, 20), dpn_do=None)],
            BREZEN,
            date(2024, 3, 25),
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 6)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 6)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_PRUBEZNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_PRUBEZNY)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.duvod, DUVOD_PRUBEZNA_DPN)

    def test_otevrena_dpn_po_konci_obdobi_neni_u_metody_a_prubezna(self) -> None:
        vysledek = _dny(
            [_uraz(dpn_od=date(2024, 3, 20), dpn_do=None)],
            BREZEN,
            date(2024, 3, 31),
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 12)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_PRUBEZNY)

    def test_ukoncena_dpn_s_koncem_po_rozhodnem_dni_se_oreze(self) -> None:
        vysledek = _dny(
            [_uraz(dpn_od=date(2024, 3, 1), dpn_do=date(2024, 3, 20))],
            BREZEN,
            date(2024, 3, 10),
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 10)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 10)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_PRUBEZNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_PRUBEZNY)
        self.assertEqual(vysledek.rozsah, ROZSAH_VSECHNY_DPN)

    def test_metody_se_lisi_u_prelomu_roku(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2025, 12, 21),
            dpn_od=date(2025, 12, 21),
            dpn_do=date(2026, 1, 15),
        )
        rok_2025 = _dny([uraz], ROK_2025, date(2026, 1, 15))
        self.assertEqual(rok_2025.ve_sledovanem_obdobi.hodnota, 11)
        self.assertEqual(rok_2025.podle_vzniku_urazu.hodnota, 26)
        self.assertNotEqual(
            rok_2025.ve_sledovanem_obdobi.hodnota,
            rok_2025.podle_vzniku_urazu.hodnota,
        )

    def test_historicka_delka_bez_intervalu_jen_pro_metodu_b(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 3, 1),
            zdroj=ZDROJ_HISTORICKY,
            dpn_od=None,
            dpn_do=None,
            znama_delka_dpn=12,
            znama_delka_dpn_plati_k_rozhodnemu_dni=True,
        )
        vysledek = _dny([uraz], BREZEN, date(2024, 12, 31))
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 12)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_NEUPLNY)
        self.assertIn(
            DUVOD_NEZNAMY_STAV_HISTORICKE_DPN,
            vysledek.podle_vzniku_urazu.duvod or "",
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_NEUPLNY)
        self.assertIn(
            DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI,
            vysledek.ve_sledovanem_obdobi.duvod or "",
        )

    def test_historicka_delka_bez_potvrzene_pouzitelnosti_se_nepouzije(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 3, 1),
            zdroj=ZDROJ_HISTORICKY,
            znama_delka_dpn=12,
        )
        vysledek = _dny([uraz], BREZEN, date(2024, 12, 31))
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_NEUPLNY)
        self.assertIn(
            DUVOD_DELKA_BEZ_POTVRZENE_POUZITELNOSTI,
            vysledek.podle_vzniku_urazu.duvod or "",
        )
        self.assertNotEqual(vysledek.podle_vzniku_urazu.hodnota, 12)

    def test_historicka_delka_mimo_obdobi_nenarusuje_metodu_b(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2023, 5, 1),
            zdroj=ZDROJ_HISTORICKY,
            znama_delka_dpn=12,
            znama_delka_dpn_plati_k_rozhodnemu_dni=True,
        )
        vysledek = _dny([uraz], ROK_2024, date(2024, 12, 31))
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_NEUPLNY)

    def test_neplatny_a_neuplny_interval_se_nezapocita(self) -> None:
        platny = _uraz(dpn_od=date(2024, 3, 1), dpn_do=date(2024, 3, 2))
        neplatny = _uraz(dpn_od=date(2024, 3, 10), dpn_do=date(2024, 3, 1))
        bez_zacatku = _uraz(dpn_od=None, dpn_do=date(2024, 3, 5))
        vysledek = _dny([platny, neplatny, bez_zacatku], BREZEN, date(2024, 3, 31))
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 2)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 2)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_NEUPLNY)
        self.assertIn(DUVOD_NEPLATNY_INTERVAL, vysledek.ve_sledovanem_obdobi.duvod or "")

    def test_neplatny_interval_nenahradi_historicka_delka(self) -> None:
        uraz = _uraz(
            zdroj=ZDROJ_HISTORICKY,
            dpn_od=date(2024, 3, 10),
            dpn_do=date(2024, 3, 1),
            znama_delka_dpn=10,
            znama_delka_dpn_plati_k_rozhodnemu_dni=True,
        )
        vysledek = _dny([uraz], BREZEN, date(2024, 3, 31))
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_NEUPLNY)

    def test_chybejici_udaje_nejsou_nula(self) -> None:
        prazdny = _uraz(zdroj=ZDROJ_HISTORICKY, druh_urazu=DRUH_S_DPN_NEPRESAHUJICI_3)
        vysledek = _dny([prazdny], BREZEN, date(2024, 3, 31))
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_NEUPLNY)
        self.assertIn(DUVOD_CHYBEJICI_UDAJE_DPN, vysledek.podle_vzniku_urazu.duvod or "")

    def test_skutecna_nula(self) -> None:
        bez = _uraz(druh_urazu=DRUH_S_DPN_NEPRESAHUJICI_3, zdroj=ZDROJ_KNIHA_URAZU)
        potvrzene = _dny([bez], BREZEN, date(2024, 3, 31))
        self.assertEqual(potvrzene.ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(potvrzene.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(potvrzene.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(potvrzene.podle_vzniku_urazu.stav, STAV_UPLNY)

        mimo = _dny(
            [_uraz(datum_vzniku=date(2024, 1, 5), dpn_od=date(2024, 1, 5), dpn_do=date(2024, 1, 8))],
            BREZEN,
            date(2024, 3, 31),
        )
        self.assertEqual(mimo.ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(mimo.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(mimo.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(mimo.podle_vzniku_urazu.stav, STAV_UPLNY)

        prazdny_seznam = _dny([], BREZEN, date(2024, 3, 31))
        self.assertEqual(prazdny_seznam.ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(prazdny_seznam.ve_sledovanem_obdobi.stav, STAV_UPLNY)

    def test_neuplny_ma_prednost_pred_prubeznym(self) -> None:
        otevrene = _uraz(dpn_od=date(2024, 3, 1), dpn_do=None)
        chybi = _uraz(zdroj=ZDROJ_HISTORICKY)
        vysledek = _dny([otevrene, chybi], BREZEN, date(2024, 3, 10))
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 10)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_NEUPLNY)

    def test_delka_nema_strop(self) -> None:
        zacatek = date(2024, 1, 1)
        konec = zacatek + timedelta(days=399)
        vysledek = _dny(
            [_uraz(datum_vzniku=zacatek, dpn_od=zacatek, dpn_do=konec)],
            SledovaneObdobi(zacatek, konec),
            konec,
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 400)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 400)

    def test_znama_delka_musi_byt_nezaporna_a_priznak_jen_kladny(self) -> None:
        with self.assertRaises(ValueError):
            _uraz(znama_delka_dpn=-1)
        with self.assertRaises(ValueError):
            _uraz(znama_delka_dpn_plati_k_rozhodnemu_dni=False)
        with self.assertRaises(ValueError):
            _uraz(znama_delka_dpn_plati_k_rozhodnemu_dni=True)


class DnyOdPoslednihoUrazuTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_dny_od_posledniho_urazu_a_od_urazu_s_dpn(self) -> None:
        bez = _uraz(
            datum_vzniku=date(2024, 1, 10),
            druh_urazu=DRUH_S_DPN_NEPRESAHUJICI_3,
        )
        s_dpn = _uraz(
            datum_vzniku=date(2024, 1, 1),
            dpn_od=date(2024, 1, 1),
            dpn_do=date(2024, 1, 4),
        )
        vysledek = _odstup([bez, s_dpn], date(2024, 1, 20))
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 10)
        self.assertEqual(vysledek.od_posledniho_urazu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 19)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.stav, STAV_UPLNY)

    def test_uraz_v_rozhodny_den_je_nula(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 1, 20),
            dpn_od=date(2024, 1, 20),
            dpn_do=date(2024, 1, 20),
        )
        vysledek = _odstup([uraz], date(2024, 1, 20))
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 0)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 0)

    def test_budouci_uraz_se_nezapocita(self) -> None:
        starsi = _uraz(
            datum_vzniku=date(2024, 1, 1),
            dpn_od=date(2024, 1, 1),
            dpn_do=date(2024, 1, 2),
        )
        budouci = _uraz(datum_vzniku=date(2024, 2, 1))
        vysledek = _odstup([starsi, budouci], date(2024, 1, 20))
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 19)

    def test_odstup_nezavisi_na_statistickem_obdobi(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2020, 1, 1),
            dpn_od=date(2020, 1, 1),
            dpn_do=date(2020, 1, 3),
        )
        vysledek = _odstup(
            [uraz],
            date(2024, 1, 11),
            obdobi=BREZEN,
        )
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 1471)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 1471)

    def test_chybejici_datum_vzniku_je_nedostupne(self) -> None:
        vysledek = _odstup(
            [_uraz(datum_vzniku=None), _uraz(datum_vzniku=date(2024, 1, 1))],
            date(2024, 1, 20),
        )
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 19)
        self.assertEqual(vysledek.od_posledniho_urazu.stav, STAV_NEUPLNY)
        self.assertEqual(
            vysledek.od_posledniho_urazu.duvod,
            DUVOD_NEUPLNE_HISTORICKE_UDAJE,
        )
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.stav, STAV_NEDOSTUPNY)
        self.assertEqual(
            vysledek.od_posledniho_urazu_s_dpn.duvod,
            DUVOD_NELZE_POSLEDNI_URAZ_S_DPN,
        )

    def test_prazdna_a_jen_budouci_historie_je_nedostupna(self) -> None:
        prazdne = _odstup([], date(2024, 1, 20))
        self.assertEqual(prazdne.od_posledniho_urazu.stav, STAV_NEDOSTUPNY)
        self.assertEqual(prazdne.od_posledniho_urazu.duvod, DUVOD_ZADNY_URAZ)
        self.assertIsNone(prazdne.od_posledniho_urazu.hodnota)
        self.assertNotEqual(prazdne.od_posledniho_urazu.hodnota, 0)
        jen_budouci = _odstup(
            [_uraz(datum_vzniku=date(2024, 2, 1))],
            date(2024, 1, 20),
        )
        self.assertIsNone(jen_budouci.od_posledniho_urazu.hodnota)
        self.assertEqual(jen_budouci.od_posledniho_urazu.stav, STAV_NEDOSTUPNY)
        self.assertEqual(jen_budouci.od_posledniho_urazu.duvod, DUVOD_ZADNY_URAZ)

    def test_nejednoznacna_klasifikace_po_jasnem_urazu_s_dpn(self) -> None:
        jasny = _uraz(
            datum_vzniku=date(2024, 1, 1),
            dpn_od=date(2024, 1, 1),
            dpn_do=date(2024, 1, 2),
        )
        nejasny = _uraz(
            datum_vzniku=date(2024, 1, 18),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
        )
        vysledek = _odstup([jasny, nejasny], date(2024, 1, 20))
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 2)
        self.assertEqual(vysledek.od_posledniho_urazu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 19)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.stav, STAV_NEUPLNY)
        self.assertEqual(
            vysledek.od_posledniho_urazu_s_dpn.duvod,
            DUVOD_NEUPLNE_HISTORICKE_UDAJE_S_DPN,
        )

    def test_starsi_nejednoznacnost_nemaze_pozdejsi_jasnou_dpn(self) -> None:
        nejasny = _uraz(
            datum_vzniku=date(2024, 1, 1),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
        )
        jasny = _uraz(
            datum_vzniku=date(2024, 1, 10),
            dpn_od=date(2024, 1, 10),
            dpn_do=date(2024, 1, 12),
        )
        vysledek = _odstup([nejasny, jasny], date(2024, 1, 20))
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 10)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.stav, STAV_UPLNY)

    def test_bez_urazu_s_dpn_je_odstup_nedostupny(self) -> None:
        bez = _uraz(
            datum_vzniku=date(2024, 1, 10),
            druh_urazu=DRUH_S_DPN_NEPRESAHUJICI_3,
        )
        vysledek = _odstup([bez], date(2024, 1, 20))
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 10)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.stav, STAV_NEDOSTUPNY)
        self.assertEqual(
            vysledek.od_posledniho_urazu_s_dpn.duvod,
            DUVOD_ZADNY_URAZ_S_DPN,
        )
        self.assertIsNone(vysledek.od_posledniho_urazu_s_dpn.hodnota)
        self.assertNotEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 0)

    def test_bez_potvrzeni_uplnosti_je_odstup_dostupny(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 1, 1),
            dpn_od=date(2024, 1, 1),
            dpn_do=date(2024, 1, 3),
        )
        vysledek = _odstup([uraz], date(2024, 1, 20), od=None, od_dpn=None)
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 19)
        self.assertEqual(vysledek.od_posledniho_urazu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 19)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.stav, STAV_UPLNY)
        self.assertIsNone(vysledek.evidence_posledniho_urazu_od)

    def test_oba_odstupy_nezavisi_na_potvrzeni_uplnosti(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 1, 1),
            dpn_od=date(2024, 1, 1),
            dpn_do=date(2024, 1, 3),
        )
        jen_urazy = _odstup([uraz], date(2024, 1, 20), od=date(2024, 1, 1), od_dpn=None)
        self.assertEqual(jen_urazy.od_posledniho_urazu.hodnota, 19)
        self.assertEqual(jen_urazy.od_posledniho_urazu.stav, STAV_UPLNY)
        self.assertEqual(jen_urazy.od_posledniho_urazu_s_dpn.hodnota, 19)
        self.assertEqual(jen_urazy.od_posledniho_urazu_s_dpn.stav, STAV_UPLNY)

        jen_dpn = _odstup([uraz], date(2024, 1, 20), od=None, od_dpn=date(2024, 1, 1))
        self.assertEqual(jen_dpn.od_posledniho_urazu.hodnota, 19)
        self.assertEqual(jen_dpn.od_posledniho_urazu_s_dpn.hodnota, 19)
        self.assertEqual(jen_dpn.od_posledniho_urazu_s_dpn.stav, STAV_UPLNY)
        self.assertEqual(jen_dpn.evidence_posledniho_urazu_s_dpn_od, date(2024, 1, 1))

    def test_starsi_historie_mimo_potvrzeny_usek_nemeni_odstup(self) -> None:
        stary = _uraz(
            datum_vzniku=date(2010, 6, 1),
            dpn_od=date(2010, 6, 1),
            dpn_do=date(2010, 6, 5),
        )
        nejasny_stary = _uraz(
            datum_vzniku=date(2019, 5, 1),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
        )
        novy = _uraz(
            datum_vzniku=date(2024, 3, 1),
            dpn_od=date(2024, 3, 1),
            dpn_do=date(2024, 3, 3),
        )
        vysledek = _odstup(
            [stary, nejasny_stary, novy],
            date(2024, 3, 11),
            od=date(2024, 1, 1),
            od_dpn=date(2024, 1, 1),
        )
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 10)
        self.assertEqual(vysledek.od_posledniho_urazu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 10)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.stav, STAV_UPLNY)

    def test_potvrzeny_usek_bez_posledniho_urazu_nestaci(self) -> None:
        stary = _uraz(
            datum_vzniku=date(2020, 1, 1),
            dpn_od=date(2020, 1, 1),
            dpn_do=date(2020, 1, 2),
        )
        vysledek = _odstup(
            [stary],
            date(2024, 6, 1),
            od=date(2024, 1, 1),
            od_dpn=date(2024, 1, 1),
        )
        self.assertEqual(vysledek.od_posledniho_urazu.hodnota, 1613)
        self.assertEqual(vysledek.od_posledniho_urazu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.hodnota, 1613)
        self.assertEqual(vysledek.od_posledniho_urazu_s_dpn.stav, STAV_UPLNY)


class RozsahDpnTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def _dvojice(self):
        ukoncena = _uraz(
            datum_vzniku=date(2024, 3, 1),
            dpn_od=date(2024, 3, 1),
            dpn_do=date(2024, 3, 5),
        )
        probihajici = _uraz(
            datum_vzniku=date(2024, 3, 10),
            dpn_od=date(2024, 3, 10),
            dpn_do=date(2024, 3, 20),
        )
        return [ukoncena, probihajici]

    def test_vychozi_rezim_jsou_vsechny_dpn(self) -> None:
        rozhodny = date(2024, 3, 12)
        vysledek = _dny(self._dvojice(), BREZEN, rozhodny)
        self.assertEqual(vysledek.rozsah, ROZSAH_VSECHNY_DPN)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 8)
        self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 8)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_PRUBEZNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_PRUBEZNY)

    def test_tri_rezimy_u_obou_metod(self) -> None:
        rozhodny = date(2024, 3, 12)
        urazy = self._dvojice()
        vsechny = _dny(urazy, BREZEN, rozhodny, ROZSAH_VSECHNY_DPN)
        ukoncene = _dny(urazy, BREZEN, rozhodny, ROZSAH_POUZE_UKONCENE_DPN)
        probihajici = _dny(urazy, BREZEN, rozhodny, ROZSAH_POUZE_PROBIHAJICI_DPN)

        self.assertEqual(vsechny.ve_sledovanem_obdobi.hodnota, 8)
        self.assertEqual(vsechny.podle_vzniku_urazu.hodnota, 8)
        self.assertEqual(ukoncene.ve_sledovanem_obdobi.hodnota, 5)
        self.assertEqual(ukoncene.podle_vzniku_urazu.hodnota, 5)
        self.assertEqual(ukoncene.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(ukoncene.podle_vzniku_urazu.stav, STAV_UPLNY)
        self.assertEqual(probihajici.ve_sledovanem_obdobi.hodnota, 3)
        self.assertEqual(probihajici.podle_vzniku_urazu.hodnota, 3)
        self.assertEqual(probihajici.ve_sledovanem_obdobi.stav, STAV_PRUBEZNY)
        self.assertEqual(probihajici.podle_vzniku_urazu.stav, STAV_PRUBEZNY)
        self.assertEqual(probihajici.rozsah, ROZSAH_POUZE_PROBIHAJICI_DPN)

    def test_ukoncena_v_rozhodny_den(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 3, 1),
            dpn_od=date(2024, 3, 1),
            dpn_do=date(2024, 3, 12),
        )
        rozhodny = date(2024, 3, 12)
        vsechny = _dny([uraz], BREZEN, rozhodny, ROZSAH_VSECHNY_DPN)
        ukoncene = _dny([uraz], BREZEN, rozhodny, ROZSAH_POUZE_UKONCENE_DPN)
        probihajici = _dny([uraz], BREZEN, rozhodny, ROZSAH_POUZE_PROBIHAJICI_DPN)
        self.assertEqual(vsechny.podle_vzniku_urazu.hodnota, 12)
        self.assertEqual(vsechny.podle_vzniku_urazu.stav, STAV_UPLNY)
        self.assertEqual(ukoncene.podle_vzniku_urazu.hodnota, 12)
        self.assertEqual(probihajici.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(probihajici.podle_vzniku_urazu.stav, STAV_UPLNY)

    def test_ukoncena_po_rozhodnem_dni_je_probihajici(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 3, 1),
            dpn_od=date(2024, 3, 1),
            dpn_do=date(2024, 3, 20),
        )
        rozhodny = date(2024, 3, 10)
        vsechny = _dny([uraz], BREZEN, rozhodny)
        ukoncene = _dny([uraz], BREZEN, rozhodny, ROZSAH_POUZE_UKONCENE_DPN)
        probihajici = _dny([uraz], BREZEN, rozhodny, ROZSAH_POUZE_PROBIHAJICI_DPN)
        self.assertEqual(vsechny.ve_sledovanem_obdobi.hodnota, 10)
        self.assertEqual(vsechny.podle_vzniku_urazu.hodnota, 10)
        self.assertEqual(vsechny.podle_vzniku_urazu.stav, STAV_PRUBEZNY)
        self.assertEqual(ukoncene.podle_vzniku_urazu.hodnota, 0)
        self.assertEqual(ukoncene.podle_vzniku_urazu.stav, STAV_UPLNY)
        self.assertEqual(probihajici.podle_vzniku_urazu.hodnota, 10)
        self.assertEqual(probihajici.podle_vzniku_urazu.stav, STAV_PRUBEZNY)

    def test_probihajici_bez_data_ukonceni(self) -> None:
        uraz = _uraz(dpn_od=date(2024, 3, 20), dpn_do=None)
        rozhodny = date(2024, 3, 25)
        ukoncene = _dny([uraz], BREZEN, rozhodny, ROZSAH_POUZE_UKONCENE_DPN)
        probihajici = _dny([uraz], BREZEN, rozhodny, ROZSAH_POUZE_PROBIHAJICI_DPN)
        self.assertEqual(ukoncene.ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(ukoncene.podle_vzniku_urazu.stav, STAV_UPLNY)
        self.assertEqual(probihajici.ve_sledovanem_obdobi.hodnota, 6)
        self.assertEqual(probihajici.podle_vzniku_urazu.hodnota, 6)
        self.assertEqual(probihajici.ve_sledovanem_obdobi.stav, STAV_PRUBEZNY)
        self.assertEqual(probihajici.podle_vzniku_urazu.duvod, DUVOD_PRUBEZNA_DPN)

    def test_dpn_zacinajici_po_rozhodnem_dni_se_nezapocita(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 3, 20),
            dpn_od=date(2024, 3, 20),
            dpn_do=date(2024, 3, 25),
        )
        rozhodny = date(2024, 3, 12)
        for rozsah in (
            ROZSAH_VSECHNY_DPN,
            ROZSAH_POUZE_UKONCENE_DPN,
            ROZSAH_POUZE_PROBIHAJICI_DPN,
        ):
            vysledek = _dny([uraz], BREZEN, rozhodny, rozsah)
            self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 0)
            self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 0)
            self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_UPLNY)
            self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_UPLNY)

    def test_skonceni_obdobi_ponecha_metodu_a_uplnou(self) -> None:
        uraz = _uraz(dpn_od=date(2024, 3, 20), dpn_do=None)
        vysledek = _dny(
            [uraz],
            BREZEN,
            date(2024, 3, 31),
            ROZSAH_POUZE_PROBIHAJICI_DPN,
        )
        self.assertEqual(vysledek.ve_sledovanem_obdobi.hodnota, 12)
        self.assertEqual(vysledek.ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_PRUBEZNY)

    def test_historicky_stav_nelze_priradit_k_rezimu(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 3, 1),
            zdroj=ZDROJ_HISTORICKY,
            znama_delka_dpn=12,
            znama_delka_dpn_plati_k_rozhodnemu_dni=True,
        )
        rozhodny = date(2024, 12, 31)
        vsechny = _dny([uraz], ROK_2024, rozhodny, ROZSAH_VSECHNY_DPN)
        self.assertEqual(vsechny.podle_vzniku_urazu.hodnota, 12)
        self.assertEqual(vsechny.podle_vzniku_urazu.stav, STAV_NEUPLNY)
        self.assertEqual(vsechny.ve_sledovanem_obdobi.hodnota, 0)
        self.assertIn(
            DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI,
            vsechny.ve_sledovanem_obdobi.duvod or "",
        )
        for rozsah in (ROZSAH_POUZE_UKONCENE_DPN, ROZSAH_POUZE_PROBIHAJICI_DPN):
            vysledek = _dny([uraz], ROK_2024, rozhodny, rozsah)
            self.assertEqual(vysledek.podle_vzniku_urazu.hodnota, 0)
            self.assertEqual(vysledek.podle_vzniku_urazu.stav, STAV_NEUPLNY)
            self.assertIn(
                DUVOD_NEZNAMY_STAV_HISTORICKE_DPN,
                vysledek.podle_vzniku_urazu.duvod or "",
            )
            self.assertNotEqual(vysledek.podle_vzniku_urazu.hodnota, 12)

    def test_rezim_nemeni_zakladni_ukazatele_ani_odstup(self) -> None:
        urazy = self._dvojice()
        rozhodny = date(2024, 3, 12)
        absolutni = spocitat_absolutni_ukazatele(urazy, BREZEN, rozhodny_den=rozhodny)
        zakladni = spocitat_zakladni_ukazatele(
            urazy,
            BREZEN,
            [MesicniStatistickyVstup(2024, 3, Decimal("10"), 1600)],
            rozhodny_den=rozhodny,
        )
        odstup = _odstup(urazy, rozhodny, od=date(2024, 3, 1), od_dpn=date(2024, 3, 1))
        dny = [
            _dny(urazy, BREZEN, rozhodny, rozsah)
            for rozsah in (
                ROZSAH_VSECHNY_DPN,
                ROZSAH_POUZE_UKONCENE_DPN,
                ROZSAH_POUZE_PROBIHAJICI_DPN,
            )
        ]
        self.assertEqual(
            len({polozka.podle_vzniku_urazu.hodnota for polozka in dny}),
            3,
        )
        self.assertEqual(absolutni.celkem, 2)
        self.assertEqual(absolutni.s_dpn, 2)
        self.assertEqual(zakladni.pocet_probihajici_dpn.hodnota, 1)
        self.assertEqual(zakladni.prumerna_delka_ukoncene_dpn.hodnota, Decimal("5"))
        self.assertEqual(zakladni.cetnost_vsech.hodnota, Decimal("20"))
        self.assertEqual(odstup.od_posledniho_urazu.hodnota, 2)
        self.assertEqual(odstup.od_posledniho_urazu_s_dpn.hodnota, 2)
        for funkce in (
            spocitat_absolutni_ukazatele,
            spocitat_zakladni_ukazatele,
            spocitat_dny_od_posledniho_urazu,
        ):
            self.assertNotIn("rozsah", inspect.signature(funkce).parameters)

    def test_neznamy_rozsah_se_odmitne(self) -> None:
        with self.assertRaises(ValueError):
            _dny([], BREZEN, date(2024, 3, 31), "jiny")
