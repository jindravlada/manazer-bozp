"""Přesun a kopie otázky v katalogu prověrek nemění hotové snímky."""

from __future__ import annotations

import importlib
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton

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

from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
    inspection_methodology_snapshot_service,
)
from moduly.proverky.sluzby.inspection_scope_service import inspection_scope_service
from moduly.proverky.sluzby.proverky_knowledge_service import proverky_knowledge_service
from moduly.proverky.ui.proverky_knowledge_editor_dialog import ProverkyKnowledgeEditorDialog


class ProverkyQuestionTransferTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_move_keeps_identity_and_properties(self) -> None:
        source_area, source_section, question, target_area, target_section = self._movable_pair()
        question["dalsi_vlastnost"] = "zachovat"
        self._write_question(source_area.id, source_section["id"], question)

        moved, errors = proverky_knowledge_service.move_question(
            source_area.id,
            source_section["id"],
            question["id"],
            target_area.id,
            target_section["id"],
        )
        self.assertTrue(moved, errors)
        stored = self._stored_question(target_area.id, target_section["id"], question["id"])
        self.assertEqual(stored["id"], question["id"])
        self.assertEqual(stored["nazev"], question["nazev"])
        self.assertEqual(stored.get("popis"), question.get("popis"))
        self.assertEqual(stored.get("zavaznost"), question.get("zavaznost"))
        self.assertEqual(stored.get("verification_type"), question.get("verification_type"))
        self.assertEqual(stored["dalsi_vlastnost"], "zachovat")
        self.assertIsNone(
            self._find_question(source_area.id, source_section["id"], question["id"])
        )

        same, same_errors = proverky_knowledge_service.move_question(
            target_area.id,
            target_section["id"],
            question["id"],
            target_area.id,
            target_section["id"],
        )
        self.assertFalse(same)
        self.assertTrue(same_errors)

    def test_copy_gets_new_id_and_keeps_properties(self) -> None:
        source_area, source_section, question, target_area, target_section = self._movable_pair(
            other_area=True,
        )
        question["dalsi_vlastnost"] = "kopie"
        self._write_question(source_area.id, source_section["id"], question)
        before_ids = {
            item["id"]
            for item in self._section(target_area.id, target_section["id"])["kontrolni_body"]
        }

        new_id, errors = proverky_knowledge_service.copy_question(
            source_area.id,
            source_section["id"],
            question["id"],
            target_area.id,
            target_section["id"],
        )
        self.assertTrue(new_id, errors)
        self.assertNotEqual(new_id, question["id"])
        self.assertNotIn(new_id, before_ids)
        copied = self._stored_question(target_area.id, target_section["id"], new_id)
        original = self._stored_question(source_area.id, source_section["id"], question["id"])
        self.assertEqual(original["nazev"], question["nazev"])
        self.assertEqual(copied["nazev"], question["nazev"])
        self.assertEqual(copied["popis"], original["popis"])
        self.assertEqual(copied["zavaznost"], original["zavaznost"])
        self.assertEqual(copied["verification_type"], original["verification_type"])
        self.assertEqual(copied["dalsi_vlastnost"], "kopie")

        again, again_errors = proverky_knowledge_service.copy_question(
            source_area.id,
            source_section["id"],
            question["id"],
            target_area.id,
            target_section["id"],
        )
        self.assertTrue(again, again_errors)
        self.assertNotEqual(again, new_id)
        self.assertNotEqual(again, question["id"])

    def test_duplicate_identifier_blocks_move(self) -> None:
        source_area, source_section, question, target_area, target_section = self._movable_pair()
        colliding = dict(question)
        colliding["nazev"] = "Kolizní otázka"
        target_payload = self._section(target_area.id, target_section["id"])
        target_payload["kontrolni_body"] = list(target_payload.get("kontrolni_body") or [])
        target_payload["kontrolni_body"].append(colliding)
        saved, save_errors = proverky_knowledge_service.save_section(
            target_area.id,
            target_section["id"],
            target_payload,
        )
        self.assertTrue(saved, save_errors)
        source_before = self._stored_question(
            source_area.id,
            source_section["id"],
            question["id"],
        )

        moved, errors = proverky_knowledge_service.move_question(
            source_area.id,
            source_section["id"],
            question["id"],
            target_area.id,
            target_section["id"],
        )
        self.assertFalse(moved)
        self.assertTrue(errors)
        source_after = self._stored_question(
            source_area.id,
            source_section["id"],
            question["id"],
        )
        self.assertEqual(source_after["nazev"], source_before["nazev"])

    def test_prepared_snapshot_stays_unchanged(self) -> None:
        inspection = bozp_inspection_service.create_inspection(
            title="Připravená před přesunem",
            started_at=date(2026, 5, 1),
            finished_at=date(2026, 5, 2),
        )
        self.assertTrue(inspection_scope_service.prepare(inspection.id))
        before = inspection_methodology_snapshot_service.payload_for_inspection(inspection.id)
        before_hash = inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).content_hash
        (
            source_area,
            source_section,
            question,
            target_area,
            target_section,
        ) = self._movable_pair()
        moved, errors = proverky_knowledge_service.move_question(
            source_area.id,
            source_section["id"],
            question["id"],
            target_area.id,
            target_section["id"],
        )
        self.assertTrue(moved, errors)
        after = inspection_methodology_snapshot_service.payload_for_inspection(inspection.id)
        after_hash = inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).content_hash
        self.assertEqual(after, before)
        self.assertEqual(after_hash, before_hash)

    def test_editor_moves_selected_question(self) -> None:
        source_area, source_section, question, target_area, target_section = self._movable_pair()
        dialog = ProverkyKnowledgeEditorDialog(
            area_id=source_area.id,
            section_id=source_section["id"],
        )
        buttons = [button.text() for button in dialog.findChildren(QPushButton)]
        self.assertIn("Přesunout", buttons)
        self.assertIn("Kopírovat", buttons)
        questions = dialog._section_editor._lists_by_field["kontrolni_body"]
        row = next(
            index
            for index in range(questions.count())
            if questions.item(index).data(Qt.ItemDataRole.UserRole)["id"] == question["id"]
        )
        questions.setCurrentRow(row)
        with patch(
            "moduly.proverky.ui.proverky_knowledge_editor_dialog._ask_question_target",
            return_value=(target_area.id, target_section["id"]),
        ):
            next(
                button
                for button in dialog.findChildren(QPushButton)
                if button.text() == "Přesunout"
            ).click()
        stored = self._stored_question(target_area.id, target_section["id"], question["id"])
        self.assertEqual(stored["id"], question["id"])
        self.assertEqual(dialog._current_section_id, target_section["id"])

    def _movable_pair(self, *, other_area: bool = False):
        areas = proverky_knowledge_service.get_areas(include_inactive=True)
        for area in areas:
            knowledge = proverky_knowledge_service.load_area_knowledge(area)
            for section in knowledge.get("sekce") or []:
                if not isinstance(section, dict):
                    continue
                for item in section.get("kontrolni_body") or []:
                    if not isinstance(item, dict) or not item.get("id") or not item.get("nazev"):
                        continue
                    target = self._target_without_question(
                        areas,
                        area.id,
                        section["id"],
                        item["id"],
                        other_area=other_area,
                    )
                    if target is None:
                        continue
                    target_area, target_section = target
                    return area, section, dict(item), target_area, target_section
        self.fail("Katalog neobsahuje otázku, kterou lze přesunout.")

    def _target_without_question(
        self,
        areas,
        area_id: str,
        section_id: str,
        question_id: str,
        *,
        other_area: bool,
    ):
        for area in areas:
            if other_area and area.id == area_id:
                continue
            knowledge = proverky_knowledge_service.load_area_knowledge(area)
            for section in knowledge.get("sekce") or []:
                if not isinstance(section, dict) or not section.get("id"):
                    continue
                if area.id == area_id and section["id"] == section_id:
                    continue
                ids = {
                    item.get("id")
                    for item in section.get("kontrolni_body") or []
                    if isinstance(item, dict)
                }
                if question_id in ids:
                    continue
                return area, section
        return None

    def _section(self, area_id: str, section_id: str) -> dict:
        section = proverky_knowledge_service.get_section(area_id, section_id)
        self.assertIsNotNone(section)
        return section

    def _stored_question(self, area_id: str, section_id: str, question_id: str) -> dict:
        found = self._find_question(area_id, section_id, question_id)
        self.assertIsNotNone(found)
        return found

    def _find_question(self, area_id: str, section_id: str, question_id: str) -> dict | None:
        section = self._section(area_id, section_id)
        for item in section.get("kontrolni_body") or []:
            if isinstance(item, dict) and item.get("id") == question_id:
                return item
        return None

    def _write_question(self, area_id: str, section_id: str, question: dict) -> None:
        area = proverky_knowledge_service.get_area_by_id(area_id)
        knowledge = proverky_knowledge_service.load_area_knowledge(area)
        found = proverky_knowledge_service._find_section_in_sections(
            knowledge.get("sekce") or [],
            section_id,
        )
        self.assertIsNotNone(found)
        parent, index = found
        questions = parent[index].setdefault("kontrolni_body", [])
        for position, item in enumerate(questions):
            if isinstance(item, dict) and item.get("id") == question["id"]:
                questions[position] = question
                break
        self.assertTrue(proverky_knowledge_service._save_knowledge(area, knowledge))
