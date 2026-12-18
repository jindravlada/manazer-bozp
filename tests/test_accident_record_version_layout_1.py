"""Rozložení evidence aktualizací a upozornění na starší právní režim."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSizePolicy,
)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-record-version-layout-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.database.session import get_session
    from core.widgets.nullable_date_edit import NullableDateEdit
    from moduly.kniha_urazu.modely.accident_record_version import (
        AccidentRecordVersion,
        DRUH_PRVOTNI,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import (
        NAHLED_BEZPECNOSTNI_VETA,
        SEKCE_ZAZNAMY,
        SKUPINA_NEMOCENSKE,
        SKUPINA_OHLASENI,
        SKUPINA_POJISTOVNA,
        UPOZORNENI_STARSI_PRAVNI_REZIM,
        BlokVerze,
        RozbalovaciBlok,
        blok_je_rozbaleny,
        text_upozorneni_starsiho_rezimu,
        vytvor_nahled,
        zahlavi_bloku,
    )


KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"


class RecordVersionLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_upozorneni_jen_u_urazu_pred_rokem_2026(self) -> None:
        self.assertEqual(
            text_upozorneni_starsiho_rezimu(date(2025, 12, 31)),
            UPOZORNENI_STARSI_PRAVNI_REZIM,
        )
        self.assertEqual(text_upozorneni_starsiho_rezimu(date(2026, 1, 1)), "")
        self.assertEqual(text_upozorneni_starsiho_rezimu(None), "")
        self.assertIn("nařízení vlády č. 201/2010 Sb.", UPOZORNENI_STARSI_PRAVNI_REZIM)
        self.assertIn("1. 1. 2026", UPOZORNENI_STARSI_PRAVNI_REZIM)

    def test_zahlavi_a_vychozi_sbaleni(self) -> None:
        neodeslana = BlokVerze(1, "neodeslana", date(2026, 3, 16), 0, 5)
        odeslana = BlokVerze(1, "odeslana", datetime(2026, 3, 16, 9, 15), 2, 5)
        splnena = BlokVerze(2, "splnena", date(2026, 4, 2), 5, 5)
        zrusena = BlokVerze(3, "zrusena", date(2026, 4, 8), 0, 5)
        presunuta = BlokVerze(4, "presunuta", None, 1, 5)
        prvotni = BlokVerze(
            0,
            "splnena",
            date(2026, 3, 2),
            4,
            4,
            druh=DRUH_PRVOTNI,
        )

        self.assertEqual(
            zahlavi_bloku(odeslana),
            "Aktualizace č. 1 · Založeno 16. 3. 2026 · Odesláno · 2/5",
        )
        self.assertEqual(
            zahlavi_bloku(prvotni),
            "Prvotní záznam · Založeno 2. 3. 2026 · Splněno · 4/4",
        )
        self.assertEqual(
            zahlavi_bloku(presunuta),
            "Aktualizace č. 4 · Založeno — · Přesunuto · 1/5",
        )
        self.assertTrue(blok_je_rozbaleny(neodeslana))
        self.assertTrue(blok_je_rozbaleny(odeslana))
        self.assertFalse(blok_je_rozbaleny(splnena))
        self.assertFalse(blok_je_rozbaleny(zrusena))
        self.assertFalse(blok_je_rozbaleny(presunuta))
        self.assertFalse(blok_je_rozbaleny(prvotni))

    def test_rozbalovaci_zahlavi_ma_sipku_a_sbaleny_obsah_nezabira_misto(self) -> None:
        blok = RozbalovaciBlok(
            oznaceni="Aktualizace č. 1",
            stav="Odesláno",
            druh="progress",
            rozbaleny=True,
            podrobnosti="Založeno 16. 3. 2026 · 2/5",
        )
        blok.pridej(QLabel("formulář"))
        self.assertEqual(blok.oznaceni(), "Aktualizace č. 1")
        self.assertIn("Založeno 16. 3. 2026 · 2/5", blok.text_zahlavi())
        self.assertEqual(blok.odznak.text(), "Odesláno")
        self.assertIn("#ffe0b2", blok.odznak.styleSheet())
        self.assertEqual(blok._sipka.text(), "▼")
        self.assertEqual(blok.zahlavi.findChildren(QCheckBox), [])
        blok.zahlavi.kliknuto.emit()
        self.assertFalse(blok.je_rozbaleny())
        self.assertEqual(blok._sipka.text(), "▶")
        self.assertFalse(blok.obsah.isVisible())
        self.assertEqual(blok.obsah.maximumHeight(), 0)

    def test_nahled_je_dialog_administrace_se_skutecnymi_formulari(self) -> None:
        pred = self._pocet_verzi()
        okno = vytvor_nahled()
        self.assertIsInstance(okno, SetreniDialog)
        self.assertTrue(okno.windowTitle().startswith("Administrace úrazu"))
        texty = [label.text() for label in okno.findChildren(QLabel)]
        self.assertTrue(okno._vyvojovy_nahled)
        self.assertIn(NAHLED_BEZPECNOSTNI_VETA, texty)
        self.assertIn(SEKCE_ZAZNAMY, texty)
        self.assertEqual(okno.admin_setreni_funkce.text(), "technik BOZP")
        oznaceni = [blok.oznaceni() for blok in okno.nahled_bloky]
        self.assertEqual(
            oznaceni[:3],
            [SKUPINA_OHLASENI, SKUPINA_POJISTOVNA, SKUPINA_NEMOCENSKE],
        )
        self.assertEqual(oznaceni[3:], ["Prvotní záznam"])
        self.assertFalse(any(nazev.startswith("Aktualizace č.") for nazev in oznaceni))
        podle_nazvu = {blok.oznaceni(): blok for blok in okno.nahled_bloky}
        prvotni = podle_nazvu["Prvotní záznam"]
        self.assertTrue(prvotni.je_rozbaleny())
        self.assertEqual(prvotni.odznak.text(), "Odesláno")
        self.assertIn("Založeno", prvotni.text_zahlavi())
        self.assertIn("/", prvotni.text_zahlavi())
        self.assertTrue(prvotni.obsah.findChildren(NullableDateEdit))
        self.assertTrue(prvotni.obsah.findChildren(QLineEdit))
        self.assertTrue(
            any(
                label.text() == "✔ Odesláno / předáno" and "background:" in label.styleSheet()
                for label in prvotni.obsah.findChildren(QLabel)
            )
        )
        self.assertEqual(prvotni.zahlavi.findChildren(QCheckBox), [])
        self.assertTrue(
            any(
                not pole.calendar_button.isHidden()
                for pole in prvotni.obsah.findChildren(NullableDateEdit)
            )
        )
        tlacitko = okno.findChildren(QPushButton, "AddRecordUpdateButton")
        self.assertEqual(len(tlacitko), 1)
        self.assertEqual(tlacitko[0].text(), "+ Přidat aktualizaci")
        self.assertEqual(
            tlacitko[0].sizePolicy().horizontalPolicy(),
            QSizePolicy.Policy.Fixed,
        )
        self.assertFalse(tlacitko[0].isHidden())
        self.assertEqual(okno._tlacitko_potvrdit_navrh.text(), "Přidat")
        self.assertEqual(okno._tlacitko_storno_navrh.text(), "Storno")
        self.assertTrue(okno._navrh_formular.isHidden())
        okno.show()
        self._app.processEvents()
        self.assertGreater(tlacitko[0].width(), 0)
        self.assertLess(tlacitko[0].width(), okno.width() // 2)
        self.assertTrue(prvotni.obsah.property("recordBlockBody"))
        self.assertGreaterEqual(prvotni.obsah.layout().contentsMargins().left(), 8)
        self._over_sirku_a_prilepene_zahlavi(okno, prvotni)
        okno.close()
        self.assertEqual(self._pocet_verzi(), pred)

    def test_ziva_zalozka_ponecha_dosavadni_skupiny(self) -> None:
        starsi = self._zaloz(date(2025, 11, 3), "Starší úraz")
        novy = self._zaloz(date(2026, 3, 2), "Nový úraz")
        bez_data = self._zaloz(date(2026, 2, 2), "Úraz bez data")
        self._smaz_datum(bez_data.id)
        json_pred = {
            accident.id: self._json(accident.id)
            for accident in (starsi, novy, bez_data)
        }

        with self._bez_nastaveni():
            dialog_starsi = SetreniDialog(accident=starsi)
            dialog_novy = SetreniDialog(accident=novy)
            dialog_bez_data = SetreniDialog(accident=bez_data)

        self.assertEqual(dialog_starsi.starsi_rezim_upozorneni.text(), UPOZORNENI_STARSI_PRAVNI_REZIM)
        self.assertFalse(dialog_starsi.starsi_rezim_upozorneni.isHidden())
        self.assertEqual(dialog_novy.starsi_rezim_upozorneni.text(), "")
        self.assertTrue(dialog_novy.starsi_rezim_upozorneni.isHidden())
        self.assertEqual(dialog_bez_data.starsi_rezim_upozorneni.text(), "")
        for dialog in (dialog_starsi, dialog_novy, dialog_bez_data):
            self.assertFalse(dialog._vyvojovy_nahled)
            self.assertEqual(dialog.findChildren(RozbalovaciBlok), [])
            texty = [label.text() for label in dialog.findChildren(QLabel)]
            self.assertNotIn(SEKCE_ZAZNAMY, texty)
            self.assertNotIn(NAHLED_BEZPECNOSTNI_VETA, texty)
        for dialog in (dialog_starsi, dialog_novy):
            self.assertTrue(
                any(
                    box.title() == "ZÁZNAM O PRACOVNÍM ÚRAZU"
                    for box in dialog.findChildren(QGroupBox)
                )
            )
        dialog_starsi.show()
        self._app.processEvents()
        self.assertTrue(dialog_starsi.starsi_rezim_upozorneni.isVisible())
        dialog_starsi.close()
        dialog_novy.show()
        dialog_novy.resize(1100, 720)
        self._app.processEvents()
        self._obsah_scrollu_odpovida_napovede(dialog_novy._ohlaseni_scroll)
        self._konec_obsahu_je_ve_viewportu(dialog_novy._ohlaseni_scroll)
        dialog_novy.close()
        for accident in (starsi, novy, bez_data):
            self.assertEqual(self._pocet_verzi(accident.id), 0)
            self.assertEqual(self._json(accident.id), json_pred[accident.id])

    def _over_sirku_a_prilepene_zahlavi(self, okno, aktualizace) -> None:
        from PySide6.QtCore import QPoint

        from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import PrilepeneZahlavi

        scroll = okno._ohlaseni_scroll
        for sirka, vyska in ((960, 700), (1100, 720)):
            okno.showNormal()
            okno.resize(sirka, vyska)
            self._app.processEvents()
            self.assertEqual(
                scroll.horizontalScrollBar().maximum(),
                0,
                f"vodorovný posuv při {sirka}×{vyska}",
            )
        for radio in aktualizace.obsah.findChildren(QRadioButton):
            pravy_okraj = radio.mapTo(aktualizace.obsah, radio.rect().bottomRight()).x()
            self.assertLessEqual(pravy_okraj, aktualizace.obsah.width())
        obraz = aktualizace.obsah.grab()
        self.assertFalse(obraz.isNull())
        barva = obraz.toImage().pixelColor(1, obraz.height() // 2)
        self.assertEqual(barva.name(), "#b7c3d0")

        okno.showMaximized()
        self._app.processEvents()
        if okno.width() < 1400:
            okno.resize(1600, 900)
            self._app.processEvents()
        self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)

        okno.showNormal()
        okno.resize(1100, 720)
        self._app.processEvents()
        prilepene = scroll.viewport().findChildren(PrilepeneZahlavi)
        self.assertEqual(len(prilepene), 1)
        zahlavi = prilepene[0]
        self.assertFalse(zahlavi.isVisible())
        top = aktualizace.mapTo(scroll.widget(), QPoint(0, 0)).y()
        scroll.verticalScrollBar().setValue(top + aktualizace.zahlavi.height() + 30)
        self._app.processEvents()
        self.assertTrue(zahlavi.isVisible())
        self.assertIn("Prvotní záznam", zahlavi._nadpis.text())
        self.assertIn("Založeno", zahlavi._nadpis.text())
        self.assertEqual(zahlavi._odznak.text(), aktualizace.odznak.text())

    def test_rozbaleni_oddilu_necha_posledni_prvek_na_konci_posuvniku(self) -> None:
        okno = vytvor_nahled()
        self.addCleanup(okno.close)
        okno.show()
        okno.resize(1100, 720)
        self._app.processEvents()
        cssz = next(blok for blok in okno.nahled_bloky if blok.oznaceni().startswith("ČSSZ"))
        prvotni = next(blok for blok in okno.nahled_bloky if blok.oznaceni() == "Prvotní záznam")
        scroll = okno._ohlaseni_scroll
        ulozit = next(
            tlacitko
            for tlacitko in okno.findChildren(QPushButton)
            if tlacitko.text() == "Uložit"
        )
        from PySide6.QtCore import QPoint

        self.assertFalse(scroll.widget().isAncestorOf(ulozit))
        self.assertGreater(
            ulozit.mapTo(okno, QPoint(0, 0)).y(),
            scroll.mapTo(okno, QPoint(0, scroll.height() - 1)).y(),
        )

        lista = scroll.verticalScrollBar()
        lista.setValue(lista.maximum())
        self._app.processEvents()
        cssz.nastav_rozbaleni(False)
        self._app.processEvents()
        self._app.processEvents()
        cssz.nastav_rozbaleni(True)
        self._app.processEvents()
        self._app.processEvents()
        self._obsah_scrollu_odpovida_napovede(scroll)
        self._blok_neni_usezen(prvotni)
        self._blok_neni_usezen(cssz)
        self._posledni_prvek_lze_doscrollovat(scroll, cssz)
        self._posledni_prvek_je_ve_viewportu(scroll, prvotni)

        prvotni.nastav_rozbaleni(False)
        self._app.processEvents()
        self._app.processEvents()
        lista.setValue(lista.maximum())
        prvotni.nastav_rozbaleni(True)
        self._app.processEvents()
        self._app.processEvents()
        self._obsah_scrollu_odpovida_napovede(scroll)
        self._blok_neni_usezen(prvotni)
        self._posledni_prvek_je_ve_viewportu(scroll, prvotni)

    def test_jiny_druh_urazu_ma_po_obnove_dostupny_konec_formulare(self) -> None:
        with self._bez_nastaveni():
            smrtelny = accident_service.create_accident(
                jmeno_prijmeni="Smrtelný úraz",
                accident_date=date(2026, 4, 1),
                druh_urazu="smrtelný pracovní úraz",
            )
            bez_dpn = accident_service.create_accident(
                jmeno_prijmeni="Úraz bez neschopnosti",
                accident_date=date(2026, 4, 2),
                druh_urazu="Bez pracovní neschopnosti",
            )
            dialog_smrtelny = SetreniDialog(accident=smrtelny, nahled_rozlozeni=True)
            dialog_bez = SetreniDialog(accident=bez_dpn, nahled_rozlozeni=True)
        for dialog in (dialog_smrtelny, dialog_bez):
            self.addCleanup(dialog.close)
            dialog.show()
            dialog.resize(1100, 720)
            self._app.processEvents()
            self.assertTrue(dialog.nahled_bloky)
            for blok in dialog.nahled_bloky:
                blok.nastav_rozbaleni(False)
            self._app.processEvents()
            self._app.processEvents()
            for blok in dialog.nahled_bloky:
                blok.nastav_rozbaleni(True)
            self._app.processEvents()
            self._app.processEvents()
            scroll = dialog._ohlaseni_scroll
            self._obsah_scrollu_odpovida_napovede(scroll)
            for blok in dialog.nahled_bloky:
                self._blok_neni_usezen(blok)
                if blok.obsah.layout().count():
                    self._posledni_prvek_lze_doscrollovat(scroll, blok)
            self._konec_obsahu_je_ve_viewportu(scroll)

    def _obsah_scrollu_odpovida_napovede(self, scroll) -> None:
        obsah = scroll.widget()
        self.assertGreaterEqual(
            obsah.height(),
            obsah.heightForWidth(max(obsah.width(), 1)),
        )

    def _blok_neni_usezen(self, blok) -> None:
        self.assertGreaterEqual(
            blok.height(),
            blok.heightForWidth(max(blok.width(), 1)),
        )

    def _konec_obsahu_je_ve_viewportu(self, scroll) -> None:
        from PySide6.QtCore import QPoint

        obsah = scroll.widget()
        posledni = None
        rozlozeni = obsah.layout()
        for index in range(rozlozeni.count()):
            widget = rozlozeni.itemAt(index).widget()
            if widget is not None and not widget.isHidden():
                posledni = widget
        self.assertIsNotNone(posledni)
        lista = scroll.verticalScrollBar()
        lista.setValue(lista.maximum())
        self._app.processEvents()
        viewport = scroll.viewport()
        ve_viewportu = posledni.mapTo(viewport, QPoint(0, posledni.height() - 1)).y()
        self.assertGreaterEqual(ve_viewportu, 0)
        self.assertLessEqual(ve_viewportu, viewport.height() - 1)

    def _posledni_prvek_lze_doscrollovat(self, scroll, blok) -> None:
        from PySide6.QtCore import QPoint

        posledni = self._posledni_viditelny_prvek(blok)
        if posledni is None:
            return
        obsah = scroll.widget()
        viewport = scroll.viewport()
        spodni_okraj = posledni.mapTo(obsah, QPoint(0, posledni.height() - 1)).y()
        self.assertLessEqual(spodni_okraj, obsah.height() - 1)
        lista = scroll.verticalScrollBar()
        cil = max(0, spodni_okraj - viewport.height() + 1)
        self.assertLessEqual(cil, lista.maximum())
        lista.setValue(cil)
        self._app.processEvents()
        ve_viewportu = posledni.mapTo(viewport, QPoint(0, posledni.height() - 1)).y()
        self.assertGreaterEqual(ve_viewportu, 0)
        self.assertLessEqual(ve_viewportu, viewport.height() - 1)

    def _posledni_viditelny_prvek(self, blok):
        posledni = None
        rozlozeni = blok.obsah.layout()
        for index in range(rozlozeni.count()):
            widget = rozlozeni.itemAt(index).widget()
            if widget is not None and not widget.isHidden():
                posledni = widget
        return posledni

    def _posledni_prvek_je_ve_viewportu(self, scroll, blok) -> None:
        from PySide6.QtCore import QPoint

        posledni = None
        rozlozeni = blok.obsah.layout()
        for index in range(rozlozeni.count()):
            widget = rozlozeni.itemAt(index).widget()
            if widget is not None and not widget.isHidden():
                posledni = widget
        self.assertIsNotNone(posledni)
        obsah = scroll.widget()
        spodni_okraj = posledni.mapTo(obsah, QPoint(0, posledni.height() - 1)).y()
        self.assertLessEqual(spodni_okraj, obsah.height() - 1)
        lista = scroll.verticalScrollBar()
        lista.setValue(lista.maximum())
        self._app.processEvents()
        viewport = scroll.viewport()
        ve_viewportu = posledni.mapTo(viewport, QPoint(0, posledni.height() - 1)).y()
        self.assertGreaterEqual(ve_viewportu, 0)
        self.assertLessEqual(ve_viewportu, viewport.height() - 1)

    def _zaloz(self, accident_date: date, name: str):
        with self._bez_nastaveni():
            return accident_service.create_accident(
                jmeno_prijmeni=name,
                accident_date=accident_date,
                druh_urazu=KIND_OVER_3,
                dpn_od=accident_date,
                dpn_do=date(accident_date.year, accident_date.month, min(accident_date.day + 10, 28)),
            )

    def _smaz_datum(self, accident_id: int) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        session = get_session()
        try:
            accident = session.get(Accident, accident_id)
            assert accident is not None
            accident.accident_date = None
            session.commit()
        finally:
            session.close()

    def _json(self, accident_id: int) -> str:
        investigation = investigation_service.get_or_create(accident_id)
        return getattr(investigation, "zajisteni_dukazu_json", "") or ""

    def _pocet_verzi(self, accident_id: int | None = None) -> int:
        session = get_session()
        try:
            dotaz = session.query(AccidentRecordVersion)
            if accident_id is not None:
                dotaz = dotaz.filter(AccidentRecordVersion.accident_id == accident_id)
            return dotaz.count()
        finally:
            session.close()

    def _bez_nastaveni(self):
        return patch.multiple(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
            employer_union_organization_active=lambda: False,
            employer_bozp_representative_active=lambda: False,
        )


if __name__ == "__main__":
    unittest.main()
