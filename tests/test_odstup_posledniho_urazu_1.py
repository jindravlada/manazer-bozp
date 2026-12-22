"""Společný odstup od posledního úrazu pro plochu i Statistiky.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.dashboard.widget_days_without_accident import DaysWithoutAccidentWidget
from moduly.statistiky.jadro.dny_dpn import (
    DUVOD_NEUPLNE_HISTORICKE_UDAJE,
    DUVOD_NEUPLNE_HISTORICKE_UDAJE_S_DPN,
    DUVOD_ZADNY_URAZ,
    DUVOD_ZADNY_URAZ_S_DPN,
    STAV_NEUPLNY,
    STAV_UPLNY,
)
from moduly.statistiky.jadro.export_model import (
    PREHLED_SOUHRN,
    VyberPrehleduExportu,
    bunka_hodnoty_ukazatele,
)
from moduly.statistiky.jadro.druhy import (
    DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
    DRUH_S_DPN_DELSI_NEZ_3,
)
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.odstup_urazu import spocitat_odstup_pro_evidenci
from moduly.statistiky.sluzby.prehled import sestavit_souhrnny_prehled
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
)


class OdstupPoslednihoUrazuTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="odstup-urazu-"))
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
        import moduly.statistiky.sluzby.export_statistik as export_module
        import moduly.statistiky.sluzby.odstup_urazu as odstup_module
        import moduly.statistiky.sluzby.prehled as prehled
        import moduly.statistiky.sluzby.spolecne_vyhodnoceni as spolecne
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(spolecne)
        importlib.reload(odstup_module)
        importlib.reload(prehled)
        importlib.reload(export_module)
        importlib.reload(page_module)
        self.accident_service = accident_module.accident_service
        self.historicka = historicka
        self.odstup = odstup_module
        self.prehled = prehled
        self.export = export_module
        self.zazemi = zazemi
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)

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

    def test_bez_urazu_ukaze_informaci_nikoli_nulu(self) -> None:
        odstup = spocitat_odstup_pro_evidenci(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
        )
        self.assertIsNone(odstup.od_posledniho_urazu.hodnota)
        self.assertEqual(odstup.od_posledniho_urazu.duvod, DUVOD_ZADNY_URAZ)
        self.assertIsNone(odstup.od_posledniho_urazu_s_dpn.hodnota)
        self.assertEqual(odstup.od_posledniho_urazu_s_dpn.duvod, DUVOD_ZADNY_URAZ_S_DPN)
        prehled = sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(prehled.dalsi[7].hodnota, DUVOD_ZADNY_URAZ)
        self.assertEqual(prehled.dalsi[8].hodnota, DUVOD_ZADNY_URAZ_S_DPN)
        self.assertNotEqual(prehled.dalsi[7].hodnota, "0")
        with patch(
            "core.dashboard.widget_days_without_accident.date",
        ) as datum:
            datum.today.return_value = self.dnes
            widget = DaysWithoutAccidentWidget(compact=True)
        self.assertIn(DUVOD_ZADNY_URAZ, widget.content.text())
        self.assertNotIn(">0<", widget.content.text())
        widget.deleteLater()

    def test_plocha_a_statistiky_daji_stejny_vysledek(self) -> None:
        self._create()
        self._create(
            osobni_cislo="22222",
            accident_date=date(2026, 8, 1),
            druh_urazu=DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
            dpn_od=None,
            dpn_do=None,
        )
        spolecny = self.odstup.spocitat_odstup_pro_evidenci(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
        )
        self.assertEqual(spolecny.od_posledniho_urazu.hodnota, 140)
        self.assertEqual(spolecny.od_posledniho_urazu.stav, STAV_UPLNY)
        self.assertEqual(spolecny.od_posledniho_urazu_s_dpn.hodnota, 187)
        self.assertEqual(spolecny.datum_posledniho_urazu, date(2026, 8, 1))
        self.assertEqual(spolecny.datum_posledniho_urazu_s_dpn, date(2026, 6, 15))
        prehled = self.prehled.sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 12, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(prehled.dalsi[7].hodnota, "140")
        self.assertEqual(prehled.dalsi[8].hodnota, "187")
        with patch(
            "core.dashboard.widget_days_without_accident.date",
        ) as datum:
            datum.today.return_value = self.dnes
            widget = DaysWithoutAccidentWidget(compact=True)
        self.assertIn("140", widget.content.text())
        self.assertNotIn("nejvýše", widget.content.text())
        self.assertNotIn("nejméně", widget.content.text())
        self.assertIn("01.08.2026", widget.content.text())
        widget.deleteLater()
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(page.od.date().addMonths(6))
        page.refresh()
        self.assertEqual(page._dalsi[7].hodnota.text(), "140")
        self.assertEqual(page._dalsi[8].hodnota.text(), "187")
        page.deleteLater()

    def test_zdroj_evidence_a_neuplna_historie(self) -> None:
        self._create(
            accident_date=date(2026, 3, 1),
            dpn_od=date(2026, 3, 2),
            dpn_do=date(2026, 3, 6),
        )
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 7, 1))
        davka = self.historicka.zalozit_davku("květen 2026 bez data")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2026,
            mesic_vzniku=5,
        )
        spolecny = self.odstup.spocitat_odstup_pro_evidenci(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
        )
        self.assertEqual(spolecny.od_posledniho_urazu.hodnota, 293)
        self.assertEqual(spolecny.od_posledniho_urazu.stav, STAV_NEUPLNY)
        self.assertEqual(
            spolecny.od_posledniho_urazu.duvod,
            DUVOD_NEUPLNE_HISTORICKE_UDAJE,
        )
        zivy = self.odstup.spocitat_odstup_pro_evidenci(
            rozhodny_den=self.dnes,
            rezim=REZIM_ZIVA,
        )
        self.assertIsNone(zivy.od_posledniho_urazu.hodnota)
        self.assertEqual(zivy.od_posledniho_urazu.duvod, DUVOD_ZADNY_URAZ)
        historicky = self.odstup.spocitat_odstup_pro_evidenci(
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
        )
        self.assertEqual(historicky.od_posledniho_urazu.hodnota, 293)
        self.assertEqual(historicky.od_posledniho_urazu.stav, STAV_NEUPLNY)
        prehled = self.prehled.sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(spolecny.od_posledniho_urazu_s_dpn.hodnota, 293)
        self.assertEqual(spolecny.od_posledniho_urazu_s_dpn.stav, STAV_NEUPLNY)
        self.assertEqual(
            spolecny.od_posledniho_urazu_s_dpn.duvod,
            DUVOD_NEUPLNE_HISTORICKE_UDAJE_S_DPN,
        )
        self.assertEqual(prehled.dalsi[7].hodnota, "nejvýše 293")
        self.assertEqual(prehled.dalsi[7].stav, "neuplny")
        self.assertIn("Neúplné historické údaje", prehled.dalsi[7].duvod)
        self.assertEqual(prehled.dalsi[8].hodnota, "nejvýše 293")
        self.assertEqual(prehled.dalsi[8].stav, "neuplny")
        self.assertIn("Neúplné historické údaje", prehled.dalsi[8].duvod)
        self.assertNotIn("nejméně", prehled.dalsi[7].hodnota)
        self.assertNotIn("nejméně", prehled.dalsi[8].hodnota)
        with patch(
            "core.dashboard.widget_days_without_accident.date",
        ) as datum:
            datum.today.return_value = self.dnes
            widget = DaysWithoutAccidentWidget(compact=True)
        self.assertIn("nejvýše 293", widget.content.text())
        self.assertNotIn("nejméně", widget.content.text())
        self.assertIn("Neúplné historické údaje", widget.content.text())
        widget.deleteLater()
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        self.assertEqual(page._dalsi[7].hodnota.text(), "nejvýše 293")
        self.assertEqual(page._dalsi[8].hodnota.text(), "nejvýše 293")
        page.deleteLater()
        snimek = self.export.sestavit_snimek_exportu(
            zacatek=date(2026, 1, 1),
            konec=self.dnes,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            den_struktury=self.dnes,
            vyber=(VyberPrehleduExportu(PREHLED_SOUHRN),),
        )
        souhrn = snimek.prehledy[0]
        odstup = next(karta for karta in souhrn.karty if karta.klic == "odstup")
        odstup_dpn = next(karta for karta in souhrn.karty if karta.klic == "odstup_dpn")
        self.assertTrue(odstup.hodnota.horni_hranice)
        self.assertTrue(odstup_dpn.hodnota.horni_hranice)
        self.assertFalse(odstup.hodnota.dolni_hranice)
        self.assertEqual(bunka_hodnoty_ukazatele(odstup.hodnota).text, "nejvýše 293")
        self.assertEqual(
            bunka_hodnoty_ukazatele(odstup_dpn.hodnota).text,
            "nejvýše 293",
        )
        self.assertEqual(odstup.hodnota.stav, "neuplny")
        self.assertIn("Neúplné historické údaje", odstup.hodnota.duvod or "")

    def test_starsi_neuplny_udaj_nemeni_uplny_odstup(self) -> None:
        self._create(
            accident_date=date(2026, 8, 1),
            druh_urazu=DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
            dpn_od=None,
            dpn_do=None,
        )
        self._create(
            osobni_cislo="22222",
            accident_date=date(2026, 6, 15),
            dpn_od=date(2026, 6, 16),
            dpn_do=date(2026, 6, 20),
        )
        davka = self.historicka.zalozit_davku("březen 2026 bez data")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2026,
            mesic_vzniku=3,
        )
        spolecny = self.odstup.spocitat_odstup_pro_evidenci(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
        )
        self.assertEqual(spolecny.od_posledniho_urazu.hodnota, 140)
        self.assertEqual(spolecny.od_posledniho_urazu.stav, STAV_UPLNY)
        self.assertEqual(spolecny.od_posledniho_urazu_s_dpn.hodnota, 187)
        self.assertEqual(spolecny.od_posledniho_urazu_s_dpn.stav, STAV_UPLNY)
        prehled = self.prehled.sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(prehled.dalsi[7].hodnota, "140")
        self.assertEqual(prehled.dalsi[8].hodnota, "187")
        self.assertEqual(prehled.dalsi[7].stav, "uplny")
        self.assertEqual(prehled.dalsi[8].stav, "uplny")
        with patch(
            "core.dashboard.widget_days_without_accident.date",
        ) as datum:
            datum.today.return_value = self.dnes
            widget = DaysWithoutAccidentWidget(compact=True)
        self.assertIn("140", widget.content.text())
        self.assertNotIn("nejvýše", widget.content.text())
        widget.deleteLater()
