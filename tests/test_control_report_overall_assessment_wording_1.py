"""Souvislé celkové hodnocení prověrky a auditu: čeština, oblasti, úkoly."""

from __future__ import annotations

import unittest
from datetime import date
from types import SimpleNamespace

from core.shared.constants import (
    FINDING_TYPE_NEDOSTATEK,
    FINDING_TYPE_NESHODA,
    FINDING_TYPE_POZOROVANI,
    FINDING_TYPE_PRILEZITOST,
    FINDING_TYPE_ZAVADA,
    FINDING_TYPE_ZJISTENI,
)
from core.shared.sluzby.control_activity_statistics_service import ratings_not_assessable
from core.shared.sluzby.control_report_findings_summary import (
    count_recorded_recommendations,
    format_audit_evidence_sentence,
    format_finding_areas_sentence,
    format_findings_overview_lines,
    format_inspection_evidence_sentence,
    format_recorded_recommendations_sentence,
)
from core.shared.sluzby.control_report_language import (
    AUDIT_EMPTY_FOUND_SENTENCE,
    AUDIT_NO_SERIOUS_RESERVE_SENTENCE,
    INSPECTION_EMPTY_FOUND_SENTENCE,
    INSPECTION_NO_SERIOUS_DEFECT_SENTENCE,
    OVERALL_NOT_ASSESSABLE_SENTENCE,
    compose_overall_assessment,
    format_overall_outcome_sentence,
)
from core.shared.sluzby.control_report_task_deadlines import (
    format_linked_tasks_assessment_sentence,
    format_linked_tasks_overview_lines,
    summarize_linked_task_deadlines,
)
from moduly.audity.constants import AUDIT_FINDING_REPORT_TYPE_ORDER
from moduly.proverky.constants import INSPECTION_FINDING_REPORT_TYPE_ORDER
from moduly.ukoly.constants import (
    TASK_STATUS_ACTIVE,
    TASK_STATUS_CANCELED,
    TASK_STATUS_CLOSED,
    TASK_STATUS_WAITING_CHECK,
)


def _finding(finding_type: str, *, area: str = "", recommendation: str = ""):
    return SimpleNamespace(
        finding_type=finding_type,
        source_area_label=area,
        recommended_action=recommendation,
        task_id=None,
        id=1,
    )


def _task(task_id: int, status: str, *, due=None, check_due=None):
    return SimpleNamespace(
        id=task_id,
        computed_status=status,
        due_date=due,
        check_due_date=check_due,
    )


class OverallAssessmentWording1TestCase(unittest.TestCase):
    def test_requested_finding_sentences(self) -> None:
        cases = (
            (
                [_finding(FINDING_TYPE_ZJISTENI), _finding(FINDING_TYPE_ZJISTENI)],
                "V průběhu prověrky byla zaznamenána dvě zjištění.",
                format_inspection_evidence_sentence,
                INSPECTION_FINDING_REPORT_TYPE_ORDER,
            ),
            (
                [_finding(FINDING_TYPE_ZAVADA)] * 3,
                "V průběhu prověrky byly zjištěny tři závady.",
                format_inspection_evidence_sentence,
                INSPECTION_FINDING_REPORT_TYPE_ORDER,
            ),
            (
                [_finding(FINDING_TYPE_ZAVADA)]
                + [_finding(FINDING_TYPE_ZJISTENI)] * 2,
                "V průběhu prověrky byla zaznamenána jedna závada a dvě další zjištění.",
                format_inspection_evidence_sentence,
                INSPECTION_FINDING_REPORT_TYPE_ORDER,
            ),
            (
                [_finding(FINDING_TYPE_ZAVADA)] + [_finding(FINDING_TYPE_NEDOSTATEK)] * 2,
                "V průběhu prověrky byla zaznamenána jedna závada a dva nedostatky.",
                format_inspection_evidence_sentence,
                INSPECTION_FINDING_REPORT_TYPE_ORDER,
            ),
            (
                [_finding(FINDING_TYPE_NESHODA)] * 3,
                "V průběhu auditu byly zaznamenány tři neshody.",
                format_audit_evidence_sentence,
                AUDIT_FINDING_REPORT_TYPE_ORDER,
            ),
        )
        for findings, expected, formatter, order in cases:
            self.assertEqual(expected, formatter(findings, order))
            self.assertNotIn("z toho", expected)

        self.assertEqual(
            "V průběhu prověrky nebyla zaznamenána žádná zjištění.",
            INSPECTION_EMPTY_FOUND_SENTENCE,
        )
        self.assertEqual(
            format_inspection_evidence_sentence([], INSPECTION_FINDING_REPORT_TYPE_ORDER),
            INSPECTION_EMPTY_FOUND_SENTENCE,
        )
        self.assertEqual(
            format_audit_evidence_sentence([], AUDIT_FINDING_REPORT_TYPE_ORDER),
            AUDIT_EMPTY_FOUND_SENTENCE,
        )

    def test_counts_one_to_nine_are_words_and_larger_stay_digits(self) -> None:
        words = {
            1: "jedna závada",
            2: "dvě závady",
            3: "tři závady",
            4: "čtyři závady",
            5: "pět závad",
            9: "devět závad",
        }
        verbs = {
            1: "byla zjištěna",
            2: "byly zjištěny",
            3: "byly zjištěny",
            4: "byly zjištěny",
            5: "bylo zjištěno",
            9: "bylo zjištěno",
        }
        for count, fragment in words.items():
            sentence = format_inspection_evidence_sentence(
                [_finding(FINDING_TYPE_ZAVADA)] * count,
                INSPECTION_FINDING_REPORT_TYPE_ORDER,
            )
            self.assertIn(verbs[count], sentence)
            self.assertIn(fragment, sentence)
            self.assertNotIn(f"{count} závad", sentence)

        for count, fragment in ((10, "10 závad"), (21, "21 závad"), (22, "22 závad")):
            sentence = format_inspection_evidence_sentence(
                [_finding(FINDING_TYPE_ZAVADA)] * count,
                INSPECTION_FINDING_REPORT_TYPE_ORDER,
            )
            self.assertIn("bylo zjištěno", sentence)
            self.assertIn(fragment, sentence)
            self.assertNotIn("závada.", sentence)

        neuter = format_inspection_evidence_sentence(
            [_finding(FINDING_TYPE_ZJISTENI)] * 2,
            INSPECTION_FINDING_REPORT_TYPE_ORDER,
        )
        self.assertIn("dvě zjištění", neuter)
        self.assertNotIn("dva zjištění", neuter)
        masculine = format_inspection_evidence_sentence(
            [_finding(FINDING_TYPE_NEDOSTATEK)],
            INSPECTION_FINDING_REPORT_TYPE_ORDER,
        )
        self.assertEqual(
            "V průběhu prověrky byl zaznamenán jeden nedostatek.",
            masculine,
        )

    def test_overview_keeps_digits(self) -> None:
        lines = format_findings_overview_lines(
            [_finding(FINDING_TYPE_ZAVADA)] * 2,
            INSPECTION_FINDING_REPORT_TYPE_ORDER,
        )
        self.assertEqual(["Zjištění celkem: 2", "Závady: 2"], lines)

    def test_areas_use_recorded_names_without_declension(self) -> None:
        one = format_finding_areas_sentence(
            [_finding(FINDING_TYPE_ZAVADA, area="Bezpečnost pracovního prostředí")]
        )
        self.assertEqual(
            "Zjištění se týkají následující oblasti: Bezpečnost pracovního prostředí.",
            one,
        )
        several = format_finding_areas_sentence(
            [
                _finding(FINDING_TYPE_ZAVADA, area="Bezpečnost pracovního prostředí"),
                _finding(FINDING_TYPE_NEDOSTATEK, area="Organizace prevence rizik"),
                _finding(FINDING_TYPE_ZJISTENI, area="Bezpečnost pracovního prostředí"),
                _finding(FINDING_TYPE_ZJISTENI, area="  "),
            ]
        )
        self.assertEqual(
            "Zjištění se týkají následujících oblastí: "
            "Bezpečnost pracovního prostředí, Organizace prevence rizik.",
            several,
        )
        self.assertEqual("", format_finding_areas_sentence([_finding(FINDING_TYPE_ZAVADA)]))

    def test_outcome_does_not_praise_unassessed_points_and_skips_system_failure(self) -> None:
        favorable = format_overall_outcome_sentence(
            domain="inspection",
            ratings_nevyhovuje=0,
            ratings_vyhovuje=4,
            ratings_vyhovuje_s_doporucenim=0,
            ratings_nehodnoceno=0,
            ratings_nelze_posoudit=0,
            not_assessable=False,
        )
        self.assertEqual(INSPECTION_NO_SERIOUS_DEFECT_SENTENCE, favorable)

        blocked = format_overall_outcome_sentence(
            domain="inspection",
            ratings_nevyhovuje=0,
            ratings_vyhovuje=1,
            ratings_vyhovuje_s_doporucenim=0,
            ratings_nehodnoceno=2,
            ratings_nelze_posoudit=1,
            not_assessable=False,
        )
        self.assertIn("nelze uzavřít jako vyhovující", blocked)
        self.assertNotIn("neprokázala závažné nedostatky", blocked)

        impossible = format_overall_outcome_sentence(
            domain="audit",
            ratings_nevyhovuje=0,
            ratings_vyhovuje=0,
            ratings_vyhovuje_s_doporucenim=0,
            ratings_nehodnoceno=0,
            ratings_nelze_posoudit=3,
            not_assessable=False,
        )
        self.assertIn("nepodařilo posoudit", impossible)
        self.assertNotEqual(AUDIT_NO_SERIOUS_RESERVE_SENTENCE, impossible)

        text = compose_overall_assessment(
            format_overall_outcome_sentence(
                domain="inspection",
                ratings_nevyhovuje=5,
                ratings_vyhovuje=1,
                ratings_vyhovuje_s_doporucenim=0,
                ratings_nehodnoceno=0,
                ratings_nelze_posoudit=0,
                not_assessable=False,
            ),
            INSPECTION_EMPTY_FOUND_SENTENCE,
        )
        self.assertNotIn("systémové selhání", text)
        self.assertIn("byly zjištěny nedostatky vyžadující nápravu", text)
        self.assertTrue(ratings_not_assessable(0, 0, 0, 1))
        self.assertFalse(ratings_not_assessable(1, 0, 0, 1))
        self.assertEqual(
            OVERALL_NOT_ASSESSABLE_SENTENCE,
            format_overall_outcome_sentence(
                domain="audit",
                ratings_nevyhovuje=0,
                ratings_vyhovuje=0,
                ratings_vyhovuje_s_doporucenim=0,
                ratings_nehodnoceno=0,
                ratings_nelze_posoudit=0,
                not_assessable=True,
            ),
        )

    def test_recommendations_stay_distinct_from_tasks(self) -> None:
        findings = [
            _finding(FINDING_TYPE_ZAVADA, recommendation="Doplnit kryt."),
            _finding(FINDING_TYPE_ZAVADA, recommendation=""),
        ]
        self.assertEqual(1, count_recorded_recommendations(findings))
        sentence = format_recorded_recommendations_sentence(1)
        self.assertEqual(
            "U jednoho zjištění je evidováno doporučení.",
            sentence,
        )
        self.assertIn("10", format_recorded_recommendations_sentence(10))
        self.assertEqual("", format_recorded_recommendations_sentence(0))

        summary = summarize_linked_task_deadlines(
            [SimpleNamespace(id=1, task_id=None)],
            {},
            log_missing=False,
        )
        tasks = format_linked_tasks_assessment_sentence(summary)
        self.assertIn("nejsou evidovány žádné navazující úkoly", tasks)
        self.assertNotIn("nápravn", tasks)

    def test_task_states_deadlines_and_cancelled_are_not_completed(self) -> None:
        open_due = summarize_linked_task_deadlines(
            [SimpleNamespace(id=1, task_id=1)],
            {1: _task(1, TASK_STATUS_ACTIVE, due=date(2026, 11, 15))},
            log_missing=False,
        )
        due_sentence = format_linked_tasks_assessment_sentence(open_due)
        self.assertEqual(
            "Je evidován jeden otevřený navazující úkol s termínem splnění "
            "15. 11. 2026.",
            due_sentence,
        )
        self.assertEqual(
            ["Otevřené úkoly: 1", "Nejzazší evidovaný termín: 15. 11. 2026"],
            format_linked_tasks_overview_lines(open_due),
        )

        missing_due = summarize_linked_task_deadlines(
            [SimpleNamespace(id=1, task_id=1), SimpleNamespace(id=2, task_id=2)],
            {
                1: _task(1, TASK_STATUS_ACTIVE, due=date(2026, 11, 15)),
                2: _task(2, TASK_STATUS_WAITING_CHECK, due=date(2026, 1, 1)),
            },
            log_missing=False,
        )
        missing_sentence = format_linked_tasks_assessment_sentence(missing_due)
        self.assertIn("U jednoho z nich není stanoven termín.", missing_sentence)
        self.assertNotIn("2026", missing_sentence)
        self.assertNotIn("odpověd", missing_sentence.casefold())

        terminal = summarize_linked_task_deadlines(
            [SimpleNamespace(id=1, task_id=1), SimpleNamespace(id=2, task_id=2)],
            {
                1: _task(1, TASK_STATUS_CLOSED),
                2: _task(2, TASK_STATUS_CANCELED),
            },
            log_missing=False,
        )
        terminal_sentence = format_linked_tasks_assessment_sentence(terminal)
        self.assertIn("jeden ukončený navazující úkol", terminal_sentence)
        self.assertIn("jeden zrušený navazující úkol", terminal_sentence)
        self.assertNotIn("splněným opatřením", terminal_sentence)
        several = summarize_linked_task_deadlines(
            [SimpleNamespace(id=1, task_id=1), SimpleNamespace(id=2, task_id=2)],
            {
                1: _task(1, TASK_STATUS_ACTIVE, due=date(2026, 10, 1)),
                2: _task(2, TASK_STATUS_ACTIVE, due=date(2026, 12, 3)),
            },
            log_missing=False,
        )
        several_sentence = format_linked_tasks_assessment_sentence(several)
        self.assertIn("dva otevřené navazující úkoly", several_sentence)
        self.assertIn(
            "Nejzazší evidovaný termín otevřených úkolů je 03. 12. 2026.",
            several_sentence,
        )
        self.assertNotIn("systémové selhání", terminal_sentence)

        observation = format_audit_evidence_sentence(
            [_finding(FINDING_TYPE_POZOROVANI)] * 9,
            AUDIT_FINDING_REPORT_TYPE_ORDER,
        )
        self.assertIn("devět pozorování", observation)
        self.assertIn("bylo zaznamenáno", observation)
