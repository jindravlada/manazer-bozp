"""CZ-ISCO pracovního úrazu.

Statistický snímek se odvozuje jen z druhu vykonávané práce uloženého
u úrazu. Evidence zaměstnanců ani nastavení profesí se nečtou.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from moduly.kniha_urazu.services.ciselnik_service import kniha_urazu_ciselnik_service

DUVOD_ROZPOR_CZ_ISCO = (
    "CZ-ISCO úrazu je v rozporu s druhem vykonávané práce."
)


def _text(hodnota: object) -> str:
    if hodnota is None:
        return ""
    return str(hodnota).strip()


def cz_isco_z_druhu_prace(druh: object) -> dict[str, str] | None:
    """Vrátí položku číselníku, jen když je druh jednoznačně identifikovatelný."""
    return kniha_urazu_ciselnik_service.najdi_cz_isco(druh)


def doplnit_cz_isco_do_dat_urazu(data: dict) -> None:
    """Při uložení úrazu zapíše statistický snímek z druhu vykonávané práce."""
    if "druh_vykonavane_prace" not in data:
        return
    nalezena = cz_isco_z_druhu_prace(data.get("druh_vykonavane_prace"))
    if nalezena is None:
        data["cz_isco_kod"] = ""
        data["cz_isco_nazev"] = ""
        return
    data["cz_isco_kod"] = nalezena["kod"]
    data["cz_isco_nazev"] = nalezena["nazev"]


def cz_isco_v_rozporu_s_druhem(
    druh: object,
    kod: object,
    nazev: object,
) -> bool:
    """True, když vyplněný statistický snímek nesouhlasí s jednoznačným druhem."""
    kod_text = _text(kod)
    nazev_text = _text(nazev)
    if not kod_text and not nazev_text:
        return False
    nalezena = cz_isco_z_druhu_prace(druh)
    if nalezena is None:
        return False
    if kod_text and kod_text != nalezena["kod"]:
        return True
    if nazev_text and nazev_text not in {nalezena["nazev"], nalezena["display"]}:
        return True
    return False


def _sloupce(connection: sqlite3.Connection, tabulka: str) -> set[str]:
    return {
        str(row[1])
        for row in connection.execute(f"PRAGMA table_info({tabulka})").fetchall()
    }


def _tabulka_existuje(connection: sqlite3.Connection, tabulka: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (tabulka,),
    ).fetchone()
    return row is not None


def _prazdny_snimek(kod: object, nazev: object) -> bool:
    return not _text(kod) and not _text(nazev)


def _radky_k_doplneni(
    connection: sqlite3.Connection,
    tabulka: str,
) -> list[tuple[int, str, str]]:
    sloupce = _sloupce(connection, tabulka)
    if not {"id", "druh_vykonavane_prace", "cz_isco_kod", "cz_isco_nazev"} <= sloupce:
        return []
    vysledek: list[tuple[int, str, str]] = []
    for ident, druh, kod, nazev in connection.execute(
        f"SELECT id, druh_vykonavane_prace, cz_isco_kod, cz_isco_nazev FROM {tabulka}"
    ):
        if not _prazdny_snimek(kod, nazev):
            continue
        nalezena = cz_isco_z_druhu_prace(druh)
        if nalezena is None:
            continue
        vysledek.append((int(ident), nalezena["kod"], nalezena["nazev"]))
    return vysledek


def potrebuje_doplnit_cz_isco_urazu(db_path: Path) -> bool:
    """True, když lze prázdný statistický snímek doplnit z uloženého druhu práce."""
    path = Path(db_path)
    if not path.is_file():
        return False
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        for tabulka in ("accidents", "historicke_pracovni_urazy"):
            if _tabulka_existuje(connection, tabulka) and _radky_k_doplneni(
                connection, tabulka
            ):
                return True
        return False
    finally:
        connection.close()


def doplnit_prazdne_cz_isco_z_druhu_prace(db_path: Path | None = None) -> int:
    """Doplní jen prázdné statistické sloupce. Vyplněné hodnoty nepřepisuje."""
    if db_path is None:
        from core.services.storage_service import storage_service

        db_path = storage_service.database_path
    path = Path(db_path)
    if not path.is_file():
        return 0
    connection = sqlite3.connect(str(path))
    try:
        zmeneno = 0
        for tabulka in ("accidents", "historicke_pracovni_urazy"):
            if not _tabulka_existuje(connection, tabulka):
                continue
            for ident, kod, nazev in _radky_k_doplneni(connection, tabulka):
                connection.execute(
                    f"""
                    UPDATE {tabulka}
                    SET cz_isco_kod = ?, cz_isco_nazev = ?
                    WHERE id = ?
                      AND trim(coalesce(cz_isco_kod, '')) = ''
                      AND trim(coalesce(cz_isco_nazev, '')) = ''
                    """,
                    (kod, nazev, ident),
                )
                zmeneno += 1
        connection.commit()
        return zmeneno
    finally:
        connection.close()
