"""Přehled ukazatelů nemocí souvisejících s prací.

Výpočet volá existující službu evidence a jádro. Nový výpočet nevzniká.
Dny DPN ve sledovaném období jsou hlavní ukazatel kalendářních dnů.
Celá DPN případů uznaných v období zůstává vedle něj, jak ji jádro spočítá.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date

from moduly.statistiky.jadro.dny_dpn import STAV_NEUPLNY, STAV_PRUBEZNY, STAV_UPLNY
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nemoci import UkazateleNemoci, VysledekPoctu
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.nemoci_souvisejici import spocitat_evidenci
from moduly.statistiky.sluzby.snimek_evidence import se_snimkem_evidence
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
    ZobrazenyUkazatel,
)

ZOBRAZENI_PREHLED = "prehled"
ZOBRAZENI_VYVOJ = "vyvoj"
ZOBRAZENI_MEZIROCNI = "mezirocni"
ZOBRAZENI = (
    (ZOBRAZENI_PREHLED, "Přehled statistických ukazatelů"),
    (ZOBRAZENI_VYVOJ, "Časový vývoj ukazatele"),
    (ZOBRAZENI_MEZIROCNI, "Meziroční porovnání"),
)

UKAZATEL_UZNANE = "uznane"
UKAZATEL_ZSU = "zsu"
UKAZATEL_DNY = "dny_dpn"
UKAZATEL_DNY_PRIPADU = "dny_dpn_pripadu"
UKAZATEL_UMRTI = "umrti"
UKAZATELE = (
    (UKAZATEL_UZNANE, "Uznané případy"),
    (UKAZATEL_ZSU, "Případy se ztížením společenského uplatnění"),
    (UKAZATEL_DNY, "Kalendářní dny DPN ve sledovaném období"),
    (UKAZATEL_UMRTI, "Úmrtí v důsledku nemoci"),
)
UKAZATELE_CASOVE = UKAZATELE + (
    (UKAZATEL_DNY_PRIPADU, "Kalendářní dny DPN případů uznaných v období"),
)

_MESICE = (
    "Leden",
    "Únor",
    "Březen",
    "Duben",
    "Květen",
    "Červen",
    "Červenec",
    "Srpen",
    "Září",
    "Říjen",
    "Listopad",
    "Prosinec",
)
_STAV_ZOBRAZENI = {
    STAV_UPLNY: STAV_UPLNY_ZOBRAZENI,
    STAV_NEUPLNY: STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY: STAV_PRUBEZNY_ZOBRAZENI,
}


@dataclass(frozen=True, slots=True)
class PrehledNemoci:
    informace: str
    nazev_grafu: str
    zobrazeni: str
    sloupce: tuple[str, ...]
    radky: tuple[tuple[str, ...], ...]
    karty: tuple[ZobrazenyUkazatel, ...]
    skupiny: tuple[tuple[str, int], ...]
    body: tuple[BodGrafu, ...]
    rady: tuple[tuple[str, tuple[BodGrafu, ...]], ...]
    popisky_osy: tuple[str, ...]
    stav: str


@se_snimkem_evidence
def sestavit_prehled_nemoci(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    profil: StatistickyProfil,
    zobrazeni: str = ZOBRAZENI_PREHLED,
    ukazatel: str = UKAZATEL_UZNANE,
) -> PrehledNemoci:
    if zobrazeni not in dict(ZOBRAZENI):
        zobrazeni = ZOBRAZENI_PREHLED
    if ukazatel not in dict(UKAZATELE_CASOVE):
        ukazatel = UKAZATEL_UZNANE
    vysledek = spocitat_evidenci(obdobi, rozhodny_den=rozhodny_den)
    if zobrazeni == ZOBRAZENI_VYVOJ:
        return _vyvoj(obdobi, rozhodny_den, profil, ukazatel)
    if zobrazeni == ZOBRAZENI_MEZIROCNI:
        return _mezirocni(obdobi, rozhodny_den, profil, ukazatel)
    return _prehled(vysledek, profil)


def _prehled(vysledek: UkazateleNemoci, profil: StatistickyProfil) -> PrehledNemoci:
    radky_ukazatelu = (
        ("Uznané případy nemocí souvisejících s prací", vysledek.pocet_uznanych),
        (
            "Případy s prokázaným ztížením společenského uplatnění",
            vysledek.pocet_zsu,
        ),
        (
            "Kalendářní dny DPN ve sledovaném období",
            vysledek.dny_dpn_ve_sledovanem_obdobi,
        ),
        (
            "Kalendářní dny DPN případů uznaných v období",
            vysledek.dny_dpn_pripadu_uznanych_v_obdobi,
        ),
        ("Úmrtí v důsledku nemocí souvisejících s prací", vysledek.pocet_umrti),
    )
    radky = tuple(
        (
            nazev,
            str(ukazatel.hodnota),
            _stav_text(ukazatel.stav),
            ukazatel.duvod or "",
        )
        for nazev, ukazatel in radky_ukazatelu
    )
    karty = (
        _karta("Uznané případy", vysledek.pocet_uznanych),
        _karta("Prokázané ZSU", vysledek.pocet_zsu),
        _karta("Kalendářní dny DPN", vysledek.dny_dpn_ve_sledovanem_obdobi),
        _karta("Úmrtí", vysledek.pocet_umrti),
    )
    stavy = {ukazatel.stav for _nazev, ukazatel in radky_ukazatelu}
    stav = STAV_UPLNY_ZOBRAZENI
    if STAV_NEUPLNY in stavy:
        stav = STAV_NEUPLNY_ZOBRAZENI
    elif STAV_PRUBEZNY in stavy:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    return PrehledNemoci(
        informace=_informace(profil, vysledek),
        nazev_grafu="Ukazatele nemocí souvisejících s prací",
        zobrazeni=ZOBRAZENI_PREHLED,
        sloupce=("Ukazatel", "Hodnota", "Stav", "Poznámka"),
        radky=radky,
        karty=karty,
        skupiny=(),
        body=(),
        rady=(),
        popisky_osy=(),
        stav=stav,
    )


def _vyvoj(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    profil: StatistickyProfil,
    ukazatel: str,
) -> PrehledNemoci:
    body = []
    radky = []
    for popisek, zacatek, konec in _mesice(obdobi, rozhodny_den):
        vysledek = spocitat_evidenci(
            SledovaneObdobi(zacatek, konec),
            rozhodny_den=rozhodny_den,
        )
        hodnota = _hodnota(vysledek, ukazatel)
        doplnek = _doplnek_mesice(konec, hodnota)
        body.append(
            BodGrafu(popisek, hodnota.hodnota, _STAV_ZOBRAZENI[hodnota.stav], doplnek)
        )
        radky.append(
            (
                popisek,
                str(hodnota.hodnota),
                _stav_text(hodnota.stav),
                doplnek,
            )
        )
    nazev = dict(UKAZATELE_CASOVE)[ukazatel]
    return PrehledNemoci(
        informace=_informace_cas(profil, nazev, rozhodny_den),
        nazev_grafu=f"Časový vývoj: {nazev}",
        zobrazeni=ZOBRAZENI_VYVOJ,
        sloupce=("Období", "Hodnota", "Stav", "Poznámka"),
        radky=tuple(radky),
        karty=(),
        skupiny=(),
        body=tuple(body),
        rady=(),
        popisky_osy=tuple(bod.popisek for bod in body),
        stav=_stav_bodu(tuple(body)),
    )


def _mezirocni(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    profil: StatistickyProfil,
    ukazatel: str,
) -> PrehledNemoci:
    rady = []
    radky = []
    for rok in range(obdobi.zacatek.year, obdobi.konec.year + 1):
        body = []
        for mesic in range(1, 13):
            zacatek = date(rok, mesic, 1)
            konec_mesice = date(rok, mesic, monthrange(rok, mesic)[1])
            if zacatek > rozhodny_den or zacatek > obdobi.konec or konec_mesice < obdobi.zacatek:
                continue
            usek_zacatek = max(zacatek, obdobi.zacatek)
            usek_konec = min(konec_mesice, obdobi.konec, rozhodny_den)
            if usek_zacatek > usek_konec:
                continue
            vysledek = spocitat_evidenci(
                SledovaneObdobi(usek_zacatek, usek_konec),
                rozhodny_den=rozhodny_den,
            )
            hodnota = _hodnota(vysledek, ukazatel)
            doplnek = _doplnek_mesice(usek_konec, hodnota)
            body.append(
                BodGrafu(
                    _MESICE[mesic - 1],
                    hodnota.hodnota,
                    _STAV_ZOBRAZENI[hodnota.stav],
                    doplnek,
                )
            )
            radky.append(
                (
                    str(rok),
                    _MESICE[mesic - 1],
                    str(hodnota.hodnota),
                    _stav_text(hodnota.stav),
                    doplnek,
                )
            )
        if body:
            rady.append((str(rok), tuple(body)))
    nazev = dict(UKAZATELE_CASOVE)[ukazatel]
    informace = _informace_cas(profil, nazev, rozhodny_den)
    if len(rady) <= 1:
        informace += " Meziroční porovnání má k dispozici jen jeden rok sledovaného období."
    return PrehledNemoci(
        informace=informace,
        nazev_grafu=f"Meziroční porovnání: {nazev}",
        zobrazeni=ZOBRAZENI_MEZIROCNI,
        sloupce=("Rok", "Měsíc", "Hodnota", "Stav", "Poznámka"),
        radky=tuple(radky),
        karty=(),
        skupiny=(),
        body=(),
        rady=tuple(rady),
        popisky_osy=_MESICE,
        stav=_stav_bodu(tuple(bod for _nazev, body in rady for bod in body)),
    )


def _hodnota(vysledek: UkazateleNemoci, ukazatel: str) -> VysledekPoctu:
    if ukazatel == UKAZATEL_ZSU:
        return vysledek.pocet_zsu
    if ukazatel == UKAZATEL_DNY:
        return vysledek.dny_dpn_ve_sledovanem_obdobi
    if ukazatel == UKAZATEL_DNY_PRIPADU:
        return vysledek.dny_dpn_pripadu_uznanych_v_obdobi
    if ukazatel == UKAZATEL_UMRTI:
        return vysledek.pocet_umrti
    return vysledek.pocet_uznanych


def _mesice(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> tuple[tuple[str, date, date], ...]:
    nalezene = []
    rok, mesic = obdobi.zacatek.year, obdobi.zacatek.month
    while (rok, mesic) <= (obdobi.konec.year, obdobi.konec.month):
        zacatek = date(rok, mesic, 1)
        konec_mesice = date(rok, mesic, monthrange(rok, mesic)[1])
        if zacatek <= rozhodny_den and konec_mesice >= obdobi.zacatek:
            usek_zacatek = max(zacatek, obdobi.zacatek)
            usek_konec = min(konec_mesice, obdobi.konec, rozhodny_den)
            if usek_zacatek <= usek_konec:
                popisek = (
                    _MESICE[mesic - 1]
                    if obdobi.zacatek.year == obdobi.konec.year
                    else f"{mesic:02d}/{rok}"
                )
                nalezene.append((popisek, usek_zacatek, usek_konec))
        if mesic == 12:
            rok += 1
            mesic = 1
        else:
            mesic += 1
    return tuple(nalezene)


def _doplnek_mesice(konec: date, hodnota: VysledekPoctu) -> str:
    text = f"Vyhodnoceno do {konec.day}.{konec.month}.{konec.year}."
    if hodnota.duvod:
        return f"{text} {hodnota.duvod}"
    return text


def _karta(nazev: str, ukazatel: VysledekPoctu) -> ZobrazenyUkazatel:
    return ZobrazenyUkazatel(
        nazev=nazev,
        hodnota=str(ukazatel.hodnota),
        stav=_STAV_ZOBRAZENI[ukazatel.stav],
        duvod=ukazatel.duvod,
    )


def _stav_text(stav: str) -> str:
    return {
        STAV_UPLNY: "Úplný",
        STAV_NEUPLNY: "Neúplný",
        STAV_PRUBEZNY: "Průběžný",
    }.get(stav, stav)


def _stav_bodu(body: tuple[BodGrafu, ...]) -> str:
    stavy = {bod.stav for bod in body}
    if not body:
        return STAV_NEDOSTUPNY_ZOBRAZENI
    if STAV_NEUPLNY_ZOBRAZENI in stavy:
        return STAV_NEUPLNY_ZOBRAZENI
    if STAV_PRUBEZNY_ZOBRAZENI in stavy:
        return STAV_PRUBEZNY_ZOBRAZENI
    return STAV_UPLNY_ZOBRAZENI


def _informace(profil: StatistickyProfil, vysledek: UkazateleNemoci) -> str:
    return (
        f"Metodický profil: {profil.nazev}. "
        "Zdroj evidence úrazů ani metodický profil ukazatele nemocí nemění. "
        "Uznané případy se řadí podle data uznání. "
        "Ztížení společenského uplatnění se řadí podle data prokázání a úmrtí podle data úmrtí, "
        "i u případů uznaných v předchozích letech. "
        "Následek se započte jen tehdy, když už k rozhodnému dni nastal. "
        "Chybějící datum následku se nedoplňuje. "
        "Kalendářní dny DPN ve sledovaném období počítají dny, které do období opravdu spadají. "
        "Druhý pohled jádra uvádí celou evidovanou DPN případů uznaných v období. "
        "Nezjištěný údaj není potvrzená nula. "
        f"Uznané případy: {vysledek.pocet_uznanych.hodnota}."
    )


def _informace_cas(profil: StatistickyProfil, nazev: str, rozhodny_den: date) -> str:
    return (
        f"Metodický profil: {profil.nazev}. "
        "Zdroj evidence úrazů ani metodický profil ukazatele nemocí nemění. "
        f"Ukazatel: {nazev}. "
        "Uznané případy se řadí podle data uznání, ztížení společenského uplatnění "
        "podle data prokázání a úmrtí podle data úmrtí. "
        f"Poslední neúplný měsíc je vyhodnocen jen do rozhodného dne "
        f"{rozhodny_den.day}.{rozhodny_den.month}.{rozhodny_den.year}. "
        "Výpočet používá existující jádro evidence nemocí."
    )
