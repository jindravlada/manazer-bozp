"""Přepočet statistik mimo hlavní vlákno, průběh a ochrana výsledků.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, QTimer
from PySide6.QtWidgets import QApplication

from core.widgets.long_operation_dialog import DEFAULT_DELAY_MS
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.sluzby.vypocet_zalozky import (
    FAZE_NACITANI,
    spocitat_zalozku_ve_vlakne,
)
from moduly.statistiky.ui.statistiky_page import ZALOZKY, _NAZEV_PREPOCTU


class StatistikyVlaknoVypoctuTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-vlakno-"))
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
        import moduly.statistiky.sluzby.prehled as prehled
        import moduly.statistiky.sluzby.snimek_evidence as snimek
        import moduly.statistiky.sluzby.spolecne_vyhodnoceni as sluzba
        import moduly.statistiky.sluzby.vypocet_zalozky as vypocet
        import moduly.statistiky.ui.casove_analyzy as casove_ui
        import moduly.statistiky.ui.souhrnny_prehled as souhrn_ui
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(snimek)
        importlib.reload(sluzba)
        importlib.reload(prehled)
        importlib.reload(casove)
        importlib.reload(vypocet)
        importlib.reload(souhrn_ui)
        importlib.reload(casove_ui)
        importlib.reload(page_module)
        self.accident_module = accident_module
        self.accident_service = accident_module.accident_service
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

    def test_dialog_ma_nazev_a_prodlevu(self) -> None:
        self._create()
        page = self._page()
        dialog = page._zajistit_dialog()
        self.assertEqual(dialog.windowTitle(), "Přepočet statistik")
        self.assertEqual(_NAZEV_PREPOCTU, "Přepočet statistik")
        self.assertEqual(dialog.delay_ms(), 300)
        self.assertEqual(DEFAULT_DELAY_MS, 300)
        page.deleteLater()

    def test_vypocet_bezi_ve_vlakne_s_vlastni_session(self) -> None:
        self._create()
        page = self._page()
        vysledky = []
        page._runner.succeeded.connect(vysledky.append)
        page.refresh()
        self.assertEqual(len(vysledky), 1)
        vysledek = vysledky[0]
        self.assertNotEqual(vysledek.worker_thread_ident, threading.get_ident())
        self.assertTrue(vysledek.session_otevrena)
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        self.assertEqual(page._posledni_stav, "succeeded")
        page.deleteLater()

    def test_worker_hlasi_fazi_nacitani(self) -> None:
        self._create()
        page = self._page()
        faze = []
        page._runner.phase_changed.connect(lambda text, *_args: faze.append(text))
        page.refresh()
        self.assertIn(FAZE_NACITANI, faze)
        self.assertTrue(any(text.startswith("Počítám ") for text in faze))
        page.deleteLater()

    def test_zruseni_neukaze_vysledek_jako_aktualni(self) -> None:
        self._create()
        page = self._page()
        page._parametry = dict(
            zacatek=date(2026, 1, 1),
            konec=self.dnes,
            rozhodny_den=self.dnes,
            rezim=page.zdroj.currentData(),
            profil=page._vybrany_profil(),
        )
        page._zneplatnit_vysledky()
        puvodni = spocitat_zalozku_ve_vlakne

        def pomaly(kontext, pozadavek):
            time.sleep(0.25)
            kontext.check_cancel()
            return puvodni(kontext, pozadavek)

        with patch(
            "moduly.statistiky.ui.statistiky_page.spocitat_zalozku_ve_vlakne",
            side_effect=pomaly,
        ):
            page._spustit_vypocet("Souhrnný přehled")
            QTimer.singleShot(50, page._runner.request_cancel)
            page._cekat_na_dokonceni()
        self.assertEqual(page._posledni_stav, "cancelled")
        self.assertEqual(page._karty[0].hodnota.text(), "—")
        self.assertNotIn("Souhrnný přehled", page._aktualni_zalozky)
        page.deleteLater()

    def test_zmena_filtru_zahodi_bezici_vypocet(self) -> None:
        self._create()
        page = self._page()
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 1, 31))
        page.refresh()
        self.assertEqual(page._karty[0].hodnota.text(), "0")
        self.assertEqual(page.casove.tabulka.rowCount(), 0)
        page.deleteLater()

    def test_opusteni_modulu_zrusi_vypocet(self) -> None:
        self._create()
        page = self._page()
        page.show()
        page._parametry = dict(
            zacatek=date(2026, 1, 1),
            konec=self.dnes,
            rozhodny_den=self.dnes,
            rezim=page.zdroj.currentData(),
            profil=page._vybrany_profil(),
        )
        page._zneplatnit_vysledky()
        puvodni = spocitat_zalozku_ve_vlakne

        def pomaly(kontext, pozadavek):
            time.sleep(0.3)
            kontext.check_cancel()
            return puvodni(kontext, pozadavek)

        with patch(
            "moduly.statistiky.ui.statistiky_page.spocitat_zalozku_ve_vlakne",
            side_effect=pomaly,
        ):
            page._spustit_vypocet("Souhrnný přehled")
            self.assertTrue(page.confirm_leave())
            page._cekat_na_dokonceni()
        self.assertEqual(page._karty[0].hodnota.text(), "—")
        self.assertNotIn("Souhrnný přehled", page._aktualni_zalozky)
        page.hide()
        page.deleteLater()

    def test_zavreni_behem_vypoctu_docka_ukonceni_workeru(self) -> None:
        self._create()
        page = self._page()
        page.show()
        page._parametry = dict(
            zacatek=date(2026, 1, 1),
            konec=self.dnes,
            rozhodny_den=self.dnes,
            rezim=page.zdroj.currentData(),
            profil=page._vybrany_profil(),
        )
        page._zneplatnit_vysledky()
        puvodni = spocitat_zalozku_ve_vlakne

        def pomaly(kontext, pozadavek):
            time.sleep(0.3)
            kontext.check_cancel()
            return puvodni(kontext, pozadavek)

        with patch(
            "moduly.statistiky.ui.statistiky_page.spocitat_zalozku_ve_vlakne",
            side_effect=pomaly,
        ):
            page._spustit_vypocet("Souhrnný přehled")
            self.assertTrue(page._runner.is_running())
            page.close()
        self.assertFalse(page._runner.is_running())
        self.assertIsNone(page._runner._thread)
        page.deleteLater()
        self._app.processEvents()

    def test_zavreni_hlavniho_okna_behem_vypoctu_docka_workeru(self) -> None:
        from core.windows.main_window import MainWindow

        self._create()
        window = MainWindow()
        window.show()
        self._app.processEvents()
        page = window._page_widgets["statistiky"]
        puvodni = spocitat_zalozku_ve_vlakne

        def pomaly(kontext, pozadavek):
            time.sleep(0.3)
            kontext.check_cancel()
            return puvodni(kontext, pozadavek)

        with patch(
            "moduly.statistiky.ui.statistiky_page.spocitat_zalozku_ve_vlakne",
            side_effect=pomaly,
        ):
            page._parametry = dict(
                zacatek=date(2026, 1, 1),
                konec=self.dnes,
                rozhodny_den=self.dnes,
                rezim=page.zdroj.currentData(),
                profil=page._vybrany_profil(),
            )
            page._zneplatnit_vysledky()
            page._spustit_vypocet("Souhrnný přehled")
            self.assertTrue(page._runner.is_running())
            window.close()
        self.assertFalse(page._runner.is_running())
        self.assertIsNone(page._runner._thread)
        window.deleteLater()
        self._app.processEvents()

    def test_zastaraly_vysledek_se_nezobrazi(self) -> None:
        self._create()
        page = self._page()
        vysledky = []
        page._runner.succeeded.connect(vysledky.append)
        page.refresh()
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        stary = vysledky[0]
        page._generace += 1
        page._karty[0].hodnota.setText("—")
        page._po_vypoctu(stary)
        self.assertEqual(page._karty[0].hodnota.text(), "—")
        self.assertEqual(page._posledni_stav, "stale")
        page.deleteLater()

    def test_gui_zustane_obsluhovane_behem_vypoctu(self) -> None:
        self._create()
        page = self._page()
        tiky = {"pocet": 0}

        def _tik() -> None:
            tiky["pocet"] += 1

        timer = QTimer()
        timer.setInterval(20)
        timer.timeout.connect(_tik)
        puvodni = spocitat_zalozku_ve_vlakne

        def pomaly(kontext, pozadavek):
            time.sleep(0.35)
            return puvodni(kontext, pozadavek)

        timer.start()
        with patch(
            "moduly.statistiky.ui.statistiky_page.spocitat_zalozku_ve_vlakne",
            side_effect=pomaly,
        ):
            page.refresh()
        timer.stop()
        self.assertGreater(tiky["pocet"], 0)
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        page.deleteLater()

    def test_odlozena_zalozka_a_combo_zustanou_funkcni(self) -> None:
        self._create()
        page = self._page()
        self.assertEqual(page.casove.tabulka.rowCount(), 0)
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        self.assertGreater(page.casove.tabulka.rowCount(), 0)
        page.casove.cleneni.setCurrentIndex(page.casove.cleneni.findData("rocni"))
        self.assertGreater(page.casove.tabulka.rowCount(), 0)
        self.assertEqual(page.casove.cleneni.currentData(), "rocni")
        page.deleteLater()

    def test_konstrukce_stranky_nespusti_vypocet(self) -> None:
        self._create()
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        self.assertIsNone(page._parametry)
        self.assertFalse(page._runner.is_running())
        self.assertEqual(page._karty[0].hodnota.text(), "—")
        self.assertGreater(page.profil.count(), 0)
        page.refresh()
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        self.assertEqual(page._posledni_stav, "succeeded")
        page.deleteLater()

    def test_konstrukce_hlavniho_okna_nespusti_statistiky(self) -> None:
        from core.windows.main_window import MainWindow

        self._create()
        window = MainWindow()
        page = window._page_widgets["statistiky"]
        dashboard = window._page_widgets["dashboard"]
        self.assertIsNone(page._parametry)
        self.assertFalse(page._runner.is_running())
        self.assertEqual(page._karty[0].hodnota.text(), "—")
        self.assertTrue(dashboard.days_without_accident.content.text())
        self.assertIn("Aktivní opatření", dashboard.stats.content.text())
        window.close()
        window.deleteLater()
        self._app.processEvents()

    def test_otevreni_statistik_spusti_jeden_prepocet(self) -> None:
        from core.windows.main_window import MainWindow

        self._create()
        window = MainWindow()
        page = window._page_widgets["statistiky"]
        with patch.object(page, "refresh", wraps=page.refresh) as refresh:
            window._show("statistiky")
            self.assertEqual(refresh.call_count, 1)
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        window._show("dashboard")
        with patch.object(page, "refresh", wraps=page.refresh) as refresh:
            window._open_statistiky()
            self.assertEqual(refresh.call_count, 1)
        self.assertEqual(page._karty[0].hodnota.text(), "1")
        window.close()
        window.deleteLater()
        self._app.processEvents()

    def test_opakovane_otevreni_opusteni_a_zmena_filtru(self) -> None:
        from core.windows.main_window import MainWindow

        self._create()
        window = MainWindow()
        page = window._page_widgets["statistiky"]
        for _ in range(3):
            window._show("statistiky")
            self.assertEqual(page._karty[0].hodnota.text(), "1")
            self.assertFalse(page._runner.is_running())
            window._show("dashboard")
            self.assertFalse(page._runner.is_running())
        window._show("statistiky")
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 1, 31))
        page.refresh()
        self.assertEqual(page._karty[0].hodnota.text(), "0")
        window._show("dashboard")
        window._show("statistiky")
        self.assertEqual(page._karty[0].hodnota.text(), "0")
        window.close()
        window.deleteLater()
        self._app.processEvents()
