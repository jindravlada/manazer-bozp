"""České tvary počítaných podstatných jmen podle číselně zapsaného počtu.

Pravidlo je určené pro reporty: rozhoduje celé číslo, ne poslední číslice.
Bez Qt, databáze a vazby na konkrétní modul.
"""

from enum import Enum


class CzechCountForm(Enum):
    """Tvar podstatného jména podle číselně zapsaného počtu."""

    ONE = "one"
    FEW = "few"
    MANY = "many"


_COUNT_NOT_NONNEGATIVE_INT = "count musí být nezáporné celé číslo."
_FORM_EMPTY = "tvar {name} musí být neprázdný řetězec."


def _require_nonnegative_int(count: object) -> int:
    if isinstance(count, bool) or not isinstance(count, int):
        raise TypeError(_COUNT_NOT_NONNEGATIVE_INT)
    if count < 0:
        raise ValueError(_COUNT_NOT_NONNEGATIVE_INT)
    return count


def _require_form(value: object, *, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(_FORM_EMPTY.format(name=name))
    text = value.strip()
    if not text:
        raise ValueError(_FORM_EMPTY.format(name=name))
    return text


def czech_count_form(count: int) -> CzechCountForm:
    """Vrátí ONE / FEW / MANY pro číselně zapsaný nezáporný počet."""
    value = _require_nonnegative_int(count)
    if value == 1:
        return CzechCountForm.ONE
    if value in (2, 3, 4):
        return CzechCountForm.FEW
    return CzechCountForm.MANY


def format_czech_count(
    count: int,
    *,
    one: str,
    few: str,
    many: str,
) -> str:
    """Spojí počet s ořezaným tvarem slova, např. ``5 příležitostí``."""
    form = czech_count_form(count)
    words = {
        CzechCountForm.ONE: _require_form(one, name="one"),
        CzechCountForm.FEW: _require_form(few, name="few"),
        CzechCountForm.MANY: _require_form(many, name="many"),
    }
    return f"{count} {words[form]}"


_NOMINATIVE_NUMBER_WORDS: dict[int, dict[str, str]] = {
    1: {"f": "jedna", "m": "jeden", "n": "jedno"},
    2: {"f": "dvě", "m": "dva", "n": "dvě"},
    3: {"f": "tři", "m": "tři", "n": "tři"},
    4: {"f": "čtyři", "m": "čtyři", "n": "čtyři"},
    5: {"f": "pět", "m": "pět", "n": "pět"},
    6: {"f": "šest", "m": "šest", "n": "šest"},
    7: {"f": "sedm", "m": "sedm", "n": "sedm"},
    8: {"f": "osm", "m": "osm", "n": "osm"},
    9: {"f": "devět", "m": "devět", "n": "devět"},
}

_GENITIVE_NUMBER_WORDS: dict[int, dict[str, str]] = {
    1: {"f": "jedné", "m": "jednoho", "n": "jednoho"},
    2: {"f": "dvou", "m": "dvou", "n": "dvou"},
    3: {"f": "tří", "m": "tří", "n": "tří"},
    4: {"f": "čtyř", "m": "čtyř", "n": "čtyř"},
    5: {"f": "pěti", "m": "pěti", "n": "pěti"},
    6: {"f": "šesti", "m": "šesti", "n": "šesti"},
    7: {"f": "sedmi", "m": "sedmi", "n": "sedmi"},
    8: {"f": "osmi", "m": "osmi", "n": "osmi"},
    9: {"f": "devíti", "m": "devíti", "n": "devíti"},
}

_GENDERS = frozenset({"f", "m", "n"})


def _require_gender(gender: str) -> str:
    if gender not in _GENDERS:
        raise ValueError("gender musí být f, m nebo n.")
    return gender


def prose_number_word(count: int, *, gender: str, case: str = "nom") -> str:
    """Číslovka jedna až devět slovem; od deseti číslice.

    ``case`` je ``nom`` nebo ``gen``. Rod se uplatní u jedna a dvě.
    """
    value = _require_nonnegative_int(count)
    gender_code = _require_gender(gender)
    if case not in {"nom", "gen"}:
        raise ValueError("case musí být nom nebo gen.")
    if not 1 <= value <= 9:
        return str(value)
    table = _NOMINATIVE_NUMBER_WORDS if case == "nom" else _GENITIVE_NUMBER_WORDS
    return table[value][gender_code]


def format_prose_count(
    count: int,
    *,
    one: str,
    few: str,
    many: str,
    gender: str,
) -> str:
    """Počet v souvislém textu: jedna až devět slovem, od deseti číslicí."""
    form = czech_count_form(count)
    words = {
        CzechCountForm.ONE: _require_form(one, name="one"),
        CzechCountForm.FEW: _require_form(few, name="few"),
        CzechCountForm.MANY: _require_form(many, name="many"),
    }
    number = prose_number_word(count, gender=gender, case="nom")
    return f"{number} {words[form]}"
