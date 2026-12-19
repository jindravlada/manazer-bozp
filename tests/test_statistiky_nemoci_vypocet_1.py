"""Výpočet ukazatelů anonymní evidence nemocí souvisejících s prací."""

from __future__ import annotations

import inspect
import unittest
from datetime import date, datetime

from moduly.statistiky.jadro.dny_dpn import (
    DUVOD_PRUBEZNA_DPN,
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
)
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nemoci import (
    DUVOD_DPN_BEZ_OBDOBI,
    DUVOD_NEZJISTENA_DPN,
    DUVOD_NEZJISTENE_UMRTI,
    DUVOD_NEZJISTENE_ZSU,
    DUVOD_UMRTI_AZ_PO_ROZHODNEM_DNI,
    DUVOD_UMRTI_BEZ_DATA,
    DUVOD_ZSU_AZ_PO_ROZHODNEM_DNI,
    DUVOD_ZSU_BEZ_DATA,
    STAV_ANO,
    STAV_NE,
    STAV_NEZJISTENO,
    NemocSouvisejiciSPraci,
    ObdobiDpnNemoci,
    spocitat_nemoci,
)

CERVEN = SledovaneObdobi(date(2024, 6, 1), date(2024, 6, 30))
ROZHODNY = date(2024, 6, 30)


def _nemoc(**kwargs) -> NemocSouvisejiciSPraci:
    data = {"datum_uznani": date(2024, 6, 15)}
    data.update(kwargs)
    return NemocSouvisejiciSPraci(**data)


def _spocitat(*nemoci, obdobi=CERVEN, rozhodny_den=ROZHODNY):
    return spocitat_nemoci(nemoci, obdobi, rozhodny_den=rozhodny_den)


class NemociVypocetTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_prazdna_evidence_je_potvrzena_nula(self) -> None:
        vysledek = _spocitat()
        for ukazatel in (
            vysledek.pocet_uznanych,
            vysledek.pocet_zsu,
            vysledek.pocet_umrti,
            vysledek.dny_dpn_ve_sledovanem_obdobi,
            vysledek.dny_dpn_pripadu_uznanych_v_obdobi,
        ):
            self.assertEqual(ukazatel.hodnota, 0)
            self.assertEqual(ukazatel.stav, STAV_UPLNY)
            self.assertIsNone(ukazatel.duvod)

    def test_uznani_mimo_obdobi_a_po_rozhodnem_dni_se_nepocita(self) -> None:
        vysledek = _spocitat(
            _nemoc(datum_uznani=date(2024, 5, 31)),
            _nemoc(datum_uznani=date(2024, 7, 1)),
            _nemoc(datum_uznani=date(2024, 6, 20)),
        )
        self.assertEqual(vysledek.pocet_uznanych.hodnota, 1)
        self.assertEqual(vysledek.pocet_uznanych.stav, STAV_UPLNY)

    def test_nezjistene_zsu_a_ano_bez_data_nejsou_potvrzena_nula(self) -> None:
        vysledek = _spocitat(
            _nemoc(zsu_stav=STAV_ANO),
            _nemoc(datum_uznani=date(2024, 6, 16), zsu_stav=STAV_NE),
            _nemoc(datum_uznani=date(2024, 6, 17), zsu_stav=STAV_NEZJISTENO),
        )
        self.assertEqual(vysledek.pocet_uznanych.hodnota, 3)
        self.assertEqual(vysledek.pocet_uznanych.stav, STAV_UPLNY)
        self.assertEqual(vysledek.pocet_zsu.hodnota, 0)
        self.assertEqual(vysledek.pocet_zsu.stav, STAV_NEUPLNY)
        self.assertIn(DUVOD_ZSU_BEZ_DATA, vysledek.pocet_zsu.duvod or "")
        self.assertIn(DUVOD_NEZJISTENE_ZSU, vysledek.pocet_zsu.duvod or "")
        self.assertEqual(vysledek.pocet_umrti.hodnota, 0)
        self.assertEqual(vysledek.pocet_umrti.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.pocet_umrti.duvod, DUVOD_NEZJISTENE_UMRTI)

    def test_sama_potvrzena_ne_je_nula(self) -> None:
        vysledek = _spocitat(
            _nemoc(zsu_stav=STAV_NE, umrti_stav=STAV_NE),
        )
        self.assertEqual(vysledek.pocet_zsu.hodnota, 0)
        self.assertEqual(vysledek.pocet_zsu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.pocet_umrti.hodnota, 0)
        self.assertEqual(vysledek.pocet_umrti.stav, STAV_UPLNY)

    def test_nasledek_az_po_rozhodnem_dni_se_nepocita_jako_ano_ani_jako_ne(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                zsu_stav=STAV_ANO,
                zsu_datum=date(2024, 7, 2),
                umrti_stav=STAV_NE,
            ),
            _nemoc(
                datum_uznani=date(2024, 6, 10),
                zsu_stav=STAV_NE,
                umrti_stav=STAV_ANO,
                umrti_datum=date(2024, 7, 3),
            ),
            rozhodny_den=date(2024, 6, 20),
        )
        self.assertEqual(vysledek.pocet_zsu.hodnota, 0)
        self.assertEqual(vysledek.pocet_zsu.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.pocet_zsu.duvod, DUVOD_ZSU_AZ_PO_ROZHODNEM_DNI)
        self.assertEqual(vysledek.pocet_umrti.hodnota, 0)
        self.assertEqual(vysledek.pocet_umrti.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.pocet_umrti.duvod, DUVOD_UMRTI_AZ_PO_ROZHODNEM_DNI)

    def test_zsu_a_umrti_se_radi_podle_sveho_data(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                zsu_stav=STAV_ANO,
                zsu_datum=date(2024, 5, 2),
                umrti_stav=STAV_ANO,
                umrti_datum=date(2024, 6, 20),
            )
        )
        self.assertEqual(vysledek.pocet_uznanych.hodnota, 1)
        self.assertEqual(vysledek.pocet_zsu.hodnota, 0)
        self.assertEqual(vysledek.pocet_zsu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.pocet_umrti.hodnota, 1)
        self.assertEqual(vysledek.pocet_umrti.stav, STAV_UPLNY)
        kveten = _spocitat(
            _nemoc(
                zsu_stav=STAV_ANO,
                zsu_datum=date(2024, 5, 2),
                umrti_stav=STAV_NE,
            ),
            obdobi=SledovaneObdobi(date(2024, 5, 1), date(2024, 5, 31)),
        )
        self.assertEqual(kveten.pocet_uznanych.hodnota, 0)
        self.assertEqual(kveten.pocet_zsu.hodnota, 1)
        self.assertEqual(kveten.pocet_zsu.stav, STAV_UPLNY)

    def test_zsu_a_umrti_drive_uznaneho_pripadu_patri_do_obdobi_sveho_data(self) -> None:
        nemoc = _nemoc(
            datum_uznani=date(2023, 11, 10),
            zsu_stav=STAV_ANO,
            zsu_datum=date(2024, 6, 8),
            umrti_stav=STAV_ANO,
            umrti_datum=date(2024, 6, 18),
        )
        vysledek = _spocitat(nemoc)
        self.assertEqual(vysledek.pocet_uznanych.hodnota, 0)
        self.assertEqual(vysledek.pocet_zsu.hodnota, 1)
        self.assertEqual(vysledek.pocet_umrti.hodnota, 1)
        rok_uznani = _spocitat(
            nemoc,
            obdobi=SledovaneObdobi(date(2023, 1, 1), date(2023, 12, 31)),
            rozhodny_den=date(2024, 6, 30),
        )
        self.assertEqual(rok_uznani.pocet_uznanych.hodnota, 1)
        self.assertEqual(rok_uznani.pocet_zsu.hodnota, 0)
        self.assertEqual(rok_uznani.pocet_umrti.hodnota, 0)

    def test_umrti_bez_data_zustane_neurcene(self) -> None:
        vysledek = _spocitat(_nemoc(umrti_stav=STAV_ANO, zsu_stav=STAV_NE))
        self.assertEqual(vysledek.pocet_umrti.hodnota, 0)
        self.assertEqual(vysledek.pocet_umrti.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.pocet_umrti.duvod, DUVOD_UMRTI_BEZ_DATA)

    def test_nezjistene_umrti_nemeni_uplnost_zsu(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                zsu_stav=STAV_ANO,
                zsu_datum=date(2024, 6, 18),
                umrti_stav=STAV_NE,
            ),
            _nemoc(
                datum_uznani=date(2024, 6, 19),
                zsu_stav=STAV_NE,
                umrti_stav=STAV_NEZJISTENO,
            ),
        )
        self.assertEqual(vysledek.pocet_zsu.stav, STAV_UPLNY)
        self.assertEqual(vysledek.pocet_umrti.hodnota, 0)
        self.assertEqual(vysledek.pocet_umrti.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.pocet_umrti.duvod, DUVOD_NEZJISTENE_UMRTI)

    def test_dpn_pred_uznanim_se_orezava_jen_obdobim_a_rozhodnym_dnem(self) -> None:
        nemoc = _nemoc(
            dpn_stav=STAV_ANO,
            obdobi_dpn=(
                ObdobiDpnNemoci(date(2024, 5, 28), date(2024, 6, 2)),
            )
        )
        vysledek = _spocitat(nemoc)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.hodnota, 6)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.stav, STAV_UPLNY)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 2)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_UPLNY)

    def test_prekryv_jednoho_pripadu_se_pocita_jednou_a_dva_pripady_zvlast(self) -> None:
        jeden = _nemoc(
            dpn_stav=STAV_ANO,
            obdobi_dpn=(
                ObdobiDpnNemoci(date(2024, 6, 1), date(2024, 6, 5)),
                ObdobiDpnNemoci(date(2024, 6, 3), date(2024, 6, 6)),
            )
        )
        druhy = _nemoc(
            datum_uznani=date(2024, 6, 4),
            dpn_stav=STAV_ANO,
            obdobi_dpn=(ObdobiDpnNemoci(date(2024, 6, 1), date(2024, 6, 1)),),
        )
        vysledek = _spocitat(jeden, druhy)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 7)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.hodnota, 7)

    def test_navazujici_obdobi_se_neprekryvaji(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                dpn_stav=STAV_ANO,
                obdobi_dpn=(
                    ObdobiDpnNemoci(date(2024, 6, 1), date(2024, 6, 3)),
                    ObdobiDpnNemoci(date(2024, 6, 4), date(2024, 6, 5)),
                )
            )
        )
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 5)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_UPLNY)

    def test_otevrene_obdobi_konci_rozhodnym_dnem_a_muze_dal_rust(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                dpn_stav=STAV_ANO,
                obdobi_dpn=(ObdobiDpnNemoci(date(2024, 6, 28), None),),
            ),
            rozhodny_den=date(2024, 6, 29),
        )
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 2)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_PRUBEZNY)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.duvod, DUVOD_PRUBEZNA_DPN)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.hodnota, 2)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.stav, STAV_PRUBEZNY)

    def test_v_posledni_den_obdobi_uz_dny_ve_okne_nerostou(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                dpn_stav=STAV_ANO,
                obdobi_dpn=(ObdobiDpnNemoci(date(2024, 6, 30), None),),
            )
        )
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 1)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.stav, STAV_PRUBEZNY)

    def test_dny_drive_uznane_nemoci_ve_obdobi_se_pocitaji_bez_noveho_uznani(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                datum_uznani=date(2024, 5, 10),
                dpn_stav=STAV_ANO,
                obdobi_dpn=(
                    ObdobiDpnNemoci(date(2024, 6, 10), date(2024, 6, 12)),
                ),
            )
        )
        self.assertEqual(vysledek.pocet_uznanych.hodnota, 0)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 3)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.hodnota, 0)

    def test_neuznany_pripad_k_rozhodnemu_dni_sve_dny_nepridava(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                datum_uznani=date(2024, 7, 1),
                obdobi_dpn=(
                    ObdobiDpnNemoci(date(2024, 6, 1), date(2024, 6, 5)),
                ),
            )
        )
        self.assertEqual(vysledek.pocet_uznanych.hodnota, 0)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_UPLNY)

    def test_obdobi_az_po_rozhodnem_dni_pridava_nulu(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                dpn_stav=STAV_ANO,
                obdobi_dpn=(
                    ObdobiDpnNemoci(date(2024, 6, 21), date(2024, 6, 25)),
                )
            ),
            rozhodny_den=date(2024, 6, 20),
        )
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_UPLNY)

    def test_prazdny_seznam_obdobi_neni_potvrzena_nula_dnu(self) -> None:
        vysledek = _spocitat(_nemoc())
        for ukazatel in (
            vysledek.dny_dpn_ve_sledovanem_obdobi,
            vysledek.dny_dpn_pripadu_uznanych_v_obdobi,
        ):
            self.assertEqual(ukazatel.hodnota, 0)
            self.assertEqual(ukazatel.stav, STAV_NEUPLNY)
            self.assertEqual(ukazatel.duvod, DUVOD_NEZJISTENA_DPN)

    def test_potvrzena_nepritomnost_dpn_je_nula_dnu(self) -> None:
        vysledek = _spocitat(_nemoc(dpn_stav=STAV_NE))
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_UPLNY)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.hodnota, 0)
        self.assertEqual(vysledek.dny_dpn_pripadu_uznanych_v_obdobi.stav, STAV_UPLNY)

    def test_potvrzena_dpn_bez_obdobi_neni_nula(self) -> None:
        vysledek = _spocitat(_nemoc(dpn_stav=STAV_ANO))
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 0)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.duvod, DUVOD_DPN_BEZ_OBDOBI)

    def test_nezjistena_dpn_nepridava_potvrzenou_nulu_ke_znamym_dnum(self) -> None:
        vysledek = _spocitat(
            _nemoc(
                dpn_stav=STAV_ANO,
                obdobi_dpn=(ObdobiDpnNemoci(date(2024, 6, 1), date(2024, 6, 3)),),
            ),
            _nemoc(datum_uznani=date(2024, 6, 16)),
        )
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.hodnota, 3)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.stav, STAV_NEUPLNY)
        self.assertEqual(vysledek.dny_dpn_ve_sledovanem_obdobi.duvod, DUVOD_NEZJISTENA_DPN)

    def test_potvrzena_nepritomnost_nepripousti_obdobi(self) -> None:
        with self.assertRaises(ValueError):
            _nemoc(
                dpn_stav=STAV_NE,
                obdobi_dpn=(ObdobiDpnNemoci(date(2024, 6, 1), date(2024, 6, 2)),),
            )

    def test_neplatny_interval_a_datum_bez_ano_se_odmitnou(self) -> None:
        with self.assertRaises(ValueError):
            ObdobiDpnNemoci(date(2024, 6, 5), date(2024, 6, 4))
        with self.assertRaises(ValueError):
            _nemoc(zsu_stav=STAV_NE, zsu_datum=date(2024, 6, 1))
        with self.assertRaises(ValueError):
            _nemoc(umrti_stav=STAV_NEZJISTENO, umrti_datum=date(2024, 6, 1))
        with self.assertRaises(TypeError):
            _nemoc(datum_uznani=datetime(2024, 6, 15, 8, 0))

    def test_vypocet_neodkazuje_na_databazi_ani_knihu_urazu(self) -> None:
        zdroj = inspect.getsource(spocitat_nemoci)
        modul = inspect.getsource(spocitat_nemoci.__globals__["NemocSouvisejiciSPraci"])
        text = zdroj + modul
        self.assertNotIn("sqlalchemy", text)
        self.assertNotIn("kniha_urazu", text)
        self.assertNotIn("date.today", inspect.getsource(
            __import__("moduly.statistiky.jadro.nemoci", fromlist=["nemoci"])
        ))
