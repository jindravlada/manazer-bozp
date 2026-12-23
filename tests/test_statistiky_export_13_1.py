"""Exportní model statistik.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Exportní formáty ani dialog zatím nevznikají.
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

from PySide6.QtWidgets import QApplication

from core.version import APP_VERSION
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.export_model import (
    EXPORTNI_PREHLEDY,
    PREHLED_CASOVE,
    PREHLED_KVALITA,
    PREHLED_NEMOCI,
    PREHLED_SOUHRN,
    PREHLED_STRUKTURA,
    PREHLED_VYSETROVANI,
    ROZSAH_AKTUALNI,
    ROZSAH_VSECHNA,
    MistniVolbyExportu,
    SnimekExportuStatistik,
    VyberPrehleduExportu,
    zakazana_pole_snimku,
    texty_snimku,
)
from moduly.statistiky.jadro.kvalita_dat import OBLAST_URAZY, OBLAST_ZAMESTNANCI
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.prehled import _relativni
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_SPOLECNA
from moduly.statistiky.ui.statistiky_page import ZALOZKY

JMENO = "Jan Novák"
OSOBNI_CISLO = "98765"


class StatistikyExport131Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-export-131-"))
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
        import moduly.statistiky.sluzby.analyzy_urazovosti as analyzy
        import moduly.statistiky.sluzby.casove_analyzy as casove
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.sluzby.kvalita_dat as kvalita
        import moduly.statistiky.sluzby.nemoci_prehled as nemoci
        import moduly.statistiky.sluzby.prehled as prehled
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.sluzby.struktura_zamestnancu as struktura
        import moduly.statistiky.sluzby.vysetrovani_opatreni as vysetrovani
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(settings_module)
        importlib.reload(zazemi)
        importlib.reload(prehled)
        importlib.reload(casove)
        importlib.reload(analyzy)
        importlib.reload(vysetrovani)
        importlib.reload(nemoci)
        importlib.reload(struktura)
        importlib.reload(kvalita)
        importlib.reload(export)
        importlib.reload(page_module)
        self.accident_service = accident_module.accident_service
        self.settings = settings_module.settings_service
        self.zazemi = zazemi
        self.prehled = prehled
        self.casove = casove
        self.analyzy = analyzy
        self.vysetrovani = vysetrovani
        self.nemoci = nemoci
        self.struktura = struktura
        self.kvalita = kvalita
        self.export = export
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)
        self.zacatek = date(2026, 1, 1)
        self.konec = date(2026, 12, 19)
        self.profil = STANDARDNI_STATISTIKA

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

    def _snimek(self, vyber=None, **kwargs):
        parametry = dict(
            zacatek=self.zacatek,
            konec=self.konec,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=self.profil,
            den_struktury=self.dnes,
            vyber=vyber or (VyberPrehleduExportu(PREHLED_SOUHRN),),
        )
        parametry.update(kwargs)
        return self.export.sestavit_snimek_exportu(**parametry)

    def _prehled(self, snimek: SnimekExportuStatistik, klic: str, zobrazeni: str | None = None):
        for prehled in snimek.prehledy:
            if prehled.klic != klic:
                continue
            if zobrazeni is None or prehled.zobrazeni == zobrazeni:
                return prehled
        raise AssertionError(f"Přehled {klic} ve snímku chybí.")

    def test_verze_zustava_a_nastaveni_se_neexportuje(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")
        klice = [klic for klic, _nazev in EXPORTNI_PREHLEDY]
        self.assertNotIn("nastaveni", klice)
        self.assertEqual(len(klice), 7)
        self.assertNotIn("Nastavení", [nazev for _klic, nazev in EXPORTNI_PREHLEDY])
        self.assertIn("Nastavení", ZALOZKY)

    def test_snimek_nese_filtry_metodiku_a_jednotky(self) -> None:
        self._create()
        snimek = self._snimek()
        self.assertEqual(snimek.filtry.zacatek, self.zacatek)
        self.assertEqual(snimek.filtry.konec, self.konec)
        self.assertEqual(snimek.filtry.rozhodny_den, self.dnes)
        self.assertEqual(snimek.filtry.rezim, REZIM_SPOLECNA)
        self.assertEqual(snimek.filtry.metodika.identifikator, self.profil.identifikator)
        self.assertEqual(snimek.filtry.metodika.otisk.nazev, self.profil.nazev)
        souhrn = self._prehled(snimek, PREHLED_SOUHRN)
        self.assertTrue(souhrn.pouziva_obdobi)
        celkem = next(karta for karta in souhrn.karty if karta.klic == "celkem")
        self.assertEqual(celkem.hodnota.hodnota, 1)
        self.assertIs(type(celkem.hodnota.hodnota), int)
        self.assertEqual(celkem.hodnota.jednotka, "počet")
        self.assertEqual(celkem.hodnota.stav, souhrn.karty[0].hodnota.stav)

    def test_nula_zustane_nula_a_chybejici_hodnota_zustane_prazdna(self) -> None:
        snimek = self._snimek()
        souhrn = self._prehled(snimek, PREHLED_SOUHRN)
        celkem = next(karta for karta in souhrn.karty if karta.klic == "celkem")
        cetnost = next(karta for karta in souhrn.karty if karta.klic == "cetnost_vsech")
        self.assertEqual(celkem.hodnota.hodnota, 0)
        self.assertFalse(celkem.hodnota.chybi)
        self.assertIsNone(cetnost.hodnota.hodnota)
        self.assertTrue(cetnost.hodnota.chybi)
        self.assertTrue(cetnost.hodnota.duvod)
        self.assertNotEqual(cetnost.hodnota.hodnota, 0)

    def test_souhrn_odpovida_zobrazenym_kartam(self) -> None:
        self._create()
        for mesic in range(1, 13):
            self.zazemi.ulozit_mesicni_vstup(
                2026,
                mesic,
                prumerny_pocet_zamestnancu=Decimal("10"),
                odpracovane_hodiny=1600,
            )
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        snimek = self._snimek()
        souhrn = self._prehled(snimek, PREHLED_SOUHRN)
        self.assertEqual(souhrn.karty[0].hodnota.hodnota, int(page._karty[0].hodnota.text()))
        self.assertEqual(souhrn.karty[2].hodnota.hodnota, int(page._karty[2].hodnota.text()))
        cetnost = next(karta for karta in souhrn.karty if karta.klic == "cetnost_vsech")
        self.assertIsInstance(cetnost.hodnota.hodnota, Decimal)
        self.assertEqual(_relativni(cetnost.hodnota.hodnota), page._dalsi[0].hodnota.text())
        vypocet = self.prehled.sestavit_souhrnny_prehled(
            SledovaneObdobi(self.zacatek, self.konec),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=self.profil,
        )
        self.assertEqual(
            souhrn.grafy[0].rady[0].body[5].hodnota,
            vypocet.vyvoj_urazu[5].hodnota,
        )
        page.deleteLater()

    def test_export_kumulativni_cetnosti_sjednoti_nazev_a_cil_vsech_urazu(self) -> None:
        from moduly.statistiky.sluzby.prehled import NAZEV_GRAFU_KUMULATIVNI_CETNOSTI

        self._create()
        for mesic in range(1, 13):
            self.zazemi.ulozit_mesicni_vstup(
                2026,
                mesic,
                prumerny_pocet_zamestnancu=Decimal("10"),
                odpracovane_hodiny=1600,
            )
        self.zazemi.ulozit_rocni_cil(
            2026,
            cetnost_vsech=Decimal("4.5"),
            cetnost_s_dpn=Decimal("9.9"),
            cetnost_dpn_delsi_nez_3=Decimal("1.1"),
        )
        snimek = self._snimek()
        souhrn = self._prehled(snimek, PREHLED_SOUHRN)
        graf = next(polozka for polozka in souhrn.grafy if polozka.klic == "kumulativni_cetnost")
        self.assertEqual(graf.nazev, NAZEV_GRAFU_KUMULATIVNI_CETNOSTI)
        self.assertEqual(graf.rady[0].nazev, NAZEV_GRAFU_KUMULATIVNI_CETNOSTI)
        self.assertEqual(graf.cil, Decimal("4.5"))
        self.assertNotEqual(graf.cil, Decimal("9.9"))
        self.assertNotEqual(graf.cil, Decimal("1.1"))
        self.assertEqual(souhrn.grafy[0].nazev, "Vývoj počtu pracovních úrazů")
        self.assertEqual(souhrn.grafy[2].nazev, "Vývoj dnů DPN")

    def test_casova_analyza_zachova_puvodni_hodnoty_bodu(self) -> None:
        self._create()
        volby = MistniVolbyExportu(zobrazeni="vyvoj", ukazatel="celkem", cleneni="mesicni")
        snimek = self._snimek(
            vyber=(VyberPrehleduExportu(PREHLED_CASOVE, ROZSAH_AKTUALNI, volby),)
        )
        analyza = self.casove.sestavit_casovou_analyzu(
            SledovaneObdobi(self.zacatek, self.konec),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=self.profil,
            cleneni="mesicni",
            ukazatel="celkem",
            zobrazeni="vyvoj",
        )
        prehled = self._prehled(snimek, PREHLED_CASOVE)
        body = prehled.grafy[0].rady[0].body
        self.assertEqual(len(body), len(analyza.rady[0].body))
        for exportni, puvodni in zip(body, analyza.rady[0].body, strict=True):
            self.assertEqual(exportni.hodnota, puvodni.hodnota)
            self.assertEqual(exportni.stav, puvodni.stav)
            if puvodni.hodnota is not None:
                self.assertIs(type(exportni.hodnota), type(puvodni.hodnota))
        chybejici = [bod for bod in body if bod.hodnota is None]
        nuly = [bod for bod in body if bod.hodnota == 0]
        self.assertTrue(nuly or chybejici)

    def test_vyber_prehledu_a_vsechna_zobrazeni(self) -> None:
        self._create()
        jen_souhrn = self._snimek(vyber=(VyberPrehleduExportu(PREHLED_SOUHRN),))
        self.assertEqual([prehled.klic for prehled in jen_souhrn.prehledy], [PREHLED_SOUHRN])
        vsechna = self._snimek(
            vyber=(VyberPrehleduExportu(PREHLED_VYSETROVANI, ROZSAH_VSECHNA),)
        )
        self.assertEqual(len(vsechna.prehledy), 3)
        self.assertEqual(
            {prehled.zobrazeni for prehled in vsechna.prehledy},
            {"vysetrovani", "opatreni", "vyvoj"},
        )
        aktualni = self._snimek(
            vyber=(
                VyberPrehleduExportu(
                    PREHLED_VYSETROVANI,
                    ROZSAH_AKTUALNI,
                    MistniVolbyExportu(zobrazeni="opatreni"),
                ),
            )
        )
        self.assertEqual(len(aktualni.prehledy), 1)
        self.assertEqual(aktualni.prehledy[0].zobrazeni, "opatreni")

    def test_struktura_pouzije_vlastni_den_vyhodnoceni(self) -> None:
        self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            pohlavi="Muž",
            birth_date=date(1986, 12, 19),
            employment_start_date=date(2016, 12, 19),
            active=True,
        )
        jiny_den = date(2026, 6, 1)
        snimek = self._snimek(
            vyber=(VyberPrehleduExportu(PREHLED_STRUKTURA),),
            rozhodny_den=jiny_den,
            den_struktury=self.dnes,
        )
        struktura = self._prehled(snimek, PREHLED_STRUKTURA)
        ocekavane = self.struktura.sestavit_strukturu_zamestnancu(self.dnes)
        jine = self.struktura.sestavit_strukturu_zamestnancu(jiny_den)
        self.assertFalse(struktura.pouziva_obdobi)
        self.assertEqual(struktura.den_vyhodnoceni, self.dnes)
        self.assertEqual(snimek.filtry.den_struktury, self.dnes)
        self.assertEqual(snimek.filtry.rozhodny_den, jiny_den)
        self.assertEqual(struktura.karty[0].hodnota.hodnota, ocekavane.celkem)
        vek = next(karta for karta in struktura.karty if karta.klic == "prumerny_vek")
        delka = next(karta for karta in struktura.karty if karta.klic == "prumerna_delka")
        self.assertEqual(vek.hodnota.hodnota, ocekavane.prumerny_vek.hodnota)
        self.assertEqual(delka.hodnota.hodnota, ocekavane.prumerna_delka.hodnota)
        self.assertEqual(delka.hodnota.jednotka, "měsíce")
        self.assertNotEqual(ocekavane.prumerny_vek.hodnota, jine.prumerny_vek.hodnota)
        self.assertIn("19.12.2026", struktura.informace)

    def test_kvalita_je_jen_souhrnna_a_anonymni(self) -> None:
        uraz = self._create()
        self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            active=True,
        )
        snimek = self._snimek(
            vyber=(
                VyberPrehleduExportu(
                    PREHLED_KVALITA,
                    ROZSAH_VSECHNA,
                    MistniVolbyExportu(oblast=OBLAST_URAZY),
                ),
            )
        )
        self.assertEqual(len(snimek.prehledy), 7)
        urazy = self._prehled(snimek, PREHLED_KVALITA, OBLAST_URAZY)
        diagnostika = self.kvalita.sestavit_prehled_kvality_dat(
            SledovaneObdobi(self.zacatek, self.konec),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            dnes=self.dnes,
        ).oblast(OBLAST_URAZY)
        self.assertEqual(urazy.karty[0].hodnota.hodnota, diagnostika.celkem)
        self.assertEqual(urazy.karty[2].hodnota.hodnota, diagnostika.neuplne)
        self.assertEqual(
            [sloupec.klic for sloupec in urazy.tabulky[0].sloupce],
            ["duvod", "kratky", "pocet"],
        )
        zamestnanci = self._prehled(snimek, PREHLED_KVALITA, OBLAST_ZAMESTNANCI)
        self.assertFalse(zamestnanci.pouziva_obdobi)
        self.assertEqual(zamestnanci.den_vyhodnoceni, self.dnes)
        texty = texty_snimku(snimek)
        for zakazane in (JMENO, "Jan", "Novák", OSOBNI_CISLO, uraz.number):
            self.assertNotIn(zakazane, texty)
            self.assertFalse(any(zakazane == text or text.startswith(f"{zakazane} ") for text in texty))
        self.assertEqual(zakazana_pole_snimku(snimek), ())

    def test_cely_snimek_zustane_anonymni_a_shodny_se_zalozkami(self) -> None:
        uraz = self._create()
        self.settings.save_worker(
            first_name="Eva",
            last_name="Svobodová",
            pohlavi="Žena",
            birth_date=date(1990, 1, 1),
            employment_start_date=date(2020, 1, 1),
            active=True,
        )
        vyber = self.export.vychozi_vyber()
        snimek = self._snimek(vyber=vyber)
        druhy = self._snimek(vyber=vyber)
        self.assertEqual(snimek, druhy)
        self.assertEqual(len(snimek.prehledy), 7)
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        souhrn = self._prehled(snimek, PREHLED_SOUHRN)
        self.assertEqual(str(souhrn.karty[0].hodnota.hodnota), page._karty[0].hodnota.text())
        analyza = self.analyzy.sestavit_analyzu_urazovosti(
            SledovaneObdobi(self.zacatek, self.konec),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=self.profil,
            cleneni="organizace",
            ukazatel="celkem",
            zobrazeni="sloupce",
        )
        export_analyzy = self._prehled(snimek, "analyzy")
        self.assertEqual(export_analyzy.karty[0].hodnota.hodnota, analyza.pocet_urazu)
        self.assertEqual(
            export_analyzy.grafy[0].rady[0].body[0].hodnota,
            analyza.skupiny[0][1],
        )
        nemoci = self.nemoci.sestavit_prehled_nemoci(
            SledovaneObdobi(self.zacatek, self.konec),
            rozhodny_den=self.dnes,
            profil=self.profil,
        )
        export_nemoci = self._prehled(snimek, PREHLED_NEMOCI)
        self.assertEqual(
            export_nemoci.karty[0].hodnota.hodnota,
            int(nemoci.karty[0].hodnota),
        )
        texty = texty_snimku(snimek)
        for zakazane in (JMENO, OSOBNI_CISLO, uraz.number, "Eva Svobodová", "Svobodová"):
            self.assertNotIn(zakazane, texty)
        self.assertEqual(zakazana_pole_snimku(snimek), ())
        page.deleteLater()

    def test_neexportuje_evidenci_nemoci_ani_nastaveni(self) -> None:
        with self.assertRaises(ValueError):
            self._snimek(vyber=(VyberPrehleduExportu("nastaveni"),))
        snimek = self._snimek(vyber=(VyberPrehleduExportu(PREHLED_NEMOCI),))
        self.assertEqual(snimek.prehledy[0].zobrazeni, "prehled")
        self.assertNotIn("Evidence případů", snimek.prehledy[0].nazev_zobrazeni)
        grafy = snimek.prehledy[0].grafy
        self.assertEqual(len(grafy), 2)
        self.assertEqual(grafy[0].jednotka, "počet")
        self.assertEqual(grafy[1].jednotka, "dny")
        self.assertTrue(all(bod.popisek != "Kalendářní dny DPN" for bod in grafy[0].rady[0].body))
        self.assertTrue(all("DPN" in bod.popisek for bod in grafy[1].rady[0].body))
