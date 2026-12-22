#!/usr/bin/env python3
"""Ověří, že sestavený balíček obsahuje QtCharts, XLSX knihovny a šablony ODT."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

OCEKAVANY_POCET_ODT = 30
STATISTICKA_SABLONA = Path("moduly/statistiky/templates/exporty/StatistickaZprava.odt")
IMPORTNI_SCHEMA = Path("moduly/statistiky/import/historicke_urazy_v1.schema.json")
LINUX_QTCHARTS = (
    Path("PySide6/QtCharts.abi3.so"),
    Path("PySide6/Qt/lib/libQt6Charts.so.6"),
)
WINDOWS_QTCHARTS = (
    Path("PySide6/QtCharts.pyd"),
    Path("PySide6/Qt6Charts.dll"),
)
POVINNE_MODULY = ("openpyxl", "et_xmlfile")
ZAKAZANE_PRIPONY = {".db", ".sqlite", ".sqlite3", ".mbbackup"}
ZAKAZANE_SLOZKY = {"zalohy", "databaze", "prilohy"}


class BalicekNeuplny(RuntimeError):
    """Sestavený balíček nemá povinnou součást."""


def koren_balicku(balicek: Path) -> Path:
    internal = balicek / "_internal"
    if internal.is_dir():
        return internal
    return balicek


def spustitelny_soubor(balicek: Path) -> Path:
    for name in ("ManazerBOZP", "ManazerBOZP.exe"):
        candidate = balicek / name
        if candidate.is_file():
            return candidate
    raise BalicekNeuplny(f"V {balicek} chybí spustitelný soubor ManazerBOZP.")


def zdrojove_odt(zdroj: Path) -> list[Path]:
    koren = zdroj / "moduly"
    if not koren.is_dir():
        raise BalicekNeuplny(f"Ve zdroji chybí složka šablon {koren}.")
    return sorted(path.relative_to(zdroj) for path in koren.rglob("*.odt"))


def chybejici_qtcharts(koren: Path, windows: bool) -> list[str]:
    required = WINDOWS_QTCHARTS if windows else LINUX_QTCHARTS
    return [str(relative) for relative in required if not (koren / relative).is_file()]


def chybejici_odt(koren: Path, zdroj: Path) -> list[str]:
    missing: list[str] = []
    sablony = zdrojove_odt(zdroj)
    if len(sablony) != OCEKAVANY_POCET_ODT:
        missing.append(
            f"zdroj má {len(sablony)} šablon ODT, očekává se {OCEKAVANY_POCET_ODT}"
        )
    if STATISTICKA_SABLONA not in sablony:
        missing.append(str(STATISTICKA_SABLONA))
    for relative in sablony:
        if not (koren / relative).is_file():
            missing.append(str(relative))
    packaged = sorted(
        path.relative_to(koren)
        for path in (koren / "moduly").rglob("*.odt")
    ) if (koren / "moduly").is_dir() else []
    if len(packaged) != OCEKAVANY_POCET_ODT:
        missing.append(
            f"balíček má {len(packaged)} šablon ODT, očekává se {OCEKAVANY_POCET_ODT}"
        )
    return missing


def chybejici_importni_schema(koren: Path, zdroj: Path) -> list[str]:
    missing: list[str] = []
    source = zdroj / IMPORTNI_SCHEMA
    packed = koren / IMPORTNI_SCHEMA
    if not source.is_file():
        missing.append(f"zdroj {IMPORTNI_SCHEMA}")
        return missing
    if not packed.is_file():
        missing.append(str(IMPORTNI_SCHEMA))
        return missing
    source_text = source.read_text(encoding="utf-8")
    packed_text = packed.read_text(encoding="utf-8")
    if packed_text != source_text:
        missing.append(f"{IMPORTNI_SCHEMA} se neshoduje se zdrojem")
    for field in ("cas_urazu", "misto_urazu"):
        if field not in packed_text:
            missing.append(f"{IMPORTNI_SCHEMA} bez pole {field}")
    return missing


def _moduly_v_pyz(spustitelny: Path) -> set[str]:
    from PyInstaller.archive.readers import CArchiveReader

    reader = CArchiveReader(str(spustitelny))
    pyz = reader.open_embedded_archive("PYZ.pyz")
    return {str(name) for name in pyz.toc}


def chybejici_xlsx_moduly(spustitelny: Path, koren: Path) -> list[str]:
    missing: list[str] = []
    packed_dirs = {
        name: (koren / name).is_dir() or (koren / f"{name}.pyc").is_file()
        for name in POVINNE_MODULY
    }
    try:
        names = _moduly_v_pyz(spustitelny)
    except Exception as exc:  # noqa: BLE001
        if all(packed_dirs.values()):
            return missing
        raise BalicekNeuplny(
            f"Nelze ověřit zabalení openpyxl a et_xmlfile v {spustitelny}: {exc}"
        ) from exc
    for name in POVINNE_MODULY:
        if name not in names and not packed_dirs[name]:
            missing.append(name)
    return missing


def nalezene_provozni_soubory(koren: Path) -> list[str]:
    found: list[str] = []
    for path in koren.rglob("*"):
        if path.suffix.lower() in ZAKAZANE_PRIPONY:
            found.append(str(path.relative_to(koren)))
        if path.is_dir() and path.name in ZAKAZANE_SLOZKY:
            found.append(str(path.relative_to(koren)))
    return found


def overit_balicek(balicek: Path, zdroj: Path) -> None:
    balicek = balicek.resolve()
    zdroj = zdroj.resolve()
    koren = koren_balicku(balicek)
    windows = (balicek / "ManazerBOZP.exe").is_file()
    problemy: list[str] = []
    problemy.extend(f"QtCharts: {item}" for item in chybejici_qtcharts(koren, windows))
    problemy.extend(f"ODT: {item}" for item in chybejici_odt(koren, zdroj))
    problemy.extend(
        f"import: {item}" for item in chybejici_importni_schema(koren, zdroj)
    )
    problemy.extend(
        f"XLSX: {item}"
        for item in chybejici_xlsx_moduly(spustitelny_soubor(balicek), koren)
    )
    problemy.extend(
        f"provozní data: {item}" for item in nalezene_provozni_soubory(koren)
    )
    if problemy:
        raise BalicekNeuplny(
            "Distribuční balíček není úplný:\n" + "\n".join(f"- {item}" for item in problemy)
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ověří QtCharts, šablony ODT a knihovny XLSX v sestaveném balíčku."
    )
    parser.add_argument("--balicek", type=Path, required=True)
    parser.add_argument("--zdroj", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        overit_balicek(args.balicek, args.zdroj)
    except BalicekNeuplny as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Balíček {args.balicek} obsahuje QtCharts, openpyxl, et_xmlfile a 30 šablon ODT.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
