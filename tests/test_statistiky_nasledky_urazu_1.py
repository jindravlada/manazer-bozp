"""Časové přiřazení ZSU a úmrtí v důsledku pracovního úrazu."""

from __future__ import annotations

import unittest
from datetime import date

from moduly.statistiky.jadro.dny_dpn import STAV_NEUPLNY, STAV_UPLNY
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nasledky_urazu import (
    DUVOD_UMRTI_URAZU_BEZ_DATA,
    DUVOD_ZSU_URAZU_PO_ROZHODNEM_DNI,
    NasledkyPracovnihoUrazu,
    spocitat_nasledky_urazu,
)
from moduly.statistiky.jadro.nemoci import STAV_ANO, STAV_NE, STAV_NEZJISTENO

ROK_2023 = SledovaneObdobi(date(2023, 1, 1), date(2023, 12, 31))
ROK_2024 = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
ROK_2025 = SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31))


class NasledkyUrazuTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_zsu_a_umrti_patri_do_roku_sveho_data(self) -> None:
        nasledky = (
            NasledkyPracovnihoUrazu(
                zsu_stav=STAV_ANO,
                zsu_datum=date(2024, 2, 10),
                umrti_stav=STAV_ANO,
                umrti_datum=date(2025, 1, 15),
            ),
        )
        rok_urazu = spocitat_nasledky_urazu(
            nasledky, ROK_2023, rozhodny_den=date(2025, 12, 31)
        )
        rok_zsu = spocitat_nasledky_urazu(
            nasledky, ROK_2024, rozhodny_den=date(2025, 12, 31)
        )
        rok_umrti = spocitat_nasledky_urazu(
            nasledky, ROK_2025, rozhodny_den=date(2025, 12, 31)
        )

        self.assertEqual(rok_urazu.pocet_zsu.hodnota, 0)
        self.assertEqual(rok_urazu.pocet_umrti.hodnota, 0)
        self.assertEqual(rok_zsu.pocet_zsu.hodnota, 1)
        self.assertEqual(rok_zsu.pocet_zsu.stav, STAV_UPLNY)
        self.assertEqual(rok_zsu.pocet_umrti.hodnota, 0)
        self.assertEqual(rok_umrti.pocet_umrti.hodnota, 1)
        self.assertEqual(rok_umrti.pocet_zsu.hodnota, 0)

    def test_datum_po_rozhodnem_dni_a_chybejici_datum_zustanou_neurcena(self) -> None:
        pozdeji = spocitat_nasledky_urazu(
            (
                NasledkyPracovnihoUrazu(
                    zsu_stav=STAV_ANO,
                    zsu_datum=date(2024, 8, 1),
                    umrti_stav=STAV_NE,
                ),
            ),
            ROK_2024,
            rozhodny_den=date(2024, 6, 30),
        )
        bez_data = spocitat_nasledky_urazu(
            (
                NasledkyPracovnihoUrazu(
                    zsu_stav=STAV_NE,
                    umrti_stav=STAV_ANO,
                ),
            ),
            ROK_2024,
            rozhodny_den=date(2024, 12, 31),
        )
        nezjisteno = spocitat_nasledky_urazu(
            (NasledkyPracovnihoUrazu(),),
            ROK_2024,
            rozhodny_den=date(2024, 12, 31),
        )

        self.assertEqual(pozdeji.pocet_zsu.hodnota, 0)
        self.assertEqual(pozdeji.pocet_zsu.stav, STAV_NEUPLNY)
        self.assertEqual(pozdeji.pocet_zsu.duvod, DUVOD_ZSU_URAZU_PO_ROZHODNEM_DNI)
        self.assertEqual(bez_data.pocet_umrti.hodnota, 0)
        self.assertEqual(bez_data.pocet_umrti.stav, STAV_NEUPLNY)
        self.assertEqual(bez_data.pocet_umrti.duvod, DUVOD_UMRTI_URAZU_BEZ_DATA)
        self.assertEqual(nezjisteno.pocet_zsu.stav, STAV_NEUPLNY)
        self.assertEqual(nezjisteno.pocet_umrti.stav, STAV_NEUPLNY)
        self.assertEqual(STAV_NEZJISTENO, "Nezjištěno")
