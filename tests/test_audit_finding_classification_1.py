"""Druh zjištění ve zprávách z auditu pochází jen z evidence zjištění."""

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

_TMP = Path(tempfile.mkdtemp(prefix="audit-finding-classification-1-"))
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
        CONTROL_RESULT_NELZE_POSOUDIT,
        CONTROL_RESULT_NEVYHOVUJE,
        CONTROL_RESULT_NEVZTAHUJE_SE,
        CONTROL_RESULT_VYHOVUJE,
        CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        ENTITY_AUDITY,
        FINDING_TYPE_NESHODA,
        FINDING_TYPE_POZOROVANI,
        FINDING_TYPE_PRILEZITOST,
    )
    from core.shared.sluzby.control_report_language import (
        AUDIT_EMPTY_FOUND_SENTENCE,
        AUDIT_NONCOMPLIANT_SENTENCE,
    )
    from core.shared.sluzby.control_result_service import (
        ControlPointContext,
        control_result_service,
    )
    from core.shared.sluzby.finding_service import finding_service
    from moduly.audity.sluzby.audit_export_context_service import (
        DETAILED_REPORT_DOCUMENT_CONFIG,
        audit_export_context_service,
    )
    from moduly.audity.sluzby.audit_service import audit_service
    from moduly.audity.sluzby.protokol_audit_service import protokol_audit_service
    from moduly.nastaveni.sluzby.settings_service import settings_service


def _odt_content(path: Path) -> str:
    with zipfile.ZipFile(path, "r") as zin:
        return zin.read("content.xml").decode("utf-8")


def _sync_templates() -> None:
    import moduly.audity.sluzby.protokol_audit_service as protokol_module

    importlib.reload(protokol_module)
    bundled_root = (
        Path(__file__).resolve().parents[1]
        / "moduly"
        / "audity"
        / "templates"
        / "exporty"
    )
    service = protokol_module.protokol_audit_service
    for name in ("ProtokolAudit.odt", "PodrobnaZpravaAudit.odt"):
        target = service.template_path(detailed=name.startswith("Podrobna"))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(bundled_root / name, target)


def _between(content: str, start: str, end: str) -> str:
    return content.split(start, 1)[1].split(end, 1)[0]


class AuditFindingClassification1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])
        _sync_templates()

    def setUp(self) -> None:
        for audit in audit_service.get_all():
            audit_service.delete_audit(audit.id)

    def _create_audit(self):
        workplace = settings_service.save_workplace(name="Klasifikace auditu")
        return audit_service.create_audit(
            workplace_id=workplace.id,
            workplace_name=workplace.name,
            year=2026,
            planned_month=4,
            started_at=date(2026, 4, 2),
            finished_at=date(2026, 4, 4),
            notes_mode=None,
        )

    def _set_point(self, audit_id: int, point_id: str, label: str, result: str) -> None:
        control_result_service.set_result(
            ENTITY_AUDITY,
            audit_id,
            ControlPointContext(
                area_id="rizeni",
                area_label="Řízení rizik",
                section_id="dokumentace",
                section_label="Dokumentace",
                control_point_id=point_id,
                control_point_label=label,
            ),
            result=result,
        )

    def test_assertion_result_without_finding_creates_no_finding(self) -> None:
        audit = self._create_audit()
        self._set_point(audit.id, "bad", "Rizika jsou řízena.", CONTROL_RESULT_NEVYHOVUJE)
        self._set_point(
            audit.id,
            "rec",
            "Opatření jsou úplná.",
            CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        )
        self._set_point(audit.id, "ok", "Cíle jsou stanoveny.", CONTROL_RESULT_VYHOVUJE)
        self._set_point(
            audit.id,
            "na",
            "Cvičení se neprovádí.",
            CONTROL_RESULT_NELZE_POSOUDIT,
        )
        self._set_point(
            audit.id,
            "skip",
            "Externí sklad se nepoužívá.",
            CONTROL_RESULT_NEVZTAHUJE_SE,
        )

        context = audit_export_context_service.build(audit)
        assessment = context.overall_assessment_text()
        results = context.results_overview_text()
        summary = context.appendix_assertions_summary_text()

        self.assertEqual(
            "Nejsou evidována žádná zjištění k podrobnému uvedení.",
            context.findings_overview_text(),
        )
        self.assertEqual("Nejsou evidována.", context.findings_detail_text())
        self.assertIn(AUDIT_NONCOMPLIANT_SENTENCE, assessment)
        self.assertIn(AUDIT_EMPTY_FOUND_SENTENCE, assessment)
        findings_sentence = assessment.split("\n", 1)[1]
        self.assertEqual(findings_sentence, AUDIT_EMPTY_FOUND_SENTENCE)
        self.assertNotIn("neshod", findings_sentence.casefold())
        self.assertIn("Nevyhovuje: 1", results)
        self.assertIn("Zjištění celkem: 0", results)
        self.assertNotIn("Neshody:", results)
        self.assertIn("🟢 Vyhovuje:", summary)
        self.assertIn("🟡 Vyhovuje s doporučením:", summary)
        self.assertIn("🔴 Nevyhovuje:", summary)
        self.assertIn("⚪ Nelze posoudit:", summary)
        self.assertIn("Nevztahuje se:", summary)
        self.assertNotIn("Splněno", summary)
        self.assertNotIn("Nesplněno", summary)
        self.assertNotIn("Částečně", summary)
        self.assertNotIn("Není relevantní", summary)

        for path in (
            protokol_audit_service.generate_for_audit(audit),
            protokol_audit_service.generate_detailed_report_for_audit(audit),
        ):
            content = _odt_content(path)
            section = _between(
                content,
                "Podrobný přehled zjištění",
                "Doporučení vedoucího auditora",
            )
            self.assertNotIn("1. Neshoda", section, msg=path.name)
            self.assertNotIn("1. Pozorování", section, msg=path.name)
            self.assertIn("🔴", content, msg=path.name)
            self.assertIn("🟡", content, msg=path.name)

    def test_recorded_type_stays_independent_and_detailed_report_merges(self) -> None:
        audit = self._create_audit()
        self._set_point(audit.id, "bad", "Rizika jsou řízena.", CONTROL_RESULT_NEVYHOVUJE)
        self._set_point(
            audit.id,
            "rec",
            "Opatření jsou úplná.",
            CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        )
        self._set_point(
            audit.id,
            "yellow_only",
            "Školení je plánováno.",
            CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        )
        finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_POZOROVANI,
            description="Registr rizik není podepsán.",
            recommended_action="Doplnit podpis.",
            due_date=date(2026, 5, 20),
            responsible_person_name="Eva Králová",
            source_area_label="Řízení rizik",
            source_section_label="Dokumentace",
            source_control_point_id="bad",
            source_control_point_label="Rizika jsou řízena.",
        )
        finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_NESHODA,
            description="Nápravné opatření nemá termín.",
            source_area_label="Řízení rizik",
            source_section_label="Opatření",
            source_control_point_id="rec",
            source_control_point_label="Opatření jsou úplná.",
        )
        finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_PRILEZITOST,
            description="Sjednotit označení únikových cest.",
            source_area_label="Řízení rizik",
            source_section_label="Značení",
            source_control_point_id="yellow_only",
            source_control_point_label="Školení je plánováno.",
        )

        protocol = audit_export_context_service.build(audit)
        detailed = audit_export_context_service.build(
            audit,
            config=DETAILED_REPORT_DOCUMENT_CONFIG,
        )
        assessment = protocol.overall_assessment_text()
        results = protocol.results_overview_text()

        self.assertIn(AUDIT_NONCOMPLIANT_SENTENCE, assessment)
        findings_sentence = assessment.split("\n", 1)[1]
        self.assertIn(
            "jedna neshoda, jedno pozorování a jedna příležitost ke zlepšování",
            findings_sentence,
        )
        self.assertNotIn("1 neshod", findings_sentence)
        self.assertIn("Nevyhovuje: 1", results)
        self.assertIn("Vyhovuje s doporučením: 2", results)
        self.assertIn("Zjištění celkem: 3", results)
        self.assertIn("Neshody: 1", results)
        self.assertIn("Pozorování: 1", results)
        self.assertIn("Příležitosti ke zlepšování: 1", results)
        self.assertNotIn("Příležitosti ke zlepšení:", results)

        overview = protocol.findings_overview_text()
        detail = protocol.findings_detail_text()
        self.assertIn("1. Pozorování", overview)
        self.assertIn("Výsledek auditního tvrzení: 🔴 Nevyhovuje", overview)
        self.assertIn("Řídicí proces: Řízení rizik", overview)
        self.assertIn("Oblast ověření: Dokumentace", overview)
        self.assertIn("Auditní tvrzení: Rizika jsou řízena.", overview)
        self.assertNotIn("Termín:", overview)
        self.assertIn("2. Neshoda", detail)
        self.assertIn(
            "Výsledek auditního tvrzení: 🟡 Vyhovuje s doporučením",
            detail,
        )
        self.assertIn("Termín: 20.05.2026", detail)
        self.assertIn("3. Příležitost ke zlepšování", detail)

        merged = detailed.findings_overview_text()
        self.assertIn("Termín: 20.05.2026", merged)
        self.assertIn("Doporučení: Doplnit podpis.", merged)
        self.assertIn("Stav: Otevřené", merged)
        self.assertEqual(merged.count("Registr rizik není podepsán."), 1)

        protocol_xml = _odt_content(protokol_audit_service.generate_for_audit(audit))
        detailed_xml = _odt_content(
            protokol_audit_service.generate_detailed_report_for_audit(audit)
        )
        self.assertIn("Detail zjištění", protocol_xml)
        self.assertNotIn("Detail zjištění", detailed_xml)
        detailed_section = _between(
            detailed_xml,
            "Podrobný přehled zjištění",
            "Doporučení vedoucího auditora",
        )
        self.assertEqual(detailed_section.count("Registr rizik není podepsán."), 1)
        self.assertEqual(detailed_section.count("1. Pozorování"), 1)
        self.assertEqual(detailed_section.count("2. Neshoda"), 1)
        self.assertIn("CELKOVÉ HODNOCENÍ", detailed_xml)
        self.assertIn("Přehled výsledků", detailed_xml)
        self.assertIn("Přijatá opatření / úkoly", detailed_xml)
        self.assertNotIn("Není relevantní", detailed_xml)
        self.assertNotIn("Nesplněno", detailed_xml)
        self.assertNotIn("Částečně splněno", detailed_xml)

    def test_empty_optional_finding_fields_are_omitted(self) -> None:
        audit = self._create_audit()
        finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_NESHODA,
            description="Chybí záznam o přezkoumání.",
            source_area_label="Řízení rizik",
        )
        text = audit_export_context_service.build(
            audit,
            config=DETAILED_REPORT_DOCUMENT_CONFIG,
        ).findings_overview_text()
        self.assertIn("1. Neshoda", text)
        self.assertIn("Řídicí proces: Řízení rizik", text)
        self.assertIn("Popis: Chybí záznam o přezkoumání.", text)
        self.assertIn("Stav: Otevřené", text)
        self.assertNotIn("Oblast ověření:", text)
        self.assertNotIn("Auditní tvrzení:", text)
        self.assertNotIn("Výsledek auditního tvrzení:", text)
        self.assertNotIn("Doporučení:", text)
        self.assertNotIn("Termín:", text)
        self.assertNotIn("Odpovědná osoba:", text)


if __name__ == "__main__":
    unittest.main()
