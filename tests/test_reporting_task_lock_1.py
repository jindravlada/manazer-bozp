"""Automatické úkoly z ohlašovacích povinností nelze ručně uzavřít ani smazat."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="reporting-task-lock-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.shared.constants import ENTITY_ACCIDENT
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        SECTION_OHLASENI,
        SECTION_ODESLANI,
        SECTION_PREDANI,
        SECTION_ZAZNAM,
        applicable_obligations,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
        OHLASENI_TASK_TITLE_PREFIX,
        REPORTING_TASK_EDITOR_INFO,
        ZAZNAM_TASK_TITLE_PREFIX,
        accident_reporting_task_service,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.ukoly.modely.task import Task
    from moduly.ukoly.sluzby.task_service import (
        TaskDeleteBlocked,
        TaskReportingStateLocked,
        task_service,
    )
    from moduly.ukoly.ui.task_dialog import TaskDialog
    from moduly.ukoly.ui.ukoly_page import UkolyPage


KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_RECORD_SECTIONS = {SECTION_ZAZNAM, SECTION_ODESLANI, SECTION_PREDANI}


class ReportingTaskLockTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        from core.database.session import get_session

        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()

    def _create(self, **overrides):
        data = {
            "jmeno_prijmeni": "Eva Malá",
            "pohlavi": "Žena",
            "datum_narozeni": date(1992, 5, 5),
            "druh_urazu": KIND_OVER_3,
            "accident_date": date(2026, 4, 1),
            "accident_time": "10:00",
            "popis_urazoveho_deje": "Pád",
            "dpn_od": date(2026, 4, 1),
            "dpn_do": date(2026, 4, 10),
            "vrchni_dozor": "OIP",
        }
        data.update(overrides)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ):
            return accident_service.create_accident(**data)

    def _saved(self, accident_id: int) -> dict:
        raw = investigation_service.get_or_create(accident_id).zajisteni_dukazu_json or ""
        data = json.loads(raw) if str(raw).strip() else {}
        return data if isinstance(data, dict) else {}

    def _tasks(self, accident_id: int, prefix: str) -> list:
        return [
            task
            for task in task_service.list_by_source(ENTITY_ACCIDENT, accident_id)
            if (task.title or "").startswith(prefix)
        ]

    def _with_dates(self, accident, saved: dict, *, done_prefixes: set[str]) -> dict:
        payload = dict(saved)
        ohlaseni = []
        zaslani = []
        for item in applicable_obligations(
            accident,
            saved_data=saved,
            union_organization_active=True,
        ):
            row = {"key": item.key, "nazev": item.label, "section": item.section}
            if item.section in done_prefixes or (
                item.section == SECTION_OHLASENI and SECTION_OHLASENI in done_prefixes
            ):
                row["datum"] = "2026-04-10"
            if item.section == SECTION_OHLASENI:
                ohlaseni.append(row)
            else:
                zaslani.append(row)
        payload["admin_ohlaseni"] = ohlaseni
        payload["admin_zaslani"] = zaslani
        return payload

    def test_manual_change_of_state_deadline_and_deletion_is_rejected(self) -> None:
        accident = self._create()
        task = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)[0]
        original_due = task.due_date
        updated = task_service.update_task(
            task.id,
            title=task.title,
            description=task.description or "",
            priority="Vysoká",
            due_date=original_due,
            remind_from=date(2026, 4, 2),
            completed=False,
            note="Poznámka technika",
            requires_verification=False,
            canceled=False,
        )
        self.assertEqual(updated.note, "Poznámka technika")
        self.assertEqual(updated.priority, "Vysoká")
        self.assertEqual(updated.remind_from, date(2026, 4, 2))
        self.assertEqual(updated.due_date, original_due)
        self.assertFalse(updated.completed)

        with self.assertRaises(TaskReportingStateLocked) as raised:
            task_service.update_task(
                task.id,
                title=task.title,
                due_date=(original_due or date(2026, 4, 1)) + timedelta(days=3),
                completed=False,
                note="Poznámka technika",
            )
        self.assertEqual(str(raised.exception), REPORTING_TASK_EDITOR_INFO)
        fresh = task_service.get_task_by_id(task.id)
        self.assertEqual(fresh.due_date, original_due)
        self.assertEqual(fresh.note, "Poznámka technika")

        with self.assertRaises(TaskReportingStateLocked):
            task_service.mark_completed(task.id)
        with self.assertRaises(TaskReportingStateLocked):
            task_service.cancel_task(task.id)
        with self.assertRaises(TaskReportingStateLocked):
            task_service.reopen_task(task.id)
        self.assertIn(
            REPORTING_TASK_EDITOR_INFO,
            task_service.deletion_reasons(task.id),
        )
        with self.assertRaises(TaskDeleteBlocked):
            task_service.delete_task(task.id)
        self.assertIsNotNone(task_service.get_task_by_id(task.id))
        self.assertFalse(task_service.get_task_by_id(task.id).completed)
        self.assertFalse(task_service.get_task_by_id(task.id).canceled)

    def test_manual_accident_task_stays_editable(self) -> None:
        accident = self._create(druh_urazu=KIND_UP_TO_3, dpn_do=date(2026, 4, 2))
        manual = task_service.create_task(
            title="Kontrola pracoviště po úrazu",
            due_date=date(2026, 5, 1),
            source_module=ENTITY_ACCIDENT,
            source_record_id=accident.id,
            note="původní",
        )
        updated = task_service.update_task(
            manual.id,
            title=manual.title,
            due_date=date(2026, 6, 2),
            completed=True,
            note="doplněno ručně",
        )
        self.assertTrue(updated.completed)
        self.assertEqual(updated.due_date, date(2026, 6, 2))
        self.assertEqual(updated.note, "doplněno ručně")
        self.assertNotIn(REPORTING_TASK_EDITOR_INFO, task_service.deletion_reasons(manual.id))

        free = task_service.create_task(title="Vlastní úkol", due_date=date(2026, 7, 1))
        self.assertTrue(task_service.mark_completed(free.id))
        self.assertTrue(task_service.reopen_task(free.id))
        task_service.delete_task(free.id)
        self.assertIsNone(task_service.get_task_by_id(free.id))

    def test_sync_follows_completion_date_and_keeps_note(self) -> None:
        accident = self._create()
        notice = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)[0]
        record = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)[0]
        task_service.update_task(
            notice.id,
            title=notice.title,
            description=notice.description or "",
            priority="Vysoká",
            due_date=notice.due_date,
            remind_from=date(2026, 4, 2),
            completed=False,
            note="ohlášení – poznámka",
            requires_verification=False,
            canceled=False,
        )
        task_service.update_task(
            record.id,
            title=record.title,
            description=record.description or "",
            priority=record.priority or "Normální",
            due_date=record.due_date,
            remind_from=date(2026, 4, 3),
            completed=False,
            note="záznam – poznámka",
            requires_verification=False,
            canceled=False,
        )
        saved = self._saved(accident.id)
        done = self._with_dates(
            accident,
            saved,
            done_prefixes={SECTION_OHLASENI, *_RECORD_SECTIONS},
        )
        accident_reporting_task_service.sync_for_accident(accident, saved_data=done)
        notice_done = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)
        record_done = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)
        self.assertEqual(len(notice_done), 1)
        self.assertEqual(len(record_done), 1)
        self.assertTrue(notice_done[0].completed)
        self.assertTrue(record_done[0].completed)
        self.assertEqual(notice_done[0].note, "ohlášení – poznámka")
        self.assertEqual(record_done[0].note, "záznam – poznámka")
        self.assertEqual(notice_done[0].remind_from, date(2026, 4, 2))
        self.assertEqual(record_done[0].remind_from, date(2026, 4, 3))
        self.assertEqual(notice_done[0].priority, "Vysoká")

        reopened = self._with_dates(accident, saved, done_prefixes=set())
        accident_reporting_task_service.sync_for_accident(accident, saved_data=reopened)
        notice_open = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)
        record_open = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)
        self.assertEqual(len(notice_open), 1)
        self.assertEqual(len(record_open), 1)
        self.assertFalse(notice_open[0].completed)
        self.assertFalse(record_open[0].completed)
        self.assertIsNone(notice_open[0].completed_date)
        self.assertEqual(notice_open[0].note, "ohlášení – poznámka")
        self.assertEqual(record_open[0].note, "záznam – poznámka")
        self.assertEqual(notice_open[0].remind_from, date(2026, 4, 2))
        self.assertEqual(notice_open[0].id, notice_done[0].id)
        self.assertEqual(record_open[0].id, record_done[0].id)

    def test_book_dialog_updates_task_when_date_is_entered_and_cleared(self) -> None:
        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ):
            accident = self._create(druh_urazu=KIND_UP_TO_3, dpn_do=date(2026, 4, 2))
            task = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)[0]
            task_service.update_task(
                task.id,
                title=task.title,
                description=task.description or "",
                priority=task.priority or "Normální",
                due_date=task.due_date,
                completed=False,
                note="nechat",
                requires_verification=False,
                canceled=False,
            )
            dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
            row = next(
                item for item in dialog.admin_ohlaseni_rows if item.get("key") == "oo_ohlaseni"
            )
            dialog._set_date_widget(row["datum"], date(2026, 4, 3))
            dialog.accept()

            done = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)
            self.assertEqual(len(done), 1)
            self.assertTrue(done[0].completed)
            self.assertEqual(done[0].note, "nechat")
            self.assertEqual(len(self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)), 0)

            again = SetreniDialog(accident=accident_service.get_by_id(accident.id))
            row = next(
                item for item in again.admin_ohlaseni_rows if item.get("key") == "oo_ohlaseni"
            )
            row["datum"].clear_date()
            again.accept()

        reopened = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)
        self.assertEqual(len(reopened), 1)
        self.assertEqual(reopened[0].id, done[0].id)
        self.assertFalse(reopened[0].completed)
        self.assertEqual(reopened[0].note, "nechat")

    def test_editor_shows_info_and_keeps_note_editable(self) -> None:
        accident = self._create(druh_urazu=KIND_UP_TO_3, dpn_do=date(2026, 4, 2))
        task = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)[0]
        due = task.due_date
        dialog = TaskDialog(task=task)
        info = dialog.findChild(QLabel, "reportingTaskInfo")
        self.assertIsNotNone(info)
        self.assertEqual(info.text(), REPORTING_TASK_EDITOR_INFO)
        self.assertTrue(dialog.title_edit.isReadOnly())
        self.assertTrue(dialog.due_date_edit.isReadOnly())
        self.assertFalse(dialog.completed_checkbox.isEnabled())
        self.assertFalse(dialog.canceled_checkbox.isEnabled())
        self.assertFalse(dialog.note_edit.isReadOnly())
        self.assertTrue(dialog.person_selector.isEnabled())
        dialog.note_edit.setPlainText("doplněno v editoru")
        self.assertTrue(dialog._persist())
        dialog.close()
        stored = task_service.get_task_by_id(task.id)
        self.assertEqual(stored.note, "doplněno v editoru")
        self.assertEqual(stored.due_date, due)
        self.assertFalse(stored.completed)

        manual = task_service.create_task(title="Vlastní úkol v editoru")
        manual_dialog = TaskDialog(task=manual)
        self.assertIsNone(manual_dialog.findChild(QLabel, "reportingTaskInfo"))
        self.assertFalse(manual_dialog.title_edit.isReadOnly())
        self.assertTrue(manual_dialog.completed_checkbox.isEnabled())
        self.assertTrue(manual_dialog.canceled_checkbox.isEnabled())
        manual_dialog.close()

    def test_task_list_disables_state_actions_only_for_reporting_tasks(self) -> None:
        accident = self._create(druh_urazu=KIND_UP_TO_3, dpn_do=date(2026, 4, 2))
        reporting = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)[0]
        manual = task_service.create_task(title="Ruční opatření")
        page = UkolyPage()
        self._select(page, reporting.id)
        self.assertFalse(page.completed_btn.isEnabled())
        self.assertFalse(page.reopen_btn.isEnabled())
        self.assertFalse(page.cancel_btn.isEnabled())
        self.assertFalse(page.delete_btn.isEnabled())
        self.assertTrue(page.edit_btn.isEnabled())
        self._select(page, manual.id)
        self.assertTrue(page.completed_btn.isEnabled())
        self.assertTrue(page.reopen_btn.isEnabled())
        self.assertTrue(page.cancel_btn.isEnabled())
        self.assertTrue(page.delete_btn.isEnabled())
        page.close()

    def _select(self, page: UkolyPage, task_id: int) -> None:
        for row in range(page.table.rowCount()):
            item = page.table.item(row, 0)
            if item is not None and item.text() == str(task_id):
                page.table.selectRow(row)
                return
        self.fail(f"řádek úkolu {task_id} není v seznamu")


if __name__ == "__main__":
    unittest.main()
