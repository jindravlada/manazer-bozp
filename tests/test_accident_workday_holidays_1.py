"""Lhůty Knihy úrazů v českých pracovních dnech a jednorázový posun aktivních úkolů."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from sqlalchemy import text

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-workday-holidays-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import (
        REPORTING_CZECH_WORKDAY_MIGRATION,
        _run_reporting_czech_workday_refresh_once,
        initialize_database,
    )

    initialize_database()

    from core.dashboard.attention_service import get_attention_items
    from core.database.session import get_session
    from core.shared.constants import ENTITY_ACCIDENT
    from core.shared.working_days import (
        add_czech_workdays,
        easter_sunday,
        is_czech_public_holiday,
    )
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_dpn_care import exam_deadline_from_return_date
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        OBLIGATION_POLICIE_ZASLANI,
        OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
        SECTION_OHLASENI,
        SECTION_ZAZNAM,
        add_workdays,
        applicable_obligations,
        dpn_distribution_reminder_due,
        dpn_signed_record_reminder_due,
        obligation_default_deadline,
        obligation_rows_for_summary,
        obligations_summary_state,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
        OHLASENI_TASK_TITLE_PREFIX,
        ZAZNAM_TASK_TITLE_PREFIX,
        accident_reporting_task_service,
    )
    from moduly.kniha_urazu.sluzby.accident_service import (
        VERIFY_ACCIDENT_KIND_TASK_TITLE_PREFIX,
        accident_service,
    )
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.ukoly.modely.task import Task
    from moduly.ukoly.sluzby.task_service import task_service


KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
EASTER_START = date(2026, 3, 17)
OLD_RECORD_DUE = date(2026, 4, 7)
NEW_RECORD_DUE = date(2026, 4, 9)
NOTICE_DUE = date(2026, 3, 18)


def _weekend_only(start: date, days: int) -> date:
    result = start
    added = 0
    while added < days:
        result += timedelta(days=1)
        if result.weekday() < 5:
            added += 1
    return result


class CzechWorkdayDeadlineTest(unittest.TestCase):
    def test_fixed_and_movable_holidays_and_year_boundary(self) -> None:
        self.assertEqual(easter_sunday(2026), date(2026, 4, 5))
        self.assertTrue(is_czech_public_holiday(date(2026, 4, 3)))
        self.assertTrue(is_czech_public_holiday(date(2026, 4, 6)))
        self.assertTrue(is_czech_public_holiday(date(2026, 5, 1)))
        self.assertTrue(is_czech_public_holiday(date(2026, 7, 6)))
        self.assertTrue(is_czech_public_holiday(date(2026, 12, 24)))
        self.assertTrue(is_czech_public_holiday(date(2026, 12, 25)))
        self.assertTrue(is_czech_public_holiday(date(2026, 1, 1)))

        self.assertEqual(add_workdays(EASTER_START, 1), NOTICE_DUE)
        self.assertEqual(add_workdays(EASTER_START, 15), NEW_RECORD_DUE)
        self.assertEqual(_weekend_only(EASTER_START, 15), OLD_RECORD_DUE)
        self.assertEqual(
            obligation_default_deadline(EASTER_START, section=SECTION_OHLASENI),
            NOTICE_DUE,
        )
        self.assertEqual(
            obligation_default_deadline(EASTER_START, section=SECTION_ZAZNAM),
            NEW_RECORD_DUE,
        )
        self.assertEqual(add_workdays(date(2026, 4, 14), 15), date(2026, 5, 6))
        self.assertEqual(add_workdays(date(2026, 6, 22), 15), date(2026, 7, 14))
        self.assertEqual(add_workdays(date(2026, 12, 4), 15), date(2026, 12, 29))
        self.assertEqual(add_workdays(date(2026, 12, 18), 15), date(2027, 1, 13))
        self.assertEqual(add_workdays(EASTER_START, 15), add_czech_workdays(EASTER_START, 15))

    def test_calendar_reminders_and_exam_keep_their_rules(self) -> None:
        accident = SimpleNamespace(
            druh_urazu=KIND_OVER_3,
            podezreni_trestny_cin="NE",
            dpn_od=date(2026, 12, 1),
            dpn_do=date(2026, 12, 20),
            accident_date=date(2026, 12, 1),
            dalsi_zamestnavatel_typ="",
        )
        saved = {
            "admin_zaslani": [
                {
                    "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                    "datum": "2026-12-23",
                    "predano": True,
                }
            ]
        }
        signed_due = dpn_signed_record_reminder_due(
            accident,
            saved,
            union_organization_active=False,
        )
        self.assertEqual(signed_due, date(2026, 12, 25))
        self.assertEqual(signed_due, date(2026, 12, 23) + timedelta(days=2))

        saved["dpn_record_update"] = {
            "signed_record_done": True,
            "signed_record_date": "2026-12-24",
        }
        distribution_due = dpn_distribution_reminder_due(
            accident,
            saved,
            union_organization_active=False,
        )
        self.assertEqual(distribution_due, date(2026, 12, 26))

        self.assertEqual(
            exam_deadline_from_return_date(date(2026, 12, 23)),
            "2027-01-04",
        )


class ReportingDeadlineUpgradeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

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
            "accident_date": EASTER_START,
            "accident_time": "10:00",
            "popis_urazoveho_deje": "Pád",
            "dpn_od": EASTER_START,
            "dpn_do": date(2026, 3, 27),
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

    def _store(self, accident_id: int, payload: dict) -> None:
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(payload, ensure_ascii=False),
        )

    def _tasks(self, accident_id: int, prefix: str) -> list:
        return [
            task
            for task in task_service.list_by_source(ENTITY_ACCIDENT, accident_id)
            if (task.title or "").startswith(prefix)
        ]

    def _rewrite(self, task_id: int, **fields) -> Task:
        task = task_service.repository.get_by_id(task_id)
        for name, value in fields.items():
            setattr(task, name, value)
        return task_service.repository.update(task)

    def _clear_migration_flag(self) -> None:
        with get_session() as session:
            session.execute(
                text("DELETE FROM data_migration_flags WHERE name = :name"),
                {"name": REPORTING_CZECH_WORKDAY_MIGRATION},
            )
            session.commit()

    def _open_record_case(self):
        accident = self._create()
        saved = self._saved(accident.id)
        saved["admin_ohlaseni"] = [
            {
                "key": "oo_ohlaseni",
                "section": SECTION_OHLASENI,
                "datum": "2026-03-18",
                "lhuta": NOTICE_DUE.isoformat(),
            }
        ]
        self._store(accident.id, saved)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ):
            accident_reporting_task_service.sync_for_accident(accident, saved_data=saved)
        record = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)[0]
        self._rewrite(
            record.id,
            due_date=OLD_RECORD_DUE,
            note="nechat u úkolu",
            priority="Vysoká",
            remind_from=date(2026, 4, 1),
            responsible_person="Eva Nováková",
        )
        notice = self._tasks(accident.id, OHLASENI_TASK_TITLE_PREFIX)[0]
        return accident, notice

    def test_active_task_moves_once_and_other_tasks_stay(self) -> None:
        accident, notice = self._open_record_case()
        manual = task_service.create_task(
            title="Vlastní úkol k úrazu",
            due_date=OLD_RECORD_DUE,
            note="ruční",
            priority="Nízká",
            remind_from=date(2026, 4, 2),
            responsible_person_id=None,
        )
        verify = task_service.create_task(
            title=f"{VERIFY_ACCIDENT_KIND_TASK_TITLE_PREFIX} č. {accident.number}",
            due_date=EASTER_START + timedelta(days=5),
            source_module=ENTITY_ACCIDENT,
            source_record_id=accident.id,
            note="druh zatím ne",
            requires_verification=False,
        )
        canceled_accident = self._create(jmeno_prijmeni="Zrušený termín")
        canceled = self._tasks(canceled_accident.id, ZAZNAM_TASK_TITLE_PREFIX)[0]
        self._rewrite(
            canceled.id,
            due_date=OLD_RECORD_DUE,
            canceled=True,
            note="zrušeno dřív",
        )
        done_accident = self._create(jmeno_prijmeni="Hotový termín")
        done = self._tasks(done_accident.id, ZAZNAM_TASK_TITLE_PREFIX)[0]
        self._rewrite(
            done.id,
            due_date=OLD_RECORD_DUE,
            completed=True,
            completed_date=date(2026, 4, 2),
            note="už hotovo",
        )

        updated = accident_reporting_task_service.refresh_active_reporting_deadlines()
        self.assertEqual(updated, 1)

        record = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)
        self.assertEqual(len(record), 1)
        self.assertEqual(record[0].due_date, NEW_RECORD_DUE)
        self.assertFalse(record[0].completed)
        self.assertFalse(record[0].canceled)
        self.assertEqual(record[0].note, "nechat u úkolu")
        self.assertEqual(record[0].priority, "Vysoká")
        self.assertEqual(record[0].remind_from, date(2026, 4, 1))
        self.assertEqual(record[0].responsible_person, "Eva Nováková")

        notice_after = task_service.repository.get_by_id(notice.id)
        self.assertTrue(notice_after.completed)
        self.assertEqual(notice_after.due_date, NOTICE_DUE)

        manual_after = task_service.get_task_by_id(manual.id)
        self.assertEqual(manual_after.due_date, OLD_RECORD_DUE)
        self.assertEqual(manual_after.note, "ruční")
        verify_after = task_service.get_task_by_id(verify.id)
        self.assertEqual(verify_after.due_date, EASTER_START + timedelta(days=5))
        self.assertEqual(verify_after.note, "druh zatím ne")

        canceled_after = task_service.repository.get_by_id(canceled.id)
        self.assertTrue(canceled_after.canceled)
        self.assertEqual(canceled_after.due_date, OLD_RECORD_DUE)
        self.assertEqual(canceled_after.note, "zrušeno dřív")
        done_after = task_service.repository.get_by_id(done.id)
        self.assertTrue(done_after.completed)
        self.assertEqual(done_after.due_date, OLD_RECORD_DUE)
        self.assertEqual(done_after.completed_date, date(2026, 4, 2))
        self.assertEqual(done_after.note, "už hotovo")

        again = accident_reporting_task_service.refresh_active_reporting_deadlines()
        self.assertEqual(again, 0)
        self.assertEqual(
            self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)[0].id,
            record[0].id,
        )
        self.assertEqual(
            self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)[0].due_date,
            NEW_RECORD_DUE,
        )

        saved = self._saved(accident.id)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ):
            rows = obligation_rows_for_summary(
                accident,
                saved,
                union_organization_active=True,
            )
            state = obligations_summary_state(
                accident,
                rows,
                date(2026, 4, 8),
                saved_data=saved,
                union_organization_active=True,
            )
        record_row = next(
            row for row in rows if row.get("key") == OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU
        )
        self.assertEqual(record_row["lhuta"], NEW_RECORD_DUE.isoformat())
        self.assertEqual(state, "waiting")
        attention = {
            item.title: item.date
            for item in get_attention_items(today=date(2026, 4, 8))
            if item.source_id == record[0].id
        }
        self.assertEqual(attention[record[0].title], NEW_RECORD_DUE)

    def test_startup_refresh_is_repeatable(self) -> None:
        accident, _notice = self._open_record_case()
        record = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)[0]
        self.assertEqual(record.due_date, OLD_RECORD_DUE)
        self._clear_migration_flag()

        first = _run_reporting_czech_workday_refresh_once()
        self.assertEqual(first, 1)
        moved = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)[0]
        self.assertEqual(moved.id, record.id)
        self.assertEqual(moved.due_date, NEW_RECORD_DUE)
        self.assertEqual(moved.note, "nechat u úkolu")

        second = _run_reporting_czech_workday_refresh_once()
        self.assertEqual(second, 0)
        again = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)
        self.assertEqual(len(again), 1)
        self.assertEqual(again[0].id, record.id)
        self.assertEqual(again[0].due_date, NEW_RECORD_DUE)
        self.assertEqual(again[0].priority, "Vysoká")
        self.assertEqual(again[0].remind_from, date(2026, 4, 1))

    def test_fulfilled_deadline_survives_reopen_and_save(self) -> None:
        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ):
            accident = self._create()
            saved = self._saved(accident.id)
            rows = []
            for item in applicable_obligations(
                accident,
                saved_data=saved,
                union_organization_active=True,
            ):
                rows.append(
                    {
                        "key": item.key,
                        "nazev": item.label,
                        "section": item.section,
                        "datum": "2026-04-02",
                        "lhuta": (
                            OLD_RECORD_DUE.isoformat()
                            if item.section != SECTION_OHLASENI
                            else NOTICE_DUE.isoformat()
                        ),
                        "upresneni": "původní",
                        "predano": False,
                    }
                )
            rows.append(
                {
                    "key": OBLIGATION_POLICIE_ZASLANI,
                    "nazev": "Policie ČR – zaslání záznamu o pracovním úrazu",
                    "section": "odeslani",
                    "lhuta": OLD_RECORD_DUE.isoformat(),
                    "datum": "",
                    "upresneni": "mimo povinnost",
                    "predano": False,
                }
            )
            saved["admin_pripad_uzavren"] = "NE"
            saved["admin_ohlaseni"] = [row for row in rows if row["section"] == SECTION_OHLASENI]
            saved["admin_zaslani"] = [row for row in rows if row["section"] != SECTION_OHLASENI]
            self._store(accident.id, saved)
            for task in task_service.list_by_source(ENTITY_ACCIDENT, accident.id):
                if (task.title or "").startswith(ZAZNAM_TASK_TITLE_PREFIX):
                    self._rewrite(
                        task.id,
                        due_date=OLD_RECORD_DUE,
                        completed=True,
                        completed_date=date(2026, 4, 2),
                        note="historie záznamu",
                    )
                elif (task.title or "").startswith(OHLASENI_TASK_TITLE_PREFIX):
                    self._rewrite(
                        task.id,
                        due_date=NOTICE_DUE,
                        completed=True,
                        completed_date=date(2026, 3, 18),
                        note="historie ohlášení",
                    )

            dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
            row = next(
                item
                for item in dialog.admin_zaznam_rows
                if item.get("key") == OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU
            )
            self.assertEqual(dialog._admin_date_value(row["lhuta"]), OLD_RECORD_DUE)
            self.assertEqual(dialog._admin_date_value(row["datum"]), date(2026, 4, 2))
            row["upresneni"].setText("doplněno po otevření")
            dialog.accept()

            stored = self._saved(accident.id)
            combined = {
                item.get("key"): item
                for item in (stored.get("admin_ohlaseni") or [])
                + (stored.get("admin_zaslani") or [])
            }
            self.assertEqual(
                combined[OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU]["lhuta"],
                OLD_RECORD_DUE.isoformat(),
            )
            self.assertEqual(
                combined[OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU]["datum"],
                "2026-04-02",
            )
            self.assertEqual(
                combined[OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU]["upresneni"],
                "doplněno po otevření",
            )
            self.assertEqual(
                combined[OBLIGATION_POLICIE_ZASLANI]["lhuta"],
                OLD_RECORD_DUE.isoformat(),
            )
            self.assertEqual(stored.get("admin_pripad_uzavren"), "NE")
            fresh = accident_service.get_by_id(accident.id)
            self.assertFalse(fresh.closed)

            again = SetreniDialog(accident=fresh)
            row = next(
                item
                for item in again.admin_zaznam_rows
                if item.get("key") == OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU
            )
            self.assertEqual(again._admin_date_value(row["lhuta"]), OLD_RECORD_DUE)
            again.accept()

        reloaded = self._saved(accident.id)
        combined = {
            item.get("key"): item
            for item in (reloaded.get("admin_ohlaseni") or [])
            + (reloaded.get("admin_zaslani") or [])
        }
        self.assertEqual(
            combined[OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU]["lhuta"],
            OLD_RECORD_DUE.isoformat(),
        )
        record_tasks = self._tasks(accident.id, ZAZNAM_TASK_TITLE_PREFIX)
        self.assertEqual(len(record_tasks), 1)
        self.assertTrue(record_tasks[0].completed)
        self.assertEqual(record_tasks[0].due_date, OLD_RECORD_DUE)
        self.assertEqual(record_tasks[0].note, "historie záznamu")
        self.assertEqual(record_tasks[0].completed_date, date(2026, 4, 2))


if __name__ == "__main__":
    unittest.main()
