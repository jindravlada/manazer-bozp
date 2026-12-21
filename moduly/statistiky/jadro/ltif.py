"""LTIFR a LTISR za celou organizaci.

Čitatel LTIFR vychází z klasifikace k rozhodnému dni. Čitatel LTISR přebírá
už spočtené dny DPN. Jmenovatelem jsou odpracované hodiny celého období.
Dílčí součet hodin neúplného období se jako jmenovatel nepoužije.
Mezivýsledky se nezaokrouhlují. Uživatelské profily se zde nepočítají.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from moduly.statistiky.jadro.dny_dpn import (
    ROZSAH_VSECHNY_DPN,
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
    spocitat_dny_dpn,
)
from moduly.statistiky.jadro.modely import (
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    RocniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_DELKA_DPN,
    DUVOD_CHYBEJICI_HODINY,
    DUVOD_HODINY_NEUPLNEHO_OBDOBI,
    DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    DostupnyVysledek,
    sestavit_vstupy_obdobi,
)
from moduly.statistiky.jadro.vypocet import klasifikovat_pracovni_uraz


VYCHOZI_KOEFICIENT_LTIF = 1_000_000

METODIKA_LTIFR_A = "ltifr_a"
METODIKA_LTIFR_B = "ltifr_b"
METODIKA_LTISR_A = "ltisr_a"
METODIKA_LTISR_B = "ltisr_b"

DUVOD_NULOVE_HODINY = "Odpracované hodiny jsou nula."


@dataclass(frozen=True, slots=True)
class UkazatelLtif:
    """Podíl s použitou metodikou, čitatelem, jmenovatelem a úplností.

    ``rozsah`` se týká jen LTISR. U LTIFR zůstává prázdný, protože čitatel
    je počet úrazů podle klasifikace, nikoli zvolený rozsah dnů DPN.
    Průběžný ukazatel má hodnotu a není uzavřený výsledek.
    """

    hodnota: Decimal | None
    dostupny: bool
    uplny: bool
    prubezny: bool
    duvod: str | None
    metodika: str
    koeficient: Decimal
    citatel: int | None
    citatel_uplny: bool
    citatel_prubezny: bool
    jmenovatel: int | None
    rozsah: str | None


@dataclass(frozen=True, slots=True)
class UkazateleLtif:
    """Obě varianty LTIFR a obě metody LTISR pro jeden rozsah DPN."""

    ltifr_a: UkazatelLtif
    ltifr_b: UkazatelLtif
    ltisr_a: UkazatelLtif
    ltisr_b: UkazatelLtif
    rozsah: str
    koeficient: Decimal


def spocitat_ltif(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    vstupy: list[MesicniStatistickyVstup] | tuple[MesicniStatistickyVstup, ...],
    *,
    rozhodny_den: date,
    rozsah: str = ROZSAH_VSECHNY_DPN,
    koeficient: Decimal | int = VYCHOZI_KOEFICIENT_LTIF,
    rocni_vstupy: list[RocniStatistickyVstup] | tuple[RocniStatistickyVstup, ...] = (),
) -> UkazateleLtif:
    """Spočítá LTIFR a LTISR ze souhrnu období, ne z průměru měsíců.

    Varianta A počítá úraz s DPN od 1 dne a smrtelný úraz. Varianta B počítá
    úraz s DPN delší než 3 dny a smrtelný úraz. Každý úraz nejvýše jednou.
    LTISR dělí dny metody A a metody B stejným jmenovatelem hodin.
    """
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    koeficient_decimal = _koeficient(koeficient)
    jmenovatel, duvod_jmenovatele = _jmenovatel_hodin(
        sestavit_vstupy_obdobi(obdobi, vstupy, rocni_vstupy).odpracovane_hodiny
    )
    pocet_a, uplny_a = _pocet_kvalifikovanych(urazy, obdobi, rozhodny_den, nad_tri=False)
    pocet_b, uplny_b = _pocet_kvalifikovanych(urazy, obdobi, rozhodny_den, nad_tri=True)
    dny = spocitat_dny_dpn(urazy, obdobi, rozhodny_den=rozhodny_den, rozsah=rozsah)
    return UkazateleLtif(
        ltifr_a=_ukazatel(
            pocet_a,
            uplny_a,
            False,
            _duvod_neuplneho_citatele(urazy, obdobi, rozhodny_den, nad_tri=False)
            if not uplny_a
            else None,
            jmenovatel,
            duvod_jmenovatele,
            METODIKA_LTIFR_A,
            koeficient_decimal,
            None,
        ),
        ltifr_b=_ukazatel(
            pocet_b,
            uplny_b,
            False,
            _duvod_neuplneho_citatele(urazy, obdobi, rozhodny_den, nad_tri=True)
            if not uplny_b
            else None,
            jmenovatel,
            duvod_jmenovatele,
            METODIKA_LTIFR_B,
            koeficient_decimal,
            None,
        ),
        ltisr_a=_ukazatel_z_dnu(
            dny.ve_sledovanem_obdobi.hodnota,
            dny.ve_sledovanem_obdobi.stav,
            dny.ve_sledovanem_obdobi.duvod,
            jmenovatel,
            duvod_jmenovatele,
            METODIKA_LTISR_A,
            koeficient_decimal,
            rozsah,
        ),
        ltisr_b=_ukazatel_z_dnu(
            dny.podle_vzniku_urazu.hodnota,
            dny.podle_vzniku_urazu.stav,
            dny.podle_vzniku_urazu.duvod,
            jmenovatel,
            duvod_jmenovatele,
            METODIKA_LTISR_B,
            koeficient_decimal,
            rozsah,
        ),
        rozsah=rozsah,
        koeficient=koeficient_decimal,
    )


def _duvod_neuplneho_citatele(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    *,
    nad_tri: bool,
) -> str:
    nejednoznacne = False
    delka_chybi = False
    for uraz in urazy:
        klasifikace = klasifikovat_pracovni_uraz(uraz, obdobi, rozhodny_den=rozhodny_den)
        if not klasifikace.zapocten:
            continue
        if klasifikace.metodicky_nejednoznacny or not klasifikace.dpn_urceno:
            nejednoznacne = True
        if nad_tri and not klasifikace.nad_tri_urceno and not klasifikace.metodicky_nejednoznacny:
            delka_chybi = True
    casti = []
    if nejednoznacne:
        casti.append(DUVOD_NEJEDNOZNACNA_KLASIFIKACE)
    if delka_chybi:
        casti.append(DUVOD_CHYBEJICI_DELKA_DPN)
    return " ".join(casti) if casti else DUVOD_NEJEDNOZNACNA_KLASIFIKACE


def _pocet_kvalifikovanych(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    *,
    nad_tri: bool,
) -> tuple[int, bool]:
    pocet = 0
    uplny = True
    for uraz in urazy:
        if type(uraz) is not AnonymizovanyPracovniUraz:
            raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")
        klasifikace = klasifikovat_pracovni_uraz(
            uraz,
            obdobi,
            rozhodny_den=rozhodny_den,
        )
        if not klasifikace.zapocten:
            continue
        if klasifikace.metodicky_nejednoznacny or not klasifikace.dpn_urceno:
            uplny = False
        if nad_tri and not klasifikace.nad_tri_urceno:
            uplny = False
        dpn = (
            klasifikace.dpn_delsi_nez_3_kalendarni_dny
            if nad_tri
            else klasifikace.s_dpn
        )
        if dpn or klasifikace.smrtelny:
            pocet += 1
    return pocet, uplny


def _jmenovatel_hodin(hodiny: DostupnyVysledek) -> tuple[int | None, str | None]:
    if not hodiny.dostupny or hodiny.hodnota is None:
        return None, hodiny.duvod or DUVOD_CHYBEJICI_HODINY
    if not hodiny.uplny:
        return None, hodiny.duvod or DUVOD_HODINY_NEUPLNEHO_OBDOBI
    if hodiny.hodnota == 0:
        return None, DUVOD_NULOVE_HODINY
    if type(hodiny.hodnota) is not int:
        raise TypeError("Odpracované hodiny musí být celé číslo.")
    return hodiny.hodnota, None


def _ukazatel_z_dnu(
    citatel: int | None,
    stav: str,
    duvod: str | None,
    jmenovatel: int | None,
    duvod_jmenovatele: str | None,
    metodika: str,
    koeficient: Decimal,
    rozsah: str,
) -> UkazatelLtif:
    return _ukazatel(
        citatel,
        stav == STAV_UPLNY,
        stav == STAV_PRUBEZNY,
        None if stav == STAV_UPLNY else duvod,
        jmenovatel,
        duvod_jmenovatele,
        metodika,
        koeficient,
        rozsah,
        citatel_chybi=stav == STAV_NEUPLNY and citatel is None,
    )


def _ukazatel(
    citatel: int | None,
    citatel_uplny: bool,
    citatel_prubezny: bool,
    duvod_citatel: str | None,
    jmenovatel: int | None,
    duvod_jmenovatele: str | None,
    metodika: str,
    koeficient: Decimal,
    rozsah: str | None,
    *,
    citatel_chybi: bool = False,
) -> UkazatelLtif:
    if jmenovatel is None or citatel is None or citatel_chybi:
        return UkazatelLtif(
            hodnota=None,
            dostupny=False,
            uplny=False,
            prubezny=False,
            duvod=duvod_jmenovatele if jmenovatel is None else duvod_citatel,
            metodika=metodika,
            koeficient=koeficient,
            citatel=citatel,
            citatel_uplny=citatel_uplny,
            citatel_prubezny=citatel_prubezny,
            jmenovatel=jmenovatel,
            rozsah=rozsah,
        )
    hodnota = Decimal(citatel) * koeficient / Decimal(jmenovatel)
    if citatel_prubezny:
        return UkazatelLtif(
            hodnota=hodnota,
            dostupny=True,
            uplny=False,
            prubezny=True,
            duvod=duvod_citatel,
            metodika=metodika,
            koeficient=koeficient,
            citatel=citatel,
            citatel_uplny=False,
            citatel_prubezny=True,
            jmenovatel=jmenovatel,
            rozsah=rozsah,
        )
    if not citatel_uplny:
        return UkazatelLtif(
            hodnota=hodnota,
            dostupny=True,
            uplny=False,
            prubezny=False,
            duvod=duvod_citatel,
            metodika=metodika,
            koeficient=koeficient,
            citatel=citatel,
            citatel_uplny=False,
            citatel_prubezny=False,
            jmenovatel=jmenovatel,
            rozsah=rozsah,
        )
    return UkazatelLtif(
        hodnota=hodnota,
        dostupny=True,
        uplny=True,
        prubezny=False,
        duvod=None,
        metodika=metodika,
        koeficient=koeficient,
        citatel=citatel,
        citatel_uplny=True,
        citatel_prubezny=False,
        jmenovatel=jmenovatel,
        rozsah=rozsah,
    )


def _koeficient(value: Decimal | int) -> Decimal:
    if type(value) is bool or type(value) not in (int, Decimal):
        raise TypeError("Koeficient LTIFR a LTISR musí být celé číslo nebo Decimal.")
    number = Decimal(value) if type(value) is int else value
    if not number.is_finite() or number <= 0:
        raise ValueError("Koeficient LTIFR a LTISR musí být kladný.")
    return number
