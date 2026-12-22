"""Anonymní datový model statistického exportu.

Model jen nese výsledky existujících výpočtů. Číselné hodnoty zůstávají
v původním typu. Chybějící hodnota je None, skutečná nula zůstává nula.
Jména, osobní čísla ani identifikace záznamů sem nepatří.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from datetime import date
from decimal import Decimal

from moduly.statistiky.jadro.profil import OtiskStatistickehoProfilu

PREHLED_SOUHRN = "souhrn"
PREHLED_CASOVE = "casove"
PREHLED_ANALYZY = "analyzy"
PREHLED_VYSETROVANI = "vysetrovani"
PREHLED_NEMOCI = "nemoci"
PREHLED_STRUKTURA = "struktura"
PREHLED_KVALITA = "kvalita"

EXPORTNI_PREHLEDY = (
    (PREHLED_SOUHRN, "Souhrnný přehled"),
    (PREHLED_CASOVE, "Časové analýzy"),
    (PREHLED_ANALYZY, "Analýzy úrazovosti"),
    (PREHLED_VYSETROVANI, "Vyšetřování a opatření"),
    (PREHLED_NEMOCI, "Nemoci související s prací"),
    (PREHLED_STRUKTURA, "Struktura zaměstnanců"),
    (PREHLED_KVALITA, "Kvalita dat"),
)

ROZSAH_AKTUALNI = "aktualni"
ROZSAH_VSECHNA = "vsechna"
ROZSAHY_ZOBRAZENI = frozenset({ROZSAH_AKTUALNI, ROZSAH_VSECHNA})

JEDNOTKA_POCET = "počet"
JEDNOTKA_PROCENTA = "%"
JEDNOTKA_CETNOST = "četnost"
JEDNOTKA_LTIF = "LTIF"
JEDNOTKA_DNY = "dny"
JEDNOTKA_ROKY = "roky"
JEDNOTKA_MESICE = "měsíce"
JEDNOTKA_PODIL = "podíl"

TYP_GRAFU_CARA = "cara"
TYP_GRAFU_SLOUPCE = "sloupce"
TYP_GRAFU_SLOUPCE_SVISLE = "sloupce_svisle"
TYP_GRAFU_KOLAC = "kolac"
TYP_GRAFU_PARETO = "pareto"
TYP_GRAFU_KOMBINACE = "kombinace"
TYP_GRAFU_RADY = "rady"

_ZAKAZANA_POLE = frozenset(
    {
        "jmeno",
        "prijmeni",
        "jmeno_prijmeni",
        "osobni_cislo",
        "accident_id",
        "worker_id",
        "identifikace",
        "diagnoza",
        "rodne_cislo",
        "telefon",
        "email",
    }
)


@dataclass(frozen=True, slots=True)
class HodnotaExportu:
    """Číselná hodnota se stavem úplnosti.

    ``hodnota is None`` znamená chybějící údaj. Nula je známá nula.
    """

    hodnota: int | Decimal | float | None
    jednotka: str
    stav: str
    duvod: str | None = None
    dolni_hranice: bool = False
    horni_hranice: bool = False

    @property
    def chybi(self) -> bool:
        return self.hodnota is None


@dataclass(frozen=True, slots=True)
class UkazatelExportu:
    klic: str
    nazev: str
    hodnota: HodnotaExportu


@dataclass(frozen=True, slots=True)
class SloupecExportu:
    klic: str
    nazev: str
    jednotka: str | None = None


@dataclass(frozen=True, slots=True)
class BunkaExportu:
    """Buňka tabulky. Číselná buňka nese původní typ, textová popisek."""

    text: str | None = None
    hodnota: int | Decimal | float | None = None
    ciselna: bool = False
    stav: str | None = None
    duvod: str | None = None


@dataclass(frozen=True, slots=True)
class TabulkaExportu:
    nazev: str
    sloupce: tuple[SloupecExportu, ...]
    radky: tuple[tuple[BunkaExportu, ...], ...]


@dataclass(frozen=True, slots=True)
class BodGrafuExportu:
    popisek: str
    hodnota: int | Decimal | float | None
    stav: str
    doplnek: str = ""
    cil: int | Decimal | float | None = None
    dolni_hranice: bool = False


@dataclass(frozen=True, slots=True)
class RadaGrafuExportu:
    nazev: str
    body: tuple[BodGrafuExportu, ...]


@dataclass(frozen=True, slots=True)
class GrafExportu:
    klic: str
    nazev: str
    typ: str
    jednotka: str
    rady: tuple[RadaGrafuExportu, ...]
    cil: int | Decimal | float | None = None
    kumulativni: tuple[Decimal, ...] = ()


@dataclass(frozen=True, slots=True)
class MetodikaExportu:
    identifikator: str
    nazev: str
    otisk: OtiskStatistickehoProfilu


@dataclass(frozen=True, slots=True)
class FiltryExportu:
    zacatek: date
    konec: date
    rozhodny_den: date
    rezim: str
    metodika: MetodikaExportu
    den_struktury: date
    den_kvality_zamestnancu: date


@dataclass(frozen=True, slots=True)
class MistniVolbyExportu:
    zobrazeni: str | None = None
    ukazatel: str | None = None
    cleneni: str | None = None
    druhe_cleneni: str | None = None
    oblast: str | None = None


@dataclass(frozen=True, slots=True)
class VyberPrehleduExportu:
    klic: str
    rozsah_zobrazeni: str = ROZSAH_AKTUALNI
    volby: MistniVolbyExportu = MistniVolbyExportu()


@dataclass(frozen=True, slots=True)
class PrehledExportu:
    klic: str
    nazev: str
    zobrazeni: str
    nazev_zobrazeni: str
    volby: MistniVolbyExportu
    pouziva_obdobi: bool
    den_vyhodnoceni: date | None
    karty: tuple[UkazatelExportu, ...]
    tabulky: tuple[TabulkaExportu, ...]
    grafy: tuple[GrafExportu, ...]
    informace: str
    stav: str
    duvody: tuple[str, ...]
    poznamky: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SnimekExportuStatistik:
    """Jeden snímek pro celý export. Formáty z něj později jen čtou."""

    filtry: FiltryExportu
    vyber: tuple[VyberPrehleduExportu, ...]
    prehledy: tuple[PrehledExportu, ...]


def textova_bunka(text: str, *, stav: str | None = None, duvod: str | None = None) -> BunkaExportu:
    return BunkaExportu(text=text, ciselna=False, stav=stav, duvod=duvod)


def ciselna_bunka(
    hodnota: int | Decimal | float | None,
    *,
    stav: str | None = None,
    duvod: str | None = None,
) -> BunkaExportu:
    return BunkaExportu(
        hodnota=hodnota,
        ciselna=True,
        stav=stav,
        duvod=duvod,
    )


def bunka_hodnoty_ukazatele(hodnota: HodnotaExportu) -> BunkaExportu:
    if hodnota.horni_hranice and hodnota.hodnota is not None:
        return textova_bunka(
            f"nejvýše {hodnota.hodnota}",
            stav=hodnota.stav,
            duvod=hodnota.duvod,
        )
    if hodnota.dolni_hranice and hodnota.hodnota is not None:
        return textova_bunka(
            f"nejméně {hodnota.hodnota}",
            stav=hodnota.stav,
            duvod=hodnota.duvod,
        )
    return ciselna_bunka(hodnota.hodnota, stav=hodnota.stav, duvod=hodnota.duvod)


def ukazatel(
    klic: str,
    nazev: str,
    hodnota: int | Decimal | float | None,
    jednotka: str,
    stav: str,
    duvod: str | None = None,
    dolni_hranice: bool = False,
    horni_hranice: bool = False,
) -> UkazatelExportu:
    return UkazatelExportu(
        klic,
        nazev,
        HodnotaExportu(
            hodnota,
            jednotka,
            stav,
            duvod,
            dolni_hranice,
            horni_hranice,
        ),
    )


def projit_snimek(objekt: object):
    """Projede snímek a vrátí všechny vnořené hodnoty."""
    yield objekt
    if is_dataclass(objekt) and not isinstance(objekt, type):
        for pole in fields(objekt):
            yield from projit_snimek(getattr(objekt, pole.name))
        return
    if isinstance(objekt, (tuple, list)):
        for polozka in objekt:
            yield from projit_snimek(polozka)


def zakazana_pole_snimku(snimek: SnimekExportuStatistik) -> tuple[str, ...]:
    nalezena: list[str] = []
    for objekt in projit_snimek(snimek):
        if is_dataclass(objekt) and not isinstance(objekt, type):
            for pole in fields(objekt):
                if pole.name in _ZAKAZANA_POLE and pole.name not in nalezena:
                    nalezena.append(pole.name)
    return tuple(nalezena)


def texty_snimku(snimek: SnimekExportuStatistik) -> tuple[str, ...]:
    return tuple(
        hodnota
        for hodnota in projit_snimek(snimek)
        if type(hodnota) is str and hodnota
    )
