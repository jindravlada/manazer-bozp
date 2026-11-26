"""Volitelný požadovaný objektivní důkaz u otázek prověrek."""

from __future__ import annotations

import importlib
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

_TMP = Path(tempfile.mkdtemp())


def _bootstrap() -> None:
    import core.database.session as session_module
    import core.services.storage_service as storage_module
    import moduly.proverky.sluzby.proverky_knowledge_service as knowledge_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()
    importlib.reload(session_module)
    from core.database.database_initializer import initialize_database

    initialize_database()
    importlib.reload(knowledge_module)


with patch.object(Path, "home", return_value=_TMP):
    _bootstrap()

from moduly.proverky.constants import OBJECTIVE_EVIDENCE_FIELD, OBJECTIVE_EVIDENCE_LABEL
from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
    inspection_methodology_snapshot_service,
)
from moduly.proverky.sluzby.inspection_scope_service import inspection_scope_service
from moduly.proverky.sluzby.proverky_knowledge_service import proverky_knowledge_service
from moduly.proverky.ui.bozp_knowledge_section_widget import BozpKnowledgeSectionWidget
from moduly.proverky.ui.proverky_knowledge_list_item_dialog import (
    ProverkyKnowledgeListItemDialog,
)


class ProverkyObjectiveEvidenceTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_blank_evidence_is_omitted_and_filled_value_is_kept(self) -> None:
        normalized = proverky_knowledge_service.normalize_kontrolni_body(
            [
                {"id": "stara", "nazev": "Starší otázka", "popis": "Jen popis"},
                {
                    "id": "nova",
                    "nazev": "Nová otázka",
                    "popis": "Popis",
                    OBJECTIVE_EVIDENCE_FIELD: "  Fotografie  ",
                },
                {
                    "id": "prazdna",
                    "nazev": "Bez důkazu",
                    OBJECTIVE_EVIDENCE_FIELD: "   ",
                },
            ]
        )
        by_id = {item["id"]: item for item in normalized}
        self.assertNotIn(OBJECTIVE_EVIDENCE_FIELD, by_id["stara"])
        self.assertNotIn(OBJECTIVE_EVIDENCE_FIELD, by_id["prazdna"])
        self.assertEqual(by_id["nova"][OBJECTIVE_EVIDENCE_FIELD], "Fotografie")
        self.assertEqual(by_id["nova"]["popis"], "Popis")

    def test_editor_edits_optional_evidence(self) -> None:
        dialog = ProverkyKnowledgeListItemDialog(
            title="Upravit otázku",
            item={
                "id": "otazka",
                "nazev": "Je cesta volná",
                "popis": "Původní popis",
                OBJECTIVE_EVIDENCE_FIELD: "Původní důkaz",
            },
            include_zavaznost=True,
            include_verification_type=True,
            include_objective_evidence=True,
        )
        self.assertEqual(dialog._objective_edit.toPlainText(), "Původní důkaz")
        dialog._objective_edit.setPlainText("Protokol o kontrole")
        stored = dialog.get_data()
        self.assertEqual(stored["popis"], "Původní popis")
        self.assertEqual(stored[OBJECTIVE_EVIDENCE_FIELD], "Protokol o kontrole")
        dialog._objective_edit.clear()
        self.assertNotIn(OBJECTIVE_EVIDENCE_FIELD, dialog.get_data())

        plain = ProverkyKnowledgeListItemDialog(
            title="Jiná položka",
            item={"id": "zavada", "nazev": "Závada"},
        )
        self.assertIsNone(plain._objective_edit)

    def test_inspection_shows_evidence_apart_from_description(self) -> None:
        section = {
            "id": "sekce",
            "nazev": "Sekce",
            "aktivni": True,
            "kontrolni_body": [
                {
                    "id": "otazka",
                    "nazev": "Je cesta volná",
                    "popis": "Popis otázky",
                    "aktivni": True,
                    "verification_type": "dokumentace",
                    OBJECTIVE_EVIDENCE_FIELD: "Fotografie únikové cesty",
                },
                {
                    "id": "stara",
                    "nazev": "Starší otázka",
                    "popis": "Jen popis",
                    "aktivni": True,
                    "verification_type": "dokumentace",
                },
            ],
        }
        widget = BozpKnowledgeSectionWidget()
        widget.set_section(
            section,
            area_id="oblast",
            area_label="Oblast",
            section_label="Sekce",
        )
        captions = [
            label.text()
            for label in widget.findChildren(QLabel)
            if label.objectName() == "ControlPointEvidenceLabel"
        ]
        evidence = [
            label.text()
            for label in widget.findChildren(QLabel)
            if label.objectName() == "ControlPointEvidence"
        ]
        descriptions = [
            label.text()
            for label in widget.findChildren(QLabel)
            if label.objectName() == "InfoText"
        ]
        self.assertEqual(captions, [OBJECTIVE_EVIDENCE_LABEL])
        self.assertEqual(evidence, ["Fotografie únikové cesty"])
        self.assertIn("Popis otázky", descriptions)
        self.assertIn("Jen popis", descriptions)
        self.assertNotIn(OBJECTIVE_EVIDENCE_LABEL, descriptions)

    def test_move_and_copy_keep_evidence(self) -> None:
        source_area, source_section, question, target_area, target_section = self._movable_pair()
        evidence = "Doklad o školení"
        self._set_evidence(source_area.id, source_section["id"], question["id"], evidence)
        untouched = self._sibling_without_evidence(source_area.id, source_section["id"], question["id"])

        moved, errors = proverky_knowledge_service.move_question(
            source_area.id,
            source_section["id"],
            question["id"],
            target_area.id,
            target_section["id"],
        )
        self.assertTrue(moved, errors)
        stored = self._question(target_area.id, target_section["id"], question["id"])
        self.assertEqual(stored[OBJECTIVE_EVIDENCE_FIELD], evidence)
        self.assertEqual(stored["id"], question["id"])
        if untouched is not None:
            sibling = self._question(source_area.id, source_section["id"], untouched)
            self.assertNotIn(OBJECTIVE_EVIDENCE_FIELD, sibling)

        copied_id, copy_errors = proverky_knowledge_service.copy_question(
            target_area.id,
            target_section["id"],
            question["id"],
            source_area.id,
            source_section["id"],
        )
        self.assertTrue(copied_id, copy_errors)
        self.assertNotEqual(copied_id, question["id"])
        copied = self._question(source_area.id, source_section["id"], copied_id)
        self.assertEqual(copied[OBJECTIVE_EVIDENCE_FIELD], evidence)
        self.assertEqual(copied["popis"], stored.get("popis"))
        self.assertEqual(copied.get("zavaznost"), stored.get("zavaznost"))
        self.assertEqual(copied.get("verification_type"), stored.get("verification_type"))

    def test_existing_snapshot_ignores_later_evidence(self) -> None:
        inspection = bozp_inspection_service.create_inspection(
            title="Snímek před důkazem",
            started_at=date(2026, 6, 1),
            finished_at=date(2026, 6, 2),
        )
        self.assertTrue(inspection_scope_service.prepare(inspection.id))
        before = inspection_methodology_snapshot_service.payload_for_inspection(inspection.id)
        before_hash = inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).content_hash
        area, section, question, _target_area, _target_section = self._movable_pair()
        evidence = "Důkaz až po přípravě prověrky"
        self._set_evidence(area.id, section["id"], question["id"], evidence)

        after = inspection_methodology_snapshot_service.payload_for_inspection(inspection.id)
        after_hash = inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).content_hash
        self.assertEqual(after, before)
        self.assertEqual(after_hash, before_hash)
        self.assertNotIn(evidence, inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).payload_json)

        fresh = bozp_inspection_service.create_inspection(title="Nová prověrka")
        self.assertTrue(inspection_scope_service.prepare(fresh.id))
        payload = inspection_methodology_snapshot_service.payload_for_inspection(fresh.id)
        self.assertIn(evidence, inspection_methodology_snapshot_service.repository.get_for_inspection(
            fresh.id
        ).payload_json)
        self.assertEqual(before_hash, inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).content_hash)
        self.assertIsInstance(payload, dict)

    def _set_evidence(self, area_id: str, section_id: str, question_id: str, evidence: str) -> None:
        section = proverky_knowledge_service.get_section(area_id, section_id)
        self.assertIsNotNone(section)
        questions = []
        for item in section.get("kontrolni_body") or []:
            copied = dict(item)
            if copied.get("id") == question_id:
                copied[OBJECTIVE_EVIDENCE_FIELD] = evidence
            questions.append(copied)
        section = dict(section)
        section["kontrolni_body"] = questions
        saved, errors = proverky_knowledge_service.save_section(area_id, section_id, section)
        self.assertTrue(saved, errors)

    def _sibling_without_evidence(self, area_id: str, section_id: str, question_id: str) -> str | None:
        section = proverky_knowledge_service.get_section(area_id, section_id)
        for item in section.get("kontrolni_body") or []:
            if item.get("id") != question_id and OBJECTIVE_EVIDENCE_FIELD not in item:
                return item["id"]
        return None

    def _question(self, area_id: str, section_id: str, question_id: str) -> dict:
        section = proverky_knowledge_service.get_section(area_id, section_id)
        self.assertIsNotNone(section)
        for item in section.get("kontrolni_body") or []:
            if item.get("id") == question_id:
                return item
        self.fail(question_id)

    def _movable_pair(self):
        areas = proverky_knowledge_service.get_areas(include_inactive=True)
        for area in areas:
            knowledge = proverky_knowledge_service.load_area_knowledge(area)
            for section in knowledge.get("sekce") or []:
                if not isinstance(section, dict):
                    continue
                for item in section.get("kontrolni_body") or []:
                    if not isinstance(item, dict) or not item.get("id"):
                        continue
                    for other in areas:
                        other_knowledge = proverky_knowledge_service.load_area_knowledge(other)
                        for other_section in other_knowledge.get("sekce") or []:
                            if not isinstance(other_section, dict) or not other_section.get("id"):
                                continue
                            if other.id == area.id and other_section["id"] == section["id"]:
                                continue
                            ids = {
                                question.get("id")
                                for question in other_section.get("kontrolni_body") or []
                                if isinstance(question, dict)
                            }
                            if item["id"] in ids:
                                continue
                            return area, section, dict(item), other, other_section
        self.fail("Katalog neobsahuje otázku, kterou lze přesunout.")
