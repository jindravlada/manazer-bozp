"""Souhrn Knihy úrazů počítá úrazy s nedokončeným vyšetřováním MU."""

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

_TMP = Path(tempfile.mkdtemp(prefix="ku-setreni-summary-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.database.session import get_session
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.ui.accident_summary_panel import AccidentSummaryPanel
    from moduly.kniha_urazu.ui.accident_table import AccidentTable
    from moduly.kniha_urazu.ui.kniha_urazu_page import KnihaUrazuPage
    from moduly.ukoly.modely.task import Task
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
    "uzavreni_datum": "2026-12-02",
    "uzavreni_vedouci": "Eva Nováková",
}


class KnihaUrazuSetreniSummary1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(MuInvestigation))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()

    def _accident(self, name: str):
        return accident_service.create_accident(
            jmeno_prijmeni=name,
            accident_date=date(2026, 11, 2),
        )

    def _investigation(self, accident_id: int, status: str = MU_STATUS_PROBIHA, **kwargs):
        data = {
            "title": "Pád na schodišti",
            "source_type": SOURCE_TYPE_ACCIDENT,
            "source_id": accident_id,
            "started_at": date(2026, 11, 3),
            "status": status,
        }
        data.update(kwargs)
        return mu_investigation_service.create_investigation(**data)

    def _summary(self) -> dict:
        return AccidentTable().compute_summary(accident_service.get_all())

    def _other_indicators(self, summary: dict) -> dict:
        return {
            key: summary[key]
            for key in ("zou_overdue", "zou_waiting", "zou_done", "op_incomplete")
        }

    def test_counts_each_open_accident_once_and_skips_the_rest(self) -> None:
        running = self._accident("Probíhá")
        postponed = self._accident("Odloženo")
        finished = self._accident("Dokončeno")
        plain = self._accident("Bez vyšetřování")
        duplicated = self._accident("Dvakrát")
        audited = self._accident("Audit")

        self._investigation(running.id, MU_STATUS_PROBIHA)
        self._investigation(postponed.id, MU_STATUS_ODLOZENO)
        closed = self._investigation(finished.id, MU_STATUS_PROBIHA)
        mu_investigation_service.close_investigation(
            closed.id,
            conclusion="Závěrečné shrnutí šetření.",
            zaver_json=json.dumps(_CLOSURE, ensure_ascii=False),
        )
        self._investigation(duplicated.id, MU_STATUS_PROBIHA, title="První spis")
        self._investigation(duplicated.id, MU_STATUS_ODLOZENO, title="Druhý spis")
        self._investigation(
            audited.id,
            MU_STATUS_PROBIHA,
            source_type=SOURCE_TYPE_AUDIT,
            title="Auditní spis",
        )
        self._investigation(999_999, MU_STATUS_PROBIHA, title="Bez úrazu v knize")

        summary = self._summary()
        self.assertEqual(summary["setreni_incomplete"], 3)
        self.assertEqual(mu_investigation_service.get_by_id(closed.id).status, MU_STATUS_DOKONCENO)
        self.assertIsNotNone(accident_service.get_by_id(plain.id))

    def test_empty_book_ignores_orphan_investigation(self) -> None:
        self._investigation(999_999, MU_STATUS_PROBIHA, title="Osiřelý spis")
        self.assertEqual(AccidentTable().compute_summary([])["setreni_incomplete"], 0)

    def test_page_updates_on_refresh_and_keeps_other_indicators(self) -> None:
        accident = self._accident("Jan Novák")
        page = KnihaUrazuPage()
        self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 0")
        before = self._other_indicators(page.table.compute_summary(accident_service.get_all()))

        investigation = self._investigation(accident.id)
        page.refresh()
        self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 1")

        stored = mu_investigation_service.get_by_id(investigation.id)
        mu_investigation_service.update_investigation(
            stored.id,
            title=stored.title,
            source_type=stored.source_type,
            source_id=stored.source_id,
            started_at=stored.started_at,
            status=MU_STATUS_ODLOZENO,
        )
        page.refresh()
        self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 1")

        mu_investigation_service.close_investigation(
            stored.id,
            conclusion="Závěrečné shrnutí šetření.",
            zaver_json=json.dumps(_CLOSURE, ensure_ascii=False),
        )
        page.refresh()
        self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 0")

        mu_investigation_service.reopen_investigation(stored.id)
        page.refresh()
        self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 1")
        self.assertEqual(
            self._other_indicators(page.table.compute_summary(accident_service.get_all())),
            before,
        )
        self.assertEqual(
            mu_investigation_service.get_by_id(stored.id).status,
            MU_STATUS_PROBIHA,
        )

    def test_search_does_not_change_the_book_wide_count(self) -> None:
        visible = self._accident("Viditelný úraz")
        hidden = self._accident("Skrytý úraz")
        self._investigation(visible.id)
        self._investigation(hidden.id, MU_STATUS_ODLOZENO)
        page = KnihaUrazuPage()
        self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 2")

        page.text_filter.search_edit.setText("Viditelný")
        self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 2")
        self.assertEqual(page.text_filter.count_label.text(), "Zobrazeno: 1 / 2")

        page.refresh()
        self.assertEqual(page.summary_panel.setreni_incomplete_label.text(), "🟦 2")
        self.assertEqual(page.text_filter.count_label.text(), "Zobrazeno: 1 / 2")

    def test_help_text_names_open_statuses_and_keeps_the_mark(self) -> None:
        panel = AccidentSummaryPanel()
        panel.update_summary({"setreni_incomplete": 4})
        label = panel.setreni_incomplete_label
        self.assertEqual(label.text(), "🟦 4")
        titles = [
            child.text()
            for child in panel.findChildren(QLabel)
            if child.text() == "Šetření"
        ]
        self.assertEqual(titles, ["Šetření"])
        help_text = label.toolTip()
        self.assertIn("Probíhá", help_text)
        self.assertIn("Odloženo", help_text)
        self.assertIn("Dokončené vyšetřování", help_text)
        self.assertIn("bez vyšetřování", help_text)
        self.assertNotIn("doplněna později", help_text)
        heading = next(
            child for child in panel.findChildren(QLabel) if child.text() == "Šetření"
        )
        self.assertEqual(heading.toolTip(), help_text)
