"""Ztížení společenského uplatnění a úmrtí v důsledku pracovního úrazu.

Případ se do období zařadí podle data prokázání nebo data úmrtí.
Rok vzniku úrazu toto přiřazení neurčuje. Datum po rozhodném dni se
ještě nepočítá. Chybějící datum se nedoplňuje a nepřiřadí se k roku úrazu.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from moduly.statistiky.jadro.dny_dpn import STAV_NEUPLNY, STAV_UPLNY
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nemoci import (
    STAV_ANO,
    STAV_NE,
    STAV_NEZJISTENO,
    STAVY_NASLEDKU,
    VysledekPoctu,
)

DUVOD_NEZJISTENE_ZSU_URAZU = (
    "U části úrazů není ztížení společenského uplatnění zjištěno."
)
DUVOD_ZAZNAM_ZSU_NEZJISTENO = "Stav ztížení společenského uplatnění: nezjištěno."
DUVOD_ZSU_URAZU_BEZ_DATA = (
    "Prokázané ztížení společenského uplatnění nemá datum prokázání."
)
DUVOD_ZSU_URAZU_PO_ROZHODNEM_DNI = (
    "K rozhodnému dni ještě není prokázáno ztížení společenského uplatnění."
)
DUVOD_NEZJISTENE_UMRTI_URAZU = (
    "U části úrazů není úmrtí v důsledku pracovního úrazu zjištěno."
)
DUVOD_ZAZNAM_UMRTI_URAZU_NEZJISTENO = (
    "Stav úmrtí v důsledku pracovního úrazu: nezjištěno."
)
DUVOD_ROZPOR_UMRTI_SMRTELNY = (
    "Smrtelný druh úrazu je v rozporu se stavem úmrtí v důsledku pracovního úrazu."
)
DUVOD_UMRTI_URAZU_BEZ_DATA = (
    "Úmrtí v důsledku pracovního úrazu nemá datum úmrtí."
)
DUVOD_UMRTI_URAZU_PO_ROZHODNEM_DNI = (
    "K rozhodnému dni ještě není doloženo úmrtí v důsledku pracovního úrazu."
)


@dataclass(frozen=True, slots=True)
class NasledkyPracovnihoUrazu:
    """Anonymní následky jednoho úrazu. Datum patří jen ke stavu Ano."""

    zsu_stav: str = STAV_NEZJISTENO
    zsu_datum: date | None = None
    umrti_stav: str = STAV_NEZJISTENO
    umrti_datum: date | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "zsu_stav", _stav(self.zsu_stav, "Stav ztížení"))
        object.__setattr__(self, "umrti_stav", _stav(self.umrti_stav, "Stav úmrtí"))
        _volitelne_datum(self.zsu_datum, "Datum prokázání")
        _volitelne_datum(self.umrti_datum, "Datum úmrtí")
        if self.zsu_stav != STAV_ANO and self.zsu_datum is not None:
            raise ValueError("Datum prokázání lze předat jen při stavu Ano.")
        if self.umrti_stav != STAV_ANO and self.umrti_datum is not None:
            raise ValueError("Datum úmrtí lze předat jen při stavu Ano.")


@dataclass(frozen=True, slots=True)
class UkazateleNasledkuUrazu:
    pocet_zsu: VysledekPoctu
    pocet_umrti: VysledekPoctu


def spocitat_nasledky_urazu(
    nasledky: list[NasledkyPracovnihoUrazu] | tuple[NasledkyPracovnihoUrazu, ...],
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> UkazateleNasledkuUrazu:
    """Spočítá následky, jejichž datum spadá do období a už nastalo."""
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    if any(type(polozka) is not NasledkyPracovnihoUrazu for polozka in nasledky):
        raise TypeError("Následky musí být NasledkyPracovnihoUrazu.")
    return UkazateleNasledkuUrazu(
        pocet_zsu=_pocet(
            nasledky,
            obdobi,
            rozhodny_den,
            stav=lambda polozka: polozka.zsu_stav,
            datum=lambda polozka: polozka.zsu_datum,
            nezjisteno=DUVOD_NEZJISTENE_ZSU_URAZU,
            bez_data=DUVOD_ZSU_URAZU_BEZ_DATA,
            az_pote=DUVOD_ZSU_URAZU_PO_ROZHODNEM_DNI,
        ),
        pocet_umrti=_pocet(
            nasledky,
            obdobi,
            rozhodny_den,
            stav=lambda polozka: polozka.umrti_stav,
            datum=lambda polozka: polozka.umrti_datum,
            nezjisteno=DUVOD_NEZJISTENE_UMRTI_URAZU,
            bez_data=DUVOD_UMRTI_URAZU_BEZ_DATA,
            az_pote=DUVOD_UMRTI_URAZU_PO_ROZHODNEM_DNI,
        ),
    )


def _pocet(
    nasledky: list[NasledkyPracovnihoUrazu] | tuple[NasledkyPracovnihoUrazu, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    *,
    stav,
    datum,
    nezjisteno: str,
    bez_data: str,
    az_pote: str,
) -> VysledekPoctu:
    pocet = 0
    duvody: list[str] = []
    for polozka in nasledky:
        if stav(polozka) == STAV_NE:
            continue
        if stav(polozka) == STAV_NEZJISTENO:
            duvody.append(nezjisteno)
            continue
        den = datum(polozka)
        if den is None:
            duvody.append(bez_data)
            continue
        if den > rozhodny_den:
            duvody.append(az_pote)
            continue
        if obdobi.obsahuje(den):
            pocet += 1
    if duvody:
        return VysledekPoctu(
            hodnota=pocet,
            stav=STAV_NEUPLNY,
            duvod=" ".join(dict.fromkeys(duvody)),
        )
    return VysledekPoctu(hodnota=pocet, stav=STAV_UPLNY, duvod=None)


def _stav(value: str, nazev: str) -> str:
    if type(value) is not str or value not in STAVY_NASLEDKU:
        raise ValueError(f"{nazev} musí být Nezjištěno, Ne, nebo Ano.")
    return value


def _volitelne_datum(value: date | None, nazev: str) -> None:
    if value is not None and type(value) is not date:
        raise TypeError(f"{nazev} musí být datum.")
