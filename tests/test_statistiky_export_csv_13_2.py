"""CSV export statistik.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Exportní dialog zatím nevzniká.
"""

from __future__ import annotations

import csv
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

from core.version import APP_VERSION
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.export_model import (
    PREHLED_SOUHRN,
    PREHLED_STRUKTURA,
    VyberPrehleduExportu,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.export_csv import (
    _bunka_csv,
    bezpecny_nazev_souboru,
    exportovat_csv,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_SPOLECNA

JMENO = "Jan Novák"
OSOBNI_CISLO = "98765"


class StatistikyExportCsv132Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-export-csv-132-"))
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
        import moduly.statistiky.sluzby.export_csv as csv_module
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi

        importlib.reload(accident_module)
        importlib.reload(settings_module)
        importlib.reload(zazemi)
        importlib.reload(export)
        importlib.reload(csv_module)
        self.accident_service = accident_module.accident_service
        self.settings = settings_module.settings_service
        self.zazemi = zazemi
        self.export = export
        self.csv = csv_module
        self.dnes = date(2026, 12, 19)
        self.vystup = self.home / "csv-export"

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

    def _precist(self, cesta: Path) -> list[list[str]]:
        with cesta.open("r", encoding="utf-8-sig", newline="") as soubor:
            return list(csv.reader(soubor, delimiter=";"))

    def test_verze_zustava(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")

    def test_csv_ma_bom_strednik_diakritiku_a_metadata(self) -> None:
        self._create()
        soubory = exportovat_csv(self._snimek(), self.vystup)
        self.assertGreaterEqual(len(soubory), 2)
        metadata = self.vystup / "00_metadata.csv"
        self.assertTrue(metadata.exists())
        syrove = metadata.read_bytes()
        self.assertTrue(syrove.startswith(b"\xef\xbb\xbf"))
        self.assertIn("Metodický profil".encode("utf-8"), syrove)
        self.assertIn("Společné vyhodnocení".encode("utf-8"), syrove)
        radky = self._precist(metadata)
        self.assertEqual(radky[0], ["Položka", "Hodnota"])
        hodnoty = {radek[0]: radek[1] for radek in radky[1:] if len(radek) >= 2}
        self.assertEqual(hodnoty["Období od"], "01.01.2026")
        self.assertEqual(hodnoty["Rozhodné datum"], "19.12.2026")
        self.assertEqual(hodnoty["Metodický profil"], "Standardní statistika")
        self.assertIn("Koeficient četnosti", hodnoty)
        self.assertTrue(any(cesta.name != "00_metadata.csv" for cesta in soubory))
        for cesta in soubory:
            self.assertEqual(cesta.suffix, ".csv")
            self.assertEqual(cesta.name, bezpecny_nazev_souboru(cesta.stem) + ".csv")
            self.assertNotRegex(cesta.name, r'[<>:"/\\|?*]')

    def test_nula_zustane_nula_a_chybejici_hodnota_zustane_prazdna(self) -> None:
        soubory = exportovat_csv(self._snimek(), self.vystup)
        karty = next(cesta for cesta in soubory if cesta.name.endswith("_karty.csv"))
        radky = self._precist(karty)
        zahlavi = next(radek for radek in radky if radek and radek[0] == "Ukazatel")
        self.assertIn("Hodnota", zahlavi)
        data = {
            radek[0]: radek[1]
            for radek in radky[radky.index(zahlavi) + 1 :]
            if radek
        }
        self.assertEqual(data["Pracovní úrazy celkem"], "0")
        self.assertEqual(data["Četnost všech úrazů"], "")
        self.assertNotEqual(data["Četnost všech úrazů"], "0")

    def test_desetinna_carka_a_jednotky(self) -> None:
        self._create()
        for mesic in range(1, 13):
            self.zazemi.ulozit_mesicni_vstup(
                2026,
                mesic,
                prumerny_pocet_zamestnancu=Decimal("12"),
                odpracovane_hodiny=1600,
            )
        soubory = exportovat_csv(self._snimek(), self.vystup)
        karty = next(cesta for cesta in soubory if cesta.name.endswith("_karty.csv"))
        radky = self._precist(karty)
        cetnost = next(radek for radek in radky if radek and radek[0] == "Četnost všech úrazů")
        self.assertIn(",", cetnost[1])
        self.assertNotIn(".", cetnost[1])
        self.assertAlmostEqual(float(cetnost[1].replace(",", ".")), 100 / 12, places=4)
        self.assertGreater(len(cetnost[1].split(",")[1]), 2)
        self.assertEqual(cetnost[2], "četnost")
        self.assertIn(cetnost[3], {"Úplný", "Neúplný", "Průběžný", "Nedostupný"})
        self.assertNotIn(cetnost[3], {"uplny", "neuplny", "prubezny", "nedostupny"})
        metadata = {
            radek[0]: radek[1]
            for radek in self._precist(self.vystup / "00_metadata.csv")[1:]
            if len(radek) >= 2
        }
        self.assertIn(metadata["Stav Souhrnný přehled"], {"Úplný", "Neúplný", "Průběžný", "Nedostupný"})

    def test_vice_tabulek_vytvori_samostatne_soubory(self) -> None:
        self._create()
        self.settings.save_worker(
            first_name="Eva",
            last_name="Svobodová",
            pohlavi="Žena",
            active=True,
        )
        snimek = self._snimek(
            vyber=(
                VyberPrehleduExportu(PREHLED_SOUHRN),
                VyberPrehleduExportu(PREHLED_STRUKTURA),
            )
        )
        soubory = exportovat_csv(snimek, self.vystup)
        nazvy = [cesta.name for cesta in soubory]
        self.assertEqual(len(nazvy), len(set(nazvy)))
        self.assertTrue(any("souhrn" in nazev and "karty" in nazev for nazev in nazvy))
        self.assertTrue(any("souhrn" in nazev and "tabulka" in nazev for nazev in nazvy))
        self.assertTrue(any("struktura" in nazev and "karty" in nazev for nazev in nazvy))
        struktura = next(
            cesta for cesta in soubory if "struktura" in cesta.name and cesta.name.endswith("_karty.csv")
        )
        radky = self._precist(struktura)
        self.assertTrue(any(radek and radek[0] == "Den vyhodnocení" for radek in radky))
        self.assertTrue(any(radek and radek[0] == "Aktivní zaměstnanci" for radek in radky))
        delka = next(radek for radek in radky if radek and radek[0] == "Průměrná délka zaměstnání")
        self.assertEqual(delka[2], "měsíce")

    def test_ochrana_vzorcu_a_bezpecny_nazev(self) -> None:
        self.assertEqual(_bunka_csv("=1+1"), "'=1+1")
        self.assertEqual(_bunka_csv("+cmd"), "'+cmd")
        self.assertEqual(_bunka_csv("-Poznámka"), "'-Poznámka")
        self.assertEqual(_bunka_csv("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(_bunka_csv("-1"), "-1")
        self.assertEqual(_bunka_csv("0"), "0")
        self.assertEqual(bezpecny_nazev_souboru("Souhrn / přehled?.csv"), "Souhrn_p_ehled_.csv")
        self.assertEqual(bezpecny_nazev_souboru("..."), "export")

    def test_csv_zustane_anonymni(self) -> None:
        uraz = self._create()
        self.settings.save_worker(first_name="Jan", last_name="Novák", active=True)
        soubory = exportovat_csv(
            self._snimek(vyber=self.export.vychozi_vyber()),
            self.vystup,
        )
        obsah = "\n".join(cesta.read_text(encoding="utf-8-sig") for cesta in soubory)
        for zakazane in (JMENO, OSOBNI_CISLO, uraz.number, "Svobodová"):
            self.assertNotIn(zakazane, obsah.splitlines())
            self.assertFalse(
                any(radek.split(";")[0] == zakazane for radek in obsah.splitlines())
            )
        self.assertNotIn(JMENO, obsah)
        self.assertNotIn(OSOBNI_CISLO, obsah)
        self.assertNotIn("osobni_cislo", obsah)
        self.assertNotIn("accident_id", obsah)
