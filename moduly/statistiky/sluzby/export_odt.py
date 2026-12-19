"""Export statistické zprávy do ODT.

Čte jen společný exportní snímek. Výpočty záložek znovu nespouští.
Grafy vykreslí stejným mechanismem jako dávkový PNG export.
"""

from __future__ import annotations

import html
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from core.export.odt_engine import OdtExportEngine, OdtXmlFragment
from core.services.storage_service import storage_service
from moduly.nastaveni.sluzby.settings_service import settings_service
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
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
)
from moduly.statistiky.ui.vykresleni_grafu_exportu import png_bajty_grafu

TEMPLATE_NAME = "StatistickaZprava.odt"
TEMPLATE_SUBDIR = "exporty"
_REZIMY = {
    "spolecna": "Společné vyhodnocení",
    "ziva": "Pouze živá evidence",
    "historicka": "Pouze historická evidence",
}
_STAVY = {
    STAV_UPLNY_ZOBRAZENI: "Úplný",
    STAV_NEUPLNY_ZOBRAZENI: "Neúplný",
    STAV_PRUBEZNY_ZOBRAZENI: "Průběžný",
    STAV_NEDOSTUPNY_ZOBRAZENI: "Nedostupný",
}
_MAX_SIRKA_GRAFU_CM = 16.0
_MAX_VYSKA_GRAFU_CM = 10.4
_MAX_VYSKA_PRAZDNEHO_GRAFU_CM = 6.6


def exportovat_odt(
    snimek: SnimekExportuStatistik,
    cesta: Path | str,
    *,
    zahrnout_grafy: bool = True,
    nazev_organizace: str | None = None,
) -> Path:
    """Vytvoří jeden ODT dokument ze všech přehledů snímku."""
    if type(snimek) is not SnimekExportuStatistik:
        raise TypeError("ODT export vyžaduje SnimekExportuStatistik.")
    if zakazana_pole_snimku(snimek):
        raise ValueError("Snímek exportu není anonymní.")
    cil = Path(cesta)
    cil.parent.mkdir(parents=True, exist_ok=True)
    sablona = pripravit_sablonu()
    with tempfile.TemporaryDirectory(prefix="statistiky-odt-grafy-") as tmp:
        hodnoty = _hodnoty(
            snimek,
            Path(tmp),
            zahrnout_grafy=zahrnout_grafy,
            nazev_organizace=nazev_organizace,
        )
        OdtExportEngine().render(sablona, cil, hodnoty)
    return cil


def pripravit_sablonu() -> Path:
    """Vrátí uživatelskou kopii šablony. Upravenou kopii nepřepíše."""
    storage_service.ensure_structure()
    cesta = storage_service.resolve_editable_template(
        TEMPLATE_SUBDIR,
        TEMPLATE_NAME,
    )
    if not cesta.exists():
        bundled = storage_service.bundled_template_file(
            TEMPLATE_SUBDIR,
            TEMPLATE_NAME,
        )
        if bundled is None or not bundled.exists():
            bundled = (
                Path(__file__).resolve().parents[1]
                / "templates"
                / TEMPLATE_SUBDIR
                / TEMPLATE_NAME
            )
        if not bundled.exists():
            raise FileNotFoundError("Výchozí šablona statistické zprávy nebyla nalezena.")
        cesta.parent.mkdir(parents=True, exist_ok=True)
        cesta.write_bytes(bundled.read_bytes())
    return cesta


def _hodnoty(
    snimek: SnimekExportuStatistik,
    tmp: Path,
    *,
    zahrnout_grafy: bool,
    nazev_organizace: str | None,
) -> dict[str, object]:
    organizace = (nazev_organizace if nazev_organizace is not None else _nazev_organizace()).strip()
    obrazky: list[tuple[str, Path]] = []
    xml = _obsah_zpravy(snimek, tmp, obrazky, zahrnout_grafy=zahrnout_grafy)
    return {
        "nazev_organizace": organizace or "neuvedeno",
        "obdobi": f"{_datum(snimek.filtry.zacatek)} – {_datum(snimek.filtry.konec)}",
        "rozhodne_datum": _datum(snimek.filtry.rozhodny_den),
        "zdroj_evidence": _REZIMY.get(snimek.filtry.rezim, snimek.filtry.rezim),
        "metodicky_profil": snimek.filtry.metodika.nazev,
        "obsah_zpravy": OdtXmlFragment(xml, tuple(obrazky)),
    }


def _obsah_zpravy(
    snimek: SnimekExportuStatistik,
    tmp: Path,
    obrazky: list[tuple[str, Path]],
    *,
    zahrnout_grafy: bool,
) -> str:
    casti = [
        _nadpis("Obsah zprávy", uroven=1),
        _odstavec(
            "Zpráva shrnuje vybrané statistické přehledy. Chybějící údaj zůstává "
            "prázdný a není nahrazen nulou. Nula znamená zjištěnou nulovou hodnotu."
        ),
    ]
    for index, prehled in enumerate(snimek.prehledy, start=1):
        casti.append(_kapitola(index, prehled, snimek, tmp, obrazky, zahrnout_grafy))
    return "".join(casti)


def _kapitola(
    poradi: int,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
    tmp: Path,
    obrazky: list[tuple[str, Path]],
    zahrnout_grafy: bool,
) -> str:
    nazev = prehled.nazev
    if prehled.nazev_zobrazeni and prehled.nazev_zobrazeni != prehled.nazev:
        nazev = f"{prehled.nazev} – {prehled.nazev_zobrazeni}"
    casti = [_nadpis(f"{poradi}. {nazev}", uroven=1)]
    if prehled.pouziva_obdobi:
        uvod = (
            f"Sledované období {_datum(snimek.filtry.zacatek)} – "
            f"{_datum(snimek.filtry.konec)}. Rozhodné datum "
            f"{_datum(snimek.filtry.rozhodny_den)}."
        )
        klic_data = _datum(snimek.filtry.rozhodny_den)
    else:
        den = prehled.den_vyhodnoceni or snimek.filtry.den_struktury
        uvod = (
            f"Vyhodnoceno k {_datum(den)}. Společné filtry období se na tento "
            "přehled nepoužívají."
        )
        klic_data = _datum(den)
    if not (prehled.informace and klic_data in prehled.informace):
        casti.append(_odstavec(uvod))
    if prehled.informace:
        casti.append(_odstavec(prehled.informace))
    casti.append(_odstavec(f"Stav přehledu: {_stav(prehled.stav)}.", styl="Note"))
    if prehled.karty:
        casti.append(_nadpis("Souhrnné ukazatele", uroven=2))
        casti.append(_tabulka(_tabulka_karet(prehled), f"Karty{poradi}"))
    for index, tabulka in enumerate(prehled.tabulky, start=1):
        if prehled.karty and tabulka.nazev.startswith("Ukazatele"):
            continue
        casti.append(_nadpis(tabulka.nazev, uroven=2))
        casti.append(_tabulka(tabulka, f"Tabulka{poradi}_{index}"))
    if zahrnout_grafy:
        for index, graf in enumerate(prehled.grafy, start=1):
            cesta = tmp / f"graf_{poradi}_{index}.png"
            cesta.write_bytes(png_bajty_grafu(graf, prehled, snimek))
            archive = f"Pictures/graf_{poradi}_{index}.png"
            obrazky.append((archive, cesta))
            casti.append(_nadpis(graf.nazev, uroven=2))
            if graf.jednotka:
                casti.append(
                    _odstavec(f"Jednotka grafu: {graf.jednotka}.", styl="ChartKeep")
                )
            casti.append(
                _obrazek(
                    archive,
                    cesta,
                    f"graf_{poradi}_{index}",
                    prazdny=_graf_bez_hodnot(graf),
                )
            )
    poznamky = [*prehled.duvody, *prehled.poznamky]
    if poznamky:
        casti.append(_nadpis("Metodika a úplnost dat", uroven=2))
        for poznamka in poznamky:
            if poznamka:
                casti.append(_odstavec(poznamka, styl="Note"))
    return "".join(casti)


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
                ciselna_bunka(karta.hodnota.hodnota),
                textova_bunka(karta.hodnota.jednotka),
                textova_bunka(_stav(karta.hodnota.stav)),
                textova_bunka(karta.hodnota.duvod or ""),
            )
            for karta in prehled.karty
        ),
    )


def _tabulka(tabulka: TabulkaExportu, nazev: str) -> str:
    sloupce, doplnit_stav, doplnit_duvod = _sloupce_se_stavem(tabulka)
    zahlavi = "".join(
        _bunka_zahlavi(
            sloupec.nazev if not sloupec.jednotka else f"{sloupec.nazev} [{sloupec.jednotka}]"
        )
        for sloupec in sloupce
    )
    radky = [
        "<table:table-header-rows>"
        f'<table:table-row table:style-name="StatHeaderRow">{zahlavi}</table:table-row>'
        "</table:table-header-rows>"
    ]
    for index, radek in enumerate(tabulka.radky):
        hodnoty = list(radek)
        if doplnit_stav or doplnit_duvod:
            stav = next((bunka.stav for bunka in radek if bunka.stav), "") or ""
            duvod = next((bunka.duvod for bunka in radek if bunka.duvod), "") or ""
            if doplnit_stav:
                hodnoty.append(textova_bunka(_stav(stav) if stav else ""))
            if doplnit_duvod:
                hodnoty.append(textova_bunka(duvod))
        styl = "StatCellAlt" if index % 2 else "StatCell"
        bunky = "".join(
            _bunka(hodnota, styl, sloupec)
            for hodnota, sloupec in zip(hodnoty, sloupce, strict=False)
        )
        radky.append(
            f'<table:table-row table:style-name="StatBodyRow">{bunky}</table:table-row>'
        )
    sloupce_xml = "".join(
        f'<table:table-column table:style-name="{_styl_sloupce(sloupec, index)}"/>'
        for index, sloupec in enumerate(sloupce)
    )
    return (
        f'<table:table table:name="{html.escape(nazev)}" table:style-name="StatTable">'
        f"{sloupce_xml}{''.join(radky)}</table:table>"
    )


def _sloupce_se_stavem(
    tabulka: TabulkaExportu,
) -> tuple[list[SloupecExportu], bool, bool]:
    sloupce = list(tabulka.sloupce)
    nazvy = {sloupec.nazev for sloupec in sloupce}
    ma_stav = any(bunka.stav or bunka.duvod for radek in tabulka.radky for bunka in radek)
    doplnit_stav = ma_stav and "Stav" not in nazvy
    doplnit_duvod = ma_stav and "Důvod" not in nazvy
    if doplnit_stav:
        sloupce.append(SloupecExportu("stav", "Stav"))
    if doplnit_duvod:
        sloupce.append(SloupecExportu("duvod", "Důvod"))
    return sloupce, doplnit_stav, doplnit_duvod


def _bunka_zahlavi(text: str) -> str:
    return (
        '<table:table-cell table:style-name="StatHeaderCell" office:value-type="string">'
        f'<text:p text:style-name="Table_20_Heading">{_xml(text)}</text:p>'
        "</table:table-cell>"
    )


def _bunka(bunka: BunkaExportu, styl: str, sloupec: SloupecExportu) -> str:
    return (
        f'<table:table-cell table:style-name="{styl}" office:value-type="string">'
        f'<text:p text:style-name="Table_20_Contents">{_xml(_text_bunky(bunka, sloupec))}</text:p>'
        "</table:table-cell>"
    )


def _text_bunky(bunka: BunkaExportu, sloupec: SloupecExportu) -> str:
    if bunka.ciselna:
        return _cislo(bunka.hodnota)
    text = bunka.text or ""
    if sloupec.nazev == "Stav":
        return _stav(text)
    return text


def _obrazek(archive: str, zdroj: Path, nazev: str, *, prazdny: bool = False) -> str:
    sirka, vyska = _rozmer_obrazku(zdroj, prazdny=prazdny)
    href = html.escape(archive, quote=True)
    return (
        '<text:p text:style-name="ChartImage">'
        f'<draw:frame draw:style-name="StatImage" draw:name="{html.escape(nazev)}" '
        f'text:anchor-type="as-char" svg:width="{sirka:.2f}cm" svg:height="{vyska:.2f}cm" '
        'draw:z-index="0">'
        f'<draw:image xlink:href="{href}" xlink:type="simple" '
        'xlink:show="embed" xlink:actuate="onLoad"/>'
        "</draw:frame></text:p>"
    )


def _rozmer_obrazku(cesta: Path, *, prazdny: bool = False) -> tuple[float, float]:
    sirka_px, vyska_px = 1600, 1032
    try:
        from PIL import Image

        with Image.open(cesta) as obrazek:
            sirka_px, vyska_px = obrazek.size
    except Exception:
        pass
    max_vyska = _MAX_VYSKA_PRAZDNEHO_GRAFU_CM if prazdny else _MAX_VYSKA_GRAFU_CM
    if sirka_px <= 0 or vyska_px <= 0:
        return _MAX_SIRKA_GRAFU_CM, min(max_vyska, _MAX_SIRKA_GRAFU_CM * 0.65)
    sirka_cm = sirka_px * 2.54 / 192.0
    vyska_cm = vyska_px * 2.54 / 192.0
    meritko = min(
        _MAX_SIRKA_GRAFU_CM / sirka_cm,
        max_vyska / vyska_cm,
        1.0,
    )
    return sirka_cm * meritko, vyska_cm * meritko


def _styl_sloupce(sloupec: SloupecExportu, index: int) -> str:
    if sloupec.nazev in {"Důvod", "Poznámka", "Ukazatel", "Skupina"} or index == 0:
        return "StatColWide"
    if sloupec.nazev in {"Hodnota", "Stav", "Jednotka", "Počet"}:
        return "StatColNarrow"
    return "StatColMid"


def _graf_bez_hodnot(graf: GrafExportu) -> bool:
    body = [bod for rada in graf.rady for bod in rada.body]
    return bool(body) and all(bod.hodnota is None for bod in body)


def _nadpis(text: str, *, uroven: int) -> str:
    styl = "Heading_20_1" if uroven == 1 else "Heading_20_2"
    return f'<text:p text:style-name="{styl}">{_xml(text)}</text:p>'


def _odstavec(text: str, *, styl: str = "Text_20_body") -> str:
    return f'<text:p text:style-name="{styl}">{_xml(text)}</text:p>'


def _xml(text: str) -> str:
    return html.escape(text or "", quote=False).replace("\n", "<text:line-break/>")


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


def _stav(stav: str) -> str:
    return _STAVY.get(stav, stav)


def _datum(den: date) -> str:
    return f"{den.day:02d}.{den.month:02d}.{den.year}"


def _nazev_organizace() -> str:
    employer = settings_service.get_employer()
    if employer is None:
        return ""
    return (employer.name or "").strip()
