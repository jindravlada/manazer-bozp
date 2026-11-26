"""Správa oblastí a podoblastí v katalogu prověrek nemění hotové snímky."""

from __future__ import annotations

import importlib
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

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


class ProverkyCatalogStructureTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_area_and_section_keep_identity_questions_and_can_be_toggled(self) -> None:
        source = proverky_knowledge_service.get_areas(include_inactive=True)[0]
        source_knowledge = proverky_knowledge_service.load_area_knowledge(source)
        section = proverky_knowledge_service.get_active_sections(source_knowledge)[0]
        question = next(
            item
            for item in section.get("kontrolni_body") or []
            if isinstance(item, dict) and item.get("id")
        )
        question_id = question["id"]
        question_name = question["nazev"]

        created_id, errors = proverky_knowledge_service.create_area(
            "Zkušební oblast",
            "Doplňkový popis",
        )
        self.assertEqual(errors, [])
        self.assertTrue(created_id)
        duplicate_id, duplicate_errors = proverky_knowledge_service.create_area(
            "  zkušební oblast  ",
        )
        self.assertIsNone(duplicate_id)
        self.assertTrue(duplicate_errors)
        empty_id, empty_errors = proverky_knowledge_service.create_area("  ")
        self.assertIsNone(empty_id)
        self.assertTrue(empty_errors)

        active_ids = [
            area.id for area in proverky_knowledge_service.get_areas(include_inactive=False)
        ]
        self.assertIn(created_id, active_ids)
        saved, update_errors = proverky_knowledge_service.update_area(
            created_id,
            nazev="Zkušební oblast přejmenovaná",
            popis="Nový popis",
            aktivni=False,
        )
        self.assertTrue(saved, update_errors)
        renamed = proverky_knowledge_service.get_area_by_id(created_id)
        self.assertEqual(renamed.id, created_id)
        self.assertEqual(renamed.nazev, "Zkušební oblast přejmenovaná")
        self.assertEqual(renamed.popis, "Nový popis")
        self.assertFalse(renamed.aktivni)
        self.assertNotIn(
            created_id,
            [area.id for area in proverky_knowledge_service.get_areas(include_inactive=False)],
        )
        inactive_labels = [
            node.label
            for node in proverky_knowledge_service.get_knowledge_tree(include_inactive=True)
            if node.area_id == created_id
        ]
        self.assertEqual(inactive_labels, ["[neaktivní] Zkušební oblast přejmenovaná"])
        saved, update_errors = proverky_knowledge_service.update_area(
            created_id,
            nazev=renamed.nazev,
            popis=renamed.popis,
            aktivni=True,
        )
        self.assertTrue(saved, update_errors)
        self.assertTrue(proverky_knowledge_service.get_area_by_id(created_id).aktivni)

        before_ids = [area.id for area in proverky_knowledge_service.get_areas(include_inactive=True)]
        moved, move_errors = proverky_knowledge_service.move_area(before_ids[-1], -1)
        self.assertTrue(moved, move_errors)
        after_ids = [area.id for area in proverky_knowledge_service.get_areas(include_inactive=True)]
        self.assertEqual(after_ids[-1], before_ids[-2])
        self.assertEqual(after_ids[-2], before_ids[-1])

        section_id, section_errors = proverky_knowledge_service.create_section(
            source.id,
            "Nová podoblast",
            "Popis podoblasti",
        )
        self.assertEqual(section_errors, [])
        again, again_errors = proverky_knowledge_service.create_section(source.id, "nová podoblast")
        self.assertIsNone(again)
        self.assertTrue(again_errors)
        original = proverky_knowledge_service.get_section(source.id, section["id"])
        kept = next(item for item in original["kontrolni_body"] if item["id"] == question_id)
        self.assertEqual(kept["nazev"], question_name)

        renamed_ok, rename_errors = proverky_knowledge_service.save_section(
            source.id,
            section["id"],
            {**original, "nazev": "Přejmenovaná podoblast", "popis": "Upravený popis"},
        )
        self.assertTrue(renamed_ok, rename_errors)
        stored = proverky_knowledge_service.get_section(source.id, section["id"])
        self.assertEqual(stored["id"], section["id"])
        self.assertEqual(stored["nazev"], "Přejmenovaná podoblast")
        self.assertEqual(
            next(item for item in stored["kontrolni_body"] if item["id"] == question_id)["nazev"],
            question_name,
        )
        blank_ok, blank_errors = proverky_knowledge_service.save_section(
            source.id,
            section["id"],
            {**stored, "nazev": "   "},
        )
        self.assertFalse(blank_ok)
        self.assertTrue(blank_errors)

        deactivated, deactivate_errors = proverky_knowledge_service.save_section(
            source.id,
            section_id,
            {"nazev": "Nová podoblast", "popis": "Popis podoblasti", "aktivni": False},
        )
        self.assertTrue(deactivated, deactivate_errors)
        active_tree = proverky_knowledge_service.get_knowledge_tree(include_inactive=False)
        active_section_ids = [
            node.node_id
            for area_node in active_tree
            if area_node.area_id == source.id
            for node in area_node.children
        ]
        self.assertNotIn(section_id, active_section_ids)
        inactive_tree = proverky_knowledge_service.get_knowledge_tree(include_inactive=True)
        inactive_section = next(
            node
            for area_node in inactive_tree
            if area_node.area_id == source.id
            for node in area_node.children
            if node.node_id == section_id
        )
        self.assertTrue(inactive_section.label.startswith("[neaktivní] "))
        restored, restore_errors = proverky_knowledge_service.save_section(
            source.id,
            section_id,
            {"nazev": "Nová podoblast", "popis": "Popis podoblasti", "aktivni": True},
        )
        self.assertTrue(restored, restore_errors)

        sibling_ids = self._top_level_section_ids(source.id)
        moved_section, section_move_errors = proverky_knowledge_service.move_section(
            source.id,
            sibling_ids[-1],
            -1,
        )
        self.assertTrue(moved_section, section_move_errors)
        reordered = self._top_level_section_ids(source.id)
        self.assertEqual(reordered[-1], sibling_ids[-2])
        self.assertEqual(reordered[-2], sibling_ids[-1])

    def test_catalog_edits_do_not_change_prepared_snapshot(self) -> None:
        inspection = bozp_inspection_service.create_inspection(
            title="Již připravená",
            started_at=date(2026, 4, 1),
            finished_at=date(2026, 4, 2),
        )
        self.assertTrue(inspection_scope_service.prepare(inspection.id))
        before = inspection_methodology_snapshot_service.payload_for_inspection(inspection.id)
        before_hash = inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).content_hash
        planned = bozp_inspection_service.create_inspection(title="Ještě nepřipravená")

        created_id, errors = proverky_knowledge_service.create_area("Oblast po snímku", "")
        self.assertEqual(errors, [])
        source = proverky_knowledge_service.get_areas(include_inactive=True)[0]
        proverky_knowledge_service.update_area(
            source.id,
            nazev=f"{source.nazev} upraveno",
            popis="Úprava po snímku",
            aktivni=False,
        )

        after = inspection_methodology_snapshot_service.payload_for_inspection(inspection.id)
        after_hash = inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).content_hash
        self.assertEqual(after, before)
        self.assertEqual(after_hash, before_hash)
        snapshot_area_ids = [area.get("id") for area in after["areas"]]
        self.assertNotIn(created_id, snapshot_area_ids)

        live_ids = [area.id for area in proverky_knowledge_service.get_areas()]
        self.assertIn(created_id, live_ids)
        self.assertNotIn(source.id, live_ids)
        self.assertIsNone(inspection_methodology_snapshot_service.knowledge_tree(planned.id))
        self.assertIn(
            created_id,
            [node.area_id for node in proverky_knowledge_service.get_knowledge_tree()],
        )

    def _top_level_section_ids(self, area_id: str) -> list[str]:
        area = proverky_knowledge_service.get_area_by_id(area_id)
        knowledge = proverky_knowledge_service.load_area_knowledge(area)
        sections = [
            item for item in knowledge.get("sekce") or [] if isinstance(item, dict)
        ]
        sections.sort(
            key=lambda item: (
                int(item.get("poradi") or 0),
                str(item.get("nazev") or "").casefold(),
            )
        )
        return [str(item.get("id") or "") for item in sections]

    def test_editor_edits_area_and_keeps_question_editor(self) -> None:
        area = next(
            item
            for item in proverky_knowledge_service.get_areas(include_inactive=True)
            if proverky_knowledge_service.get_active_sections(
                proverky_knowledge_service.load_area_knowledge(item)
            )
        )
        knowledge = proverky_knowledge_service.load_area_knowledge(area)
        section = proverky_knowledge_service.get_active_sections(knowledge)[0]
        dialog = ProverkyKnowledgeEditorDialog(area_id=area.id, section_id=section["id"])
        self.assertIsNotNone(dialog._section_editor)
        self.assertIn("kontrolni_body", dialog._section_editor._lists_by_field)
        self.assertFalse(dialog._new_area_btn.isHidden())
        self.assertFalse(dialog._new_section_btn.isHidden())

        area_dialog = ProverkyKnowledgeEditorDialog(area_id=area.id)
        self.assertFalse(area_dialog._area_panel.isHidden())
        self.assertEqual(area_dialog._area_panel.area_id, area.id)
        area_dialog._area_panel._nazev_edit.setText(f"{area.nazev} z editoru")
        area_dialog._area_panel._popis_edit.setPlainText("Popis z editoru")
        area_dialog._apply_btn.click()
        stored = proverky_knowledge_service.get_area_by_id(area.id)
        self.assertEqual(stored.id, area.id)
        self.assertEqual(stored.nazev, f"{area.nazev} z editoru")
        self.assertEqual(stored.popis, "Popis z editoru")
