"""Nastavení statistik: profily, cíle, kategorie a historická evidence.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.prehled import (
    STAV_NEUPLNY_ZOBRAZENI,
    sestavit_souhrnny_prehled,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_HISTORICKA
from moduly.statistiky.ui.grafy import viditelne_popisky
from moduly.statistiky.ui.nastaveni_statistik import ZALOZKY_NASTAVENI
from moduly.statistiky.ui.statistiky_page import ZALOZKY


class StatistikyUi123Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-ui-123-"))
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
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.historicky_import as import_module
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.ui.historicka_evidence as historie_ui
        import moduly.statistiky.ui.metodicke_profily as profily_ui
        import moduly.statistiky.ui.nastaveni_statistik as nastaveni_module
        import moduly.statistiky.ui.rocni_cile as cile_ui
        import moduly.statistiky.ui.statisticke_kategorie as kategorie_ui
        import moduly.statistiky.ui.statisticke_vstupy as vstupy_module
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(historicka)
        importlib.reload(import_module)
        importlib.reload(zazemi)
        importlib.reload(profily_ui)
        importlib.reload(cile_ui)
        importlib.reload(kategorie_ui)
        importlib.reload(historie_ui)
        importlib.reload(vstupy_module)
        import moduly.statistiky.sluzby.prehled as prehled_module
        import moduly.statistiky.ui.grafy as grafy_module
        import moduly.statistiky.ui.souhrnny_prehled as souhrn_module

        importlib.reload(prehled_module)
        importlib.reload(grafy_module)
        import moduly.statistiky.ui.okno_grafu as okno_module

        importlib.reload(okno_module)
        importlib.reload(souhrn_module)
        importlib.reload(nastaveni_module)
        importlib.reload(page_module)
        self.historicka = historicka
        self.import_module = import_module
        self.zazemi = zazemi
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)
        self.vzor = (
            Path(__file__).resolve().parents[1]
            / "moduly"
            / "statistiky"
            / "import"
            / "priklad_historicke_urazy_v1.json"
        )
        self._info_patches = [
            patch("moduly.statistiky.ui.metodicke_profily.QMessageBox.information"),
            patch("moduly.statistiky.ui.rocni_cile.QMessageBox.information"),
            patch("moduly.statistiky.ui.statisticke_kategorie.QMessageBox.information"),
            patch("moduly.statistiky.ui.historicka_evidence.QMessageBox.information"),
            patch("moduly.statistiky.ui.statisticke_vstupy.QMessageBox.information"),
        ]
        for item in self._info_patches:
            item.start()

    def tearDown(self) -> None:
        for item in self._info_patches:
            item.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _page(self):
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        return page

    def test_zalozky_nastaveni_jsou_dokoncene(self) -> None:
        page = self._page()
        self.assertEqual(
            [page.nastaveni.tabs.tabText(index) for index in range(page.nastaveni.tabs.count())],
            list(ZALOZKY_NASTAVENI),
        )
        self.assertEqual(page.nastaveni.profily.seznam.count(), 1)
        self.assertEqual(
            page.nastaveni.profily.seznam.item(0).text(),
            STANDARDNI_STATISTIKA.nazev,
        )
        self.assertFalse(page.nastaveni.profily.nazev.isEnabled())
        self.assertFalse(page.nastaveni.profily.ulozit_btn.isEnabled())
        self.assertFalse(page.nastaveni.profily.smazat_btn.isEnabled())
        self.assertTrue(page.nastaveni.profily.novy_btn.isEnabled())
        self.assertEqual(
            page.nastaveni.profily.rezim.text(),
            "Prohlížení vestavěného profilu",
        )
        page.nastaveni.profily.novy()
        self.assertEqual(page.nastaveni.profily.rezim.text(), "Založení nového profilu")
        self.assertTrue(page.nastaveni.profily.nazev.isEnabled())
        self.assertFalse(page.nastaveni.historie.smazat_davku_btn.isEnabled())
        page.deleteLater()

    def test_vlastni_profil_lze_vytvorit_upravit_a_odstranit(self) -> None:
        page = self._page()
        profily = page.nastaveni.profily
        profily.novy()
        self.assertTrue(profily.nazev.isEnabled())
        profily.nazev.setText("Interní metodika")
        profily.popis.setText("Vlastní koeficient")
        profily.koeficient_cetnosti.setText("200")
        profily.minimalni_delka_dpn_ltifr.setValue(4)
        profily.zahrnout_smrtelne_do_ltifr.setChecked(False)
        profily.maximalni_neomezena.setChecked(False)
        profily.maximalni_delka_dpn.setValue(30)
        self.assertTrue(profily.ulozit())
        ulozeny = next(
            profil
            for profil in self.zazemi.nacti_profily()
            if profil.nazev == "Interní metodika"
        )
        self.assertFalse(ulozeny.nemenny)
        self.assertEqual(ulozeny.koeficient_cetnosti, Decimal("200"))
        self.assertEqual(ulozeny.minimalni_delka_dpn_ltifr, 4)
        self.assertFalse(ulozeny.zahrnout_smrtelne_do_ltifr)
        self.assertEqual(ulozeny.maximalni_delka_dpn, 30)
        self.assertIn("Interní metodika", [page.profil.itemText(i) for i in range(page.profil.count())])

        profily.koeficient_cetnosti.setText("250")
        self.assertTrue(profily.ulozit())
        upraveny = self.zazemi.nacti_profil(ulozeny.identifikator)
        self.assertEqual(upraveny.koeficient_cetnosti, Decimal("250"))

        standardni = self.zazemi.nacti_profil(STANDARDNI_STATISTIKA.identifikator)
        self.assertTrue(standardni.nemenny)
        self.assertEqual(standardni.koeficient_cetnosti, STANDARDNI_STATISTIKA.koeficient_cetnosti)

        with patch(
            "moduly.statistiky.ui.metodicke_profily.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            profily.smazat()
        identifikatory = {profil.identifikator for profil in self.zazemi.nacti_profily()}
        self.assertNotIn(ulozeny.identifikator, identifikatory)
        self.assertIn(STANDARDNI_STATISTIKA.identifikator, identifikatory)
        page.deleteLater()

    def test_rocni_cile_rozlisi_prazdnou_hodnotu_a_nulu(self) -> None:
        page = self._page()
        cile = page.nastaveni.cile
        cile._pole["cetnost_vsech"].setText("0")
        cile._pole["pocet_celkem"].setText("0")
        cile._pole["ltifr"].setText("1,5")
        self.assertTrue(cile.ulozit())
        ulozeny = self.zazemi.nacti_rocni_cile(2026)[0]
        self.assertEqual(ulozeny.cetnost_vsech, Decimal("0"))
        self.assertEqual(ulozeny.pocet_celkem, 0)
        self.assertEqual(ulozeny.ltifr, Decimal("1.5"))
        self.assertIsNone(ulozeny.pocet_s_dpn)
        prehled = sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=page.zdroj.currentData(),
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(prehled.cil_cetnosti, Decimal("0"))

        cile._pole["cetnost_vsech"].setText("")
        cile._pole["pocet_celkem"].setText("")
        cile._pole["ltifr"].setText("")
        self.assertTrue(cile.ulozit())
        self.assertEqual(self.zazemi.nacti_rocni_cile(2026), ())
        prehled = sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=page.zdroj.currentData(),
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertIsNone(prehled.cil_cetnosti)

        cile._pole["pocet_smrtelnych"].setText("2")
        self.assertTrue(cile.ulozit())
        with patch(
            "moduly.statistiky.ui.rocni_cile.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            cile.smazat()
        self.assertEqual(self.zazemi.nacti_rocni_cile(2026), ())
        page.deleteLater()

    def test_kategorie_ulozi_pasma_a_obnovi_doporucene(self) -> None:
        page = self._page()
        kategorie = page.nastaveni.kategorie
        self.assertEqual(
            self.zazemi.nacti_vekove_kategorie(),
            self.zazemi.DOPORUCENE_VEKOVE_KATEGORIE,
        )
        self.assertEqual(kategorie.vek.item(0, 0).text(), "méně než 20 let")
        self.assertEqual(kategorie.vek.item(10, 0).text(), "65 let a více")
        self.assertEqual(len(self.zazemi.nacti_kategorie_delky_zamestnani()), 7)
        kategorie.vek.setRowCount(0)
        kategorie.pridat_radek(kategorie.vek)
        kategorie.vek.item(0, 0).setText("dospělí")
        kategorie.vek.item(0, 1).setText("18")
        kategorie.vek.item(0, 2).setText("")
        self.assertTrue(kategorie.ulozit())
        self.assertEqual(self.zazemi.nacti_vekove_kategorie()[0].nazev, "dospělí")
        page2 = self._page()
        self.assertEqual(self.zazemi.nacti_vekove_kategorie()[0].nazev, "dospělí")
        page2.deleteLater()

        with patch(
            "moduly.statistiky.ui.statisticke_kategorie.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            kategorie.obnovit()
        self.assertEqual(
            self.zazemi.nacti_vekove_kategorie(),
            self.zazemi.DOPORUCENE_VEKOVE_KATEGORIE,
        )
        self.assertEqual(
            self.zazemi.nacti_kategorie_delky_zamestnani(),
            self.zazemi.DOPORUCENE_KATEGORIE_DELKY_ZAMESTNANI,
        )
        self.assertEqual(len(self.zazemi.nacti_kategorie_delky_zamestnani()), 7)
        page.deleteLater()

    def test_historicka_evidence_hranice_balicek_nahled_import_a_davka(self) -> None:
        page = self._page()
        historie = page.nastaveni.historie
        historie.hranice_stanovena.setChecked(True)
        historie.hranice.setDate(QDate(2026, 1, 1))
        self.assertTrue(historie.ulozit_hranici())
        self.assertEqual(self.zazemi.nacti_hranici_zive_evidence(), date(2026, 1, 1))

        cil = self.home / "balicek.zip"
        with patch(
            "moduly.statistiky.ui.historicka_evidence.QFileDialog.getSaveFileName",
            return_value=(str(cil), "ZIP (*.zip)"),
        ):
            historie.vytvorit_balicek()
        self.assertTrue(cil.is_file())
        with zipfile.ZipFile(cil) as archive:
            self.assertIn("schema/historicke_urazy_v1.schema.json", archive.namelist())

        podklady = self.home / "podklady.json"
        with patch(
            "moduly.statistiky.ui.historicka_evidence.QFileDialog.getSaveFileName",
            return_value=(str(podklady), "JSON (*.json)"),
        ):
            historie.vytvorit_podklady()
        obsah = json.loads(podklady.read_text(encoding="utf-8"))
        self.assertEqual(obsah["format"], "manazer-bozp-podklady-historicke-urazy")
        self.assertIn("priprava_dat", obsah["instrukce"])
        self.assertIn("prevod_excel_externi_ai", obsah["instrukce"])
        self.assertEqual(obsah["schema"]["properties"]["verze"]["const"], "1.0")
        self.assertIn("cas_urazu", obsah["schema"]["$defs"]["uraz"]["properties"])
        self.assertIn("misto_urazu", obsah["schema"]["$defs"]["uraz"]["properties"])
        self.assertIn("cas_urazu", obsah["instrukce"]["priprava_dat"])
        self.assertIn("misto_urazu", obsah["instrukce"]["priprava_dat"])
        self.assertIn("cas_urazu", obsah["instrukce"]["prevod_excel_externi_ai"])
        self.assertEqual(obsah["priklad"]["format"], "manazer-bozp-historicke-urazy")
        self.assertEqual(obsah["priklad"]["urazy"][0]["cas_urazu"], "08:30")
        self.assertIn("zdroj_urazu", obsah["ciselniky"])
        self.assertNotEqual(obsah["format"], "manazer-bozp-historicke-urazy")

        historie.zobrazit_nahled(str(self.vzor))
        self.assertTrue(historie._nahled.platny)
        self.assertIn("Validace je v pořádku.", historie.validace.toPlainText())
        self.assertTrue(historie.importovat_btn.isEnabled())
        self.assertEqual(self.historicka.nacti_davky(), ())

        spatny = self.home / "spatny.json"
        data = json.loads(self.vzor.read_text(encoding="utf-8"))
        data["urazy"].append({"rok_vzniku": 2015, "datum_vzniku": "12.4.2015"})
        spatny.write_text(json.dumps(data), encoding="utf-8")
        historie.zobrazit_nahled(str(spatny))
        self.assertFalse(historie._nahled.platny)
        self.assertFalse(historie.importovat_btn.isEnabled())
        self.assertIn("Chyba", historie.validace.toPlainText())
        self.assertEqual(self.historicka.nacti_davky(), ())

        historie.zobrazit_nahled(str(self.vzor))
        with patch(
            "moduly.statistiky.ui.historicka_evidence.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            historie.importovat()
        davky = self.historicka.nacti_davky()
        self.assertEqual(len(davky), 1)
        self.assertEqual(historie.davky.rowCount(), 1)
        self.assertFalse(historie.smazat_davku_btn.isEnabled())
        historie.davky.selectRow(0)
        self.assertTrue(historie.smazat_davku_btn.isEnabled())

        page.zdroj.setCurrentIndex(2)
        page.refresh()
        with patch(
            "moduly.statistiky.ui.historicka_evidence.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            historie.smazat_davku()
        self.assertEqual(self.historicka.nacti_davky(), ())
        self.assertEqual(historie.davky.rowCount(), 0)
        page.deleteLater()

    def test_neulozene_zmeny_nastaveni(self) -> None:
        page = self._page()
        page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
        cile = page.nastaveni.cile
        page.nastaveni.tabs.setCurrentIndex(ZALOZKY_NASTAVENI.index("Roční cíle"))
        cile._pole["pocet_celkem"].setText("4")
        self.assertTrue(cile.has_unsaved_changes())
        with patch(
            "moduly.statistiky.ui.rocni_cile.confirm_unsaved_editor_close",
            return_value="cancel",
        ):
            page.nastaveni.tabs.setCurrentIndex(0)
        self.assertEqual(
            page.nastaveni.tabs.currentIndex(),
            ZALOZKY_NASTAVENI.index("Roční cíle"),
        )
        with patch(
            "moduly.statistiky.ui.rocni_cile.confirm_unsaved_editor_close",
            return_value="discard",
        ):
            self.assertTrue(page.confirm_leave())
        self.assertEqual(cile._pole["pocet_celkem"].text(), "")
        page.deleteLater()

    def test_grafy_neukazuji_chybejici_historii_jako_nulu(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("rok 2018")
        self.historicka.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2018)
        prehled = sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2018, 1, 1), date(2018, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertTrue(prehled.vyvoj_urazu)
        self.assertTrue(all(bod.hodnota is None for bod in prehled.vyvoj_urazu))
        self.assertTrue(all(bod.hodnota != 0 for bod in prehled.vyvoj_urazu))
        self.assertTrue(all(bod.stav == STAV_NEUPLNY_ZOBRAZENI for bod in prehled.vyvoj_urazu))
        self.assertTrue(all(bod.hodnota is None for bod in prehled.kumulativni_cetnost))
        prazdny = sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2017, 1, 1), date(2017, 3, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertTrue(all(bod.hodnota is None for bod in prazdny.vyvoj_urazu))
        self.assertEqual(viditelne_popisky(12, 200), (0, 11))
        self.assertEqual(viditelne_popisky(12, 1200), tuple(range(12)))
        page = self._page()
        page.graf_urazu.resize(240, 240)
        self.assertGreaterEqual(page.graf_urazu.chart().series()[0].pen().width(), 3)
        page.deleteLater()

    def test_kliknuti_otevre_maximalizovany_prekresleny_graf(self) -> None:
        page = self._page()
        zdroj = page.graf_urazu
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(zdroj)
        QApplication.processEvents()
        self.assertIsNot(okno.graf, zdroj)
        self.assertEqual(okno.graf._nadpis, zdroj._nadpis)
        self.assertEqual(okno.graf._body, zdroj._body)
        self.assertEqual(okno.graf._cele, zdroj._cele)
        self.assertTrue(okno.graf.chart().legend().isVisible())
        self.assertIn("1.1.2026", okno.kontext.text())
        self.assertIn("19.12.2026", okno.kontext.text())
        self.assertIn(STANDARDNI_STATISTIKA.nazev, okno.kontext.text())
        self.assertEqual(okno.ulozit_btn.text(), "Uložit jako PNG")
        self.assertEqual(okno.kopirovat_btn.text(), "Kopírovat do schránky")
        self.assertEqual(okno.zavrit_btn.text(), "Zavřít")
        self.assertFalse(okno.graf._otevirat_okno)

        cil = self.home / "graf.png"
        with (
            patch(
                "moduly.statistiky.ui.okno_grafu.QFileDialog.getSaveFileName",
                return_value=(str(cil), "PNG (*.png)"),
            ),
            patch("moduly.statistiky.ui.okno_grafu.QMessageBox.information"),
        ):
            self.assertTrue(okno.ulozit_png())
        self.assertTrue(cil.is_file())
        self.assertGreater(cil.stat().st_size, 0)

        with patch("moduly.statistiky.ui.okno_grafu.QMessageBox.information"):
            okno.kopirovat()
        self.assertFalse(QApplication.clipboard().pixmap().isNull())

        QTest.keyClick(okno, Qt.Key.Key_Escape)
        QApplication.processEvents()
        self.assertFalse(okno.isVisible())
        page.deleteLater()

    def test_rozlozeni_nastaveni_a_popisky_historicke_evidence(self) -> None:
        page = self._page()
        self.assertEqual(
            page.nastaveni.historie.balicek_btn.text(),
            "Vytvořit importní balíček (ZIP)",
        )
        self.assertEqual(
            page.nastaveni.historie.podklady_btn.text(),
            "Vytvořit importní balíček (JSON)",
        )
        page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
        page.nastaveni.tabs.setCurrentIndex(ZALOZKY_NASTAVENI.index("Metodické profily"))
        from PySide6.QtWidgets import QScrollArea

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1100, 650)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        self.assertLessEqual(page.nastaveni.profily.sizeHint().height(), 420)
        self.assertLessEqual(
            page.nastaveni.profily.ulozit_btn.mapTo(
                page.nastaveni.profily,
                page.nastaveni.profily.ulozit_btn.rect().bottomLeft(),
            ).y(),
            420,
        )
        self.assertEqual(scroll.verticalScrollBar().maximum(), 0)
        self.assertTrue(page.nastaveni.profily.ulozit_btn.isVisible())
        self.assertTrue(page.nastaveni.profily.novy_btn.isVisible())
        self.assertTrue(page.nastaveni.profily.smazat_btn.isVisible())
        self.assertLessEqual(
            page.nastaveni.profily.ulozit_btn.mapTo(
                scroll.viewport(),
                page.nastaveni.profily.ulozit_btn.rect().bottomLeft(),
            ).y(),
            scroll.viewport().height(),
        )
        self.assertLessEqual(page.nastaveni.profily.seznam.maximumHeight(), 132)
        self.assertGreater(page.nastaveni.vstupy.tabulka.height(), 200)
        page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
        QApplication.processEvents()
        self.assertGreater(scroll.verticalScrollBar().maximum(), 0)
        scroll.deleteLater()

    def test_prepinani_zalozek_a_zmena_velikosti_zustane_stabilni(self) -> None:
        from PySide6.QtWidgets import QScrollArea

        page = self._page()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        self.assertGreaterEqual(page.souhrn.width(), 980)
        self.assertIsNotNone(page._karty_mrizka.itemAtPosition(0, 2))

        for _ in range(4):
            page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
            QApplication.processEvents()
            self.assertEqual(page.tabs.currentIndex(), ZALOZKY.index("Nastavení"))
            page.nastaveni.tabs.setCurrentIndex(ZALOZKY_NASTAVENI.index("Metodické profily"))
            QApplication.processEvents()
            page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
            QApplication.processEvents()
            sirka = page.width()
            vyska = page.height()
            QApplication.processEvents()
            self.assertEqual(page.width(), sirka)
            self.assertEqual(page.height(), vyska)
            self.assertGreaterEqual(page.souhrn.width(), 980)
            self.assertIsNotNone(page._karty_mrizka.itemAtPosition(0, 2))

            scroll.resize(1100, 700)
            QApplication.processEvents()
            scroll.resize(1280, 800)
            QApplication.processEvents()
            sirka = page.width()
            QApplication.processEvents()
            self.assertEqual(page.width(), sirka)
            self.assertGreaterEqual(page.souhrn.width(), 980)
            self.assertIsNotNone(page._karty_mrizka.itemAtPosition(0, 2))

        scroll.resize(700, 700)
        QApplication.processEvents()
        page._rozmistnit()
        self.assertIsNone(page._karty_mrizka.itemAtPosition(0, 2))
        scroll.resize(1280, 800)
        QApplication.processEvents()
        page._rozmistnit()
        self.assertIsNotNone(page._karty_mrizka.itemAtPosition(0, 2))
        scroll.deleteLater()

    def _umisteni(self, widget, predok):
        return widget.mapTo(predok, widget.rect().topLeft())

    def test_nastaveni_drzi_zahlavi_nahore_na_vsech_podzalozkach(self) -> None:
        from PySide6.QtWidgets import QScrollArea

        page = self._page()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()

        title_souhrn = self._umisteni(page.nadpis, page)
        vyska_title = page.nadpis.height()
        y_zalozek = self._umisteni(page.tabs.tabBar(), page).y()
        self.assertLessEqual(title_souhrn.y(), 16)
        self.assertLessEqual(vyska_title, 32)
        self.assertGreaterEqual(y_zalozek, page.ovladani.y() + page.ovladani.height())

        for _ in range(3):
            page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
            QApplication.processEvents()
            for nazev in ZALOZKY_NASTAVENI:
                page.nastaveni.tabs.setCurrentIndex(ZALOZKY_NASTAVENI.index(nazev))
                QApplication.processEvents()
                title = self._umisteni(page.nadpis, page)
                tabbar = self._umisteni(page.tabs.tabBar(), page)
                inner = self._umisteni(page.nastaveni.tabs.tabBar(), page)
                panel = page.nastaveni.tabs.currentWidget()
                panel_pos = self._umisteni(panel, page)
                self.assertEqual(title.y(), title_souhrn.y())
                self.assertEqual(page.nadpis.height(), vyska_title)
                self.assertEqual(tabbar.y(), y_zalozek)
                self.assertFalse(page.ovladani.isHidden())
                self.assertLessEqual(inner.y(), tabbar.y() + page.tabs.tabBar().height() + 12)
                self.assertLessEqual(panel_pos.y(), inner.y() + page.nastaveni.tabs.tabBar().height() + 12)
                self.assertGreaterEqual(panel_pos.y(), inner.y())

            tabulka = page.nastaveni.vstupy.tabulka
            page.nastaveni.tabs.setCurrentIndex(ZALOZKY_NASTAVENI.index("Statistické vstupy"))
            QApplication.processEvents()
            potrebna = tabulka.horizontalHeader().height() + sum(
                tabulka.rowHeight(radek) for radek in range(tabulka.rowCount())
            )
            self.assertGreaterEqual(tabulka.height(), potrebna)
            self.assertEqual(tabulka.verticalScrollBar().maximum(), 0)

            page.tabs.setCurrentIndex(ZALOZKY.index("Souhrnný přehled"))
            QApplication.processEvents()
            self.assertEqual(self._umisteni(page.nadpis, page).y(), title_souhrn.y())
            self.assertEqual(page.nadpis.height(), vyska_title)
            self.assertIsNotNone(page._karty_mrizka.itemAtPosition(0, 2))

            scroll.resize(1100, 700)
            QApplication.processEvents()
            y_po_zmene_sirky = self._umisteni(page.tabs.tabBar(), page).y()
            page.tabs.setCurrentIndex(ZALOZKY.index("Nastavení"))
            QApplication.processEvents()
            self.assertEqual(self._umisteni(page.nadpis, page).y(), title_souhrn.y())
            self.assertEqual(page.nadpis.height(), vyska_title)
            self.assertEqual(self._umisteni(page.tabs.tabBar(), page).y(), y_po_zmene_sirky)
            self.assertFalse(page.ovladani.isHidden())
            scroll.resize(1280, 800)
            QApplication.processEvents()
            sirka = page.width()
            QApplication.processEvents()
            self.assertEqual(page.width(), sirka)

        scroll.deleteLater()

    def test_tooltip_grafu_zustane_do_opusteni_bodu(self) -> None:
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtWidgets import QToolTip

        from core.widgets.persistent_tooltips import TOOLTIP_DISPLAY_MS
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        page = self._page()
        page.show()
        QApplication.processEvents()
        zdroj = page.graf_urazu
        okno = otevrit_maximalizovany_graf(zdroj)
        QApplication.processEvents()

        with patch("core.widgets.persistent_tooltips.QToolTip.showText") as show_text:
            zdroj._tooltip_bodu(QPointF(0, 1), True)
            self.assertTrue(show_text.called)
            self.assertEqual(show_text.call_args.args[4], TOOLTIP_DISPLAY_MS)
            okno.graf._tooltip_bodu(QPointF(0, 1), True)
            self.assertEqual(show_text.call_args.args[4], TOOLTIP_DISPLAY_MS)

        QToolTip.hideText()
        QTest.qWait(50)
        zdroj._tooltip_bodu(QPointF(0, 1), True)
        QApplication.processEvents()
        self.assertTrue(QToolTip.isVisible())
        zdroj._tooltip_bodu(QPointF(0, 1), False)
        QTest.qWait(350)
        self.assertFalse(QToolTip.isVisible())

        okno.graf._tooltip_bodu(QPointF(0, 1), True)
        QApplication.processEvents()
        self.assertTrue(QToolTip.isVisible())
        okno.graf.leaveEvent(QEvent(QEvent.Type.Leave))
        QTest.qWait(350)
        self.assertFalse(QToolTip.isVisible())
        okno.close()
        page.deleteLater()
