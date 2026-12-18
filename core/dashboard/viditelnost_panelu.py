"""Viditelnost a uspořádání panelů pracovní plochy.

Ukládá se do konfigurace/rozhrani.ini. Chybějící klíč viditelnosti znamená
viditelný panel. Chybějící uspořádání znamená výchozí sloupce.
Hlavička pracovní plochy se sem nezapisuje a skrýt nejde.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QSettings

# Pořadí odpovídá čtení plochy: horní řada, souhrn, dolní sloupce.
PANELY_PRACOVNI_PLOCHY = (
    ("novinky", "Novinky BOZP"),
    ("dny_bez_urazu", "Dny bez pracovního úrazu"),
    ("rychle_akce", "Rychlé akce"),
    ("souhrn", "Souhrn"),
    ("zkousky", "Přezkoušení"),
    ("pripominky", "Připomínky"),
    ("nadchazejici", "Nadcházející události a úkoly"),
    ("povinnosti_urazu", "Pracovní úrazy – nevyřízené povinnosti"),
    ("posledni_aktivita", "Poslední aktivita"),
    ("kalendar", "Kalendář"),
    ("statistiky", "Statistiky"),
    ("kontroly", "Kontroly – aktuální měsíc"),
    ("urazy", "Pracovní úrazy"),
)

HORNI_PANELY = (
    "novinky",
    "dny_bez_urazu",
    "rychle_akce",
    "souhrn",
    "zkousky",
)
DOLNI_LEVY = (
    "pripominky",
    "nadchazejici",
    "posledni_aktivita",
)
DOLNI_PRAVY = (
    "kalendar",
    "povinnosti_urazu",
    "statistiky",
    "kontroly",
    "urazy",
)
ROZTAHOVANE_PANELY = frozenset({"nadchazejici", "povinnosti_urazu"})

_SKUPINA = "dashboard/panely"
_SKUPINA_USPORADANI = "dashboard/usporadani"
_DOLNI = set(DOLNI_LEVY + DOLNI_PRAVY)


@dataclass
class UsporadaniPanelu:
    levy: list[str]
    pravy: list[str]


@dataclass
class NastaveniPlochy:
    viditelnost: dict[str, bool]
    usporadani: UsporadaniPanelu


def vychozi_viditelnost_panelu() -> dict[str, bool]:
    return {klic: True for klic, _nazev in PANELY_PRACOVNI_PLOCHY}


def nacti_viditelnost_panelu() -> dict[str, bool]:
    nastaveni = _nastaveni_rozhrani()
    nastaveni.beginGroup(_SKUPINA)
    volba = {}
    for klic, _nazev in PANELY_PRACOVNI_PLOCHY:
        if not nastaveni.contains(klic):
            volba[klic] = True
        else:
            volba[klic] = _jako_pravda(nastaveni.value(klic))
    nastaveni.endGroup()
    return volba


def uloz_viditelnost_panelu(volba: dict[str, bool]) -> None:
    nastaveni = _nastaveni_rozhrani()
    nastaveni.beginGroup(_SKUPINA)
    for klic, _nazev in PANELY_PRACOVNI_PLOCHY:
        nastaveni.setValue(klic, bool(volba.get(klic, True)))
    nastaveni.endGroup()
    nastaveni.sync()


def smaz_viditelnost_panelu() -> None:
    """Vrátí chybějící klíče, tedy výchozí viditelnost i uspořádání."""
    nastaveni = _nastaveni_rozhrani()
    nastaveni.beginGroup(_SKUPINA)
    nastaveni.remove("")
    nastaveni.endGroup()
    nastaveni.beginGroup(_SKUPINA_USPORADANI)
    nastaveni.remove("")
    nastaveni.endGroup()
    nastaveni.sync()


def vychozi_usporadani_panelu() -> UsporadaniPanelu:
    return UsporadaniPanelu(levy=list(DOLNI_LEVY), pravy=list(DOLNI_PRAVY))


def nacti_usporadani_panelu() -> UsporadaniPanelu:
    nastaveni = _nastaveni_rozhrani()
    nastaveni.beginGroup(_SKUPINA_USPORADANI)
    ma_ulozeni = nastaveni.contains("levy") or nastaveni.contains("pravy")
    levy = _klice_z_textu(nastaveni.value("levy", ""))
    pravy = _klice_z_textu(nastaveni.value("pravy", ""))
    nastaveni.endGroup()
    if not ma_ulozeni:
        return vychozi_usporadani_panelu()
    return _dopln_usporadani(levy, pravy)


def uloz_usporadani_panelu(usporadani: UsporadaniPanelu) -> None:
    ciste = _dopln_usporadani(usporadani.levy, usporadani.pravy)
    nastaveni = _nastaveni_rozhrani()
    nastaveni.beginGroup(_SKUPINA_USPORADANI)
    nastaveni.setValue("levy", ",".join(ciste.levy))
    nastaveni.setValue("pravy", ",".join(ciste.pravy))
    nastaveni.endGroup()
    nastaveni.sync()


def nacti_nastaveni_plochy() -> NastaveniPlochy:
    return NastaveniPlochy(
        viditelnost=nacti_viditelnost_panelu(),
        usporadani=nacti_usporadani_panelu(),
    )


def uloz_nastaveni_plochy(nastaveni: NastaveniPlochy) -> None:
    uloz_viditelnost_panelu(nastaveni.viditelnost)
    uloz_usporadani_panelu(nastaveni.usporadani)


def _klice_z_textu(hodnota) -> list[str]:
    text = "" if hodnota is None else str(hodnota)
    return [cast.strip() for cast in text.split(",") if cast.strip()]


def _dopln_usporadani(levy: list[str], pravy: list[str]) -> UsporadaniPanelu:
    videno: set[str] = set()
    levy_ok: list[str] = []
    pravy_ok: list[str] = []
    for klic in levy:
        if klic in _DOLNI and klic not in videno:
            levy_ok.append(klic)
            videno.add(klic)
    for klic in pravy:
        if klic in _DOLNI and klic not in videno:
            pravy_ok.append(klic)
            videno.add(klic)
    for klic in DOLNI_LEVY:
        if klic not in videno:
            levy_ok.append(klic)
            videno.add(klic)
    for klic in DOLNI_PRAVY:
        if klic not in videno:
            pravy_ok.append(klic)
            videno.add(klic)
    return UsporadaniPanelu(levy=levy_ok, pravy=pravy_ok)


def _nastaveni_rozhrani() -> QSettings:
    from core.services.storage_service import storage_service

    adresar = storage_service.config_dir
    adresar.mkdir(parents=True, exist_ok=True)
    return QSettings(
        str(adresar / "rozhrani.ini"),
        QSettings.Format.IniFormat,
    )


def _jako_pravda(hodnota) -> bool:
    if isinstance(hodnota, str):
        return hodnota.strip().lower() in {"1", "true", "yes", "ano"}
    return bool(hodnota)
