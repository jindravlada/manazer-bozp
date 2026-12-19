"""CSV export statistického snímku.

Zapisuje jen hodnoty ze společného exportního modelu. Výpočty záložek
znovu nespouští. Kódování je UTF-8 s BOM, oddělovač středník a desetinná
čárka. Chybějící číslo zůstane prázdné, nula zůstane nula.
"""

from __future__ import annotations

import csv
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from moduly.statistiky.jadro.export_model import (
    BunkaExportu,
    GrafExportu,
    PrehledExportu,
    SloupecExportu,
    SnimekExportuStatistik,
    TabulkaExportu,
    ciselna_bunka,
    textova_bunka,
    zakazana_pole_snimku,
)
from moduly.statistiky.jadro.profil import NEOMEZENA_DELKA_DPN
from moduly.statistiky.sluzby.export_popisky import popisek_stavu

_NEBEZPECNE_ZNAKY = re.compile(r"[^A-Za-z0-9._-]+")
_CISLO = re.compile(r"^-?\d+(?:,\d+)?$")
_VZORCE = ("=", "+", "-", "@", "\t", "\r")
_REZIMY = {
    "spolecna": "Společné vyhodnocení",
    "ziva": "Pouze živá evidence",
    "historicka": "Pouze historická evidence",
}


def exportovat_csv(
    snimek: SnimekExportuStatistik,
    adresar: Path | str,
) -> tuple[Path, ...]:
    """Zapíše metadata a každou tabulku snímku do samostatného CSV."""
    if type(snimek) is not SnimekExportuStatistik:
        raise TypeError("CSV export vyžaduje SnimekExportuStatistik.")
    if zakazana_pole_snimku(snimek):
        raise ValueError("Snímek exportu není anonymní.")
    cil = Path(adresar)
    cil.mkdir(parents=True, exist_ok=True)
    soubory = [_zapsat_metadata(snimek, cil)]
    poradi = 1
    for prehled in snimek.prehledy:
        if prehled.karty:
            soubory.append(
                _zapsat_tabulku(
                    cil,
                    poradi,
                    prehled,
                    "karty",
                    _tabulka_karet(prehled),
                    snimek,
                )
            )
            poradi += 1
        for index, tabulka in enumerate(prehled.tabulky, start=1):
            soubory.append(
                _zapsat_tabulku(
                    cil,
                    poradi,
                    prehled,
                    f"tabulka_{index}",
                    tabulka,
                    snimek,
                )
            )
            poradi += 1
        for graf in prehled.grafy:
            soubory.append(
                _zapsat_tabulku(
                    cil,
                    poradi,
                    prehled,
                    f"graf_{graf.klic}",
                    _tabulka_grafu(graf),
                    snimek,
                )
            )
            poradi += 1
    return tuple(soubory)


def bezpecny_nazev_souboru(text: str) -> str:
    cleaned = _NEBEZPECNE_ZNAKY.sub("_", text).strip("._")
    return (cleaned or "export")[:80]


def _zapsat_metadata(snimek: SnimekExportuStatistik, adresar: Path) -> Path:
    cesta = adresar / "00_metadata.csv"
    radky = [
        ("Položka", "Hodnota"),
        ("Období od", _datum(snimek.filtry.zacatek)),
        ("Období do", _datum(snimek.filtry.konec)),
        ("Rozhodné datum", _datum(snimek.filtry.rozhodny_den)),
        ("Zdroj evidence", _REZIMY.get(snimek.filtry.rezim, snimek.filtry.rezim)),
        ("Metodický profil", snimek.filtry.metodika.nazev),
        ("Identifikátor profilu", snimek.filtry.metodika.identifikator),
        ("Den struktury zaměstnanců", _datum(snimek.filtry.den_struktury)),
        ("Den kvality zaměstnanců", _datum(snimek.filtry.den_kvality_zamestnancu)),
    ]
    otisk = snimek.filtry.metodika.otisk
    radky.extend(
        (
            ("Koeficient četnosti", _cislo(otisk.koeficient_cetnosti)),
            ("Koeficient LTIFR", _cislo(otisk.koeficient_ltifr)),
            ("Koeficient LTISR", _cislo(otisk.koeficient_ltisr)),
            ("Minimální délka DPN pro LTIFR", _cislo(otisk.minimalni_delka_dpn_ltifr)),
            ("Zahrnout smrtelné do LTIFR", _ano_ne(otisk.zahrnout_smrtelne_do_ltifr)),
            ("Minimální délka DPN pro součet", _cislo(otisk.minimalni_delka_dpn_soucet)),
            ("Zahrnout den vzniku úrazu", _ano_ne(otisk.zahrnout_den_vzniku_urazu)),
            ("Maximální délka DPN", _delka_dpn(otisk.maximalni_delka_dpn)),
            ("Metoda dnů DPN", otisk.metoda_dnu_dpn),
            ("Rozsah DPN", otisk.rozsah_dpn),
            ("Minimální délka hospitalizace", _cislo(otisk.minimalni_delka_hospitalizace)),
            (
                "Zahrnout den vzniku hospitalizace",
                _ano_ne(otisk.zahrnout_den_vzniku_hospitalizace),
            ),
            ("Metoda dnů hospitalizace", otisk.metoda_dnu_hospitalizace),
        )
    )
    for prehled in snimek.prehledy:
        radky.append((f"Přehled {prehled.nazev}", prehled.nazev_zobrazeni))
        radky.append((f"Stav {prehled.nazev}", popisek_stavu(prehled.stav)))
        radky.append((f"Informace {prehled.nazev}", prehled.informace))
        if prehled.den_vyhodnoceni is not None:
            radky.append(
                (f"Den vyhodnocení {prehled.nazev}", _datum(prehled.den_vyhodnoceni))
            )
        if not prehled.pouziva_obdobi:
            radky.append(
                (
                    f"Filtry období {prehled.nazev}",
                    "Společné filtry období se na tento přehled nepoužívají.",
                )
            )
        for duvod in prehled.duvody:
            radky.append((f"Důvod {prehled.nazev}", duvod))
        for poznamka in prehled.poznamky:
            radky.append((f"Poznámka {prehled.nazev}", poznamka))
    _zapsat_radky(cesta, radky)
    return cesta


def _zapsat_tabulku(
    adresar: Path,
    poradi: int,
    prehled: PrehledExportu,
    druh: str,
    tabulka: TabulkaExportu,
    snimek: SnimekExportuStatistik,
) -> Path:
    nazev = bezpecny_nazev_souboru(
        f"{poradi:02d}_{prehled.klic}_{prehled.zobrazeni}_{druh}"
    )
    cesta = adresar / f"{nazev}.csv"
    radky: list[tuple[str, ...]] = [
        ("Položka", "Hodnota"),
        ("Přehled", prehled.nazev),
        ("Zobrazení", prehled.nazev_zobrazeni),
        ("Stav přehledu", popisek_stavu(prehled.stav)),
        ("Období od", _datum(snimek.filtry.zacatek)),
        ("Období do", _datum(snimek.filtry.konec)),
        ("Rozhodné datum", _datum(snimek.filtry.rozhodny_den)),
        ("Zdroj evidence", _REZIMY.get(snimek.filtry.rezim, snimek.filtry.rezim)),
        ("Metodický profil", snimek.filtry.metodika.nazev),
        ("Tabulka", tabulka.nazev),
    ]
    if prehled.den_vyhodnoceni is not None:
        radky.append(("Den vyhodnocení", _datum(prehled.den_vyhodnoceni)))
    if prehled.volby.ukazatel:
        radky.append(("Ukazatel", prehled.volby.ukazatel))
    if prehled.volby.cleneni:
        radky.append(("Členění", prehled.volby.cleneni))
    if prehled.volby.druhe_cleneni:
        radky.append(("Druhé členění", prehled.volby.druhe_cleneni))
    if prehled.volby.oblast:
        radky.append(("Oblast", prehled.volby.oblast))
    radky.append(())
    zahlavi = []
    for sloupec in tabulka.sloupce:
        nazev_sloupce = sloupec.nazev
        if sloupec.jednotka:
            nazev_sloupce = f"{nazev_sloupce} [{sloupec.jednotka}]"
        zahlavi.append(nazev_sloupce)
    if _ma_stav_nebo_duvod(tabulka):
        zahlavi.extend(("Stav", "Důvod"))
    radky.append(tuple(zahlavi))
    for radek in tabulka.radky:
        hodnoty = [
            _bunka(bunka, sloupec)
            for bunka, sloupec in zip(radek, tabulka.sloupce, strict=False)
        ]
        if _ma_stav_nebo_duvod(tabulka):
            stav = next((bunka.stav for bunka in radek if bunka.stav), "") or ""
            duvod = next((bunka.duvod for bunka in radek if bunka.duvod), "") or ""
            hodnoty.extend((popisek_stavu(stav), duvod))
        radky.append(tuple(hodnoty))
    _zapsat_radky(cesta, radky)
    return cesta


def _tabulka_karet(prehled: PrehledExportu) -> TabulkaExportu:
    return TabulkaExportu(
        f"Karty – {prehled.nazev}",
        (
            SloupecExportu("ukazatel", "Ukazatel"),
            SloupecExportu("hodnota", "Hodnota"),
            SloupecExportu("jednotka", "Jednotka"),
            SloupecExportu("stav", "Stav"),
            SloupecExportu("duvod", "Důvod"),
        ),
        tuple(
            (
                textova_bunka(karta.nazev),
                ciselna_bunka(
                    karta.hodnota.hodnota,
                    stav=karta.hodnota.stav,
                    duvod=karta.hodnota.duvod,
                ),
                textova_bunka(karta.hodnota.jednotka),
                textova_bunka(popisek_stavu(karta.hodnota.stav)),
                textova_bunka(karta.hodnota.duvod or ""),
            )
            for karta in prehled.karty
        ),
    )


def _tabulka_grafu(graf: GrafExportu) -> TabulkaExportu:
    radky = []
    for rada in graf.rady:
        for bod in rada.body:
            radky.append(
                (
                    textova_bunka(rada.nazev),
                    textova_bunka(bod.popisek),
                    ciselna_bunka(bod.hodnota, stav=bod.stav, duvod=bod.doplnek or None),
                    textova_bunka(graf.jednotka),
                    textova_bunka(popisek_stavu(bod.stav)),
                    ciselna_bunka(bod.cil),
                    textova_bunka(bod.doplnek),
                )
            )
        for index, podil in enumerate(graf.kumulativni):
            popisek = rada.body[index].popisek if index < len(rada.body) else str(index + 1)
            radky.append(
                (
                    textova_bunka("Kumulativní podíl"),
                    textova_bunka(popisek),
                    ciselna_bunka(podil),
                    textova_bunka("%"),
                    textova_bunka(""),
                    ciselna_bunka(None),
                    textova_bunka(""),
                )
            )
    return TabulkaExportu(
        graf.nazev,
        (
            SloupecExportu("rada", "Řada"),
            SloupecExportu("popisek", "Popisek"),
            SloupecExportu("hodnota", "Hodnota", graf.jednotka),
            SloupecExportu("jednotka", "Jednotka"),
            SloupecExportu("stav", "Stav"),
            SloupecExportu("cil", "Cíl", graf.jednotka),
            SloupecExportu("doplnek", "Doplněk"),
        ),
        tuple(radky),
    )


def _ma_stav_nebo_duvod(tabulka: TabulkaExportu) -> bool:
    return any(bunka.stav or bunka.duvod for radek in tabulka.radky for bunka in radek)


def _bunka(bunka: BunkaExportu, sloupec: SloupecExportu | None = None) -> str:
    if bunka.ciselna:
        return _cislo(bunka.hodnota)
    text = bunka.text or ""
    if sloupec is not None and sloupec.nazev == "Stav":
        text = popisek_stavu(text)
    return _text(text)


def _cislo(hodnota: int | Decimal | float | None) -> str:
    if hodnota is None:
        return ""
    if type(hodnota) is bool:
        raise TypeError("Logická hodnota není číslo exportu.")
    if type(hodnota) is int:
        return str(hodnota)
    if type(hodnota) is Decimal:
        text = format(hodnota, "f")
    else:
        text = format(Decimal(str(hodnota)), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _text(hodnota: str) -> str:
    if hodnota.startswith(_VZORCE):
        return "'" + hodnota
    return hodnota


def _bunka_csv(hodnota: str) -> str:
    if _CISLO.fullmatch(hodnota):
        return hodnota
    return _text(hodnota)


def _datum(den: date) -> str:
    return f"{den.day:02d}.{den.month:02d}.{den.year}"


def _ano_ne(hodnota: bool) -> str:
    return "Ano" if hodnota else "Ne"


def _delka_dpn(hodnota) -> str:
    if hodnota is NEOMEZENA_DELKA_DPN:
        return "Neomezená"
    return _cislo(hodnota)


def _zapsat_radky(cesta: Path, radky: list[tuple[str, ...]]) -> None:
    with cesta.open("w", encoding="utf-8-sig", newline="") as soubor:
        zapis = csv.writer(soubor, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        for radek in radky:
            zapis.writerow([_bunka_csv(hodnota) for hodnota in radek])
