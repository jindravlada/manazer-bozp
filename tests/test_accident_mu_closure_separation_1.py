"""Vyšetřování MU a administrativní uzavření úrazu jsou na sobě nezávislé."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import delete

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-mu-closure-1-"))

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
    from moduly.kniha_urazu.sluzby.accident_case_closure import (
        CASE_CLOSED_NO,
        CASE_CLOSED_YES,
        CLOSURE_BLOCKED_TITLE,
        DPN_NOT_ENDED_CLOSURE_MESSAGE,
        UNFINISHED_INVESTIGATION_CLOSURE_QUESTION,
        UNFINISHED_INVESTIGATION_CLOSURE_TITLE,
        ZOU_NOT_DONE_CLOSURE_INTRO,
        has_unfinished_mu_investigation,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        ZAKONNA_POJISTOVNA_KEYS,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import (
        SetreniDialog,
        unfinished_investigation_closure_box,
    )
    from moduly.ukoly.modely.task import Task
    from moduly.vysetrovani_mu.constants import (
        MU_STATUS_DOKONCENO,
        MU_STATUS_ODLOZENO,
        MU_STATUS_PROBIHA,
        SOURCE_TYPE_ACCIDENT,
    )
    from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation
    from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
        mu_investigation_service,
    )
    from moduly.vysetrovani_mu.ui.mu_investigation_dialog import MuInvestigationDialog
    from moduly.vysetrovani_mu.ui.vysetrovani_mu_page import VysetrovaniMuPage

KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_CLOSURE = {
    "uzavreni_datum": "2026-04-16",
    "uzavreni_vedouci": "Eva Nováková",
}


class AccidentMuClosureSeparationTest(unittest.TestCase):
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

    def test_confirmation_defaults_to_ne(self) -> None:
        box = unfinished_investigation_closure_box()
        try:
            self.assertEqual(box.windowTitle(), UNFINISHED_INVESTIGATION_CLOSURE_TITLE)
            self.assertEqual(box.text(), UNFINISHED_INVESTIGATION_CLOSURE_QUESTION)
            default = box.defaultButton()
            self.assertIsNotNone(default)
            assert default is not None
            self.assertEqual(default, box.button(QMessageBox.StandardButton.No))
            self.assertEqual(default.text(), "Ne")
            yes_button = box.button(QMessageBox.StandardButton.Yes)
            self.assertIsNotNone(yes_button)
            assert yes_button is not None
            self.assertEqual(yes_button.text(), "Ano")
        finally:
            box.deleteLater()

    def test_unfinished_detection_covers_status_combinations(self) -> None:
        accident = self._create()
        other = self._create(jmeno_prijmeni="Jiný zaměstnanec")
        self.assertFalse(has_unfinished_mu_investigation(None))
        self.assertFalse(has_unfinished_mu_investigation(True))  # type: ignore[arg-type]
        self.assertFalse(has_unfinished_mu_investigation(accident.id))

        finished = self._close(self._investigation(accident.id, "Dokončený spis"))
        self.assertEqual(finished.status, MU_STATUS_DOKONCENO)
        self.assertFalse(has_unfinished_mu_investigation(accident.id))

        postponed = self._investigation(
            accident.id,
            "Odložený spis",
            status=MU_STATUS_ODLOZENO,
        )
        self.assertTrue(has_unfinished_mu_investigation(accident.id))
        running = self._investigation(accident.id, "Probíhající spis")
        self.assertTrue(has_unfinished_mu_investigation(accident.id))
        self._investigation(other.id, "Cizí spis")
        self.assertTrue(has_unfinished_mu_investigation(accident.id))

        mu_investigation_service.delete_investigation(postponed.id)
        mu_investigation_service.delete_investigation(running.id)
        self.assertFalse(has_unfinished_mu_investigation(accident.id))
        self.assertTrue(has_unfinished_mu_investigation(other.id))
        self.assertEqual(
            mu_investigation_service.get_by_id(finished.id).status,
            MU_STATUS_DOKONCENO,
        )

    def test_open_case_survives_investigation_lifecycle(self) -> None:
        accident = self._create(closed=False)
        self._write_choice(accident.id, CASE_CLOSED_NO)
        investigation = self._investigation(accident.id, "První spis")
        self._assert_admin(accident.id, False, CASE_CLOSED_NO)

        stored = mu_investigation_service.update_investigation(
            investigation.id,
            title="První spis",
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident.id,
            started_at=date(2026, 4, 2),
            status=MU_STATUS_ODLOZENO,
        )
        assert stored is not None
        self.assertEqual(stored.status, MU_STATUS_ODLOZENO)
        self._assert_admin(accident.id, False, CASE_CLOSED_NO)

        closed = self._close(stored)
        self._finish_editor(closed)
        self._assert_admin(accident.id, False, CASE_CLOSED_NO)
        self.assertEqual(
            mu_investigation_service.get_by_id(investigation.id).status,
            MU_STATUS_DOKONCENO,
        )

        reopened = mu_investigation_service.reopen_investigation(investigation.id)
        self.assertEqual(reopened.status, MU_STATUS_PROBIHA)
        self._assert_admin(accident.id, False, CASE_CLOSED_NO)

        second = self._investigation(accident.id, "Druhý spis", status=MU_STATUS_ODLOZENO)
        self._assert_admin(accident.id, False, CASE_CLOSED_NO)
        mu_investigation_service.delete_investigation(second.id)
        self._assert_admin(accident.id, False, CASE_CLOSED_NO)
        self.assertEqual(
            mu_investigation_service.get_by_id(investigation.id).status,
            MU_STATUS_PROBIHA,
        )

    def test_closed_case_survives_investigation_lifecycle(self) -> None:
        accident = self._create(closed=True, dpn_do=date(2026, 4, 15))
        self._write_choice(accident.id, CASE_CLOSED_YES)
        investigation = self._investigation(accident.id, "Spis uzavřeného případu")
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)

        postponed = mu_investigation_service.update_investigation(
            investigation.id,
            title="Spis uzavřeného případu",
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident.id,
            started_at=date(2026, 4, 2),
            status=MU_STATUS_ODLOZENO,
        )
        assert postponed is not None
        closed = self._close(postponed)
        self._finish_editor(closed)
        reopened = mu_investigation_service.reopen_investigation(investigation.id)
        self.assertEqual(reopened.status, MU_STATUS_PROBIHA)
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)

        extra = self._close(self._investigation(accident.id, "Další spis"))
        self.assertEqual(extra.status, MU_STATUS_DOKONCENO)
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)
        self.assertCountEqual(
            self._statuses(accident.id),
            [MU_STATUS_PROBIHA, MU_STATUS_DOKONCENO],
        )

    def test_routine_save_keeps_historical_mismatch(self) -> None:
        flagged = self._create(closed=True)
        self._write_choice(flagged.id, CASE_CLOSED_NO)
        running = self._investigation(flagged.id, "Rozpracovaný spis")
        dialog = SetreniDialog(accident=accident_service.get_by_id(flagged.id))
        try:
            self.assertEqual(
                dialog._radio_choice_value(dialog.admin_pripad_uzavren),
                CASE_CLOSED_NO,
            )
            with patch.object(QMessageBox, "exec", side_effect=AssertionError("dotaz")):
                dialog._save_administrativa()
        finally:
            dialog.close()
        self._assert_admin(flagged.id, True, CASE_CLOSED_NO)
        self.assertEqual(
            mu_investigation_service.get_by_id(running.id).status,
            MU_STATUS_PROBIHA,
        )

        chosen = self._create(closed=False, dpn_do=date(2026, 4, 15))
        self._write_choice(chosen.id, CASE_CLOSED_YES)
        finished = self._close(self._investigation(chosen.id, "Hotový spis"))
        dialog = SetreniDialog(accident=accident_service.get_by_id(chosen.id))
        try:
            self.assertEqual(
                dialog._radio_choice_value(dialog.admin_pripad_uzavren),
                CASE_CLOSED_YES,
            )
            with patch.object(QMessageBox, "exec", side_effect=AssertionError("dotaz")):
                dialog._save_administrativa()
        finally:
            dialog.close()
        self._assert_admin(chosen.id, False, CASE_CLOSED_YES)
        self.assertEqual(
            mu_investigation_service.get_by_id(finished.id).status,
            MU_STATUS_DOKONCENO,
        )

    def test_rejection_keeps_case_open_and_investigation(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        investigation = self._investigation(accident.id, "Probíhající šetření")
        dialog = self._closable_dialog(accident.id)
        try:
            boxes = self._choose(dialog, QMessageBox.StandardButton.No)
        finally:
            dialog.close()

        self.assertEqual(len(boxes), 1)
        self.assertEqual(boxes[0].windowTitle(), UNFINISHED_INVESTIGATION_CLOSURE_TITLE)
        self.assertEqual(boxes[0].text(), UNFINISHED_INVESTIGATION_CLOSURE_QUESTION)
        self.assertEqual(boxes[0].defaultButton().text(), "Ne")
        self.assertEqual(
            dialog._radio_choice_value(dialog.admin_pripad_uzavren),
            CASE_CLOSED_NO,
        )
        self._assert_admin(accident.id, False, CASE_CLOSED_NO)
        self.assertEqual(
            mu_investigation_service.get_by_id(investigation.id).status,
            MU_STATUS_PROBIHA,
        )

    def test_confirmation_closes_case_and_leaves_every_investigation(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        running = self._investigation(accident.id, "Probíhá")
        postponed = self._investigation(
            accident.id,
            "Odloženo",
            status=MU_STATUS_ODLOZENO,
        )
        dialog = self._closable_dialog(accident.id)
        try:
            boxes = self._choose(dialog, QMessageBox.StandardButton.Yes)
        finally:
            dialog.close()

        self.assertEqual(len(boxes), 1)
        self.assertEqual(boxes[0].text(), UNFINISHED_INVESTIGATION_CLOSURE_QUESTION)
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)
        self.assertEqual(
            mu_investigation_service.get_by_id(running.id).status,
            MU_STATUS_PROBIHA,
        )
        self.assertEqual(
            mu_investigation_service.get_by_id(postponed.id).status,
            MU_STATUS_ODLOZENO,
        )

    def test_finished_investigation_closes_without_question(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        finished = self._close(self._investigation(accident.id, "Uzavřené šetření"))
        dialog = self._closable_dialog(accident.id)
        try:
            boxes = self._choose(dialog, None)
        finally:
            dialog.close()

        self.assertEqual(boxes, [])
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)
        self.assertEqual(
            mu_investigation_service.get_by_id(finished.id).status,
            MU_STATUS_DOKONCENO,
        )

    def test_two_finished_investigations_do_not_ask(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        first = self._close(self._investigation(accident.id, "První"))
        second = self._close(self._investigation(accident.id, "Druhý"))
        dialog = self._closable_dialog(accident.id)
        try:
            boxes = self._choose(dialog, None)
        finally:
            dialog.close()

        self.assertEqual(boxes, [])
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)
        self.assertEqual(
            [
                mu_investigation_service.get_by_id(first.id).status,
                mu_investigation_service.get_by_id(second.id).status,
            ],
            [MU_STATUS_DOKONCENO, MU_STATUS_DOKONCENO],
        )

    def test_postponed_investigation_asks_before_close(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        postponed = self._investigation(
            accident.id,
            "Odložené šetření",
            status=MU_STATUS_ODLOZENO,
        )
        dialog = self._closable_dialog(accident.id)
        try:
            boxes = self._choose(dialog, QMessageBox.StandardButton.Yes)
        finally:
            dialog.close()

        self.assertEqual(len(boxes), 1)
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)
        self.assertEqual(
            mu_investigation_service.get_by_id(postponed.id).status,
            MU_STATUS_ODLOZENO,
        )

    def test_mixed_investigations_ask_once(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        running = self._investigation(accident.id, "Ještě běží")
        finished = self._close(self._investigation(accident.id, "Už hotovo"))
        dialog = self._closable_dialog(accident.id)
        try:
            boxes = self._choose(dialog, QMessageBox.StandardButton.No)
        finally:
            dialog.close()

        self.assertEqual(len(boxes), 1)
        self._assert_admin(accident.id, False, CASE_CLOSED_NO)
        self.assertEqual(
            mu_investigation_service.get_by_id(running.id).status,
            MU_STATUS_PROBIHA,
        )
        self.assertEqual(
            mu_investigation_service.get_by_id(finished.id).status,
            MU_STATUS_DOKONCENO,
        )

    def test_other_accident_investigation_does_not_ask(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        other = self._create(jmeno_prijmeni="Jiný zaměstnanec", dpn_do=date(2026, 4, 15))
        foreign = self._investigation(other.id, "Šetření jiného úrazu")
        dialog = self._closable_dialog(accident.id)
        try:
            boxes = self._choose(dialog, None)
        finally:
            dialog.close()

        self.assertEqual(boxes, [])
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)
        self.assertFalse(accident_service.get_by_id(other.id).closed)
        self.assertEqual(
            mu_investigation_service.get_by_id(foreign.id).status,
            MU_STATUS_PROBIHA,
        )

    def test_no_investigation_closes_without_question(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        dialog = self._closable_dialog(accident.id)
        try:
            boxes = self._choose(dialog, None)
        finally:
            dialog.close()

        self.assertEqual(boxes, [])
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)

    def test_open_dpn_blocks_before_question(self) -> None:
        accident = self._create()
        investigation = self._investigation(accident.id, "Šetření při otevřené neschopnosti")
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        try:
            with patch(
                "moduly.kniha_urazu.ui.setreni.setreni_dialog.QMessageBox.warning"
            ) as warning, patch.object(QMessageBox, "exec") as execute:
                dialog._set_radio_choice(dialog.admin_pripad_uzavren, CASE_CLOSED_YES)
                dialog._save_administrativa()
        finally:
            dialog.close()

        execute.assert_not_called()
        warning.assert_called()
        self.assertEqual(warning.call_args.args[1], CLOSURE_BLOCKED_TITLE)
        self.assertIn(DPN_NOT_ENDED_CLOSURE_MESSAGE, warning.call_args.args[2])
        self.assertEqual(
            dialog._radio_choice_value(dialog.admin_pripad_uzavren),
            CASE_CLOSED_NO,
        )
        self.assertFalse(accident_service.get_by_id(accident.id).closed)
        self.assertNotEqual(self._choice(accident.id), CASE_CLOSED_YES)
        self.assertEqual(
            mu_investigation_service.get_by_id(investigation.id).status,
            MU_STATUS_PROBIHA,
        )

    def test_unfinished_record_blocks_before_question(self) -> None:
        accident = self._create(dpn_do=date(2026, 4, 15))
        investigation = self._investigation(accident.id, "Šetření při nedokončeném záznamu")
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        try:
            with patch(
                "moduly.kniha_urazu.ui.setreni.setreni_dialog.QMessageBox.warning"
            ) as warning, patch.object(QMessageBox, "exec") as execute:
                dialog._set_radio_choice(dialog.admin_pripad_uzavren, CASE_CLOSED_YES)
                dialog._save_administrativa()
        finally:
            dialog.close()

        execute.assert_not_called()
        warning.assert_called()
        self.assertEqual(warning.call_args.args[1], CLOSURE_BLOCKED_TITLE)
        self.assertIn(ZOU_NOT_DONE_CLOSURE_INTRO, warning.call_args.args[2])
        self.assertNotIn(
            UNFINISHED_INVESTIGATION_CLOSURE_QUESTION,
            warning.call_args.args[2],
        )
        self.assertFalse(accident_service.get_by_id(accident.id).closed)
        self.assertEqual(
            mu_investigation_service.get_by_id(investigation.id).status,
            MU_STATUS_PROBIHA,
        )

    def test_administrative_reopen_leaves_investigations(self) -> None:
        accident = self._create(closed=True, dpn_do=date(2026, 4, 15))
        self._write_choice(accident.id, CASE_CLOSED_YES)
        running = self._investigation(accident.id, "Stále probíhá")
        finished = self._close(self._investigation(accident.id, "Dokončeno dříve"))
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        try:
            self.assertEqual(
                dialog._radio_choice_value(dialog.admin_pripad_uzavren),
                CASE_CLOSED_YES,
            )
            with patch.object(QMessageBox, "exec", side_effect=AssertionError("dotaz")):
                dialog._set_radio_choice(dialog.admin_pripad_uzavren, CASE_CLOSED_NO)
                dialog._save_administrativa()
        finally:
            dialog.close()

        self._assert_admin(accident.id, False, CASE_CLOSED_NO)
        self.assertEqual(
            mu_investigation_service.get_by_id(running.id).status,
            MU_STATUS_PROBIHA,
        )
        self.assertEqual(
            mu_investigation_service.get_by_id(finished.id).status,
            MU_STATUS_DOKONCENO,
        )

    def test_accident_record_save_leaves_both_processes(self) -> None:
        accident = self._create(closed=True, dpn_do=date(2026, 4, 15))
        self._write_choice(accident.id, CASE_CLOSED_YES)
        investigation = self._investigation(accident.id, "Nedotčený spis")
        accident_service.update_accident(
            accident.id,
            popis_urazoveho_deje="Upravený popis z karty úrazu",
        )
        stored = accident_service.get_by_id(accident.id)
        self.assertEqual(stored.popis_urazoveho_deje, "Upravený popis z karty úrazu")
        self._assert_admin(accident.id, True, CASE_CLOSED_YES)
        self.assertEqual(
            mu_investigation_service.get_by_id(investigation.id).status,
            MU_STATUS_PROBIHA,
        )

    def _create(self, **overrides):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "druh_urazu": KIND_OVER_3,
            "accident_date": date(2026, 4, 1),
            "popis_urazoveho_deje": "Pád",
            "dpn_od": date(2026, 4, 1),
            "dpn_do": None,
        }
        data.update(overrides)
        return accident_service.create_accident(**data)

    def _write_choice(self, accident_id: int, choice: str) -> None:
        current = self._saved_data(accident_id)
        current["admin_pripad_uzavren"] = choice
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(current, ensure_ascii=False),
        )

    def _saved_data(self, accident_id: int) -> dict:
        investigation = investigation_service.get_or_create(accident_id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        if not str(raw).strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}

    def _choice(self, accident_id: int) -> str:
        return str(self._saved_data(accident_id).get("admin_pripad_uzavren") or "")

    def _assert_admin(self, accident_id: int, closed: bool, choice: str) -> None:
        accident = accident_service.get_by_id(accident_id)
        assert accident is not None
        self.assertEqual(bool(accident.closed), closed)
        self.assertEqual(self._choice(accident_id), choice)

    def _investigation(self, accident_id: int, title: str, status: str = MU_STATUS_PROBIHA):
        return mu_investigation_service.create_investigation(
            title=title,
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident_id,
            source_label=title,
            started_at=date(2026, 4, 2),
            status=status,
        )

    def _close(self, investigation):
        return mu_investigation_service.close_investigation(
            investigation.id,
            title=investigation.title,
            source_type=investigation.source_type,
            source_id=investigation.source_id,
            conclusion="Závěrečné shrnutí šetření.",
            zaver_json=json.dumps(_CLOSURE, ensure_ascii=False),
        )

    def _statuses(self, accident_id: int) -> list[str]:
        found = [
            item.status
            for item in mu_investigation_service.get_all()
            if item.source_type == SOURCE_TYPE_ACCIDENT and item.source_id == accident_id
        ]
        return sorted(found)

    def _finish_editor(self, investigation) -> None:
        page = VysetrovaniMuPage()
        dialog = MuInvestigationDialog(page, investigation=investigation)
        dialog._was_saved = True
        try:
            with patch("moduly.vysetrovani_mu.ui.vysetrovani_mu_page.exec_maximized"):
                page._finish_investigation_editor(dialog)
        finally:
            dialog.deleteLater()
            page.deleteLater()

    def _closable_dialog(self, accident_id: int) -> SetreniDialog:
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident_id))
        self._mark_record_done(dialog)
        return dialog

    def _mark_record_done(self, dialog: SetreniDialog) -> None:
        for row in list(dialog.admin_ohlaseni_rows) + list(dialog._admin_all_zaslani_rows()):
            if row.get("key") in ZAKONNA_POJISTOVNA_KEYS:
                continue
            if row.get("datum") is None:
                continue
            dialog._set_date_widget(row["datum"], date(2026, 4, 16))

    def _choose(self, dialog: SetreniDialog, answer):
        boxes = []

        def fake_exec(box):
            boxes.append(box)
            if answer is None:
                raise AssertionError("Potvrzení nemělo přijít.")
            return answer

        with patch.object(QMessageBox, "exec", fake_exec):
            dialog._set_radio_choice(dialog.admin_pripad_uzavren, CASE_CLOSED_YES)
            dialog._save_administrativa()
        return boxes


if __name__ == "__main__":
    unittest.main()
