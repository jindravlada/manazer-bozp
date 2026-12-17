"""Ověření druhu úrazu se dokončí jen při platně ukončené DPN do tří dnů."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from sqlalchemy import text

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="verify-kind-short-dpn-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import (
        VERIFY_KIND_SHORT_DPN_MIGRATION,
        _run_verify_kind_short_dpn_completion_once,
        initialize_database,
    )

    initialize_database()

    from core.dashboard.attention_service import get_attention_items
    from core.database.session import get_session
    from core.shared.constants import ENTITY_ACCIDENT
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.sluzby.accident_service import (
        VERIFY_ACCIDENT_KIND_TASK_TITLE_PREFIX,
        accident_service,
    )
    from moduly.ukoly.modely.task import Task
    from moduly.ukoly.sluzby.task_service import task_service


KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
KIND_SERIOUS = "závažný pracovní úraz (hospitalizace více než 5 po sobě jdoucích dnů)"


class VerifyKindShortDpnTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(Accident))
            session.commit()

    def _create_open(self, **extra):
        today = date.today()
        data = {
            "jmeno_prijmeni": "Krátká neschopnost",
            "accident_date": today,
            "druh_urazu": KIND_UP_TO_3,
            "dpn_od": today,
        }
        data.update(extra)
        return accident_service.create_accident(**data)

    def _verify_tasks(self, accident_id: int) -> list:
        return [
            task
            for task in task_service.list_by_source(ENTITY_ACCIDENT, accident_id)
            if (task.title or "").startswith(VERIFY_ACCIDENT_KIND_TASK_TITLE_PREFIX)
        ]

    def _stamp(self, task: Task) -> Task:
        task.note = "poznámka technika"
        task.priority = "Vysoká"
        task.remind_from = (task.due_date or date.today()) - timedelta(days=1)
        task.responsible_person = "Eva Nováková"
        return task_service.repository.update(task)

    def _attention_for(self, task_id: int):
        return [
            item
            for item in get_attention_items(today=date.today())
            if item.source_id == task_id and item.item_type == "task"
        ]

    def test_closed_dpn_completes_only_through_three_days(self) -> None:
        today = date.today()
        expectations = (
            (0, True),
            (1, True),
            (2, True),
            (3, False),
        )
        for offset, should_complete in expectations:
            start = today - timedelta(days=offset)
            accident = self._create_open(
                jmeno_prijmeni=f"Délka {offset + 1}",
                accident_date=start,
                dpn_od=start,
            )
            task = self._stamp(self._verify_tasks(accident.id)[0])
            self.assertEqual(task.computed_status, "Aktivní")
            self.assertEqual(self._attention_for(task.id)[0].status, "Aktivní")

            saved = accident_service.update_accident(
                accident.id,
                dpn_do=today,
            )
            fresh = self._verify_tasks(accident.id)
            self.assertEqual(len(fresh), 1)
            self.assertEqual(fresh[0].id, task.id)
            self.assertEqual(fresh[0].note, "poznámka technika")
            self.assertEqual(fresh[0].priority, "Vysoká")
            self.assertEqual(fresh[0].responsible_person, "Eva Nováková")
            self.assertEqual(saved.druh_urazu, KIND_UP_TO_3)
            self.assertEqual(saved.dpn_od, start)
            self.assertEqual(saved.dpn_do, today)
            self.assertFalse(saved.closed)
            if should_complete:
                self.assertTrue(fresh[0].completed)
                self.assertEqual(fresh[0].computed_status, "Ukončeno")
                self.assertEqual(self._attention_for(fresh[0].id), [])
            else:
                self.assertFalse(fresh[0].completed)
                self.assertEqual(fresh[0].computed_status, "Aktivní")
                self.assertEqual(self._attention_for(fresh[0].id)[0].status, "Aktivní")
                self.assertEqual(self._attention_for(fresh[0].id)[0].date, fresh[0].due_date)

    def test_open_invalid_and_kind_change(self) -> None:
        today = date.today()
        ongoing = self._create_open()
        self.assertEqual(len(self._verify_tasks(ongoing.id)), 1)
        self.assertFalse(self._verify_tasks(ongoing.id)[0].completed)

        missing_start = self._create_open(jmeno_prijmeni="Bez začátku")
        accident_service.update_accident(
            missing_start.id,
            dpn_od=None,
            dpn_do=today,
        )
        self.assertFalse(self._verify_tasks(missing_start.id)[0].completed)

        reversed_dates = self._create_open(jmeno_prijmeni="Obrácený interval")
        accident_service.update_accident(
            reversed_dates.id,
            dpn_od=today,
            dpn_do=today - timedelta(days=1),
        )
        self.assertFalse(self._verify_tasks(reversed_dates.id)[0].completed)

        future = self._create_open(jmeno_prijmeni="Budoucí konec")
        accident_service.update_accident(
            future.id,
            dpn_do=today + timedelta(days=5),
        )
        self.assertFalse(self._verify_tasks(future.id)[0].completed)

        before_accident = self._create_open(jmeno_prijmeni="Před úrazem")
        accident_service.update_accident(
            before_accident.id,
            dpn_od=today - timedelta(days=2),
            dpn_do=today - timedelta(days=1),
        )
        self.assertFalse(self._verify_tasks(before_accident.id)[0].completed)
        self.assertEqual(
            accident_service.get_by_id(before_accident.id).druh_urazu,
            KIND_UP_TO_3,
        )

        changed = self._create_open(jmeno_prijmeni="Změna druhu")
        task = self._stamp(self._verify_tasks(changed.id)[0])
        accident_service.update_accident(changed.id, druh_urazu=KIND_OVER_3, dpn_do=None)
        done = self._verify_tasks(changed.id)[0]
        self.assertEqual(done.id, task.id)
        self.assertFalse(done.completed)
        self.assertIn("nepřesahuje hranici 3 kalendářních dnů", done.description)
        self.assertEqual(done.note, "poznámka technika")
        self.assertEqual(done.priority, "Vysoká")

        serious = self._create_open(jmeno_prijmeni="Závažný")
        accident_service.update_accident(serious.id, druh_urazu=KIND_SERIOUS)
        self.assertTrue(self._verify_tasks(serious.id)[0].completed)

        back = self._create_open(jmeno_prijmeni="Zpět na krátký druh")
        accident_service.update_accident(back.id, druh_urazu=KIND_OVER_3)
        accident_service.update_accident(back.id, druh_urazu=KIND_UP_TO_3, dpn_od=today)
        reopened = self._verify_tasks(back.id)
        self.assertEqual(len(reopened), 1)
        self.assertFalse(reopened[0].completed)

    def test_clearing_or_lengthening_end_date_reopens_same_task(self) -> None:
        today = date.today()
        start = today - timedelta(days=1)
        accident = self._create_open(
            jmeno_prijmeni="Oprava konce",
            accident_date=start,
            dpn_od=start,
        )
        original = self._stamp(self._verify_tasks(accident.id)[0])
        accident_service.update_accident(accident.id, dpn_do=today)
        completed = self._verify_tasks(accident.id)[0]
        self.assertTrue(completed.completed)
        self.assertEqual(completed.id, original.id)
        self.assertEqual(self._attention_for(completed.id), [])

        accident_service.update_accident(accident.id, dpn_do=None)
        reopened = self._verify_tasks(accident.id)
        self.assertEqual(len(reopened), 1)
        self.assertEqual(reopened[0].id, original.id)
        self.assertFalse(reopened[0].completed)
        self.assertFalse(reopened[0].canceled)
        self.assertEqual(reopened[0].computed_status, "Aktivní")
        self.assertEqual(reopened[0].note, "poznámka technika")
        self.assertEqual(reopened[0].priority, "Vysoká")
        self.assertEqual(reopened[0].responsible_person, "Eva Nováková")
        self.assertEqual(reopened[0].remind_from, original.remind_from)
        self.assertEqual(self._attention_for(reopened[0].id)[0].status, "Aktivní")
        self.assertEqual(self._attention_for(reopened[0].id)[0].date, reopened[0].due_date)
        stored = accident_service.get_by_id(accident.id)
        self.assertIsNone(stored.dpn_do)
        self.assertEqual(stored.druh_urazu, KIND_UP_TO_3)
        self.assertFalse(stored.closed)

        accident_service.update_accident(accident.id, dpn_do=start)
        self.assertTrue(self._verify_tasks(accident.id)[0].completed)
        longer = start - timedelta(days=2)
        accident_service.update_accident(
            accident.id,
            accident_date=longer,
            dpn_od=longer,
            dpn_do=today,
        )
        stretched = self._verify_tasks(accident.id)
        self.assertEqual(len(stretched), 1)
        self.assertEqual(stretched[0].id, original.id)
        self.assertFalse(stretched[0].completed)
        self.assertEqual(stretched[0].note, "poznámka technika")
        self.assertEqual(stretched[0].responsible_person, "Eva Nováková")
        self.assertEqual(
            accident_service.get_by_id(accident.id).druh_urazu,
            KIND_UP_TO_3,
        )

    def test_upgrade_completes_only_matching_active_tasks_and_is_repeatable(self) -> None:
        today = date.today()
        start = today - timedelta(days=1)
        short = self._create_open(
            jmeno_prijmeni="Migrace krátká",
            accident_date=start,
            dpn_od=start,
        )
        short_task = self._stamp(self._verify_tasks(short.id)[0])
        short.dpn_do = today
        accident_service.repository.update(short)

        long_start = today - timedelta(days=3)
        longer = self._create_open(
            jmeno_prijmeni="Migrace čtyři dny",
            accident_date=long_start,
            dpn_od=long_start,
        )
        longer.dpn_do = today
        accident_service.repository.update(longer)

        historical = self._create_open(jmeno_prijmeni="Už dokončeno")
        historical_task = self._verify_tasks(historical.id)[0]
        historical_task.completed = True
        historical_task.completed_date = date(2026, 1, 15)
        historical_task.note = "historie"
        task_service.repository.update(historical_task)
        historical.dpn_do = today
        accident_service.repository.update(historical)

        canceled_accident = self._create_open(jmeno_prijmeni="Zrušený úkol")
        canceled = self._verify_tasks(canceled_accident.id)[0]
        canceled.canceled = True
        canceled.note = "zrušeno"
        task_service.repository.update(canceled)
        canceled_accident.dpn_do = today
        accident_service.repository.update(canceled_accident)

        manual = task_service.create_task(
            title="Vlastní úkol",
            due_date=today,
            note="ruční",
        )

        with get_session() as session:
            session.execute(
                text("DELETE FROM data_migration_flags WHERE name = :name"),
                {"name": VERIFY_KIND_SHORT_DPN_MIGRATION},
            )
            session.commit()

        self.assertEqual(self._attention_for(short_task.id)[0].status, "Aktivní")
        first = _run_verify_kind_short_dpn_completion_once()
        self.assertEqual(first, 1)

        done = self._verify_tasks(short.id)[0]
        self.assertEqual(done.id, short_task.id)
        self.assertTrue(done.completed)
        self.assertEqual(done.computed_status, "Ukončeno")
        self.assertEqual(done.note, "poznámka technika")
        self.assertEqual(done.priority, "Vysoká")
        self.assertEqual(done.responsible_person, "Eva Nováková")
        self.assertEqual(self._attention_for(done.id), [])
        stored = accident_service.get_by_id(short.id)
        self.assertEqual(stored.druh_urazu, KIND_UP_TO_3)
        self.assertEqual(stored.dpn_od, start)
        self.assertEqual(stored.dpn_do, today)
        self.assertFalse(stored.closed)

        still_open = self._verify_tasks(longer.id)[0]
        self.assertFalse(still_open.completed)
        self.assertEqual(still_open.computed_status, "Aktivní")
        self.assertEqual(self._attention_for(still_open.id)[0].status, "Aktivní")

        kept = self._verify_tasks(historical.id)[0]
        self.assertTrue(kept.completed)
        self.assertEqual(kept.completed_date, date(2026, 1, 15))
        self.assertEqual(kept.note, "historie")

        canceled_after = self._verify_tasks(canceled_accident.id)[0]
        self.assertTrue(canceled_after.canceled)
        self.assertEqual(canceled_after.note, "zrušeno")
        self.assertFalse(canceled_after.completed)

        self.assertEqual(task_service.get_task_by_id(manual.id).note, "ruční")
        self.assertFalse(task_service.get_task_by_id(manual.id).completed)

        second = _run_verify_kind_short_dpn_completion_once()
        self.assertEqual(second, 0)
        again = self._verify_tasks(short.id)
        self.assertEqual(len(again), 1)
        self.assertEqual(again[0].id, short_task.id)
        self.assertTrue(again[0].completed)
        self.assertEqual(
            accident_service.complete_active_verify_tasks_for_confirmed_short_dpn(),
            0,
        )


if __name__ == "__main__":
    unittest.main()
