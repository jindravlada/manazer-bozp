"""Dávkový export statistických grafů do PNG.

Čte jen společný exportní snímek. Každý graf zapíše do samostatného
souboru. Vykreslení je společné s pozdějším exportem do ODT.
"""

from __future__ import annotations

import re
from pathlib import Path

from moduly.statistiky.jadro.export_model import (
    GrafExportu,
    PrehledExportu,
    SnimekExportuStatistik,
    zakazana_pole_snimku,
)
from moduly.statistiky.ui.vykresleni_grafu_exportu import png_bajty_grafu

_NEBEZPECNE_ZNAKY = re.compile(r"[^A-Za-z0-9._-]+")


def exportovat_png(
    snimek: SnimekExportuStatistik,
    adresar: Path | str,
) -> tuple[Path, ...]:
    """Zapíše každý graf snímku do samostatného PNG v cílovém adresáři."""
    if type(snimek) is not SnimekExportuStatistik:
        raise TypeError("PNG export vyžaduje SnimekExportuStatistik.")
    if zakazana_pole_snimku(snimek):
        raise ValueError("Snímek exportu není anonymní.")
    cil = Path(adresar)
    cil.mkdir(parents=True, exist_ok=True)
    soubory: list[Path] = []
    pouzite: set[str] = set()
    poradi = 1
    for prehled in snimek.prehledy:
        for graf in prehled.grafy:
            nazev = _jednoznacny_nazev(poradi, prehled, graf, pouzite)
            cesta = cil / nazev
            cesta.write_bytes(png_bajty_grafu(graf, prehled, snimek))
            soubory.append(cesta)
            poradi += 1
    return tuple(soubory)


def bezpecny_nazev_png(text: str) -> str:
    cleaned = _NEBEZPECNE_ZNAKY.sub("_", text).strip("._")
    return (cleaned or "graf")[:80]


def _jednoznacny_nazev(
    poradi: int,
    prehled: PrehledExportu,
    graf: GrafExportu,
    pouzite: set[str],
) -> str:
    zaklad = bezpecny_nazev_png(
        f"{poradi:02d}_{prehled.klic}_{prehled.zobrazeni}_{graf.klic}"
    )
    nazev = f"{zaklad}.png"
    cislo = 2
    while nazev in pouzite:
        nazev = f"{zaklad}_{cislo}.png"
        cislo += 1
    pouzite.add(nazev)
    return nazev
