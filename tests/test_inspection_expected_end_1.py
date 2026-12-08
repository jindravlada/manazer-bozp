"""Plánované datum prověrky, předpokládaný konec a historická data."""

from __future__ import annotations

import hashlib
import importlib
import inspect
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFormLayout, QGroupBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.temp_dir_helpers import create_tracked_temp_dir

_TMP = create_tracked_temp_dir()

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)
    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.dashboard.attention_item import (
        ITEM_TYPE_AUDIT,
        ITEM_TYPE_INSPECTION,
        SOURCE_LABEL_INSPECTION,
    )
    from core.dashboard.attention_service import (
        count_overdue_attention_items,
        get_attention_items,
        planned_audit_reminder_items,
        planned_inspection_reminder_items,
    )
    from core.dashboard.widget_calendar_placeholder import build_calendar_day_data
    from core.dashboard.widget_today import TodayWidget
    from core.dashboard.widget_upcoming_tasks import (
        COL_DUE as UPCOMING_DUE,
        COL_TITLE as UPCOMING_TITLE,
        COL_TYPE as UPCOMING_TYPE,
        UpcomingTasksWidget,
    )
    from core.database.session import get_session
    from core.database.upgrade_guard import prepare_database_for_startup
    from core.shared.constants import SETTLEMENT_SOURCE_PROVERKY
    from core.shared.sluzby.finding_settlement_overview_service import (
        finding_settlement_overview_service,
    )
    from moduly.agenda.constants import (
        ITEM_TYPE_INSPECTION_PLAN,
        ITEM_TYPE_TASK,
        ITEM_TYPE_MEETING,
        STATUS_MODE_ACTIVE,
        STATUS_MODE_ALL,
        STATUS_MODE_DONE,
        TYPE_LABEL_PLAN,
    )
    from moduly.agenda.sluzby.agenda_service import agenda_service
    from moduly.audity.sluzby.audit_service import audit_service
    from moduly.proverky.constants import (
        INSPECTION_EXPECTED_END_BEFORE_START_MESSAGE,
        INSPECTION_STATUS_DOKONCENO,
        INSPECTION_STATUS_PLANOVANO,
        INSPECTION_STATUS_PROBIHA,
    )
    from moduly.proverky.sluzby.bozp_annual_export_context_service import (
        _inspection_year,
    )
    from moduly.proverky.sluzby.bozp_inspection_export_context_service import (
        bozp_inspection_export_context_service,
    )
    from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
    from moduly.proverky.sluzby.inspection_expected_end_1_schema_migration import (
        apply_inspection_expected_end_1_schema_ddl,
        needs_inspection_expected_end_1_schema,
        prepare_inspection_expected_end_1_schema,
        schema_is_present,
    )
    from moduly.proverky.ui.bozp_inspection_conclusion_widget import (
        BozpInspectionConclusionWidget,
    )
    from moduly.proverky.ui.bozp_inspection_spis_widget import BozpInspectionSpisWidget


_APP = QApplication.instance() or QApplication([])
_PLANNED = date(2026, 12, 10)
_TODAY = date(2026, 12, 1)


def _column_meta(database: Path, column: str):
    connection = sqlite3.connect(str(database))
    try:
        for row in connection.execute("PRAGMA table_info(bozp_inspections)").fetchall():
            if row[1] == column:
                return row
        return None
    finally:
        connection.close()


def _rows(database: Path) -> list[tuple]:
    connection = sqlite3.connect(str(database))
    try:
        return connection.execute(
            """
            SELECT id, number, year, planned_month, inspection_date, started_at,
                   finished_at, status, inspection_type, workplace_id,
                   workplace_name, title, silne_stranky, doporuceni_vedouciho,
                   notes_mode, created_at, updated_at
            FROM bozp_inspections
            ORDER BY id
            """
        ).fetchall()
    finally:
        connection.close()


class InspectionExpectedEndMigrationTestCase(unittest.TestCase):
    def test_migration_on_isolated_copy_keeps_historical_values(self) -> None:
        source_root = Path(tempfile.mkdtemp(prefix="inspection-expected-end-src-"))
        source_db = source_root / "data.sqlite"
        connection = sqlite3.connect(str(source_db))
        try:
            connection.execute(
                """
                CREATE TABLE bozp_inspections (
                    id INTEGER PRIMARY KEY,
                    number VARCHAR(30) DEFAULT '',
                    year INTEGER,
                    planned_month INTEGER,
                    inspection_date DATE,
                    started_at DATE,
                    finished_at DATE,
                    status VARCHAR(30) NOT NULL,
                    inspection_type VARCHAR(30) NOT NULL,
                    workplace_id INTEGER,
                    workplace_name VARCHAR(150) DEFAULT '',
                    title VARCHAR(250) DEFAULT '',
                    silne_stranky TEXT DEFAULT '' NOT NULL,
                    doporuceni_vedouciho TEXT DEFAULT '' NOT NULL,
                    notes_mode VARCHAR(40),
                    created_at DATETIME,
                    updated_at DATETIME
                )
                """
            )
            connection.executemany(
                """
                INSERT INTO bozp_inspections (
                    id, number, year, planned_month, inspection_date, started_at,
                    finished_at, status, inspection_type, workplace_id,
                    workplace_name, title, silne_stranky, doporuceni_vedouciho,
                    notes_mode, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        1, "1/2024", 2024, 4, "2024-04-20", None, None,
                        "Plánováno", "Řádná", 7, "Sklad", "Jarní", "silné", "",
                        None, "2024-01-01 08:00:00", "2024-01-02 08:00:00",
                    ),
                    (
                        2, "2/2024", 2024, 5, "2024-05-01", "2024-05-11", None,
                        "Probíhá", "Řádná", 8, "Dílna", "Rozdílná data", "a", "b",
                        "section_summary_v1", "2024-05-01 08:00:00", "2024-05-11 08:00:00",
                    ),
                    (
                        3, "3/2023", 2023, 12, "2023-12-01", "2023-12-04", "2023-12-09",
                        "Dokončeno", "Mimořádná", None, "", "Hotová", "", "závěr",
                        None, "2023-12-01 08:00:00", "2023-12-09 08:00:00",
                    ),
                    (
                        4, "4/2022", 2022, 6, None, None, None,
                        "Plánováno", "Řádná", None, "Jen měsíc", "", "", "",
                        None, "2022-01-01 08:00:00", "2022-01-01 08:00:00",
                    ),
                    (
                        5, "5/2021", 2021, None, None, None, "2021-03-03",
                        "Dokončeno", "Řádná", 1, "Bez zahájení", "Konec", "", "",
                        None, "2021-03-01 08:00:00", "2021-03-03 08:00:00",
                    ),
                ],
            )
            connection.commit()
        finally:
            connection.close()

        original_rows = _rows(source_db)
        original_hash = hashlib.sha256(source_db.read_bytes()).hexdigest()
        workspace = Path(tempfile.mkdtemp(prefix="inspection-expected-end-copy-"))
        database = workspace / "data.sqlite"
        shutil.copy2(source_db, database)

        self.assertTrue(needs_inspection_expected_end_1_schema(database))
        result = prepare_inspection_expected_end_1_schema(
            workspace_root=workspace,
            database_path=database,
        )
        self.assertTrue(result.migrated)
        assert result.pre_migration_backup_path is not None
        self.assertTrue(result.pre_migration_backup_path.is_file())
        self.assertTrue(schema_is_present(database))
        self.assertEqual(_rows(database), original_rows)
        self.assertEqual(hashlib.sha256(source_db.read_bytes()).hexdigest(), original_hash)

        meta = _column_meta(database, "expected_end_date")
        assert meta is not None
        self.assertEqual(str(meta[2]).upper(), "DATE")
        self.assertEqual(int(meta[3]), 0)
        self.assertIsNone(meta[4])

        connection = sqlite3.connect(str(database))
        try:
            ends = connection.execute(
                "SELECT id, expected_end_date FROM bozp_inspections ORDER BY id"
            ).fetchall()
        finally:
            connection.close()
        self.assertEqual([row[1] for row in ends], [None, None, None, None, None])

        second = prepare_inspection_expected_end_1_schema(
            workspace_root=workspace,
            database_path=database,
        )
        self.assertFalse(second.migrated)
        apply_inspection_expected_end_1_schema_ddl(database)
        connection = sqlite3.connect(str(database))
        try:
            still_null = connection.execute(
                "SELECT expected_end_date FROM bozp_inspections ORDER BY id"
            ).fetchall()
        finally:
            connection.close()
        self.assertEqual([row[0] for row in still_null], [None, None, None, None, None])
        self.assertEqual(_rows(database), original_rows)

        from moduly.proverky.sluzby.inspection_expected_end_1_schema_migration import (
            INSPECTION_EXPECTED_END_COLUMNS,
        )

        self.assertEqual(INSPECTION_EXPECTED_END_COLUMNS, (("expected_end_date", "expected_end_date DATE"),))
        source = inspect.getsource(apply_inspection_expected_end_1_schema_ddl)
        self.assertNotIn("DEFAULT", source.upper())
        self.assertNotIn("UPDATE", source.upper())
        startup = inspect.getsource(prepare_database_for_startup)
        self.assertGreaterEqual(startup.count("prepare_inspection_expected_end_1_schema("), 2)
        self.assertGreater(
            startup.rfind("prepare_proverky_planned_section_summary_migration("),
            startup.rfind("prepare_audit_proverky_section_note_schema("),
        )


class InspectionExpectedEndBehaviorTestCase(unittest.TestCase):
    def test_dates_stay_independent_and_status_rules_do_not_change(self) -> None:
        planned = bozp_inspection_service.create_inspection(
            workplace_name="Historický plán",
            year=2024,
            planned_month=4,
            inspection_date=date(2024, 4, 20),
        )
        self.assertIsNone(planned.expected_end_date)
        self.assertIsNone(planned.started_at)
        self.assertEqual(planned.inspection_date, date(2024, 4, 20))
        self.assertEqual(planned.planned_month, 4)
        self.assertEqual(planned.status, INSPECTION_STATUS_PLANOVANO)

        with self.assertRaises(ValueError) as raised:
            bozp_inspection_service.update_inspection(
                planned.id,
                expected_end_date=date(2024, 4, 1),
                started_at=date(2024, 4, 10),
            )
        self.assertEqual(str(raised.exception), INSPECTION_EXPECTED_END_BEFORE_START_MESSAGE)
        fresh = bozp_inspection_service.get_by_id(planned.id)
        assert fresh is not None
        self.assertIsNone(fresh.started_at)
        self.assertIsNone(fresh.expected_end_date)
        self.assertEqual(fresh.status, INSPECTION_STATUS_PLANOVANO)

        running = bozp_inspection_service.create_inspection(
            workplace_name="Rozdílná data",
            year=2024,
            planned_month=5,
            inspection_date=date(2024, 5, 1),
            started_at=date(2024, 5, 11),
            expected_end_date=date(2024, 5, 20),
        )
        self.assertEqual(running.status, INSPECTION_STATUS_PROBIHA)
        self.assertEqual(running.inspection_date, date(2024, 5, 1))
        self.assertEqual(running.started_at, date(2024, 5, 11))
        self.assertEqual(running.expected_end_date, date(2024, 5, 20))
        self.assertIsNone(running.finished_at)

        titled = bozp_inspection_service.update_inspection(running.id, title="Beze změny termínů")
        assert titled is not None
        self.assertEqual(titled.inspection_date, date(2024, 5, 1))
        self.assertEqual(titled.started_at, date(2024, 5, 11))
        self.assertEqual(titled.expected_end_date, date(2024, 5, 20))
        self.assertEqual(titled.status, INSPECTION_STATUS_PROBIHA)

        expected_only = bozp_inspection_service.create_inspection(
            workplace_name="Jen předpoklad",
            inspection_date=_PLANNED,
            expected_end_date=date(2026, 12, 18),
        )
        self.assertIsNone(expected_only.started_at)
        self.assertEqual(expected_only.status, INSPECTION_STATUS_PLANOVANO)

        finished = bozp_inspection_service.create_inspection(
            workplace_name="Dokončená bez zahájení",
            inspection_date=date(2023, 12, 1),
            finished_at=date(2023, 12, 9),
        )
        self.assertEqual(finished.status, INSPECTION_STATUS_DOKONCENO)
        self.assertIsNone(finished.expected_end_date)

    def test_editor_matches_audit_terms_and_keeps_real_end_on_conclusion(self) -> None:
        spis = BozpInspectionSpisWidget()
        terms = next(box for box in spis.findChildren(QGroupBox) if box.title() == "Termíny")
        form = terms.layout()
        assert isinstance(form, QFormLayout)
        labels = [
            form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text()
            for row in range(form.rowCount())
        ]
        self.assertEqual(
            labels,
            [
                "Plánované datum:",
                "Datum zahájení:",
                "Předpokládané datum ukončení:",
            ],
        )

        inspection = bozp_inspection_service.create_inspection(
            workplace_name="Editor",
            inspection_date=date(2026, 3, 1),
            started_at=date(2026, 3, 4),
            expected_end_date=date(2026, 3, 8),
        )
        spis.load_inspection(inspection)
        data = spis.get_data()
        self.assertEqual(data["inspection_date"], date(2026, 3, 1))
        self.assertEqual(data["started_at"], date(2026, 3, 4))
        self.assertEqual(data["expected_end_date"], date(2026, 3, 8))

        empty = bozp_inspection_service.create_inspection(
            workplace_name="Prázdné termíny",
            planned_month=6,
        )
        spis.load_inspection(empty)
        cleared = spis.get_data()
        self.assertIsNone(cleared["inspection_date"])
        self.assertIsNone(cleared["started_at"])
        self.assertIsNone(cleared["expected_end_date"])
        self.assertEqual(cleared["planned_month"], 6)

        conclusion = BozpInspectionConclusionWidget()
        completion = next(
            box for box in conclusion.findChildren(QGroupBox) if box.title() == "Dokončení prověrky"
        )
        completion_form = completion.layout()
        assert isinstance(completion_form, QFormLayout)
        conclusion_labels = [
            completion_form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text()
            for row in range(completion_form.rowCount())
            if completion_form.itemAt(row, QFormLayout.ItemRole.LabelRole) is not None
            and completion_form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget() is not None
        ]
        self.assertIn("Datum ukončení:", conclusion_labels)
        self.assertNotIn("Předpokládané datum ukončení:", conclusion_labels)
        spis.close()
        conclusion.close()

    def test_planned_running_and_completed_follow_audit_agenda_rules(self) -> None:
        planned = bozp_inspection_service.create_inspection(
            workplace_name="Provoz Poříčí",
            year=2026,
            inspection_date=_PLANNED,
        )
        month_only = bozp_inspection_service.create_inspection(
            workplace_name="Jen měsíc",
            year=2026,
            planned_month=12,
        )
        items = agenda_service.get_items(today=_TODAY)
        plans = self._plans(items, planned.id)
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0].item_type, ITEM_TYPE_INSPECTION_PLAN)
        self.assertEqual(plans[0].type_label, TYPE_LABEL_PLAN)
        self.assertEqual(plans[0].title, "Prověrka Provoz Poříčí")
        self.assertEqual(plans[0].due_date, _PLANNED)
        self.assertEqual(plans[0].source, SOURCE_LABEL_INSPECTION)
        self.assertTrue((plans[0].open_metadata or {}).get("planned"))
        self.assertEqual(self._plans(items, month_only.id), [])
        self.assertEqual(self._running(items, month_only.id), [])

        attention = self._attention(get_attention_items(today=_TODAY), planned.id)
        self.assertEqual(len(attention), 1)
        self.assertEqual(attention[0].item_type, ITEM_TYPE_INSPECTION)
        self.assertEqual(attention[0].type_label, TYPE_LABEL_PLAN)
        self.assertEqual(attention[0].date, _PLANNED)

        shown = agenda_service.filter_items(
            items,
            type_filters={ITEM_TYPE_TASK, ITEM_TYPE_MEETING},
            status_mode=STATUS_MODE_ACTIVE,
        )
        self.assertEqual(self._plans(shown, planned.id)[0].item_type, ITEM_TYPE_INSPECTION_PLAN)
        hidden = agenda_service.filter_items(
            items,
            type_filters={ITEM_TYPE_TASK, ITEM_TYPE_MEETING},
            status_mode=STATUS_MODE_DONE,
        )
        self.assertEqual(self._plans(hidden, planned.id), [])
        all_items = agenda_service.filter_items(
            items,
            type_filters={ITEM_TYPE_TASK, ITEM_TYPE_MEETING},
            status_mode=STATUS_MODE_ALL,
        )
        self.assertEqual(len(self._plans(all_items, planned.id)), 1)

        started = date(2026, 12, 12)
        expected_end = date(2026, 12, 15)
        bozp_inspection_service.update_inspection(
            planned.id,
            started_at=started,
            expected_end_date=expected_end,
        )
        running_items = agenda_service.get_items(today=_TODAY)
        self.assertEqual(self._plans(running_items, planned.id), [])
        running = self._running(running_items, planned.id)
        self.assertEqual(len(running), 1)
        self.assertEqual(running[0].type_label, "Prověrka")
        self.assertEqual(running[0].due_date, expected_end)
        self.assertEqual(running[0].title, "Prověrka BOZP – Provoz Poříčí")

        bozp_inspection_service.update_inspection(planned.id, expected_end_date=None)
        fallback = self._running(agenda_service.get_items(today=_TODAY), planned.id)
        self.assertEqual(fallback[0].due_date, started)

        bozp_inspection_service.update_inspection(
            planned.id,
            expected_end_date=expected_end,
            finished_at=date(2026, 12, 16),
        )
        finished_items = agenda_service.get_items(today=_TODAY)
        self.assertEqual(self._plans(finished_items, planned.id), [])
        self.assertEqual(self._running(finished_items, planned.id), [])
        self.assertEqual(self._attention(get_attention_items(today=_TODAY), planned.id), [])

    def test_historical_combinations_do_not_invent_a_day(self) -> None:
        differing = bozp_inspection_service.create_inspection(
            workplace_name="Historie rozdíl",
            year=2020,
            planned_month=2,
            inspection_date=date(2020, 2, 3),
            started_at=date(2020, 2, 10),
        )
        self.assertEqual(
            self._running(agenda_service.get_items(today=date(2020, 2, 1)), differing.id)[0].due_date,
            date(2020, 2, 10),
        )
        completed = bozp_inspection_service.create_inspection(
            workplace_name="Historie hotovo",
            inspection_date=date(2019, 6, 1),
            started_at=date(2019, 6, 2),
            finished_at=date(2019, 6, 5),
            expected_end_date=date(2019, 6, 4),
        )
        self.assertEqual(
            self._plans(agenda_service.get_items(today=date(2019, 6, 1)), completed.id),
            [],
        )
        self.assertEqual(
            self._running(agenda_service.get_items(today=date(2019, 6, 1)), completed.id),
            [],
        )
        blank = bozp_inspection_service.create_inspection(workplace_name="Bez termínů", year=2018)
        self.assertEqual(self._plans(agenda_service.get_items(today=date(2018, 1, 1)), blank.id), [])
        self.assertEqual(self._running(agenda_service.get_items(today=date(2018, 1, 1)), blank.id), [])

    def test_same_workplace_and_day_stay_separate_from_each_other_and_from_audits(self) -> None:
        first = bozp_inspection_service.create_inspection(
            workplace_name="Provoz Poříčí",
            year=2026,
            inspection_date=_PLANNED,
        )
        second = bozp_inspection_service.create_inspection(
            workplace_name="Provoz Poříčí",
            year=2026,
            inspection_date=_PLANNED,
        )
        audit = audit_service.create_audit(
            workplace_name="Provoz Poříčí",
            year=2026,
            audit_date=_PLANNED,
        )
        items = agenda_service.get_items(today=_TODAY)
        self.assertEqual(len(self._plans(items, first.id)), 1)
        self.assertEqual(len(self._plans(items, second.id)), 1)
        audit_plans = [
            item
            for item in items
            if item.item_type == "audit_plan" and int(item.source_id) == int(audit.id)
        ]
        self.assertEqual(len(audit_plans), 1)
        self.assertEqual(audit_plans[0].type_label, TYPE_LABEL_PLAN)
        self.assertEqual(audit_plans[0].due_date, _PLANNED)

    def test_overdue_unstarted_plan_reminds_without_raising_the_overdue_count(self) -> None:
        today = date.today()
        past_day = today - timedelta(days=1)
        baseline = count_overdue_attention_items(today=today)
        inspection = bozp_inspection_service.create_inspection(
            workplace_name="Provoz Poříčí",
            year=2026,
            inspection_date=past_day,
        )
        self.assertEqual(count_overdue_attention_items(today=today), baseline)
        reminders = [
            item
            for item in planned_inspection_reminder_items(today=today)
            if int(item.source_id) == inspection.id
        ]
        self.assertEqual(len(reminders), 1)
        self.assertEqual(
            reminders[0].title,
            "Nezahájená plánovaná prověrka – Prověrka Provoz Poříčí",
        )
        self.assertEqual(reminders[0].source_label, SOURCE_LABEL_INSPECTION)

        widget = TodayWidget()
        widget.refresh(today=today)
        html = widget.content.text()
        sentence = "Nezahájená plánovaná prověrka – Prověrka Provoz Poříčí"
        self.assertEqual(html.count(sentence), 1)
        self.assertIn(f"<b>{past_day.strftime('%d.%m.%Y')}</b>", html)
        widget.close()

        upcoming = UpcomingTasksWidget()
        row = self._upcoming_row(upcoming, inspection.id)
        self.assertEqual(upcoming.table.item(row, UPCOMING_TYPE).text(), TYPE_LABEL_PLAN)
        self.assertEqual(upcoming.table.item(row, UPCOMING_TITLE).text(), "Prověrka Provoz Poříčí")
        self.assertIn("(Po termínu)", upcoming.table.item(row, UPCOMING_DUE).text())
        upcoming.close()

        audit = audit_service.create_audit(
            workplace_name="Vedlejší audit",
            year=2026,
            audit_date=past_day,
        )
        audit_titles = [
            item.title
            for item in planned_audit_reminder_items(today=today)
            if int(item.source_id) == audit.id
        ]
        self.assertEqual(audit_titles, ["Nezahájený plánovaný audit – Audit Vedlejší audit"])
        self.assertEqual(count_overdue_attention_items(today=today), baseline)

        bozp_inspection_service.update_inspection(inspection.id, inspection_date=None)
        self.assertEqual(self._plans(agenda_service.get_items(today=today), inspection.id), [])
        self.assertEqual(
            [
                item
                for item in planned_inspection_reminder_items(today=today)
                if int(item.source_id) == inspection.id
            ],
            [],
        )

    def test_calendar_marks_plan_and_hides_completed_inspection(self) -> None:
        inspection = bozp_inspection_service.create_inspection(
            workplace_name="Kalendář Poříčí",
            year=2026,
            inspection_date=_PLANNED,
        )
        overdue = bozp_inspection_service.create_inspection(
            workplace_name="Kalendář starší",
            year=2026,
            inspection_date=date(2026, 11, 5),
        )
        _dots, events = build_calendar_day_data(
            today=_TODAY,
            now=datetime(2026, 12, 1, 12, 0),
        )
        self.assertIn("Plán – Prověrka Kalendář Poříčí", "\n".join(events[_PLANNED]))
        self.assertIn("Plán – Prověrka Kalendář starší", "\n".join(events[date(2026, 11, 5)]))

        bozp_inspection_service.update_inspection(
            inspection.id,
            started_at=date(2026, 12, 10),
            finished_at=date(2026, 12, 11),
        )
        bozp_inspection_service.update_inspection(overdue.id, started_at=date(2026, 11, 5))
        _dots_after, events_after = build_calendar_day_data(
            today=_TODAY,
            now=datetime(2026, 12, 1, 12, 0),
        )
        self.assertNotIn("Plán – Prověrka Kalendář Poříčí", "\n".join(events_after.get(_PLANNED, [])))
        self.assertNotIn(
            "Plán – Prověrka Kalendář starší",
            "\n".join(events_after.get(date(2026, 11, 5), [])),
        )

    def test_documents_settlement_and_annual_year_ignore_the_new_term(self) -> None:
        inspection = bozp_inspection_service.create_inspection(
            workplace_name="Dokumenty",
            year=2026,
            planned_month=3,
            inspection_date=date(2025, 3, 1),
            started_at=date(2026, 6, 15),
            expected_end_date=date(2026, 6, 20),
            finished_at=date(2026, 6, 18),
        )
        context = bozp_inspection_export_context_service.build(inspection)
        self.assertEqual(context.inspection_start_date_text(), "15.06.2026")
        self.assertEqual(context.inspection_end_date_text(), "18.06.2026")
        values = context.placeholder_values()
        self.assertEqual(values["datum_proverky"], "15.06.2026")
        self.assertEqual(values["datum_zahajeni"], "15.06.2026")
        self.assertEqual(values["datum_ukonceni"], "18.06.2026")
        self.assertNotIn("20.06.2026", values.values())
        self.assertNotIn("01.03.2025", values.values())
        self.assertEqual(_inspection_year(inspection), 2025)

        planned = bozp_inspection_service.create_inspection(
            workplace_name="Mimo vypořádání",
            inspection_date=date(2026, 1, 2),
            expected_end_date=date(2026, 1, 9),
        )
        session = get_session()
        try:
            parents = finding_settlement_overview_service._completed_parents(
                session,
                SETTLEMENT_SOURCE_PROVERKY,
            )
        finally:
            session.close()
        by_id = {parent.record_id: parent for parent in parents}
        self.assertIn(inspection.id, by_id)
        self.assertNotIn(planned.id, by_id)
        self.assertEqual(by_id[inspection.id].workplace_name, "Dokumenty")
        self.assertFalse(hasattr(by_id[inspection.id], "expected_end_date"))

    def _plans(self, items, inspection_id: int):
        return [
            item
            for item in items
            if item.item_type == ITEM_TYPE_INSPECTION_PLAN
            and int(item.source_id) == int(inspection_id)
        ]

    def _running(self, items, inspection_id: int):
        return [
            item
            for item in items
            if item.item_type == ITEM_TYPE_INSPECTION
            and int(item.source_id) == int(inspection_id)
        ]

    def _attention(self, items, inspection_id: int):
        return [
            item
            for item in items
            if item.item_type == ITEM_TYPE_INSPECTION
            and int(item.source_id) == int(inspection_id)
        ]

    def _upcoming_row(self, widget: UpcomingTasksWidget, inspection_id: int) -> int:
        for row in range(widget.table.rowCount()):
            payload = widget.table.item(row, UPCOMING_TYPE).data(Qt.ItemDataRole.UserRole)
            if (
                payload is not None
                and int(payload.source_id) == int(inspection_id)
                and (payload.open_metadata or {}).get("planned")
            ):
                return row
        self.fail(f"Plán prověrky {inspection_id} v Nadcházejících není")


if __name__ == "__main__":
    unittest.main()
