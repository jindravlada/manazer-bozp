"""Gramaticky správné klauzule o zjištěných položkách ženského rodu.

Určeno pro reporty kontrol (prověrky, audity). Bez Qt.
Používá `czech_count_form` a `format_czech_count`.
"""

from collections.abc import Sequence

from core.utils.czech_count import CzechCountForm, czech_count_form, format_czech_count

_FEMININE_FOUND_VERBS = {
    CzechCountForm.ONE: "byla zjištěna",
    CzechCountForm.FEW: "byly zjištěny",
    CzechCountForm.MANY: "bylo zjištěno",
}

ZAVADA_FORMS = {
    "one": "závada",
    "few": "závady",
    "many": "závad",
}

NESHODA_FORMS = {
    "one": "neshoda",
    "few": "neshody",
    "many": "neshod",
}

PRILEZITOST_FORMS = {
    "one": "příležitost ke zlepšení",
    "few": "příležitosti ke zlepšení",
    "many": "příležitostí ke zlepšení",
}

INSPECTION_EMPTY_FOUND_SENTENCE = (
    "V průběhu prověrky nebyla zaznamenána žádná zjištění."
)
AUDIT_EMPTY_FOUND_SENTENCE = (
    "V průběhu auditu nebyla zaznamenána žádná zjištění."
)

INSPECTION_NONCOMPLIANT_POINTS_SENTENCE = (
    "Prověrkou BOZP byly zjištěny nedostatky vyžadující nápravu "
    "na kontrolovaném pracovišti."
)
INSPECTION_RECOMMENDATION_STATE_SENTENCE = (
    "Prověrka BOZP potvrdila obecně vyhovující stav s doporučeními ke zlepšení."
)
INSPECTION_NO_SERIOUS_DEFECT_SENTENCE = (
    "Prověrka BOZP neprokázala závažné nedostatky na kontrolovaném pracovišti."
)
AUDIT_NONCOMPLIANT_SENTENCE = (
    "V průběhu auditu byly zjištěny nedostatky v systému řízení vyžadující nápravu."
)
AUDIT_RECOMMENDATION_STATE_SENTENCE = (
    "Systém řízení je funkční s doporučeními ke zlepšení."
)
AUDIT_NO_SERIOUS_RESERVE_SENTENCE = (
    "Systém řízení plní požadavky bez závažných výhrad."
)
OVERALL_NOT_ASSESSABLE_SENTENCE = "Nelze hodnotit."

FINDINGS_OVERVIEW_EMPTY_SENTENCE = (
    "Nejsou evidována žádná zjištění k podrobnému uvedení."
)


def format_feminine_found_clause(
    count: int,
    *,
    one: str,
    few: str,
    many: str,
) -> str:
    """Vrátí klauzuli typu ``bylo zjištěno 5 závad``."""
    form = czech_count_form(count)
    counted = format_czech_count(count, one=one, few=few, many=many)
    return f"{_FEMININE_FOUND_VERBS[form]} {counted}"


def join_found_clauses(clauses: Sequence[str]) -> str:
    """Spojí 1–2 klauzule bez společného přísudku."""
    cleaned = [str(item).strip() for item in clauses if str(item).strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    return f"{cleaned[0]} a {cleaned[1]}"


def _unassessed_reason(
    *,
    subject: str,
    missing: bool,
    impossible: bool,
) -> str:
    if missing and impossible:
        return (
            f"Část {subject} nebyla hodnocena a část se nepodařilo posoudit."
        )
    if missing:
        return f"Část {subject} nebyla hodnocena."
    return f"Část {subject} se nepodařilo posoudit."


def format_overall_outcome_sentence(
    *,
    domain: str,
    ratings_nevyhovuje: int,
    ratings_vyhovuje: int,
    ratings_vyhovuje_s_doporucenim: int,
    ratings_nehodnoceno: int,
    ratings_nelze_posoudit: int,
    not_assessable: bool,
) -> str:
    """První věta celkového hodnocení. Nečte druhy zjištění ani úkoly.

    Příznivý závěr vyžaduje hodnocené vyhovující body. Samotná absence
    výsledku Nevyhovuje při nehodnocených nebo neposouditelných bodech nestačí.
    """
    if domain not in {"inspection", "audit"}:
        raise ValueError("domain musí být inspection nebo audit.")
    if not_assessable:
        return OVERALL_NOT_ASSESSABLE_SENTENCE

    missing = ratings_nehodnoceno > 0
    impossible = ratings_nelze_posoudit > 0
    has_unassessed = missing or impossible
    subject = "kontrolních bodů" if domain == "inspection" else "auditních tvrzení"
    activity = "prověrku" if domain == "inspection" else "audit"

    if ratings_nevyhovuje:
        if domain == "inspection":
            return INSPECTION_NONCOMPLIANT_POINTS_SENTENCE
        return AUDIT_NONCOMPLIANT_SENTENCE

    if ratings_vyhovuje_s_doporucenim and not has_unassessed:
        if domain == "inspection":
            return INSPECTION_RECOMMENDATION_STATE_SENTENCE
        return AUDIT_RECOMMENDATION_STATE_SENTENCE

    if ratings_vyhovuje and not has_unassessed:
        if domain == "inspection":
            return INSPECTION_NO_SERIOUS_DEFECT_SENTENCE
        return AUDIT_NO_SERIOUS_RESERVE_SENTENCE

    if has_unassessed and (ratings_vyhovuje or ratings_vyhovuje_s_doporucenim):
        reason = _unassessed_reason(
            subject=subject,
            missing=missing,
            impossible=impossible,
        )
        if ratings_vyhovuje_s_doporucenim:
            if domain == "inspection":
                lead = (
                    "U hodnocených kontrolních bodů je stav vyhovující "
                    "s doporučeními ke zlepšení."
                )
            else:
                lead = (
                    "U hodnocených auditních tvrzení jsou evidována "
                    "doporučení ke zlepšení."
                )
        elif domain == "inspection":
            lead = "Hodnocené kontrolní body nevykázaly nevyhovující výsledek."
        else:
            lead = "Hodnocená auditní tvrzení nevykázala nevyhovující výsledek."
        return f"{lead} {reason} Proto {activity} nelze uzavřít jako vyhovující."

    if impossible and not missing:
        blocked = (
            "Kontrolní body se nepodařilo posoudit."
            if domain == "inspection"
            else "Auditní tvrzení se nepodařilo posoudit."
        )
    elif missing and impossible:
        blocked = (
            "Kontrolní body nebyly hodnoceny nebo se je nepodařilo posoudit."
            if domain == "inspection"
            else "Auditní tvrzení nebyla hodnocena nebo se je nepodařilo posoudit."
        )
    else:
        blocked = (
            "Kontrolní body nebyly hodnoceny."
            if domain == "inspection"
            else "Auditní tvrzení nebyla hodnocena."
        )
    return f"{blocked} Hodnocení proto nelze uzavřít jako vyhovující."


def compose_overall_assessment(outcome: str, *sentences: str) -> str:
    """Složí celkové hodnocení. Při „Nelze hodnotit.“ další věty nepřipojuje."""
    if outcome == OVERALL_NOT_ASSESSABLE_SENTENCE:
        return outcome
    body = [str(item).strip() for item in sentences if str(item or "").strip()]
    if not body:
        return outcome
    return f"{outcome}\n{' '.join(body)}"


def format_during_found_sentence(
    *,
    during: str,
    clauses: Sequence[str],
    empty: str,
) -> str:
    """Sestaví větu ``Během … {klauzule}.`` nebo vrátí ``empty``."""
    joined = join_found_clauses(clauses)
    if not joined:
        return empty
    return f"{during.strip()} {joined}."
