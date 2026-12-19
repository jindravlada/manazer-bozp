"""Společný exportní dialog statistik.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

from core.version import APP_VERSION
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.export_model import (
    PREHLED_CASOVE,
    PREHLED_SOUHRN,
    PREHLED_VYSETROVANI,
    ROZSAH_VSECHNA,
)
from moduly.statistiky.sluzby.export_provedeni import (
    FORMAT_CSV,
    FORMAT_ODT,
    FORMAT_PNG,
    FORMAT_XLSX,
)
from moduly.statistiky.ui.export_dialog import PREHLEDY_S_GRAFY
from moduly.statistiky.ui.statistiky_page import ZALOZKY

JMENO = "Jan Novák"
OSOBNI_CISLO = "98765"
_QUESTION = "moduly.statistiky.ui.export_dialog.QMessageBox.question"


class StatistikyExportDialog136Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-export-dialog-136-"))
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
        import moduly.nastaveni.sluzby.settings_service as settings_module
        import moduly.statistiky.sluzby.export_provedeni as provedeni
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.ui.export_dialog as dialog_module
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(settings_module)
        importlib.reload(export)
        importlib.reload(provedeni)
        importlib.reload(dialog_module)
        importlib.reload(page_module)
        self.accident_service = accident_module.accident_service
        self.settings = settings_module.settings_service
        self.page_module = page_module
        self.dialog_module = dialog_module
        self.dnes = date(2026, 12, 19)
        self.vystup = self.home / "export"
        self.vystup.mkdir()
        self.settings.save_employer(name="Zkušební organizace s.r.o.")

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": JMENO,
            "osobni_cislo": OSOBNI_CISLO,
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

    def _page(self):
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        return page

    def _dialog(self, page):
        nazev = ZALOZKY[page.tabs.currentIndex()]
        return self.dialog_module.ExportStatistikDialog(
            zacatek=date(2026, 1, 1),
            konec=self.dnes,
            rozhodny_den=self.dnes,
            rezim=page.zdroj.currentData(),
            profil=page._vybrany_profil(),
            den_struktury=self.dnes,
            den_kvality_zamestnancu=self.dnes,
            aktualni_prehled=self.dialog_module.ZALOZKA_NA_PREHLED.get(
                nazev, PREHLED_SOUHRN
            ),
            volby_prehledu=page._volby_exportu(),
            parent=page,
        )

    def _exportovat(self, dialog, cil: Path) -> bool:
        def vybrat() -> bool:
            dialog._zvoleny_cil = str(cil)
            return True

        with patch.object(dialog, "vybrat_cil", side_effect=vybrat), patch(
            _QUESTION, return_value=QMessageBox.StandardButton.No
        ):
            return dialog.exportovat()

    def test_verze_zustava_a_tlacitko_export_je_na_strance(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")
        page = self._page()
        self.assertEqual(page.export_btn.text(), "Export")
        self.assertTrue(page.export_btn.isEnabled())
        page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
        self.assertTrue(page.export_btn.isEnabled())
        page.deleteLater()

    def test_vychozi_vyber_je_aktualni_zalozka_a_souhrn_filtru(self) -> None:
        page = self._page()
        page.tabs.setCurrentIndex(ZALOZKY.index("Časové analýzy"))
        dialog = self._dialog(page)
        self.assertTrue(dialog.prehled_volby[PREHLED_CASOVE].isChecked())
        self.assertFalse(dialog.prehled_volby[PREHLED_SOUHRN].isChecked())
        self.assertEqual(dialog.vybrane_prehledy()[0].klic, PREHLED_CASOVE)
        self.assertIn("01.01.2026", dialog.souhrn.text())
        self.assertIn("19.12.2026", dialog.souhrn.text())
        self.assertIn("Standardní statistika", dialog.souhrn.text())
        self.assertIn("Společné vyhodnocení", dialog.souhrn.text())
        self.assertIn("Den vyhodnocení zaměstnanců: 19.12.2026", dialog.souhrn.text())
        page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
        dialog_nastaveni = self._dialog(page)
        self.assertTrue(dialog_nastaveni.prehled_volby[PREHLED_SOUHRN].isChecked())
        dialog.deleteLater()
        dialog_nastaveni.deleteLater()
        page.deleteLater()

    def test_vybrat_vsechny_a_rozsah_zobrazeni(self) -> None:
        page = self._page()
        page.tabs.setCurrentIndex(ZALOZKY.index("Vyšetřování a opatření"))
        page.vysetrovani.zobrazeni.setCurrentIndex(
            page.vysetrovani.zobrazeni.findData("opatreni")
        )
        dialog = self._dialog(page)
        dialog.vsechny.setChecked(True)
        self.assertEqual(len(dialog.vybrane_prehledy()), 7)
        dialog.vsechny.setChecked(False)
        dialog.prehled_volby[PREHLED_VYSETROVANI].setChecked(True)
        aktualni = dialog.vybrane_prehledy()
        self.assertEqual(len(aktualni), 1)
        self.assertEqual(aktualni[0].volby.zobrazeni, "opatreni")
        dialog.rozsah_volby[PREHLED_VYSETROVANI].setCurrentIndex(
            dialog.rozsah_volby[PREHLED_VYSETROVANI].findData(ROZSAH_VSECHNA)
        )
        self.assertEqual(dialog.vybrane_prehledy()[0].rozsah_zobrazeni, ROZSAH_VSECHNA)
        dialog.deleteLater()
        page.deleteLater()

    def test_dialog_nema_mezikrok_vyberu_cile(self) -> None:
        page = self._page()
        dialog = self._dialog(page)
        self.assertFalse(hasattr(dialog, "cil"))
        self.assertFalse(hasattr(dialog, "prochazet_btn"))
        self.assertEqual(dialog.exportovat_btn.text(), "Exportovat")
        with patch.object(dialog, "vybrat_cil", return_value=False) as vybrat:
            self.assertFalse(dialog.exportovat())
            vybrat.assert_called_once()
        self.assertEqual(list(self.vystup.iterdir()), [])
        dialog.deleteLater()
        page.deleteLater()

    def test_png_nabidne_jen_prehledy_s_grafy(self) -> None:
        page = self._page()
        dialog = self._dialog(page)
        dialog.format_tlacitka[FORMAT_PNG].setChecked(True)
        viditelne = [
            klic
            for klic, radek in dialog._radky_prehledu.items()
            if not radek.isHidden()
        ]
        self.assertTrue(viditelne)
        self.assertTrue(set(viditelne) <= PREHLEDY_S_GRAFY)
        self.assertEqual(set(viditelne), PREHLEDY_S_GRAFY)
        dialog.deleteLater()
        page.deleteLater()

    def test_dialog_exportuje_odt_xlsx_csv_a_png(self) -> None:
        self._create()
        page = self._page()
        dialog = self._dialog(page)
        odt = self.vystup / "zprava.odt"
        self.assertTrue(self._exportovat(dialog, odt))
        self.assertTrue(odt.is_file())
        with zipfile.ZipFile(odt) as balik:
            obsah = balik.read("content.xml").decode("utf-8")
            self.assertIn("Statistická zpráva", obsah)
            self.assertIn("draw:image", obsah)
        dialog.deleteLater()

        dialog = self._dialog(page)
        dialog.grafy_odt.setChecked(False)
        odt_bez = self.vystup / "zprava-bez-grafu.odt"
        self.assertTrue(self._exportovat(dialog, odt_bez))
        with zipfile.ZipFile(odt_bez) as balik:
            self.assertNotIn("draw:image", balik.read("content.xml").decode("utf-8"))
        dialog.deleteLater()

        dialog = self._dialog(page)
        dialog.format_tlacitka[FORMAT_XLSX].setChecked(True)
        xlsx = self.vystup / "statistiky.xlsx"
        self.assertTrue(self._exportovat(dialog, xlsx))
        self.assertTrue(xlsx.is_file())
        self.assertGreater(xlsx.stat().st_size, 1000)
        dialog.deleteLater()

        dialog = self._dialog(page)
        dialog.format_tlacitka[FORMAT_CSV].setChecked(True)
        csv_dir = self.vystup / "csv"
        self.assertTrue(self._exportovat(dialog, csv_dir))
        csv_soubory = list(csv_dir.glob("*.csv"))
        self.assertTrue(csv_soubory)
        self.assertTrue((csv_dir / "00_metadata.csv").is_file())
        dialog.deleteLater()

        dialog = self._dialog(page)
        dialog.format_tlacitka[FORMAT_PNG].setChecked(True)
        png_dir = self.vystup / "png"
        self.assertTrue(self._exportovat(dialog, png_dir))
        png_soubory = list(png_dir.glob("*.png"))
        self.assertTrue(png_soubory)
        self.assertEqual(png_soubory[0].read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        dialog.deleteLater()
        page.deleteLater()

    def test_existujici_soubor_se_neprepise(self) -> None:
        page = self._page()
        dialog = self._dialog(page)
        cil = self.vystup / "puvodni.odt"
        cil.write_text("puvodni obsah", encoding="utf-8")
        with patch(
            "moduly.statistiky.ui.export_dialog.QMessageBox.warning"
        ) as warning:
            self.assertFalse(self._exportovat(dialog, cil))
            warning.assert_called()
        self.assertEqual(cil.read_text(encoding="utf-8"), "puvodni obsah")
        dialog.deleteLater()
        page.deleteLater()

    def test_zruseni_vyberu_cile_nic_nezapise(self) -> None:
        page = self._page()
        dialog = self._dialog(page)
        with patch.object(dialog, "vybrat_cil", return_value=False):
            self.assertFalse(dialog.exportovat())
        self.assertEqual(list(self.vystup.iterdir()), [])
        dialog.reject()
        self.assertIsNone(dialog.vysledek)
        dialog.deleteLater()
        page.deleteLater()

    def test_chyba_zapisu_uklidi_neuplny_vystup(self) -> None:
        page = self._page()
        dialog = self._dialog(page)
        dialog.format_tlacitka[FORMAT_CSV].setChecked(True)
        cil = self.vystup / "csv-chyba"
        cil.mkdir()

        def selhat(snimek, adresar):
            Path(adresar).mkdir(parents=True, exist_ok=True)
            (Path(adresar) / "00_metadata.csv").write_text("x", encoding="utf-8")
            raise OSError("disk full")

        with patch(
            "moduly.statistiky.sluzby.export_provedeni.exportovat_csv",
            side_effect=selhat,
        ), patch("moduly.statistiky.ui.export_dialog.QMessageBox.warning") as warning:
            self.assertFalse(self._exportovat(dialog, cil))
            warning.assert_called()
        self.assertEqual(list(cil.glob("*.csv")), [])
        self.assertFalse(any(cil.iterdir()))
        dialog.deleteLater()
        page.deleteLater()
