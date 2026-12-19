"""Uživatelské popisky statistického exportu.

Překládá jen zobrazení. Výpočetní stavy ve snímku zůstávají beze změny.
"""

from __future__ import annotations

from decimal import Decimal

from moduly.statistiky.jadro.export_model import (
    JEDNOTKA_CETNOST,
    JEDNOTKA_LTIF,
    GrafExportu,
    SnimekExportuStatistik,
)
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
)

POPISKY_STAVU = {
    STAV_UPLNY_ZOBRAZENI: "Úplný",
    STAV_NEUPLNY_ZOBRAZENI: "Neúplný",
    STAV_PRUBEZNY_ZOBRAZENI: "Průběžný",
    STAV_NEDOSTUPNY_ZOBRAZENI: "Nedostupný",
}


def popisek_stavu(stav: str | None) -> str:
    if not stav:
        return ""
    return POPISKY_STAVU.get(stav, stav)


def text_koeficientu(hodnota: Decimal | int | float) -> str:
    if type(hodnota) is int:
        return str(hodnota)
    cislo = hodnota if type(hodnota) is Decimal else Decimal(str(hodnota))
    if cislo == cislo.to_integral_value():
        return str(int(cislo))
    text = format(cislo, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def jednotka_s_koeficientem(
    jednotka: str,
    snimek: SnimekExportuStatistik,
    *,
    nazev: str = "",
    klic: str = "",
    ukazatel: str = "",
) -> str:
    otisk = snimek.filtry.metodika.otisk
    text = f"{nazev} {klic} {ukazatel} {jednotka}".lower()
    if jednotka == JEDNOTKA_CETNOST or "cetnost" in text or "četnost" in text:
        return f"četnost na {text_koeficientu(otisk.koeficient_cetnosti)} zaměstnanců"
    if "ltisr" in text:
        return f"LTISR na {text_koeficientu(otisk.koeficient_ltisr)} hodin"
    if jednotka == JEDNOTKA_LTIF or "ltifr" in text or "ltif" in text:
        return f"LTIFR na {text_koeficientu(otisk.koeficient_ltifr)} hodin"
    return jednotka


def jednotka_grafu(
    graf: GrafExportu,
    snimek: SnimekExportuStatistik,
    *,
    ukazatel: str = "",
) -> str:
    return jednotka_s_koeficientem(
        graf.jednotka,
        snimek,
        nazev=graf.nazev,
        klic=graf.klic,
        ukazatel=ukazatel,
    )
