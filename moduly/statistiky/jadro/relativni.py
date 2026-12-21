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
    RocniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.obdobi_dpn import (
    dpn_probiha_k_rozhodnemu_dni,
    dpn_ukoncena_k_rozhodnemu_dni,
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
DUVOD_CHYBEJICI_DELKA_DPN = (
    "Chybí délka DPN. Zobrazená hodnota je známé minimum."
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
    rocni_vstupy: list[RocniStatistickyVstup] | tuple[RocniStatistickyVstup, ...] = (),
) -> VstupySledovanehoObdobi:
    """Sestaví vážený průměr zaměstnanců a hodiny za úplné měsíce.

    Roční vstup se použije jen tehdy, když sledované období pokrývá celý rok.
    Do měsíců se nerozděluje.
    """
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    mesice = _mesice_obdobi(obdobi)
    podle_mesice = _index_vstupu(vstupy)
    podle_roku = _index_rocnich_vstupu(rocni_vstupy)
    pokryte_roky = _roky_pokryte_rocnim_vstupem(obdobi, mesice, podle_mesice, podle_roku)
    chybejici = tuple(
        (mesic.rok, mesic.mesic)
        for mesic in mesice
        if (mesic.rok, mesic.mesic) not in podle_mesice and mesic.rok not in pokryte_roky
    )
    uplne = tuple(mesic for mesic in mesice if mesic.uplny)
    neuplne = tuple(mesic for mesic in mesice if not mesic.uplny)
    return VstupySledovanehoObdobi(
        prumerny_pocet_zamestnancu=_prumer_zamestnancu(
            mesice, podle_mesice, podle_roku, pokryte_roky
        ),
        odpracovane_hodiny=_hodiny_uplnych_mesicu(
            uplne,
            podle_mesice,
            podle_roku,
            pokryte_roky,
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
    rocni_vstupy: list[RocniStatistickyVstup] | tuple[RocniStatistickyVstup, ...] = (),
) -> ZakladniUkazatele:
    """Spočítá četnosti a další základní ukazatele za celou organizaci."""
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    koeficient_decimal = _koeficient(koeficient)
    souhrn_vstupu = sestavit_vstupy_obdobi(obdobi, vstupy, rocni_vstupy)
    absolutni = spocitat_absolutni_ukazatele(
        urazy,
        obdobi,
        rozhodny_den=rozhodny_den,
    )
    prumer = souhrn_vstupu.prumerny_pocet_zamestnancu
    return ZakladniUkazatele(
        vstupy=souhrn_vstupu,
        absolutni=absolutni,
        cetnost_vsech=_cetnost(
            absolutni.celkem,
            prumer,
            koeficient_decimal,
            citatel_uplny=absolutni.celkem_uplny,
        ),
        cetnost_s_dpn=_cetnost(
            absolutni.s_dpn,
            prumer,
            koeficient_decimal,
            citatel_uplny=absolutni.s_dpn_uplny and absolutni.metodicky_nejednoznacne == 0,
            duvod_neuplny=duvod_neuplne_cetnosti(absolutni, nad_tri=False),
        ),
        cetnost_dpn_delsi_nez_3=_cetnost(
            absolutni.dpn_delsi_nez_3_kalendarni_dny,
            prumer,
            koeficient_decimal,
            citatel_uplny=absolutni.nad_tri_uplny and absolutni.metodicky_nejednoznacne == 0,
            duvod_neuplny=duvod_neuplne_cetnosti(absolutni, nad_tri=True),
        ),
        podil_s_dpn_procenta=_podil_s_dpn(absolutni),
        prumerna_delka_ukoncene_dpn=_prumerna_delka(urazy, obdobi, rozhodny_den),
        pocet_probihajici_dpn=_pocet_probihajici(urazy, obdobi, rozhodny_den),
    )


def duvod_neuplne_cetnosti(
    absolutni: AbsolutniUkazateleUrazovosti,
    *,
    nad_tri: bool,
) -> str:
    """Vrátí důvod neúplného čitatele četnosti. Chybějící délka není nejednoznačnost."""
    casti: list[str] = []
    if absolutni.metodicky_nejednoznacne:
        casti.append(DUVOD_NEJEDNOZNACNA_KLASIFIKACE)
    delka_chybi = (
        not absolutni.nad_tri_uplny
        if nad_tri
        else not absolutni.s_dpn_uplny
    ) and (
        absolutni.metodicky_nejednoznacne == 0
        or absolutni.s_dpn_uplny
    )
    if delka_chybi:
        casti.append(DUVOD_CHYBEJICI_DELKA_DPN)
    if not casti:
        return DUVOD_NEJEDNOZNACNA_KLASIFIKACE
    return " ".join(casti)


def _cetnost(
    pocet: int,
    prumer: DostupnyVysledek,
    koeficient: Decimal,
    *,
    citatel_uplny: bool,
    duvod_neuplny: str | None = None,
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
        duvod=duvod_neuplny or DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    )


def _podil_s_dpn(absolutni: AbsolutniUkazateleUrazovosti) -> DostupnyVysledek:
    if absolutni.celkem == 0:
        return _nedostupny(DUVOD_NULOVY_POCET_URAZU)
    hodnota = Decimal(absolutni.s_dpn) * Decimal(100) / Decimal(absolutni.celkem)
    if (
        absolutni.metodicky_nejednoznacne == 0
        and absolutni.s_dpn_uplny
        and absolutni.celkem_uplny
    ):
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
    return dpn_ukoncena_k_rozhodnemu_dni(uraz, rozhodny_den)


def _probiha_k_rozhodnemu_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> bool:
    return dpn_probiha_k_rozhodnemu_dni(uraz, rozhodny_den)


def _prumer_zamestnancu(
    mesice: tuple[_MesicVObdobi, ...],
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
    podle_roku: dict[int, RocniStatistickyVstup],
    pokryte_roky: frozenset[int],
) -> DostupnyVysledek:
    vaha = 0
    soucet = Decimal(0)
    zapoctene_roky: set[int] = set()
    for mesic in mesice:
        if mesic.rok in pokryte_roky:
            if mesic.rok in zapoctene_roky:
                continue
            rocni = podle_roku[mesic.rok]
            if rocni.prumerny_pocet_zamestnancu is None:
                return _nedostupny(DUVOD_CHYBEJICI_POCET_ZAMESTNANCU)
            dny_roku = sum(polozka.dny for polozka in mesice if polozka.rok == mesic.rok)
            vaha += dny_roku
            soucet += rocni.prumerny_pocet_zamestnancu * dny_roku
            zapoctene_roky.add(mesic.rok)
            continue
        pocet = _pocet_zamestnancu(mesic, podle_mesice)
        if pocet is None:
            return _nedostupny(DUVOD_CHYBEJICI_POCET_ZAMESTNANCU)
        vaha += mesic.dny
        soucet += pocet * mesic.dny
    if vaha == 0:
        return _nedostupny(DUVOD_CHYBEJICI_POCET_ZAMESTNANCU)
    return _dostupny(soucet / Decimal(vaha))


def _hodiny_uplnych_mesicu(
    uplne: tuple[_MesicVObdobi, ...],
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
    podle_roku: dict[int, RocniStatistickyVstup],
    pokryte_roky: frozenset[int],
    *,
    obdobi_ma_neuplny_mesic: bool,
) -> DostupnyVysledek:
    if not uplne:
        return _nedostupny(DUVOD_ZADNY_UPLNY_MESIC)
    soucet = 0
    zapoctene_roky: set[int] = set()
    for mesic in uplne:
        if mesic.rok in pokryte_roky:
            if mesic.rok in zapoctene_roky:
                continue
            hodiny = podle_roku[mesic.rok].odpracovane_hodiny
            if hodiny is None:
                return _nedostupny(DUVOD_CHYBEJICI_HODINY)
            soucet += hodiny
            zapoctene_roky.add(mesic.rok)
            continue
        pocet = _hodiny_mesice(mesic, podle_mesice)
        if pocet is None:
            return _nedostupny(DUVOD_CHYBEJICI_HODINY)
        soucet += pocet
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


def _index_rocnich_vstupu(
    vstupy: list[RocniStatistickyVstup] | tuple[RocniStatistickyVstup, ...],
) -> dict[int, RocniStatistickyVstup]:
    podle_roku: dict[int, RocniStatistickyVstup] = {}
    for vstup in vstupy:
        if type(vstup) is not RocniStatistickyVstup:
            raise TypeError("Roční vstup musí být RocniStatistickyVstup.")
        if vstup.rok in podle_roku:
            raise ValueError("Roční vstup je pro stejný rok uveden vícekrát.")
        podle_roku[vstup.rok] = vstup
    return podle_roku


def _roky_pokryte_rocnim_vstupem(
    obdobi: SledovaneObdobi,
    mesice: tuple[_MesicVObdobi, ...],
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
    podle_roku: dict[int, RocniStatistickyVstup],
) -> frozenset[int]:
    pokryte: set[int] = set()
    for rok, vstup in podle_roku.items():
        if not _rok_plne_pokryt(obdobi, rok):
            continue
        if any(klic[0] == rok for klic in podle_mesice):
            raise ValueError("Měsíční a roční vstup téhož roku se nesmí překrývat.")
        pokryte.add(rok)
    return frozenset(pokryte)


def _rok_plne_pokryt(obdobi: SledovaneObdobi, rok: int) -> bool:
    return obdobi.zacatek <= date(rok, 1, 1) and date(rok, 12, 31) <= obdobi.konec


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
