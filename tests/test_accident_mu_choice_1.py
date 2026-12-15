"""Tlačítko Vyšetřování MU podle počtu spisů jednoho úrazu."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog
from sqlalchemy import delete

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-mu-choice-1-"))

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
    from moduly.kniha_urazu.ui.accident_table import AccidentTable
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
    from moduly.vysetrovani_mu.ui.mu_investigation_choice_dialog import (
        CHOICE_HEADERS,
        MuInvestigationChoiceDialog,
        investigation_end_date,
        sorted_investigations_for_choice,
    )
    from moduly.vysetrovani_mu.ui.vysetrovani_mu_page import VysetrovaniMuPage

_END = {"uzavreni_datum": "2026-04-16", "uzavreni_vedouci": "Eva Nováková"}


def _file(**kwargs):
    data = {
        "id": 1,
        "number": "MU-1/2026",
        "title": "Pád",
        "started_at": date(2026, 4, 2),
        "status": MU_STATUS_PROBIHA,
        "lead_thp_worker_name": "",
        "zaver_json": "",
    }
    data.update(kwargs)
    return SimpleNamespace(**data)


class AccidentMuChoiceTest(unittest.TestCase):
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

    def test_sort_and_end_date(self) -> None:
        newest_tie = _file(
            id=9,
            number="MU-9/2026",
            title="Také listopad",
            started_at=date(2026, 11, 20),
            status=MU_STATUS_ODLOZENO,
            lead_thp_worker_name="Eva Nováková",
        )
        older_tie = _file(
            id=5,
            number="MU-5/2026",
            title="Listopad",
            started_at=date(2026, 11, 20),
            status=MU_STATUS_PROBIHA,
            zaver_json=json.dumps(_END),
        )
        may = _file(
            id=4,
            title="Květen",
            started_at=date(2026, 5, 1),
            status=MU_STATUS_ODLOZENO,
        )
        no_start = _file(
            id=2,
            title="Bez data",
            started_at=None,
            status=MU_STATUS_PROBIHA,
        )
        finished_new = _file(
            id=8,
            title="Prosinec hotovo",
            started_at=date(2026, 12, 15),
            status=MU_STATUS_DOKONCENO,
            zaver_json=json.dumps(_END),
            lead_thp_worker_name="Jan Malý",
        )
        finished_old = _file(
            id=3,
            title="Únor hotovo",
            started_at=date(2026, 2, 1),
            status=MU_STATUS_DOKONCENO,
            zaver_json="{}",
        )
        finished_undated = _file(
            id=1,
            title="Hotovo bez data",
            started_at=None,
            status=MU_STATUS_DOKONCENO,
        )

        ordered = sorted_investigations_for_choice(
            [finished_new, no_start, older_tie, finished_undated, may, newest_tie, finished_old]
        )
        self.assertEqual(
            [item.id for item in ordered],
            [9, 5, 4, 2, 8, 3, 1],
        )
        self.assertIsNone(investigation_end_date(older_tie))
        self.assertEqual(investigation_end_date(finished_new), date(2026, 4, 16))
        self.assertIsNone(investigation_end_date(finished_old))

    def test_dialog_columns_order_open_double_click_and_close(self) -> None:
        files = [
            _file(
                id=9,
                number="MU-9/2026",
                title="Také listopad",
                started_at=date(2026, 11, 20),
                status=MU_STATUS_ODLOZENO,
                lead_thp_worker_name="Eva Nováková",
            ),
            _file(
                id=5,
                number="MU-5/2026",
                title="Listopad",
                started_at=date(2026, 11, 20),
                status=MU_STATUS_PROBIHA,
                lead_thp_worker_name="",
                zaver_json=json.dumps(_END),
            ),
            _file(
                id=8,
                number="MU-8/2026",
                title="Prosinec hotovo",
                started_at=date(2026, 12, 15),
                status=MU_STATUS_DOKONCENO,
                lead_thp_worker_name="Jan Malý",
                zaver_json=json.dumps(_END),
            ),
            _file(
                id=1,
                number="",
                title="",
                started_at=None,
                status=MU_STATUS_DOKONCENO,
                lead_thp_worker_name="",
            ),
        ]
        dialog = MuInvestigationChoiceDialog(investigations=list(reversed(files[:3])) + [files[3]])
        try:
            self.assertEqual(
                [dialog.table.horizontalHeaderItem(column).text() for column in range(6)],
                list(CHOICE_HEADERS),
            )
            self.assertEqual(self._column(dialog, 1), ["Také listopad", "Listopad", "Prosinec hotovo", "—"])
            self.assertEqual(
                self._column(dialog, 0),
                ["MU-9/2026", "MU-5/2026", "MU-8/2026", "—"],
            )
            self.assertEqual(
                self._column(dialog, 2),
                ["20.11.2026", "20.11.2026", "15.12.2026", "—"],
            )
            self.assertEqual(self._column(dialog, 3), ["—", "—", "16.04.2026", "—"])
            self.assertEqual(
                self._column(dialog, 4),
                ["Eva Nováková", "—", "Jan Malý", "—"],
            )
            self.assertEqual(
                self._column(dialog, 5),
                [MU_STATUS_ODLOZENO, MU_STATUS_PROBIHA, MU_STATUS_DOKONCENO, MU_STATUS_DOKONCENO],
            )
            self.assertTrue(dialog.open_button.isEnabled())
            self.assertEqual(dialog.open_button.text(), "Otevřít")
            self.assertEqual(dialog.close_button.text(), "Zavřít")
            self.assertEqual(dialog._selected_investigation_id(), 9)

            dialog.table.clearSelection()
            self.assertFalse(dialog.open_button.isEnabled())
            dialog.open_button.click()
            self.assertIsNone(dialog.selected_id)
            self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)

            dialog.table.selectRow(2)
            dialog.open_button.click()
            self.assertEqual(dialog.selected_id, 8)
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        finally:
            dialog.deleteLater()

        again = MuInvestigationChoiceDialog(investigations=files)
        try:
            item = again.table.item(1, 1)
            again.table.itemDoubleClicked.emit(item)
            self.assertEqual(again.selected_id, 5)
            self.assertEqual(again.result(), QDialog.DialogCode.Accepted)
        finally:
            again.deleteLater()

        closed = MuInvestigationChoiceDialog(investigations=files)
        try:
            closed.close_button.click()
            self.assertIsNone(closed.selected_id)
            self.assertEqual(closed.result(), QDialog.DialogCode.Rejected)
        finally:
            closed.deleteLater()

    def test_none_starts_new_investigation_without_choice(self) -> None:
        accident = self._accident("Bez spisu")
        page = VysetrovaniMuPage()
        seen = {}

        def finish(dialog) -> None:
            seen["accident_id"] = dialog._preset_accident_id
            seen["investigation"] = dialog.investigation

        try:
            with patch.object(page, "_finish_investigation_editor", finish):
                with patch(
                    "moduly.vysetrovani_mu.ui.vysetrovani_mu_page.MuInvestigationChoiceDialog"
                ) as choice:
                    page.open_from_accident(accident.id)
            choice.assert_not_called()
        finally:
            page.deleteLater()

        self.assertEqual(seen["accident_id"], accident.id)
        self.assertIsNone(seen["investigation"])
        self.assertEqual(mu_investigation_service.list_by_source(SOURCE_TYPE_ACCIDENT, accident.id), [])
        self.assertFalse(accident_service.get_by_id(accident.id).closed)

    def test_one_opens_that_file_directly(self) -> None:
        accident = self._accident("Jeden spis")
        other = self._accident("Jiný úraz")
        investigation = self._investigation(accident.id, "Jediný", status=MU_STATUS_ODLOZENO)
        foreign = self._investigation(other.id, "Cizí")
        before = self._snapshot(investigation.id)
        page = VysetrovaniMuPage()
        opened = {}
        try:
            with patch.object(page, "open_investigation", lambda investigation_id: opened.setdefault("id", investigation_id)):
                with patch(
                    "moduly.vysetrovani_mu.ui.vysetrovani_mu_page.MuInvestigationChoiceDialog"
                ) as choice:
                    page.open_from_accident(accident.id)
            choice.assert_not_called()
        finally:
            page.deleteLater()

        self.assertEqual(opened["id"], investigation.id)
        self.assertEqual(self._snapshot(investigation.id), before)
        self.assertEqual(
            mu_investigation_service.get_by_id(foreign.id).status,
            MU_STATUS_PROBIHA,
        )
        self.assertFalse(accident_service.get_by_id(accident.id).closed)

    def test_many_cancel_keeps_records_and_hides_other_accidents(self) -> None:
        accident = self._accident("Více spisů")
        other = self._accident("Soused")
        older = self._investigation(
            accident.id,
            "Starší probíhající",
            started_at=date(2026, 3, 1),
        )
        newer = self._investigation(
            accident.id,
            "Novější odložené",
            started_at=date(2026, 8, 1),
            status=MU_STATUS_ODLOZENO,
        )
        finished = self._close(
            self._investigation(
                accident.id,
                "Dokončené novější",
                started_at=date(2026, 12, 1),
            )
        )
        foreign = self._investigation(other.id, "Jiný úraz")
        same_number = mu_investigation_service.create_investigation(
            title="Audit se stejným číslem",
            source_type=SOURCE_TYPE_AUDIT,
            source_id=accident.id,
            started_at=date(2026, 1, 1),
        )
        before = {
            item.id: self._snapshot(item.id)
            for item in (older, newer, finished, foreign, same_number)
        }
        closed_before = accident_service.get_by_id(accident.id).closed
        page = VysetrovaniMuPage()
        opened = []

        def fake_exec(dialog):
            self.assertEqual(
                self._column(dialog, 1),
                ["Novější odložené", "Starší probíhající", "Dokončené novější"],
            )
            self.assertEqual(
                [
                    dialog.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
                    for row in range(dialog.table.rowCount())
                ],
                [newer.id, older.id, finished.id],
            )
            dialog.close_button.click()
            return dialog.result()

        try:
            with patch.object(page, "open_investigation", lambda investigation_id: opened.append(investigation_id)):
                with patch.object(MuInvestigationChoiceDialog, "exec", fake_exec):
                    page.open_from_accident(accident.id)
        finally:
            page.deleteLater()

        self.assertEqual(opened, [])
        for investigation_id, snapshot in before.items():
            self.assertEqual(self._snapshot(investigation_id), snapshot)
        self.assertEqual(accident_service.get_by_id(accident.id).closed, closed_before)
        self.assertEqual(
            mu_investigation_service.find_by_source(SOURCE_TYPE_ACCIDENT, accident.id).id,
            max(older.id, newer.id, finished.id),
        )

    def test_many_opens_only_the_selected_file(self) -> None:
        accident = self._accident("Výběr")
        first = self._investigation(accident.id, "První", started_at=date(2026, 2, 1))
        second = self._investigation(
            accident.id,
            "Druhý",
            started_at=date(2026, 6, 1),
            status=MU_STATUS_ODLOZENO,
        )
        page = VysetrovaniMuPage()
        opened = []

        def fake_exec(dialog):
            for row in range(dialog.table.rowCount()):
                if dialog.table.item(row, 1).text() == "První":
                    dialog.table.selectRow(row)
                    break
            dialog.open_button.click()
            return dialog.result()

        try:
            with patch.object(page, "open_investigation", lambda investigation_id: opened.append(investigation_id)):
                with patch.object(MuInvestigationChoiceDialog, "exec", fake_exec):
                    page.open_from_accident(accident.id)
        finally:
            page.deleteLater()

        self.assertEqual(opened, [first.id])
        self.assertEqual(mu_investigation_service.get_by_id(second.id).status, MU_STATUS_ODLOZENO)
        self.assertEqual(mu_investigation_service.get_by_id(first.id).status, MU_STATUS_PROBIHA)

    def test_summary_still_counts_accidents_with_an_open_investigation(self) -> None:
        plain = self._accident("Bez vyšetřování")
        single = self._accident("Jedno otevřené")
        several = self._accident("Dvě otevřená a jedno hotové")
        finished_only = self._accident("Jen dokončené")
        self._investigation(single.id, "Jedno")
        self._investigation(several.id, "První otevřené", started_at=date(2026, 1, 1))
        self._investigation(
            several.id,
            "Druhé odložené",
            started_at=date(2026, 2, 1),
            status=MU_STATUS_ODLOZENO,
        )
        self._close(self._investigation(several.id, "Hotové u stejného", started_at=date(2026, 3, 1)))
        self._close(self._investigation(finished_only.id, "Jen hotové"))

        summary = AccidentTable().compute_summary(accident_service.get_all())
        self.assertEqual(summary["setreni_incomplete"], 2)
        self.assertEqual(summary["op_incomplete"], 0)
        self.assertIsNotNone(accident_service.get_by_id(plain.id))
        self.assertIsNotNone(accident_service.get_by_id(finished_only.id))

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
            zaver_json=json.dumps(_END, ensure_ascii=False),
        )

    def _snapshot(self, investigation_id: int) -> tuple:
        stored = mu_investigation_service.get_by_id(investigation_id)
        assert stored is not None
        return (stored.status, stored.title, stored.zaver_json, stored.started_at, stored.source_id)

    def _column(self, dialog: MuInvestigationChoiceDialog, column: int) -> list[str]:
        return [
            dialog.table.item(row, column).text()
            for row in range(dialog.table.rowCount())
        ]


if __name__ == "__main__":
    unittest.main()
