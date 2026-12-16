"""Relativní a další základní ukazatele za celou organizaci.

Počítají se ze souhrnu sledovaného období, ne jako průměr měsíčních
ukazatelů. Mezivýsledky se nezaokrouhlují. Chybějící údaj není nula.
LTIFR, LTISR, součet dnů DPN ani uživatelské profily se zde nepočítají.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from moduly.statistiky.jadro.modely import (
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.vypocet import (
    AbsolutniUkazateleUrazovosti,
    klasifikovat_pracovni_uraz,
    spocitat_absolutni_ukazatele,
)


VYCHOZI_KOEFICIENT_CETNOSTI = 100

DUVOD_CHYBEJICI_POCET_ZAMESTNANCU = (
    "Chybí počet zaměstnanců za část sledovaného období."
)
DUVOD_NULOVY_POCET_ZAMESTNANCU = "Průměrný počet zaměstnanců je nula."
DUVOD_CHYBEJICI_HODINY = "Chybí odpracované hodiny za úplný měsíc."
DUVOD_ZADNY_UPLNY_MESIC = "Ve sledovaném období není žádný úplný měsíc."
DUVOD_HODINY_NEUPLNEHO_OBDOBI = (
    "Součet hodin za úplné měsíce není úplný jmenovatel období s neúplným měsícem."
)
DUVOD_NEJEDNOZNACNA_KLASIFIKACE = (
    "Nejednoznačná klasifikace neumožňuje úplný čitatel."
)
DUVOD_NULOVY_POCET_URAZU = "Počet pracovních úrazů je nula."
DUVOD_ZADNA_UKONCENA_DPN = (
    "Není žádná platná DPN ukončená nejpozději k rozhodnému dni."
)


@dataclass(frozen=True, slots=True)
class DostupnyVysledek:
    """Číslo s údajem, zda je výpočet dostupný a úplný.

    Nedostupný výsledek nemá hodnotu a nese důvod. Neúplný výsledek může
    hodnotu mít, ale není to uzavřený údaj.
    """

    hodnota: Decimal | int | None
    dostupny: bool
    uplny: bool
    duvod: str | None


@dataclass(frozen=True, slots=True)
class _MesicVObdobi:
    rok: int
    mesic: int
    dny: int
    uplny: bool


@dataclass(frozen=True, slots=True)
class VstupySledovanehoObdobi:
    """Souhrn měsíčních vstupů za celé období.

    Průměr zaměstnanců je vážený kalendářními dny měsíce, které do období
    spadají. Odpracované hodiny jsou jen za úplné měsíce a neúplný měsíc
    se poměrem nedoplňuje. Obsahuje-li období neúplný měsíc, je součet
    hodin dílčí a ``uplny`` je nepravda: nejde o úplný jmenovatel za celé
    období. Úplnost zaměstnanců a hodin se posuzuje samostatně.
    """

    prumerny_pocet_zamestnancu: DostupnyVysledek
    odpracovane_hodiny: DostupnyVysledek
    pocet_uplnych_mesicu: int
    pocet_neuplnych_mesicu: int
    chybejici_mesice: tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class ZakladniUkazatele:
    """Četnosti a další základní ukazatele za celou organizaci."""

    vstupy: VstupySledovanehoObdobi
    absolutni: AbsolutniUkazateleUrazovosti
    cetnost_vsech: DostupnyVysledek
    cetnost_s_dpn: DostupnyVysledek
    cetnost_dpn_delsi_nez_3: DostupnyVysledek
    podil_s_dpn_procenta: DostupnyVysledek
    prumerna_delka_ukoncene_dpn: DostupnyVysledek
    pocet_probihajici_dpn: DostupnyVysledek


def sestavit_vstupy_obdobi(
    obdobi: SledovaneObdobi,
    vstupy: list[MesicniStatistickyVstup] | tuple[MesicniStatistickyVstup, ...],
) -> VstupySledovanehoObdobi:
    """Sestaví vážený průměr zaměstnanců a hodiny za úplné měsíce."""
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    mesice = _mesice_obdobi(obdobi)
    podle_mesice = _index_vstupu(vstupy)
    chybejici = tuple(
        (mesic.rok, mesic.mesic)
        for mesic in mesice
        if (mesic.rok, mesic.mesic) not in podle_mesice
    )
    uplne = tuple(mesic for mesic in mesice if mesic.uplny)
    neuplne = tuple(mesic for mesic in mesice if not mesic.uplny)
    return VstupySledovanehoObdobi(
        prumerny_pocet_zamestnancu=_prumer_zamestnancu(mesice, podle_mesice),
        odpracovane_hodiny=_hodiny_uplnych_mesicu(
            uplne,
            podle_mesice,
            obdobi_ma_neuplny_mesic=bool(neuplne),
        ),
        pocet_uplnych_mesicu=len(uplne),
        pocet_neuplnych_mesicu=len(neuplne),
        chybejici_mesice=chybejici,
    )


def spocitat_zakladni_ukazatele(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    vstupy: list[MesicniStatistickyVstup] | tuple[MesicniStatistickyVstup, ...],
    *,
    rozhodny_den: date,
    koeficient: Decimal | int = VYCHOZI_KOEFICIENT_CETNOSTI,
) -> ZakladniUkazatele:
    """Spočítá četnosti a další základní ukazatele za celou organizaci."""
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    koeficient_decimal = _koeficient(koeficient)
    souhrn_vstupu = sestavit_vstupy_obdobi(obdobi, vstupy)
    absolutni = spocitat_absolutni_ukazatele(
        urazy,
        obdobi,
        rozhodny_den=rozhodny_den,
    )
    citatel_dpn_uplny = absolutni.metodicky_nejednoznacne == 0
    prumer = souhrn_vstupu.prumerny_pocet_zamestnancu
    return ZakladniUkazatele(
        vstupy=souhrn_vstupu,
        absolutni=absolutni,
        cetnost_vsech=_cetnost(
            absolutni.celkem,
            prumer,
            koeficient_decimal,
            citatel_uplny=True,
        ),
        cetnost_s_dpn=_cetnost(
            absolutni.s_dpn,
            prumer,
            koeficient_decimal,
            citatel_uplny=citatel_dpn_uplny,
        ),
        cetnost_dpn_delsi_nez_3=_cetnost(
            absolutni.dpn_delsi_nez_3_kalendarni_dny,
            prumer,
            koeficient_decimal,
            citatel_uplny=citatel_dpn_uplny,
        ),
        podil_s_dpn_procenta=_podil_s_dpn(absolutni),
        prumerna_delka_ukoncene_dpn=_prumerna_delka(urazy, obdobi, rozhodny_den),
        pocet_probihajici_dpn=_pocet_probihajici(urazy, obdobi, rozhodny_den),
    )


def _cetnost(
    pocet: int,
    prumer: DostupnyVysledek,
    koeficient: Decimal,
    *,
    citatel_uplny: bool,
) -> DostupnyVysledek:
    if not prumer.dostupny:
        return _nedostupny(prumer.duvod or DUVOD_CHYBEJICI_POCET_ZAMESTNANCU)
    if prumer.hodnota == 0:
        return _nedostupny(DUVOD_NULOVY_POCET_ZAMESTNANCU)
    hodnota = Decimal(pocet) * koeficient / prumer.hodnota
    if citatel_uplny:
        return _dostupny(hodnota)
    return DostupnyVysledek(
        hodnota=hodnota,
        dostupny=True,
        uplny=False,
        duvod=DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    )


def _podil_s_dpn(absolutni: AbsolutniUkazateleUrazovosti) -> DostupnyVysledek:
    if absolutni.celkem == 0:
        return _nedostupny(DUVOD_NULOVY_POCET_URAZU)
    hodnota = Decimal(absolutni.s_dpn) * Decimal(100) / Decimal(absolutni.celkem)
    if absolutni.metodicky_nejednoznacne == 0:
        return _dostupny(hodnota)
    return DostupnyVysledek(
        hodnota=hodnota,
        dostupny=True,
        uplny=False,
        duvod=DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    )


def _prumerna_delka(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> DostupnyVysledek:
    delky: list[int] = []
    for uraz in urazy:
        klasifikace = klasifikovat_pracovni_uraz(
            uraz,
            obdobi,
            rozhodny_den=rozhodny_den,
        )
        if not klasifikace.zapocten:
            continue
        if not _ukoncena_k_rozhodnemu_dni(uraz, rozhodny_den):
            continue
        if klasifikace.celkova_delka_ukoncene_dpn is None:
            continue
        delky.append(klasifikace.celkova_delka_ukoncene_dpn)
    if not delky:
        return _nedostupny(DUVOD_ZADNA_UKONCENA_DPN)
    return _dostupny(Decimal(sum(delky)) / Decimal(len(delky)))


def _pocet_probihajici(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> DostupnyVysledek:
    pocet = 0
    for uraz in urazy:
        klasifikace = klasifikovat_pracovni_uraz(
            uraz,
            obdobi,
            rozhodny_den=rozhodny_den,
        )
        if klasifikace.zapocten and _probiha_k_rozhodnemu_dni(uraz, rozhodny_den):
            pocet += 1
    return _dostupny(pocet)


def _ukoncena_k_rozhodnemu_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> bool:
    return (
        uraz.dpn_od is not None
        and uraz.dpn_do is not None
        and uraz.dpn_od <= uraz.dpn_do <= rozhodny_den
    )


def _probiha_k_rozhodnemu_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> bool:
    if uraz.dpn_od is None or uraz.dpn_od > rozhodny_den:
        return False
    if uraz.dpn_do is None:
        return True
    if uraz.dpn_do < uraz.dpn_od:
        return False
    return uraz.dpn_do > rozhodny_den


def _prumer_zamestnancu(
    mesice: tuple[_MesicVObdobi, ...],
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
) -> DostupnyVysledek:
    if any(_pocet_zamestnancu(mesic, podle_mesice) is None for mesic in mesice):
        return _nedostupny(DUVOD_CHYBEJICI_POCET_ZAMESTNANCU)
    vaha = 0
    soucet = Decimal(0)
    for mesic in mesice:
        pocet = _pocet_zamestnancu(mesic, podle_mesice)
        if pocet is None:
            return _nedostupny(DUVOD_CHYBEJICI_POCET_ZAMESTNANCU)
        vaha += mesic.dny
        soucet += pocet * mesic.dny
    return _dostupny(soucet / Decimal(vaha))


def _hodiny_uplnych_mesicu(
    uplne: tuple[_MesicVObdobi, ...],
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
    *,
    obdobi_ma_neuplny_mesic: bool,
) -> DostupnyVysledek:
    if not uplne:
        return _nedostupny(DUVOD_ZADNY_UPLNY_MESIC)
    hodiny = [_hodiny_mesice(mesic, podle_mesice) for mesic in uplne]
    if any(pocet is None for pocet in hodiny):
        return _nedostupny(DUVOD_CHYBEJICI_HODINY)
    soucet = sum(pocet for pocet in hodiny if pocet is not None)
    if obdobi_ma_neuplny_mesic:
        return DostupnyVysledek(
            hodnota=soucet,
            dostupny=True,
            uplny=False,
            duvod=DUVOD_HODINY_NEUPLNEHO_OBDOBI,
        )
    return _dostupny(soucet)


def _pocet_zamestnancu(
    mesic: _MesicVObdobi,
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
) -> Decimal | None:
    vstup = podle_mesice.get((mesic.rok, mesic.mesic))
    if vstup is None:
        return None
    return vstup.prumerny_pocet_zamestnancu


def _hodiny_mesice(
    mesic: _MesicVObdobi,
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
) -> int | None:
    vstup = podle_mesice.get((mesic.rok, mesic.mesic))
    if vstup is None:
        return None
    return vstup.odpracovane_hodiny


def _mesice_obdobi(obdobi: SledovaneObdobi) -> tuple[_MesicVObdobi, ...]:
    rok = obdobi.zacatek.year
    mesic = obdobi.zacatek.month
    konec = (obdobi.konec.year, obdobi.konec.month)
    nalezene: list[_MesicVObdobi] = []
    while (rok, mesic) <= konec:
        posledni = calendar.monthrange(rok, mesic)[1]
        prvni_den = date(rok, mesic, 1)
        posledni_den = date(rok, mesic, posledni)
        zacatek = obdobi.zacatek if obdobi.zacatek > prvni_den else prvni_den
        konec_casti = obdobi.konec if obdobi.konec < posledni_den else posledni_den
        nalezene.append(
            _MesicVObdobi(
                rok=rok,
                mesic=mesic,
                dny=(konec_casti - zacatek).days + 1,
                uplny=zacatek == prvni_den and konec_casti == posledni_den,
            )
        )
        if mesic == 12:
            rok += 1
            mesic = 1
        else:
            mesic += 1
    return tuple(nalezene)


def _index_vstupu(
    vstupy: list[MesicniStatistickyVstup] | tuple[MesicniStatistickyVstup, ...],
) -> dict[tuple[int, int], MesicniStatistickyVstup]:
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup] = {}
    for vstup in vstupy:
        if type(vstup) is not MesicniStatistickyVstup:
            raise TypeError("Měsíční vstup musí být MesicniStatistickyVstup.")
        klic = (vstup.rok, vstup.mesic)
        if klic in podle_mesice:
            raise ValueError("Měsíční vstup je pro stejný měsíc uveden vícekrát.")
        podle_mesice[klic] = vstup
    return podle_mesice


def _koeficient(value: Decimal | int) -> Decimal:
    if type(value) is bool or type(value) not in (int, Decimal):
        raise TypeError("Koeficient četnosti musí být celé číslo nebo Decimal.")
    if type(value) is int:
        number = Decimal(value)
    else:
        number = value
    if not number.is_finite() or number <= 0:
        raise ValueError("Koeficient četnosti musí být kladný.")
    return number


def _dostupny(hodnota: Decimal | int) -> DostupnyVysledek:
    return DostupnyVysledek(
        hodnota=hodnota,
        dostupny=True,
        uplny=True,
        duvod=None,
    )


def _nedostupny(duvod: str) -> DostupnyVysledek:
    return DostupnyVysledek(
        hodnota=None,
        dostupny=False,
        uplny=False,
        duvod=duvod,
    )
