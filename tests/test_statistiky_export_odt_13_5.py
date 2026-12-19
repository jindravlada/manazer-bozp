"""ODT export statistické zprávy.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Exportní dialog zatím nevzniká.
"""

from __future__ import annotations

import importlib
import os
import re
import shutil
import tempfile
import unittest
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.version import APP_VERSION
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.export_model import (
    PREHLED_NEMOCI,
    PREHLED_SOUHRN,
    PREHLED_STRUKTURA,
    VyberPrehleduExportu,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.export_odt import TEMPLATE_NAME, exportovat_odt, pripravit_sablonu
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_SPOLECNA

JMENO = "Jan Novák"
OSOBNI_CISLO = "98765"
NS = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
    "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
}


class StatistikyExportOdt135Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-export-odt-135-"))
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
        import moduly.statistiky.sluzby.export_odt as odt_module
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi

        importlib.reload(accident_module)
        importlib.reload(settings_module)
        importlib.reload(zazemi)
        importlib.reload(export)
        importlib.reload(odt_module)
        self.accident_service = accident_module.accident_service
        self.settings = settings_module.settings_service
        self.zazemi = zazemi
        self.export = export
        self.odt = odt_module
        self.storage = storage_module.storage_service
        self.dnes = date(2026, 12, 19)
        self.soubor = self.home / "statisticka-zprava.odt"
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

    def _otevrit(self, cesta: Path) -> zipfile.ZipFile:
        self.assertTrue(cesta.is_file())
        self.assertTrue(zipfile.is_zipfile(cesta))
        balik = zipfile.ZipFile(cesta)
        self.assertEqual(balik.read("mimetype"), b"application/vnd.oasis.opendocument.text")
        return balik

    def _xml(self, balik: zipfile.ZipFile, nazev: str) -> str:
        return balik.read(nazev).decode("utf-8")

    def _text(self, xml: str) -> str:
        text = re.sub(r"<text:line-break\s*/>", "\n", xml)
        text = re.sub(r"<[^>]+>", " ", text)
        return re.sub(r"\s+", " ", text)

    def _tabulky(self, xml: str) -> list[list[list[str]]]:
        koren = ET.fromstring(xml)
        tabulky = []
        for tabulka in koren.findall(".//table:table", NS):
            radky = []
            for radek in tabulka.findall(".//table:table-row", NS):
                bunky = []
                for bunka in radek.findall("table:table-cell", NS):
                    bunky.append("".join(bunka.itertext()).strip())
                if bunky:
                    radky.append(bunky)
            if radky:
                tabulky.append(radky)
        return tabulky

    def test_verze_zustava_a_sablona_je_soucasti_aplikace(self) -> None:
        self.assertEqual(APP_VERSION, "4.3.1")
        bundled = (
            Path("moduly/statistiky/templates/exporty") / TEMPLATE_NAME
        )
        self.assertTrue(bundled.is_file())
        sablona = pripravit_sablonu()
        self.assertTrue(sablona.is_file())
        self.assertEqual(sablona.name, TEMPLATE_NAME)
        self.assertIn("exporty", sablona.parts)
        self.assertTrue(str(sablona).startswith(str(self.home)))

    def test_odt_ma_uvod_kapitoly_tabulky_a_cisla_stran(self) -> None:
        self._create()
        self.settings.save_worker(
            first_name="Eva",
            last_name="Svobodová",
            pohlavi="Žena",
            active=True,
        )
        cesta = exportovat_odt(
            self._snimek(
                vyber=(
                    VyberPrehleduExportu(PREHLED_SOUHRN),
                    VyberPrehleduExportu(PREHLED_STRUKTURA),
                )
            ),
            self.soubor,
        )
        with self._otevrit(cesta) as balik:
            obsah = self._xml(balik, "content.xml")
            styly = self._xml(balik, "styles.xml")
            text = self._text(obsah)
            self.assertIn("Statistická zpráva", text)
            self.assertIn("Zkušební organizace s.r.o.", text)
            self.assertIn("01.01.2026", text)
            self.assertIn("19.12.2026", text)
            self.assertIn("Společné vyhodnocení", text)
            self.assertIn("Standardní statistika", text)
            self.assertIn("1. Souhrnný přehled", text)
            self.assertIn("2. Struktura zaměstnanců", text)
            self.assertIn("Souhrnné ukazatele", text)
            self.assertIn("text:page-number", styly)
            self.assertIn("text:page-count", styly)
            self.assertIn("Heading_20_1", obsah)
            self.assertIn("Heading_20_2", obsah)
            self.assertIn("table:table-header-rows", obsah)
            self.assertIn("Liberation Sans", styly)
            tabulky = self._tabulky(obsah)
            self.assertGreaterEqual(len(tabulky), 2)
            self.assertTrue(any(radek and radek[0] == "Ukazatel" for tabulka in tabulky for radek in tabulka))
            obrazky = [nazev for nazev in balik.namelist() if nazev.startswith("Pictures/")]
            self.assertTrue(obrazky)
            for nazev in obrazky:
                self.assertEqual(balik.read(nazev)[:8], b"\x89PNG\r\n\x1a\n")
            self.assertIn("draw:image", obsah)
            rozmery = re.findall(
                r'svg:width="([0-9.]+)cm" svg:height="([0-9.]+)cm"',
                obsah,
            )
            self.assertTrue(rozmery)
            for sirka, vyska in rozmery:
                self.assertLessEqual(float(sirka), 16.05)
                self.assertLessEqual(float(vyska), 11.55)
                self.assertGreater(float(sirka), 8)
                pomer = float(sirka) / float(vyska)
                self.assertGreater(pomer, 1.2)
                self.assertLess(pomer, 2.6)
            self.assertIn("Table_20_Number", obsah)
            self.assertIn("style:column-width", obsah)
            self.assertIn("StatTableKeep", obsah)
            self.assertIn('table:style-name="StatTable"', obsah)
            self.assertNotIn("Jednotka grafu", text)
            self.assertNotIn(
                "Průměrná délka zaměstnání zůstává v dokončených měsících.",
                text,
            )

    def test_zprava_bez_grafu_neobsahuje_obrazky(self) -> None:
        self._create()
        cesta = exportovat_odt(self._snimek(), self.soubor, zahrnout_grafy=False)
        with self._otevrit(cesta) as balik:
            obsah = self._xml(balik, "content.xml")
            text = self._text(obsah)
            self.assertIn("Souhrnný přehled", text)
            self.assertIn("Souhrnné ukazatele", text)
            self.assertNotIn("draw:image", obsah)
            self.assertFalse(any(nazev.startswith("Pictures/") for nazev in balik.namelist()))
            self.assertNotIn("Jednotka grafu", text)

    def test_nula_zustane_nulou_a_chybejici_prazdne(self) -> None:
        cesta = exportovat_odt(self._snimek(), self.soubor, zahrnout_grafy=False)
        with self._otevrit(cesta) as balik:
            tabulky = self._tabulky(self._xml(balik, "content.xml"))
        karty = next(
            tabulka
            for tabulka in tabulky
            if tabulka and tabulka[0][:2] == ["Ukazatel", "Hodnota"]
        )
        radky = {radek[0]: radek for radek in karty[1:]}
        celkem = radky["Pracovní úrazy celkem"]
        cetnost = radky["Četnost všech úrazů"]
        self.assertEqual(celkem[1], "0")
        self.assertEqual(celkem[2], "počet")
        self.assertEqual(cetnost[1], "")
        self.assertNotEqual(cetnost[1], "0")
        self.assertEqual(cetnost[2], "četnost na 100 zaměstnanců")
        self.assertTrue(cetnost[4])

    def test_desetinna_hodnota_ma_carku_a_jednotku(self) -> None:
        self._create()
        for mesic in range(1, 13):
            self.zazemi.ulozit_mesicni_vstup(
                2026,
                mesic,
                prumerny_pocet_zamestnancu=Decimal("12"),
                odpracovane_hodiny=1600,
            )
        cesta = exportovat_odt(self._snimek(), self.soubor, zahrnout_grafy=False)
        with self._otevrit(cesta) as balik:
            tabulky = self._tabulky(self._xml(balik, "content.xml"))
        karty = next(
            tabulka
            for tabulka in tabulky
            if tabulka and tabulka[0][:2] == ["Ukazatel", "Hodnota"]
        )
        radky = {radek[0]: radek for radek in karty[1:]}
        cetnost = radky["Četnost všech úrazů"]
        self.assertEqual(cetnost[1], "8,33")
        self.assertEqual(cetnost[2], "četnost na 100 zaměstnanců")
        self.assertEqual(radky["LTIFR"][2], "LTIFR na 1000000 hodin")
        self.assertEqual(radky["LTISR"][2], "LTISR na 1000000 hodin")
        self.assertEqual(radky["Pracovní úrazy celkem"][1], "1")
        self.assertNotIn(",", radky["Pracovní úrazy celkem"][1])

    def test_odt_zobrazi_roky_oddelene_grafy_nemoci_a_skutecne_jednotky(self) -> None:
        self._create()
        self.settings.save_worker(
            first_name="Eva",
            last_name="Svobodová",
            pohlavi="Žena",
            birth_date=date(1986, 12, 19),
            employment_start_date=date(2016, 12, 19),
            active=True,
        )
        for mesic in range(1, 13):
            self.zazemi.ulozit_mesicni_vstup(
                2026,
                mesic,
                prumerny_pocet_zamestnancu=Decimal("12"),
                odpracovane_hodiny=1600,
            )
        snimek = self._snimek(
            vyber=(
                VyberPrehleduExportu(PREHLED_SOUHRN),
                VyberPrehleduExportu(PREHLED_NEMOCI),
                VyberPrehleduExportu(PREHLED_STRUKTURA),
            )
        )
        nemoci = next(prehled for prehled in snimek.prehledy if prehled.klic == PREHLED_NEMOCI)
        self.assertEqual(len(nemoci.grafy), 2)
        self.assertEqual({graf.jednotka for graf in nemoci.grafy}, {"počet", "dny"})
        cesta = exportovat_odt(snimek, self.soubor)
        with self._otevrit(cesta) as balik:
            obsah = self._xml(balik, "content.xml")
            text = self._text(obsah)
            tabulky = self._tabulky(obsah)
        self.assertIn("Počet případů a následků", text)
        self.assertIn("Kalendářní dny DPN", text)
        self.assertIn("četnost na 100 zaměstnanců", text)
        self.assertIn("LTIFR na 1000000 hodin", text)
        self.assertIn("LTISR na 1000000 hodin", text)
        self.assertNotIn("Průměrná délka zaměstnání zůstává v dokončených měsících.", text)
        karty_struktury = next(
            tabulka
            for tabulka in tabulky
            if any(radek and radek[0] == "Průměrná délka zaměstnání" for radek in tabulka)
        )
        delka = next(radek for radek in karty_struktury if radek[0] == "Průměrná délka zaměstnání")
        self.assertEqual(delka[2], "let")
        self.assertRegex(delka[1], r"^\d+,\d$")
        self.assertIn("StatTableKeep", obsah)
        karty_souhrnu = next(
            tabulka
            for tabulka in tabulky
            if tabulka and tabulka[0][:2] == ["Ukazatel", "Hodnota"]
        )
        duvod_cetnosti = next(
            radek[4] for radek in karty_souhrnu[1:] if radek[0] == "Četnost všech úrazů"
        )
        if duvod_cetnosti:
            self.assertEqual(
                sum(1 for radek in karty_souhrnu[1:] if len(radek) > 4 and radek[4] == duvod_cetnosti),
                text.count(duvod_cetnosti),
            )
        self.assertEqual(
            text.count("Zdroj evidence úrazů ani metodický profil ukazatele nemocí nemění."),
            1,
        )

    def test_odt_zustane_anonymni(self) -> None:
        uraz = self._create()
        self.settings.save_worker(first_name="Jan", last_name="Novák", active=True)
        cesta = exportovat_odt(
            self._snimek(vyber=self.export.vychozi_vyber()),
            self.soubor,
            zahrnout_grafy=False,
        )
        with self._otevrit(cesta) as balik:
            obsah = self._text(self._xml(balik, "content.xml"))
            styly = self._text(self._xml(balik, "styles.xml"))
        text = obsah + " " + styly
        self.assertNotIn(JMENO, text)
        self.assertNotIn(OSOBNI_CISLO, text)
        self.assertNotIn("Svobodová", text)
        self.assertNotIn("accident_id", text)
        self.assertNotIn(uraz.number, obsah.split())
        self.assertIn("Kvalita dat", obsah)

    def test_uzivatelska_uprava_sablony_zustane(self) -> None:
        sablona = pripravit_sablonu()
        with zipfile.ZipFile(sablona, "r") as vstup:
            polozky = {info.filename: vstup.read(info.filename) for info in vstup.infolist()}
            poradi = [info.filename for info in vstup.infolist()]
        obsah = polozky["content.xml"].decode("utf-8")
        self.assertIn("Statistická zpráva", obsah)
        obsah = obsah.replace(
            "Statistická zpráva",
            "Uživatelská statistická zpráva",
            1,
        )
        polozky["content.xml"] = obsah.encode("utf-8")
        with zipfile.ZipFile(sablona, "w") as vystup:
            for nazev in poradi:
                if nazev == "mimetype":
                    info = zipfile.ZipInfo("mimetype")
                    info.compress_type = zipfile.ZIP_STORED
                    vystup.writestr(info, polozky[nazev])
                else:
                    vystup.writestr(nazev, polozky[nazev])
        znovu = pripravit_sablonu()
        with zipfile.ZipFile(znovu) as balik:
            self.assertIn(
                "Uživatelská statistická zpráva",
                balik.read("content.xml").decode("utf-8"),
            )
        cesta = exportovat_odt(self._snimek(), self.soubor, zahrnout_grafy=False)
        with self._otevrit(cesta) as balik:
            self.assertIn(
                "Uživatelská statistická zpráva",
                self._xml(balik, "content.xml"),
            )
