"""Výpočetní jádro statistik: absolutní ukazatele pracovní úrazovosti."""

from __future__ import annotations

import inspect
import unittest
from datetime import date, datetime
from decimal import Decimal

from moduly.statistiky.jadro import (
    DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
    DRUH_S_DPN_DELSI_NEZ_3,
    DRUH_S_DPN_NEPRESAHUJICI_3,
    DRUH_SMRTELNY,
    DRUH_ZAVAZNY,
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    SledovaneObdobi,
    klasifikovat_pracovni_uraz,
    spocitat_absolutni_ukazatele,
)

ROK = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
ROZHODNY = date(2024, 12, 31)

KIND_DO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_NAD_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
KIND_SERIOUS = "závažný pracovní úraz (hospitalizace více než 5 po sobě jdoucích dnů)"
KIND_FATAL = "smrtelný"


def _uraz(**kwargs) -> AnonymizovanyPracovniUraz:
    data = {"datum_vzniku": date(2024, 6, 15)}
    data.update(kwargs)
    return AnonymizovanyPracovniUraz(**data)


def _spocitat(*urazy, obdobi=ROK, rozhodny_den=ROZHODNY):
    return spocitat_absolutni_ukazatele(
        urazy,
        obdobi,
        rozhodny_den=rozhodny_den,
    )


class SledovaneObdobiTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_obe_hranice_patri_do_obdobi(self) -> None:
        obdobi = SledovaneObdobi(date(2024, 3, 1), date(2024, 3, 31))
        self.assertTrue(obdobi.obsahuje(date(2024, 3, 1)))
        self.assertTrue(obdobi.obsahuje(date(2024, 3, 31)))
        self.assertFalse(obdobi.obsahuje(date(2024, 2, 29)))
        self.assertFalse(obdobi.obsahuje(date(2024, 4, 1)))

    def test_konec_pred_zacatkem_se_odmitne(self) -> None:
        with self.assertRaises(ValueError):
            SledovaneObdobi(date(2024, 5, 2), date(2024, 5, 1))


class MesicniVstupTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_prumer_ma_nejvyse_dve_desetinna_mista(self) -> None:
        vstup = MesicniStatistickyVstup(
            2024,
            6,
            Decimal("123.40"),
            1600,
        )
        self.assertEqual(vstup.prumerny_pocet_zamestnancu, Decimal("123.40"))
        self.assertEqual(vstup.odpracovane_hodiny, 1600)
        cele = MesicniStatistickyVstup(2024, 6, 10, 0)
        self.assertEqual(cele.prumerny_pocet_zamestnancu, Decimal("10.00"))

    def test_treti_desetinne_misto_a_neplatny_mesic_se_odmitnou(self) -> None:
        with self.assertRaises(ValueError):
            MesicniStatistickyVstup(2024, 6, Decimal("1.234"), 10)
        with self.assertRaises(ValueError):
            MesicniStatistickyVstup(2024, 13, Decimal("1.00"), 10)
        with self.assertRaises(ValueError):
            MesicniStatistickyVstup(2024, 6, Decimal("-1.00"), 10)
        with self.assertRaises(ValueError):
            MesicniStatistickyVstup(2024, 6, Decimal("1.00"), -1)

    def test_zamestnanci_a_hodiny_jsou_nezavisle_nepovinne(self) -> None:
        obe = MesicniStatistickyVstup(2024, 1, Decimal("10.00"), 100)
        jen_zamestnanci = MesicniStatistickyVstup(2024, 1, prumerny_pocet_zamestnancu=0)
        jen_hodiny = MesicniStatistickyVstup(2024, 1, odpracovane_hodiny=0)
        zadne = MesicniStatistickyVstup(2024, 1)
        self.assertEqual(obe.prumerny_pocet_zamestnancu, Decimal("10.00"))
        self.assertEqual(obe.odpracovane_hodiny, 100)
        self.assertEqual(jen_zamestnanci.prumerny_pocet_zamestnancu, Decimal("0.00"))
        self.assertIsNone(jen_zamestnanci.odpracovane_hodiny)
        self.assertIsNone(jen_hodiny.prumerny_pocet_zamestnancu)
        self.assertEqual(jen_hodiny.odpracovane_hodiny, 0)
        self.assertIsNone(zadne.prumerny_pocet_zamestnancu)
        self.assertIsNone(zadne.odpracovane_hodiny)


class AbsolutniUkazateleTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_prazdna_mnozina(self) -> None:
        vysledek = _spocitat()
        self.assertEqual(vysledek.celkem, 0)
        self.assertEqual(vysledek.bez_dpn, 0)
        self.assertEqual(vysledek.s_dpn, 0)
        self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 0)
        self.assertEqual(vysledek.zavazne, 0)
        self.assertEqual(vysledek.smrtelne, 0)

    def test_hranice_obdobi_se_pocitaji_vcetne(self) -> None:
        obdobi = SledovaneObdobi(date(2024, 3, 1), date(2024, 3, 31))
        vysledek = _spocitat(
            _uraz(datum_vzniku=date(2024, 2, 29), druh_urazu=KIND_FATAL),
            _uraz(datum_vzniku=date(2024, 3, 1), druh_urazu=KIND_FATAL),
            _uraz(datum_vzniku=date(2024, 3, 31), druh_urazu=KIND_SERIOUS),
            _uraz(datum_vzniku=date(2024, 4, 1), druh_urazu=KIND_SERIOUS),
            obdobi=obdobi,
        )
        self.assertEqual(vysledek.celkem, 2)
        self.assertEqual(vysledek.smrtelne, 1)
        self.assertEqual(vysledek.zavazne, 1)

    def test_dpn_v_delce_1_az_4_dnu(self) -> None:
        zacatek = date(2024, 5, 1)
        delky = {
            1: date(2024, 5, 1),
            2: date(2024, 5, 2),
            3: date(2024, 5, 3),
            4: date(2024, 5, 4),
        }
        vysledek = _spocitat(
            *[_uraz(dpn_od=zacatek, dpn_do=konec) for konec in delky.values()]
        )
        self.assertEqual(vysledek.celkem, 4)
        self.assertEqual(vysledek.s_dpn, 4)
        self.assertEqual(vysledek.bez_dpn, 0)
        self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 1)
        self.assertEqual(vysledek.metodicky_nejednoznacne, 0)

    def test_probihajici_dpn_se_pocita_k_rozhodnemu_dni(self) -> None:
        uraz = _uraz(dpn_od=date(2024, 6, 10), dpn_do=None)
        tri_dny = _spocitat(uraz, rozhodny_den=date(2024, 6, 12))
        ctyri_dny = _spocitat(uraz, rozhodny_den=date(2024, 6, 13))
        self.assertEqual(tri_dny.s_dpn, 1)
        self.assertEqual(tri_dny.dpn_delsi_nez_3_kalendarni_dny, 0)
        self.assertEqual(ctyri_dny.s_dpn, 1)
        self.assertEqual(ctyri_dny.dpn_delsi_nez_3_kalendarni_dny, 1)
        s_druhem = _spocitat(
            _uraz(druh_urazu=KIND_DO_3, dpn_od=date(2024, 6, 10), dpn_do=None),
            rozhodny_den=date(2024, 6, 13),
        )
        self.assertEqual(s_druhem.s_dpn, 1)
        self.assertEqual(s_druhem.bez_dpn, 0)
        self.assertEqual(s_druhem.dpn_delsi_nez_3_kalendarni_dny, 1)
        self.assertEqual(s_druhem.metodicky_nejednoznacne, 1)

    def test_ukoncena_dpn_se_k_rozhodnemu_dni_pocita_jen_do_nej(self) -> None:
        uraz = _uraz(
            datum_vzniku=date(2024, 12, 10),
            dpn_od=date(2024, 12, 10),
            dpn_do=date(2024, 12, 20),
        )
        klasifikace = klasifikovat_pracovni_uraz(
            uraz,
            ROK,
            rozhodny_den=date(2024, 12, 12),
        )
        self.assertTrue(klasifikace.s_dpn)
        self.assertFalse(klasifikace.bez_dpn)
        self.assertFalse(klasifikace.dpn_delsi_nez_3_kalendarni_dny)
        self.assertFalse(klasifikace.metodicky_nejednoznacny)
        self.assertEqual(klasifikace.delka_dpn_k_rozhodnemu_dni, 3)
        self.assertEqual(klasifikace.celkova_delka_ukoncene_dpn, 11)
        po_ukonceni = klasifikovat_pracovni_uraz(
            uraz,
            ROK,
            rozhodny_den=date(2024, 12, 31),
        )
        self.assertEqual(po_ukonceni.delka_dpn_k_rozhodnemu_dni, 11)
        self.assertEqual(po_ukonceni.celkova_delka_ukoncene_dpn, 11)
        self.assertTrue(po_ukonceni.dpn_delsi_nez_3_kalendarni_dny)

    def test_kategorie_se_prekryvaji(self) -> None:
        vysledek = _spocitat(
            _uraz(
                druh_urazu=KIND_SERIOUS,
                dpn_od=date(2024, 6, 1),
                dpn_do=date(2024, 6, 8),
            ),
            _uraz(
                druh_urazu=KIND_FATAL,
                dpn_od=date(2024, 7, 1),
                dpn_do=date(2024, 7, 2),
            ),
        )
        self.assertEqual(vysledek.celkem, 2)
        self.assertEqual(vysledek.zavazne, 1)
        self.assertEqual(vysledek.smrtelne, 1)
        self.assertEqual(vysledek.s_dpn, 2)
        self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 1)
        self.assertEqual(vysledek.bez_dpn, 0)

    def test_chybejici_udaje_se_neberou_jako_nula_ani_jako_ne(self) -> None:
        vysledek = _spocitat(
            _uraz(datum_vzniku=None, druh_urazu=KIND_FATAL, dpn_od=date(2024, 1, 1)),
            _uraz(druh_urazu="", dpn_od=None, dpn_do=None),
        )
        self.assertEqual(vysledek.celkem, 1)
        self.assertEqual(vysledek.smrtelne, 0)
        self.assertEqual(vysledek.zavazne, 0)
        self.assertEqual(vysledek.bez_dpn, 0)
        self.assertEqual(vysledek.s_dpn, 0)
        self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 0)
        self.assertEqual(vysledek.metodicky_nejednoznacne, 0)

    def test_zacatek_dpn_po_rozhodnem_dni_neni_vznikla(self) -> None:
        po_dni = _spocitat(
            _uraz(dpn_od=date(2024, 8, 10), dpn_do=None),
            rozhodny_den=date(2024, 8, 1),
        )
        v_den = _spocitat(
            _uraz(dpn_od=date(2024, 8, 1), dpn_do=None),
            rozhodny_den=date(2024, 8, 1),
        )
        do_tri_po_dni = _spocitat(
            _uraz(druh_urazu=KIND_DO_3, dpn_od=date(2024, 8, 10), dpn_do=None),
            rozhodny_den=date(2024, 8, 1),
        )
        self.assertEqual(po_dni.s_dpn, 0)
        self.assertEqual(po_dni.bez_dpn, 0)
        self.assertEqual(po_dni.dpn_delsi_nez_3_kalendarni_dny, 0)
        self.assertEqual(po_dni.metodicky_nejednoznacne, 0)
        self.assertEqual(do_tri_po_dni.s_dpn, 0)
        self.assertEqual(do_tri_po_dni.bez_dpn, 0)
        self.assertEqual(do_tri_po_dni.metodicky_nejednoznacne, 0)
        self.assertEqual(v_den.s_dpn, 1)
        self.assertEqual(v_den.dpn_delsi_nez_3_kalendarni_dny, 0)

    def test_kladne_bez_dpn_a_rozpor_s_datem(self) -> None:
        vysledek = _spocitat(
            _uraz(bez_pracovni_neschopnosti=True),
            _uraz(
                bez_pracovni_neschopnosti=True,
                dpn_od=date(2024, 6, 1),
                dpn_do=date(2024, 6, 10),
                druh_urazu=KIND_SERIOUS,
            ),
        )
        self.assertEqual(vysledek.celkem, 2)
        self.assertEqual(vysledek.bez_dpn, 1)
        self.assertEqual(vysledek.s_dpn, 0)
        self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 0)
        self.assertEqual(vysledek.zavazne, 1)
        self.assertEqual(vysledek.metodicky_nejednoznacne, 1)

    def test_false_u_bez_dpn_se_neprijme(self) -> None:
        with self.assertRaises(ValueError):
            _uraz(bez_pracovni_neschopnosti=False)

    def test_hromadny_uraz_se_pocita_jako_jeden_pripad(self) -> None:
        vysledek = _spocitat(
            _uraz(celkovy_pocet_zranenych=5, druh_urazu=KIND_SERIOUS),
            _uraz(celkovy_pocet_zranenych=1, druh_urazu=KIND_FATAL),
        )
        self.assertEqual(vysledek.celkem, 2)
        self.assertEqual(vysledek.zavazne, 1)
        self.assertEqual(vysledek.smrtelne, 1)

    def test_vypocet_necte_systemove_datum(self) -> None:
        import moduly.statistiky.jadro.vypocet as vypocet

        zdroj = inspect.getsource(vypocet)
        self.assertNotIn(".today(", zdroj)
        self.assertNotIn(".now(", zdroj)
        vysledek = _spocitat(
            _uraz(dpn_od=date(2024, 6, 1), dpn_do=None),
            rozhodny_den=date(2024, 6, 5),
        )
        self.assertEqual(vysledek.s_dpn, 1)
        self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 1)

    def test_casovy_okamzik_neni_datum(self) -> None:
        with self.assertRaises(TypeError):
            _uraz(datum_vzniku=datetime(2024, 6, 15, 8, 0))

    def test_zname_druhy_odpovidaji_ciselniku(self) -> None:
        self.assertEqual(DRUH_S_DPN_NEPRESAHUJICI_3, KIND_DO_3)
        self.assertEqual(DRUH_S_DPN_DELSI_NEZ_3, KIND_NAD_3)
        self.assertEqual(DRUH_ZAVAZNY, KIND_SERIOUS)
        self.assertEqual(DRUH_SMRTELNY, KIND_FATAL)
        self.assertEqual(DRUH_BEZ_PRACOVNI_NESCHOPNOSTI, "Bez pracovní neschopnosti")

    def test_druh_do_3_bez_dat_je_bez_dpn_a_druh_nad_3_bez_zacatku_ne(self) -> None:
        bez = _spocitat(_uraz(druh_urazu=DRUH_BEZ_PRACOVNI_NESCHOPNOSTI))
        do_tri = _spocitat(_uraz(druh_urazu=KIND_DO_3, zdroj=ZDROJ_KNIHA_URAZU))
        nad_tri = _spocitat(_uraz(druh_urazu=KIND_NAD_3))
        self.assertEqual((bez.bez_dpn, bez.s_dpn, bez.dpn_delsi_nez_3_kalendarni_dny), (1, 0, 0))
        self.assertEqual((do_tri.bez_dpn, do_tri.s_dpn, do_tri.dpn_delsi_nez_3_kalendarni_dny), (1, 0, 0))
        self.assertEqual((nad_tri.bez_dpn, nad_tri.s_dpn, nad_tri.dpn_delsi_nez_3_kalendarni_dny), (0, 0, 0))
        self.assertEqual(bez.metodicky_nejednoznacne, 0)
        self.assertEqual(do_tri.metodicky_nejednoznacne, 0)
        self.assertEqual(nad_tri.metodicky_nejednoznacne, 1)
        klasifikace = klasifikovat_pracovni_uraz(
            _uraz(druh_urazu=KIND_NAD_3),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        self.assertIsNone(klasifikace.delka_dpn_k_rozhodnemu_dni)
        self.assertIsNone(klasifikace.celkova_delka_ukoncene_dpn)
        self.assertTrue(klasifikace.metodicky_nejednoznacny)

    def test_rozpor_druhu_a_platnych_dat_je_videt(self) -> None:
        kratsi_nez_druh = klasifikovat_pracovni_uraz(
            _uraz(
                druh_urazu=KIND_NAD_3,
                dpn_od=date(2024, 6, 1),
                dpn_do=date(2024, 6, 2),
            ),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        delsi_nez_druh = klasifikovat_pracovni_uraz(
            _uraz(
                druh_urazu=KIND_DO_3,
                dpn_od=date(2024, 6, 1),
                dpn_do=date(2024, 6, 4),
            ),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        shoda = klasifikovat_pracovni_uraz(
            _uraz(
                druh_urazu=KIND_DO_3,
                dpn_od=date(2024, 6, 1),
                dpn_do=date(2024, 6, 3),
            ),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        self.assertTrue(kratsi_nez_druh.metodicky_nejednoznacny)
        self.assertTrue(kratsi_nez_druh.s_dpn)
        self.assertFalse(kratsi_nez_druh.bez_dpn)
        self.assertFalse(kratsi_nez_druh.dpn_delsi_nez_3_kalendarni_dny)
        self.assertTrue(delsi_nez_druh.metodicky_nejednoznacny)
        self.assertTrue(delsi_nez_druh.s_dpn)
        self.assertFalse(delsi_nez_druh.bez_dpn)
        self.assertTrue(delsi_nez_druh.dpn_delsi_nez_3_kalendarni_dny)
        self.assertFalse(shoda.metodicky_nejednoznacny)
        self.assertTrue(shoda.s_dpn)
        self.assertFalse(shoda.dpn_delsi_nez_3_kalendarni_dny)

    def test_druh_nad_3_a_zacatek_po_rozhodnem_dni_je_rozpor(self) -> None:
        klasifikace = klasifikovat_pracovni_uraz(
            _uraz(druh_urazu=KIND_NAD_3, dpn_od=date(2024, 9, 10), dpn_do=None),
            ROK,
            rozhodny_den=date(2024, 9, 1),
        )
        self.assertFalse(klasifikace.s_dpn)
        self.assertFalse(klasifikace.bez_dpn)
        self.assertFalse(klasifikace.dpn_delsi_nez_3_kalendarni_dny)
        self.assertTrue(klasifikace.metodicky_nejednoznacny)

    def test_zavaznost_a_smrtelnost_jen_u_celeho_znameho_druhu(self) -> None:
        zavazny = _spocitat(_uraz(druh_urazu="  ZÁVAŽNÝ pracovní úraz (hospitalizace více než 5 po sobě jdoucích dnů)  "))
        smrtelny = _spocitat(_uraz(druh_urazu="Smrtelný"))
        fragmenty = _spocitat(
            _uraz(druh_urazu="smrt"),
            _uraz(druh_urazu="nesmrtelný"),
            _uraz(druh_urazu="závažný"),
            _uraz(druh_urazu="bez pn"),
            _uraz(druh_urazu="úraz se závažným zraněním a smrtelným následkem"),
        )
        self.assertEqual(zavazny.zavazne, 1)
        self.assertEqual(zavazny.smrtelne, 0)
        self.assertEqual(smrtelny.smrtelne, 1)
        self.assertEqual(smrtelny.zavazne, 0)
        self.assertEqual(fragmenty.celkem, 5)
        self.assertEqual(fragmenty.zavazne, 0)
        self.assertEqual(fragmenty.smrtelne, 0)
        self.assertEqual(fragmenty.bez_dpn, 0)
        self.assertEqual(fragmenty.s_dpn, 0)

    def test_s_dpn_a_bez_dpn_se_neprekryvaji(self) -> None:
        pripady = (
            _uraz(bez_pracovni_neschopnosti=True, dpn_od=date(2024, 6, 1), dpn_do=date(2024, 6, 4)),
            _uraz(druh_urazu=DRUH_BEZ_PRACOVNI_NESCHOPNOSTI, dpn_od=date(2024, 6, 1), dpn_do=date(2024, 6, 2)),
            _uraz(druh_urazu=KIND_NAD_3, bez_pracovni_neschopnosti=True),
            _uraz(druh_urazu=KIND_DO_3, dpn_od=date(2024, 6, 1), dpn_do=date(2024, 6, 8)),
        )
        vysledek = _spocitat(*pripady)
        for uraz in pripady:
            klasifikace = klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=ROZHODNY)
            self.assertFalse(klasifikace.bez_dpn and klasifikace.s_dpn)
        self.assertEqual(vysledek.bez_dpn, 0)
        self.assertEqual(vysledek.s_dpn, 1)
        self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 1)
        self.assertEqual(vysledek.metodicky_nejednoznacne, 4)

    def test_cely_text_bez_dpn_neni_cast_slova(self) -> None:
        cele = _spocitat(_uraz(druh_urazu="Bez pracovní neschopnosti"))
        mimo_nabidku = _spocitat(
            _uraz(druh_urazu="pracovní úraz bez pracovní neschopnosti"),
            _uraz(druh_urazu="bez pn"),
            _uraz(druh_urazu=""),
        )
        self.assertEqual(cele.bez_dpn, 1)
        self.assertEqual(cele.s_dpn, 0)
        self.assertEqual(mimo_nabidku.bez_dpn, 0)
        self.assertEqual(mimo_nabidku.s_dpn, 0)

    def test_konzistentni_delky_od_nuly_do_ctyr_dnu(self) -> None:
        pripady = (
            _uraz(druh_urazu=KIND_DO_3, zdroj=ZDROJ_KNIHA_URAZU),
            _uraz(druh_urazu=KIND_DO_3, dpn_od=date(2024, 5, 1), dpn_do=date(2024, 5, 1)),
            _uraz(druh_urazu=KIND_DO_3, dpn_od=date(2024, 5, 1), dpn_do=date(2024, 5, 2)),
            _uraz(druh_urazu=KIND_DO_3, dpn_od=date(2024, 5, 1), dpn_do=date(2024, 5, 3)),
            _uraz(druh_urazu=KIND_NAD_3, dpn_od=date(2024, 5, 1), dpn_do=date(2024, 5, 4)),
        )
        ocekavano = (
            (1, 1, 0, 0),
            (1, 0, 1, 0),
            (1, 0, 1, 0),
            (1, 0, 1, 0),
            (1, 0, 1, 1),
        )
        for uraz, (celkem, bez, s_dpn, nad_3) in zip(pripady, ocekavano, strict=True):
            vysledek = _spocitat(uraz)
            self.assertEqual(
                (
                    vysledek.celkem,
                    vysledek.bez_dpn,
                    vysledek.s_dpn,
                    vysledek.dpn_delsi_nez_3_kalendarni_dny,
                ),
                (celkem, bez, s_dpn, nad_3),
            )
            self.assertEqual(vysledek.metodicky_nejednoznacne, 0)

    def test_jednodenni_dpn_v_den_vzniku_i_den_po_nem(self) -> None:
        vznik = date(2024, 6, 15)
        v_den = _uraz(
            datum_vzniku=vznik,
            druh_urazu=KIND_DO_3,
            dpn_od=vznik,
            dpn_do=vznik,
        )
        nasledujici = _uraz(
            datum_vzniku=vznik,
            druh_urazu=KIND_DO_3,
            dpn_od=date(2024, 6, 16),
            dpn_do=date(2024, 6, 16),
        )
        for uraz in (v_den, nasledujici):
            vysledek = _spocitat(uraz)
            self.assertEqual(vysledek.celkem, 1)
            self.assertEqual(vysledek.bez_dpn, 0)
            self.assertEqual(vysledek.s_dpn, 1)
            self.assertEqual(vysledek.dpn_delsi_nez_3_kalendarni_dny, 0)
            self.assertEqual(vysledek.metodicky_nejednoznacne, 0)
        self.assertEqual(v_den.dpn_od, vznik)
        self.assertEqual(nasledujici.dpn_od, date(2024, 6, 16))

    def test_nasledny_vznik_dpn_u_urazu_puvodne_bez_dpn(self) -> None:
        puvodne = _spocitat(_uraz(druh_urazu=KIND_DO_3, zdroj=ZDROJ_KNIHA_URAZU))
        po_vzniku = _spocitat(
            _uraz(
                druh_urazu=KIND_DO_3,
                dpn_od=date(2024, 6, 20),
                dpn_do=date(2024, 6, 20),
            )
        )
        self.assertEqual((puvodne.bez_dpn, puvodne.s_dpn), (1, 0))
        self.assertEqual((po_vzniku.bez_dpn, po_vzniku.s_dpn), (0, 1))
        self.assertEqual(po_vzniku.dpn_delsi_nez_3_kalendarni_dny, 0)
        self.assertEqual(po_vzniku.metodicky_nejednoznacne, 0)

    def test_zavazny_a_smrtelny_uraz_s_dpn_i_bez_dolozeni(self) -> None:
        for druh, zavazne, smrtelne in (
            (KIND_SERIOUS, 1, 0),
            (KIND_FATAL, 0, 1),
        ):
            bez_dat = _spocitat(_uraz(druh_urazu=druh))
            dva_dny = _spocitat(
                _uraz(
                    druh_urazu=druh,
                    dpn_od=date(2024, 6, 1),
                    dpn_do=date(2024, 6, 2),
                )
            )
            pet_dnu = _spocitat(
                _uraz(
                    druh_urazu=druh,
                    dpn_od=date(2024, 6, 1),
                    dpn_do=date(2024, 6, 5),
                )
            )
            self.assertEqual(bez_dat.zavazne, zavazne)
            self.assertEqual(bez_dat.smrtelne, smrtelne)
            self.assertEqual(bez_dat.bez_dpn, 0)
            self.assertEqual(bez_dat.s_dpn, 0)
            self.assertEqual(bez_dat.metodicky_nejednoznacne, 0)
            self.assertEqual(dva_dny.s_dpn, 1)
            self.assertEqual(dva_dny.bez_dpn, 0)
            self.assertEqual(dva_dny.dpn_delsi_nez_3_kalendarni_dny, 0)
            self.assertEqual(dva_dny.zavazne, zavazne)
            self.assertEqual(dva_dny.smrtelne, smrtelne)
            self.assertEqual(pet_dnu.s_dpn, 1)
            self.assertEqual(pet_dnu.dpn_delsi_nez_3_kalendarni_dny, 1)
            self.assertEqual(pet_dnu.metodicky_nejednoznacne, 0)

    def test_neplatny_interval_je_videt_a_nedoplni_delku(self) -> None:
        klasifikace = klasifikovat_pracovni_uraz(
            _uraz(dpn_od=date(2024, 6, 20), dpn_do=date(2024, 6, 10)),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        self.assertTrue(klasifikace.s_dpn)
        self.assertFalse(klasifikace.bez_dpn)
        self.assertFalse(klasifikace.dpn_delsi_nez_3_kalendarni_dny)
        self.assertTrue(klasifikace.metodicky_nejednoznacny)
        self.assertIsNone(klasifikace.delka_dpn_k_rozhodnemu_dni)
        self.assertIsNone(klasifikace.celkova_delka_ukoncene_dpn)

    def test_chybejici_historie_neni_potvrzena_neexistence_dpn(self) -> None:
        chybejici = _spocitat(_uraz(druh_urazu="", dpn_od=None, dpn_do=None))
        potvrzena = _spocitat(_uraz(bez_pracovni_neschopnosti=True))
        self.assertEqual(chybejici.celkem, 1)
        self.assertEqual(chybejici.bez_dpn, 0)
        self.assertEqual(chybejici.s_dpn, 0)
        self.assertEqual(chybejici.metodicky_nejednoznacne, 0)
        self.assertEqual(potvrzena.bez_dpn, 1)
        self.assertEqual(potvrzena.s_dpn, 0)
        self.assertEqual(potvrzena.metodicky_nejednoznacne, 0)

    def test_kategorie_s_dpn_a_bez_dpn_se_neprekryvaji_ani_po_novych_pravidlech(self) -> None:
        pripady = (
            _uraz(druh_urazu=KIND_DO_3, zdroj=ZDROJ_KNIHA_URAZU),
            _uraz(druh_urazu=KIND_DO_3, dpn_od=date(2024, 5, 1), dpn_do=date(2024, 5, 1)),
            _uraz(druh_urazu=KIND_DO_3, dpn_od=date(2024, 5, 1), dpn_do=date(2024, 5, 4)),
            _uraz(druh_urazu=KIND_NAD_3),
            _uraz(druh_urazu=KIND_NAD_3, dpn_od=date(2024, 9, 10)),
            _uraz(bez_pracovni_neschopnosti=True, dpn_od=date(2024, 6, 1), dpn_do=date(2024, 6, 2)),
            _uraz(druh_urazu=KIND_SERIOUS),
            _uraz(druh_urazu=KIND_FATAL, dpn_od=date(2024, 6, 1), dpn_do=date(2024, 6, 6)),
            _uraz(dpn_od=date(2024, 8, 10), dpn_do=None),
        )
        for uraz in pripady:
            klasifikace = klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=ROZHODNY)
            self.assertFalse(klasifikace.bez_dpn and klasifikace.s_dpn)
            if klasifikace.dpn_delsi_nez_3_kalendarni_dny:
                self.assertTrue(klasifikace.s_dpn)

    def test_druh_do_3_bez_dat_plati_jen_pro_soucasnou_knihu(self) -> None:
        kniha = klasifikovat_pracovni_uraz(
            _uraz(druh_urazu=KIND_DO_3, zdroj=ZDROJ_KNIHA_URAZU),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        historie = klasifikovat_pracovni_uraz(
            _uraz(druh_urazu=KIND_DO_3, zdroj=ZDROJ_HISTORICKY),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        neznamy = klasifikovat_pracovni_uraz(
            _uraz(druh_urazu=KIND_DO_3),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        potvrzena_historie = klasifikovat_pracovni_uraz(
            _uraz(
                druh_urazu=KIND_DO_3,
                zdroj=ZDROJ_HISTORICKY,
                bez_pracovni_neschopnosti=True,
            ),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        self.assertTrue(kniha.bez_dpn)
        self.assertFalse(kniha.s_dpn)
        self.assertFalse(kniha.metodicky_nejednoznacny)
        self.assertFalse(historie.bez_dpn)
        self.assertFalse(historie.s_dpn)
        self.assertFalse(historie.metodicky_nejednoznacny)
        self.assertFalse(neznamy.bez_dpn)
        self.assertFalse(neznamy.s_dpn)
        self.assertFalse(neznamy.metodicky_nejednoznacny)
        self.assertTrue(potvrzena_historie.bez_dpn)
        self.assertFalse(potvrzena_historie.s_dpn)
        self.assertFalse(potvrzena_historie.metodicky_nejednoznacny)
        with self.assertRaises(ValueError):
            _uraz(zdroj="jiny")

    def test_konec_dpn_bez_zacatku_je_nejednoznacny(self) -> None:
        pripady = (
            _uraz(dpn_od=None, dpn_do=date(2024, 6, 20)),
            _uraz(
                druh_urazu=KIND_DO_3,
                zdroj=ZDROJ_KNIHA_URAZU,
                dpn_od=None,
                dpn_do=date(2024, 6, 20),
            ),
            _uraz(
                bez_pracovni_neschopnosti=True,
                dpn_od=None,
                dpn_do=date(2024, 6, 20),
            ),
        )
        for uraz in pripady:
            klasifikace = klasifikovat_pracovni_uraz(uraz, ROK, rozhodny_den=ROZHODNY)
            self.assertFalse(klasifikace.bez_dpn)
            self.assertFalse(klasifikace.s_dpn)
            self.assertFalse(klasifikace.dpn_delsi_nez_3_kalendarni_dny)
            self.assertTrue(klasifikace.metodicky_nejednoznacny)
            self.assertIsNone(klasifikace.delka_dpn_k_rozhodnemu_dni)
            self.assertIsNone(klasifikace.celkova_delka_ukoncene_dpn)

    def test_rozpor_ukoncene_dpn_se_posuzuje_podle_celkove_delky(self) -> None:
        uraz_nad_3 = _uraz(
            datum_vzniku=date(2024, 12, 10),
            druh_urazu=KIND_NAD_3,
            dpn_od=date(2024, 12, 10),
            dpn_do=date(2024, 12, 20),
        )
        uraz_do_3 = _uraz(
            datum_vzniku=date(2024, 12, 10),
            druh_urazu=KIND_DO_3,
            dpn_od=date(2024, 12, 10),
            dpn_do=date(2024, 12, 20),
        )
        rozhodny = date(2024, 12, 12)
        nad_3 = klasifikovat_pracovni_uraz(uraz_nad_3, ROK, rozhodny_den=rozhodny)
        do_3 = klasifikovat_pracovni_uraz(uraz_do_3, ROK, rozhodny_den=rozhodny)
        self.assertEqual(nad_3.delka_dpn_k_rozhodnemu_dni, 3)
        self.assertEqual(nad_3.celkova_delka_ukoncene_dpn, 11)
        self.assertTrue(nad_3.s_dpn)
        self.assertFalse(nad_3.dpn_delsi_nez_3_kalendarni_dny)
        self.assertFalse(nad_3.metodicky_nejednoznacny)
        self.assertEqual(do_3.delka_dpn_k_rozhodnemu_dni, 3)
        self.assertEqual(do_3.celkova_delka_ukoncene_dpn, 11)
        self.assertTrue(do_3.s_dpn)
        self.assertFalse(do_3.bez_dpn)
        self.assertFalse(do_3.dpn_delsi_nez_3_kalendarni_dny)
        self.assertTrue(do_3.metodicky_nejednoznacny)
