"""Smazání úkolu jen bez dokončení a bez vazeb. Zrušení úkolu zůstává."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox, QScrollArea

_TMP = Path(tempfile.mkdtemp(prefix="ukoly-delete-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.database.session import get_session
    from core.models.attachment import Attachment
    from core.shared.constants import ENTITY_FINDING, ENTITY_MU_INVESTIGATION, ENTITY_TASK
    from core.shared.modely.entity_link import EntityLink
    from core.shared.modely.finding_settlement_overview import FindingSettlementOverviewItem
    from core.shared.sluzby.finding_service import finding_service
    from core.version import APP_VERSION
    from moduly.externi_audity.modely import ExternalAuditFindingTaskLink
    from moduly.koordinace_bozp.modely.coordination_employer_risk_submission import (
        CoordinationEmployerRiskSubmission,
    )
    from moduly.periodicke_cinnosti.modely.periodic_calendar_occurrence import (
        PeriodicCalendarOccurrence,
    )
    from moduly.rocni_plan.modely.yearly_plan_item import YearlyPlanItem
    from moduly.rocni_plan.modely.yearly_plan_occurrence import YearlyPlanOccurrence
    from moduly.ukoly.sluzby.task_service import (
        TASK_ACCIDENT_MESSAGE,
        TASK_ATTACHMENT_MESSAGE,
        TASK_COMPLETED_MESSAGE,
        TASK_COORDINATION_MESSAGE,
        TASK_ENTITY_LINK_MESSAGE,
        TASK_EXTERNAL_AUDIT_MESSAGE,
        TASK_FINDING_MESSAGE,
        TASK_LEGAL_MESSAGE,
        TASK_MEETING_MESSAGE,
        TASK_MU_MESSAGE,
        TASK_PERIODIC_MESSAGE,
        TASK_RISK_REVIEW_MESSAGE,
        TASK_SETTLEMENT_MESSAGE,
        TASK_YEARLY_PLAN_MESSAGE,
        TaskDeleteBlocked,
        task_service,
    )
    from moduly.agenda.constants import ITEM_TYPE_MEETING, ITEM_TYPE_TASK
    from moduly.agenda.ui.agenda_page import AgendaPage
    from moduly.schuzky.sluzby.meeting_service import meeting_service
    from moduly.ukoly.ui.ukoly_page import UkolyPage
    from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
        mu_investigation_service,
    )


def _save(row):
    with get_session() as session:
        session.add(row)
        session.commit()
        session.refresh(row)
        session.expunge(row)
    return row


class TaskDeleteServiceTestCase(unittest.TestCase):
    def test_version_stays(self) -> None:
        self.assertEqual(APP_VERSION, "4.3.0")

    def test_manual_incomplete_task_is_deleted(self) -> None:
        kept = task_service.create_task(title="Ponechaný úkol")
        target = task_service.create_task(title="Volný úkol")
        finding = finding_service.create(
            ENTITY_FINDING,
            kept.id,
            description="Nesouvisí s mazaným úkolem.",
        )

        self.assertEqual(task_service.deletion_reasons(target.id), [])
        task_service.delete_task(target.id)

        self.assertIsNone(task_service.get_task_by_id(target.id))
        self.assertEqual(task_service.get_task_by_id(kept.id).title, "Ponechaný úkol")
        self.assertEqual(
            finding_service.get_by_id(finding.id).description,
            "Nesouvisí s mazaným úkolem.",
        )

    def test_canceled_task_without_links_can_be_deleted(self) -> None:
        task = task_service.create_task(title="Zrušený volný úkol")
        self.assertTrue(task_service.cancel_task(task.id))
        kept = task_service.get_task_by_id(task.id)
        self.assertTrue(kept.canceled)
        self.assertFalse(kept.completed)

        task_service.delete_task(task.id)
        self.assertIsNone(task_service.get_task_by_id(task.id))

    def test_completed_task_cannot_be_deleted(self) -> None:
        task = task_service.create_task(title="Hotový úkol")
        self.assertTrue(task_service.mark_completed(task.id))

        with self.assertRaises(TaskDeleteBlocked) as blocked:
            task_service.delete_task(task.id)

        self.assertEqual(blocked.exception.reasons, [TASK_COMPLETED_MESSAGE])
        self.assertIsNotNone(task_service.get_task_by_id(task.id))

    def test_task_waiting_for_check_cannot_be_deleted(self) -> None:
        task = task_service.create_task(
            title="Čeká na kontrolu",
            requires_verification=True,
        )
        self.assertTrue(task_service.mark_completed(task.id))
        self.assertEqual(
            task_service.get_task_by_id(task.id).computed_status,
            "Splněno - čeká na kontrolu",
        )

        with self.assertRaises(TaskDeleteBlocked) as blocked:
            task_service.delete_task(task.id)

        self.assertIn(TASK_COMPLETED_MESSAGE, blocked.exception.reasons)
        self.assertIsNotNone(task_service.get_task_by_id(task.id))

    def test_inbound_and_outbound_links_block_and_stay(self) -> None:
        investigation = mu_investigation_service.create_investigation(title="Pád na schodišti")
        cases = [
            (
                task_service.create_task(
                    title="Úkol vyšetřování",
                    source_module=ENTITY_MU_INVESTIGATION,
                    source_record_id=investigation.id,
                ),
                TASK_MU_MESSAGE,
                None,
            ),
            (
                task_service.create_task(
                    title="Úkol schůzky",
                    source_module="schuzky",
                    source_record_id=1,
                ),
                TASK_MEETING_MESSAGE,
                None,
            ),
            (
                task_service.create_task(
                    title="Úkol právního požadavku",
                    source_module="legal_requirement",
                    source_record_id=1,
                ),
                TASK_LEGAL_MESSAGE,
                None,
            ),
            (
                task_service.create_task(
                    title="Úkol úrazu",
                    source_module="accident",
                    source_record_id=1,
                ),
                TASK_ACCIDENT_MESSAGE,
                None,
            ),
            (
                task_service.create_task(
                    title="Úkol revize rizika",
                    source_module="risk_measure_review",
                    source_record_id=1,
                ),
                TASK_RISK_REVIEW_MESSAGE,
                None,
            ),
        ]
        for task, message, _row in cases:
            with self.subTest(message=message):
                with self.assertRaises(TaskDeleteBlocked) as blocked:
                    task_service.delete_task(task.id)
                self.assertIn(message, blocked.exception.reasons)
                self.assertEqual(task_service.get_task_by_id(task.id).title, task.title)

        linked = task_service.create_task(title="Úkol zjištění")
        finding = finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            description="Zjištění zůstává.",
            task_id=linked.id,
        )
        plan = _save(YearlyPlanItem(year=2026, month=3, title="Položka plánu", task_id=linked.id))
        occurrence = _save(YearlyPlanOccurrence(
            definition_id=plan.id,
            year=2026,
            month=4,
            display_year=2026,
            display_month=4,
            task_id=linked.id,
        ))
        periodic = _save(PeriodicCalendarOccurrence(
            activity_id=1,
            original_year=2026,
            original_month=5,
            display_year=2026,
            display_month=5,
            task_id=linked.id,
        ))
        coordination = _save(CoordinationEmployerRiskSubmission(
            coordination_employer_id=1,
            task_id=linked.id,
        ))
        audit_link = _save(ExternalAuditFindingTaskLink(finding_id=1, task_id=linked.id))
        settlement = _save(FindingSettlementOverviewItem(
            overview_id=1,
            finding_id=finding.id,
            audit_id=1,
            status="otevrene",
            task_id=linked.id,
            task_title=linked.title,
        ))
        attachment = _save(Attachment(
            entity_type=ENTITY_TASK,
            entity_id=linked.id,
            filename="podklad.pdf",
        ))
        link = _save(EntityLink(
            source_type=ENTITY_TASK,
            source_id=linked.id,
            target_type=ENTITY_FINDING,
            target_id=finding.id,
        ))

        with self.assertRaises(TaskDeleteBlocked) as blocked:
            task_service.delete_task(linked.id)
        reasons = blocked.exception.reasons
        for message in (
            TASK_FINDING_MESSAGE,
            TASK_YEARLY_PLAN_MESSAGE,
            TASK_PERIODIC_MESSAGE,
            TASK_COORDINATION_MESSAGE,
            TASK_EXTERNAL_AUDIT_MESSAGE,
            TASK_SETTLEMENT_MESSAGE,
            TASK_ATTACHMENT_MESSAGE,
            TASK_ENTITY_LINK_MESSAGE,
        ):
            self.assertIn(message, reasons)

        self.assertEqual(task_service.get_task_by_id(linked.id).title, "Úkol zjištění")
        self.assertEqual(finding_service.get_by_id(finding.id).task_id, linked.id)
        self.assertEqual(_reload(YearlyPlanItem, plan.id).task_id, linked.id)
        self.assertEqual(_reload(YearlyPlanOccurrence, occurrence.id).task_id, linked.id)
        self.assertEqual(_reload(PeriodicCalendarOccurrence, periodic.id).task_id, linked.id)
        self.assertEqual(
            _reload(CoordinationEmployerRiskSubmission, coordination.id).task_id,
            linked.id,
        )
        self.assertEqual(_reload(ExternalAuditFindingTaskLink, audit_link.id).task_id, linked.id)
        self.assertEqual(_reload(FindingSettlementOverviewItem, settlement.id).task_id, linked.id)
        self.assertEqual(_reload(Attachment, attachment.id).entity_id, linked.id)
        self.assertEqual(_reload(EntityLink, link.id).source_id, linked.id)

    def test_completed_linked_task_reports_both_reasons(self) -> None:
        task = task_service.create_task(
            title="Hotový úkol z vyšetřování",
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=1,
        )
        task_service.mark_completed(task.id)

        reasons = task_service.deletion_reasons(task.id)
        self.assertEqual(reasons[0], TASK_COMPLETED_MESSAGE)
        self.assertIn(TASK_MU_MESSAGE, reasons)


class TaskDeletePageTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_delete_is_disabled_without_selection(self) -> None:
        task_service.create_task(title="Úkol bez výběru")
        page = UkolyPage()
        try:
            self.assertFalse(page.delete_btn.isEnabled())
            self.assertEqual(page.cancel_btn.text(), "Zrušit / netrvá")
        finally:
            page.close()
            page.deleteLater()

    def test_confirmation_names_the_task_and_decline_keeps_it(self) -> None:
        task = task_service.create_task(title="Úkol k potvrzení")
        page = UkolyPage()
        refreshed: list[str] = []
        page.set_dashboard_refresh_callback(lambda: refreshed.append("ok"))
        try:
            self._select(page, task.id)
            self.assertTrue(page.delete_btn.isEnabled())
            with patch(
                "moduly.ukoly.ui.task_delete_action.QMessageBox.question",
                return_value=QMessageBox.No,
            ) as question, patch(
                "moduly.ukoly.ui.task_delete_action.QMessageBox.warning",
            ) as warning:
                page.delete_selected_task()
            warning.assert_not_called()
            text = question.call_args.args[2]
            self.assertIn("Úkol k potvrzení", text)
            self.assertIn("nevratná", text)
            self.assertEqual(question.call_args.args[4], QMessageBox.No)
        finally:
            page.close()
            page.deleteLater()

        self.assertEqual(refreshed, [])
        self.assertEqual(task_service.get_task_by_id(task.id).title, "Úkol k potvrzení")

    def test_confirmed_delete_refreshes_list_and_related_views(self) -> None:
        task = task_service.create_task(title="Úkol k odstranění")
        other = task_service.create_task(title="Jiný úkol zůstává")
        page = UkolyPage()
        refreshed: list[str] = []
        page.set_dashboard_refresh_callback(lambda: refreshed.append("ok"))
        try:
            self._select(page, task.id)
            with patch(
                "moduly.ukoly.ui.task_delete_action.QMessageBox.question",
                return_value=QMessageBox.Yes,
            ):
                page.delete_selected_task()
            titles = [
                page.table.item(row, 2).text()
                for row in range(page.table.rowCount())
            ]
            self.assertNotIn("Úkol k odstranění", "\n".join(titles))
            self.assertFalse(page.delete_btn.isEnabled())
        finally:
            page.close()
            page.deleteLater()

        self.assertEqual(refreshed, ["ok"])
        self.assertIsNone(task_service.get_task_by_id(task.id))
        self.assertIsNotNone(task_service.get_task_by_id(other.id))

    def test_blocked_delete_shows_the_reason_without_confirmation(self) -> None:
        task = task_service.create_task(title="Úkol s přílohou")
        _save(Attachment(entity_type=ENTITY_TASK, entity_id=task.id, filename="foto.jpg"))
        page = UkolyPage()
        refreshed: list[str] = []
        page.set_dashboard_refresh_callback(lambda: refreshed.append("ok"))
        try:
            self._select(page, task.id)
            with patch(
                "moduly.ukoly.ui.task_delete_action.QMessageBox.question",
            ) as question, patch(
                "moduly.ukoly.ui.task_delete_action.QMessageBox.warning",
            ) as warning:
                page.delete_selected_task()
            question.assert_not_called()
            self.assertIn(TASK_ATTACHMENT_MESSAGE, warning.call_args.args[2])
        finally:
            page.close()
            page.deleteLater()

        self.assertEqual(refreshed, [])
        self.assertIsNotNone(task_service.get_task_by_id(task.id))

    def test_cancel_still_keeps_the_task(self) -> None:
        task = task_service.create_task(title="Úkol ke zrušení")
        page = UkolyPage()
        try:
            self._select(page, task.id)
            with patch(
                "moduly.ukoly.ui.ukoly_page.QMessageBox.question",
                return_value=QMessageBox.Yes,
            ):
                page.cancel_selected_task()
        finally:
            page.close()
            page.deleteLater()

        kept = task_service.get_task_by_id(task.id)
        self.assertIsNotNone(kept)
        self.assertTrue(kept.canceled)
        self.assertEqual(kept.title, "Úkol ke zrušení")

    def _select(self, page: UkolyPage, task_id: int) -> None:
        for row in range(page.table.rowCount()):
            item = page.table.item(row, 0)
            if item is not None and item.text() == str(task_id):
                page.table.selectRow(row)
                return
        self.fail(f"Řádek úkolu {task_id} není v seznamu")


class TaskDeleteVisibilityTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_delete_stays_visible_on_narrow_task_pages(self) -> None:
        task_service.create_task(title="Úkol v úzkém okně")
        for page in (UkolyPage(), AgendaPage()):
            with self.subTest(page=type(page).__name__):
                host = _show_narrow(page, 480)
                try:
                    button = page.delete_btn
                    self.assertTrue(button.isVisible())
                    self.assertFalse(button.isHidden())
                    self.assertEqual(button.text(), "Smazat")
                    self.assertFalse(button.isEnabled())
                    self.assertTrue(_inside_viewport(button, host.viewport()))
                finally:
                    host.close()
                    page.close()
                    host.deleteLater()
                    page.deleteLater()

    def test_agenda_delete_follows_task_selection(self) -> None:
        task = task_service.create_task(title="Úkol v agendě")
        other = task_service.create_task(title="Druhý úkol v agendě")
        meeting_service.create_meeting(title="Událost bez smazání")
        page = AgendaPage()
        page.show()
        QApplication.processEvents()
        try:
            self.assertFalse(page.delete_btn.isHidden())
            self.assertTrue(page.delete_btn.isVisible())
            self.assertFalse(page.delete_btn.isEnabled())

            self._select_type(page, ITEM_TYPE_TASK, task.id)
            self.assertTrue(page.delete_btn.isEnabled())

            self._select_type(page, ITEM_TYPE_MEETING, None)
            self.assertTrue(page.delete_btn.isVisible())
            self.assertFalse(page.delete_btn.isEnabled())

            self._select_type(page, ITEM_TYPE_TASK, task.id)
            self._select_type(page, ITEM_TYPE_TASK, other.id, extra=True)
            self.assertFalse(page.delete_btn.isEnabled())
        finally:
            page.close()
            page.deleteLater()

    def test_agenda_declined_delete_keeps_the_task(self) -> None:
        task = task_service.create_task(title="Úkol agendy k ponechání")
        page = AgendaPage()
        try:
            self._select_type(page, ITEM_TYPE_TASK, task.id)
            with patch(
                "moduly.ukoly.ui.task_delete_action.QMessageBox.question",
                return_value=QMessageBox.No,
            ) as question:
                page.delete_selected_task()
            self.assertIn("Úkol agendy k ponechání", question.call_args.args[2])
            self.assertIn("nevratná", question.call_args.args[2])
        finally:
            page.close()
            page.deleteLater()
        self.assertIsNotNone(task_service.get_task_by_id(task.id))

    def test_agenda_confirmed_delete_removes_only_the_task(self) -> None:
        task = task_service.create_task(title="Úkol agendy ke smazání")
        kept = task_service.create_task(title="Úkol agendy zůstává")
        page = AgendaPage()
        page.show()
        QApplication.processEvents()
        refreshed: list[str] = []
        page.set_dashboard_refresh_callback(lambda: refreshed.append("ok"))
        try:
            self._select_type(page, ITEM_TYPE_TASK, task.id)
            with patch(
                "moduly.ukoly.ui.task_delete_action.QMessageBox.question",
                return_value=QMessageBox.Yes,
            ):
                page.delete_selected_task()
            self.assertFalse(page.delete_btn.isEnabled())
            self.assertTrue(page.delete_btn.isVisible())
        finally:
            page.close()
            page.deleteLater()
        self.assertEqual(refreshed, ["ok"])
        self.assertIsNone(task_service.get_task_by_id(task.id))
        self.assertIsNotNone(task_service.get_task_by_id(kept.id))

    def _select_type(self, page: AgendaPage, item_type: str, source_id: int | None, extra: bool = False) -> None:
        from PySide6.QtCore import QItemSelectionModel, Qt

        flags = (
            QItemSelectionModel.SelectionFlag.Select
            | QItemSelectionModel.SelectionFlag.Rows
        )
        if not extra:
            page.table.clear_selection()
        for row in range(page.table.rowCount()):
            cell = page.table.item(row, 0)
            agenda = None if cell is None else cell.data(Qt.ItemDataRole.UserRole)
            if agenda is None or agenda.item_type != item_type:
                continue
            if source_id is not None and int(agenda.source_id) != int(source_id):
                continue
            page.table.selectionModel().select(page.table.model().index(row, 0), flags)
            page._refresh_action_buttons()
            return
        self.fail(f"Řádek {item_type} {source_id} není v agendě")


def _show_narrow(page, width: int) -> QScrollArea:
    host = QScrollArea()
    host.setWidgetResizable(True)
    host.setWidget(page)
    host.resize(width, 420)
    host.show()
    QApplication.processEvents()
    return host


def _inside_viewport(button, viewport) -> bool:
    rect = button.rect()
    top_left = button.mapTo(viewport, rect.topLeft())
    bottom_right = button.mapTo(viewport, rect.bottomRight())
    return viewport.rect().contains(top_left) and viewport.rect().contains(bottom_right)


def _reload(model, row_id: int):
    with get_session() as session:
        row = session.get(model, row_id)
        session.expunge(row)
        return row


if __name__ == "__main__":
    unittest.main()
