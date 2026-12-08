"""Rozpis skutečných Finding podle druhu pro úvod kontrolních zpráv.

Bez Qt. Nečte databázi — pracuje s už načteným seznamem Finding.
Započítává všechny stavy (otevřené, v procesu, vypořádané).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from core.shared.constants import (
    FINDING_TYPE_NEDOSTATEK,
    FINDING_TYPE_NESHODA,
    FINDING_TYPE_PORUSENI_PREDPISU,
    FINDING_TYPE_POZOROVANI,
    FINDING_TYPE_PRILEZITOST,
    FINDING_TYPE_ZAVADA,
    FINDING_TYPE_ZJISTENI,
)
from core.shared.sluzby.control_report_language import (
    AUDIT_EMPTY_FOUND_SENTENCE,
    INSPECTION_EMPTY_FOUND_SENTENCE,
)
from core.utils.czech_count import CzechCountForm, czech_count_form, format_prose_count, prose_number_word

FINDINGS_TOTAL_OVERVIEW_LABEL = "Zjištění celkem"
OTHER_FINDINGS_OVERVIEW_LABEL = "Ostatní zjištění"


@dataclass(frozen=True)
class ProseNoun:
    """Nominativ pro 1 a 2–4, genitiv pro 5 a více. Rod řídí číslovku i přísudek."""

    one: str
    few: str
    many: str
    gender: str


FINDING_TYPE_SENTENCE_FORMS: dict[str, ProseNoun] = {
    FINDING_TYPE_ZAVADA: ProseNoun("závada", "závady", "závad", "f"),
    FINDING_TYPE_NEDOSTATEK: ProseNoun("nedostatek", "nedostatky", "nedostatků", "m"),
    FINDING_TYPE_PORUSENI_PREDPISU: ProseNoun(
        "porušení předpisu",
        "porušení předpisů",
        "porušení předpisů",
        "n",
    ),
    FINDING_TYPE_NESHODA: ProseNoun("neshoda", "neshody", "neshod", "f"),
    FINDING_TYPE_POZOROVANI: ProseNoun("pozorování", "pozorování", "pozorování", "n"),
    FINDING_TYPE_ZJISTENI: ProseNoun("zjištění", "zjištění", "zjištění", "n"),
    FINDING_TYPE_PRILEZITOST: ProseNoun(
        "příležitost ke zlepšení",
        "příležitosti ke zlepšení",
        "příležitostí ke zlepšení",
        "f",
    ),
}

DALSI_ZJISTENI_PROSE = ProseNoun(
    "další zjištění",
    "další zjištění",
    "dalších zjištění",
    "n",
)
OTHER_SENTENCE_PROSE = ProseNoun(
    "ostatní zjištění",
    "ostatní zjištění",
    "ostatních zjištění",
    "n",
)

FINDING_TYPE_OVERVIEW_LABELS: dict[str, str] = {
    FINDING_TYPE_ZAVADA: "Závady",
    FINDING_TYPE_NEDOSTATEK: "Nedostatky",
    FINDING_TYPE_PORUSENI_PREDPISU: "Porušení předpisů",
    FINDING_TYPE_NESHODA: "Neshody",
    FINDING_TYPE_POZOROVANI: "Pozorování",
    FINDING_TYPE_ZJISTENI: "Zjištění",
    FINDING_TYPE_PRILEZITOST: "Příležitosti ke zlepšení",
}

@dataclass(frozen=True)
class FindingsTypeBreakdown:
    """Počty Finding podle doménového pořadí; neznámé druhy v ``other_count``."""

    total: int
    ordered_counts: tuple[tuple[str, int], ...]
    other_count: int

    def parts_sum(self) -> int:
        return sum(count for _code, count in self.ordered_counts) + self.other_count


def finding_type_code(finding) -> str:
    return str(getattr(finding, "finding_type", "") or "").strip()


def count_findings_by_type(
    findings,
    type_order: Sequence[str],
) -> FindingsTypeBreakdown:
    """Spočítá všechny předané Finding; status se nefiltruje."""
    allowed = tuple(code for code in type_order if code in FINDING_TYPE_SENTENCE_FORMS)
    allowed_set = set(allowed)
    counts = {code: 0 for code in allowed}
    other = 0
    total = 0
    for finding in findings:
        total += 1
        code = finding_type_code(finding)
        if code in allowed_set:
            counts[code] += 1
        else:
            other += 1
    ordered = tuple((code, counts[code]) for code in allowed if counts[code] > 0)
    return FindingsTypeBreakdown(
        total=total,
        ordered_counts=ordered,
        other_count=other,
    )


def join_czech_enumerated(parts: Sequence[str]) -> str:
    """Spojí části čárkami a před poslední dá „a“."""
    cleaned = [str(item).strip() for item in parts if str(item).strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    return f"{', '.join(cleaned[:-1])} a {cleaned[-1]}"


def format_findings_overview_lines(
    findings,
    type_order: Sequence[str],
    overview_labels: dict[str, str] | None = None,
) -> list[str]:
    """Řádky Přehledu výsledků: vždy celkem, pak nenulové druhy."""
    labels = overview_labels or FINDING_TYPE_OVERVIEW_LABELS
    breakdown = count_findings_by_type(findings, type_order)
    lines = [f"{FINDINGS_TOTAL_OVERVIEW_LABEL}: {breakdown.total}"]
    for code, count in breakdown.ordered_counts:
        label = labels[code]
        lines.append(f"{label}: {count}")
    if breakdown.other_count:
        lines.append(f"{OTHER_FINDINGS_OVERVIEW_LABEL}: {breakdown.other_count}")
    return lines


def _recorded_verb(gender: str, form: CzechCountForm, *, discovered: bool) -> str:
    if form == CzechCountForm.MANY:
        return "bylo zjištěno" if discovered else "bylo zaznamenáno"
    if form == CzechCountForm.ONE:
        if discovered:
            return "byla zjištěna"
        return {
            "f": "byla zaznamenána",
            "m": "byl zaznamenán",
            "n": "bylo zaznamenáno",
        }[gender]
    if gender == "n":
        return "byla zjištěna" if discovered else "byla zaznamenána"
    return "byly zjištěny" if discovered else "byly zaznamenány"


def _prose_clause(count: int, noun: ProseNoun) -> str:
    return format_prose_count(
        count,
        one=noun.one,
        few=noun.few,
        many=noun.many,
        gender=noun.gender,
    )


def format_evidence_findings_sentence(
    findings,
    *,
    domain_label: str,
    type_order: Sequence[str],
    empty_sentence: str,
    sentence_forms: dict[str, ProseNoun] | None = None,
) -> str:
    """Věta o skutečně uložených druzích, bez opakování celkového počtu.

    Obecný druh Zjištění se při kombinaci s jiným druhem označí jako
    „další zjištění“, je-li v rozpisu až za konkrétnějším druhem.
    """
    forms = sentence_forms or FINDING_TYPE_SENTENCE_FORMS
    breakdown = count_findings_by_type(findings, type_order)
    if breakdown.total == 0:
        return empty_sentence
    items: list[tuple[str, int, ProseNoun]] = [
        (code, count, forms[code]) for code, count in breakdown.ordered_counts
    ]
    if breakdown.other_count:
        items.append(("", breakdown.other_count, OTHER_SENTENCE_PROSE))
    if len(items) > 1:
        items = [
            (
                code,
                count,
                DALSI_ZJISTENI_PROSE
                if code == FINDING_TYPE_ZJISTENI and index > 0
                else noun,
            )
            for index, (code, count, noun) in enumerate(items)
        ]
    clauses = [_prose_clause(count, noun) for _code, count, noun in items]
    first_code, first_count, first_noun = items[0]
    verb = _recorded_verb(
        first_noun.gender,
        czech_count_form(first_count),
        discovered=len(items) == 1 and first_code == FINDING_TYPE_ZAVADA,
    )
    return (
        f"V průběhu {domain_label} {verb} {join_czech_enumerated(clauses)}."
    )


def format_finding_areas_sentence(findings) -> str:
    """Jedinečné neprázdné názvy oblastí v pořadí evidence. Bez skloňování."""
    names: list[str] = []
    seen: set[str] = set()
    for finding in findings:
        name = str(getattr(finding, "source_area_label", "") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name)
    if not names:
        return ""
    listed = ", ".join(names)
    if len(names) == 1:
        return f"Zjištění se týkají následující oblasti: {listed}."
    return f"Zjištění se týkají následujících oblastí: {listed}."


def count_recorded_recommendations(findings) -> int:
    """Počet zjištění s neprázdným textem doporučení. Úkol se nepočítá."""
    total = 0
    for finding in findings:
        if str(getattr(finding, "recommended_action", "") or "").strip():
            total += 1
    return total


def format_recorded_recommendations_sentence(count: int) -> str:
    """Uvede jen evidované doporučení. Nenazývá je nápravným opatřením."""
    if count <= 0:
        return ""
    number = prose_number_word(count, gender="n", case="gen")
    return f"U {number} zjištění je evidováno doporučení."


def format_inspection_evidence_sentence(findings, type_order: Sequence[str]) -> str:
    return format_evidence_findings_sentence(
        findings,
        domain_label="prověrky",
        type_order=type_order,
        empty_sentence=INSPECTION_EMPTY_FOUND_SENTENCE,
    )


# Audit používá název z evidence „Příležitost ke zlepšování“, ne „zlepšení“.
_AUDIT_FINDING_SENTENCE_FORMS = {
    **FINDING_TYPE_SENTENCE_FORMS,
    FINDING_TYPE_PRILEZITOST: ProseNoun(
        "příležitost ke zlepšování",
        "příležitosti ke zlepšování",
        "příležitostí ke zlepšování",
        "f",
    ),
}

AUDIT_FINDING_OVERVIEW_LABELS = {
    **FINDING_TYPE_OVERVIEW_LABELS,
    FINDING_TYPE_PRILEZITOST: "Příležitosti ke zlepšování",
}


def format_audit_evidence_sentence(findings, type_order: Sequence[str]) -> str:
    return format_evidence_findings_sentence(
        findings,
        domain_label="auditu",
        type_order=type_order,
        empty_sentence=AUDIT_EMPTY_FOUND_SENTENCE,
        sentence_forms=_AUDIT_FINDING_SENTENCE_FORMS,
    )
