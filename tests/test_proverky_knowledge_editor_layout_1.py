"""Horní lišta editoru znalostí a posuvná šířka stromu."""

from __future__ import annotations

import importlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

_TMP = Path(tempfile.mkdtemp())


def _bootstrap() -> None:
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()


with patch.object(Path, "home", return_value=_TMP):
    _bootstrap()

from moduly.proverky.ui.proverky_knowledge_editor_dialog import ProverkyKnowledgeEditorDialog


class ProverkyKnowledgeEditorLayoutTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_toolbar_stays_above_splitter_at_small_and_large_window(self) -> None:
        dialog = ProverkyKnowledgeEditorDialog()
        dialog.show()
        try:
            self._assert_layout(dialog, 640, 420)
            self._assert_layout(dialog, 1600, 900)
            dialog._catalog_splitter.setSizes([520, 1000])
            self._app.processEvents()
            wide = dialog.knowledge_tree.width()
            dialog._catalog_splitter.setSizes([280, 1240])
            self._app.processEvents()
            narrow = dialog.knowledge_tree.width()
            self.assertGreater(wide, 450)
            self.assertLess(narrow, 360)
            self.assertGreater(wide, narrow)
        finally:
            dialog.close()

    def _assert_layout(self, dialog: ProverkyKnowledgeEditorDialog, width: int, height: int) -> None:
        dialog.resize(width, height)
        self._app.processEvents()
        buttons = (
            dialog._new_area_btn,
            dialog._new_section_btn,
            dialog._move_up_btn,
            dialog._move_down_btn,
            dialog._import_btn,
        )
        geometries = [button.geometry() for button in buttons]
        self.assertEqual(len({item.top() for item in geometries}), 1)
        for current, following in zip(geometries, geometries[1:]):
            self.assertLess(current.right(), following.left())
        tree_top = dialog.knowledge_tree.mapTo(dialog, dialog.knowledge_tree.rect().topLeft()).y()
        editor_top = dialog.center_panel.mapTo(dialog, dialog.center_panel.rect().topLeft()).y()
        footer_top = dialog._apply_btn.mapTo(dialog, dialog._apply_btn.rect().topLeft()).y()
        splitter_bottom = dialog._catalog_splitter.geometry().bottom()
        self.assertLess(geometries[-1].bottom(), tree_top)
        self.assertLess(geometries[0].bottom(), editor_top)
        self.assertGreater(footer_top, splitter_bottom)
        self.assertLess(dialog.knowledge_tree.mapTo(dialog, dialog.knowledge_tree.rect().topLeft()).x(), dialog.center_panel.x())
        for button, geometry in zip(buttons, geometries):
            self.assertFalse(button.isHidden())
            self.assertGreaterEqual(geometry.left(), 0)
            self.assertLess(geometry.right(), dialog.width())
            self.assertGreater(geometry.width(), 20)
