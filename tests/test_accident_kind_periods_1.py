"""Kontrola druhu úrazu podle celkové DPN a souvislé hospitalizace.

Test neotevírá provozní databázi a nevolá systémové datum ve výpočtu.
"""

from __future__ import annotations

import unittest
from datetime import date

from moduly.kniha_urazu.sluzby.accident_episode_service import accident_episode_service
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    dny_dpn_pro_kontrolu_druhu,
    is_dpn_kind_mismatch,
    upozorneni_hospitalizace_druh,
)

KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
KIND_SERIOUS = "závažný pracovní úraz (hospitalizace více než 5 po sobě jdoucích dnů)"
KIND_FATAL = "smrtelný"
ROZHODNY = date(2026, 6, 15)


class KontrolaDruhuObdobiTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_presne_3_a_4_dny_prvotni_dpn(self) -> None:
        tri = self._dny(date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 3), [])
        ctyri = self._dny(date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 4), [])
        self.assertEqual(tri, 3)
        self.assertEqual(ctyri, 4)
        self.assertFalse(is_dpn_kind_mismatch(KIND_UP_TO_3, tri))
        self.assertTrue(is_dpn_kind_mismatch(KIND_OVER_3, tri))
        self.assertTrue(is_dpn_kind_mismatch(KIND_UP_TO_3, ctyri))
        self.assertFalse(is_dpn_kind_mismatch(KIND_OVER_3, ctyri))

    def test_opakovana_dpn_prekraci_hranici_bez_mezer(self) -> None:
        dny = self._dny(
            date(2026, 1, 1),
            date(2026, 1, 1),
            date(2026, 1, 2),
            [self._dpn(date(2026, 1, 4), date(2026, 1, 5))],
        )
        self.assertEqual(dny, 4)
        self.assertFalse(is_dpn_kind_mismatch(KIND_UP_TO_3, 2))
        self.assertTrue(is_dpn_kind_mismatch(KIND_UP_TO_3, dny))

    def test_probihajici_dpn_k_rozhodnemu_dni(self) -> None:
        dny = self._dny(date(2026, 6, 12), date(2026, 6, 12), None, [])
        self.assertEqual(dny, 4)
        self.assertTrue(is_dpn_kind_mismatch(KIND_UP_TO_3, dny))
        tri = self._dny(date(2026, 6, 13), date(2026, 6, 13), None, [])
        self.assertEqual(tri, 3)
        self.assertFalse(is_dpn_kind_mismatch(KIND_UP_TO_3, tri))

    def test_starsi_uraz_pocita_i_opakovanou_dpn_z_roku_2026(self) -> None:
        dny = self._dny(
            date(2025, 12, 1),
            date(2025, 12, 1),
            date(2025, 12, 3),
            [self._dpn(date(2026, 1, 5), date(2026, 1, 6))],
        )
        self.assertEqual(dny, 5)
        self.assertTrue(is_dpn_kind_mismatch(KIND_UP_TO_3, dny))
        self.assertFalse(is_dpn_kind_mismatch(KIND_OVER_3, dny))

    def test_hospitalizace_presne_5_a_6_dnu(self) -> None:
        pet = self._hospitalizace(
            [self._obdobi(date(2026, 1, 1), date(2026, 1, 5))]
        )
        sest = self._hospitalizace(
            [self._obdobi(date(2026, 1, 1), date(2026, 1, 6))]
        )
        self.assertIsNone(self._upozorneni(pet, ma_obdobi=True))
        self.assertEqual(
            self._upozorneni(sest, ma_obdobi=True),
            "Souvislá hospitalizace trvala 6 kalendářních dnů. "
            "Prověřte druh pracovního úrazu podle § 2 písm. b) "
            "nařízení vlády č. 322/2025 Sb.",
        )

    def test_oddelene_hospitalizace_se_nesoucetnou(self) -> None:
        nejdelsi = self._hospitalizace(
            [
                self._obdobi(date(2026, 1, 1), date(2026, 1, 4)),
                self._obdobi(date(2026, 1, 10), date(2026, 1, 13)),
            ]
        )
        self.assertEqual(nejdelsi, 4)
        self.assertIsNone(self._upozorneni(nejdelsi, ma_obdobi=True))

    def test_navazujici_hospitalizace_jsou_jedno_obdobi(self) -> None:
        nejdelsi = self._hospitalizace(
            [
                self._obdobi(date(2026, 1, 1), date(2026, 1, 3)),
                self._obdobi(date(2026, 1, 4), date(2026, 1, 6)),
            ]
        )
        self.assertEqual(nejdelsi, 6)
        self.assertIn("trvala 6 kalendářních dnů", self._upozorneni(nejdelsi, ma_obdobi=True))

    def test_probihajici_hospitalizace(self) -> None:
        nejdelsi = self._hospitalizace(
            [self._obdobi(date(2026, 6, 10), None)]
        )
        self.assertEqual(nejdelsi, 6)
        self.assertIn("trvala 6 kalendářních dnů", self._upozorneni(nejdelsi, ma_obdobi=True))

    def test_zavazny_a_smrtelny_druh_se_nesnizuje(self) -> None:
        self.assertIsNone(
            self._upozorneni(10, ma_obdobi=True, druh=KIND_SERIOUS)
        )
        self.assertIsNone(
            self._upozorneni(10, ma_obdobi=True, druh=KIND_FATAL)
        )
        self.assertFalse(is_dpn_kind_mismatch(KIND_SERIOUS, 1))
        self.assertFalse(is_dpn_kind_mismatch(KIND_FATAL, 1))

    def test_neuplne_udaje_hospitalizace_nemaji_nulovou_delku(self) -> None:
        self.assertIsNone(self._upozorneni(0, ma_obdobi=False))
        self.assertIsNone(self._upozorneni(None, ma_obdobi=False))
        self.assertIsNone(self._upozorneni(None, ma_obdobi=True))

    def test_starsi_uraz_odkazuje_na_narizeni_201_2010(self) -> None:
        self.assertEqual(
            upozorneni_hospitalizace_druh(
                KIND_OVER_3,
                accident_date=date(2025, 12, 31),
                ma_obdobi=True,
                nejdelsi_souvisla_delka=10,
            ),
            "Souvislá hospitalizace trvala 10 kalendářních dnů. "
            "Prověřte druh pracovního úrazu a ohlašovací povinnosti "
            "podle nařízení vlády č. 201/2010 Sb.",
        )
        self.assertIsNone(
            upozorneni_hospitalizace_druh(
                KIND_OVER_3,
                accident_date=date(2025, 6, 1),
                ma_obdobi=True,
                nejdelsi_souvisla_delka=5,
            )
        )
        self.assertIsNone(
            upozorneni_hospitalizace_druh(
                KIND_SERIOUS,
                accident_date=date(2025, 6, 1),
                ma_obdobi=True,
                nejdelsi_souvisla_delka=10,
            )
        )

    def test_bez_dalsich_obdobi_odpovida_delka_prvotni_dpn(self) -> None:
        dny = self._dny(date(2025, 2, 1), date(2025, 2, 1), date(2025, 2, 10), [])
        self.assertEqual(dny, 10)
        self.assertFalse(is_dpn_kind_mismatch(KIND_OVER_3, dny))
        self.assertIsNone(
            dny_dpn_pro_kontrolu_druhu(celkova_delka=10, ma_obdobi_dpn=False)
        )

    def _dny(self, uraz, dpn_od, dpn_do, opakovane) -> int | None:
        prehled = accident_episode_service.prehled_navrhu_dpn(
            accident_id=None,
            accident_date=uraz,
            dpn_od=dpn_od,
            dpn_do=dpn_do,
            opakovane=opakovane,
            rozhodny_den=ROZHODNY,
        )
        return dny_dpn_pro_kontrolu_druhu(
            celkova_delka=prehled.celkova_delka_k_rozhodnemu_dni,
            ma_obdobi_dpn=True,
        )

    def _hospitalizace(self, obdobi: list[dict]) -> int | None:
        prehled = accident_episode_service.prehled_navrhu_hospitalizace(
            accident_id=None,
            stav_hospitalizace="Ano",
            hospitalizace=obdobi,
            rozhodny_den=ROZHODNY,
        )
        return prehled.nejdelsi_souvisla_delka_k_rozhodnemu_dni

    def _upozorneni(self, nejdelsi, *, ma_obdobi: bool, druh: str = KIND_OVER_3):
        return upozorneni_hospitalizace_druh(
            druh,
            accident_date=date(2026, 1, 1),
            ma_obdobi=ma_obdobi,
            nejdelsi_souvisla_delka=nejdelsi,
        )

    def _dpn(self, zahajeni: date, ukonceni: date | None) -> dict:
        return {
            "period_id": None,
            "zahajeni": zahajeni,
            "ukonceni": ukonceni,
            "odstranit": False,
            "potvrdit_odstraneni_evidence": False,
        }

    def _obdobi(self, zahajeni: date, ukonceni: date | None) -> dict:
        return {
            "period_id": None,
            "zahajeni": zahajeni,
            "ukonceni": ukonceni,
            "odstranit": False,
        }
