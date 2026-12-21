"""Nemoci související s prací.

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

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QScrollArea

from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nemoci import (
    STAV_ANO,
    STAV_NE,
    STAV_NEZJISTENO,
    ObdobiDpnNemoci,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.nemoci_prehled import (
    UKAZATEL_DNY,
    UKAZATEL_UZNANE,
    ZOBRAZENI_MEZIROCNI,
    ZOBRAZENI_VYVOJ,
    sestavit_prehled_nemoci,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_HISTORICKA
from moduly.statistiky.sluzby.nemoci_souvisejici import nacti_nemoci, ulozit_nemoc
from moduly.statistiky.ui.statistiky_page import ZALOZKY


class StatistikyUi127Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-ui-127-"))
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
        import moduly.statistiky.sluzby.nemoci_prehled as prehled_module
        import moduly.statistiky.sluzby.nemoci_souvisejici as sluzba
        import moduly.statistiky.ui.grafy as grafy_module
        import moduly.statistiky.ui.nemoci_evidence as evidence_ui
        import moduly.statistiky.ui.nemoci_souvisejici as nemoci_ui
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(sluzba)
        importlib.reload(prehled_module)
        importlib.reload(grafy_module)
        importlib.reload(evidence_ui)
        importlib.reload(nemoci_ui)
        importlib.reload(page_module)
        self.sluzba = sluzba
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _ulozit(self, **kwargs) -> int:
        data = dict(
            datum_uznani=date(2026, 6, 15),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NE,
            zsu_stav=STAV_NE,
            umrti_stav=STAV_NE,
        )
        data.update(kwargs)
        return ulozit_nemoc(**data)

    def _prehled(self, **kwargs):
        parametry = dict(
            rozhodny_den=self.dnes,
            profil=STANDARDNI_STATISTIKA,
        )
        parametry.update(kwargs)
        return sestavit_prehled_nemoci(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            **parametry,
        )

    def test_ukazatele_ctou_existujici_jadro(self) -> None:
        self._ulozit(
            dpn_stav=STAV_ANO,
            obdobi_dpn=(ObdobiDpnNemoci(date(2026, 6, 10), date(2026, 6, 12)),),
            zsu_stav=STAV_ANO,
            zsu_datum=date(2026, 6, 20),
            umrti_stav=STAV_NEZJISTENO,
        )
        self._ulozit(
            datum_uznani=date(2025, 5, 10),
            dpn_stav=STAV_ANO,
            obdobi_dpn=(ObdobiDpnNemoci(date(2026, 6, 1), date(2026, 6, 2)),),
        )
        prehled = self._prehled()
        hodnoty = {radek[0]: radek[1] for radek in prehled.radky}
        self.assertEqual(hodnoty["Uznané případy nemocí souvisejících s prací"], "1")
        self.assertEqual(
            hodnoty["Případy s prokázaným ztížením společenského uplatnění"],
            "1",
        )
        self.assertEqual(hodnoty["Kalendářní dny DPN ve sledovaném období"], "5")
        self.assertEqual(hodnoty["Kalendářní dny DPN případů uznaných v období"], "3")
        self.assertEqual(hodnoty["Úmrtí v důsledku nemocí souvisejících s prací"], "0")
        umrti = next(
            radek
            for radek in prehled.radky
            if radek[0] == "Úmrtí v důsledku nemocí souvisejících s prací"
        )
        self.assertEqual(umrti[2], "Neúplný")
        self.assertNotEqual(umrti[1], "")
        self.assertIn("Nezjištěný údaj není potvrzená nula.", prehled.informace)
        self.assertIn("Zdroj evidence úrazů ani metodický profil ukazatele nemocí nemění.", prehled.informace)
        self.assertIn("Uznané případy se řadí podle data uznání.", prehled.informace)
        self.assertIn("podle data prokázání", prehled.informace)
        self.assertEqual(
            [karta.nazev for karta in prehled.karty],
            ["Uznané případy", "Prokázané ZSU", "Kalendářní dny DPN", "Úmrtí"],
        )
        self.assertEqual(prehled.karty[0].hodnota, "1")
        self.assertEqual(prehled.karty[1].hodnota, "1")
        self.assertEqual(prehled.karty[2].hodnota, "5")
        self.assertEqual(prehled.karty[3].stav, "neuplny")

    def test_nezjisteno_neni_potvrzene_ne(self) -> None:
        self._ulozit(zsu_stav=STAV_NEZJISTENO, umrti_stav=STAV_NEZJISTENO, dpn_stav=STAV_NEZJISTENO)
        neuplne = self._prehled()
        zsu = next(
            radek
            for radek in neuplne.radky
            if radek[0] == "Případy s prokázaným ztížením společenského uplatnění"
        )
        self.assertEqual(zsu[1], "0")
        self.assertEqual(zsu[2], "Neúplný")
        self.assertNotEqual(zsu[1], "")
        self._ulozit(
            datum_uznani=date(2026, 7, 1),
            zsu_stav=STAV_NE,
            umrti_stav=STAV_NE,
            dpn_stav=STAV_NE,
        )
        potvrzene = self._prehled()
        dny = next(
            radek
            for radek in potvrzene.radky
            if radek[0] == "Kalendářní dny DPN ve sledovaném období"
        )
        self.assertEqual(dny[1], "0")
        self.assertEqual(dny[2], "Neúplný")

    def test_zsu_drive_uznaneho_pripadu_patri_do_obdobi_prokazani(self) -> None:
        self._ulozit(
            datum_uznani=date(2025, 11, 10),
            zsu_stav=STAV_ANO,
            zsu_datum=date(2026, 6, 8),
            umrti_stav=STAV_ANO,
            umrti_datum=date(2026, 6, 18),
        )
        prehled = self._prehled()
        hodnoty = {radek[0]: radek[1] for radek in prehled.radky}
        self.assertEqual(hodnoty["Uznané případy nemocí souvisejících s prací"], "0")
        self.assertEqual(
            hodnoty["Případy s prokázaným ztížením společenského uplatnění"],
            "1",
        )
        self.assertEqual(hodnoty["Úmrtí v důsledku nemocí souvisejících s prací"], "1")
        rok_uznani = sestavit_prehled_nemoci(
            SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31)),
            rozhodny_den=self.dnes,
            profil=STANDARDNI_STATISTIKA,
        )
        hodnoty_uznani = {radek[0]: radek[1] for radek in rok_uznani.radky}
        self.assertEqual(hodnoty_uznani["Uznané případy nemocí souvisejících s prací"], "1")
        self.assertEqual(
            hodnoty_uznani["Případy s prokázaným ztížením společenského uplatnění"],
            "0",
        )

    def test_nasledek_az_po_rozhodnem_dni_se_nezapocte(self) -> None:
        ulozit_nemoc(
            datum_uznani=date(2026, 6, 15),
            rozhodny_den=date(2026, 6, 25),
            dpn_stav=STAV_ANO,
            obdobi_dpn=(ObdobiDpnNemoci(date(2026, 6, 10), None),),
            zsu_stav=STAV_ANO,
            zsu_datum=date(2026, 6, 22),
            umrti_stav=STAV_NE,
        )
        prehled = sestavit_prehled_nemoci(
            SledovaneObdobi(date(2026, 6, 1), date(2026, 6, 30)),
            rozhodny_den=date(2026, 6, 19),
            profil=STANDARDNI_STATISTIKA,
        )
        hodnoty = {radek[0]: radek for radek in prehled.radky}
        self.assertEqual(hodnoty["Uznané případy nemocí souvisejících s prací"][1], "1")
        self.assertEqual(
            hodnoty["Případy s prokázaným ztížením společenského uplatnění"][1],
            "0",
        )
        self.assertEqual(
            hodnoty["Případy s prokázaným ztížením společenského uplatnění"][2],
            "Neúplný",
        )
        self.assertEqual(hodnoty["Kalendářní dny DPN ve sledovaném období"][1], "10")
        self.assertEqual(hodnoty["Kalendářní dny DPN ve sledovaném období"][2], "Průběžný")

    def test_casovy_vyvoj_a_neuplny_mesic(self) -> None:
        self._ulozit(datum_uznani=date(2026, 6, 15))
        self._ulozit(datum_uznani=date(2026, 12, 10))
        self._ulozit(datum_uznani=date(2026, 12, 20), rozhodny_den=date(2026, 12, 20))
        vyvoj = sestavit_prehled_nemoci(
            SledovaneObdobi(date(2026, 1, 1), date(2026, 12, 31)),
            rozhodny_den=date(2026, 12, 19),
            profil=STANDARDNI_STATISTIKA,
            zobrazeni=ZOBRAZENI_VYVOJ,
            ukazatel=UKAZATEL_UZNANE,
        )
        self.assertEqual(vyvoj.body[-1].popisek, "Prosinec")
        self.assertEqual(vyvoj.body[-1].hodnota, 1)
        self.assertIn("19.12.2026", vyvoj.body[-1].doplnek)
        self.assertEqual(vyvoj.radky[-1][3], vyvoj.body[-1].doplnek)
        dny = sestavit_prehled_nemoci(
            SledovaneObdobi(date(2026, 6, 1), date(2026, 6, 30)),
            rozhodny_den=self.dnes,
            profil=STANDARDNI_STATISTIKA,
            zobrazeni=ZOBRAZENI_VYVOJ,
            ukazatel=UKAZATEL_DNY,
        )
        self.assertEqual(dny.body[0].hodnota, 0)
        mezirocni = sestavit_prehled_nemoci(
            SledovaneObdobi(date(2025, 1, 1), date(2026, 12, 19)),
            rozhodny_den=self.dnes,
            profil=STANDARDNI_STATISTIKA,
            zobrazeni=ZOBRAZENI_MEZIROCNI,
            ukazatel=UKAZATEL_UZNANE,
        )
        self.assertEqual([nazev for nazev, _body in mezirocni.rady], ["2025", "2026"])

    def test_evidence_ulozi_upravi_a_odstrani_pripad(self) -> None:
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.tabs.setCurrentIndex(ZALOZKY.index("Nemoci související s prací"))
        evidence = page.nemoci.evidence
        self.assertFalse(evidence.upravit_btn.isEnabled())
        self.assertFalse(evidence.odstranit_btn.isEnabled())
        evidence.novy()
        self.assertTrue(evidence.pridat_obdobi_btn.isEnabled())
        from PySide6.QtWidgets import QLabel

        texty = " ".join(label.text() for label in evidence.findChildren(QLabel))
        for zakazane in ("Jméno", "Osobní číslo", "Diagnóza", "Zdravotnická"):
            self.assertNotIn(zakazane, texty)
        self.assertEqual(
            [evidence.zsu_stav.itemText(index) for index in range(evidence.zsu_stav.count())],
            [STAV_NEZJISTENO, STAV_NE, STAV_ANO],
        )
        evidence.datum_uznani.setDate(QDate(2026, 6, 15))
        evidence.dpn_stav.setCurrentIndex(evidence.dpn_stav.findData(STAV_ANO))
        evidence._pridat_obdobi(date(2026, 6, 10), None)
        evidence.zsu_stav.setCurrentIndex(evidence.zsu_stav.findData(STAV_ANO))
        evidence.zsu_datum_zadat.setChecked(True)
        evidence.zsu_datum.setDate(QDate(2026, 6, 18))
        self.assertTrue(evidence.ulozit())
        self.assertEqual(len(nacti_nemoci()), 1)
        ulozena = nacti_nemoci()[0]
        self.assertEqual(ulozena.nemoc.dpn_stav, STAV_ANO)
        self.assertIsNone(ulozena.nemoc.obdobi_dpn[0].ukonceni)
        self.assertEqual(ulozena.nemoc.zsu_stav, STAV_ANO)
        evidence.tabulka.selectRow(0)
        evidence.upravit()
        evidence.umrti_stav.setCurrentIndex(evidence.umrti_stav.findData(STAV_NE))
        self.assertTrue(evidence.ulozit())
        self.assertEqual(nacti_nemoci()[0].nemoc.umrti_stav, STAV_NE)
        self.assertTrue(evidence.upravit_btn.isEnabled())
        self.assertTrue(evidence.odstranit_btn.isEnabled())
        from PySide6.QtWidgets import QMessageBox

        with patch(
            "moduly.statistiky.ui.nemoci_evidence.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            evidence.tabulka.selectRow(0)
            evidence.odstranit()
        self.assertEqual(nacti_nemoci(), ())
        page.deleteLater()

    def test_tabulka_evidence_ma_omezenou_vysku_a_vlastni_posuvnik(self) -> None:
        for den in range(1, 21):
            self._ulozit(datum_uznani=date(2026, 6, den))
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.tabs.setCurrentIndex(ZALOZKY.index("Nemoci související s prací"))
        page.nemoci.tabs.setCurrentIndex(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        evidence = page.nemoci.evidence
        self.assertEqual(evidence.tabulka.rowCount(), 20)
        self.assertEqual(evidence.tabulka.maximumHeight(), 250)
        self.assertLessEqual(evidence.tabulka.height(), 250)
        self.assertGreater(evidence.tabulka.verticalScrollBar().maximum(), 0)
        self.assertGreaterEqual(evidence.formular.y(), evidence.tabulka.y() + evidence.tabulka.height())
        self.assertLessEqual(
            evidence.formular.y() - (evidence.tabulka.y() + evidence.tabulka.height()),
            16,
        )
        scroll.deleteLater()
        page.deleteLater()

    def test_zalozka_oddeluje_prehled_a_graf(self) -> None:
        self._ulozit()
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 12, 19))
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Nemoci související s prací"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        panel = page.nemoci
        self.assertEqual(panel.tabs.tabText(0), "Statistický přehled")
        self.assertEqual(panel.tabs.tabText(1), "Evidence případů")
        self.assertFalse(panel.prehled.graf.isVisible())
        self.assertGreater(panel.prehled.tabulka.rowCount(), 0)
        self.assertEqual(
            [karta.nazev.text() for karta in panel.prehled.karty],
            ["Uznané případy", "Prokázané ZSU", "Kalendářní dny DPN", "Úmrtí"],
        )
        self.assertEqual(panel.prehled.karty[0].hodnota.text(), "1")
        self.assertIn("Úplný", panel.prehled.karty[0].stav.text())
        self.assertIn("podle data uznání", panel.prehled.stav.text())
        self.assertNotIn("podle data uznání", panel.prehled.karty[0].toolTip())
        self.assertEqual(
            panel.prehled.tabulka.item(0, 0).toolTip(),
            panel.prehled.tabulka.item(0, 0).text(),
        )
        page.zdroj.setCurrentIndex(page.zdroj.findData(REZIM_HISTORICKA))
        page.refresh()
        QApplication.processEvents()
        self.assertEqual(panel.prehled.tabulka.item(0, 1).text(), "1")
        panel.prehled.zobrazeni.setCurrentIndex(
            panel.prehled.zobrazeni.findData(ZOBRAZENI_VYVOJ)
        )
        QApplication.processEvents()
        self.assertTrue(panel.prehled.ukazatel.isVisible())
        self.assertTrue(panel.prehled.graf.isVisible())
        self.assertFalse(panel.prehled.karty[0].isVisible())
        self.assertLessEqual(panel.prehled.graf.maximumHeight(), 480)
        self.assertIn("Časový vývoj", panel.prehled.graf._nadpis)
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(panel.prehled.graf)
        QApplication.processEvents()
        self.assertIsNot(okno.graf, panel.prehled.graf)
        self.assertEqual(okno.ulozit_btn.text(), "Uložit jako PNG")
        self.assertEqual(okno.kopirovat_btn.text(), "Kopírovat do schránky")
        okno.close()
        scroll.deleteLater()
        page.deleteLater()
