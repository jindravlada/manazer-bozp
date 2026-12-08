"""Výsledek Nevztahuje se v auditech a prověrkách BOZP."""

import importlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

_TMP = Path(tempfile.mkdtemp())

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.export.control_point_appendix import (
        ControlPointAppendixItem,
        build_detailed_control_points_appendix,
    )
    from core.shared.constants import (
        CONTROL_RESULT_NEKONTROLOVANO,
        CONTROL_RESULT_NELZE_POSOUDIT,
        CONTROL_RESULT_NEVYHOVUJE,
        CONTROL_RESULT_NEVZTAHUJE_SE,
        CONTROL_RESULT_VYHOVUJE,
        CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
        ENTITY_AUDITY,
        ENTITY_PROVERKY,
        NOT_ASSESSABLE_LABEL,
    )
    from core.shared.control_result_display import (
        CONTROL_RESULT_OPTIONS,
        allows_create_finding,
        allows_finding,
    )
    from core.shared.sluzby.control_report_language import (
        INSPECTION_EMPTY_FOUND_SENTENCE,
        INSPECTION_NONCOMPLIANT_POINTS_SENTENCE,
    )
    from core.shared.sluzby.control_activity_statistics_service import (
        control_activity_statistics_service,
    )
    from core.shared.sluzby.control_result_service import (
        ControlPointContext,
        control_result_service,
    )
    from core.shared.sluzby.finding_service import finding_service
    from core.widgets.control_result_selector import ControlResultSelectorWidget
    from moduly.audity.sluzby.audit_annual_export_context_service import (
        audit_annual_export_context_service,
    )
    from moduly.audity.sluzby.audit_export_context_service import AuditExportContext
    from moduly.audity.sluzby.audit_service import audit_service
    from moduly.pravni_pozadavky.sluzby.legal_requirement_process_status_service import (
        PROCESS_INDEX_AUDIT_SCORE_EXCLUDED,
        PROCESS_INDEX_AUDIT_SCORE_POINTS,
        PROCESS_INDEX_INSPECTION_SCORE_EXCLUDED,
        PROCESS_INDEX_INSPECTION_SCORE_POINTS,
        ProcessStatusResultCount,
        legal_requirement_process_status_service,
    )
    from moduly.proverky.sluzby.bozp_annual_export_context_service import (
        bozp_annual_export_context_service,
    )
    from moduly.proverky.sluzby.bozp_inspection_export_context_service import (
        InspectionExportContext,
    )
    from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
    from PySide6.QtWidgets import QApplication, QLabel, QMessageBox


def _context(point_id: str) -> ControlPointContext:
    return ControlPointContext(
        area_id=f"oblast_{point_id}",
        area_label=f"Oblast {point_id}",
        section_id=f"sekce_{point_id}",
        section_label=f"Sekce {point_id}",
        control_point_id=point_id,
        control_point_label=f"Otázka {point_id}",
    )


class NevztahujeSeTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        for inspection in bozp_inspection_service.get_all():
            bozp_inspection_service.delete_inspection(inspection.id)
        for audit in audit_service.get_all():
            audit_service.delete_audit(audit.id)

    def _set(self, entity_type: str, entity_id: int, point_id: str, result: str):
        return control_result_service.set_result(
            entity_type,
            entity_id,
            _context(point_id),
            result=result,
        )

    def _score(self, counts, *, excluded, points):
        return legal_requirement_process_status_service._score_from_result_counts(
            result_counts=counts,
            empty_message=None,
            source_entity_id=1,
            source_entity_date=None,
            source_entity_label="Z-1",
            score_points=points,
            excluded=excluded,
            status_labels={},
            entity_kind_label="Kontrola",
            no_countable_summary="žádné započitatelné hodnocení",
        )

    def test_option_order_and_finding_gate_stay_closed(self) -> None:
        values = [value for value, _label in CONTROL_RESULT_OPTIONS]
        self.assertEqual(
            values,
            [
                CONTROL_RESULT_NEKONTROLOVANO,
                CONTROL_RESULT_VYHOVUJE,
                CONTROL_RESULT_VYHOVUJE_S_DOPORUCENIM,
                CONTROL_RESULT_NEVYHOVUJE,
                CONTROL_RESULT_NELZE_POSOUDIT,
                CONTROL_RESULT_NEVZTAHUJE_SE,
            ],
        )
        self.assertEqual(values[-1] and CONTROL_RESULT_OPTIONS[-1][1], "Nevztahuje se")
        self.assertFalse(allows_finding(CONTROL_RESULT_NEVZTAHUJE_SE))
        self.assertFalse(allows_create_finding(CONTROL_RESULT_NEVZTAHUJE_SE))
        self.assertIn(CONTROL_RESULT_NEVZTAHUJE_SE, PROCESS_INDEX_AUDIT_SCORE_EXCLUDED)
        self.assertIn(
            CONTROL_RESULT_NEVZTAHUJE_SE, PROCESS_INDEX_INSPECTION_SCORE_EXCLUDED
        )
        self.assertNotIn(CONTROL_RESULT_NEVZTAHUJE_SE, PROCESS_INDEX_AUDIT_SCORE_POINTS)
        self.assertNotIn(
            CONTROL_RESULT_NEVZTAHUJE_SE, PROCESS_INDEX_INSPECTION_SCORE_POINTS
        )
        self.assertIn(CONTROL_RESULT_NELZE_POSOUDIT, PROCESS_INDEX_AUDIT_SCORE_EXCLUDED)

    def test_selector_saves_without_note_or_justification_prompt(self) -> None:
        audit = audit_service.create_audit()
        inspection = bozp_inspection_service.create_inspection()
        cases = (
            (ENTITY_AUDITY, audit.id, "audit-q"),
            (ENTITY_PROVERKY, inspection.id, "proverka-q"),
        )
        for entity_type, entity_id, point_id in cases:
            with self.subTest(entity_type=entity_type):
                widget = ControlResultSelectorWidget()
                widget.configure(
                    entity_type=entity_type,
                    entity_id=entity_id,
                    context=_context(point_id),
                    must_be_saved_message="Záznam je nutné nejdříve uložit.",
                )
                self.assertEqual(widget._note_label.text(), "Poznámka:")
                self.assertEqual(widget._note_edit.placeholderText(), "nepovinná")
                labels = [
                    child.text()
                    for child in widget.findChildren(QLabel)
                ]
                self.assertFalse(any("odůvod" in text.lower() for text in labels))
                with (
                    patch.object(
                        QMessageBox,
                        "information",
                        side_effect=AssertionError("výzva"),
                    ),
                    patch.object(
                        QMessageBox,
                        "question",
                        side_effect=AssertionError("výzva"),
                    ),
                    patch.object(
                        QMessageBox,
                        "warning",
                        side_effect=AssertionError("výzva"),
                    ),
                ):
                    widget._radios[CONTROL_RESULT_NEVZTAHUJE_SE].setChecked(True)
                self.assertEqual(widget._note_label.text(), "Poznámka:")
                self.assertEqual(widget._note_edit.text(), "")
                row = control_result_service.get_for_control_point(
                    entity_type,
                    entity_id,
                    _context(point_id),
                )
                self.assertIsNotNone(row)
                self.assertEqual(row.result, CONTROL_RESULT_NEVZTAHUJE_SE)
                self.assertEqual(row.note, "")
                self.assertEqual(
                    finding_service.get_for_entity(entity_type, entity_id),
                    [],
                )

    def test_mix_keeps_existing_results_in_denominator_and_index(self) -> None:
        audit = audit_service.create_audit()
        inspection = bozp_inspection_service.create_inspection()
        for entity_type, entity_id in (
            (ENTITY_AUDITY, audit.id),
            (ENTITY_PROVERKY, inspection.id),
        ):
            self._set(entity_type, entity_id, "v", CONTROL_RESULT_VYHOVUJE)
            self._set(entity_type, entity_id, "n", CONTROL_RESULT_NEVYHOVUJE)
            self._set(entity_type, entity_id, "l", CONTROL_RESULT_NELZE_POSOUDIT)
            self._set(entity_type, entity_id, "o", CONTROL_RESULT_NEKONTROLOVANO)
            stats = control_activity_statistics_service.compute(entity_type, entity_id)
            self.assertEqual(stats.control_points_checked, 3)
            self.assertEqual(stats.ratings_vyhovuje, 1)
            self.assertEqual(stats.ratings_nevyhovuje, 1)
            self.assertEqual(stats.ratings_netyka_se, 1)
            self.assertEqual(stats.ratings_nehodnoceno, 1)
            self.assertEqual(stats.ratings_nevztahuje_se, 0)
            self.assertFalse(stats.not_assessable())
            self.assertIn("Počet hodnocení Netýká se: 1", stats.format_text())

        audit_before = audit_annual_export_context_service._compute_metrics(2026, [audit])
        audit_weight_before = (
            audit_annual_export_context_service._compute_severity_assessment(
                [audit], audit_before, []
            ).weighted_score
        )
        inspection_before = bozp_annual_export_context_service._compute_metrics(
            2026, [inspection]
        )
        inspection_weight_before = (
            bozp_annual_export_context_service._compute_severity_assessment(
                [inspection], inspection_before, []
            ).weighted_score
        )
        self._set(ENTITY_AUDITY, audit.id, "x1", CONTROL_RESULT_NEVZTAHUJE_SE)
        self._set(ENTITY_AUDITY, audit.id, "x2", CONTROL_RESULT_NEVZTAHUJE_SE)
        self._set(ENTITY_PROVERKY, inspection.id, "x1", CONTROL_RESULT_NEVZTAHUJE_SE)
        self._set(ENTITY_PROVERKY, inspection.id, "x2", CONTROL_RESULT_NEVZTAHUJE_SE)
        for entity_type, entity_id in (
            (ENTITY_AUDITY, audit.id),
            (ENTITY_PROVERKY, inspection.id),
        ):
            stats = control_activity_statistics_service.compute(entity_type, entity_id)
            self.assertEqual(stats.ratings_nevztahuje_se, 2)
            self.assertEqual(stats.control_points_checked, 5)
            self.assertEqual(stats.areas_checked, 5)
            self.assertIn(
                "Počet kontrolovaných bodů / tvrzení: 5",
                stats.format_text(),
            )
            self.assertIn(
                "Počet hodnocení Nevztahuje se: 2",
                stats.format_text(),
            )

        audit_metrics = audit_annual_export_context_service._compute_metrics(
            2026, [audit]
        )
        self.assertEqual(audit_metrics.control_points_count, 6)
        self.assertEqual(audit_metrics.scoring_points_count(), 4)
        self.assertEqual(audit_metrics.ratings_nevyhovuje, 1)
        self.assertEqual(audit_metrics.ratings_nevztahuje_se, 2)
        self.assertFalse(audit_metrics.not_assessable())
        audit_severity = audit_annual_export_context_service._compute_severity_assessment(
            [audit], audit_metrics, []
        )
        self.assertEqual(audit_severity.weighted_score, audit_weight_before)
        self.assertGreater(audit_weight_before, 0)
        self.assertEqual(audit_severity.noncompliance_share_value(), "25.00")
        self.assertIn("Nevztahuje se: 2", audit_metrics.to_lines())

        inspection_metrics = bozp_annual_export_context_service._compute_metrics(
            2026, [inspection]
        )
        self.assertEqual(inspection_metrics.control_points_count, 5)
        self.assertEqual(inspection_metrics.scoring_points_count(), 3)
        self.assertEqual(inspection_metrics.ratings_nevztahuje_se, 2)
        inspection_severity = (
            bozp_annual_export_context_service._compute_severity_assessment(
                [inspection], inspection_metrics, []
            )
        )
        self.assertEqual(inspection_severity.weighted_score, inspection_weight_before)
        self.assertEqual(inspection_severity.noncompliance_share_value(), "33.33")

        audit_text = AuditExportContext(audit=audit)
        self.assertEqual(audit_text.overall_rating_label(), "🔴 Nevyhovující")
        self.assertIn("Auditních tvrzení: 5", audit_text.results_overview_text())
        self.assertIn("Počet auditních tvrzení: 5", audit_text.executive_summary_text())
        self.assertIn("Celkem auditních tvrzení: 5", audit_text.appendix_assertions_summary_text())
        self.assertIn("Nevztahuje se: 2", audit_text.results_overview_text())
        self.assertIn("Nelze posoudit: 1", audit_text.results_overview_text())
        self.assertIn("Nevztahuje se: 2", audit_text.appendix_assertions_summary_text())
        self.assertIn(
            "⚪ Nelze posoudit: 1",
            audit_text.appendix_assertions_summary_text(),
        )
        inspection_text = InspectionExportContext(inspection=inspection)
        inspection_assessment = inspection_text.overall_assessment_text()
        self.assertIn(INSPECTION_NONCOMPLIANT_POINTS_SENTENCE, inspection_assessment)
        self.assertIn(INSPECTION_EMPTY_FOUND_SENTENCE, inspection_assessment)
        self.assertIn("Kontrolních bodů: 5", inspection_text.results_overview_text())
        self.assertIn("Nevztahuje se: 2", inspection_text.results_overview_text())
        self.assertIn("Počet kontrolních bodů: 5", "\n".join(inspection_metrics.to_lines()))
        self.assertIn("Počet auditních tvrzení: 6", "\n".join(audit_metrics.to_lines()))

        counts = (
            ProcessStatusResultCount(CONTROL_RESULT_VYHOVUJE, "Vyhovuje", 1),
            ProcessStatusResultCount(CONTROL_RESULT_NEVYHOVUJE, "Nevyhovuje", 1),
            ProcessStatusResultCount(CONTROL_RESULT_NELZE_POSOUDIT, "Nelze posoudit", 1),
            ProcessStatusResultCount(CONTROL_RESULT_NEVZTAHUJE_SE, "Nevztahuje se", 2),
        )
        for excluded, points in (
            (PROCESS_INDEX_AUDIT_SCORE_EXCLUDED, PROCESS_INDEX_AUDIT_SCORE_POINTS),
            (
                PROCESS_INDEX_INSPECTION_SCORE_EXCLUDED,
                PROCESS_INDEX_INSPECTION_SCORE_POINTS,
            ),
        ):
            score, detail = self._score(counts, excluded=excluded, points=points)
            self.assertEqual(score, 50.0)
            self.assertEqual(detail.countable_count, 2)
            self.assertNotIn(NOT_ASSESSABLE_LABEL, detail.calculation_summary)

    def test_only_nevztahuje_se_is_not_assessable(self) -> None:
        audit = audit_service.create_audit()
        inspection = bozp_inspection_service.create_inspection()
        for entity_type, entity_id in (
            (ENTITY_AUDITY, audit.id),
            (ENTITY_PROVERKY, inspection.id),
        ):
            self._set(entity_type, entity_id, "a", CONTROL_RESULT_NEVZTAHUJE_SE)
            self._set(entity_type, entity_id, "b", CONTROL_RESULT_NEVZTAHUJE_SE)
            stats = control_activity_statistics_service.compute(entity_type, entity_id)
            self.assertEqual(stats.control_points_checked, 2)
            self.assertEqual(stats.areas_checked, 2)
            self.assertEqual(stats.ratings_nehodnoceno, 0)
            self.assertEqual(stats.ratings_nevztahuje_se, 2)
            self.assertTrue(stats.not_assessable())

        audit_context = AuditExportContext(audit=audit)
        self.assertEqual(audit_context.overall_rating_label(), NOT_ASSESSABLE_LABEL)
        self.assertEqual(audit_context.overall_assessment_text(), "Nelze hodnotit.")
        self.assertNotIn("plní požadavky", audit_context.overall_assessment_text())
        inspection_context = InspectionExportContext(inspection=inspection)
        self.assertEqual(inspection_context.overall_assessment_text(), "Nelze hodnotit.")
        self.assertNotIn("neprokázala závažné", inspection_context.overall_assessment_text())
        self.assertIn("Auditních tvrzení: 2", audit_context.results_overview_text())
        self.assertIn("Kontrolních bodů: 2", inspection_context.results_overview_text())

        audit_metrics = audit_annual_export_context_service._compute_metrics(
            2026, [audit]
        )
        audit_severity = audit_annual_export_context_service._compute_severity_assessment(
            [audit], audit_metrics, []
        )
        self.assertEqual(audit_metrics.control_points_count, 2)
        self.assertEqual(audit_metrics.scoring_points_count(), 0)
        self.assertEqual(audit_severity.weighted_score, 0)
        self.assertEqual(audit_severity.noncompliance_share_value(), NOT_ASSESSABLE_LABEL)
        self.assertNotEqual(audit_severity.noncompliance_share_value(), "0.00")
        with patch.object(
            audit_annual_export_context_service,
            "_comparison_summary_for_methodology",
            return_value="",
        ):
            rating = audit_annual_export_context_service._determine_overall_rating(
                audit_metrics,
                audit_severity,
                MagicMock(),
                MagicMock(),
            )
        self.assertEqual(rating.headline, NOT_ASSESSABLE_LABEL)
        self.assertNotIn("zelené", rating.headline)

        inspection_metrics = bozp_annual_export_context_service._compute_metrics(
            2026, [inspection]
        )
        inspection_severity = (
            bozp_annual_export_context_service._compute_severity_assessment(
                [inspection], inspection_metrics, []
            )
        )
        self.assertEqual(inspection_metrics.control_points_count, 2)
        self.assertEqual(inspection_metrics.scoring_points_count(), 0)
        self.assertEqual(
            inspection_severity.noncompliance_share_text(),
            NOT_ASSESSABLE_LABEL,
        )
        self.assertEqual(inspection_severity.weighted_score, 0)
        self.assertIsNone(inspection_severity.score_per_100_control_points)
        with patch.object(
            bozp_annual_export_context_service,
            "_comparison_summary_for_methodology",
            return_value="",
        ):
            inspection_rating = (
                bozp_annual_export_context_service._determine_overall_rating(
                    inspection_metrics,
                    inspection_severity,
                    comparison=MagicMock(),
                    history=MagicMock(),
                )
            )
        self.assertEqual(inspection_rating.headline, NOT_ASSESSABLE_LABEL)

        only_new = (
            ProcessStatusResultCount(CONTROL_RESULT_NEVZTAHUJE_SE, "Nevztahuje se", 2),
        )
        for excluded, points in (
            (PROCESS_INDEX_AUDIT_SCORE_EXCLUDED, PROCESS_INDEX_AUDIT_SCORE_POINTS),
            (
                PROCESS_INDEX_INSPECTION_SCORE_EXCLUDED,
                PROCESS_INDEX_INSPECTION_SCORE_POINTS,
            ),
        ):
            score, detail = self._score(only_new, excluded=excluded, points=points)
            self.assertIsNone(score)
            self.assertEqual(detail.calculation_summary, "Nelze hodnotit.")

        appendix = build_detailed_control_points_appendix(
            [
                ControlPointAppendixItem(
                    area_label="Oblast",
                    control_point_label="Otázka",
                    result=CONTROL_RESULT_NEVZTAHUJE_SE,
                    note="beze změny poznámky",
                )
            ]
        ).plain_text()
        self.assertIn("Nevztahuje se", appendix)
        self.assertIn("beze změny poznámky", appendix)
        self.assertNotIn("Doporučení:", appendix)

    def test_historical_codes_keep_their_calculation(self) -> None:
        audit = audit_service.create_audit()
        inspection = bozp_inspection_service.create_inspection()
        stored = self._set(
            ENTITY_AUDITY, audit.id, "historie", CONTROL_RESULT_NELZE_POSOUDIT
        )
        self._set(ENTITY_AUDITY, audit.id, "ok", CONTROL_RESULT_VYHOVUJE)
        self._set(ENTITY_AUDITY, audit.id, "prazdne", CONTROL_RESULT_NEKONTROLOVANO)
        self._set(ENTITY_PROVERKY, inspection.id, "historie", CONTROL_RESULT_NELZE_POSOUDIT)
        self._set(ENTITY_PROVERKY, inspection.id, "ok", CONTROL_RESULT_VYHOVUJE)
        self._set(
            ENTITY_PROVERKY, inspection.id, "prazdne", CONTROL_RESULT_NEKONTROLOVANO
        )

        reloaded = control_result_service.get_for_control_point(
            ENTITY_AUDITY, audit.id, _context("historie")
        )
        self.assertEqual(reloaded.id, stored.id)
        self.assertEqual(reloaded.result, CONTROL_RESULT_NELZE_POSOUDIT)

        for entity_type, entity_id in (
            (ENTITY_AUDITY, audit.id),
            (ENTITY_PROVERKY, inspection.id),
        ):
            stats = control_activity_statistics_service.compute(entity_type, entity_id)
            self.assertEqual(stats.control_points_checked, 2)
            self.assertEqual(stats.ratings_vyhovuje, 1)
            self.assertEqual(stats.ratings_netyka_se, 1)
            self.assertEqual(stats.ratings_nehodnoceno, 1)
            self.assertEqual(stats.ratings_nevztahuje_se, 0)
            self.assertFalse(stats.not_assessable())

        audit_context = AuditExportContext(audit=audit)
        self.assertEqual(audit_context.overall_rating_label(), "🟢 Vyhovující")
        self.assertNotIn("plní požadavky", audit_context.overall_assessment_text())
        self.assertIn(
            "nelze uzavřít jako vyhovující",
            audit_context.overall_assessment_text(),
        )
        self.assertEqual(audit_context.overall_rating_label(), "🟢 Vyhovující")
        inspection_context = InspectionExportContext(inspection=inspection)
        self.assertNotIn(
            "neprokázala závažné nedostatky",
            inspection_context.overall_assessment_text(),
        )
        self.assertIn(
            "nelze uzavřít jako vyhovující",
            inspection_context.overall_assessment_text(),
        )

        audit_metrics = audit_annual_export_context_service._compute_metrics(
            2026, [audit]
        )
        self.assertEqual(audit_metrics.control_points_count, 3)
        self.assertEqual(audit_metrics.ratings_nevztahuje_se, 0)
        audit_severity = audit_annual_export_context_service._compute_severity_assessment(
            [audit], audit_metrics, []
        )
        self.assertEqual(audit_severity.noncompliance_share_value(), "0.00")
        self.assertFalse(audit_severity.not_assessable)
        with patch.object(
            audit_annual_export_context_service,
            "_comparison_summary_for_methodology",
            return_value="",
        ):
            rating = audit_annual_export_context_service._determine_overall_rating(
                audit_metrics,
                audit_severity,
                MagicMock(),
                MagicMock(),
            )
        self.assertEqual(rating.level, "green")

        only_old = (
            ProcessStatusResultCount(CONTROL_RESULT_VYHOVUJE, "Vyhovuje", 1),
            ProcessStatusResultCount(CONTROL_RESULT_NELZE_POSOUDIT, "Nelze posoudit", 2),
            ProcessStatusResultCount(CONTROL_RESULT_NEKONTROLOVANO, "Nekontrolováno", 3),
        )
        score, detail = self._score(
            only_old,
            excluded=PROCESS_INDEX_AUDIT_SCORE_EXCLUDED,
            points=PROCESS_INDEX_AUDIT_SCORE_POINTS,
        )
        self.assertEqual(score, 100.0)
        self.assertNotEqual(detail.calculation_summary, "Nelze hodnotit.")
        self.assertIn("100.0", detail.calculation_summary)

        only_nelze = (
            ProcessStatusResultCount(CONTROL_RESULT_NELZE_POSOUDIT, "Nelze posoudit", 2),
            ProcessStatusResultCount(CONTROL_RESULT_NEKONTROLOVANO, "Nekontrolováno", 1),
        )
        empty_score, empty_detail = self._score(
            only_nelze,
            excluded=PROCESS_INDEX_INSPECTION_SCORE_EXCLUDED,
            points=PROCESS_INDEX_INSPECTION_SCORE_POINTS,
        )
        self.assertIsNone(empty_score)
        self.assertEqual(empty_detail.calculation_summary, "žádné započitatelné hodnocení")


if __name__ == "__main__":
    unittest.main()
