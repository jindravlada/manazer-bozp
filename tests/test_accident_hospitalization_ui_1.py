"""Editor hospitalizací. Test běží v dočasném domovském adresáři."""

from __future__ import annotations

import importlib
import os
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-hospitalization-ui-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.sluzby.accident_episode_service import (
        CHYBA_DPN_HOSPITALIZACE,
        CHYBA_HOSPITALIZACE_MIMO_DPN,
        CHYBA_HOSPITALIZACE_PREKRYV,
        CHYBA_HOSPITALIZACE_STAV,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.ui.accident_dialog import (
        KIND_MISMATCH_BACK_LABEL,
        KIND_MISMATCH_SAVE_LABEL,
        AccidentDialog,
    )
    from moduly.kniha_urazu.ui.kniha_urazu_page import KnihaUrazuPage
    from moduly.kniha_urazu.ui.tabs.tab_hospitalizace import TAB_HOSPITALIZACE
    from moduly.kniha_urazu.ui.tabs.tab_opakovane_dpn import TAB_OPAKOVANE_DPN
    from moduly.kniha_urazu.ui.tabs.tab_po_ukonceni_dpn import TAB_PO_UKONCENI_DPN

KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_PROMPT = "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close"
_INFO = "moduly.kniha_urazu.ui.accident_dialog._exec_message_box"
_SAVE_WARNING = "moduly.kniha_urazu.ui.accident_dialog.QMessageBox.warning"
_TAB_WARNING = "moduly.kniha_urazu.ui.tabs.tab_hospitalizace.QMessageBox.warning"


class HospitalizaceUiTest(unittest.TestCase):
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
        self.database = storage_module.storage_service.database_path

    def test_vychozi_stav_a_skryta_zalozka(self) -> None:
        dialog = self._open_new()
        try:
            self.assertEqual(
                dialog.tab_uraz_widget.stav_hospitalizace.currentText(),
                "Nezjištěno",
            )
            self.assertFalse(dialog.tabs.isTabVisible(dialog._hospitalizace_index))
            self.assertEqual(dialog.tabs.tabText(dialog.tabs.count() - 1), TAB_PO_UKONCENI_DPN)
            self.assertFalse(dialog.tab_uraz_widget.hospitalizace_celkem_label.isVisible())
        finally:
            self._close(dialog)

    def test_ano_zobrazi_zalozku_za_opakovane_dpn(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self.app.processEvents()
            self.assertTrue(dialog.tabs.isTabVisible(dialog._hospitalizace_index))
            self.assertFalse(dialog.tabs.isTabVisible(dialog._opakovane_index))
            self.assertEqual(self._viditelna_pred(dialog, dialog._hospitalizace_index), "Údaje o úrazu")
            dialog.tab_uraz_widget.pridat_dalsi_dpn_button.click()
            self.app.processEvents()
            self.assertEqual(dialog.tabs.tabText(dialog._opakovane_index), TAB_OPAKOVANE_DPN)
            self.assertEqual(
                self._viditelna_pred(dialog, dialog._hospitalizace_index),
                TAB_OPAKOVANE_DPN,
            )
            self.assertEqual(
                dialog.tabs.tabText(dialog._hospitalizace_index),
                TAB_HOSPITALIZACE,
            )
        finally:
            self._close(dialog)

    def test_pridani_uprava_a_soucty_se_nepricitaji_k_dpn(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej(dialog, date(2026, 1, 18), date(2026, 1, 20))
            self._pridej(dialog, date(2026, 1, 22), date(2026, 1, 23))
            self.assertEqual(dialog.tab_hospitalizace.table.rowCount(), 2)
            self.assertEqual(dialog.tab_hospitalizace.table.item(0, 2).text(), "3")
            self.assertEqual(dialog.tab_hospitalizace.table.item(1, 2).text(), "2")
            self.assertEqual(
                dialog.tab_hospitalizace.table.item(0, 1).textAlignment(),
                int(Qt.AlignmentFlag.AlignCenter),
            )
            den = date.today().strftime("%d.%m.%Y")
            self.assertEqual(
                dialog.tab_hospitalizace.celkem_label.text(),
                f"Celkem kalendářních dnů hospitalizace k {den}: 5",
            )
            self.assertTrue(dialog.tab_hospitalizace.celkem_label.font().bold())
            self._ukaz_uraz(dialog)
            self.assertEqual(
                dialog.tab_uraz_widget.hospitalizace_celkem_label.text(),
                "Z toho hospitalizace celkem: 5 dní",
            )
            self.assertTrue(
                dialog.tab_uraz_widget.hospitalizace_celkem_label.font().bold()
            )
            self.assertIn("14 dní", dialog.tab_uraz_widget.dpn_duration_label.text())
            self.assertFalse(dialog.tab_uraz_widget.dpn_celkem_label.isVisible())

            dialog.tab_hospitalizace.table.selectRow(0)
            dialog.tab_hospitalizace.upravit_button.click()
            dialog.tab_hospitalizace.form_do.set_date_value(date(2026, 1, 21))
            dialog.tab_hospitalizace.potvrdit_button.click()
            self.app.processEvents()
            self.assertEqual(dialog.tab_hospitalizace.table.item(0, 2).text(), "4")
            self._ukaz_uraz(dialog)
            self.assertEqual(
                dialog.tab_uraz_widget.hospitalizace_celkem_label.text(),
                "Z toho hospitalizace celkem: 6 dní",
            )
        finally:
            self._close(dialog)

    def test_mimo_dpn_a_prekryv_ponechaji_navrh(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej(dialog, date(2026, 1, 18), date(2026, 1, 20))
            with patch(_TAB_WARNING) as warning:
                dialog.tab_hospitalizace.zahajit_pridavani()
                dialog.tab_hospitalizace.form_od.set_date_value(date(2026, 1, 26))
                dialog.tab_hospitalizace.form_do.set_date_value(date(2026, 1, 27))
                dialog.tab_hospitalizace.potvrdit_button.click()
            self.assertEqual(warning.call_args.args[2], CHYBA_HOSPITALIZACE_MIMO_DPN)
            self.assertTrue(dialog.tab_hospitalizace.stav_formulare()["otevren"])
            self.assertEqual(dialog.tab_hospitalizace.table.rowCount(), 1)

            dialog.tab_hospitalizace.zrusit_formular()
            with patch(_TAB_WARNING) as warning:
                dialog.tab_hospitalizace.zahajit_pridavani()
                dialog.tab_hospitalizace.form_od.set_date_value(date(2026, 1, 20))
                dialog.tab_hospitalizace.form_do.set_date_value(date(2026, 1, 21))
                dialog.tab_hospitalizace.potvrdit_button.click()
            self.assertEqual(warning.call_args.args[2], CHYBA_HOSPITALIZACE_PREKRYV)
            self.assertEqual(dialog.tab_hospitalizace.table.rowCount(), 1)
        finally:
            self._close(dialog)

    def test_stav_ne_pri_obdobi_se_vrati_na_ano(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej(dialog, date(2026, 1, 18), date(2026, 1, 20))
            with patch(
                "moduly.kniha_urazu.ui.accident_dialog.QMessageBox.warning"
            ) as warning:
                dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ne")
            self.assertEqual(warning.call_args.args[2], CHYBA_HOSPITALIZACE_STAV)
            self.assertEqual(
                dialog.tab_uraz_widget.stav_hospitalizace.currentText(),
                "Ano",
            )
            self.assertTrue(dialog.tabs.isTabVisible(dialog._hospitalizace_index))
        finally:
            self._close(dialog)

    def test_ulozeni_a_dalsi_ulozeni_zachova_jeden_radek(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            self._bypass(dialog)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej(dialog, date(2026, 1, 18), date(2026, 1, 23))
            self._save(dialog)
            accident_id = self._jediny_uraz()
            self.assertEqual(self._pocet_hospitalizaci(accident_id), 1)
            prvni_id = self._id_hospitalizace(accident_id)
        finally:
            self._close(dialog)

        accident = accident_service.repository.get_by_id(accident_id)
        dialog = self._open_existing(accident)
        try:
            self.assertEqual(dialog.tab_uraz_widget.stav_hospitalizace.currentText(), "Ano")
            self.assertEqual(dialog.tab_hospitalizace.table.rowCount(), 1)
            self._bypass(dialog)
            self._save(dialog)
            self.assertEqual(self._pocet_hospitalizaci(accident_id), 1)
            self.assertEqual(self._id_hospitalizace(accident_id), prvni_id)
        finally:
            self._close(dialog)

    def test_zruseni_neulozi_a_posledni_smazani_ponecha_ano(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej(dialog, date(2026, 1, 18), date(2026, 1, 20))
            with patch(_PROMPT, return_value="discard"):
                dialog.close()
            self.app.processEvents()
            self.assertEqual(self._pocet_urazu(), 0)
        finally:
            self._close(dialog)

        dialog = self._open_new()
        try:
            self._fill(dialog)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej(dialog, date(2026, 1, 18), date(2026, 1, 20))
            dialog.tab_hospitalizace.table.selectRow(0)
            dialog.tab_hospitalizace.odstranit_button.click()
            self.app.processEvents()
            self.assertEqual(dialog.tab_hospitalizace.table.rowCount(), 0)
            self.assertEqual(dialog.tab_uraz_widget.stav_hospitalizace.currentText(), "Ano")
            self.assertTrue(dialog.tabs.isTabVisible(dialog._hospitalizace_index))
            self._ukaz_uraz(dialog)
            self.assertFalse(dialog.tab_uraz_widget.hospitalizace_celkem_label.isVisible())
        finally:
            self._close(dialog)

    def test_neuspesne_ulozeni_ponecha_navrh_i_databazi(self) -> None:
        dialog = self._open_new()
        try:
            self._fill(dialog)
            self._bypass(dialog)
            dialog.tab_uraz_widget.stav_hospitalizace.setCurrentText("Ano")
            self._pridej(dialog, date(2026, 1, 18), date(2026, 1, 23))
            self._save(dialog)
            accident_id = self._jediny_uraz()
        finally:
            self._close(dialog)

        accident = accident_service.repository.get_by_id(accident_id)
        dialog = self._open_existing(accident)
        try:
            self._bypass(dialog)
            dialog.tab_uraz_widget.dpn_do.set_date_value(date(2026, 1, 16))
            with (
                self._answer_kind_mismatch(save=True) as boxes,
                patch(_SAVE_WARNING) as warning,
            ):
                dialog._editor.save_button.click()
            self.assertEqual(len(boxes), 1)
            self.assertTrue(warning.called)
            self.assertIn(CHYBA_DPN_HOSPITALIZACE, warning.call_args.args[2])
            self.assertEqual(dialog.tab_hospitalizace.table.rowCount(), 1)
            self.assertEqual(self._konec_dpn(accident_id), "2026-01-25")
            self.assertEqual(self._pocet_hospitalizaci(accident_id), 1)
        finally:
            self._close(dialog)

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
        podatel.datum_zapisu.set_date_value(date(2026, 1, 13))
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
        uraz.accident_date.set_date_iso(date(2026, 1, 12).isoformat())
        uraz.accident_time.setText("10:00")
        uraz.druh_zraneni.set_value("odřenina")
        uraz.zranena_cast_tela.set_value("Levé zápěstí")
        uraz.cinnost_pri_urazu.set_value("údržba")
        uraz.misto_urazu.setPlainText("dílna")
        uraz.popis_urazoveho_deje.setPlainText("Pád z žebříku")
        uraz.dpn_od.set_date_value(date(2026, 1, 12))
        uraz.dpn_do.set_date_value(date(2026, 1, 25))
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

    @contextmanager
    def _answer_kind_mismatch(self, *, save: bool):
        """Odpoví na potvrzení druhu. Ostatní dialogy neobsluhuje."""
        boxes: list[QMessageBox] = []

        def fake_exec(box: QMessageBox) -> int:
            if KIND_MISMATCH_SAVE_LABEL not in {button.text() for button in box.buttons()}:
                return 0
            boxes.append(box)
            label = KIND_MISMATCH_SAVE_LABEL if save else KIND_MISMATCH_BACK_LABEL
            for button in box.buttons():
                if button.text() == label:
                    box._test_clicked = button
                    break
            return 0

        def fake_clicked(box: QMessageBox):
            return getattr(box, "_test_clicked", None)

        with (
            patch.object(QMessageBox, "exec", fake_exec),
            patch.object(QMessageBox, "clickedButton", fake_clicked),
        ):
            yield boxes

    def _save(self, dialog: AccidentDialog) -> None:
        def _exec(box: QMessageBox) -> int:
            return int(QMessageBox.StandardButton.Ok)

        with self._answer_kind_mismatch(save=True), patch(_INFO, side_effect=_exec):
            dialog._editor.save_button.click()
        self.app.processEvents()

    def _pridej(self, dialog: AccidentDialog, zahajeni: date, ukonceni: date) -> None:
        dialog.tabs.setCurrentIndex(dialog._hospitalizace_index)
        dialog.tab_hospitalizace.pridat_button.click()
        dialog.tab_hospitalizace.form_od.set_date_value(zahajeni)
        dialog.tab_hospitalizace.form_do.set_date_value(ukonceni)
        dialog.tab_hospitalizace.potvrdit_button.click()
        self.app.processEvents()

    def _viditelna_pred(self, dialog: AccidentDialog, index: int) -> str:
        for poradi in range(index - 1, -1, -1):
            if dialog.tabs.isTabVisible(poradi):
                return dialog.tabs.tabText(poradi)
        return ""

    def _ukaz_uraz(self, dialog: AccidentDialog) -> None:
        for index in range(dialog.tabs.count()):
            if dialog.tabs.tabText(index) == "Údaje o úrazu":
                dialog.tabs.setCurrentIndex(index)
                break
        self.app.processEvents()

    def _pocet_urazu(self) -> int:
        return self._skalar("SELECT COUNT(*) FROM accidents")

    def _jediny_uraz(self) -> int:
        return self._skalar("SELECT id FROM accidents")

    def _pocet_hospitalizaci(self, accident_id: int) -> int:
        return self._skalar(
            "SELECT COUNT(*) FROM accident_hospitalizations WHERE accident_id = ?",
            (accident_id,),
        )

    def _id_hospitalizace(self, accident_id: int) -> int:
        return self._skalar(
            "SELECT id FROM accident_hospitalizations WHERE accident_id = ?",
            (accident_id,),
        )

    def _konec_dpn(self, accident_id: int) -> str:
        return self._skalar(
            "SELECT dpn_do FROM accidents WHERE id = ?",
            (accident_id,),
        )

    def _skalar(self, sql: str, params: tuple = ()):
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(sql, params).fetchone()[0]
        finally:
            connection.close()
