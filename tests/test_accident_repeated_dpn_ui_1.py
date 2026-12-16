"""Editor opakovaných DPN. Test běží v dočasném domovském adresáři."""

from __future__ import annotations

import importlib
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QSizePolicy

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-repeated-dpn-ui-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.sluzby.accident_episode_service import CHYBA_DPN_PREKRYV
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
    from moduly.kniha_urazu.ui.kniha_urazu_page import KnihaUrazuPage
    from moduly.kniha_urazu.ui.tabs.tab_opakovane_dpn import TAB_OPAKOVANE_DPN

KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_PROMPT = "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close"
_INFO = "moduly.kniha_urazu.ui.accident_dialog._exec_message_box"
_SAVE_WARNING = "moduly.kniha_urazu.ui.accident_dialog.QMessageBox.warning"
_TAB_WARNING = "moduly.kniha_urazu.ui.tabs.tab_opakovane_dpn.QMessageBox.warning"


class OpakovaneDpnUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        from core.database.session import get_session
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.accident_dpn_evidence import (
            AccidentDpnCareReturn,
            AccidentDpnRecordUpdate,
        )
        from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod
        from moduly.kniha_urazu.modely.accident_hospitalization import (
            AccidentHospitalization,
        )
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
        from moduly.ukoly.modely.task import Task

        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(AccidentDpnRecordUpdate))
            session.execute(delete(AccidentDpnCareReturn))
            session.execute(delete(AccidentDpnPeriod))
            session.execute(delete(AccidentHospitalization))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()

    def _open_new(self) -> AccidentDialog:
        page = KnihaUrazuPage()
        dialog = AccidentDialog(on_persist=page._persist_new_accident)
        dialog.show()
        self.app.processEvents()
        return dialog

    def _open_existing(self, accident) -> AccidentDialog:
        accident_id = accident.id

        def persist(data: dict) -> bool:
            return accident_service.update_accident(accident_id, **data) is not None

        dialog = AccidentDialog(accident=accident, on_persist=persist)
        dialog.show()
        self.app.processEvents()
        return dialog

    def _close(self, dialog: AccidentDialog) -> None:
        dialog._closing = True
        dialog.close()
        dialog.deleteLater()
        self.app.processEvents()

    def _fill(self, dialog: AccidentDialog) -> None:
        podatel = dialog.tab_podatel_widget
        podatel.zapisovatel.setEditText("Eva Malá")
        podatel.vrchni_dozor_oip.setChecked(True)
        podatel.datum_zapisu.set_date_value(date(2026, 1, 2))

        employee = dialog.tab_zamestnanec_widget
        employee.jmeno_prijmeni.setText("Jan Novák")
        employee.pohlavi_muz.setChecked(True)
        employee.datum_narozeni.set_date_value(date(1990, 1, 1))
        employee.adresa_pobytu.setPlainText("Ulice 1, Praha")
        employee.zdravotni_pojistovna.set_value("VZP")
        employee.vztah_k_zamestnavateli.set_value("pracovní poměr")
        employee.den_vzniku_pravniho_vztahu.set_date_value(date(2020, 1, 1))
        employee.druh_vykonavane_prace.set_value("zámečník")

        uraz = dialog.tab_uraz_widget
        uraz.druh_urazu.set_value(KIND_OVER_3)
        uraz.accident_date.set_date_iso(date(2026, 1, 1).isoformat())
        uraz.accident_time.setText("10:00")
        uraz.druh_zraneni.set_value("odřenina")
        uraz.zranena_cast_tela.set_value("Levé zápěstí")
        uraz.cinnost_pri_urazu.set_value("údržba")
        uraz.misto_urazu.setPlainText("dílna")
        uraz.popis_urazoveho_deje.setPlainText("Pád z žebříku")
        uraz.dpn_od.set_date_value(date(2026, 1, 1))
        uraz.dpn_do.set_date_value(date(2026, 1, 10))

        workplace = dialog.tab_pracoviste_widget
        workplace.workplace.set_workplace(None, "Dílna")
        workplace.charakteristika_pracoviste.set_value("výroba")
        workplace.zdroj_urazu.set_value("žebřík")
        workplace.pricina_urazu.set_value("pád")
        workplace.uraz_pracoviste_zamestnavatele_ano.setChecked(True)

        dalsi = dialog.tab_dalsi_widget
        dalsi.kontrola_alkohol_ne.setChecked(True)
        dalsi.porusene_predpisy.setPlainText("nebyl porušen")
        dalsi.opatreni.setPlainText("Kontrola žebříků")

        svedci = dialog.tab_svedci_widget
        svedci.vyjadreni_svedku.setPlainText("bez výhrad")
        svedci.vyjadreni_oo.setPlainText("seznámen")
        svedci.zapsal_jmeno.setEditText("Vedoucí směny")
        svedci.zapsal_pracovni_zarazeni.setText("mistr")

    def _bypass(self, dialog: AccidentDialog) -> None:
        for tab in (
            dialog.tab_podatel_widget,
            dialog.tab_zamestnanec_widget,
            dialog.tab_uraz_widget,
            dialog.tab_pracoviste_widget,
            dialog.tab_dalsi_widget,
            dialog.tab_svedci_widget,
        ):
            if hasattr(tab, "validate"):
                tab.validate = MagicMock(return_value=[])

    def _save(self, dialog: AccidentDialog) -> list[QMessageBox]:
        shown: list[QMessageBox] = []

        def _exec(box: QMessageBox) -> int:
            shown.append(box)
            return int(QMessageBox.StandardButton.Ok)

        with patch(_INFO, side_effect=_exec):
            dialog._editor.save_button.click()
        return shown

    def test_zalozka_a_tlacitko_se_ridi_navrhem(self) -> None:
        dialog = self._open_new()
        try:
            uraz = dialog.tab_uraz_widget
            tlacitko = uraz.pridat_dalsi_dpn_button
            self.assertEqual(tlacitko.text(), "Přidat další DPN")
            self.assertEqual(
                tlacitko.sizePolicy().horizontalPolicy(),
                QSizePolicy.Policy.Fixed,
            )
            akce = uraz.dpn_akce_row.layout()
            self.assertEqual(akce.indexOf(tlacitko), 0)
            self.assertGreater(akce.indexOf(uraz.stav_hospitalizace), 0)
            self.assertEqual(uraz.stav_hospitalizace.currentText(), "Nezjištěno")
            self.assertTrue(
                any(
                    akce.itemAt(index).spacerItem() is not None
                    for index in range(akce.count())
                )
            )
            self.assertIn("Délka prvotní DPN", uraz.dpn_duration_label.text())
            self.assertNotIn("Pracovní neschopnost celkem", uraz.dpn_duration_label.text())
            self.assertFalse(uraz.dpn_celkem_label.isVisible())
            self.assertFalse(tlacitko.isEnabled())
            self.assertFalse(dialog.tabs.isTabVisible(dialog._opakovane_index))
            self.assertEqual(dialog.tabs.tabText(dialog.tabs.count() - 1), "Po ukončení DPN")

            dialog.tab_uraz_widget.dpn_od.set_date_value(date(2026, 1, 1))
            self.assertFalse(tlacitko.isEnabled())
            dialog.tab_uraz_widget.dpn_do.set_date_value(date(2026, 1, 10))
            self.assertTrue(tlacitko.isEnabled())

            tlacitko.click()
            self.assertTrue(dialog.tabs.isTabVisible(dialog._opakovane_index))
            self.assertEqual(dialog.tabs.tabText(dialog.tabs.currentIndex()), TAB_OPAKOVANE_DPN)
            self.assertFalse(tlacitko.isEnabled())

            dialog.tab_opakovane_dpn.zrusit_button.click()
            self.assertFalse(dialog.tabs.isTabVisible(dialog._opakovane_index))
            self.assertEqual(dialog.tabs.tabText(dialog.tabs.currentIndex()), "Údaje o úrazu")
            self.assertTrue(tlacitko.isEnabled())
        finally:
            self._close(dialog)

    def test_pridani_uprava_a_odstraneni_posledniho_obdobi(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            self._pridej(dialog, date(2026, 1, 20), date(2026, 1, 25))
            tab = dialog.tab_opakovane_dpn
            self.assertEqual(tab.table.rowCount(), 2)
            self.assertEqual(tab.table.item(0, 0).text(), "Prvotní")
            self.assertTrue(tab.table.item(0, 0).font().bold())
            self.assertEqual(tab.table.item(0, 3).text(), "10")
            self.assertEqual(tab.table.item(0, 4).text(), "Ukončeno")
            self.assertEqual(tab.table.item(1, 0).text(), "Opakovaná")
            self.assertFalse(tab.table.item(1, 0).font().bold())
            self.assertEqual(tab.table.item(1, 1).text(), "20.01.2026")
            self.assertEqual(tab.table.item(1, 3).text(), "6")
            self.assertEqual(tab.table.item(1, 4).text(), "Ukončeno")
            self.assertIn("16", tab.celkem_label.text())
            self.assertTrue(tab.celkem_label.font().bold())
            uraz = dialog.tab_uraz_widget
            for index in range(dialog.tabs.count()):
                if dialog.tabs.tabText(index) == "Údaje o úrazu":
                    dialog.tabs.setCurrentIndex(index)
                    break
            self.app.processEvents()
            self.assertEqual(uraz.dpn_duration_label.text(), "Délka prvotní DPN: 10 dní")
            self.assertTrue(uraz.dpn_celkem_label.isVisible())
            self.assertTrue(uraz.dpn_celkem_label.font().bold())
            self.assertEqual(uraz.dpn_celkem_label.text(), "DPN celkem: 16 dní")
            for column in (1, 2, 3):
                self.assertEqual(
                    tab.table.item(1, column).textAlignment(),
                    Qt.AlignmentFlag.AlignCenter,
                )

            tab.table.selectRow(1)
            tab.upravit_button.click()
            tab.form_do.set_date_value(date(2026, 1, 22))
            tab.potvrdit_button.click()
            self.assertEqual(tab.table.item(1, 2).text(), "22.01.2026")
            self.assertEqual(tab.table.item(1, 3).text(), "3")
            self.assertEqual(uraz.dpn_celkem_label.text(), "DPN celkem: 13 dní")
            uraz.dpn_do.set_date_value(date(2026, 1, 8))
            self.assertEqual(uraz.dpn_duration_label.text(), "Délka prvotní DPN: 8 dní")
            self.assertEqual(uraz.dpn_celkem_label.text(), "DPN celkem: 11 dní")

            tab.table.selectRow(0)
            self.assertFalse(tab.upravit_button.isEnabled())
            self.assertFalse(tab.odstranit_button.isEnabled())
            tab.table.selectRow(1)
            tab.odstranit_button.click()
            self.assertFalse(dialog.tabs.isTabVisible(dialog._opakovane_index))
            self.assertEqual(tab.export_navrhu(), [])
            self.assertFalse(uraz.dpn_celkem_label.isVisible())
            self.assertEqual(uraz.dpn_duration_label.text(), "Délka prvotní DPN: 8 dní")
        finally:
            self._close(dialog)

    def test_sloupce_se_prizpusobi_oknu_a_zahlavi_zustane_citelne(self) -> None:
        dialog = self._open_new()
        try:
            dialog.resize(1200, 800)
            dialog.tabs.setTabVisible(dialog._opakovane_index, True)
            dialog.tabs.setCurrentIndex(dialog._opakovane_index)
            tab = dialog.tab_opakovane_dpn
            tab.table.setMinimumWidth(1100)
            self.app.processEvents()
            tab._rozloz_sloupce()
            viewport = tab.table.viewport().width()
            self.assertGreaterEqual(viewport, 1000)
            sirky = [tab.table.columnWidth(column) for column in range(5)]
            self.assertEqual(sum(sirky), viewport)
            for sirka, podil in zip(sirky, (20, 20, 20, 25, 15), strict=True):
                self.assertAlmostEqual(sirka / viewport, podil / 100, delta=0.02)
            metrika = tab.table.horizontalHeader().fontMetrics()
            for column, sirka in enumerate(sirky):
                text = tab.table.horizontalHeaderItem(column).text()
                self.assertGreaterEqual(sirka, metrika.horizontalAdvance(text))

            tab.table.setMinimumWidth(640)
            dialog.resize(760, 600)
            self.app.processEvents()
            tab._rozloz_sloupce()
            uzsi = [tab.table.columnWidth(column) for column in range(5)]
            self.assertLess(sum(uzsi), sum(sirky))
            for column, sirka in enumerate(uzsi):
                text = tab.table.horizontalHeaderItem(column).text()
                self.assertGreaterEqual(sirka, metrika.horizontalAdvance(text))
        finally:
            self._close(dialog)

    def test_chybny_navrh_zustava_ve_formulari(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.pridat_dalsi_dpn_button.click()
            tab = dialog.tab_opakovane_dpn
            tab.form_od.set_date_value(date(2026, 1, 5))
            tab.form_do.set_date_value(date(2026, 1, 8))
            with patch(_TAB_WARNING) as warning:
                tab.potvrdit_button.click()
            warning.assert_called_once()
            self.assertIn(CHYBA_DPN_PREKRYV, warning.call_args.args[2])
            self.assertEqual(tab.export_navrhu(), [])
            self.assertTrue(tab.ma_zobrazit_zalozku())
            self.assertEqual(tab.form_od.get_date(), date(2026, 1, 5))
        finally:
            self._close(dialog)

    def test_probihajici_dpn_a_nedostupne_dalsi_pridani(self) -> None:
        dnes = date.today()
        opakovane_od = dnes - timedelta(days=2)
        dpn_do = opakovane_od - timedelta(days=5)
        dpn_od = dpn_do - timedelta(days=4)
        saved = accident_service.create_accident(
            year=dnes.year,
            jmeno_prijmeni="Jan Novák",
            druh_urazu=KIND_OVER_3,
            accident_date=dpn_od,
            dpn_od=dpn_od,
            dpn_do=dpn_do,
            opakovane_dpn=[
                {
                    "period_id": None,
                    "zahajeni": opakovane_od,
                    "ukonceni": None,
                }
            ],
        )
        dialog = self._open_existing(saved)
        try:
            tab = dialog.tab_opakovane_dpn
            self.assertTrue(dialog.tabs.isTabVisible(dialog._opakovane_index))
            self.assertEqual(tab.table.item(1, 2).text(), "—")
            self.assertEqual(tab.table.item(1, 4).text(), "Probíhá")
            self.assertEqual(tab.table.item(1, 3).text(), "3")
            self.assertFalse(dialog.tab_uraz_widget.pridat_dalsi_dpn_button.isEnabled())
            self.assertIn(dnes.strftime("%d.%m.%Y"), tab.celkem_label.text())
        finally:
            self._close(dialog)

    def test_ulozeni_a_znovuotevreni(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            self._pridej(dialog, date(2026, 1, 20), date(2026, 1, 25))
            shown = self._save(dialog)
            self.assertEqual(shown[0].text(), "Změny byly úspěšně uloženy.")
            accident_id = int(dialog.accident.id)
            self.assertEqual(len(self._obdobi(accident_id)), 1)
            self.assertFalse(dialog._is_dirty())
        finally:
            self._close(dialog)

        stored = accident_service.get_by_id(accident_id)
        znovu = self._open_existing(stored)
        try:
            tab = znovu.tab_opakovane_dpn
            self.assertTrue(znovu.tabs.isTabVisible(znovu._opakovane_index))
            self.assertEqual(tab.table.item(1, 1).text(), "20.01.2026")
            self.assertEqual(tab.export_navrhu()[0]["period_id"], self._obdobi(accident_id)[0][0])
        finally:
            self._close(znovu)

    def test_opakovane_ulozeni_v_editoru_nezaklada_duplicitu(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            self._pridej(dialog, date(2026, 1, 20), date(2026, 1, 25))
            self._save(dialog)
            accident_id = int(dialog.accident.id)
            period_id = dialog.tab_opakovane_dpn.export_navrhu()[0]["period_id"]
            self._save(dialog)
            self.assertEqual(self._obdobi(accident_id), [(period_id, 1, "2026-01-20", "2026-01-25")])

            dialog.tab_uraz_widget.popis_urazoveho_deje.setPlainText("Doplněný popis")
            self._save(dialog)
            self.assertEqual(self._obdobi(accident_id)[0][0], period_id)
            self.assertEqual(len(self._obdobi(accident_id)), 1)
        finally:
            self._close(dialog)

    def test_ulozeni_s_otevrenym_formularem_zaradi_obdobi(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.pridat_dalsi_dpn_button.click()
            tab = dialog.tab_opakovane_dpn
            tab.form_od.set_date_value(date(2026, 1, 20))
            tab.form_do.set_date_value(date(2026, 1, 25))
            self._save(dialog)
            accident_id = int(dialog.accident.id)
            self.assertEqual(self._obdobi(accident_id)[0][2], "2026-01-20")
            self.assertEqual(self._obdobi(accident_id)[0][3], "2026-01-25")
            self.assertFalse(tab.stav_formulare()["otevren"])
            self.assertEqual(len(tab.export_navrhu()), 1)
            self.assertIsNotNone(tab.export_navrhu()[0]["period_id"])
        finally:
            self._close(dialog)

    def test_neplatny_otevreny_formular_zastavi_ulozeni(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.pridat_dalsi_dpn_button.click()
            tab = dialog.tab_opakovane_dpn
            tab.form_od.set_date_value(date(2026, 1, 5))
            tab.form_do.set_date_value(date(2026, 1, 8))
            with patch(_TAB_WARNING) as warning:
                dialog._editor.save_button.click()
            self.assertIn(CHYBA_DPN_PREKRYV, warning.call_args.args[2])
            self.assertEqual(tab.form_od.get_date(), date(2026, 1, 5))
            self.assertEqual(tab.form_do.get_date(), date(2026, 1, 8))
            self.assertTrue(tab.stav_formulare()["otevren"])
            self.assertEqual(accident_service.get_all(), [])
        finally:
            self._close(dialog)

    def test_zahozeni_neulozi_navrh(self) -> None:
        dialog = self._open_new()
        self._fill(dialog)
        self._pridej(dialog, date(2026, 1, 20), date(2026, 1, 25))
        with patch(_PROMPT, return_value="discard"):
            dialog._editor.close_button.click()
        self.assertEqual(accident_service.get_all(), [])
        self.assertEqual(self._pocet("accident_dpn_periods"), 0)
        dialog.deleteLater()

    def test_neuspesne_ulozeni_zachova_navrh(self) -> None:
        saved = accident_service.create_accident(
            year=2026,
            jmeno_prijmeni="Jan Novák",
            druh_urazu=KIND_OVER_3,
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
            popis_urazoveho_deje="Původní popis",
        )
        dialog = self._open_existing(saved)
        try:
            self._fill(dialog)
            self._bypass(dialog)
            self._pridej(dialog, date(2026, 1, 20), date(2026, 1, 25))
            dialog.tab_uraz_widget.dpn_do.set_date_value(date(2026, 1, 22))
            with patch(_SAVE_WARNING) as warning:
                dialog._editor.save_button.click()
            self.assertIn(CHYBA_DPN_PREKRYV, warning.call_args.args[2])
            navrh = dialog.tab_opakovane_dpn.export_navrhu()
            self.assertEqual(len(navrh), 1)
            self.assertEqual(navrh[0]["zahajeni"], date(2026, 1, 20))
            self.assertEqual(navrh[0]["ukonceni"], date(2026, 1, 25))
            self.assertIsNone(navrh[0]["period_id"])
            self.assertEqual(dialog.tab_uraz_widget.dpn_do.get_date(), date(2026, 1, 22))
            self.assertEqual(self._pocet("accident_dpn_periods"), 0)
            self.assertEqual(self._dpn_do(saved.id), "2026-01-10")
        finally:
            self._close(dialog)

    def _pridej(self, dialog: AccidentDialog, zahajeni: date, ukonceni: date | None) -> None:
        dialog.tab_uraz_widget.pridat_dalsi_dpn_button.click()
        tab = dialog.tab_opakovane_dpn
        tab.form_od.set_date_value(zahajeni)
        tab.form_do.set_date_value(ukonceni)
        tab.potvrdit_button.click()
        self.app.processEvents()

    def _obdobi(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(storage_module.storage_service.database_path))
        try:
            return connection.execute(
                "SELECT id, poradi, zahajeni, ukonceni "
                "FROM accident_dpn_periods WHERE accident_id = ? ORDER BY id",
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _dpn_do(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(storage_module.storage_service.database_path))
        try:
            return connection.execute(
                "SELECT dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _pocet(self, table: str) -> int:
        connection = sqlite3.connect(str(storage_module.storage_service.database_path))
        try:
            return int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
        finally:
            connection.close()

