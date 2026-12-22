"""Export statistické zprávy do ODT.

Čte jen společný exportní snímek. Výpočty záložek znovu nespouští.
Grafy vykreslí stejným mechanismem jako dávkový PNG export.
"""

from __future__ import annotations

import html
import tempfile
import zipfile
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from core.export.odt_engine import OdtExportEngine, OdtXmlFragment
from core.services.storage_service import storage_service
from moduly.nastaveni.sluzby.settings_service import settings_service
from moduly.statistiky.jadro.export_model import (
    PREHLED_STRUKTURA,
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
from moduly.statistiky.sluzby.export_popisky import (
    jednotka_s_koeficientem,
    popisek_stavu,
)
from moduly.statistiky.ui.vykresleni_grafu_exportu import png_bajty_grafu

TEMPLATE_NAME = "StatistickaZprava.odt"
TEMPLATE_SUBDIR = "exporty"
_REZIMY = {
    "spolecna": "Společné vyhodnocení",
    "ziva": "Pouze živá evidence",
    "historicka": "Pouze historická evidence",
}
_MAX_SIRKA_GRAFU_CM = 16.0
_MAX_VYSKA_GRAFU_CM = 10.4
_MAX_VYSKA_PRAZDNEHO_GRAFU_CM = 6.6
_SIRKA_TABULKY_CM = 17.4
_MAX_RADKU_KRATKE_TABULKY = 8
_POZNAMKA_DELKY_MESICE = "Průměrná délka zaměstnání zůstává v dokončených měsících."
_STYL_CISLA = (
    '<style:style style:name="Table_20_Number" style:display-name="Table Number" '
    'style:family="paragraph" style:parent-style-name="Table_20_Contents">'
    '<style:paragraph-properties fo:text-align="end"/>'
    "</style:style>"
)
_STYL_KRATKE_TABULKY = (
    '<style:style style:name="StatTableKeep" style:family="table">'
    '<style:table-properties style:width="17.4cm" table:align="margins" '
    'style:may-break-between-rows="false"/>'
    "</style:style>"
)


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
    styly_sloupcu: list[str] = []
    with tempfile.TemporaryDirectory(prefix="statistiky-odt-grafy-") as tmp:
        hodnoty = _hodnoty(
            snimek,
            Path(tmp),
            styly_sloupcu,
            zahrnout_grafy=zahrnout_grafy,
            nazev_organizace=nazev_organizace,
        )
        OdtExportEngine().render(sablona, cil, hodnoty)
    _doplnit_styly_odt(cil, styly_sloupcu)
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
    styly_sloupcu: list[str],
    *,
    zahrnout_grafy: bool,
    nazev_organizace: str | None,
) -> dict[str, object]:
    organizace = (nazev_organizace if nazev_organizace is not None else _nazev_organizace()).strip()
    obrazky: list[tuple[str, Path]] = []
    xml = _obsah_zpravy(
        snimek,
        tmp,
        obrazky,
        styly_sloupcu,
        zahrnout_grafy=zahrnout_grafy,
    )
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
    styly_sloupcu: list[str],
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
        casti.append(
            _kapitola(index, prehled, snimek, tmp, obrazky, styly_sloupcu, zahrnout_grafy)
        )
    return "".join(casti)


def _kapitola(
    poradi: int,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
    tmp: Path,
    obrazky: list[tuple[str, Path]],
    styly_sloupcu: list[str],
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
        casti.append(
            _tabulka(
                _tabulka_karet(prehled, snimek),
                f"Karty{poradi}",
                styly_sloupcu,
                snimek,
                prehled,
            )
        )
    for index, tabulka in enumerate(prehled.tabulky, start=1):
        if prehled.karty and tabulka.nazev.startswith("Ukazatele"):
            continue
        casti.append(_nadpis(tabulka.nazev, uroven=2))
        casti.append(
            _tabulka(tabulka, f"Tabulka{poradi}_{index}", styly_sloupcu, snimek, prehled)
        )
    if zahrnout_grafy:
        for index, graf in enumerate(prehled.grafy, start=1):
            cesta = tmp / f"graf_{poradi}_{index}.png"
            cesta.write_bytes(png_bajty_grafu(graf, prehled, snimek, pro_odt=True))
            archive = f"Pictures/graf_{poradi}_{index}.png"
            obrazky.append((archive, cesta))
            casti.append(_nadpis(graf.nazev, uroven=2))
            casti.append(
                _obrazek(
                    archive,
                    cesta,
                    f"graf_{poradi}_{index}",
                    prazdny=_graf_bez_hodnot(graf),
                )
            )
    poznamky = _poznamky_kapitoly(prehled)
    if poznamky:
        casti.append(_nadpis("Metodika a úplnost dat", uroven=2))
        for poznamka in poznamky:
            casti.append(_odstavec(poznamka, styl="Note"))
    return "".join(casti)


def _poznamky_kapitoly(prehled: PrehledExportu) -> tuple[str, ...]:
    duvody_karet = {
        (karta.hodnota.duvod or "").strip()
        for karta in prehled.karty
        if karta.hodnota.duvod
    }
    informace = (prehled.informace or "").strip()
    vysledek: list[str] = []
    videne: set[str] = set()
    for poznamka in (*prehled.duvody, *prehled.poznamky):
        text = (poznamka or "").strip()
        if not text or text in videne:
            continue
        if text in duvody_karet:
            continue
        if informace and (text == informace or text in informace):
            continue
        if text in _REZIMY.values():
            continue
        if text == _POZNAMKA_DELKY_MESICE:
            continue
        videne.add(text)
        vysledek.append(text)
    return tuple(vysledek)


def _tabulka_karet(prehled: PrehledExportu, snimek: SnimekExportuStatistik) -> TabulkaExportu:
    radky = []
    for karta in prehled.karty:
        hodnota, jednotka = _zobrazeni_karty(karta, prehled, snimek)
        if karta.hodnota.horni_hranice and hodnota is not None:
            bunka = textova_bunka(f"nejvýše {hodnota}")
        elif karta.hodnota.dolni_hranice and hodnota is not None:
            bunka = textova_bunka(f"nejméně {hodnota}")
        else:
            bunka = ciselna_bunka(hodnota)
        radky.append(
            (
                textova_bunka(karta.nazev),
                bunka,
                textova_bunka(jednotka),
                textova_bunka(_stav(karta.hodnota.stav)),
                textova_bunka(karta.hodnota.duvod or ""),
            )
        )
    return TabulkaExportu(
        f"Karty – {prehled.nazev}",
        (
            SloupecExportu("ukazatel", "Ukazatel"),
            SloupecExportu("hodnota", "Hodnota"),
            SloupecExportu("jednotka", "Jednotka"),
            SloupecExportu("stav", "Stav"),
            SloupecExportu("duvod", "Důvod"),
        ),
        tuple(radky),
    )


def _zobrazeni_karty(karta, prehled: PrehledExportu, snimek: SnimekExportuStatistik):
    hodnota = karta.hodnota.hodnota
    if prehled.klic == PREHLED_STRUKTURA and karta.klic == "prumerna_delka":
        if hodnota is None:
            return None, "let"
        leta = (hodnota if type(hodnota) is Decimal else Decimal(str(hodnota))) / Decimal(12)
        return leta.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), "let"
    return hodnota, jednotka_s_koeficientem(
        karta.hodnota.jednotka,
        snimek,
        nazev=karta.nazev,
        klic=karta.klic,
    )


def _tabulka(
    tabulka: TabulkaExportu,
    nazev: str,
    styly_sloupcu: list[str],
    snimek: SnimekExportuStatistik,
    prehled: PrehledExportu,
) -> str:
    sloupce, doplnit_stav, doplnit_duvod = _sloupce_se_stavem(tabulka)
    sloupce = [
        SloupecExportu(
            sloupec.klic,
            sloupec.nazev,
            None
            if not sloupec.jednotka
            else jednotka_s_koeficientem(
                sloupec.jednotka,
                snimek,
                nazev=tabulka.nazev,
                klic=sloupec.klic,
                ukazatel=prehled.volby.ukazatel or "",
            ),
        )
        for sloupec in sloupce
    ]
    zahlavi_texty = [
        sloupec.nazev if not sloupec.jednotka else f"{sloupec.nazev} [{sloupec.jednotka}]"
        for sloupec in sloupce
    ]
    zahlavi = "".join(_bunka_zahlavi(text) for text in zahlavi_texty)
    radky = [
        "<table:table-header-rows>"
        f'<table:table-row table:style-name="StatHeaderRow">{zahlavi}</table:table-row>'
        "</table:table-header-rows>"
    ]
    texty_radku: list[list[str]] = []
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
        texty = [
            _text_bunky(hodnota, sloupec, tabulka)
            for hodnota, sloupec in zip(hodnoty, sloupce, strict=False)
        ]
        texty_radku.append(texty)
        bunky = "".join(
            _bunka(hodnota, styl, sloupec, tabulka)
            for hodnota, sloupec in zip(hodnoty, sloupce, strict=False)
        )
        radky.append(
            f'<table:table-row table:style-name="StatBodyRow">{bunky}</table:table-row>'
        )
    sirky = _sirky_sloupcu(zahlavi_texty, texty_radku, sloupce, tabulka.nazev)
    sloupce_xml = []
    for index, sirka in enumerate(sirky):
        styl = f"StatW_{nazev}_{index}"
        styly_sloupcu.append(
            f'<style:style style:name="{html.escape(styl)}" style:family="table-column">'
            f'<style:table-column-properties style:column-width="{sirka:.2f}cm"/>'
            "</style:style>"
        )
        sloupce_xml.append(f'<table:table-column table:style-name="{html.escape(styl)}"/>')
    styl_tabulky = (
        "StatTableKeep" if len(tabulka.radky) <= _MAX_RADKU_KRATKE_TABULKY else "StatTable"
    )
    return (
        f'<table:table table:name="{html.escape(nazev)}" table:style-name="{styl_tabulky}">'
        f"{''.join(sloupce_xml)}{''.join(radky)}</table:table>"
    )


def _sirky_sloupcu(
    zahlavi: list[str],
    radky: list[list[str]],
    sloupce: list[SloupecExportu],
    nazev_tabulky: str = "",
) -> list[float]:
    if nazev_tabulky.startswith("Karty") and [sloupec.nazev for sloupec in sloupce] == [
        "Ukazatel",
        "Hodnota",
        "Jednotka",
        "Stav",
        "Důvod",
    ]:
        return _sirky_karet(radky)
    potreba = []
    for index, sloupec in enumerate(sloupce):
        delka = len(zahlavi[index])
        for radek in radky:
            if index < len(radek):
                delka = max(delka, min(len(radek[index]), 42))
        sirka = min(8.2, max(2.1, 0.42 + 0.20 * delka))
        if sloupec.nazev in {"Hodnota", "Počet"}:
            sirka = max(sirka, 2.3)
        elif sloupec.nazev == "Jednotka":
            sirka = max(sirka, 2.4)
        elif sloupec.nazev == "Stav":
            sirka = max(sirka, 2.5)
        potreba.append(sirka)
    soucet = sum(potreba) or 1
    if soucet <= _SIRKA_TABULKY_CM:
        extra = _SIRKA_TABULKY_CM - soucet
        textove = [
            index
            for index, sloupec in enumerate(sloupce)
            if sloupec.nazev not in {"Hodnota", "Počet", "Stav", "Jednotka"}
        ] or list(range(len(sloupce)))
        for index in textove:
            potreba[index] += extra / len(textove)
        return potreba
    minima = [min(sirka, 2.1) for sirka in potreba]
    if sum(minima) >= _SIRKA_TABULKY_CM:
        return [_SIRKA_TABULKY_CM * sirka / soucet for sirka in potreba]
    zbytek = _SIRKA_TABULKY_CM - sum(minima)
    volne = [max(0.0, sirka - minimum) for sirka, minimum in zip(potreba, minima, strict=True)]
    soucet_volnych = sum(volne) or 1
    return [
        minimum + zbytek * volna / soucet_volnych
        for minimum, volna in zip(minima, volne, strict=True)
    ]


def _sirky_karet(radky: list[list[str]]) -> list[float]:
    delka_jednotky = max((len(radek[2]) for radek in radky if len(radek) > 2), default=8)
    delka_ukazatele = max((len(radek[0]) for radek in radky if radek), default=8)
    delka_stavu = max((len(radek[3]) for radek in radky if len(radek) > 3), default=5)
    delka_duvodu = max((len(radek[4]) for radek in radky if len(radek) > 4), default=5)
    sirka_hodnoty = 1.75
    sirka_stavu = min(2.70, max(2.40, 0.50 + 0.19 * delka_stavu))
    sirka_jednotky = min(5.10, max(2.15, 0.50 + 0.168 * delka_jednotky))
    zbytek = _SIRKA_TABULKY_CM - sirka_hodnoty - sirka_stavu - sirka_jednotky
    vaha_ukazatele = max(delka_ukazatele, 12)
    vaha_duvodu = max(delka_duvodu, 8)
    if delka_duvodu >= 28:
        vaha_duvodu *= 1.2
    sirka_ukazatele = zbytek * vaha_ukazatele / (vaha_ukazatele + vaha_duvodu)
    sirka_ukazatele = min(max(sirka_ukazatele, 4.1), zbytek - 3.0)
    sirka_duvodu = zbytek - sirka_ukazatele
    return [sirka_ukazatele, sirka_hodnoty, sirka_jednotky, sirka_stavu, sirka_duvodu]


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


def _bunka(
    bunka: BunkaExportu,
    styl: str,
    sloupec: SloupecExportu,
    tabulka: TabulkaExportu,
) -> str:
    styl_textu = "Table_20_Number" if bunka.ciselna else "Table_20_Contents"
    return (
        f'<table:table-cell table:style-name="{styl}" office:value-type="string">'
        f'<text:p text:style-name="{styl_textu}">{_xml(_text_bunky(bunka, sloupec, tabulka))}</text:p>'
        "</table:table-cell>"
    )


def _text_bunky(
    bunka: BunkaExportu,
    sloupec: SloupecExportu,
    tabulka: TabulkaExportu,
) -> str:
    if bunka.ciselna:
        if (
            tabulka.nazev.startswith("Karty")
            and sloupec.nazev == "Hodnota"
            and bunka.hodnota is not None
            and _je_delka_zamestnani(tabulka, bunka)
        ):
            return _cislo_let(bunka.hodnota)
        return _cislo(bunka.hodnota)
    text = bunka.text or ""
    if sloupec.nazev == "Stav":
        return _stav(text)
    return text


def _je_delka_zamestnani(tabulka: TabulkaExportu, bunka: BunkaExportu) -> bool:
    for radek in tabulka.radky:
        if len(radek) >= 2 and radek[1] is bunka:
            return (radek[0].text or "") == "Průměrná délka zaměstnání"
    return False


def _cislo_let(hodnota: int | Decimal | float) -> str:
    cislo = hodnota if type(hodnota) is Decimal else Decimal(str(hodnota))
    return format(cislo.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), "f").replace(".", ",")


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
    sirka_px, vyska_px = 1600, 900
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
    cislo = hodnota if type(hodnota) is Decimal else Decimal(str(hodnota))
    if cislo == cislo.to_integral_value():
        return str(int(cislo))
    zaokrouhlene = cislo.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if zaokrouhlene == zaokrouhlene.to_integral_value():
        return str(int(zaokrouhlene))
    return format(zaokrouhlene, "f").replace(".", ",")


def _stav(stav: str) -> str:
    return popisek_stavu(stav)


def _datum(den: date) -> str:
    return f"{den.day:02d}.{den.month:02d}.{den.year}"


def _nazev_organizace() -> str:
    employer = settings_service.get_employer()
    if employer is None:
        return ""
    return (employer.name or "").strip()


def _doplnit_styly_odt(cesta: Path, styly_sloupcu: list[str]) -> None:
    with zipfile.ZipFile(cesta, "r") as vstup:
        polozky = {info.filename: vstup.read(info.filename) for info in vstup.infolist()}
        poradi = [info.filename for info in vstup.infolist()]
    obsah = polozky["content.xml"].decode("utf-8")
    styly = "".join(styly_sloupcu)
    if styly:
        if "</office:automatic-styles>" in obsah:
            obsah = obsah.replace(
                "</office:automatic-styles>",
                styly + "</office:automatic-styles>",
                1,
            )
        elif "<office:body>" in obsah:
            obsah = obsah.replace(
                "<office:body>",
                f"<office:automatic-styles>{styly}</office:automatic-styles><office:body>",
                1,
            )
    polozky["content.xml"] = obsah.encode("utf-8")
    if "StatTableKeep" not in obsah:
        if "</office:automatic-styles>" in obsah:
            obsah = obsah.replace(
                "</office:automatic-styles>",
                _STYL_KRATKE_TABULKY + "</office:automatic-styles>",
                1,
            )
        polozky["content.xml"] = obsah.encode("utf-8")
    obsah = polozky["content.xml"].decode("utf-8")
    obsah = obsah.replace('fo:padding="0.12cm"', 'fo:padding="0.08cm"')
    obsah = obsah.replace('fo:padding="0.1cm"', 'fo:padding="0.06cm"')
    polozky["content.xml"] = obsah.encode("utf-8")
    styly_xml = polozky["styles.xml"].decode("utf-8")
    if "Table_20_Number" not in styly_xml:
        if "</office:styles>" in styly_xml:
            styly_xml = styly_xml.replace("</office:styles>", _STYL_CISLA + "</office:styles>", 1)
    styly_xml = styly_xml.replace(
        'style:name="Table_20_Contents" style:display-name="Table Contents" style:family="paragraph" style:parent-style-name="Standard">'
        '<style:paragraph-properties fo:margin-top="0.04cm" fo:margin-bottom="0.04cm"/>',
        'style:name="Table_20_Contents" style:display-name="Table Contents" style:family="paragraph" style:parent-style-name="Standard">'
        '<style:paragraph-properties fo:margin-top="0.02cm" fo:margin-bottom="0.02cm"/>',
    )
    polozky["styles.xml"] = styly_xml.encode("utf-8")
    with zipfile.ZipFile(cesta, "w") as vystup:
        for nazev in poradi:
            if nazev == "mimetype":
                info = zipfile.ZipInfo("mimetype")
                info.compress_type = zipfile.ZIP_STORED
                vystup.writestr(info, polozky[nazev])
            else:
                vystup.writestr(nazev, polozky[nazev])
