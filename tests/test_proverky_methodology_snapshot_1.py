"""Snímek metodiky existující prověrky se po převodu nemění s živým katalogem."""

import importlib
import json
import sqlite3
import tempfile
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest.mock import patch

_TMP = Path(tempfile.mkdtemp())

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.backup.sqlite_snapshot import create_sqlite_snapshot
    from core.shared.constants import CONTROL_RESULT_VYHOVUJE, ENTITY_PROVERKY
    from core.shared.sluzby.control_result_service import (
        ControlPointContext,
        control_result_service,
    )
    from core.shared.sluzby.finding_service import finding_service
    from moduly.audity.modely.audit_question_snapshot import AuditQuestionSnapshot
    from moduly.proverky.constants import (
        VERIFICATION_TYPE_DOCUMENTATION,
        VERIFICATION_TYPE_TERRAIN,
    )
    from moduly.proverky.sluzby.bozp_inspection_export_context_service import (
        InspectionExportContext,
    )
    from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
    from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
        inspection_methodology_snapshot_service,
    )
    from moduly.proverky.sluzby.inspection_section_summary_service import (
        inspection_section_summary_service,
    )
    from moduly.proverky.sluzby.inspection_verification_service import (
        inspection_verification_service,
    )
    from moduly.proverky.sluzby.proverky_knowledge_service import proverky_knowledge_service
    from moduly.proverky.sluzby.terrain_checklist_service import terrain_checklist_service
    from sqlalchemy import func, select


def _iter_questions(areas: list):
    def walk(area: dict, sections: list):
        for section in sections:
            if not isinstance(section, dict):
                continue
            body = section.get("kontrolni_body") or []
            if isinstance(body, list):
                for item in body:
                    if isinstance(item, dict):
                        yield area, section, item
            nested = section.get("sekce") or []
            if isinstance(nested, list):
                yield from walk(area, nested)

    for area in areas or []:
        if isinstance(area, dict):
            body = area.get("sekce") or []
            if isinstance(body, list):
                yield from walk(area, body)


def _load_knowledge(area_id: str) -> tuple[Path, dict]:
    area = proverky_knowledge_service.get_area_by_id(area_id)
    path = proverky_knowledge_service.resolve_knowledge_path(area.soubor_znalosti)
    payload = json.loads(path.read_text(encoding="utf-8"))
    return path, payload


def _find_section(sections: list, section_id: str) -> dict:
    found = _search_section(sections, section_id)
    if found is None:
        raise AssertionError(section_id)
    return found


def _search_section(sections: list, section_id: str) -> dict | None:
    for section in sections:
        if not isinstance(section, dict):
            continue
        if str(section.get("id") or "") == section_id:
            return section
        nested = section.get("sekce") or []
        if isinstance(nested, list):
            found = _search_section(nested, section_id)
            if found is not None:
                return found
    return None


class ProverkyMethodologySnapshotTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        for inspection in bozp_inspection_service.get_all():
            bozp_inspection_service.delete_inspection(inspection.id)

    def test_existing_inspections_keep_snapshot_after_catalog_change(self) -> None:
        from moduly.proverky.ui.bozp_inspection_areas_widget import BozpInspectionAreasWidget

        documentation, terrain = self._sample_points()
        self._set_section_description(
            documentation.area_id,
            documentation.section_id,
            "PŮVODNÍ POPIS SEKCE",
        )
        self._duplicate_question(documentation)
        original_question = self._question(
            documentation.area_id,
            documentation.section_id,
            documentation.control_point_id,
        )
        original_terrain = self._question(
            terrain.area_id,
            terrain.section_id,
            terrain.control_point_id,
        )

        done = bozp_inspection_service.create_inspection(
            title="Dokončená",
            started_at=date(2026, 3, 1),
            finished_at=date(2026, 3, 2),
        )
        running = bozp_inspection_service.create_inspection(
            title="Rozpracovaná",
            started_at=date(2026, 3, 10),
        )
        planned = bozp_inspection_service.create_inspection(title="Naplánovaná")

        control_result_service.set_result(
            ENTITY_PROVERKY,
            done.id,
            self._context(documentation),
            result=CONTROL_RESULT_VYHOVUJE,
            note="Původní poznámka",
        )
        control_result_service.set_result(
            ENTITY_PROVERKY,
            done.id,
            ControlPointContext(
                area_id="ghost-area",
                area_label="Zmizelá oblast",
                section_id="ghost-section",
                section_label="Zmizelá podoblast",
                control_point_id="ghost-question",
                control_point_label="Zmizelá otázka",
            ),
            result=CONTROL_RESULT_VYHOVUJE,
            note="Poznámka zmizelé otázky",
        )
        control_result_service.set_result(
            ENTITY_PROVERKY,
            done.id,
            ControlPointContext(
                area_id="mimo",
                area_label="Nejednoznačná oblast",
                section_id="mimo-sekce",
                section_label="Nejednoznačná podoblast",
                control_point_id=documentation.control_point_id,
                control_point_label="Uložené znění",
            ),
            result=CONTROL_RESULT_VYHOVUJE,
            note="Nejednoznačná poznámka",
        )
        finding = finding_service.create(
            ENTITY_PROVERKY,
            done.id,
            description="Původní zjištění",
            source_area_label=documentation.area_label,
            source_section_label=documentation.section_label,
            source_control_point_id=documentation.control_point_id,
            source_control_point_label=documentation.control_point_label,
        )
        inspection_section_summary_service.set_text(
            done.id,
            area_id=documentation.area_id,
            section_id=documentation.section_id,
            summary_text="Původní souhrn",
        )
        inspection_section_summary_service.set_text(
            done.id,
            area_id=documentation.area_id,
            section_id="souhrn-bez-otazek",
            summary_text="Souhrn osiřelé podoblasti",
        )
        control_result_service.set_result(
            ENTITY_PROVERKY,
            planned.id,
            self._context(documentation),
            result=CONTROL_RESULT_VYHOVUJE,
            note="Plán se nesnímkuje",
        )

        audit_before = self._audit_snapshot_count()
        created = inspection_methodology_snapshot_service.backfill_existing()
        self.assertEqual(created, 2)
        self.assertEqual(inspection_methodology_snapshot_service.backfill_existing(), 0)
        self.assertTrue(inspection_methodology_snapshot_service.has_snapshot(done.id))
        self.assertTrue(inspection_methodology_snapshot_service.has_snapshot(running.id))
        self.assertFalse(inspection_methodology_snapshot_service.has_snapshot(planned.id))
        self.assertEqual(self._audit_snapshot_count(), audit_before)

        done_row = inspection_methodology_snapshot_service.repository.get_for_inspection(done.id)
        first_hash = done_row.content_hash
        first_payload = done_row.payload_json
        self._assert_snapshot_contains_original(
            json.loads(first_payload),
            documentation,
            original_question,
            "PŮVODNÍ POPIS SEKCE",
        )
        self._assert_orphan_and_ambiguous(json.loads(first_payload), documentation.control_point_id)

        self._mutate_live_catalog(documentation, terrain)

        live_question = self._question(
            documentation.area_id,
            documentation.section_id,
            documentation.control_point_id,
        )
        self.assertEqual(live_question["nazev"], "ŽIVÝ NÁZEV OTÁZKY")
        self.assertEqual(live_question["zavaznost"], "nizka")
        self.assertEqual(live_question["verification_type"], VERIFICATION_TYPE_TERRAIN)
        self.assertEqual(
            proverky_knowledge_service.get_section(
                documentation.area_id,
                documentation.section_id,
            )["popis"],
            "ŽIVÝ POPIS SEKCE",
        )

        stored = json.loads(
            inspection_methodology_snapshot_service.repository.get_for_inspection(done.id).payload_json
        )
        self._assert_snapshot_contains_original(
            stored,
            documentation,
            original_question,
            "PŮVODNÍ POPIS SEKCE",
        )
        snap_points = inspection_verification_service.list_control_points(done.id)
        snap_doc = next(
            item
            for item in snap_points
            if item.control_point_id == documentation.control_point_id
            and item.area_id == documentation.area_id
            and item.section_id == documentation.section_id
        )
        self.assertEqual(snap_doc.control_point_label, original_question["nazev"])
        self.assertEqual(
            snap_doc.methodology_verification_type,
            inspection_verification_service.methodology_verification_type(original_question),
        )
        snap_terrain = self._matching_point(done.id, terrain)
        planned_terrain = self._matching_point(planned.id, terrain)
        self.assertEqual(snap_terrain.control_point_label, original_terrain["nazev"])
        self.assertEqual(
            snap_terrain.effective_verification_type,
            VERIFICATION_TYPE_TERRAIN,
        )
        self.assertEqual(planned_terrain.control_point_label, "ŽIVÝ TERÉN")
        self.assertEqual(
            planned_terrain.effective_verification_type,
            VERIFICATION_TYPE_DOCUMENTATION,
        )

        checklist = terrain_checklist_service._checklist_content(done.id)
        checklist_text = "\n".join(
            run.text for paragraph in checklist.paragraphs for run in paragraph.runs
        )
        self.assertIn(original_terrain["nazev"], checklist_text)
        self.assertNotIn("ŽIVÝ TERÉN", checklist_text)

        export_text = "\n".join(
            run.text
            for paragraph in InspectionExportContext(
                bozp_inspection_service.get_by_id(done.id)
            ).summary_appendix_control_points().paragraphs
            for run in paragraph.runs
        )
        self.assertIn(documentation.control_point_label, export_text)
        self.assertIn("Zmizelá otázka", export_text)
        self.assertIn("Uložené znění", export_text)
        self.assertNotIn("ŽIVÝ NÁZEV OTÁZKY", export_text)

        results = control_result_service.get_for_entity(ENTITY_PROVERKY, done.id)
        self.assertEqual(len(results), 3)
        notes = {row.note for row in results}
        self.assertEqual(
            notes,
            {"Původní poznámka", "Poznámka zmizelé otázky", "Nejednoznačná poznámka"},
        )
        reloaded_finding = finding_service.get_by_id(finding.id)
        self.assertEqual(reloaded_finding.description, "Původní zjištění")
        self.assertEqual(
            reloaded_finding.source_control_point_label,
            documentation.control_point_label,
        )
        self.assertEqual(
            inspection_section_summary_service.get_text(
                done.id,
                area_id=documentation.area_id,
                section_id=documentation.section_id,
            ),
            "Původní souhrn",
        )

        for _ in range(2):
            widget = BozpInspectionAreasWidget()
            widget.set_inspection_id(done.id)
            self.assertTrue(
                widget.knowledge_tree.select_node(
                    documentation.area_id,
                    documentation.section_id,
                )
            )
            self.assertEqual(widget.area_description_label.text(), "PŮVODNÍ POPIS SEKCE")
            shown = widget._section_document(
                documentation.area_id,
                documentation.section_id,
            )
            shown_question = next(
                item
                for item in shown["kontrolni_body"]
                if item.get("id") == documentation.control_point_id
            )
            self.assertEqual(shown_question["nazev"], original_question["nazev"])
            self.assertEqual(shown_question.get("zavaznost"), original_question.get("zavaznost"))
            widget.deleteLater()

        self.assertEqual(inspection_methodology_snapshot_service.backfill_existing(), 0)
        again = inspection_methodology_snapshot_service.repository.get_for_inspection(done.id)
        self.assertEqual(again.content_hash, first_hash)
        self.assertEqual(again.payload_json, first_payload)

        copy_path = _TMP / "backup-copy.db"
        self.assertEqual(
            create_sqlite_snapshot(storage_module.storage_service.database_path, copy_path),
            "ok",
        )
        with sqlite3.connect(copy_path) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            self.assertIn("bozp_inspection_methodology_snapshots", tables)
            copied = connection.execute(
                "SELECT payload_json FROM bozp_inspection_methodology_snapshots WHERE inspection_id = ?",
                (done.id,),
            ).fetchone()[0]
        self.assertEqual(copied, first_payload)

        bozp_inspection_service.delete_inspection(done.id)
        self.assertFalse(inspection_methodology_snapshot_service.has_snapshot(done.id))

    def _sample_points(self):
        documentation = None
        terrain = None
        for point in inspection_verification_service.list_control_points(None):
            if documentation is None and point.effective_verification_type == VERIFICATION_TYPE_DOCUMENTATION:
                documentation = point
            if terrain is None and point.effective_verification_type == VERIFICATION_TYPE_TERRAIN:
                terrain = point
            if documentation is not None and terrain is not None:
                return documentation, terrain
        self.fail("Katalog neobsahuje dokumentační a terénní otázku.")

    def _matching_point(self, inspection_id: int, point):
        for item in inspection_verification_service.list_control_points(inspection_id):
            if (
                item.area_id == point.area_id
                and item.section_id == point.section_id
                and item.control_point_id == point.control_point_id
            ):
                return item
        self.fail(point.control_point_id)

    def _context(self, point) -> ControlPointContext:
        return ControlPointContext(
            area_id=point.area_id,
            area_label=point.area_label,
            section_id=point.section_id,
            section_label=point.section_label,
            control_point_id=point.control_point_id,
            control_point_label=point.control_point_label,
        )

    def _question(self, area_id: str, section_id: str, question_id: str) -> dict:
        _path, payload = _load_knowledge(area_id)
        section = _find_section(payload.get("sekce") or [], section_id)
        for item in section.get("kontrolni_body") or []:
            if isinstance(item, dict) and item.get("id") == question_id:
                return deepcopy(item)
        self.fail(question_id)

    def _set_section_description(self, area_id: str, section_id: str, popis: str) -> None:
        path, payload = _load_knowledge(area_id)
        section = _find_section(payload.get("sekce") or [], section_id)
        section["popis"] = popis
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _duplicate_question(self, point) -> None:
        path, payload = _load_knowledge(point.area_id)
        section = _find_section(payload.get("sekce") or [], point.section_id)
        source = next(item for item in section["kontrolni_body"] if item.get("id") == point.control_point_id)
        clone = deepcopy(source)
        clone["nazev"] = "Jiný název stejného id"
        payload.setdefault("sekce", []).append(
            {
                "id": "duplikat-sekce",
                "nazev": "Duplikát",
                "popis": "",
                "poradi": 9999,
                "aktivni": True,
                "sekce": [],
                "postup_kontroly": [],
                "kontrolni_body": [clone],
                "typicke_zavady": [],
                "doporucene_postupy": [],
                "legislativa": [],
                "historie": [],
            }
        )
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _mutate_live_catalog(self, documentation, terrain) -> None:
        path, payload = _load_knowledge(documentation.area_id)
        section = _find_section(payload.get("sekce") or [], documentation.section_id)
        section["popis"] = "ŽIVÝ POPIS SEKCE"
        for item in section.get("kontrolni_body") or []:
            if item.get("id") == documentation.control_point_id:
                item["nazev"] = "ŽIVÝ NÁZEV OTÁZKY"
                item["popis"] = "Živý popis otázky"
                item["zavaznost"] = "nizka"
                item["verification_type"] = VERIFICATION_TYPE_TERRAIN
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        terrain_path, terrain_payload = _load_knowledge(terrain.area_id)
        terrain_section = _find_section(terrain_payload.get("sekce") or [], terrain.section_id)
        for item in terrain_section.get("kontrolni_body") or []:
            if item.get("id") == terrain.control_point_id:
                item["nazev"] = "ŽIVÝ TERÉN"
                item["verification_type"] = VERIFICATION_TYPE_DOCUMENTATION
        terrain_path.write_text(
            json.dumps(terrain_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _assert_snapshot_contains_original(
        self,
        payload: dict,
        point,
        original_question: dict,
        section_popis: str,
    ) -> None:
        areas = payload["areas"]
        section = _find_section(
            next(area["sekce"] for area in areas if area["id"] == point.area_id),
            point.section_id,
        )
        self.assertEqual(section["popis"], section_popis)
        question = next(
            item for item in section["kontrolni_body"] if item.get("id") == point.control_point_id
        )
        self.assertEqual(question["nazev"], original_question["nazev"])
        self.assertEqual(question.get("popis"), original_question.get("popis"))
        self.assertEqual(question.get("zavaznost"), original_question.get("zavaznost"))
        self.assertEqual(question.get("verification_type"), original_question.get("verification_type"))
        self.assertEqual(question.get("poradi"), original_question.get("poradi"))
        shell = _find_section(
            next(area["sekce"] for area in areas if area["id"] == point.area_id),
            "souhrn-bez-otazek",
        )
        self.assertEqual(shell.get("kontrolni_body"), [])

    def _assert_orphan_and_ambiguous(self, payload: dict, question_id: str) -> None:
        questions = list(_iter_questions(payload["areas"]))
        ghosts = [
            (area, section, item)
            for area, section, item in questions
            if item.get("id") == "ghost-question"
        ]
        self.assertEqual(len(ghosts), 1)
        area, section, item = ghosts[0]
        self.assertEqual(area["nazev"], "Zmizelá oblast")
        self.assertEqual(section["nazev"], "Zmizelá podoblast")
        self.assertEqual(item["nazev"], "Zmizelá otázka")
        self.assertNotIn("zavaznost", item)
        self.assertNotIn("verification_type", item)

        ambiguous = [
            (area, section, item)
            for area, section, item in questions
            if item.get("id") == question_id and item.get("nazev") == "Uložené znění"
        ]
        self.assertEqual(len(ambiguous), 1)
        self.assertEqual(ambiguous[0][0]["nazev"], "Nejednoznačná oblast")
        catalog_names = {
            item["nazev"]
            for area, section, item in questions
            if item.get("id") == question_id and area["nazev"] != "Nejednoznačná oblast"
        }
        self.assertIn("Jiný název stejného id", catalog_names)
        self.assertNotIn("Uložené znění", catalog_names)

    def _audit_snapshot_count(self) -> int:
        with session_module.get_session() as session:
            return int(
                session.scalar(select(func.count()).select_from(AuditQuestionSnapshot)) or 0
            )
