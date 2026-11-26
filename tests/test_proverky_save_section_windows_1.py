"""Uložení rozepsané prověrky nesmí otevřít odpojená okna karty sekce."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
import uuid
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QTextEdit, QWidget

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="proverky-save-section-windows-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database
    from core.database.session import get_session

    initialize_database()

    from moduly.nastaveni.sluzby.person_service import person_service
    from moduly.nastaveni.sluzby.settings_service import settings_service
    from moduly.proverky.constants import (
        COMMISSION_RECORD_LEADER,
        COMMISSION_RECORD_UNION,
        COMMISSION_RECORD_WORKPLACE,
        TAB_KONTROLOVANE_OBLASTI,
    )
    from moduly.proverky.modely.bozp_inspection import BozpInspection
    from moduly.proverky.sluzby.bozp_inspection_commission_service import (
        bozp_inspection_commission_service,
    )
    from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
    from moduly.proverky.sluzby.proverky_knowledge_service import proverky_knowledge_service
    from moduly.proverky.ui import bozp_inspection_dialog as inspection_dialog_module
    from moduly.proverky.ui.bozp_inspection_dialog import BozpInspectionDialog

_EXPLICIT_SHOW_HIDE = Qt.WidgetAttribute.WA_WState_ExplicitShowHide


def _read_silne(inspection_id: int) -> str:
    with get_session() as session:
        row = session.get(BozpInspection, inspection_id)
        assert row is not None
        value = row.silne_stranky or ""
        session.expunge(row)
        return value


def _section_pairs() -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for area in proverky_knowledge_service.get_areas():
        sections = proverky_knowledge_service.list_sections(
            area.id,
            include_inactive=False,
        )
        if not sections:
            continue
        pairs.append((area.id, str(sections[0].get("id") or "")))
        if len(pairs) == 2:
            break
    return pairs


class ProverkySaveSectionWindowsTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        for inspection in list(bozp_inspection_service.get_all()):
            bozp_inspection_service.delete_inspection(inspection.id)
        suffix = uuid.uuid4().hex[:6]
        self.leader_id = settings_service.save_worker(
            first_name="Jan", last_name=f"L-{suffix}"
        ).id
        self.workplace_rep_id = settings_service.save_worker(
            first_name="Eva", last_name=f"W-{suffix}"
        ).id
        self.union_id = person_service.create_person(
            first_name="Lucie", last_name=f"U-{suffix}"
        ).id
        self.sections = _section_pairs()
        self.assertEqual(len(self.sections), 2)

    def _create_inspection(self) -> BozpInspection:
        inspection = bozp_inspection_service.create_inspection(
            inspection_date=date(2026, 4, 15),
            title="Okna sekce",
            silne_stranky="Před",
        )
        bozp_inspection_commission_service.save_members(
            inspection.id,
            [
                {
                    "record_type": COMMISSION_RECORD_LEADER,
                    "thp_worker_id": self.leader_id,
                    "display_name": "L",
                    "display_order": 10,
                    "active": True,
                },
                {
                    "record_type": COMMISSION_RECORD_WORKPLACE,
                    "thp_worker_id": self.workplace_rep_id,
                    "display_name": "W",
                    "display_order": 15,
                    "active": True,
                },
                {
                    "record_type": COMMISSION_RECORD_UNION,
                    "person_id": self.union_id,
                    "display_name": "U",
                    "display_order": 20,
                    "active": True,
                },
            ],
        )
        reloaded = bozp_inspection_service.get_by_id(inspection.id)
        assert reloaded is not None
        from moduly.proverky.sluzby.inspection_scope_service import inspection_scope_service

        inspection_scope_service.prepare(reloaded.id)
        return reloaded

    def _open_dialog(self, inspection: BozpInspection) -> BozpInspectionDialog:
        dialog = BozpInspectionDialog(inspection=inspection)
        dialog.commission_widget.leader_selector.set_person_id(self.leader_id)
        dialog.commission_widget.workplace_selector.set_person_id(self.workplace_rep_id)
        dialog.commission_widget.union_selector.set_person_id(self.union_id)
        dialog._capture_baseline()
        dialog.show()
        self._app.processEvents()
        return dialog

    def _show_areas(self, dialog: BozpInspectionDialog) -> None:
        for index in range(dialog.tabs.count()):
            if dialog.tabs.tabText(index) == TAB_KONTROLOVANE_OBLASTI:
                dialog.tabs.setCurrentIndex(index)
                return
        self.fail("Záložka kontrolovaných oblastí chybí.")

    def _select_section(
        self,
        dialog: BozpInspectionDialog,
        area_id: str,
        section_id: str,
    ) -> None:
        self._show_areas(dialog)
        selected = dialog.areas_widget.knowledge_tree.select_node(area_id, section_id)
        self.assertTrue(selected)
        self._app.processEvents()
        self._assert_detached_cards_are_hidden_and_released()

    def _summary_edit(self, dialog: BozpInspectionDialog) -> QTextEdit:
        edits = dialog.areas_widget.findChildren(QTextEdit, "SectionSummaryText")
        self.assertEqual(len(edits), 1)
        return edits[0]

    def _visible_section_cards(self, dialog: BozpInspectionDialog) -> list[QWidget]:
        return [
            widget
            for widget in dialog.areas_widget.findChildren(QWidget)
            if widget.objectName() == "InspectionSectionColumns" and widget.isVisible()
        ]

    def _detached_section_cards(self) -> list[QWidget]:
        return [
            widget
            for widget in self._app.topLevelWidgets()
            if widget.objectName() == "InspectionSectionColumns"
        ]

    def _assert_detached_cards_are_hidden_and_released(self) -> None:
        for card in self._detached_section_cards():
            self.assertTrue(card.testAttribute(_EXPLICIT_SHOW_HIDE))
            self.assertFalse(card.isVisible())
        QCoreApplication.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
        self.assertEqual(self._detached_section_cards(), [])

    def _assert_no_standalone_section_windows(self) -> None:
        detached = self._detached_section_cards()
        self.assertGreaterEqual(len(detached), 1)
        for card in detached:
            self.assertTrue(card.testAttribute(_EXPLICIT_SHOW_HIDE))
            self.assertFalse(card.isVisible())
            self.assertTrue(card.isWindow())

    def _save(self, dialog: BozpInspectionDialog) -> None:
        real_exec = inspection_dialog_module._exec_message_box

        def _exec(box: QMessageBox) -> int:
            self.assertEqual(box.windowTitle(), "Prověrky BOZP")
            self.assertEqual(box.text(), "Změny byly úspěšně uloženy.")
            self._assert_no_standalone_section_windows()

            def _accept_while_open() -> None:
                visible = [
                    widget
                    for widget in self._app.topLevelWidgets()
                    if widget.isVisible()
                    and widget.objectName() == "InspectionSectionColumns"
                ]
                self.assertEqual(visible, [])
                box.accept()

            QTimer.singleShot(0, _accept_while_open)
            return real_exec(box)

        with patch.object(inspection_dialog_module, "_exec_message_box", _exec):
            dialog._save_btn.click()
        self._app.processEvents()
        self._assert_detached_cards_are_hidden_and_released()
        self.assertEqual(len(self._visible_section_cards(dialog)), 1)
        self.assertFalse(dialog._closing)
        self.assertEqual(
            _read_silne(dialog.inspection.id),
            dialog.conclusion_widget.silne_stranky_edit.toPlainText(),
        )

    def test_repeated_save_keeps_section_editor_inside_dialog(self) -> None:
        inspection = self._create_inspection()
        dialog = self._open_dialog(inspection)
        first_area, first_section = self.sections[0]
        second_area, second_section = self.sections[1]

        self._select_section(dialog, first_area, first_section)
        self._summary_edit(dialog).setPlainText("Souhrn první oblasti")
        dialog.conclusion_widget.silne_stranky_edit.setPlainText("Uloženo poprvé")
        self._save(dialog)

        self._select_section(dialog, second_area, second_section)
        self._summary_edit(dialog).setPlainText("Souhrn druhé oblasti")
        self._select_section(dialog, first_area, first_section)
        self.assertEqual(self._summary_edit(dialog).toPlainText(), "Souhrn první oblasti")
        self.assertEqual(len(self._visible_section_cards(dialog)), 1)

        dialog.conclusion_widget.silne_stranky_edit.setPlainText("Uloženo podruhé")
        self._save(dialog)
        self._select_section(dialog, second_area, second_section)
        self.assertEqual(self._summary_edit(dialog).toPlainText(), "Souhrn druhé oblasti")

        dialog._closing = True
        dialog.close()
        self._app.processEvents()

        reopened = self._open_dialog(bozp_inspection_service.get_by_id(inspection.id))
        self.assertEqual(
            reopened.conclusion_widget.silne_stranky_edit.toPlainText(),
            "Uloženo podruhé",
        )
        self._select_section(reopened, first_area, first_section)
        self.assertEqual(self._summary_edit(reopened).toPlainText(), "Souhrn první oblasti")
        self.assertEqual(len(self._visible_section_cards(reopened)), 1)
        self._select_section(reopened, second_area, second_section)
        self.assertEqual(self._summary_edit(reopened).toPlainText(), "Souhrn druhé oblasti")
        self.assertEqual(len(self._visible_section_cards(reopened)), 1)

        reopened._closing = True
        reopened.close()


if __name__ == "__main__":
    unittest.main()
