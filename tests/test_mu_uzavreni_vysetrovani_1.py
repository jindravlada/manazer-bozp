"""Uzavření a opětovné otevření vyšetřování MU."""

from __future__ import annotations

import importlib
import json
import os
import re
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QMessageBox
from sqlalchemy.orm import Session

_TMP = Path(tempfile.mkdtemp(prefix="mu-uzavreni-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.services.attachment_service import attachment_service
    from core.shared.constants import ENTITY_MU_INVESTIGATION
    from core.shared.sluzby.finding_service import finding_service
    from core.version import APP_VERSION
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.ukoly.sluzby.task_service import task_service
    from moduly.vysetrovani_mu.constants import (
        MU_STATUS_DOKONCENO,
        MU_STATUS_FILTER_VSE,
        MU_STATUS_ODLOZENO,
        MU_STATUS_PROBIHA,
        SOURCE_TYPE_ACCIDENT,
    )
    from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
        MISSING_CLOSURE_DATE,
        MISSING_CLOSURE_PERSON,
        MISSING_CLOSURE_SUMMARY,
        REOPEN_REQUIRES_CLOSED,
        STATUS_CLOSE_FORBIDDEN,
        STATUS_REOPEN_FORBIDDEN,
        InvestigationStatusError,
        mu_investigation_service,
    )
    from moduly.vysetrovani_mu.sluzby.mu_report_service import (
        BUTTON_REPORT_CLOSED,
        BUTTON_REPORT_IN_PROGRESS,
        TITLE_CLOSED,
        TITLE_IN_PROGRESS,
        document_title,
        mu_report_service,
        report_action_label,
    )
    from moduly.vysetrovani_mu.ui.mu_investigation_dialog import MuInvestigationDialog
    from moduly.vysetrovani_mu.ui.vysetrovani_mu_page import VysetrovaniMuPage

_INFO = "moduly.vysetrovani_mu.ui.mu_investigation_dialog._exec_message_box"
_CLOSURE = {
    "uzavreni_datum": "2026-12-02",
    "uzavreni_vedouci": "Eva Nováková",
}


def _visible_odt(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        content = archive.read("content.xml").decode("utf-8")
    visible = content.replace("<text:line-break/>", "\n")
    visible = re.sub(r"<[^>]+>", " ", visible)
    return re.sub(r"\s+", " ", visible).strip()


def _mu_task_ids(investigation_id: int) -> set[int]:
    return {
        task.id
        for task in task_service.list_by_source(ENTITY_MU_INVESTIGATION, investigation_id)
    }


class MuUzavreniVysetrovani1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _create(self, **kwargs):
        kwargs.setdefault("title", "Pád na schodišti")
        kwargs.setdefault("started_at", date(2026, 12, 1))
        return mu_investigation_service.create_investigation(**kwargs)

    def _closure_payload(self, **extra) -> dict:
        payload = dict(_CLOSURE)
        payload.update(extra)
        return payload

    def _close(self, investigation, **extra):
        return mu_investigation_service.close_investigation(
            investigation.id,
            title=investigation.title,
            conclusion=extra.pop("conclusion", "Závěrečné shrnutí šetření."),
            zaver_json=json.dumps(self._closure_payload(**extra), ensure_ascii=False),
        )

    def _open_dialog(self, investigation=None) -> MuInvestigationDialog:
        dialog = MuInvestigationDialog(investigation=investigation)
        dialog.show()
        dialog.tabs.setCurrentWidget(dialog.zaver_widget)
        self.app.processEvents()
        return dialog

    def _fill_closure(self, dialog: MuInvestigationDialog) -> None:
        dialog.zaver_widget.uzavreni_datum_edit.set_date_value(date(2026, 12, 2))
        dialog.zaver_widget._set_vedouci_selector_text("Eva Nováková")
        dialog.zaver_widget.set_conclusion("Závěrečné shrnutí šetření.")

    def _dismiss(self, dialog: MuInvestigationDialog) -> None:
        dialog._closing = True
        dialog.close()
        dialog.deleteLater()

    def test_version_stays(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")

    def test_new_file_closes_in_one_transaction(self) -> None:
        closed = mu_investigation_service.close_investigation(
            None,
            title="Nový uzavřený spis",
            started_at=date(2026, 12, 1),
            conclusion="Závěrečné shrnutí šetření.",
            zaver_json=json.dumps(_CLOSURE, ensure_ascii=False),
        )
        stored = mu_investigation_service.get_by_id(closed.id)
        assert stored is not None
        self.assertTrue(stored.number.startswith("MU-"))
        self.assertEqual(stored.status, MU_STATUS_DOKONCENO)
        self.assertEqual(stored.title, "Nový uzavřený spis")
        self.assertEqual(stored.conclusion, "Závěrečné shrnutí šetření.")

    def test_close_stores_required_data_and_status_together(self) -> None:
        investigation = self._create()
        before_findings = finding_service.get_for_entity(
            ENTITY_MU_INVESTIGATION, investigation.id
        )
        before_tasks = _mu_task_ids(investigation.id)

        closed = self._close(investigation)

        stored = mu_investigation_service.get_by_id(investigation.id)
        assert stored is not None
        zaver = json.loads(stored.zaver_json)
        self.assertEqual(stored.status, MU_STATUS_DOKONCENO)
        self.assertEqual(stored.conclusion, "Závěrečné shrnutí šetření.")
        self.assertEqual(zaver["uzavreni_datum"], "2026-12-02")
        self.assertEqual(zaver["uzavreni_vedouci"], "Eva Nováková")
        self.assertEqual(stored.title, investigation.title)
        self.assertEqual(closed.status, MU_STATUS_DOKONCENO)
        self.assertEqual(before_findings, [])
        self.assertEqual(
            finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id),
            [],
        )
        self.assertEqual(_mu_task_ids(investigation.id), before_tasks)

    def test_failed_close_does_not_leave_partial_data(self) -> None:
        investigation = self._create(conclusion="Původní shrnutí.")
        with patch.object(Session, "commit", side_effect=RuntimeError("commit selhal")):
            with self.assertRaises(RuntimeError):
                self._close(investigation, conclusion="Nové shrnutí.")

        stored = mu_investigation_service.get_by_id(investigation.id)
        assert stored is not None
        self.assertEqual(stored.status, MU_STATUS_PROBIHA)
        self.assertEqual(stored.conclusion, "Původní shrnutí.")

    def test_missing_fields_are_rejected_without_writing(self) -> None:
        investigation = self._create(conclusion="Původní shrnutí.")
        cases = [
            {"uzavreni_datum": "", "uzavreni_vedouci": "Eva Nováková"},
            {"uzavreni_vedouci": ""},
            {},
        ]
        conclusions = ["Shrnutí.", "Shrnutí.", ""]
        expected = [
            [MISSING_CLOSURE_DATE],
            [MISSING_CLOSURE_PERSON],
            [MISSING_CLOSURE_SUMMARY],
        ]
        for payload, conclusion, missing in zip(cases, conclusions, expected):
            with self.assertRaises(InvestigationStatusError) as caught:
                mu_investigation_service.close_investigation(
                    investigation.id,
                    conclusion=conclusion,
                    zaver_json=json.dumps(self._closure_payload(**payload)),
                )
            self.assertEqual(caught.exception.missing, missing)

        stored = mu_investigation_service.get_by_id(investigation.id)
        assert stored is not None
        self.assertEqual(stored.status, MU_STATUS_PROBIHA)
        self.assertEqual(stored.conclusion, "Původní shrnutí.")

    def test_status_change_cannot_bypass_close_or_reopen(self) -> None:
        before = {item.id for item in mu_investigation_service.get_all()}
        with self.assertRaises(InvestigationStatusError) as created:
            mu_investigation_service.create_investigation(
                title="Nový spis",
                status=MU_STATUS_DOKONCENO,
                started_at=date(2026, 12, 1),
            )
        self.assertEqual(str(created.exception), STATUS_CLOSE_FORBIDDEN)
        self.assertEqual(
            {item.id for item in mu_investigation_service.get_all()},
            before,
        )

        investigation = self._create()
        with self.assertRaises(InvestigationStatusError) as updated:
            mu_investigation_service.update_investigation(
                investigation.id,
                title="Obejití",
                status=MU_STATUS_DOKONCENO,
            )
        self.assertEqual(str(updated.exception), STATUS_CLOSE_FORBIDDEN)
        stored = mu_investigation_service.get_by_id(investigation.id)
        assert stored is not None
        self.assertEqual(stored.status, MU_STATUS_PROBIHA)
        self.assertEqual(stored.title, investigation.title)

        postponed = mu_investigation_service.update_investigation(
            investigation.id,
            title=investigation.title,
            status=MU_STATUS_ODLOZENO,
        )
        self.assertEqual(postponed.status, MU_STATUS_ODLOZENO)

        closed = self._close(postponed)
        self.assertEqual(closed.status, MU_STATUS_DOKONCENO)
        with self.assertRaises(InvestigationStatusError) as reopened:
            mu_investigation_service.update_investigation(
                investigation.id,
                title=investigation.title,
                status=MU_STATUS_PROBIHA,
                conclusion=closed.conclusion,
                zaver_json=closed.zaver_json,
            )
        self.assertEqual(str(reopened.exception), STATUS_REOPEN_FORBIDDEN)
        with self.assertRaises(InvestigationStatusError):
            mu_investigation_service.update_investigation(
                investigation.id,
                title=investigation.title,
                status=MU_STATUS_ODLOZENO,
                conclusion=closed.conclusion,
                zaver_json=closed.zaver_json,
            )
        stored = mu_investigation_service.get_by_id(investigation.id)
        assert stored is not None
        self.assertEqual(stored.status, MU_STATUS_DOKONCENO)
        self.assertEqual(stored.zaver_json, closed.zaver_json)

        with self.assertRaises(InvestigationStatusError) as too_early:
            mu_investigation_service.reopen_investigation(self._create().id)
        self.assertEqual(str(too_early.exception), REOPEN_REQUIRES_CLOSED)

    def test_reopen_keeps_closure_data_and_documents(self) -> None:
        investigation = self._close(self._create())
        closed_report = mu_report_service.generate_for_investigation(investigation.id)
        closed_text = _visible_odt(closed_report)
        self.assertIn(TITLE_CLOSED, closed_text)

        reopened = mu_investigation_service.reopen_investigation(investigation.id)
        stored = mu_investigation_service.get_by_id(investigation.id)
        assert stored is not None
        self.assertEqual(reopened.status, MU_STATUS_PROBIHA)
        self.assertEqual(stored.status, MU_STATUS_PROBIHA)
        self.assertEqual(stored.conclusion, investigation.conclusion)
        self.assertEqual(stored.zaver_json, investigation.zaver_json)
        self.assertEqual(_visible_odt(closed_report), closed_text)
        self.assertEqual(
            len(attachment_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id)),
            1,
        )

        progress_report = mu_report_service.generate_for_investigation(investigation.id)
        self.assertIn(TITLE_IN_PROGRESS, _visible_odt(progress_report))
        self.assertNotIn(TITLE_CLOSED, _visible_odt(progress_report))
        self.assertIn(TITLE_CLOSED, _visible_odt(closed_report))
        self.assertEqual(
            len(attachment_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id)),
            2,
        )

        again = self._close(stored)
        self.assertEqual(again.status, MU_STATUS_DOKONCENO)
        self.assertIn(TITLE_CLOSED, _visible_odt(mu_report_service.generate_for_investigation(again.id)))

    def test_report_names_follow_stored_status(self) -> None:
        self.assertEqual(report_action_label(MU_STATUS_PROBIHA), BUTTON_REPORT_IN_PROGRESS)
        self.assertEqual(report_action_label(MU_STATUS_ODLOZENO), BUTTON_REPORT_IN_PROGRESS)
        self.assertEqual(report_action_label(MU_STATUS_DOKONCENO), BUTTON_REPORT_CLOSED)
        self.assertEqual(document_title(MU_STATUS_PROBIHA), TITLE_IN_PROGRESS)
        self.assertEqual(document_title(MU_STATUS_ODLOZENO), TITLE_IN_PROGRESS)
        self.assertEqual(document_title(MU_STATUS_DOKONCENO), TITLE_CLOSED)

        running = self._create(title="Probíhající zpráva")
        postponed = self._create(title="Odložená zpráva", status=MU_STATUS_ODLOZENO)
        closed = self._close(self._create(title="Dokončená zpráva"))
        self.assertIn(TITLE_IN_PROGRESS, _visible_odt(mu_report_service.generate_for_investigation(running.id)))
        self.assertIn(TITLE_IN_PROGRESS, _visible_odt(mu_report_service.generate_for_investigation(postponed.id)))
        self.assertIn(TITLE_CLOSED, _visible_odt(mu_report_service.generate_for_investigation(closed.id)))

        page = VysetrovaniMuPage()
        page.status_filter.setCurrentText(MU_STATUS_FILTER_VSE)
        self._select(page, running.id)
        self.assertEqual(page.report_btn.text(), BUTTON_REPORT_IN_PROGRESS)
        self.assertEqual(self._menu_labels(page), ["Upravit", "Smazat", BUTTON_REPORT_IN_PROGRESS])
        self._select(page, postponed.id)
        self.assertEqual(page.report_btn.text(), BUTTON_REPORT_IN_PROGRESS)
        self._select(page, closed.id)
        self.assertEqual(page.report_btn.text(), BUTTON_REPORT_CLOSED)
        self.assertEqual(self._menu_labels(page), ["Upravit", "Smazat", BUTTON_REPORT_CLOSED])
        page.deleteLater()

    def test_dialog_close_requires_confirmation_and_warnings_do_not_block(self) -> None:
        investigation = self._create()
        finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            description="Otevřené zjištění.",
        )
        task_service.create_task(
            title="Doplnit zábradlí",
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
        )
        before_tasks = _mu_task_ids(investigation.id)
        dialog = self._open_dialog(investigation)
        try:
            self.assertTrue(dialog.zaver_widget.close_button.isVisible())
            self.assertFalse(dialog.zaver_widget.reopen_button.isVisible())
            self.assertEqual(
                [dialog.status_combo.itemText(index) for index in range(dialog.status_combo.count())],
                [MU_STATUS_PROBIHA, MU_STATUS_ODLOZENO],
            )
            self.assertEqual(dialog.report_btn.text(), BUTTON_REPORT_IN_PROGRESS)

            shown: list[QMessageBox] = []

            def decline(box: QMessageBox) -> int:
                shown.append(box)
                return int(QMessageBox.StandardButton.No)

            self._fill_closure(dialog)
            with patch(_INFO, side_effect=decline):
                dialog.zaver_widget.close_button.click()
            self.assertEqual(len(shown), 1)
            self.assertIn("otevřená zjištění", shown[0].text())
            self.assertIn("Nesplněná opatření", shown[0].text())
            self.assertIn("nebrání", shown[0].text())
            stored = mu_investigation_service.get_by_id(investigation.id)
            assert stored is not None
            self.assertEqual(stored.status, MU_STATUS_PROBIHA)
            self.assertEqual(stored.conclusion, "")

            shown.clear()

            def accept(box: QMessageBox) -> int:
                shown.append(box)
                return int(QMessageBox.StandardButton.Yes)

            with patch(_INFO, side_effect=accept):
                dialog.zaver_widget.close_button.click()
            stored = mu_investigation_service.get_by_id(investigation.id)
            assert stored is not None
            self.assertEqual(stored.status, MU_STATUS_DOKONCENO)
            self.assertEqual(stored.conclusion, "Závěrečné shrnutí šetření.")
            self.assertIn("Eva Nováková", stored.zaver_json)
            self.assertFalse(dialog.zaver_widget.close_button.isVisible())
            self.assertTrue(dialog.zaver_widget.reopen_button.isVisible())
            self.assertFalse(dialog.status_combo.isEnabled())
            self.assertEqual(dialog.status_combo.currentText(), MU_STATUS_DOKONCENO)
            self.assertEqual(dialog.report_btn.text(), BUTTON_REPORT_CLOSED)
            self.assertEqual(
                len(finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id)),
                1,
            )
            self.assertEqual(_mu_task_ids(investigation.id), before_tasks)
        finally:
            self._dismiss(dialog)

    def test_dialog_rejects_missing_data_and_status_bypass(self) -> None:
        investigation = self._create(title="Nelze obejít", short_description="původní")
        dialog = self._open_dialog(investigation)
        try:
            dialog.zaver_widget.set_conclusion("Jen shrnutí.")
            dialog.zaver_widget._set_vedouci_selector_text("Eva Nováková")
            shown: list[QMessageBox] = []

            def notice(box: QMessageBox) -> int:
                shown.append(box)
                return int(QMessageBox.StandardButton.Ok)

            with patch(_INFO, side_effect=notice):
                dialog.zaver_widget.close_button.click()
            self.assertTrue(shown)
            self.assertIn(MISSING_CLOSURE_DATE, shown[0].text())
            self.assertNotIn("Opravdu chcete uzavřít", shown[0].text())
            stored = mu_investigation_service.get_by_id(investigation.id)
            assert stored is not None
            self.assertEqual(stored.status, MU_STATUS_PROBIHA)

            dialog.title_edit.setText("Pokus o obejití")
            dialog.status_combo.addItem(MU_STATUS_DOKONCENO)
            dialog.status_combo.setCurrentText(MU_STATUS_DOKONCENO)
            with patch(
                "moduly.vysetrovani_mu.ui.mu_investigation_dialog.QMessageBox.warning"
            ) as warning:
                dialog._save_btn.click()
            warning.assert_called()
            stored = mu_investigation_service.get_by_id(investigation.id)
            assert stored is not None
            self.assertEqual(stored.status, MU_STATUS_PROBIHA)
            self.assertEqual(stored.title, "Nelze obejít")
        finally:
            self._dismiss(dialog)

    def test_dialog_reopen_keeps_data_and_next_close_asks_again(self) -> None:
        investigation = self._close(self._create())
        report = mu_report_service.generate_for_investigation(investigation.id)
        dialog = self._open_dialog(investigation)
        try:
            self.assertTrue(dialog.zaver_widget.reopen_button.isVisible())
            self.assertFalse(dialog.zaver_widget.close_button.isVisible())
            self.assertEqual(dialog.report_btn.text(), BUTTON_REPORT_CLOSED)

            with patch(_INFO, return_value=int(QMessageBox.StandardButton.No)):
                dialog.zaver_widget.reopen_button.click()
            stored = mu_investigation_service.get_by_id(investigation.id)
            assert stored is not None
            self.assertEqual(stored.status, MU_STATUS_DOKONCENO)

            with patch(_INFO, return_value=int(QMessageBox.StandardButton.Yes)):
                dialog.zaver_widget.reopen_button.click()
            stored = mu_investigation_service.get_by_id(investigation.id)
            assert stored is not None
            self.assertEqual(stored.status, MU_STATUS_PROBIHA)
            self.assertEqual(stored.conclusion, investigation.conclusion)
            self.assertEqual(stored.zaver_json, investigation.zaver_json)
            self.assertIn(TITLE_CLOSED, _visible_odt(report))
            self.assertTrue(dialog.zaver_widget.close_button.isVisible())
            self.assertEqual(dialog.report_btn.text(), BUTTON_REPORT_IN_PROGRESS)
            self.assertEqual(dialog.zaver_widget.get_conclusion(), investigation.conclusion)

            with patch(_INFO, return_value=int(QMessageBox.StandardButton.No)):
                dialog.zaver_widget.close_button.click()
            stored = mu_investigation_service.get_by_id(investigation.id)
            assert stored is not None
            self.assertEqual(stored.status, MU_STATUS_PROBIHA)

            with patch(_INFO, return_value=int(QMessageBox.StandardButton.Yes)):
                dialog.zaver_widget.close_button.click()
            stored = mu_investigation_service.get_by_id(investigation.id)
            assert stored is not None
            self.assertEqual(stored.status, MU_STATUS_DOKONCENO)
        finally:
            self._dismiss(dialog)

    def test_accident_book_stays_independent_of_close_and_reopen(self) -> None:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Jana Malá",
            pracoviste="Lisovna",
            misto_urazu="Linka 2",
            popis_urazoveho_deje="Pád na schodech",
            accident_date=date(2026, 12, 1),
        )
        self.assertFalse(accident.closed)
        investigation = self._create(
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident.id,
            source_label="Úraz",
        )
        page = VysetrovaniMuPage()
        closed = self._close(investigation)
        self.assertEqual(closed.status, MU_STATUS_DOKONCENO)
        self.assertFalse(accident_service.get_by_id(accident.id).closed)

        dialog = MuInvestigationDialog(page, investigation=closed)
        dialog._was_saved = True
        with patch("moduly.vysetrovani_mu.ui.vysetrovani_mu_page.exec_maximized"):
            page._finish_investigation_editor(dialog)
        self.assertFalse(accident_service.get_by_id(accident.id).closed)
        self.assertEqual(
            mu_investigation_service.get_by_id(investigation.id).status,
            MU_STATUS_DOKONCENO,
        )

        reopened = mu_investigation_service.reopen_investigation(investigation.id)
        self.assertEqual(reopened.status, MU_STATUS_PROBIHA)
        self.assertFalse(accident_service.get_by_id(accident.id).closed)
        dialog.deleteLater()
        page.deleteLater()

    def _select(self, page: VysetrovaniMuPage, investigation_id: int) -> None:
        for row in range(page.table.rowCount()):
            item = page.table.item(row, 0)
            if item is not None and int(item.text()) == investigation_id:
                page.table.selectRow(row)
                page._refresh_action_buttons()
                return
        self.fail(f"Řádek vyšetřování {investigation_id} není v seznamu.")

    def _menu_labels(self, page: VysetrovaniMuPage) -> list[str]:
        labels: list[str] = []

        class FakeMenu:
            def __init__(self, *_args, **_kwargs):
                pass

            def addAction(self, text, *_args, **_kwargs):
                labels.append(text)

                class Action:
                    def setEnabled(self, _enabled: bool) -> None:
                        return None

                return Action()

            def exec(self, *_args, **_kwargs):
                return None

        with (
            patch.object(page.table, "indexAt", return_value=page.table.currentIndex()),
            patch("moduly.vysetrovani_mu.ui.vysetrovani_mu_page.QMenu", FakeMenu),
        ):
            page._show_table_context_menu(QPoint(4, 4))
        return labels


if __name__ == "__main__":
    unittest.main()
