"""Průběžné statistiky aktuálního roku a formát zobrazení.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Výpočetní přesnost jádra nemění.
"""

from __future__ import annotations

import importlib
import shutil
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_ZIVA


class StatistikyPrubezne122Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-prubezne-122-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.session = session_module
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.kniha_urazu.sluzby.accident_service as accident_module
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.prehled as prehled
        import moduly.statistiky.sluzby.spolecne_vyhodnoceni as spolecne
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(spolecne)
        importlib.reload(prehled)
        self.accident_service = accident_module.accident_service
        self.zazemi = zazemi
        self.prehled = prehled
        self.spolecne = spolecne
        self.dnes = date(2026, 12, 19)
        self.obdobi = SledovaneObdobi(date(2026, 1, 1), self.dnes)

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": "12345",
            "accident_date": date(2026, 6, 15),
            "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
            "dpn_od": date(2026, 6, 16),
            "dpn_do": date(2026, 6, 20),
            "workplace_name": "Hala A",
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=self.dnes,
        ):
            return self.accident_service.create_accident(**data)

    def _ulozit_mesice(self, mesice, zamestnanci="3", hodiny=1600) -> None:
        for mesic in mesice:
            self.zazemi.ulozit_mesicni_vstup(
                2026,
                mesic,
                prumerny_pocet_zamestnancu=Decimal(zamestnanci),
                odpracovane_hodiny=hodiny,
            )

    def _souhrn(self, *, rozhodny_den=None, obdobi=None):
        return self.prehled.sestavit_souhrnny_prehled(
            obdobi or self.obdobi,
            rozhodny_den=rozhodny_den or self.dnes,
            rezim=REZIM_ZIVA,
            profil=STANDARDNI_STATISTIKA,
        )

    def test_format_relativnich_hodnot_a_celych_poctu(self) -> None:
        self._create()
        self._ulozit_mesice(range(1, 13))
        prehled = self._souhrn()
        jadro = prehled.vyhodnoceni.podle_profilu.zakladni.cetnost_vsech.hodnota
        self.assertEqual(jadro, Decimal(100) / Decimal(3))
        self.assertNotEqual(jadro, jadro.quantize(Decimal("0.01")))
        self.assertEqual(prehled.dalsi[0].hodnota, "33,33")
        self.assertEqual(prehled.dalsi[5].hodnota, "5")
        self.assertEqual(prehled.dalsi[6].hodnota, "5,00")
        self.assertEqual(prehled.karty[0].hodnota, "1")
        self.assertRegex(prehled.dalsi[3].hodnota, r"^\d+,\d{2}$")
        self.assertRegex(prehled.dalsi[4].hodnota, r"^\d+,\d{2}$")

    def test_aktualni_rok_vyhodnoti_cetnost_z_dostupnych_mesicu(self) -> None:
        self._create()
        self._ulozit_mesice(range(1, 12))
        jadro = self.spolecne.spocitat_spolecne_vyhodnoceni(
            self.obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_ZIVA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertFalse(jadro.podle_profilu.zakladni.cetnost_vsech.dostupny)
        prehled = self._souhrn()
        cetnost = prehled.dalsi[0]
        self.assertEqual(cetnost.hodnota, "33,33")
        self.assertEqual(cetnost.stav, self.prehled.STAV_PRUBEZNY_ZOBRAZENI)
        self.assertIn("Průběžný odhad", cetnost.duvod)
        self.assertIn("3,00", cetnost.duvod)
        self.assertIn("01/2026–11/2026", cetnost.duvod)
        self.assertNotEqual(cetnost.hodnota, "0")
        self.assertNotEqual(cetnost.hodnota, "Nedostupné")

    def test_ltifr_pouzije_posledni_uplne_pokryte_mesice(self) -> None:
        self._create()
        self._create(
            osobni_cislo="99999",
            accident_date=date(2026, 12, 10),
            dpn_od=date(2026, 12, 11),
            dpn_do=date(2026, 12, 15),
        )
        self._ulozit_mesice(range(1, 13))
        jadro = self.spolecne.spocitat_spolecne_vyhodnoceni(
            self.obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_ZIVA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertFalse(jadro.podle_profilu.ltifr.dostupny)
        prehled = self._souhrn()
        ltifr = prehled.dalsi[3]
        ltisr = prehled.dalsi[4]
        self.assertNotEqual(ltifr.hodnota, "Nedostupné")
        self.assertIn("01.01.2026–30.11.2026", ltifr.duvod)
        self.assertIn("17600 odpracovaných hodin", ltifr.duvod)
        self.assertIn("01.01.2026–30.11.2026", ltisr.duvod)
        zkracene = self.spolecne.spocitat_spolecne_vyhodnoceni(
            SledovaneObdobi(date(2026, 1, 1), date(2026, 11, 30)),
            rozhodny_den=self.dnes,
            rezim=REZIM_ZIVA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(zkracene.podle_profilu.ltifr.jmenovatel, 17600)
        self.assertEqual(zkracene.podle_profilu.ltifr.citatel, 1)
        self.assertEqual(
            ltifr.hodnota,
            self.prehled._relativni(zkracene.podle_profilu.ltifr.hodnota),
        )
        self.assertEqual(prehled.karty[0].hodnota, "2")

    def test_chybejici_historicke_vstupy_zustanou_signalizovane(self) -> None:
        self._create()
        self._ulozit_mesice([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12])
        prehled = self._souhrn()
        cetnost = prehled.dalsi[0]
        self.assertEqual(cetnost.hodnota, "Nedostupné")
        self.assertIn("11/2026", cetnost.duvod)
        self.assertTrue(any("11/2026" in duvod for duvod in prehled.duvody_vstupu))
        self.zazemi.ulozit_mesicni_vstup(
            2026,
            11,
            prumerny_pocet_zamestnancu=Decimal("3"),
            odpracovane_hodiny=None,
        )
        prehled = self._souhrn()
        self.assertEqual(prehled.dalsi[0].hodnota, "33,33")
        ltifr = prehled.dalsi[3]
        self.assertIn("11/2026", ltifr.duvod)
        self.assertIn("01.01.2026–31.10.2026", ltifr.duvod)
        self.assertEqual(ltifr.stav, self.prehled.STAV_NEUPLNY_ZOBRAZENI)
        ulozene = {vstup.mesic: vstup for vstup in self.zazemi.nacti_mesicni_vstupy(2026)}
        self.assertIsNone(ulozene[11].odpracovane_hodiny)

    def test_rozhodny_den_omezi_citatel_zkraceneho_obdobi(self) -> None:
        self._create()
        self._ulozit_mesice(range(1, 12))
        prehled = self._souhrn(rozhodny_den=date(2026, 6, 1))
        self.assertEqual(prehled.karty[0].hodnota, "0")
        self.assertEqual(prehled.dalsi[0].hodnota, "0,00")
        self.assertIn("01.01.2026–31.05.2026", prehled.dalsi[3].duvod)
        zkracene = self.spolecne.spocitat_spolecne_vyhodnoceni(
            SledovaneObdobi(date(2026, 1, 1), date(2026, 5, 31)),
            rozhodny_den=date(2026, 6, 1),
            rezim=REZIM_ZIVA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(zkracene.podle_profilu.ltifr.citatel, 0)
        self.assertEqual(zkracene.podle_profilu.ltifr.jmenovatel, 8000)
