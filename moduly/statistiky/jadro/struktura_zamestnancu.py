"""Struktura aktivních zaměstnanců k jednomu dni.

Jádro nepřistupuje k databázi. Věk je v dokončených letech, délka
zaměstnání v dokončených měsících. Chybějící údaj není nula.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

NEZJISTENO = "Nezjištěno"
POHLAVI_MUZ = "Muž"
POHLAVI_ZENA = "Žena"


@dataclass(frozen=True, slots=True)
class KategorieStruktury:
    nazev: str
    dolni: int
    horni: int | None = None


@dataclass(frozen=True, slots=True)
class ZamestnanecProStrukturu:
    pohlavi: str | None
    datum_narozeni: date | None
    datum_nastupu: date | None
    cz_isco_kod: str | None
    cz_isco_nazev: str | None
    pracoviste: str | None


@dataclass(frozen=True, slots=True)
class PrumerStruktury:
    hodnota: float | None
    zapocteno: int
    celkem: int

    @property
    def uplnost(self) -> float | None:
        if self.celkem <= 0:
            return None
        return self.zapocteno / self.celkem


@dataclass(frozen=True, slots=True)
class SkupinaPoctu:
    nazev: str
    pocet: int


@dataclass(frozen=True, slots=True)
class SkupinaPrumeru:
    nazev: str
    prumer: float | None
    zapocteno: int
    celkem: int


@dataclass(frozen=True, slots=True)
class StrukturaZamestnancu:
    rozhodny_den: date
    celkem: int
    muzi: int
    zeny: int
    prumerny_vek: PrumerStruktury
    prumerna_delka: PrumerStruktury
    pohlavi: tuple[SkupinaPoctu, ...]
    vek: tuple[SkupinaPoctu, ...]
    delka: tuple[SkupinaPoctu, ...]
    profese: tuple[SkupinaPoctu, ...]
    organizace: tuple[SkupinaPoctu, ...]
    vek_podle_pohlavi: tuple[SkupinaPrumeru, ...]
    vek_podle_profese: tuple[SkupinaPrumeru, ...]


def spocitat_strukturu_zamestnancu(
    zamestnanci: tuple[ZamestnanecProStrukturu, ...],
    *,
    rozhodny_den: date,
    vekove_kategorie: tuple[KategorieStruktury, ...],
    kategorie_delky: tuple[KategorieStruktury, ...],
) -> StrukturaZamestnancu:
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být date.")

    veky: list[int] = []
    delky: list[int] = []
    pocty_pohlavi: dict[str, int] = defaultdict(int)
    pocty_veku: dict[str, int] = defaultdict(int)
    pocty_delky: dict[str, int] = defaultdict(int)
    pocty_profese: dict[str, int] = defaultdict(int)
    pocty_organizace: dict[str, int] = defaultdict(int)
    veky_pohlavi: dict[str, list[int]] = defaultdict(list)
    pocty_pohlavi_celkem: dict[str, int] = defaultdict(int)
    veky_profese: dict[str, list[int]] = defaultdict(list)
    pocty_profese_celkem: dict[str, int] = defaultdict(int)

    for clovek in zamestnanci:
        pohlavi = _pohlavi(clovek.pohlavi)
        vek = _vek(clovek.datum_narozeni, rozhodny_den)
        delka = _mesice(clovek.datum_nastupu, rozhodny_den)
        profese = _profese(clovek.cz_isco_kod, clovek.cz_isco_nazev)
        organizace = _text(clovek.pracoviste) or NEZJISTENO

        pocty_pohlavi[pohlavi] += 1
        pocty_veku[_zaradit(vek, vekove_kategorie, mesice=False)] += 1
        pocty_delky[_zaradit(delka, kategorie_delky, mesice=True)] += 1
        pocty_profese[profese] += 1
        pocty_organizace[organizace] += 1
        pocty_pohlavi_celkem[pohlavi] += 1
        pocty_profese_celkem[profese] += 1
        if vek is not None:
            veky.append(vek)
            veky_pohlavi[pohlavi].append(vek)
            veky_profese[profese].append(vek)
        if delka is not None:
            delky.append(delka)

    celkem = len(zamestnanci)
    return StrukturaZamestnancu(
        rozhodny_den=rozhodny_den,
        celkem=celkem,
        muzi=pocty_pohlavi.get(POHLAVI_MUZ, 0),
        zeny=pocty_pohlavi.get(POHLAVI_ZENA, 0),
        prumerny_vek=_prumer(veky, celkem),
        prumerna_delka=_prumer(delky, celkem),
        pohlavi=_skupiny_poradi(pocty_pohlavi, (POHLAVI_MUZ, POHLAVI_ZENA, NEZJISTENO)),
        vek=_skupiny_kategorii(pocty_veku, vekove_kategorie),
        delka=_skupiny_kategorii(pocty_delky, kategorie_delky),
        profese=_skupiny_sestupne(pocty_profese),
        organizace=_skupiny_sestupne(pocty_organizace),
        vek_podle_pohlavi=_prumery_poradi(
            veky_pohlavi,
            pocty_pohlavi_celkem,
            (POHLAVI_MUZ, POHLAVI_ZENA, NEZJISTENO),
        ),
        vek_podle_profese=_prumery_sestupne(veky_profese, pocty_profese_celkem),
    )


def _pohlavi(hodnota: str | None) -> str:
    text = _text(hodnota)
    if text == POHLAVI_MUZ:
        return POHLAVI_MUZ
    if text == POHLAVI_ZENA:
        return POHLAVI_ZENA
    return NEZJISTENO


def _profese(kod: str | None, nazev: str | None) -> str:
    kod_text = _text(kod)
    nazev_text = _text(nazev)
    if kod_text and nazev_text:
        return f"{kod_text} – {nazev_text}"
    return kod_text or nazev_text or NEZJISTENO


def _text(hodnota: str | None) -> str | None:
    if type(hodnota) is not str:
        return None
    text = hodnota.strip()
    return text or None


def _vek(narozeni: date | None, den: date) -> int | None:
    if narozeni is None or narozeni > den:
        return None
    roky = den.year - narozeni.year
    if (den.month, den.day) < (narozeni.month, narozeni.day):
        roky -= 1
    return roky


def _mesice(zacatek: date | None, den: date) -> int | None:
    if zacatek is None or zacatek > den:
        return None
    mesice = (den.year - zacatek.year) * 12 + (den.month - zacatek.month)
    if den.day < zacatek.day:
        mesice -= 1
    return mesice


def _zaradit(
    hodnota: int | None,
    kategorie: tuple[KategorieStruktury, ...],
    *,
    mesice: bool,
) -> str:
    if hodnota is None:
        return NEZJISTENO
    for polozka in kategorie:
        if hodnota < polozka.dolni:
            continue
        if polozka.horni is None:
            return polozka.nazev
        if mesice and hodnota < polozka.horni:
            return polozka.nazev
        if not mesice and hodnota <= polozka.horni:
            return polozka.nazev
    return NEZJISTENO


def _prumer(hodnoty: list[int], celkem: int) -> PrumerStruktury:
    if not hodnoty:
        return PrumerStruktury(None, 0, celkem)
    return PrumerStruktury(sum(hodnoty) / len(hodnoty), len(hodnoty), celkem)


def _skupiny_poradi(
    pocty: dict[str, int],
    poradi: tuple[str, ...],
) -> tuple[SkupinaPoctu, ...]:
    vysledek = [SkupinaPoctu(nazev, pocty[nazev]) for nazev in poradi if pocty.get(nazev)]
    return tuple(vysledek)


def _skupiny_kategorii(
    pocty: dict[str, int],
    kategorie: tuple[KategorieStruktury, ...],
) -> tuple[SkupinaPoctu, ...]:
    vysledek = [
        SkupinaPoctu(polozka.nazev, pocty[polozka.nazev])
        for polozka in kategorie
        if pocty.get(polozka.nazev)
    ]
    if pocty.get(NEZJISTENO):
        vysledek.append(SkupinaPoctu(NEZJISTENO, pocty[NEZJISTENO]))
    return tuple(vysledek)


def _skupiny_sestupne(pocty: dict[str, int]) -> tuple[SkupinaPoctu, ...]:
    return tuple(
        SkupinaPoctu(nazev, pocet)
        for nazev, pocet in sorted(pocty.items(), key=lambda item: (-item[1], item[0]))
        if pocet
    )


def _prumery_poradi(
    veky: dict[str, list[int]],
    celkem: dict[str, int],
    poradi: tuple[str, ...],
) -> tuple[SkupinaPrumeru, ...]:
    return tuple(
        _skupina_prumeru(nazev, veky.get(nazev, []), celkem.get(nazev, 0))
        for nazev in poradi
        if celkem.get(nazev)
    )


def _prumery_sestupne(
    veky: dict[str, list[int]],
    celkem: dict[str, int],
) -> tuple[SkupinaPrumeru, ...]:
    skupiny = [
        _skupina_prumeru(nazev, veky.get(nazev, []), pocet)
        for nazev, pocet in celkem.items()
        if pocet
    ]
    skupiny.sort(
        key=lambda item: (
            item.prumer is None,
            -(item.prumer or 0),
            item.nazev,
        )
    )
    return tuple(skupiny)


def _skupina_prumeru(nazev: str, veky: list[int], celkem: int) -> SkupinaPrumeru:
    if not veky:
        return SkupinaPrumeru(nazev, None, 0, celkem)
    return SkupinaPrumeru(nazev, sum(veky) / len(veky), len(veky), celkem)
