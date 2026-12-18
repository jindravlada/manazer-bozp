"""Viditelnost obsahových panelů pracovní plochy.

Ukládá se do konfigurace/rozhrani.ini. Chybějící klíč znamená viditelný panel.
Hlavička pracovní plochy se sem nezapisuje a skrýt nejde.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings

# Pořadí odpovídá čtení plochy: horní řada, souhrn, levý sloupec, pravý sloupec.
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

_SKUPINA = "dashboard/panely"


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
    """Vrátí chybějící klíče, tedy výchozí viditelnost všech panelů."""
    nastaveni = _nastaveni_rozhrani()
    nastaveni.beginGroup(_SKUPINA)
    nastaveni.remove("")
    nastaveni.endGroup()
    nastaveni.sync()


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
