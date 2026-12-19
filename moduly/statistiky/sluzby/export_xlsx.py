"""XLSX export statistického snímku.

Zapisuje jen hodnoty ze společného exportního modelu. Výpočty záložek
znovu nespouští. Čísla zůstávají čísly, chybějící hodnota zůstane prázdná
a nula zůstane nula.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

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

_NEPLATNE_LISTY = re.compile(r'[:\\/?*\[\]]')
_VZORCE = ("=", "+", "-", "@", "\t", "\r")
_REZIMY = {
    "spolecna": "Společné vyhodnocení",
    "ziva": "Pouze živá evidence",
    "historicka": "Pouze historická evidence",
}
_ZAHLAVI_FILL = PatternFill("solid", fgColor="1F4E79")
_ZAHLAVI_FONT = Font(name="Calibri", bold=True, color="FFFFFF")
_TEXT_FONT = Font(name="Calibri", size=11)
_META_FILL = PatternFill("solid", fgColor="D6DCE4")
_OKRAJ = Border(
    left=Side(style="thin", color="B0B7C3"),
    right=Side(style="thin", color="B0B7C3"),
    top=Side(style="thin", color="B0B7C3"),
    bottom=Side(style="thin", color="B0B7C3"),
)
_ZALOMENI = Alignment(vertical="center", wrap_text=True)


def exportovat_xlsx(
    snimek: SnimekExportuStatistik,
    cesta: Path | str,
) -> Path:
    """Zapíše jeden sešit se všemi vybranými přehledy snímku."""
    if type(snimek) is not SnimekExportuStatistik:
        raise TypeError("XLSX export vyžaduje SnimekExportuStatistik.")
    if zakazana_pole_snimku(snimek):
        raise ValueError("Snímek exportu není anonymní.")
    cil = Path(cesta)
    cil.parent.mkdir(parents=True, exist_ok=True)
    sesit = Workbook()
    pouzite: set[str] = set()
    metadata = sesit.active
    metadata.title = _nazev_listu("Metadata", pouzite)
    _zapsat_metadata(metadata, snimek)
    poradi = 1
    for prehled in snimek.prehledy:
        if prehled.karty:
            list_karet = sesit.create_sheet(
                _nazev_listu(f"{poradi:02d} Karty {prehled.nazev}", pouzite)
            )
            _zapsat_tabulku(list_karet, prehled, _tabulka_karet(prehled), snimek)
            poradi += 1
        for tabulka in prehled.tabulky:
            list_tabulky = sesit.create_sheet(
                _nazev_listu(f"{poradi:02d} {tabulka.nazev}", pouzite)
            )
            _zapsat_tabulku(list_tabulky, prehled, tabulka, snimek)
            poradi += 1
        for graf in prehled.grafy:
            list_grafu = sesit.create_sheet(
                _nazev_listu(f"{poradi:02d} Graf {graf.nazev}", pouzite)
            )
            _zapsat_tabulku(list_grafu, prehled, _tabulka_grafu(graf), snimek)
            poradi += 1
    sesit.save(cil)
    return cil


def _zapsat_metadata(list_: Worksheet, snimek: SnimekExportuStatistik) -> None:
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
            ("Koeficient četnosti", otisk.koeficient_cetnosti),
            ("Koeficient LTIFR", otisk.koeficient_ltifr),
            ("Koeficient LTISR", otisk.koeficient_ltisr),
            ("Minimální délka DPN pro LTIFR", otisk.minimalni_delka_dpn_ltifr),
            ("Zahrnout smrtelné do LTIFR", _ano_ne(otisk.zahrnout_smrtelne_do_ltifr)),
            ("Minimální délka DPN pro součet", otisk.minimalni_delka_dpn_soucet),
            ("Zahrnout den vzniku úrazu", _ano_ne(otisk.zahrnout_den_vzniku_urazu)),
            ("Maximální délka DPN", _delka_dpn(otisk.maximalni_delka_dpn)),
            ("Metoda dnů DPN", otisk.metoda_dnu_dpn),
            ("Rozsah DPN", otisk.rozsah_dpn),
            ("Minimální délka hospitalizace", otisk.minimalni_delka_hospitalizace),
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
        if prehled.volby.ukazatel:
            radky.append((f"Ukazatel {prehled.nazev}", prehled.volby.ukazatel))
        if prehled.volby.cleneni:
            radky.append((f"Členění {prehled.nazev}", prehled.volby.cleneni))
        if prehled.volby.druhe_cleneni:
            radky.append((f"Druhé členění {prehled.nazev}", prehled.volby.druhe_cleneni))
        if prehled.volby.oblast:
            radky.append((f"Oblast {prehled.nazev}", prehled.volby.oblast))
        if prehled.den_vyhodnoceni is not None:
            radky.append((f"Den vyhodnocení {prehled.nazev}", _datum(prehled.den_vyhodnoceni)))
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
    for radek, (polozka, hodnota) in enumerate(radky, start=1):
        bunka_a = list_.cell(radek, 1, polozka)
        bunka_b = list_.cell(radek, 2)
        _zapsat_hodnotu(bunka_b, hodnota)
        for bunka in (bunka_a, bunka_b):
            bunka.font = _ZAHLAVI_FONT if radek == 1 else _TEXT_FONT
            bunka.alignment = _ZALOMENI
            bunka.border = _OKRAJ
            if radek == 1:
                bunka.fill = _ZAHLAVI_FILL
            elif radek % 2 == 0:
                bunka.fill = _META_FILL
        if radek == 1:
            bunka_a.fill = _ZAHLAVI_FILL
            bunka_b.fill = _ZAHLAVI_FILL
    list_.freeze_panes = "A2"
    list_.auto_filter.ref = f"A1:B{len(radky)}"
    list_.column_dimensions["A"].width = 42
    list_.column_dimensions["B"].width = 88
    list_.page_setup.orientation = "landscape"
    list_.page_setup.fitToPage = True
    list_.page_setup.fitToWidth = 1
    list_.page_setup.fitToHeight = 0
    list_.sheet_properties.pageSetUpPr.fitToPage = True
    list_.oddHeader.left.text = "Manažer BOZP – statistický export"
    list_.print_title_rows = "1:1"


def _zapsat_tabulku(
    list_: Worksheet,
    prehled: PrehledExportu,
    tabulka: TabulkaExportu,
    snimek: SnimekExportuStatistik,
) -> None:
    meta = [
        ("Přehled", prehled.nazev),
        ("Zobrazení", prehled.nazev_zobrazeni),
        ("Stav přehledu", popisek_stavu(prehled.stav)),
        ("Tabulka", tabulka.nazev),
        ("Období od", _datum(snimek.filtry.zacatek)),
        ("Období do", _datum(snimek.filtry.konec)),
        ("Rozhodné datum", _datum(snimek.filtry.rozhodny_den)),
        ("Zdroj evidence", _REZIMY.get(snimek.filtry.rezim, snimek.filtry.rezim)),
        ("Metodický profil", snimek.filtry.metodika.nazev),
    ]
    if prehled.den_vyhodnoceni is not None:
        meta.append(("Den vyhodnocení", _datum(prehled.den_vyhodnoceni)))
    for radek, (polozka, hodnota) in enumerate(meta, start=1):
        list_.cell(radek, 1, polozka).font = Font(name="Calibri", bold=True, size=11)
        _zapsat_hodnotu(list_.cell(radek, 2), hodnota)
        list_.cell(radek, 1).alignment = _ZALOMENI
        list_.cell(radek, 2).alignment = _ZALOMENI
        list_.cell(radek, 2).font = _TEXT_FONT
    zahlavi_radek = len(meta) + 2
    sloupce, doplnit_stav, doplnit_duvod = _sloupce_se_stavem(tabulka)
    for sloupec, popis in enumerate(sloupce, start=1):
        nazev = popis.nazev if not popis.jednotka else f"{popis.nazev} [{popis.jednotka}]"
        bunka = list_.cell(zahlavi_radek, sloupec, nazev)
        bunka.font = _ZAHLAVI_FONT
        bunka.fill = _ZAHLAVI_FILL
        bunka.alignment = Alignment(vertical="center", wrap_text=True, horizontal="center")
        bunka.border = _OKRAJ
    for offset, radek in enumerate(tabulka.radky, start=1):
        hodnoty = list(radek)
        if doplnit_stav or doplnit_duvod:
            stav = next((bunka.stav for bunka in radek if bunka.stav), "") or ""
            duvod = next((bunka.duvod for bunka in radek if bunka.duvod), "") or ""
            if doplnit_stav:
                hodnoty.append(textova_bunka(popisek_stavu(stav)))
            if doplnit_duvod:
                hodnoty.append(textova_bunka(duvod))
        for sloupec, bunka in enumerate(hodnoty, start=1):
            cil = list_.cell(zahlavi_radek + offset, sloupec)
            _zapsat_bunku(cil, bunka, sloupce[sloupec - 1] if sloupec <= len(sloupce) else None)
            cil.font = _TEXT_FONT
            cil.alignment = _ZALOMENI
            cil.border = _OKRAJ
            if offset % 2 == 0:
                cil.fill = PatternFill("solid", fgColor="F3F6FA")
    posledni_radek = zahlavi_radek + len(tabulka.radky)
    posledni_sloupec = get_column_letter(len(sloupce))
    list_.freeze_panes = f"A{zahlavi_radek + 1}"
    if tabulka.radky:
        list_.auto_filter.ref = f"A{zahlavi_radek}:{posledni_sloupec}{posledni_radek}"
    _nastavit_sirky(list_, sloupce, tabulka)
    list_.page_setup.orientation = "landscape"
    list_.page_setup.fitToPage = True
    list_.page_setup.fitToWidth = 1
    list_.page_setup.fitToHeight = 0
    list_.sheet_properties.pageSetUpPr.fitToPage = True
    list_.print_title_rows = f"{zahlavi_radek}:{zahlavi_radek}"
    list_.oddHeader.left.text = f"{prehled.nazev} – {tabulka.nazev}"
    list_.sheet_view.showGridLines = False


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
    if graf.kumulativni:
        popisky = graf.rady[0].body if graf.rady else ()
        for index, podil in enumerate(graf.kumulativni):
            popisek = popisky[index].popisek if index < len(popisky) else str(index + 1)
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


def _zapsat_bunku(cil, bunka: BunkaExportu, sloupec: SloupecExportu | None = None) -> None:
    if bunka.ciselna:
        _zapsat_hodnotu(cil, bunka.hodnota)
        return
    text = bunka.text or ""
    if sloupec is not None and sloupec.nazev == "Stav":
        text = popisek_stavu(text)
    _zapsat_hodnotu(cil, text)


def _zapsat_hodnotu(cil, hodnota) -> None:
    if hodnota is None:
        cil.value = None
        return
    if type(hodnota) is bool:
        cil.value = _ano_ne(hodnota)
        return
    if type(hodnota) is int:
        cil.value = hodnota
        cil.number_format = "0"
        return
    if type(hodnota) is Decimal:
        cil.value = hodnota
        cil.number_format = _format_cisla(hodnota)
        return
    if type(hodnota) is float:
        cil.value = hodnota
        cil.number_format = _format_cisla(hodnota)
        return
    text = str(hodnota)
    cil.value = text
    if text.startswith(_VZORCE):
        cil.data_type = "s"


def _ma_stav_nebo_duvod(tabulka: TabulkaExportu) -> bool:
    return any(bunka.stav or bunka.duvod for radek in tabulka.radky for bunka in radek)


def _sloupce_se_stavem(
    tabulka: TabulkaExportu,
) -> tuple[list[SloupecExportu], bool, bool]:
    sloupce = list(tabulka.sloupce)
    nazvy = {sloupec.nazev for sloupec in sloupce}
    doplnit_stav = _ma_stav_nebo_duvod(tabulka) and "Stav" not in nazvy
    doplnit_duvod = _ma_stav_nebo_duvod(tabulka) and "Důvod" not in nazvy
    if doplnit_stav:
        sloupce.append(SloupecExportu("stav", "Stav"))
    if doplnit_duvod:
        sloupce.append(SloupecExportu("duvod", "Důvod"))
    return sloupce, doplnit_stav, doplnit_duvod


def _nastavit_sirky(list_: Worksheet, sloupce, tabulka: TabulkaExportu) -> None:
    for index, sloupec in enumerate(sloupce, start=1):
        sirka = max(len(sloupec.nazev) + 4, 12)
        for radek in tabulka.radky:
            if index <= len(radek):
                bunka = radek[index - 1]
                text = "" if bunka.ciselna else (bunka.text or "")
                if bunka.ciselna and bunka.hodnota is not None:
                    text = str(bunka.hodnota)
                sirka = max(sirka, min(len(text) + 2, 48))
        list_.column_dimensions[get_column_letter(index)].width = min(sirka, 48)


def _nazev_listu(text: str, pouzite: set[str]) -> str:
    zaklad = _NEPLATNE_LISTY.sub("_", text).strip() or "List"
    zaklad = zaklad[:31]
    nazev = zaklad
    poradi = 2
    while nazev in pouzite:
        pripona = f" {poradi}"
        nazev = f"{zaklad[: 31 - len(pripona)]}{pripona}"
        poradi += 1
    pouzite.add(nazev)
    return nazev


def _format_cisla(hodnota: Decimal | float) -> str:
    cislo = hodnota if type(hodnota) is Decimal else Decimal(str(hodnota))
    if cislo == cislo.to_integral_value():
        return "0"
    return "0.00"


def _datum(den: date) -> str:
    return f"{den.day:02d}.{den.month:02d}.{den.year}"


def _ano_ne(hodnota: bool) -> str:
    return "Ano" if hodnota else "Ne"


def _delka_dpn(hodnota):
    if hodnota is NEOMEZENA_DELKA_DPN:
        return "Neomezená"
    return hodnota
