"""Výběr oblastí a podoblastí se uzamkne do snímku a nemění ostatní prověrky."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="proverky-scope-selection-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
    from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
        inspection_methodology_snapshot_service,
    )
    from moduly.proverky.sluzby.inspection_scope_service import (
        InspectionScope,
        InspectionScopeEditor,
        filter_catalog_areas,
    )
    from moduly.proverky.sluzby.inspection_verification_service import (
        inspection_verification_service,
    )
    from moduly.proverky.sluzby.proverky_knowledge_service import (
        KNOWLEDGE_NODE_AREA,
        KNOWLEDGE_NODE_SECTION,
        proverky_knowledge_service,
    )
from moduly.proverky.constants import (
    INSPECTION_NOT_PREPARED_TAB_MESSAGE,
    INSPECTION_PLAN_HINT,
    INSPECTION_PLAN_LOCKED_HINT,
    TAB_PLAN_PROVERKY,
)
from moduly.proverky.ui.bozp_inspection_dialog import BozpInspectionDialog


def _question_ids(areas: list[dict]) -> list[str]:
    found: list[str] = []

    def walk(sections: list) -> None:
        for section in sections:
            if not isinstance(section, dict):
                continue
            for item in section.get("kontrolni_body") or []:
                if isinstance(item, dict):
                    found.append(str(item.get("id") or ""))
            walk(section.get("sekce") or [])

    for area in areas:
        walk(area.get("sekce") or [])
    return found


class ProverkyScopeSelectionTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        for inspection in bozp_inspection_service.get_all():
            bozp_inspection_service.delete_inspection(inspection.id)

    def test_filter_keeps_question_fields_and_drops_inactive(self) -> None:
        areas = [
            {
                "id": "bozp",
                "nazev": "BOZP",
                "popis": "Popis oblasti",
                "poradi": 1,
                "aktivni": True,
                "sekce": [
                    {
                        "id": "vybrana",
                        "nazev": "Vybraná",
                        "popis": "Popis podoblasti",
                        "poradi": 1,
                        "aktivni": True,
                        "kontrolni_body": [
                            {
                                "id": "aktivni",
                                "nazev": "Aktivní otázka",
                                "popis": "Původní popis",
                                "zavaznost": "kriticka",
                                "verification_type": "teren",
                                "poradi": 2,
                                "aktivni": True,
                            },
                            {
                                "id": "skryta",
                                "nazev": "Neaktivní otázka",
                                "aktivni": False,
                            },
                        ],
                    },
                    {
                        "id": "mimo",
                        "nazev": "Mimo výběr",
                        "aktivni": True,
                        "kontrolni_body": [
                            {"id": "jina", "nazev": "Jiná otázka", "aktivni": True}
                        ],
                    },
                ],
            }
        ]
        scope = InspectionScope(customized=True, section_keys={("bozp", "vybrana")})
        selected = filter_catalog_areas(areas, scope)
        self.assertEqual(_question_ids(areas), ["aktivni", "skryta", "jina"])
        self.assertEqual(_question_ids(selected), ["aktivni"])
        question = selected[0]["sekce"][0]["kontrolni_body"][0]
        self.assertEqual(question["nazev"], "Aktivní otázka")
        self.assertEqual(question["popis"], "Původní popis")
        self.assertEqual(question["zavaznost"], "kriticka")
        self.assertEqual(question["verification_type"], "teren")
        self.assertEqual(question["poradi"], 2)
        self.assertEqual(selected[0]["popis"], "Popis oblasti")
        self.assertEqual(selected[0]["sekce"][0]["popis"], "Popis podoblasti")

    def test_checkbox_scope_locks_without_touching_other_inspections(self) -> None:
        finished = bozp_inspection_service.create_inspection(
            title="Hotovo",
            started_at=date(2026, 2, 1),
            finished_at=date(2026, 2, 2),
        )
        inspection_methodology_snapshot_service.backfill_existing()
        finished_before = inspection_methodology_snapshot_service.repository.get_for_inspection(
            finished.id
        ).payload_json
        planned = bozp_inspection_service.create_inspection(title="Plán")
        other = bozp_inspection_service.create_inspection(title="Jiná")
        area_node = proverky_knowledge_service.get_knowledge_tree()[0]
        section_node = area_node.children[0]
        question = next(
            item
            for item in section_node.section["kontrolni_body"]
            if item.get("aktivni", True)
        )
        catalog_path = proverky_knowledge_service.resolve_knowledge_path(
            proverky_knowledge_service.get_area_by_id(area_node.area_id).soubor_znalosti
        )
        catalog_before = catalog_path.read_bytes()

        dialog = BozpInspectionDialog(inspection=planned)
        self.assertEqual(dialog.tabs.tabText(0), "Spis")
        self.assertEqual(dialog.tabs.tabText(1), TAB_PLAN_PROVERKY)
        self.assertEqual(dialog.tabs.tabText(2), "Komise")
        self.assertFalse(dialog.spis_widget.prepare_button.isHidden())
        self.assertEqual(dialog.plan_widget.hint_label.text(), INSPECTION_PLAN_HINT)
        self.assertGreater(dialog.plan_widget.counts.questions, 0)
        self.assertIn("otázky se nevybírají", dialog.plan_widget.hint_label.text().casefold())
        area_item = dialog.plan_widget.knowledge_tree.topLevelItem(0)
        self.assertTrue(area_item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
        self.assertEqual(area_item.checkState(0), Qt.CheckState.Checked)
        self.assertFalse(dialog.areas_widget.knowledge_tree._scope_mode)
        self.assertEqual(dialog.areas_widget.knowledge_tree.topLevelItemCount(), 0)
        self.assertEqual(
            dialog.areas_widget.area_description_label.text(),
            INSPECTION_NOT_PREPARED_TAB_MESSAGE,
        )
        self.assertFalse(dialog.terrain_widget.checklist_btn.isEnabled())
        types = set()

        def walk(item) -> None:
            node = dialog.plan_widget.knowledge_tree.node_for_item(item)
            types.add(node.node_type)
            for index in range(item.childCount()):
                walk(item.child(index))

        for index in range(dialog.plan_widget.knowledge_tree.topLevelItemCount()):
            walk(dialog.plan_widget.knowledge_tree.topLevelItem(index))
        self.assertEqual(types, {KNOWLEDGE_NODE_AREA, KNOWLEDGE_NODE_SECTION})

        full_questions = dialog.plan_widget.counts.questions
        area_item.setCheckState(0, Qt.CheckState.Unchecked)
        self.assertLess(dialog.plan_widget.counts.questions, full_questions)
        self.assertEqual(dialog.areas_widget.knowledge_tree.topLevelItemCount(), 0)
        self.assertFalse(inspection_methodology_snapshot_service.has_snapshot(planned.id))
        self.assertIn(
            question["id"],
            {
                point.control_point_id
                for point in inspection_verification_service.list_control_points(other.id)
                if point.area_id == area_node.area_id
            },
        )

        reopened = BozpInspectionDialog(
            inspection=bozp_inspection_service.get_by_id(planned.id)
        )
        self.assertEqual(
            reopened.plan_widget.knowledge_tree.topLevelItem(0).checkState(0),
            Qt.CheckState.Unchecked,
        )
        section_item = reopened.plan_widget.knowledge_tree.topLevelItem(0).child(0)
        section_item.setCheckState(0, Qt.CheckState.Checked)
        self.assertEqual(
            reopened.plan_widget.knowledge_tree.topLevelItem(0).checkState(0),
            Qt.CheckState.PartiallyChecked,
        )
        self.assertGreater(reopened.plan_widget.counts.questions, 0)
        self.assertFalse(inspection_methodology_snapshot_service.has_snapshot(planned.id))

        with patch.object(BozpInspectionDialog, "_confirm_prepare", return_value=False):
            reopened.spis_widget.prepare_button.click()
        self.assertFalse(inspection_methodology_snapshot_service.has_snapshot(planned.id))
        self.assertTrue(reopened.plan_widget.knowledge_tree._scope_mode)

        self.assertEqual(catalog_path.read_bytes(), catalog_before)
        with patch.object(BozpInspectionDialog, "_confirm_prepare", return_value=True):
            reopened.spis_widget.prepare_button.click()
        self.assertTrue(inspection_methodology_snapshot_service.has_snapshot(planned.id))
        self._rename_question(catalog_path, area_node.area_id, section_node.node_id, question["id"])
        frozen = inspection_verification_service.list_control_points(planned.id)
        frozen_question = next(
            point
            for point in frozen
            if point.control_point_id == question["id"]
            and point.section_id == section_node.node_id
        )
        self.assertEqual(frozen_question.control_point_label, question["nazev"])
        self.assertEqual(
            frozen_question.control_point.get("zavaznost"),
            question.get("zavaznost"),
        )
        self.assertEqual(
            frozen_question.control_point.get("verification_type"),
            question.get("verification_type"),
        )
        self.assertEqual(
            frozen_question.control_point.get("popis"),
            question.get("popis"),
        )
        live_other = next(
            point
            for point in inspection_verification_service.list_control_points(other.id)
            if point.control_point_id == question["id"]
            and point.section_id == section_node.node_id
        )
        self.assertEqual(live_other.control_point_label, "ŽIVÝ NÁZEV")
        self.assertFalse(
            inspection_scope_service_save_rejected(planned.id)
        )
        locked = BozpInspectionDialog(inspection=bozp_inspection_service.get_by_id(planned.id))
        self.assertTrue(locked.spis_widget.prepare_button.isHidden())
        self.assertFalse(locked.spis_widget.prepared_label.isHidden())
        self.assertEqual(locked.plan_widget.hint_label.text(), INSPECTION_PLAN_LOCKED_HINT)
        self.assertFalse(locked.plan_widget.knowledge_tree._scope_mode)
        self.assertFalse(locked.areas_widget.knowledge_tree._scope_mode)
        self.assertNotEqual(
            locked.areas_widget.area_description_label.text(),
            INSPECTION_NOT_PREPARED_TAB_MESSAGE,
        )
        locked_sections = set()

        def collect(item) -> None:
            node = locked.areas_widget.knowledge_tree.node_for_item(item)
            if node is not None and node.node_type == KNOWLEDGE_NODE_SECTION:
                locked_sections.add((node.area_id, node.node_id))
            for index in range(item.childCount()):
                collect(item.child(index))

        for index in range(locked.areas_widget.knowledge_tree.topLevelItemCount()):
            collect(locked.areas_widget.knowledge_tree.topLevelItem(index))
        self.assertIn((area_node.area_id, section_node.node_id), locked_sections)
        self.assertEqual(
            sum(1 for area_id, _section_id in locked_sections if area_id == area_node.area_id),
            1,
        )
        self.assertEqual(
            inspection_methodology_snapshot_service.repository.get_for_inspection(
                finished.id
            ).payload_json,
            finished_before,
        )

    def test_prepare_rejects_empty_scope_and_keeps_plan_editable(self) -> None:
        planned = bozp_inspection_service.create_inspection(title="Prázdný plán")
        dialog = BozpInspectionDialog(inspection=planned)
        tree = dialog.plan_widget.knowledge_tree
        for index in range(tree.topLevelItemCount()):
            tree.topLevelItem(index).setCheckState(0, Qt.CheckState.Unchecked)
        self.assertEqual(dialog.plan_widget.counts.questions, 0)
        with patch("moduly.proverky.ui.bozp_inspection_dialog.QMessageBox.warning") as warning:
            dialog.spis_widget.prepare_button.click()
        warning.assert_called_once()
        self.assertFalse(inspection_methodology_snapshot_service.has_snapshot(planned.id))
        self.assertTrue(dialog.plan_widget.knowledge_tree._scope_mode)
        self.assertEqual(dialog.areas_widget.knowledge_tree.topLevelItemCount(), 0)

    def test_started_inspection_locks_scope_without_overwriting_snapshot(self) -> None:
        started = bozp_inspection_service.create_inspection(
            title="Rozpracovaná",
            started_at=date(2026, 6, 1),
        )
        dialog = BozpInspectionDialog(inspection=started)
        self.assertTrue(inspection_methodology_snapshot_service.has_snapshot(started.id))
        self.assertFalse(dialog.plan_widget.knowledge_tree._scope_mode)
        self.assertGreater(dialog.areas_widget.knowledge_tree.topLevelItemCount(), 0)
        payload = inspection_methodology_snapshot_service.repository.get_for_inspection(
            started.id
        ).payload_json
        self.assertFalse(inspection_scope_service_prepare(started.id))
        self.assertEqual(
            inspection_methodology_snapshot_service.repository.get_for_inspection(
                started.id
            ).payload_json,
            payload,
        )

    def _rename_question(self, path: Path, area_id: str, section_id: str, question_id: str) -> None:
        payload = json.loads(path.read_text(encoding="utf-8"))

        def walk(sections: list) -> None:
            for section in sections:
                if str(section.get("id") or "") == section_id:
                    for item in section.get("kontrolni_body") or []:
                        if item.get("id") == question_id:
                            item["nazev"] = "ŽIVÝ NÁZEV"
                walk(section.get("sekce") or [])

        walk(payload.get("sekce") or [])
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def inspection_scope_service_prepare(inspection_id: int) -> bool:
    from moduly.proverky.sluzby.inspection_scope_service import inspection_scope_service

    return inspection_scope_service.prepare(inspection_id)


def inspection_scope_service_lock(inspection_id: int) -> bool:
    from moduly.proverky.sluzby.inspection_scope_service import inspection_scope_service

    return inspection_scope_service.lock_if_needed(inspection_id)


def inspection_scope_service_save_rejected(inspection_id: int) -> bool:
    from moduly.proverky.sluzby.inspection_scope_service import inspection_scope_service

    return inspection_scope_service.save(
        inspection_id,
        InspectionScope(customized=True, whole_area_ids={"bozp"}),
    )
