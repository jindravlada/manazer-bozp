"""Texty metodiky statistických ukazatelů.

Výpočty nemění. Vysvětlení skládá ze skutečných parametrů zvoleného profilu,
nikoli z jeho názvu.
"""

from __future__ import annotations

from datetime import date

from moduly.statistiky.jadro.dny_dpn import (
    ROZSAH_POUZE_PROBIHAJICI_DPN,
    ROZSAH_POUZE_UKONCENE_DPN,
    ROZSAH_VSECHNY_DPN,
)
from moduly.statistiky.jadro.profil import (
    METODA_DNU_DPN_A,
    NeomezenaDelkaDpn,
    StatistickyProfil,
)

_REZIMY = {
    "spolecna": "Společné vyhodnocení",
    "ziva": "Pouze živá evidence",
    "historicka": "Pouze historická evidence",
}
_ROZSAHY = {
    ROZSAH_VSECHNY_DPN: "všechny DPN",
    ROZSAH_POUZE_UKONCENE_DPN: "pouze ukončené DPN",
    ROZSAH_POUZE_PROBIHAJICI_DPN: "pouze probíhající DPN",
}


def text_metodiky_dnu_dpn(profil: StatistickyProfil) -> str:
    den = (
        "Den vzniku úrazu se do součtu započítá."
        if profil.zahrnout_den_vzniku_urazu
        else "Den vzniku úrazu se ze součtu vyřadí."
    )
    if type(profil.maximalni_delka_dpn) is NeomezenaDelkaDpn:
        strop = "Délka DPN na jeden úraz nemá strop."
    else:
        strop = f"Délka DPN na jeden úraz je nejvýše {profil.maximalni_delka_dpn} dnů."
    metoda = (
        "Metoda A započítá dny DPN ve sledovaném období."
        if profil.metoda_dnu_dpn == METODA_DNU_DPN_A
        else "Metoda B započítá dny DPN podle roku vzniku úrazu."
    )
    rozsah = _ROZSAHY.get(profil.rozsah_dpn, profil.rozsah_dpn)
    return (
        "Celkový počet dnů DPN se počítá podle zvoleného metodického profilu. "
        f"{den} Minimální délka pro součet je {profil.minimalni_delka_dpn_soucet} den. "
        f"{strop} {metoda} Rozsah započítávaných DPN: {rozsah}."
    )


def text_prumerne_delky_dpn() -> str:
    return (
        "Průměrná délka ukončené DPN se počítá ze skutečné délky DPN "
        "ukončených k rozhodnému dni. Metodický profil tento průměr nemění."
    )


def text_odstupu_od_urazu(
    *,
    datum_urazu: date | None,
    rozhodny_den: date,
    rezim: str,
    s_dpn: bool,
) -> str:
    druh = "úrazu s DPN" if s_dpn else "pracovního úrazu"
    datum = "není evidováno" if datum_urazu is None else _datum(datum_urazu)
    zdroj = _REZIMY.get(rezim, rezim)
    return (
        f"Datum posledního odpovídajícího {druh}: {datum}. "
        f"Rozhodné datum: {_datum(rozhodny_den)}. "
        "Jednotka hodnoty: dny. "
        f"Výpočet respektuje zvolený zdroj evidence ({zdroj}) "
        "a není omezen hodnoceným obdobím."
    )


def _datum(den: date) -> str:
    return f"{den.day}.{den.month}.{den.year}"
