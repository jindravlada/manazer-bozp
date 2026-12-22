"""Společný odstup od posledního pracovního úrazu.

Pracovní plocha i Statistiky počítají stejnou funkcí jádra. Zdroj evidence
a rozhodný den určují vstup. Začátek sledovaného období výsledek nemění.
"""

from __future__ import annotations

from datetime import date

from moduly.statistiky.jadro.dny_dpn import (
    STAV_NEUPLNY,
    DnyOdPoslednihoUrazu,
    spocitat_dny_od_posledniho_urazu,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_SPOLECNA,
    nacti_jednotlive_urazy_k_rozhodnemu_dni,
)

REZIM_PRACOVNI_PLOCHY = REZIM_SPOLECNA


def text_odstupu(hodnota: int, *, stav: str) -> str:
    """Úplný odstup zůstane číslem. Neúplný je horní mez známé hodnoty."""
    if stav == STAV_NEUPLNY:
        return f"nejvýše {hodnota}"
    return str(hodnota)


def spocitat_odstup_pro_evidenci(
    *,
    rozhodny_den: date,
    rezim: str = REZIM_PRACOVNI_PLOCHY,
) -> DnyOdPoslednihoUrazu:
    """Vrátí odstup pro zvolený zdroj evidence a rozhodný den."""
    urazy = nacti_jednotlive_urazy_k_rozhodnemu_dni(
        rezim,
        rozhodny_den=rozhodny_den,
    )
    return spocitat_dny_od_posledniho_urazu(
        urazy,
        rozhodny_den=rozhodny_den,
    )
