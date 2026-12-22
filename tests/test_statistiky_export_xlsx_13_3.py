"""XLSX export statistik.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Exportní dialog zatím nevzniká.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from openpyxl import Workbook, load_workbook

from core.version import APP_VERSION
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.export_model import (
    PREHLED_ANALYZY,
    PREHLED_SOUHRN,
    PREHLED_STRUKTURA,
    ROZSAH_VSECHNA,
    VyberPrehleduExportu,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.export_xlsx import _zapsat_hodnotu, exportovat_xlsx
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_SPOLECNA

JMENO = "Jan Novák"
OSOBNI_CISLO = "98765"


class StatistikyExportXlsx133Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-export-xlsx-133-"))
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
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.sluzby.export_xlsx as xlsx_module
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi

        importlib.reload(accident_module)
        importlib.reload(settings_module)
        importlib.reload(zazemi)
        importlib.reload(export)
        importlib.reload(xlsx_module)
        self.accident_service = accident_module.accident_service
        self.settings = settings_module.settings_service
        self.zazemi = zazemi
        self.export = export
        self.xlsx = xlsx_module
        self.dnes = date(2026, 12, 19)
        self.soubor = self.home / "statistiky.xlsx"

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

    def _snimek(self, vyber=None):
        return self.export.sestavit_snimek_exportu(
            zacatek=date(2026, 1, 1),
            konec=self.dnes,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            den_struktury=self.dnes,
            vyber=vyber or (VyberPrehleduExportu(PREHLED_SOUHRN),),
        )

    def _list_karet(self, sesit, cast_nazvu: str):
        for nazev in sesit.sheetnames:
            if "Karty" in nazev and cast_nazvu in nazev:
                return sesit[nazev]
        raise AssertionError(f"List karet {cast_nazvu} chybí.")

    def _radek_ukazatele(self, list_, nazev: str):
        for radek in list_.iter_rows(min_row=1, max_col=5, values_only=False):
            if radek[0].value == nazev:
                return radek
        raise AssertionError(f"Ukazatel {nazev} v listu chybí.")

    def test_verze_zustava_a_zavislost_je_v_requirements(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")
        pozadavky = Path("requirements.txt").read_text(encoding="utf-8")
        self.assertIn("openpyxl==3.1.5", pozadavky)
        notices = Path("THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        self.assertIn("openpyxl 3.1.5", notices)
        self.assertIn("et-xmlfile 2.0.0", notices)
        linux = Path("build_release.sh").read_text(encoding="utf-8")
        self.assertIn("--hidden-import openpyxl", linux)
        self.assertIn("--hidden-import et_xmlfile", linux)
        self.assertIn("overit_distribucni_balicek.py", linux)
        oldlinux = Path("build_old_release.sh").read_text(encoding="utf-8")
        self.assertIn("--hidden-import openpyxl", oldlinux)
        self.assertIn("--hidden-import et_xmlfile", oldlinux)
        self.assertIn("overit_distribucni_balicek.py", oldlinux)
        from core.packaging.windows_qt_bundle import pyinstaller_arguments

        windows = pyinstaller_arguments([])
        self.assertIn("openpyxl", windows)
        self.assertIn("et_xmlfile", windows)

    def test_xlsx_ma_metadata_listy_a_formatovani(self) -> None:
        self._create()
        self.settings.save_worker(
            first_name="Eva",
            last_name="Svobodová",
            pohlavi="Žena",
            active=True,
        )
        cesta = exportovat_xlsx(
            self._snimek(
                vyber=(
                    VyberPrehleduExportu(PREHLED_SOUHRN),
                    VyberPrehleduExportu(PREHLED_STRUKTURA),
                )
            ),
            self.soubor,
        )
        self.assertTrue(cesta.exists())
        sesit = load_workbook(cesta)
        self.assertEqual(sesit.sheetnames[0], "Metadata")
        self.assertGreater(len(sesit.sheetnames), 3)
        self.assertTrue(any("Karty Souhrnný" in nazev for nazev in sesit.sheetnames))
        self.assertTrue(any("Struktura" in nazev for nazev in sesit.sheetnames))
        for nazev in sesit.sheetnames:
            self.assertLessEqual(len(nazev), 31)
            self.assertFalse(set(nazev) & set(r":\/?*[]"))
        metadata = sesit["Metadata"]
        hodnoty = {
            metadata.cell(radek, 1).value: metadata.cell(radek, 2).value
            for radek in range(2, metadata.max_row + 1)
        }
        self.assertEqual(hodnoty["Období od"], "01.01.2026")
        self.assertEqual(hodnoty["Rozhodné datum"], "19.12.2026")
        self.assertEqual(hodnoty["Metodický profil"], "Standardní statistika")
        self.assertEqual(hodnoty["Zdroj evidence"], "Společné vyhodnocení")
        self.assertIsInstance(hodnoty["Koeficient četnosti"], (int, float, Decimal))
        self.assertEqual(metadata.freeze_panes, "A2")
        self.assertTrue(metadata.auto_filter.ref)
        self.assertEqual(metadata["A1"].fill.fgColor.rgb[-6:], "1F4E79")
        self.assertEqual(metadata["A1"].font.color.rgb[-6:], "FFFFFF")
        karty = self._list_karet(sesit, "Souhrnný")
        self.assertTrue(karty.freeze_panes)
        self.assertTrue(karty.auto_filter.ref)
        self.assertGreaterEqual(karty.column_dimensions["A"].width, 12)
        zahlavi = None
        for radek in karty.iter_rows(min_row=1, max_col=5):
            if radek[0].value == "Ukazatel":
                zahlavi = radek
                break
        self.assertIsNotNone(zahlavi)
        self.assertEqual(zahlavi[0].fill.fgColor.rgb[-6:], "1F4E79")
        nazvy_sloupcu = [bunka.value for bunka in zahlavi if bunka.value]
        self.assertEqual(nazvy_sloupcu.count("Stav"), 1)
        self.assertEqual(nazvy_sloupcu.count("Důvod"), 1)

    def test_cisla_zustanou_cisly_nula_nulou_a_chybejici_prazdne(self) -> None:
        exportovat_xlsx(self._snimek(), self.soubor)
        sesit = load_workbook(self.soubor)
        karty = self._list_karet(sesit, "Souhrnný")
        celkem = self._radek_ukazatele(karty, "Pracovní úrazy celkem")
        cetnost = self._radek_ukazatele(karty, "Četnost všech úrazů")
        self.assertEqual(celkem[1].value, 0)
        self.assertIsInstance(celkem[1].value, int)
        self.assertIsNone(cetnost[1].value)
        self.assertNotEqual(cetnost[1].value, 0)
        self.assertEqual(celkem[2].value, "počet")
        self.assertTrue(cetnost[4].value)
        self.assertEqual(celkem[1].number_format, "0")
        self.assertEqual(celkem[1].data_type, "n")

    def test_desetinne_hodnoty_jsou_cisla(self) -> None:
        self._create()
        for mesic in range(1, 13):
            self.zazemi.ulozit_mesicni_vstup(
                2026,
                mesic,
                prumerny_pocet_zamestnancu=Decimal("12"),
                odpracovane_hodiny=1600,
            )
        exportovat_xlsx(self._snimek(), self.soubor)
        sesit = load_workbook(self.soubor)
        karty = self._list_karet(sesit, "Souhrnný")
        cetnost = self._radek_ukazatele(karty, "Četnost všech úrazů")
        self.assertIsInstance(cetnost[1].value, (int, float, Decimal))
        self.assertNotIsInstance(cetnost[1].value, str)
        self.assertAlmostEqual(float(cetnost[1].value), 100 / 12, places=6)
        self.assertEqual(cetnost[2].value, "četnost")
        self.assertEqual(cetnost[1].data_type, "n")
        self.assertEqual(cetnost[1].number_format, "0.00")
        self.assertAlmostEqual(float(cetnost[1].value), 100 / 12, places=6)
        self.assertIn(cetnost[3].value, {"Úplný", "Neúplný", "Průběžný", "Nedostupný"})
        self.assertNotIn(cetnost[3].value, {"uplny", "neuplny", "prubezny", "nedostupny"})
        metadata = {
            sesit["Metadata"].cell(radek, 1).value: sesit["Metadata"].cell(radek, 2).value
            for radek in range(2, sesit["Metadata"].max_row + 1)
        }
        self.assertIn(metadata["Stav Souhrnný přehled"], {"Úplný", "Neúplný", "Průběžný", "Nedostupný"})

    def test_text_se_neulozi_jako_vzorec(self) -> None:
        sesit = Workbook()
        list_ = sesit.active
        _zapsat_hodnotu(list_["A1"], "=1+1")
        _zapsat_hodnotu(list_["A2"], "+cmd")
        _zapsat_hodnotu(list_["A3"], "-Poznámka")
        _zapsat_hodnotu(list_["A4"], "@SUM(A1)")
        _zapsat_hodnotu(list_["A5"], -1)
        cesta = self.home / "vzorce.xlsx"
        sesit.save(cesta)
        nacteny = load_workbook(cesta)
        self.assertEqual(nacteny.active["A1"].value, "=1+1")
        self.assertEqual(nacteny.active["A1"].data_type, "s")
        self.assertEqual(nacteny.active["A2"].data_type, "s")
        self.assertEqual(nacteny.active["A3"].data_type, "s")
        self.assertEqual(nacteny.active["A4"].data_type, "s")
        self.assertEqual(nacteny.active["A5"].value, -1)
        self.assertIsInstance(nacteny.active["A5"].value, int)

    def test_xlsx_zustane_anonymni(self) -> None:
        uraz = self._create()
        self.settings.save_worker(first_name="Jan", last_name="Novák", active=True)
        exportovat_xlsx(self._snimek(vyber=self.export.vychozi_vyber()), self.soubor)
        sesit = load_workbook(self.soubor)
        texty = []
        for list_ in sesit.worksheets:
            for radek in list_.iter_rows(values_only=True):
                for hodnota in radek:
                    if isinstance(hodnota, str):
                        texty.append(hodnota)
        obsah = "\n".join(texty)
        self.assertNotIn(JMENO, obsah)
        self.assertNotIn(OSOBNI_CISLO, obsah)
        self.assertNotIn("Svobodová", obsah)
        self.assertNotIn("accident_id", obsah)
        self.assertNotIn(uraz.number, texty)
        self.assertTrue(any("Kvalita dat" in nazev or "Úplnost" in nazev for nazev in sesit.sheetnames))

    def test_kumulativni_podil_grafu_je_v_sesitu_jen_jednou(self) -> None:
        self._create()
        exportovat_xlsx(
            self._snimek(
                vyber=(
                    VyberPrehleduExportu(
                        PREHLED_ANALYZY,
                        rozsah_zobrazeni=ROZSAH_VSECHNA,
                    ),
                )
            ),
            self.soubor,
        )
        sesit = load_workbook(self.soubor)
        nalezeno = 0
        for nazev in sesit.sheetnames:
            if "Graf" not in nazev:
                continue
            list_ = sesit[nazev]
            for radek in list_.iter_rows(min_col=1, max_col=1, values_only=True):
                if radek[0] == "Kumulativní podíl":
                    nalezeno += 1
        self.assertGreaterEqual(nalezeno, 1)
        grafy = [nazev for nazev in sesit.sheetnames if "Graf" in nazev]
        self.assertTrue(grafy)
        for nazev in grafy:
            list_ = sesit[nazev]
            pocty = [
                radek[0]
                for radek in list_.iter_rows(min_col=1, max_col=1, values_only=True)
                if radek[0] == "Kumulativní podíl"
            ]
            if pocty:
                popisky = [
                    radek[1]
                    for radek in list_.iter_rows(min_col=1, max_col=2, values_only=True)
                    if radek[0] == "Kumulativní podíl"
                ]
                self.assertEqual(len(popisky), len(set(popisky)))
