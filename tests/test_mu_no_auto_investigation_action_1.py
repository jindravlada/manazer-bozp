"""Kontrola spisu MU doporučuje, ale vyšetřovací úkon sama nezakládá."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QPushButton

_TMP = Path(tempfile.mkdtemp(prefix="mu-no-auto-action-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.shared.constants import ENTITY_MU_INVESTIGATION
    from core.shared.sluzby.finding_service import finding_service
    from core.shared.sluzby.finding_task_service import finding_task_service
    from moduly.ukoly.constants import TASK_TYPE_INVESTIGATION_ACTION
    from moduly.ukoly.repository.task_repository import TaskRepository
    from moduly.ukoly.sluzby.task_service import (
        TASK_MU_MESSAGE,
        TaskDeleteBlocked,
        task_service,
    )
    from moduly.ukoly.ui.task_dialog import TaskDialog
    from moduly.ukoly.ui.ukoly_page import UkolyPage
    from moduly.vysetrovani_mu.constants import (
        ISHIKAWA_LEVEL_ZAKLADNI,
        ISHIKAWA_STATUS_HYPOTEZA,
        ISHIKAWA_STATUS_POTVRZENO,
        ISHIKAWA_STATUS_VYVRACENO,
        MU_STATUS_PROBIHA,
    )
    from moduly.vysetrovani_mu.sluzby.mu_investigation_check import (
        run_investigation_checks,
    )
    from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
        mu_investigation_service,
    )
    from moduly.vysetrovani_mu.sluzby.mu_report_service import mu_report_service
    from moduly.vysetrovani_mu.ui.mu_findings_widget import MuFindingsWidget
    from moduly.vysetrovani_mu.ui.mu_investigation_check_dialog import (
        MuInvestigationCheckDialog,
    )
    from moduly.vysetrovani_mu.ui.mu_ishikawa_widget import MuIshikawaWidget

_LEGACY_TITLE = "Vytvořit zjištění k příčině Podcenění rizika"
_ACTIVE_MEASURE = "Doplnit zábradlí na plošině"
_CANCELED_MEASURE = "Označit schodiště výstražnou páskou"


def _cause(status: str) -> str:
    return json.dumps({
        "causes": [{
            "id": "pricina-1",
            "factor": "Podcenění rizika",
            "description": "Obsluha podcenila riziko pádu.",
            "status": status,
            "cause_level": ISHIKAWA_LEVEL_ZAKLADNI,
            "evidence": "Fotografie schodiště.",
        }],
    })


def _snapshot(investigation_id: int, status: str, conclusion: str, ishikawa_json: str) -> dict:
    return {
        "investigation_id": investigation_id,
        "status": status,
        "conclusion": conclusion,
        "zaver": {
            "vysledek_prubeh": "Pád ze schodů.",
            "vysledek_hlavni_priciny": "Podcenění rizika pádu.",
        },
        "causes": json.loads(ishikawa_json)["causes"],
        "findings": finding_service.get_for_entity(
            ENTITY_MU_INVESTIGATION,
            investigation_id,
        ),
        "oznameni": {},
        "zajisteni": {},
        "svedci": {},
        "casova_osa": {},
    }


def _task_fingerprint(task) -> tuple:
    return (
        task.id,
        task.title,
        task.description,
        task.status,
        task.priority,
        task.due_date,
        task.canceled,
        task.completed,
        task.note,
        task.source_module,
        task.source_record_id,
        task.task_type,
        task.source_check_code,
        task.responsible_person,
        task.created_at,
        task.updated_at,
    )


def _odt_text(path: Path) -> str:
    import re
    import zipfile

    with zipfile.ZipFile(path) as archive:
        content = archive.read("content.xml").decode("utf-8")
    visible = content.replace("<text:line-break/>", "\n")
    visible = re.sub(r"<[^>]+>", " ", visible)
    return re.sub(r"\s+", " ", visible).strip()


class MuNoAutoInvestigationAction1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _create(self, **kwargs):
        kwargs.setdefault("started_at", date(2026, 12, 1))
        kwargs.setdefault("status", MU_STATUS_PROBIHA)
        return mu_investigation_service.create_investigation(**kwargs)

    def _save(self, investigation, *, status: str, ishikawa_json: str, conclusion: str = ""):
        return mu_investigation_service.update_investigation(
            investigation.id,
            title=investigation.title,
            status=status,
            ishikawa_json=ishikawa_json,
            zaver_json=json.dumps({
                "vysledek_prubeh": "Pád ze schodů.",
                "vysledek_hlavni_priciny": "Podcenění rizika pádu.",
            }),
            conclusion=conclusion,
        )

    def test_check_dialog_only_displays_the_recommendation(self) -> None:
        with self.assertRaises(ModuleNotFoundError):
            importlib.import_module(
                "moduly.vysetrovani_mu.sluzby.mu_investigation_action_service"
            )

        investigation = self._create(title="Jen doporučení")
        before = {task.id for task in task_service.get_all_tasks()}
        saved = self._save(
            investigation,
            status=MU_STATUS_PROBIHA,
            ishikawa_json=_cause(ISHIKAWA_STATUS_POTVRZENO),
        )
        snapshot = _snapshot(
            saved.id,
            saved.status,
            saved.conclusion,
            saved.ishikawa_json,
        )
        first = run_investigation_checks(snapshot)
        second = run_investigation_checks(snapshot)
        root = next(
            item for item in second
            if item.suggested_task_title == _LEGACY_TITLE
        )
        self.assertEqual(
            [item.check_code for item in first],
            [item.check_code for item in second],
        )
        self.assertTrue(root.has_suggested_action())
        self.assertFalse(root.can_create_task)
        self.assertTrue(all(not item.can_create_task for item in second))

        dialog = MuInvestigationCheckDialog(
            snapshot=snapshot,
            investigation_id=saved.id,
        )
        dialog.show()
        self.app.processEvents()
        try:
            labels = [button.text() for button in dialog.findChildren(QPushButton)]
            self.assertNotIn("Vytvořit vyšetřovací úkon", labels)
            self.assertFalse(hasattr(dialog, "_create_action_btn"))
            selected = False
            for table in dialog._tables:
                for row in range(table.rowCount()):
                    name = table.item(row, 1)
                    if name is not None and name.text() == "Kořenová příčina bez zjištění":
                        table.selectRow(row)
                        selected = True
                        break
            self.assertTrue(selected)
            self.app.processEvents()
            self.assertEqual(dialog._suggestion_title_label.text(), _LEGACY_TITLE)
            self.assertIn("zjištění", dialog._suggestion_description_label.text())
            self.assertTrue(dialog._suggestion_details.isVisible())
            notes = [
                label.text()
                for label in dialog.findChildren(type(dialog._suggestion_empty_label))
                if "nezakládá" in label.text()
            ]
            self.assertTrue(notes)
            dialog._navigate_to_selected()
        finally:
            dialog.close()
            dialog.deleteLater()

        again = MuInvestigationCheckDialog(snapshot=snapshot, investigation_id=saved.id)
        again.close()
        again.deleteLater()
        self.assertEqual({task.id for task in task_service.get_all_tasks()}, before)
        self.assertEqual(
            finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, saved.id),
            [],
        )

    def test_save_status_check_and_report_do_not_touch_existing_tasks(self) -> None:
        investigation = self._create(title="Starší úkon zůstává")
        legacy = task_service.create_task(
            title=_LEGACY_TITLE,
            description="Z potvrzené kořenové příčiny vytvořit zjištění a navrhnout opatření.",
            priority="Vysoká",
            due_date=date(2026, 12, 15),
            note="Ponechat beze změny.",
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
            task_type=TASK_TYPE_INVESTIGATION_ACTION,
            source_check_code="ishikawa.root_no_finding_pricina-1",
        )
        active = task_service.create_task(
            title=_ACTIVE_MEASURE,
            due_date=date(2026, 12, 20),
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
        )
        before = {
            legacy.id: _task_fingerprint(task_service.get_task_by_id(legacy.id)),
            active.id: _task_fingerprint(task_service.get_task_by_id(active.id)),
        }
        before_ids = {task.id for task in task_service.get_all_tasks()}

        saved = self._save(
            investigation,
            status=MU_STATUS_PROBIHA,
            ishikawa_json=_cause(ISHIKAWA_STATUS_HYPOTEZA),
        )
        saved = self._save(
            saved,
            status=MU_STATUS_PROBIHA,
            ishikawa_json=_cause(ISHIKAWA_STATUS_POTVRZENO),
        )
        run_investigation_checks(_snapshot(
            saved.id, saved.status, saved.conclusion, saved.ishikawa_json,
        ))
        saved = mu_investigation_service.close_investigation(
            saved.id,
            title=saved.title,
            ishikawa_json=_cause(ISHIKAWA_STATUS_VYVRACENO),
            zaver_json=json.dumps({
                "vysledek_prubeh": "Pád ze schodů.",
                "vysledek_hlavni_priciny": "Podcenění rizika pádu.",
                "uzavreni_datum": "2026-12-02",
                "uzavreni_vedouci": "Vedoucí šetření",
            }),
            conclusion="Uzavřeno bez automatického úkolu.",
        )
        run_investigation_checks(_snapshot(
            saved.id, saved.status, saved.conclusion, saved.ishikawa_json,
        ))
        run_investigation_checks(_snapshot(
            saved.id, saved.status, saved.conclusion, saved.ishikawa_json,
        ))
        mu_report_service.generate_for_investigation(saved.id)
        mu_report_service.generate_for_investigation(saved.id)

        self.assertEqual({task.id for task in task_service.get_all_tasks()}, before_ids)
        self.assertEqual(
            finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, saved.id),
            [],
        )
        self.assertEqual(_task_fingerprint(task_service.get_task_by_id(legacy.id)), before[legacy.id])
        self.assertEqual(_task_fingerprint(task_service.get_task_by_id(active.id)), before[active.id])
        stored_cause = json.loads(saved.ishikawa_json)["causes"][0]
        self.assertEqual(stored_cause["factor"], "Podcenění rizika")
        self.assertEqual(stored_cause["status"], ISHIKAWA_STATUS_VYVRACENO)

    def test_manual_finding_and_task_remain_available(self) -> None:
        investigation = self._create(title="Ruční záznamy")
        ishikawa = MuIshikawaWidget()
        findings = MuFindingsWidget()
        agenda = UkolyPage()
        try:
            self.assertEqual(ishikawa.create_finding_btn.text(), "Vytvořit zjištění")
            self.assertEqual(findings.add_btn.text(), "Přidat")
            self.assertEqual(findings.task_actions.button.text(), "")
            self.assertIn("Nové opatření", [button.text() for button in agenda.findChildren(QPushButton)])
        finally:
            ishikawa.deleteLater()
            findings.deleteLater()
            agenda.deleteLater()

        finding = finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            description="Chybí zábradlí u schodiště.",
            reference_label="Ruční",
        )
        task = finding_task_service.create_task_from_finding(finding.id)
        stored_finding = finding_service.get_for_entity(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
        )
        self.assertEqual(len(stored_finding), 1)
        self.assertEqual(stored_finding[0].task_id, task.id)
        self.assertEqual(task_service.get_task_by_id(task.id).title, task.title)
        text = _odt_text(mu_report_service.generate_for_investigation(investigation.id))
        self.assertIn("Chybí zábradlí u schodiště.", text)
        self.assertIn(task.title, text)

    def test_canceled_tasks_stay_out_of_proposed_measures(self) -> None:
        investigation = self._create(
            title="Zrušená opatření",
            conclusion="Shrnutí pro vedení.",
        )
        task_service.create_task(
            title=_ACTIVE_MEASURE,
            due_date=date(2026, 12, 20),
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
        )
        canceled_measure = task_service.create_task(
            title=_CANCELED_MEASURE,
            due_date=date(2026, 12, 21),
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
        )
        canceled_action = task_service.create_task(
            title=_LEGACY_TITLE,
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
            task_type=TASK_TYPE_INVESTIGATION_ACTION,
            source_check_code="ishikawa.root_no_finding_pricina-1",
        )
        linked = task_service.create_task(title="Zrušený úkol ke zjištění")
        linked_finding = finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            description="Zjištění se zrušeným úkolem.",
            task_id=linked.id,
        )
        self.assertTrue(task_service.cancel_task(canceled_measure.id))
        self.assertTrue(task_service.cancel_task(canceled_action.id))
        self.assertTrue(task_service.cancel_task(linked.id))
        text = _odt_text(mu_report_service.generate_for_investigation(investigation.id))

        with self.subTest("aktivní opatření zůstává"):
            self.assertIn(_ACTIVE_MEASURE, text)
        with self.subTest("zrušený vyšetřovací úkon"):
            self.assertNotIn(_LEGACY_TITLE, text)
        with self.subTest("zrušené uživatelem zadané opatření"):
            self.assertNotIn(_CANCELED_MEASURE, text)
        with self.subTest("zrušený úkol navázaný na zjištění"):
            self.assertNotIn("Zrušený úkol ke zjištění", text)
            self.assertNotIn("Zjištění se zrušeným úkolem.", text)
            self.assertNotIn("Hlavní zjištění", text)

        self.assertNotIn("stav: Zrušeno", text)
        kept_measure = task_service.get_task_by_id(canceled_measure.id)
        kept_action = task_service.get_task_by_id(canceled_action.id)
        self.assertIsNotNone(kept_measure)
        self.assertTrue(kept_measure.canceled)
        self.assertEqual(kept_measure.title, _CANCELED_MEASURE)
        self.assertEqual(kept_measure.status, "Zrušeno")
        self.assertIsNotNone(kept_action)
        self.assertTrue(kept_action.canceled)
        self.assertEqual(kept_action.title, _LEGACY_TITLE)
        stored_finding = finding_service.get_by_id(linked_finding.id)
        self.assertEqual(stored_finding.description, "Zjištění se zrušeným úkolem.")
        self.assertEqual(stored_finding.task_id, linked.id)
        self.assertTrue(task_service.get_task_by_id(linked.id).canceled)

        only_canceled = self._create(title="Jen zrušené úkoly", conclusion="Zůstává závěr.")
        sole = task_service.create_task(
            title="Jediné zrušené opatření",
            due_date=date(2026, 12, 22),
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=only_canceled.id,
        )
        before = _task_fingerprint(task_service.get_task_by_id(sole.id))
        self.assertTrue(task_service.cancel_task(sole.id))
        canceled_fingerprint = _task_fingerprint(task_service.get_task_by_id(sole.id))
        empty_text = _odt_text(mu_report_service.generate_for_investigation(only_canceled.id))
        self.assertNotIn("Navržená opatření a navazující úkoly", empty_text)
        self.assertNotIn("Jediné zrušené opatření", empty_text)
        self.assertIn("Zůstává závěr.", empty_text)
        self.assertEqual(_task_fingerprint(task_service.get_task_by_id(sole.id)), canceled_fingerprint)
        self.assertNotEqual(canceled_fingerprint, before)

    def test_cancel_keeps_the_task_and_linked_task_cannot_be_deleted(self) -> None:
        investigation = self._create(title="Zrušení nebo smazání")
        unlinked = task_service.create_task(
            title=_LEGACY_TITLE,
            description="Nevyžádaný úkon bez vazby na zjištění.",
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
            task_type=TASK_TYPE_INVESTIGATION_ACTION,
            source_check_code="ishikawa.root_no_finding_pricina-1",
        )
        linked_task = task_service.create_task(
            title="Úkol navázaný na zjištění",
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
        )
        finding = finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            description="Zjištění s vazbou.",
            task_id=linked_task.id,
        )

        page = UkolyPage()
        editor = TaskDialog(page, task=unlinked)
        try:
            page_labels = [button.text() for button in page.findChildren(QPushButton)]
            editor_labels = [button.text() for button in editor.findChildren(QPushButton)]
            self.assertIn("Zrušit / netrvá", page_labels)
            self.assertIn("Smazat", page_labels)
            self.assertNotIn("Smazat", editor_labels)
        finally:
            editor.close()
            editor.deleteLater()
            page.close()
            page.deleteLater()

        with self.assertRaises(TaskDeleteBlocked) as blocked:
            task_service.delete_task(unlinked.id)
        self.assertIn(TASK_MU_MESSAGE, blocked.exception.reasons)
        self.assertIsNotNone(task_service.get_task_by_id(unlinked.id))

        self.assertFalse(hasattr(TaskRepository, "delete"))
        self.assertFalse(any(
            name.startswith("delete") for name in dir(task_service.repository)
        ))

        self.assertTrue(task_service.cancel_task(unlinked.id))
        kept = task_service.get_task_by_id(unlinked.id)
        self.assertIsNotNone(kept)
        self.assertTrue(kept.canceled)
        self.assertEqual(kept.title, _LEGACY_TITLE)
        self.assertEqual(kept.description, "Nevyžádaný úkon bez vazby na zjištění.")
        self.assertEqual(kept.task_type, TASK_TYPE_INVESTIGATION_ACTION)
        self.assertEqual(
            finding_service.get_by_id(finding.id).task_id,
            linked_task.id,
        )
        self.assertIsNotNone(task_service.get_task_by_id(linked_task.id))
