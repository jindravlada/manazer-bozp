"""Hromadný import otázek nemění existující otázky ani hotové snímky."""

from __future__ import annotations

import importlib
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QPushButton, QTextEdit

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

from moduly.proverky.constants import OBJECTIVE_EVIDENCE_FIELD
from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
    inspection_methodology_snapshot_service,
)
from moduly.proverky.sluzby.inspection_scope_service import inspection_scope_service
from moduly.proverky.sluzby.proverky_knowledge_service import (
    ProverkyKnowledgeService,
    proverky_knowledge_service,
)
from moduly.proverky.sluzby.proverky_question_import_service import (
    apply_question_import,
    preview_question_import,
)
from moduly.proverky.ui.proverky_knowledge_editor_dialog import ProverkyKnowledgeEditorDialog
from moduly.proverky.ui.proverky_question_import_dialog import ProverkyQuestionImportDialog


class ProverkyQuestionImportTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_csv_and_json_import_new_questions_with_unique_ids(self) -> None:
        csv_text = (
            "oblast;podoblast;název;popis;závažnost;typ ověření;požadovaný objektivní důkaz\n"
            "Importovaná oblast;První podoblast;Kontrola A;Popis A;Vysoká;Terén;Fotografie A\n"
            "Importovaná oblast;První podoblast;Kontrola-A;Popis B;nízká;Dokumentace;\n"
            "Importovaná oblast;Druhá podoblast;Samostatná otázka;Popis C;;;Protokol\n"
        )
        preview = preview_question_import(csv_text, ".csv")
        self.assertTrue(preview.can_import)
        self.assertEqual(preview.new_count, 3)
        self.assertEqual(preview.duplicate_count, 0)
        self.assertEqual(preview.areas_to_create, ["Importovaná oblast"])
        self.assertEqual(
            preview.sections_to_create,
            [
                ("Importovaná oblast", "První podoblast"),
                ("Importovaná oblast", "Druhá podoblast"),
            ],
        )
        refused, refused_errors = apply_question_import(preview, create_missing=False)
        self.assertEqual(refused, 0)
        self.assertTrue(refused_errors)
        self.assertIsNone(self._area("Importovaná oblast"))

        imported, errors = apply_question_import(preview, create_missing=True)
        self.assertEqual(errors, [])
        self.assertEqual(imported, 3)
        first = self._questions("Importovaná oblast", "První podoblast")
        by_name = {item["nazev"]: item for item in first}
        self.assertEqual(by_name["Kontrola A"]["popis"], "Popis A")
        self.assertEqual(by_name["Kontrola A"]["zavaznost"], "vysoka")
        self.assertEqual(by_name["Kontrola A"]["verification_type"], "teren")
        self.assertEqual(by_name["Kontrola A"][OBJECTIVE_EVIDENCE_FIELD], "Fotografie A")
        self.assertNotIn(OBJECTIVE_EVIDENCE_FIELD, by_name["Kontrola-A"])
        self.assertNotEqual(by_name["Kontrola A"]["id"], by_name["Kontrola-A"]["id"])
        second = self._questions("Importovaná oblast", "Druhá podoblast")
        self.assertEqual(second[0][OBJECTIVE_EVIDENCE_FIELD], "Protokol")

        payload = json_text()
        again = preview_question_import(payload, ".json")
        self.assertEqual(again.duplicate_count, 1)
        self.assertEqual(again.new_count, 1)
        self.assertIn("Kontrola A", again.rows[0].nazev)
        original = dict(by_name["Kontrola A"])
        imported, errors = apply_question_import(again, create_missing=True)
        self.assertEqual(errors, [])
        self.assertEqual(imported, 1)
        kept = self._questions("Importovaná oblast", "První podoblast")
        kept_by_name = {item["nazev"]: item for item in kept}
        self.assertEqual(kept_by_name["Kontrola A"], original)
        self.assertIn("Nová z JSON", kept_by_name)

    def test_invalid_file_does_not_change_catalog(self) -> None:
        before = self._catalog_bytes()
        preview = preview_question_import(
            "oblast,podoblast,nazev,zavaznost\nNová,Pod,Otázka,katastrofální\n",
            ".csv",
        )
        self.assertFalse(preview.can_import)
        self.assertGreater(preview.error_count, 0)
        imported, errors = apply_question_import(preview, create_missing=True)
        self.assertEqual(imported, 0)
        self.assertTrue(errors)
        self.assertEqual(before, self._catalog_bytes())

    def test_failed_save_rolls_back_whole_import(self) -> None:
        before = self._catalog_bytes()
        preview = preview_question_import(
            "oblast,podoblast,nazev\nOblast pro pád,Podoblast,Otázka\n",
            ".csv",
        )
        self.assertTrue(preview.can_import)
        calls = {"count": 0}
        original = ProverkyKnowledgeService._write_json_atomic

        def fail_second(service, path, data):
            calls["count"] += 1
            if calls["count"] == 2:
                return False
            return original(service, path, data)

        with patch.object(ProverkyKnowledgeService, "_write_json_atomic", fail_second):
            imported, errors = apply_question_import(preview, create_missing=True)
        self.assertEqual(imported, 0)
        self.assertTrue(errors)
        self.assertEqual(before, self._catalog_bytes())
        self.assertIsNone(self._area("Oblast pro pád"))

    def test_existing_snapshot_ignores_imported_question(self) -> None:
        inspection = bozp_inspection_service.create_inspection(
            title="Snímek před importem",
            started_at=date(2026, 8, 1),
            finished_at=date(2026, 8, 2),
        )
        self.assertTrue(inspection_scope_service.prepare(inspection.id))
        before_hash = inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).content_hash
        before_payload = inspection_methodology_snapshot_service.repository.get_for_inspection(
            inspection.id
        ).payload_json
        preview = preview_question_import(
            "oblast,podoblast,nazev,pozadovany_objektivni_dukaz\n"
            "Oblast mimo snímek,Podoblast,Otázka mimo snímek,Důkaz mimo snímek\n",
            ".csv",
        )
        imported, errors = apply_question_import(preview, create_missing=True)
        self.assertEqual(errors, [])
        self.assertEqual(imported, 1)
        row = inspection_methodology_snapshot_service.repository.get_for_inspection(inspection.id)
        self.assertEqual(row.content_hash, before_hash)
        self.assertEqual(row.payload_json, before_payload)
        self.assertNotIn("Důkaz mimo snímek", row.payload_json)

    def test_editor_previews_and_imports_file(self) -> None:
        path = _TMP / "otazky.csv"
        path.write_text(
            "oblast;podoblast;nazev\nOblast z editoru;Podoblast z editoru;Otázka z editoru\n",
            encoding="utf-8",
        )
        editor = ProverkyKnowledgeEditorDialog()
        self.assertFalse(editor._import_btn.isHidden())
        broken = preview_question_import("{}", ".json")
        blocked = ProverkyQuestionImportDialog(broken)
        self.assertNotIn(
            "Importovat",
            [button.text() for button in blocked.findChildren(QPushButton)],
        )
        ready = preview_question_import(path.read_text(encoding="utf-8"), ".csv")
        preview_dialog = ProverkyQuestionImportDialog(ready)
        summary = preview_dialog.findChild(QTextEdit).toPlainText()
        self.assertIn("Nové otázky: 1", summary)
        self.assertIn("Oblast z editoru", summary)
        with (
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
            patch.object(
                ProverkyQuestionImportDialog,
                "exec",
                return_value=QDialog.DialogCode.Accepted,
            ),
            patch.object(QMessageBox, "information"),
        ):
            editor._import_btn.click()
        self.assertIsNotNone(self._area("Oblast z editoru"))

    def _area(self, nazev: str):
        folded = nazev.casefold()
        for area in proverky_knowledge_service.get_areas(include_inactive=True):
            if area.nazev.casefold() == folded:
                return area
        return None

    def _questions(self, area_name: str, section_name: str) -> list[dict]:
        area = self._area(area_name)
        self.assertIsNotNone(area)
        knowledge = proverky_knowledge_service.load_area_knowledge(area)
        folded = section_name.casefold()
        for section in knowledge.get("sekce") or []:
            if str(section.get("nazev") or "").casefold() == folded:
                return list(section.get("kontrolni_body") or [])
        self.fail(section_name)

    def _catalog_bytes(self) -> dict[str, bytes]:
        root = proverky_knowledge_service.proverky_dir
        return {
            str(path.relative_to(root)): path.read_bytes()
            for path in sorted(root.rglob("*.json"))
            if path.is_file()
        }


def json_text() -> str:
    return """
[
  {
    "oblast": "Importovaná oblast",
    "podoblast": "První podoblast",
    "název": "Kontrola A",
    "popis": "Jiný popis",
    "závažnost": "Kritická"
  },
  {
    "oblast": "Importovaná oblast",
    "podoblast": "První podoblast",
    "název": "Nová z JSON",
    "popis": "JSON popis",
    "typ ověření": "Dokumentace",
    "požadovaný objektivní důkaz": "Záznam"
  }
]
"""
