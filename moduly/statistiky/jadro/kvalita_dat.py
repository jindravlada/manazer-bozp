"""Diagnostika kvality statistických podkladů.

Jádro jen skládá stavy a důvody z už existujících pravidel. Data
neopravuje a chybějící volitelný údaj nepovažuje za chybu evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

STAV_UPLNY = "Úplný"
STAV_NEUPLNY = "Neúplný"
STAV_ROZPORNY = "Rozporný"

OBLAST_URAZY = "urazy"
OBLAST_NEJEDNOZNACNE = "nejednoznacne"
OBLAST_HISTORIE = "historie"
OBLAST_UPLNOST_OBDOBI = "uplnost_obdobi"
OBLAST_VSTUPY = "vstupy"
OBLAST_NEMOCI = "nemoci"
OBLAST_ZAMESTNANCI = "zamestnanci"

OBLASTI = (
    (OBLAST_URAZY, "Úplnost údajů pracovních úrazů"),
    (OBLAST_NEJEDNOZNACNE, "Metodicky nejednoznačné a rozporné záznamy"),
    (OBLAST_HISTORIE, "Úplnost historických statistických dat"),
    (OBLAST_UPLNOST_OBDOBI, "Potvrzená úplnost historického období"),
    (OBLAST_VSTUPY, "Chybějící měsíční vstupy"),
    (OBLAST_NEMOCI, "Úplnost evidence nemocí souvisejících s prací"),
    (OBLAST_ZAMESTNANCI, "Úplnost centrální evidence aktivních zaměstnanců"),
)

POZNAMKA_VOLITELNY = (
    "Chybějící volitelný údaj není automaticky chybou evidence."
)
POZNAMKA_DIAGNOSTIKA = (
    "Záložka je pouze diagnostická. Data automaticky neopravuje "
    "a nevytváří úkoly ani povinnosti."
)


@dataclass(frozen=True, slots=True)
class NalezKvality:
    identifikace: str
    stav: str
    duvody: tuple[str, ...]
    accident_id: int | None = None
    worker_id: int | None = None


@dataclass(frozen=True, slots=True)
class OblastKvality:
    klic: str
    nazev: str
    celkem: int
    uplne: int
    neuplne: int
    rozporne: int
    nalezy: tuple[NalezKvality, ...]
    poznamka: str
    duvody: tuple[tuple[str, int], ...]

    @property
    def uplnost(self) -> float | None:
        if self.celkem <= 0:
            return None
        return self.uplne / self.celkem


@dataclass(frozen=True, slots=True)
class PrehledKvalityDat:
    oblasti: tuple[OblastKvality, ...]

    def oblast(self, klic: str) -> OblastKvality:
        for polozka in self.oblasti:
            if polozka.klic == klic:
                return polozka
        raise KeyError(klic)


def sestavit_oblast(
    klic: str,
    nazev: str,
    nalezy: tuple[NalezKvality, ...],
    *,
    poznamka: str = "",
) -> OblastKvality:
    uplne = sum(1 for item in nalezy if item.stav == STAV_UPLNY)
    neuplne = sum(1 for item in nalezy if item.stav == STAV_NEUPLNY)
    rozporne = sum(1 for item in nalezy if item.stav == STAV_ROZPORNY)
    pocty: dict[str, int] = {}
    for item in nalezy:
        if item.stav == STAV_UPLNY:
            continue
        for duvod in item.duvody:
            pocty[duvod] = pocty.get(duvod, 0) + 1
    duvody = tuple(
        sorted(pocty.items(), key=lambda dvojice: (-dvojice[1], dvojice[0]))
    )
    vyzaduji = tuple(item for item in nalezy if item.stav != STAV_UPLNY)
    return OblastKvality(
        klic=klic,
        nazev=nazev,
        celkem=len(nalezy),
        uplne=uplne,
        neuplne=neuplne,
        rozporne=rozporne,
        nalezy=vyzaduji,
        poznamka=poznamka,
        duvody=duvody,
    )


def stav_z_duvodu(*, neuplne: tuple[str, ...], rozporne: tuple[str, ...]) -> str:
    if rozporne:
        return STAV_ROZPORNY
    if neuplne:
        return STAV_NEUPLNY
    return STAV_UPLNY


KRATKE_DUVODY = {
    "Stav hospitalizace není známý.": "Nezjištěný stav hospitalizace",
    "U části úrazů není ztížení společenského uplatnění zjištěno.": "Nezjištěné ZSU úrazu",
    "U části úrazů není úmrtí v důsledku pracovního úrazu zjištěno.": "Nezjištěné úmrtí úrazu",
    "Stav ztížení společenského uplatnění: nezjištěno.": "Nezjištěné ZSU",
    "Stav úmrtí v důsledku pracovního úrazu: nezjištěno.": "Nezjištěné úmrtí úrazu",
    "Stav úmrtí v důsledku nemoci související s prací: nezjištěno.": "Nezjištěné úmrtí nemoci",
    "CZ-ISCO úrazu je v rozporu s druhem vykonávané práce.": "Rozpor CZ-ISCO úrazu",
    "Smrtelný druh úrazu je v rozporu se stavem úmrtí v důsledku pracovního úrazu.": "Rozpor úmrtí úrazu",
    "Prokázané ztížení společenského uplatnění nemá datum prokázání.": "ZSU bez data",
    "Úmrtí v důsledku pracovního úrazu nemá datum úmrtí.": "Úmrtí úrazu bez data",
    "Chybí počet zaměstnanců za část sledovaného období.": "Chybí počet zaměstnanců",
    "Chybí odpracované hodiny za úplný měsíc.": "Chybí odpracované hodiny",
    "U části případů není pracovní neschopnost zjištěna.": "Nezjištěná DPN nemoci",
    "Potvrzená pracovní neschopnost nemá uvedena období.": "DPN nemoci bez období",
    "U části případů není ztížení společenského uplatnění zjištěno.": "Nezjištěné ZSU nemoci",
    "Prokázané ztížení společenského uplatnění nemá datum prokázání.": "ZSU nemoci bez data",
    "U části případů není úmrtí v důsledku nemoci zjištěno.": "Nezjištěné úmrtí nemoci",
    "Úmrtí v důsledku nemoci související s prací nemá datum úmrtí.": "Úmrtí nemoci bez data",
    "Úraz bez přesného data nelze spolehlivě zařadit do sledovaného období.": "Úraz bez přesného data",
    "Historický údaj se překrývá s úrazem z Knihy úrazů a nebyl započten podruhé.": "Překryv s Knihou úrazů",
    "Souhrnný údaj nemá všechny potřebné počty.": "Neúplný souhrnný údaj",
    "Souhrnný údaj nelze započítat, protože sledované období nepokrývá celé jeho období.": "Souhrn mimo celé období",
    "Souhrnný údaj k rozhodnému dni ještě neskončil.": "Souhrn po rozhodném dni",
    "Úplnost historické evidence za toto období není potvrzena.": "Nepotvrzená úplnost období",
    "Měsíc je potvrzen jen zčásti, proto se nepovažuje za úplný.": "Částečně potvrzený měsíc",
    "Klasifikace úrazu je k rozhodnému dni metodicky nejednoznačná nebo rozporná.": "Nejednoznačná klasifikace",
    "Neplatný nebo neúplný interval DPN není započítán.": "Neplatný interval DPN",
    "Potvrzená absence hospitalizace je v rozporu s uvedenou hospitalizací.": "Rozpor hospitalizace",
    "Potvrzená hospitalizace nemá údaj o dnech.": "Hospitalizace bez dnů",
    "Neplatný nebo neúplný interval hospitalizace není započítán.": "Neplatný interval hospitalizace",
    "Vyplněný konec DPN nemá začátek.": "DPN bez začátku",
}


def kratky_duvod(duvod: str) -> str:
    if duvod in KRATKE_DUVODY:
        return KRATKE_DUVODY[duvod]
    text = duvod.rstrip(".")
    return text


_STRUCNE_DUVODY_KARET = {
    "Zobrazené číslo je známé minimum.": "Známé minimum",
    "Nejednoznačná klasifikace neumožňuje úplný čitatel.": "Nejednoznačná klasifikace",
    "Průměrnou délku ukončené DPN nelze spojit se souhrnným údajem bez jednotlivých délek.": (
        "Chybí jednotlivé délky DPN"
    ),
    "Pouze aktivní záznamy centrální evidence.": "Jen aktivní zaměstnanci",
}
_PREFIXY_STRUCNYCH_DUVODU = (
    ("Chybí odpracované hodiny za ", "Chybí odpracované hodiny"),
    ("Chybí počet zaměstnanců za ", "Chybí počet zaměstnanců"),
    ("Průběžný odhad.", "Průběžný odhad"),
    ("Období výpočtu:", "Zkrácené období výpočtu"),
)
_POPISEK_MESICE = re.compile(r"^(\d{2})/(\d{4})$")


def strucny_duvod(duvod: str | None) -> str:
    """Stručný důvod pro kartu. Podrobný text zůstává mimo kartu."""
    if not duvod:
        return ""
    if duvod in _STRUCNE_DUVODY_KARET:
        return _STRUCNE_DUVODY_KARET[duvod]
    if duvod in KRATKE_DUVODY:
        return KRATKE_DUVODY[duvod]
    for prefix, strucny in _PREFIXY_STRUCNYCH_DUVODU:
        if duvod.startswith(prefix):
            return strucny
    return kratky_duvod(duvod)


def popisek_mesice(rok: int, mesic: int) -> str:
    return f"{mesic:02d}/{rok}"


def _nasledujici_mesic(rok: int, mesic: int) -> tuple[int, int]:
    if mesic == 12:
        return rok + 1, 1
    return rok, mesic + 1


def text_intervalu_mesicu(
    mesice: tuple[tuple[int, int], ...] | list[tuple[int, int]],
) -> str:
    """Souvislé měsíce sloučí do intervalu. Mezery zůstanou oddělené."""
    serazene = sorted(set(mesice))
    if not serazene:
        return ""
    skupiny: list[tuple[tuple[int, int], tuple[int, int]]] = []
    zacatek = predchozi = serazene[0]
    for aktualni in serazene[1:]:
        if aktualni == _nasledujici_mesic(*predchozi):
            predchozi = aktualni
            continue
        skupiny.append((zacatek, predchozi))
        zacatek = predchozi = aktualni
    skupiny.append((zacatek, predchozi))
    casti = []
    for prvni, posledni in skupiny:
        if prvni == posledni:
            casti.append(popisek_mesice(*prvni))
        else:
            casti.append(f"{popisek_mesice(*prvni)}–{popisek_mesice(*posledni)}")
    return ", ".join(casti)


def _klic_mesice(identifikace: str) -> tuple[int, int] | None:
    shoda = _POPISEK_MESICE.match(identifikace)
    if shoda is None:
        return None
    mesic = int(shoda.group(1))
    rok = int(shoda.group(2))
    if mesic < 1 or mesic > 12:
        return None
    return rok, mesic


def sloucene_mesicni_nalezy(
    nalezy: tuple[NalezKvality, ...],
) -> tuple[NalezKvality, ...]:
    """Pro zobrazení sloučí souvislé měsíce se stejným stavem a důvody."""
    if not nalezy or any(_klic_mesice(nalez.identifikace) is None for nalez in nalezy):
        return nalezy
    serazene = sorted(nalezy, key=lambda nalez: _klic_mesice(nalez.identifikace) or (0, 0))
    vysledek: list[NalezKvality] = []
    skupina = [serazene[0]]
    for nalez in serazene[1:]:
        predchozi = _klic_mesice(skupina[-1].identifikace)
        aktualni = _klic_mesice(nalez.identifikace)
        if (
            predchozi is not None
            and aktualni == _nasledujici_mesic(*predchozi)
            and nalez.stav == skupina[0].stav
            and nalez.duvody == skupina[0].duvody
        ):
            skupina.append(nalez)
            continue
        vysledek.append(_nalez_intervalu(skupina))
        skupina = [nalez]
    vysledek.append(_nalez_intervalu(skupina))
    return tuple(vysledek)


def _nalez_intervalu(skupina: list[NalezKvality]) -> NalezKvality:
    klice = [_klic_mesice(nalez.identifikace) for nalez in skupina]
    mesice = [klic for klic in klice if klic is not None]
    return NalezKvality(
        text_intervalu_mesicu(mesice),
        skupina[0].stav,
        skupina[0].duvody,
    )
