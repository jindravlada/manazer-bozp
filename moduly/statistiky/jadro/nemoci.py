"""Ukazatele anonymní evidence nemocí souvisejících s prací.

Případ se bere jen tehdy, když datum uznání už nastalo k rozhodnému dni.
Uznané případy se do období řadí podle data uznání. Ztížení společenského
uplatnění se řadí podle data prokázání a úmrtí podle data úmrtí, i když
byl případ uznán v předchozím období. Nezjištěný stav není potvrzená nula
a chybějící datum se nedoplňuje. Dny DPN jsou kalendářní, včetně obou
krajů. Stejný den jednoho případu se započte jednou i při překryvu období.
Dny různých případů se sčítají. DPN smí začít před uznáním nemoci a tyto
dny se z data uznání neořezávají. Prázdný seznam období není potvrzená
nepřítomnost DPN. Tu určuje jen stav Ne.

Výpočet nečte databázi, systémové datum ani Knihu úrazů.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from moduly.statistiky.jadro.dny_dpn import (
    DUVOD_PRUBEZNA_DPN,
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
)
from moduly.statistiky.jadro.modely import SledovaneObdobi


STAV_NEZJISTENO = "Nezjištěno"
STAV_NE = "Ne"
STAV_ANO = "Ano"
STAVY_NASLEDKU = (STAV_NEZJISTENO, STAV_NE, STAV_ANO)

DUVOD_NEZJISTENE_ZSU = (
    "U části případů není ztížení společenského uplatnění zjištěno."
)
DUVOD_ZAZNAM_ZSU_NEMOCI_NEZJISTENO = "Stav ztížení společenského uplatnění: nezjištěno."
DUVOD_ZSU_BEZ_DATA = (
    "Prokázané ztížení společenského uplatnění nemá datum prokázání."
)
DUVOD_ZSU_AZ_PO_ROZHODNEM_DNI = (
    "K rozhodnému dni ještě není prokázáno ztížení společenského uplatnění."
)
DUVOD_NEZJISTENE_UMRTI = (
    "U části případů není úmrtí v důsledku nemoci zjištěno."
)
DUVOD_ZAZNAM_UMRTI_NEMOCI_NEZJISTENO = (
    "Stav úmrtí v důsledku nemoci související s prací: nezjištěno."
)
DUVOD_UMRTI_BEZ_DATA = (
    "Úmrtí v důsledku nemoci související s prací nemá datum úmrtí."
)
DUVOD_UMRTI_AZ_PO_ROZHODNEM_DNI = (
    "K rozhodnému dni ještě není doloženo úmrtí v důsledku nemoci."
)
DUVOD_NEZJISTENA_DPN = "U části případů není pracovní neschopnost zjištěna."
DUVOD_DPN_BEZ_OBDOBI = "Potvrzená pracovní neschopnost nemá uvedena období."


def _datum(value: date, nazev: str) -> date:
    if type(value) is not date:
        raise TypeError(f"{nazev} musí být datum.")
    return value


def _volitelne_datum(value: date | None, nazev: str) -> date | None:
    if value is None:
        return None
    return _datum(value, nazev)


def _stav(value: str, nazev: str) -> str:
    if type(value) is not str or value not in STAVY_NASLEDKU:
        raise ValueError(f"{nazev} musí být Nezjištěno, Ne, nebo Ano.")
    return value


@dataclass(frozen=True, slots=True)
class VysledekPoctu:
    """Počet se stavem úplný, neúplný nebo průběžný.

    Neúplný výsledek obsahuje jen případy nebo dny, které šlo spolehlivě
    započítat. Nezjištěný údaj v něm není nahrazen nulou navíc.
    Průběžný výsledek má známou hodnotu k rozhodnému dni a po něm může růst.
    """

    hodnota: int
    stav: str
    duvod: str | None


@dataclass(frozen=True, slots=True)
class ObdobiDpnNemoci:
    """Jedno období pracovní neschopnosti jednoho případu.

    Ukončení může chybět. Období je pak k rozhodnému dni dosud otevřené.
    """

    zahajeni: date
    ukonceni: date | None = None

    def __post_init__(self) -> None:
        _datum(self.zahajeni, "Začátek DPN")
        _volitelne_datum(self.ukonceni, "Konec DPN")
        if self.ukonceni is not None and self.ukonceni < self.zahajeni:
            raise ValueError("Ukončení DPN nesmí předcházet jeho zahájení.")


@dataclass(frozen=True, slots=True)
class NemocSouvisejiciSPraci:
    """Anonymní případ bez jména, diagnózy a výše odškodnění.

    Datum následku patří jen ke stavu Ano. Nezjištěno a Ne datum nemají.
    Datum následku ani začátek DPN se datem uznání neomezují.

    ``dpn_stav`` Ne je potvrzená nepřítomnost DPN a pak období být nesmí.
    Nezjištěno s prázdným seznamem období potvrzenou nulu neznamená.
    """

    datum_uznani: date
    obdobi_dpn: tuple[ObdobiDpnNemoci, ...] = ()
    dpn_stav: str = STAV_NEZJISTENO
    zsu_stav: str = STAV_NEZJISTENO
    zsu_datum: date | None = None
    umrti_stav: str = STAV_NEZJISTENO
    umrti_datum: date | None = None

    def __post_init__(self) -> None:
        _datum(self.datum_uznani, "Datum uznání nemoci")
        _stav(self.dpn_stav, "Stav pracovní neschopnosti")
        _stav(self.zsu_stav, "Stav ztížení společenského uplatnění")
        _stav(self.umrti_stav, "Stav úmrtí v důsledku nemoci")
        _volitelne_datum(self.zsu_datum, "Datum prokázání")
        _volitelne_datum(self.umrti_datum, "Datum úmrtí")
        if self.zsu_stav != STAV_ANO and self.zsu_datum is not None:
            raise ValueError("Datum prokázání patří jen ke stavu Ano.")
        if self.umrti_stav != STAV_ANO and self.umrti_datum is not None:
            raise ValueError("Datum úmrtí patří jen ke stavu Ano.")
        if any(type(obdobi) is not ObdobiDpnNemoci for obdobi in self.obdobi_dpn):
            raise TypeError("Období DPN musí být ObdobiDpnNemoci.")
        if self.dpn_stav == STAV_NE and self.obdobi_dpn:
            raise ValueError("Při potvrzené nepřítomnosti DPN nelze uvést období.")


@dataclass(frozen=True, slots=True)
class UkazateleNemoci:
    """Čtyři požadované počty a obě časová vymezení dnů DPN.

    ``dny_dpn_ve_sledovanem_obdobi`` počítá dny, které do období opravdu
    spadají. ``dny_dpn_pripadu_uznanych_v_obdobi`` počítá celou evidovanou
    DPN případů uznaných v období, včetně dnů před uznáním.
    """

    pocet_uznanych: VysledekPoctu
    pocet_zsu: VysledekPoctu
    pocet_umrti: VysledekPoctu
    dny_dpn_ve_sledovanem_obdobi: VysledekPoctu
    dny_dpn_pripadu_uznanych_v_obdobi: VysledekPoctu


def spocitat_nemoci(
    nemoci: list[NemocSouvisejiciSPraci] | tuple[NemocSouvisejiciSPraci, ...],
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> UkazateleNemoci:
    """Spočítá ukazatele k předanému rozhodnému dni.

    Případ s uznáním po rozhodném dni se do žádného ukazatele nebere.
    ZSU a úmrtí případů uznaných dříve se zařadí podle svého data.
    """
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    _datum(rozhodny_den, "Rozhodný den")
    if any(type(nemoc) is not NemocSouvisejiciSPraci for nemoc in nemoci):
        raise TypeError("Případ musí být NemocSouvisejiciSPraci.")

    uznane_k_dni = [
        nemoc for nemoc in nemoci if nemoc.datum_uznani <= rozhodny_den
    ]
    v_obdobi = [
        nemoc for nemoc in uznane_k_dni if obdobi.obsahuje(nemoc.datum_uznani)
    ]
    return UkazateleNemoci(
        pocet_uznanych=_uplny(len(v_obdobi)),
        pocet_zsu=_pocet_ano(
            uznane_k_dni,
            obdobi,
            stav=lambda nemoc: nemoc.zsu_stav,
            datum=lambda nemoc: nemoc.zsu_datum,
            rozhodny_den=rozhodny_den,
            nezjisteno=DUVOD_NEZJISTENE_ZSU,
            bez_data=DUVOD_ZSU_BEZ_DATA,
            az_pote=DUVOD_ZSU_AZ_PO_ROZHODNEM_DNI,
        ),
        pocet_umrti=_pocet_ano(
            uznane_k_dni,
            obdobi,
            stav=lambda nemoc: nemoc.umrti_stav,
            datum=lambda nemoc: nemoc.umrti_datum,
            rozhodny_den=rozhodny_den,
            nezjisteno=DUVOD_NEZJISTENE_UMRTI,
            bez_data=DUVOD_UMRTI_BEZ_DATA,
            az_pote=DUVOD_UMRTI_AZ_PO_ROZHODNEM_DNI,
        ),
        dny_dpn_ve_sledovanem_obdobi=_dny(
            uznane_k_dni,
            rozhodny_den,
            obdobi,
        ),
        dny_dpn_pripadu_uznanych_v_obdobi=_dny(
            v_obdobi,
            rozhodny_den,
            None,
        ),
    )


def _pocet_ano(
    nemoci: list[NemocSouvisejiciSPraci],
    obdobi: SledovaneObdobi,
    *,
    stav,
    datum,
    rozhodny_den: date,
    nezjisteno: str,
    bez_data: str,
    az_pote: str,
) -> VysledekPoctu:
    pocet = 0
    duvody: list[str] = []
    for nemoc in nemoci:
        if stav(nemoc) == STAV_NE:
            continue
        if stav(nemoc) == STAV_NEZJISTENO:
            duvody.append(nezjisteno)
            continue
        den = datum(nemoc)
        if den is None:
            duvody.append(bez_data)
            continue
        if den > rozhodny_den:
            duvody.append(az_pote)
            continue
        if obdobi.obsahuje(den):
            pocet += 1
    return _vysledek(pocet, duvody, False)


def _dny(
    nemoci: list[NemocSouvisejiciSPraci],
    rozhodny_den: date,
    omezeni: SledovaneObdobi | None,
) -> VysledekPoctu:
    celkem = 0
    prubezny = False
    duvody: list[str] = []
    for nemoc in nemoci:
        if nemoc.dpn_stav == STAV_NE:
            continue
        if not nemoc.obdobi_dpn:
            duvody.append(
                DUVOD_DPN_BEZ_OBDOBI
                if nemoc.dpn_stav == STAV_ANO
                else DUVOD_NEZJISTENA_DPN
            )
            continue
        useky: list[tuple[date, date]] = []
        rust = False
        for obdobi_dpn in nemoc.obdobi_dpn:
            usek = _usek_k_dni(obdobi_dpn, rozhodny_den, omezeni)
            if usek is not None:
                useky.append(usek)
            if _muze_dal_rust(obdobi_dpn, rozhodny_den, omezeni):
                rust = True
        celkem += _soucet_bez_duplicit(useky)
        if nemoc.dpn_stav != STAV_ANO:
            duvody.append(DUVOD_NEZJISTENA_DPN)
            continue
        prubezny = prubezny or rust
    return _vysledek(celkem, duvody, prubezny)


def _usek_k_dni(
    obdobi_dpn: ObdobiDpnNemoci,
    rozhodny_den: date,
    omezeni: SledovaneObdobi | None,
) -> tuple[date, date] | None:
    konec = (
        rozhodny_den
        if obdobi_dpn.ukonceni is None or obdobi_dpn.ukonceni > rozhodny_den
        else obdobi_dpn.ukonceni
    )
    if obdobi_dpn.zahajeni > konec:
        return None
    od = obdobi_dpn.zahajeni
    do = konec
    if omezeni is not None:
        if od < omezeni.zacatek:
            od = omezeni.zacatek
        if do > omezeni.konec:
            do = omezeni.konec
        if od > do:
            return None
    return od, do


def _muze_dal_rust(
    obdobi_dpn: ObdobiDpnNemoci,
    rozhodny_den: date,
    omezeni: SledovaneObdobi | None,
) -> bool:
    """Další den po rozhodném dni ještě patří do započítávaného rozsahu."""
    if obdobi_dpn.zahajeni > rozhodny_den:
        return False
    if obdobi_dpn.ukonceni is not None and obdobi_dpn.ukonceni <= rozhodny_den:
        return False
    prvni = rozhodny_den + timedelta(days=1)
    if omezeni is None:
        return True
    if prvni < omezeni.zacatek:
        prvni = omezeni.zacatek
    if obdobi_dpn.ukonceni is None:
        posledni = omezeni.konec
    else:
        posledni = (
            obdobi_dpn.ukonceni
            if obdobi_dpn.ukonceni < omezeni.konec
            else omezeni.konec
        )
    return prvni <= posledni


def _soucet_bez_duplicit(useky: list[tuple[date, date]]) -> int:
    """Sloučí překryvy a vrátí počet kalendářních dnů včetně krajů."""
    if not useky:
        return 0
    serazene = sorted(useky)
    celkem = 0
    zacatek, konec = serazene[0]
    for dalsi_od, dalsi_do in serazene[1:]:
        if dalsi_od <= konec:
            if dalsi_do > konec:
                konec = dalsi_do
            continue
        celkem += (konec - zacatek).days + 1
        zacatek, konec = dalsi_od, dalsi_do
    celkem += (konec - zacatek).days + 1
    return celkem


def _uplny(hodnota: int) -> VysledekPoctu:
    return VysledekPoctu(hodnota=hodnota, stav=STAV_UPLNY, duvod=None)


def _vysledek(hodnota: int, duvody: list[str], prubezny: bool) -> VysledekPoctu:
    if duvody:
        return VysledekPoctu(
            hodnota=hodnota,
            stav=STAV_NEUPLNY,
            duvod=" ".join(dict.fromkeys(duvody)),
        )
    if prubezny:
        return VysledekPoctu(
            hodnota=hodnota,
            stav=STAV_PRUBEZNY,
            duvod=DUVOD_PRUBEZNA_DPN,
        )
    return _uplny(hodnota)
