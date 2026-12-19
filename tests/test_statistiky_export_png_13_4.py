"""PNG export statistických grafů.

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
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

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
from moduly.statistiky.sluzby.export_png import bezpecny_nazev_png, exportovat_png
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_SPOLECNA
from moduly.statistiky.ui.okno_grafu import OknoStatistickehoGrafu
from moduly.statistiky.ui.vykresleni_grafu_exportu import (
    png_bajty_grafu,
    vykreslit_graf_exportu,
)

JMENO = "Jan Novák"
OSOBNI_CISLO = "98765"


class StatistikyExportPng134Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-export-png-134-"))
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
        import moduly.statistiky.sluzby.export_png as png_module
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.ui.vykresleni_grafu_exportu as vykresleni

        importlib.reload(accident_module)
        importlib.reload(settings_module)
        importlib.reload(export)
        importlib.reload(vykresleni)
        importlib.reload(png_module)
        self.accident_service = accident_module.accident_service
        self.settings = settings_module.settings_service
        self.export = export
        self.png = png_module
        self.vykresleni = vykresleni
        self.dnes = date(2026, 12, 19)
        self.vystup = self.home / "png"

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

    def _nacti(self, cesta: Path) -> QImage:
        obrazek = QImage(str(cesta))
        self.assertFalse(obrazek.isNull(), f"PNG {cesta.name} nelze načíst.")
        return obrazek

    def test_verze_zustava_a_stavajici_ukladani_zustava(self) -> None:
        self.assertEqual(APP_VERSION, "4.3.1")
        self.assertTrue(hasattr(OknoStatistickehoGrafu, "ulozit_png"))
        self.assertTrue(hasattr(OknoStatistickehoGrafu, "kopirovat"))
        self.assertTrue(hasattr(OknoStatistickehoGrafu, "pixmap_grafu"))

    def test_kazdy_graf_ma_samostatny_png_soubor(self) -> None:
        self._create()
        snimek = self._snimek()
        ocekavano = sum(len(prehled.grafy) for prehled in snimek.prehledy)
        soubory = exportovat_png(snimek, self.vystup)
        self.assertEqual(len(soubory), ocekavano)
        self.assertEqual(len({cesta.name for cesta in soubory}), len(soubory))
        self.assertGreaterEqual(ocekavano, 4)
        for cesta in soubory:
            self.assertTrue(cesta.is_file())
            self.assertEqual(cesta.suffix, ".png")
            self.assertEqual(cesta.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            obrazek = self._nacti(cesta)
            self.assertGreaterEqual(obrazek.width(), 1600)
            self.assertGreaterEqual(obrazek.height(), 900)
            self.assertGreater(cesta.stat().st_size, 1000)

    def test_png_je_nezavisle_na_velikosti_okna(self) -> None:
        self._create()
        snimek = self._snimek()
        prehled = snimek.prehledy[0]
        graf = prehled.grafy[0]
        prvni = vykreslit_graf_exportu(graf, prehled, snimek)
        druhy = vykreslit_graf_exportu(graf, prehled, snimek)
        self.assertEqual(prvni.size(), druhy.size())
        self.assertGreaterEqual(prvni.width(), 3200)
        self.assertGreaterEqual(prvni.height(), 1800)
        bajty = png_bajty_grafu(graf, prehled, snimek)
        self.assertTrue(bajty.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_dlouhe_popisky_a_vice_typu_grafu(self) -> None:
        self._create(workplace_name="Velmi dlouhý název organizačního zařazení provozu Hala A")
        self.settings.save_worker(
            first_name="Eva",
            last_name="Svobodová",
            pohlavi="Žena",
            active=True,
        )
        snimek = self._snimek(
            vyber=(
                VyberPrehleduExportu(PREHLED_SOUHRN),
                VyberPrehleduExportu(PREHLED_ANALYZY, rozsah_zobrazeni=ROZSAH_VSECHNA),
                VyberPrehleduExportu(PREHLED_STRUKTURA, rozsah_zobrazeni=ROZSAH_VSECHNA),
            )
        )
        soubory = exportovat_png(snimek, self.vystup)
        self.assertGreaterEqual(len(soubory), 8)
        typy = {graf.typ for prehled in snimek.prehledy for graf in prehled.grafy}
        self.assertTrue({"cara", "sloupce"} <= typy)
        self.assertTrue({"kolac", "pareto", "kombinace"} & typy)
        for cesta in soubory:
            obrazek = self._nacti(cesta)
            self.assertGreater(obrazek.width(), 0)
            self.assertGreater(obrazek.height(), 0)
            self.assertFalse(obrazek.allGray())

    def test_nazvy_souboru_jsou_bezpecne(self) -> None:
        self.assertEqual(bezpecny_nazev_png("a/b:c*.png"), "a_b_c_.png")
        snimek = self._snimek()
        soubory = exportovat_png(snimek, self.vystup)
        for cesta in soubory:
            self.assertRegex(cesta.name, r"^[A-Za-z0-9._-]+\.png$")
            self.assertNotIn(" ", cesta.name)

    def test_png_zustane_anonymni(self) -> None:
        uraz = self._create()
        self.settings.save_worker(first_name="Jan", last_name="Novák", active=True)
        snimek = self._snimek(vyber=self.export.vychozi_vyber())
        soubory = exportovat_png(snimek, self.vystup)
        self.assertTrue(soubory)
        nazvy = " ".join(cesta.name for cesta in soubory)
        self.assertNotIn("Novak", nazvy)
        self.assertNotIn("Novák", nazvy)
        self.assertNotIn(OSOBNI_CISLO, nazvy)
        self.assertNotIn(uraz.number, nazvy)
        self.assertNotIn(JMENO, nazvy)
        kontext = self.vykresleni._text_kontextu(
            snimek.prehledy[0].grafy[0],
            snimek.prehledy[0],
            snimek,
        )
        self.assertIn("Souhrnný přehled", kontext)
        self.assertIn("Standardní statistika", kontext)
        self.assertIn("Jednotka:", kontext)
        self.assertNotIn(JMENO, kontext)
        self.assertNotIn(OSOBNI_CISLO, kontext)
