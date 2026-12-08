"""Druh zjištění ve zprávách z prověrky pochází jen z evidence zjištění."""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

_TMP = Path(tempfile.mkdtemp(prefix="inspection-finding-classification-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.shared.constants import (
        CONTROL_RESULT_NEVYHOVUJE,
        CONTROL_RESULT_VYHOVUJE,
        CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        ENTITY_PROVERKY,
        FINDING_TYPE_NEDOSTATEK,
        FINDING_TYPE_ZAVADA,
    )
    from core.shared.sluzby.control_report_language import (
        INSPECTION_EMPTY_FOUND_SENTENCE,
    )
    from core.shared.sluzby.control_result_service import (
        ControlPointContext,
        control_result_service,
    )
    from core.shared.sluzby.finding_service import finding_service
    from moduly.nastaveni.sluzby.settings_service import settings_service
    from moduly.proverky.sluzby.bozp_inspection_export_context_service import (
        DETAILED_REPORT_DOCUMENT_CONFIG,
        INSPECTION_NONCOMPLIANT_POINTS_SENTENCE,
        bozp_inspection_export_context_service,
    )
    from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
    from moduly.proverky.sluzby.protokol_proverky_service import protokol_proverky_service


def _odt_content(path: Path) -> str:
    with zipfile.ZipFile(path, "r") as zin:
        return zin.read("content.xml").decode("utf-8")


def _sync_templates() -> None:
    import moduly.proverky.sluzby.protokol_proverky_service as protokol_module

    importlib.reload(protokol_module)
    bundled_root = (
        Path(__file__).resolve().parents[1]
        / "moduly"
        / "proverky"
        / "templates"
        / "exporty"
    )
    service = protokol_module.protokol_proverky_service
    for name in ("ProtokolProverkyBOZP.odt", "PodrobnaZpravaProverky.odt"):
        target = service.template_path(detailed=name.startswith("Podrobna"))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(bundled_root / name, target)


def _between(content: str, start: str, end: str) -> str:
    return content.split(start, 1)[1].split(end, 1)[0]


class InspectionFindingClassification1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])
        _sync_templates()

    def setUp(self) -> None:
        for inspection in bozp_inspection_service.get_all():
            bozp_inspection_service.delete_inspection(inspection.id)

    def _create_inspection(self):
        workplace = settings_service.save_workplace(name="Klasifikace Poříčí")
        return bozp_inspection_service.create_inspection(
            workplace_id=workplace.id,
            workplace_name=workplace.name,
            year=2026,
            planned_month=3,
            started_at=date(2026, 3, 2),
            finished_at=date(2026, 3, 4),
            notes_mode=None,
        )

    def _set_point(self, inspection_id: int, point_id: str, label: str, result: str) -> None:
        control_result_service.set_result(
            ENTITY_PROVERKY,
            inspection_id,
            ControlPointContext(
                area_id="bozp",
                area_label="Pracoviště",
                section_id="zabradli",
                section_label="Zábradlí",
                control_point_id=point_id,
                control_point_label=label,
            ),
            result=result,
        )

    def test_control_result_without_finding_creates_no_finding_type(self) -> None:
        inspection = self._create_inspection()
        self._set_point(
            inspection.id,
            "bad",
            "Únikové cesty jsou volné.",
            CONTROL_RESULT_NEVYHOVUJE,
        )
        self._set_point(
            inspection.id,
            "rec",
            "Hasicí přístroje jsou označené.",
            CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        )
        self._set_point(
            inspection.id,
            "ok",
            "Lékárnička je dostupná.",
            CONTROL_RESULT_VYHOVUJE,
        )

        context = bozp_inspection_export_context_service.build(inspection)
        overview = context.findings_overview_text()
        detail = context.findings_detail_text()
        assessment = context.overall_assessment_text()
        results = context.results_overview_text()

        self.assertEqual(
            "Nejsou evidována žádná zjištění k podrobnému uvedení.",
            overview,
        )
        self.assertEqual("Nejsou evidována.", detail)
        self.assertIn(INSPECTION_NONCOMPLIANT_POINTS_SENTENCE, assessment)
        self.assertIn(INSPECTION_EMPTY_FOUND_SENTENCE, assessment)
        findings_sentence = assessment.split("\n", 1)[1]
        self.assertNotIn("závad", findings_sentence.casefold())
        self.assertNotIn("nedostat", findings_sentence.casefold())
        self.assertIn("Nevyhovuje: 1", results)
        self.assertIn("Vyhovuje s doporučením: 1", results)
        self.assertIn("Zjištění celkem: 0", results)
        self.assertNotIn("Závady:", results)
        self.assertNotIn("Nedostatky:", results)

        for path in (
            protokol_proverky_service.generate_for_inspection(inspection),
            protokol_proverky_service.generate_detailed_report_for_inspection(
                inspection
            ),
        ):
            content = _odt_content(path)
            self.assertNotIn("Závada", content, msg=path.name)
            self.assertNotIn("Nedostatek", content, msg=path.name)
            self.assertIn("🔴", content, msg=path.name)
            self.assertIn("🟡", content, msg=path.name)

    def test_recorded_type_stays_independent_of_control_result(self) -> None:
        inspection = self._create_inspection()
        self._set_point(
            inspection.id,
            "bad",
            "Únikové cesty jsou volné.",
            CONTROL_RESULT_NEVYHOVUJE,
        )
        self._set_point(
            inspection.id,
            "rec",
            "Hasicí přístroje jsou označené.",
            CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        )
        self._set_point(
            inspection.id,
            "yellow_only",
            "Osvětlení schodiště je dostatečné.",
            CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        )
        finding_service.create(
            ENTITY_PROVERKY,
            inspection.id,
            finding_type=FINDING_TYPE_NEDOSTATEK,
            description="Zábradlí u rampy je uvolněné.",
            recommended_action="Zábradlí dotáhnout.",
            due_date=date(2026, 4, 15),
            responsible_person_name="Eva Králová",
            source_area_label="Pracoviště",
            source_section_label="Zábradlí",
            source_control_point_id="bad",
            source_control_point_label="Únikové cesty jsou volné.",
        )
        finding_service.create(
            ENTITY_PROVERKY,
            inspection.id,
            finding_type=FINDING_TYPE_ZAVADA,
            description="Označení přístrojů je vybledlé.",
            source_area_label="Pracoviště",
            source_section_label="Požární ochrana",
            source_control_point_id="rec",
            source_control_point_label="Hasicí přístroje jsou označené.",
        )

        protocol = bozp_inspection_export_context_service.build(inspection)
        detailed = bozp_inspection_export_context_service.build(
            inspection,
            config=DETAILED_REPORT_DOCUMENT_CONFIG,
        )
        assessment = protocol.overall_assessment_text()
        results = protocol.results_overview_text()

        self.assertIn("jedna závada a jeden nedostatek", assessment)
        self.assertNotIn("2 závad", assessment)
        self.assertIn("Nevyhovuje: 1", results)
        self.assertIn("Vyhovuje s doporučením: 2", results)
        self.assertIn("Zjištění celkem: 2", results)
        self.assertIn("Závady: 1", results)
        self.assertIn("Nedostatky: 1", results)
        self.assertNotIn("Osvětlení schodiště", protocol.findings_overview_text())
        self.assertNotIn("Osvětlení schodiště", protocol.findings_detail_text())

        self.assertIn("1. Nedostatek", protocol.findings_overview_text())
        self.assertIn("2. Závada", protocol.findings_overview_text())
        self.assertIn(
            "Výsledek kontrolního bodu: 🔴 Nevyhovuje",
            protocol.findings_overview_text(),
        )
        self.assertIn(
            "Výsledek kontrolního bodu: 🟡 Vyhovuje s doporučením",
            protocol.findings_overview_text(),
        )
        self.assertNotIn("Termín:", protocol.findings_overview_text())
        self.assertIn("Termín: 15.04.2026", protocol.findings_detail_text())
        self.assertIn("Odpovědná osoba: Eva Králová", protocol.findings_detail_text())
        self.assertIn("1. Nedostatek", detailed.findings_overview_text())
        self.assertIn("Termín: 15.04.2026", detailed.findings_overview_text())
        self.assertNotIn("1. Závada\n   Oblast: Pracoviště\n   Podoblast: Zábradlí", detailed.findings_overview_text())

        protocol_path = protokol_proverky_service.generate_for_inspection(inspection)
        detailed_path = protokol_proverky_service.generate_detailed_report_for_inspection(
            inspection
        )
        protocol_xml = _odt_content(protocol_path)
        detailed_xml = _odt_content(detailed_path)

        self.assertIn("Detail zjištění", protocol_xml)
        protocol_overview = _between(
            protocol_xml,
            "Podrobný přehled zjištění",
            "Doporučení vedoucího prověrky",
        )
        protocol_detail = _between(
            protocol_xml,
            "Detail zjištění",
            "Přijatá opatření / úkoly",
        )
        self.assertEqual(protocol_overview.count("1. Nedostatek"), 1)
        self.assertEqual(protocol_detail.count("1. Nedostatek"), 1)
        self.assertIn("🔴 Nevyhovuje", protocol_overview)
        self.assertIn("🟡 Vyhovuje s doporučením", protocol_detail)

        self.assertNotIn("Detail zjištění", detailed_xml)
        detailed_overview = _between(
            detailed_xml,
            "Podrobný přehled zjištění",
            "Doporučení vedoucího prověrky",
        )
        self.assertEqual(detailed_overview.count("Zábradlí u rampy je uvolněné."), 1)
        self.assertEqual(detailed_overview.count("Označení přístrojů je vybledlé."), 1)
        self.assertEqual(detailed_overview.count("1. Nedostatek"), 1)
        self.assertEqual(detailed_overview.count("2. Závada"), 1)
        self.assertIn("Podoblast: Zábradlí", detailed_overview)
        self.assertIn("Doporučení: Zábradlí dotáhnout.", detailed_overview)
        self.assertIn("Stav: Otevřené", detailed_overview)
        self.assertIn("CELKOVÉ HODNOCENÍ", detailed_xml)
        self.assertIn("Přehled výsledků", detailed_xml)
        self.assertIn("Přijatá opatření / úkoly", detailed_xml)

    def test_empty_optional_finding_fields_are_omitted(self) -> None:
        inspection = self._create_inspection()
        finding_service.create(
            ENTITY_PROVERKY,
            inspection.id,
            finding_type=FINDING_TYPE_NEDOSTATEK,
            description="Chybí záznam o školení.",
            source_area_label="Dokumentace",
        )
        text = bozp_inspection_export_context_service.build(
            inspection,
            config=DETAILED_REPORT_DOCUMENT_CONFIG,
        ).findings_overview_text()
        self.assertIn("1. Nedostatek", text)
        self.assertIn("Oblast: Dokumentace", text)
        self.assertIn("Popis: Chybí záznam o školení.", text)
        self.assertIn("Stav: Otevřené", text)
        self.assertNotIn("Podoblast:", text)
        self.assertNotIn("Kontrolní bod:", text)
        self.assertNotIn("Výsledek kontrolního bodu:", text)
        self.assertNotIn("Doporučení:", text)
        self.assertNotIn("Termín:", text)
        self.assertNotIn("Odpovědná osoba:", text)


if __name__ == "__main__":
    unittest.main()
