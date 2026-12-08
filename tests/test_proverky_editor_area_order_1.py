"""Editor znalostí řadí aktivní oblasti nad neaktivní, aniž mění uložené pořadí."""

from __future__ import annotations

import importlib
import tempfile
import unittest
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

from moduly.proverky.sluzby.proverky_knowledge_service import proverky_knowledge_service
from moduly.proverky.ui.bozp_knowledge_tree_widget import BozpKnowledgeTreeWidget
from moduly.proverky.ui.proverky_knowledge_editor_dialog import ProverkyKnowledgeEditorDialog


class ProverkyEditorAreaOrderTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_editor_tree_groups_active_areas_without_changing_stored_order(self) -> None:
        areas = proverky_knowledge_service.get_areas(include_inactive=True)
        self.assertGreaterEqual(len(areas), 3)
        stored_order = [(area.id, area.poradi, area.aktivni) for area in areas]
        target = areas[0]
        knowledge = proverky_knowledge_service.load_area_knowledge(target)
        section = next(
            item for item in knowledge.get("sekce") or [] if isinstance(item, dict) and item.get("id")
        )
        saved, errors = proverky_knowledge_service.update_area(
            target.id,
            nazev=target.nazev,
            popis=target.popis,
            aktivni=False,
        )
        self.assertTrue(saved, errors)
        after_store = [
            (area.id, area.poradi, area.aktivni)
            for area in proverky_knowledge_service.get_areas(include_inactive=True)
        ]
        self.assertEqual(
            [(area_id, poradi) for area_id, poradi, _active in after_store],
            [(area_id, poradi) for area_id, poradi, _active in stored_order],
        )
        catalog_ids = [
            node.area_id
            for node in proverky_knowledge_service.get_knowledge_tree(include_inactive=True)
        ]
        self.assertEqual(
            catalog_ids,
            [area_id for area_id, _poradi, _active in stored_order],
        )

        dialog = ProverkyKnowledgeEditorDialog(area_id=target.id, section_id=section["id"])
        visible_ids = self._top_level_ids(dialog.knowledge_tree)
        self.assertEqual(visible_ids, self._expected_editor_order())
        self.assertLess(
            visible_ids.index(next(area.id for area in areas[1:] if area.aktivni)),
            visible_ids.index(target.id),
        )
        self.assertIsNotNone(dialog._section_editor)
        self.assertEqual(dialog._section_editor.section_id, section["id"])
        self.assertGreater(self._item_for(dialog, target.id).childCount(), 0)

        passed_roots = proverky_knowledge_service.get_knowledge_tree(include_inactive=True)
        plain_tree = BozpKnowledgeTreeWidget()
        plain_tree.reload_tree(roots=passed_roots)
        self.assertEqual(
            [
                plain_tree.node_for_item(plain_tree.topLevelItem(index)).area_id
                for index in range(plain_tree.topLevelItemCount())
            ],
            catalog_ids,
        )

        self.assertTrue(dialog.knowledge_tree.select_node(target.id))
        dialog._area_panel._aktivni_check.setChecked(True)
        dialog._apply_btn.click()
        restored_ids = self._top_level_ids(dialog.knowledge_tree)
        self.assertEqual(restored_ids, self._expected_editor_order())
        self.assertEqual(restored_ids[0], target.id)
        self.assertTrue(proverky_knowledge_service.get_area_by_id(target.id).aktivni)
        self.assertEqual(
            proverky_knowledge_service.get_area_by_id(target.id).poradi,
            target.poradi,
        )
        self.assertFalse(dialog._area_panel.isHidden())
        self.assertEqual(dialog._area_panel.area_id, target.id)

    def _expected_editor_order(self) -> list[str]:
        areas = proverky_knowledge_service.get_areas(include_inactive=True)
        active = [area.id for area in areas if area.aktivni]
        inactive = [area.id for area in areas if not area.aktivni]
        return active + inactive

    def _top_level_ids(self, tree: BozpKnowledgeTreeWidget) -> list[str]:
        return [
            tree.node_for_item(tree.topLevelItem(index)).area_id
            for index in range(tree.topLevelItemCount())
        ]

    def _item_for(self, dialog: ProverkyKnowledgeEditorDialog, area_id: str):
        tree = dialog.knowledge_tree
        for index in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(index)
            if tree.node_for_item(item).area_id == area_id:
                return item
        self.fail(area_id)
