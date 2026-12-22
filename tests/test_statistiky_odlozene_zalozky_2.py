"""Odložený výpočet záložek Statistik a platnost snímku.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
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

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication
from sqlalchemy import event

from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.export_model import PREHLED_SOUHRN, VyberPrehleduExportu
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.export_statistik import vychozi_volby
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_SPOLECNA
from moduly.statistiky.ui.statistiky_page import ZALOZKY


class OdlozeneZalozkyTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-odlozene-"))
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
        import moduly.statistiky.sluzby.casove_analyzy as casove
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.sluzby.prehled as prehled
        import moduly.statistiky.sluzby.snimek_evidence as snimek
        import moduly.statistiky.sluzby.spolecne_vyhodnoceni as sluzba
        import moduly.statistiky.ui.analyzy_urazovosti as analyzy_ui
        import moduly.statistiky.ui.casove_analyzy as casove_ui
        import moduly.statistiky.ui.kvalita_dat as kvalita_ui
        import moduly.statistiky.ui.nemoci_souvisejici as nemoci_ui
        import moduly.statistiky.ui.souhrnny_prehled as souhrn_ui
        import moduly.statistiky.ui.struktura_zamestnancu as struktura_ui
        import moduly.statistiky.ui.vysetrovani_opatreni as vysetrovani_ui
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(snimek)
        importlib.reload(sluzba)
        importlib.reload(prehled)
        importlib.reload(casove)
        importlib.reload(export)
        importlib.reload(souhrn_ui)
        importlib.reload(casove_ui)
        importlib.reload(analyzy_ui)
        importlib.reload(vysetrovani_ui)
        importlib.reload(nemoci_ui)
        importlib.reload(struktura_ui)
        importlib.reload(kvalita_ui)
        importlib.reload(page_module)
        self.accident_module = accident_module
        self.accident_service = accident_module.accident_service
        self.casove = casove
        self.export = export
        self.snimek = snimek
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)
        self.sql = 0

        def _pocitat(conn, cursor, statement, parameters, context, executemany):
            self.sql += 1

        self._sql_listener = _pocitat
        event.listen(session_module.engine, "before_cursor_execute", self._sql_listener)

    def tearDown(self) -> None:
        self.snimek.drzet_snimek_evidence(None)
        event.remove(self.session.engine, "before_cursor_execute", self._sql_listener)
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": "12345",
            "telefon_email": "777111222 jan@example.test",
            "adresa_pobytu": "Ulice 1",
            "zdravotni_pojistovna": "Pojišťovna",
            "svedci": "Svědek",
            "accident_date": date(2026, 6, 15),
            "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
            "dpn_od": date(2026, 6, 16),
            "dpn_do": date(2026, 6, 20),
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=self.dnes,
        ):
            return self.accident_service.create_accident(**data)

    def _page(self):
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        return page

    def test_otevreni_spocita_jen_aktivni_zalozku(self) -> None:
        self._create()
        with patch(
            "moduly.statistiky.sluzby.casove_analyzy.sestavit_casovou_analyzu",
            wraps=self.casove.sestavit_casovou_analyzu,
        ) as casova_sestava, patch(
            "moduly.statistiky.sluzby.kvalita_dat.sestavit_prehled_kvality_dat",
        ) as kvalita_sestava:
            page = self._page()
            self.assertEqual(page._karty[0].hodnota.text(), "1")
            self.assertEqual(casova_sestava.call_count, 0)
            self.assertEqual(kvalita_sestava.call_count, 0)
            self.assertIsNone(page.casove._zacatek)
            self.assertEqual(page.casove.tabulka.rowCount(), 0)
            page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
            self.assertEqual(casova_sestava.call_count, 1)
            self.assertGreater(page.casove.tabulka.rowCount(), 0)
            self.assertEqual(page.casove.graf._nadpis, "Pracovní úrazy celkem")
            page.deleteLater()

    def test_prepocet_necha_ostatni_zalozky_prazdne_do_otevreni(self) -> None:
        self._create()
        page = self._page()
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        cleneni = page.casove.cleneni.currentData()
        ukazatel = page.casove.ukazatel.currentData()
        page.casove.cleneni.setCurrentIndex(page.casove.cleneni.findData("rocni"))
        page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 6, 30))
        page.refresh()
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        self.assertIsNone(page.casove._zacatek)
        self.assertEqual(page.casove.tabulka.rowCount(), 0)
        self.assertEqual(page.casove.cleneni.currentData(), "rocni")
        self.assertEqual(page.casove.ukazatel.currentData(), ukazatel)
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        self.assertEqual(page.casove._zacatek, date(2026, 1, 1))
        self.assertEqual(page.casove._konec, date(2026, 6, 30))
        self.assertEqual(page.casove.cleneni.currentData(), "rocni")
        self.assertGreater(page.casove.tabulka.rowCount(), 0)
        self.assertNotEqual(cleneni, "rocni")
        page.deleteLater()

    def test_zalozka_sdili_snimek_a_po_zmene_dat_neukaze_stare_vysledky(self) -> None:
        self._create()
        page = self._page()
        prvni = page._karty[0].hodnota.text()
        snimek = page._snimek
        self.assertIsNotNone(snimek)
        self.assertIsNone(self.snimek.drzeny_snimek_evidence())
        self.sql = 0
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        self.assertIs(page._snimek, snimek)
        self.assertIsNone(self.snimek.drzeny_snimek_evidence())
        self.assertLessEqual(self.sql, 5)
        self.assertGreater(page.casove.tabulka.rowCount(), 0)
        page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
        self._create(osobni_cislo="999", accident_date=date(2026, 7, 1))
        page.refresh()
        self.assertEqual(page._karty[0].hodnota.text(), str(int(prvni) + 1))
        self.assertIsNone(page.casove._zacatek)
        self.assertEqual(page.casove.tabulka.rowCount(), 0)
        self.assertIsNot(page._snimek, snimek)
        self.assertIsNone(self.snimek.drzeny_snimek_evidence())
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        self.assertGreater(page.casove.tabulka.rowCount(), 0)
        soucet = 0
        for radek in range(page.casove.tabulka.rowCount()):
            hodnota = page.casove.tabulka.item(radek, 2).text()
            if hodnota.isdigit():
                soucet += int(hodnota)
        self.assertEqual(soucet, 2)
        page.deleteLater()

    def test_export_spocita_jen_pozadovane_sestavy(self) -> None:
        self._create()
        page = self._page()
        with patch(
            "moduly.statistiky.sluzby.casove_analyzy.sestavit_casovou_analyzu",
            wraps=self.casove.sestavit_casovou_analyzu,
        ) as casove_zalozka, patch.object(
            self.page_module.ExportStatistikDialog,
            "exec",
            return_value=0,
        ), patch(
            "moduly.statistiky.sluzby.export_statistik.sestavit_casovou_analyzu",
            wraps=self.casove.sestavit_casovou_analyzu,
        ) as casova_sestava:
            page.otevrit_export()
            self.assertEqual(casove_zalozka.call_count, 0)
            snimek = self.export.sestavit_snimek_exportu(
                zacatek=date(2026, 1, 1),
                konec=self.dnes,
                rozhodny_den=self.dnes,
                rezim=REZIM_SPOLECNA,
                profil=STANDARDNI_STATISTIKA,
                den_struktury=self.dnes,
                vyber=(
                    VyberPrehleduExportu(
                        PREHLED_SOUHRN,
                        "aktualni",
                        vychozi_volby(PREHLED_SOUHRN),
                    ),
                ),
            )
            self.assertEqual(len(snimek.prehledy), 1)
            self.assertEqual(snimek.prehledy[0].klic, PREHLED_SOUHRN)
            self.assertEqual(casova_sestava.call_count, 0)
        page.deleteLater()

    def test_zmena_filtru_zneplatni_drive_spocitanou_zalozku(self) -> None:
        self._create()
        page = self._page()
        page.tabs.setCurrentIndex(ZALOZKY.index("Kvalita dat"))
        self.assertEqual(page.kvalita.karty[0].hodnota.text(), "1")
        page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 1, 31))
        page.refresh()
        self.assertEqual(page.kvalita.karty[0].hodnota.text(), "—")
        page.tabs.setCurrentIndex(ZALOZKY.index("Kvalita dat"))
        self.assertEqual(page.kvalita.karty[0].hodnota.text(), "0")
        page.deleteLater()
