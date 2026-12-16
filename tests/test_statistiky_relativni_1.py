"""Relativní ukazatele a souhrn měsíčních vstupů."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from moduly.statistiky.jadro import (
    DUVOD_CHYBEJICI_HODINY,
    DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
    DUVOD_HODINY_NEUPLNEHO_OBDOBI,
    DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    DUVOD_NULOVY_POCET_URAZU,
    DUVOD_NULOVY_POCET_ZAMESTNANCU,
    DUVOD_ZADNA_UKONCENA_DPN,
    DUVOD_ZADNY_UPLNY_MESIC,
    VYCHOZI_KOEFICIENT_CETNOSTI,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    SledovaneObdobi,
    ZDROJ_KNIHA_URAZU,
    sestavit_vstupy_obdobi,
    spocitat_zakladni_ukazatele,
)

KIND_DO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_NAD_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"

LEDEN = SledovaneObdobi(date(2024, 1, 1), date(2024, 1, 31))
ROK_2024 = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))


def _vstup(
    rok: int,
    mesic: int,
    zamestnanci: Decimal | int | str | None = None,
    hodiny: int | None = None,
):
    return MesicniStatistickyVstup(rok, mesic, zamestnanci, hodiny)


def _uraz(**kwargs) -> AnonymizovanyPracovniUraz:
    data = {"datum_vzniku": date(2024, 6, 15)}
    data.update(kwargs)
    return AnonymizovanyPracovniUraz(**data)


def _rok(zamestnanci: int = 10, hodiny: int = 100, rok: int = 2024):
    return tuple(_vstup(rok, mesic, zamestnanci, hodiny) for mesic in range(1, 13))


class RelativniUkazateleTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_mesic_a_rok_se_pocitaji_ze_souhrnu(self) -> None:
        mesic = spocitat_zakladni_ukazatele(
            (_uraz(datum_vzniku=date(2024, 1, 10), dpn_od=date(2024, 1, 10), dpn_do=date(2024, 1, 12)),),
            LEDEN,
            (_vstup(2024, 1, Decimal("50.00"), 800),),
            rozhodny_den=date(2024, 1, 31),
        )
        self.assertEqual(mesic.vstupy.prumerny_pocet_zamestnancu.hodnota, Decimal("50.00"))
        self.assertEqual(mesic.vstupy.odpracovane_hodiny.hodnota, 800)
        self.assertEqual(mesic.cetnost_vsech.hodnota, Decimal("2"))
        self.assertEqual(mesic.cetnost_s_dpn.hodnota, Decimal("2"))
        self.assertEqual(mesic.absolutni.celkem, 1)

        rok = spocitat_zakladni_ukazatele(
            (_uraz(datum_vzniku=date(2024, 6, 1)),),
            ROK_2024,
            _rok(),
            rozhodny_den=date(2024, 12, 31),
        )
        self.assertEqual(rok.vstupy.prumerny_pocet_zamestnancu.hodnota, Decimal("10.00"))
        self.assertEqual(rok.vstupy.odpracovane_hodiny.hodnota, 1200)
        self.assertEqual(rok.cetnost_vsech.hodnota, Decimal(1) * 100 / Decimal("10.00"))
        self.assertTrue(rok.cetnost_vsech.uplny)

    def test_vaha_se_lisi_podle_delky_mesice_a_prestupneho_roku(self) -> None:
        prestupny = sestavit_vstupy_obdobi(
            SledovaneObdobi(date(2024, 1, 1), date(2024, 2, 29)),
            (
                _vstup(2024, 1, 100, 10),
                _vstup(2024, 2, 200, 20),
            ),
        )
        neprestupny = sestavit_vstupy_obdobi(
            SledovaneObdobi(date(2023, 1, 1), date(2023, 2, 28)),
            (
                _vstup(2023, 1, 100, 10),
                _vstup(2023, 2, 200, 20),
            ),
        )
        self.assertEqual(
            prestupny.prumerny_pocet_zamestnancu.hodnota,
            Decimal(100 * 31 + 200 * 29) / Decimal(31 + 29),
        )
        self.assertEqual(
            neprestupny.prumerny_pocet_zamestnancu.hodnota,
            Decimal(100 * 31 + 200 * 28) / Decimal(31 + 28),
        )
        self.assertNotEqual(
            prestupny.prumerny_pocet_zamestnancu.hodnota,
            neprestupny.prumerny_pocet_zamestnancu.hodnota,
        )
        self.assertNotEqual(
            prestupny.prumerny_pocet_zamestnancu.hodnota,
            prestupny.prumerny_pocet_zamestnancu.hodnota.quantize(Decimal("0.01")),
        )

    def test_neuplny_mesic_se_vazi_dny_a_hodiny_se_nedeli(self) -> None:
        obdobi = SledovaneObdobi(date(2024, 1, 1), date(2024, 2, 10))
        vstupy = (
            _vstup(2024, 1, Decimal("10.50"), 310),
            _vstup(2024, 2, Decimal("20.25"), 290),
        )
        souhrn = sestavit_vstupy_obdobi(obdobi, vstupy)
        self.assertEqual(souhrn.pocet_uplnych_mesicu, 1)
        self.assertEqual(souhrn.pocet_neuplnych_mesicu, 1)
        self.assertEqual(
            souhrn.prumerny_pocet_zamestnancu.hodnota,
            (Decimal("10.50") * 31 + Decimal("20.25") * 10) / Decimal(41),
        )
        self.assertEqual(souhrn.odpracovane_hodiny.hodnota, 310)
        self.assertTrue(souhrn.odpracovane_hodiny.dostupny)
        self.assertFalse(souhrn.odpracovane_hodiny.uplny)
        self.assertEqual(souhrn.odpracovane_hodiny.duvod, DUVOD_HODINY_NEUPLNEHO_OBDOBI)
        self.assertNotEqual(souhrn.odpracovane_hodiny.hodnota, 310 + 100)

        jen_cast = sestavit_vstupy_obdobi(
            SledovaneObdobi(date(2024, 1, 10), date(2024, 1, 20)),
            (_vstup(2024, 1, Decimal("10.50"), 310),),
        )
        self.assertEqual(jen_cast.prumerny_pocet_zamestnancu.hodnota, Decimal("10.50"))
        self.assertFalse(jen_cast.odpracovane_hodiny.dostupny)
        self.assertIsNone(jen_cast.odpracovane_hodiny.hodnota)
        self.assertEqual(jen_cast.odpracovane_hodiny.duvod, DUVOD_ZADNY_UPLNY_MESIC)

    def test_vlastni_koeficient_a_vychozi_sto(self) -> None:
        self.assertEqual(VYCHOZI_KOEFICIENT_CETNOSTI, 100)
        urazy = (
            _uraz(datum_vzniku=date(2024, 1, 4)),
            _uraz(datum_vzniku=date(2024, 1, 8)),
        )
        vstupy = (_vstup(2024, 1, 50, 100),)
        vychozi = spocitat_zakladni_ukazatele(
            urazy,
            LEDEN,
            vstupy,
            rozhodny_den=date(2024, 1, 31),
        )
        vlastni = spocitat_zakladni_ukazatele(
            urazy,
            LEDEN,
            vstupy,
            rozhodny_den=date(2024, 1, 31),
            koeficient=Decimal("1000"),
        )
        self.assertEqual(vychozi.cetnost_vsech.hodnota, Decimal("4"))
        self.assertEqual(vlastni.cetnost_vsech.hodnota, Decimal("40"))
        with self.assertRaises(ValueError):
            spocitat_zakladni_ukazatele(
                (),
                LEDEN,
                vstupy,
                rozhodny_den=date(2024, 1, 31),
                koeficient=0,
            )

    def test_nulova_urazovost_neni_chybejici_podil(self) -> None:
        vysledek = spocitat_zakladni_ukazatele(
            (),
            LEDEN,
            (_vstup(2024, 1, 25, 100),),
            rozhodny_den=date(2024, 1, 31),
        )
        self.assertEqual(vysledek.cetnost_vsech.hodnota, Decimal(0))
        self.assertTrue(vysledek.cetnost_vsech.dostupny)
        self.assertTrue(vysledek.cetnost_vsech.uplny)
        self.assertFalse(vysledek.podil_s_dpn_procenta.dostupny)
        self.assertIsNone(vysledek.podil_s_dpn_procenta.hodnota)
        self.assertEqual(vysledek.podil_s_dpn_procenta.duvod, DUVOD_NULOVY_POCET_URAZU)

    def test_nula_a_chybejici_zamestnanci_nedavaji_cetnost_nula(self) -> None:
        nula = spocitat_zakladni_ukazatele(
            (_uraz(datum_vzniku=date(2024, 1, 3)),),
            LEDEN,
            (_vstup(2024, 1, 0, 0),),
            rozhodny_den=date(2024, 1, 31),
        )
        self.assertEqual(nula.vstupy.prumerny_pocet_zamestnancu.hodnota, Decimal("0.00"))
        self.assertTrue(nula.vstupy.prumerny_pocet_zamestnancu.dostupny)
        self.assertEqual(nula.vstupy.odpracovane_hodiny.hodnota, 0)
        self.assertFalse(nula.cetnost_vsech.dostupny)
        self.assertIsNone(nula.cetnost_vsech.hodnota)
        self.assertEqual(nula.cetnost_vsech.duvod, DUVOD_NULOVY_POCET_ZAMESTNANCU)

        chybi = spocitat_zakladni_ukazatele(
            (_uraz(datum_vzniku=date(2024, 1, 3)),),
            LEDEN,
            (),
            rozhodny_den=date(2024, 1, 31),
        )
        self.assertFalse(chybi.vstupy.prumerny_pocet_zamestnancu.dostupny)
        self.assertEqual(
            chybi.vstupy.prumerny_pocet_zamestnancu.duvod,
            DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
        )
        self.assertEqual(chybi.cetnost_s_dpn.duvod, DUVOD_CHYBEJICI_POCET_ZAMESTNANCU)
        self.assertIsNone(chybi.cetnost_s_dpn.hodnota)
        self.assertEqual(chybi.vstupy.chybejici_mesice, ((2024, 1),))

    def test_neuplny_mesicni_vstup_nerusi_hodiny_uplneho_mesice(self) -> None:
        obdobi = SledovaneObdobi(date(2024, 1, 1), date(2024, 2, 10))
        jen_leden = sestavit_vstupy_obdobi(obdobi, (_vstup(2024, 1, 10, 400),))
        self.assertFalse(jen_leden.prumerny_pocet_zamestnancu.dostupny)
        self.assertEqual(jen_leden.odpracovane_hodiny.hodnota, 400)
        self.assertTrue(jen_leden.odpracovane_hodiny.dostupny)
        self.assertFalse(jen_leden.odpracovane_hodiny.uplny)
        self.assertEqual(jen_leden.chybejici_mesice, ((2024, 2),))

        jen_unor = sestavit_vstupy_obdobi(obdobi, (_vstup(2024, 2, 10, 90),))
        self.assertFalse(jen_unor.odpracovane_hodiny.dostupny)
        self.assertEqual(jen_unor.odpracovane_hodiny.duvod, DUVOD_CHYBEJICI_HODINY)
        self.assertIsNone(jen_unor.odpracovane_hodiny.hodnota)

    def test_cetnost_se_nepocita_jako_prumer_mesicnich_cetnosti(self) -> None:
        obdobi = SledovaneObdobi(date(2023, 1, 1), date(2023, 2, 28))
        vysledek = spocitat_zakladni_ukazatele(
            (_uraz(datum_vzniku=date(2023, 1, 15)),),
            obdobi,
            (
                _vstup(2023, 1, 10, 100),
                _vstup(2023, 2, 30, 100),
            ),
            rozhodny_den=date(2023, 2, 28),
        )
        prumer = Decimal(10 * 31 + 30 * 28) / Decimal(31 + 28)
        self.assertEqual(vysledek.cetnost_vsech.hodnota, Decimal(1) * 100 / prumer)
        self.assertNotEqual(vysledek.cetnost_vsech.hodnota, Decimal(5))

    def test_nejednoznacna_klasifikace_dela_citatel_dpn_neuplny(self) -> None:
        vysledek = spocitat_zakladni_ukazatele(
            (
                _uraz(datum_vzniku=date(2024, 1, 5), druh_urazu=KIND_NAD_3),
                _uraz(
                    datum_vzniku=date(2024, 1, 8),
                    dpn_od=date(2024, 1, 8),
                    dpn_do=date(2024, 1, 12),
                ),
            ),
            LEDEN,
            (_vstup(2024, 1, 100, 100),),
            rozhodny_den=date(2024, 1, 31),
        )
        self.assertEqual(vysledek.absolutni.celkem, 2)
        self.assertEqual(vysledek.absolutni.metodicky_nejednoznacne, 1)
        self.assertTrue(vysledek.cetnost_vsech.uplny)
        self.assertEqual(vysledek.cetnost_vsech.hodnota, Decimal("2"))
        self.assertFalse(vysledek.cetnost_s_dpn.uplny)
        self.assertEqual(vysledek.cetnost_s_dpn.duvod, DUVOD_NEJEDNOZNACNA_KLASIFIKACE)
        self.assertEqual(vysledek.cetnost_s_dpn.hodnota, Decimal("1"))
        self.assertFalse(vysledek.cetnost_dpn_delsi_nez_3.uplny)
        self.assertFalse(vysledek.podil_s_dpn_procenta.uplny)
        self.assertEqual(vysledek.podil_s_dpn_procenta.hodnota, Decimal(50))

    def test_podil_s_dpn_a_prumerna_delka(self) -> None:
        vysledek = spocitat_zakladni_ukazatele(
            (
                _uraz(
                    datum_vzniku=date(2024, 6, 1),
                    dpn_od=date(2024, 6, 1),
                    dpn_do=date(2024, 6, 2),
                ),
                _uraz(
                    datum_vzniku=date(2024, 6, 3),
                    dpn_od=date(2024, 6, 3),
                    dpn_do=date(2024, 6, 6),
                ),
                _uraz(
                    datum_vzniku=date(2024, 6, 10),
                    druh_urazu=KIND_DO_3,
                    zdroj=ZDROJ_KNIHA_URAZU,
                ),
                _uraz(
                    datum_vzniku=date(2024, 6, 11),
                    druh_urazu=KIND_DO_3,
                    zdroj=ZDROJ_KNIHA_URAZU,
                ),
            ),
            ROK_2024,
            _rok(zamestnanci=40, hodiny=10),
            rozhodny_den=date(2024, 12, 31),
        )
        self.assertEqual(vysledek.podil_s_dpn_procenta.hodnota, Decimal(50))
        self.assertTrue(vysledek.podil_s_dpn_procenta.uplny)
        self.assertEqual(vysledek.prumerna_delka_ukoncene_dpn.hodnota, Decimal(3))
        self.assertTrue(vysledek.prumerna_delka_ukoncene_dpn.uplny)
        self.assertEqual(vysledek.pocet_probihajici_dpn.hodnota, 0)

    def test_ukoncena_probihajici_a_dpn_po_rozhodnem_dni(self) -> None:
        rozhodny = date(2024, 6, 15)
        vysledek = spocitat_zakladni_ukazatele(
            (
                _uraz(
                    datum_vzniku=date(2024, 6, 1),
                    dpn_od=date(2024, 6, 1),
                    dpn_do=date(2024, 6, 3),
                ),
                _uraz(
                    datum_vzniku=date(2024, 6, 1),
                    dpn_od=date(2024, 6, 1),
                    dpn_do=rozhodny,
                ),
                _uraz(
                    datum_vzniku=date(2024, 6, 1),
                    dpn_od=date(2024, 6, 1),
                    dpn_do=date(2024, 6, 20),
                ),
                _uraz(
                    datum_vzniku=date(2024, 6, 10),
                    dpn_od=date(2024, 6, 10),
                    dpn_do=None,
                ),
            ),
            ROK_2024,
            _rok(),
            rozhodny_den=rozhodny,
        )
        self.assertEqual(vysledek.prumerna_delka_ukoncene_dpn.hodnota, Decimal(9))
        self.assertEqual(vysledek.pocet_probihajici_dpn.hodnota, 2)
        self.assertTrue(vysledek.pocet_probihajici_dpn.dostupny)

        jen_po_dni = spocitat_zakladni_ukazatele(
            (
                _uraz(
                    datum_vzniku=date(2024, 6, 1),
                    dpn_od=date(2024, 6, 1),
                    dpn_do=date(2024, 6, 20),
                ),
            ),
            ROK_2024,
            _rok(),
            rozhodny_den=rozhodny,
        )
        self.assertFalse(jen_po_dni.prumerna_delka_ukoncene_dpn.dostupny)
        self.assertEqual(jen_po_dni.prumerna_delka_ukoncene_dpn.duvod, DUVOD_ZADNA_UKONCENA_DPN)
        self.assertIsNone(jen_po_dni.prumerna_delka_ukoncene_dpn.hodnota)
        self.assertEqual(jen_po_dni.pocet_probihajici_dpn.hodnota, 1)

    def test_chybejici_hodiny_neblokuji_cetnost_a_obracene(self) -> None:
        bez_hodin = spocitat_zakladni_ukazatele(
            (_uraz(datum_vzniku=date(2024, 1, 4)),),
            LEDEN,
            (_vstup(2024, 1, 50, None),),
            rozhodny_den=date(2024, 1, 31),
        )
        self.assertEqual(bez_hodin.cetnost_vsech.hodnota, Decimal("2"))
        self.assertTrue(bez_hodin.cetnost_vsech.dostupny)
        self.assertTrue(bez_hodin.cetnost_vsech.uplny)
        self.assertFalse(bez_hodin.vstupy.odpracovane_hodiny.dostupny)
        self.assertEqual(bez_hodin.vstupy.odpracovane_hodiny.duvod, DUVOD_CHYBEJICI_HODINY)
        self.assertIsNone(bez_hodin.vstupy.odpracovane_hodiny.hodnota)

        bez_zamestnancu = spocitat_zakladni_ukazatele(
            (_uraz(datum_vzniku=date(2024, 1, 4)),),
            LEDEN,
            (_vstup(2024, 1, None, 0),),
            rozhodny_den=date(2024, 1, 31),
        )
        self.assertEqual(bez_zamestnancu.vstupy.odpracovane_hodiny.hodnota, 0)
        self.assertTrue(bez_zamestnancu.vstupy.odpracovane_hodiny.dostupny)
        self.assertTrue(bez_zamestnancu.vstupy.odpracovane_hodiny.uplny)
        self.assertFalse(bez_zamestnancu.cetnost_vsech.dostupny)
        self.assertEqual(
            bez_zamestnancu.cetnost_vsech.duvod,
            DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
        )
        self.assertIsNone(bez_zamestnancu.cetnost_vsech.hodnota)

        prazdny = sestavit_vstupy_obdobi(LEDEN, (_vstup(2024, 1),))
        self.assertFalse(prazdny.prumerny_pocet_zamestnancu.dostupny)
        self.assertFalse(prazdny.odpracovane_hodiny.dostupny)
        self.assertEqual(prazdny.chybejici_mesice, ())

    def test_neuplne_obdobi_ma_dilci_hodiny_a_uplnou_cetnost(self) -> None:
        obdobi = SledovaneObdobi(date(2024, 1, 1), date(2024, 2, 10))
        vysledek = spocitat_zakladni_ukazatele(
            (_uraz(datum_vzniku=date(2024, 1, 15)),),
            obdobi,
            (
                _vstup(2024, 1, 40, 800),
                _vstup(2024, 2, 80, 900),
            ),
            rozhodny_den=date(2024, 2, 10),
        )
        hodiny = vysledek.vstupy.odpracovane_hodiny
        self.assertEqual(hodiny.hodnota, 800)
        self.assertTrue(hodiny.dostupny)
        self.assertFalse(hodiny.uplny)
        self.assertEqual(hodiny.duvod, DUVOD_HODINY_NEUPLNEHO_OBDOBI)
        self.assertTrue(vysledek.vstupy.prumerny_pocet_zamestnancu.uplny)
        self.assertTrue(vysledek.cetnost_vsech.dostupny)
        self.assertTrue(vysledek.cetnost_vsech.uplny)
        self.assertNotEqual(vysledek.cetnost_vsech.duvod, DUVOD_HODINY_NEUPLNEHO_OBDOBI)

    def test_stejny_mesic_dvakrat_se_odmitne(self) -> None:
        with self.assertRaises(ValueError):
            sestavit_vstupy_obdobi(
                LEDEN,
                (
                    _vstup(2024, 1, 10, 10),
                    _vstup(2024, 1, 20, 20),
                ),
            )
