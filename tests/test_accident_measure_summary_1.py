"""Souhrn Opatření počítá neukončená nápravná opatření úrazů."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel
from sqlalchemy import delete

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-measure-summary-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.database.session import get_session
    from core.shared.constants import (
        ENTITY_ACCIDENT,
        ENTITY_FINDING,
        ENTITY_MU_INVESTIGATION,
    )
    from core.shared.modely.finding import Finding
    from core.shared.sluzby.finding_service import finding_service
    from core.shared.sluzby.finding_task_service import finding_task_service
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_measure_summary import (
        LEGACY_ACCIDENT_MEASURE_SOURCE,
        count_unfinished_accident_measures,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.ui.accident_summary_panel import AccidentSummaryPanel
    from moduly.kniha_urazu.ui.accident_table import AccidentTable
    from moduly.kniha_urazu.ui.kniha_urazu_page import KnihaUrazuPage
    from moduly.ukoly.constants import (
        TASK_TYPE_ADMINISTRATIVE,
        TASK_TYPE_CORRECTIVE,
        TASK_TYPE_INVESTIGATION_ACTION,
    )
    from moduly.ukoly.modely.task import Task
    from moduly.ukoly.sluzby.task_service import task_service
    from moduly.vysetrovani_mu.constants import (
        MU_STATUS_DOKONCENO,
        MU_STATUS_ODLOZENO,
        MU_STATUS_PROBIHA,
        SOURCE_TYPE_ACCIDENT,
        SOURCE_TYPE_AUDIT,
    )
    from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation
    from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
        mu_investigation_service,
    )

_CLOSURE = {
    "uzavreni_datum": "2026-04-16",
    "uzavreni_vedouci": "Eva Nováková",
}


class AccidentMeasureSummaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(Finding))
            session.execute(delete(MuInvestigation))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()

    def test_counts_legacy_and_investigation_measures_once(self) -> None:
        open_case = self._accident("Otevřený případ")
        closed_case = self._accident("Uzavřený případ")
        accident_service.update_accident(closed_case.id, closed=True)
        other = self._accident("Bez opatření")

        legacy = self._legacy(open_case.id, "Zábradlí")
        waiting = self._legacy(
            closed_case.id,
            "Kontrola zábradlí",
            completed=True,
            requires_verification=True,
        )
        self.assertEqual(waiting.computed_status, "Splněno - čeká na kontrolu")

        running = self._investigation(open_case.id, "Probíhá", status=MU_STATUS_PROBIHA)
        postponed = self._investigation(
            open_case.id,
            "Odloženo",
            status=MU_STATUS_ODLOZENO,
        )
        finished = self._close(self._investigation(closed_case.id, "Dokončeno"))
        self.assertEqual(finished.status, MU_STATUS_DOKONCENO)

        first = self._finding_task(running.id, "Odstranit kluzkou podlahu")
        second = self._finding_task(postponed.id, "Doplnit značení")
        third = self._finding_task(finished.id, "Opatření po ukončeném šetření")
        duplicate = finding_service.create(
            ENTITY_MU_INVESTIGATION,
            postponed.id,
            description="Stejné opatření podruhé",
        )
        finding_service.update(duplicate.id, task_id=second.id)

        before = {
            task.id: self._task_snapshot(task.id)
            for task in (legacy, waiting, first, second, third)
        }
        self.assertEqual(
            count_unfinished_accident_measures([open_case.id, closed_case.id, other.id]),
            5,
        )
        for task_id, snapshot in before.items():
            self.assertEqual(self._task_snapshot(task_id), snapshot)
        self.assertTrue(accident_service.get_by_id(closed_case.id).closed)

    def test_skips_finished_canceled_administrative_and_foreign_measures(self) -> None:
        accident = self._accident("Jan Novák")
        investigation = self._investigation(accident.id, "Šetření úrazu")
        self._legacy(accident.id, "Hotové opatření", completed=True, requires_verification=False)
        self._legacy(accident.id, "Zrušené opatření", canceled=True)
        self._legacy(
            accident.id,
            "Administrativní typ u úrazu",
            task_type=TASK_TYPE_ADMINISTRATIVE,
        )
        task_service.create_task(
            title="Termín ohlášení pracovního úrazu",
            source_module=ENTITY_ACCIDENT,
            source_record_id=accident.id,
            task_type=TASK_TYPE_CORRECTIVE,
        )
        task_service.create_task(
            title="Termín odeslání Záznamu o pracovním úrazu",
            source_module=ENTITY_ACCIDENT,
            source_record_id=accident.id,
        )
        task_service.create_task(
            title="Nápravné opatření",
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
            task_type=TASK_TYPE_INVESTIGATION_ACTION,
        )
        task_service.create_task(
            title="Ruční úkol",
            source_module="manual",
            task_type=TASK_TYPE_CORRECTIVE,
        )
        audit = mu_investigation_service.create_investigation(
            title="Audit",
            source_type=SOURCE_TYPE_AUDIT,
            source_id=accident.id,
            started_at=date(2026, 4, 2),
        )
        self._finding_task(audit.id, "Opatření z auditu")
        supervision = finding_service.create(
            "state_supervision",
            50,
            description="Cizí zjištění",
        )
        finding_task_service.create_task_from_finding(supervision.id)

        blank_type = self._legacy(accident.id, "Starší opatření bez typu")
        blank_type.task_type = ""
        task_service.repository.update(blank_type)

        self.assertEqual(count_unfinished_accident_measures([accident.id]), 1)
        self.assertEqual(task_service.get_task_by_id(blank_type.id).task_type, "")

    def test_summary_keeps_other_indicators_and_refreshes(self) -> None:
        plain = self._accident("Bez šetření")
        watched = self._accident("S šetřením")
        self._investigation(watched.id, "Otevřené šetření")
        table = AccidentTable()
        before = table.compute_summary(accident_service.get_all())
        self.assertEqual(before["setreni_incomplete"], 1)
        self.assertEqual(before["op_incomplete"], 0)

        self._legacy(plain.id, "Nové opatření")
        after = table.compute_summary(accident_service.get_all())
        self.assertEqual(after["op_incomplete"], 1)
        self.assertEqual(after["setreni_incomplete"], before["setreni_incomplete"])
        self.assertEqual(after["zou_overdue"], before["zou_overdue"])
        self.assertEqual(after["zou_waiting"], before["zou_waiting"])
        self.assertEqual(after["zou_done"], before["zou_done"])

        page = KnihaUrazuPage()
        try:
            self.assertEqual(page.summary_panel.op_incomplete_label.text(), "🟥 1")
            self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 1")
            self._legacy(watched.id, "Další opatření")
            page.refresh()
            self.assertEqual(page.summary_panel.op_incomplete_label.text(), "🟥 2")
            self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 1")
        finally:
            page.deleteLater()

    def test_tooltip_explains_measure_count(self) -> None:
        panel = AccidentSummaryPanel()
        panel.update_summary({"op_incomplete": 3, "setreni_incomplete": 1})
        self.assertEqual(panel.op_incomplete_label.text(), "🟥 3")
        self.assertEqual(panel.setreni_incomplete_label.text(), "🟦 1")
        heading = next(child for child in panel.findChildren(QLabel) if child.text() == "Opatření")
        help_text = panel.op_incomplete_label.toolTip()
        self.assertEqual(heading.toolTip(), help_text)
        self.assertIn("neukončených nápravných opatření", help_text)
        self.assertIn("přímo u úrazu", help_text)
        self.assertIn("vyšetřování", help_text)
        self.assertIn("kontrolu", help_text)
        self.assertIn("účinnosti", help_text)
        self.assertIn("Dokončené", help_text)
        self.assertIn("zrušené", help_text)
        self.assertIn("administrativní", help_text)
        self.assertNotIn("počet úrazů", help_text)

    def _accident(self, name: str):
        return accident_service.create_accident(
            jmeno_prijmeni=name,
            accident_date=date(2026, 4, 1),
            popis_urazoveho_deje="Pád",
        )

    def _investigation(self, accident_id: int, title: str, **kwargs):
        data = {
            "title": title,
            "source_type": SOURCE_TYPE_ACCIDENT,
            "source_id": accident_id,
            "source_label": title,
            "started_at": date(2026, 4, 2),
            "status": MU_STATUS_PROBIHA,
        }
        data.update(kwargs)
        return mu_investigation_service.create_investigation(**data)

    def _close(self, investigation):
        return mu_investigation_service.close_investigation(
            investigation.id,
            title=investigation.title,
            source_type=investigation.source_type,
            source_id=investigation.source_id,
            conclusion="Závěrečné shrnutí šetření.",
            zaver_json=json.dumps(_CLOSURE, ensure_ascii=False),
        )

    def _legacy(self, accident_id: int, title: str, **kwargs):
        data = {
            "title": title,
            "source_module": LEGACY_ACCIDENT_MEASURE_SOURCE,
            "source_record_id": accident_id,
            "task_type": TASK_TYPE_CORRECTIVE,
        }
        data.update(kwargs)
        return task_service.create_task(**data)

    def _finding_task(self, investigation_id: int, description: str):
        finding = finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation_id,
            description=description,
        )
        return finding_task_service.create_task_from_finding(finding.id)

    def _task_snapshot(self, task_id: int) -> tuple:
        task = task_service.get_task_by_id(task_id)
        assert task is not None
        return (
            task.title,
            task.task_type,
            task.source_module,
            task.source_record_id,
            task.completed,
            task.canceled,
            task.requires_verification,
            task.checked_date,
            task.computed_status,
        )


if __name__ == "__main__":
    unittest.main()
