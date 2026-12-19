"""Ověření, že QtCharts půjde použít v linuxové i windowsové distribuci."""

from __future__ import annotations

import sys
from pathlib import Path


class QtChartsNedostupne(RuntimeError):
    """QtCharts v instalaci PySide6 chybí."""


def pyside_koren() -> Path:
    import PySide6

    return Path(PySide6.__file__).resolve().parent


def linuxove_knihovny(koren: Path | None = None) -> tuple[Path, ...]:
    root = pyside_koren() if koren is None else koren
    return (
        root / "QtCharts.abi3.so",
        root / "Qt" / "lib" / "libQt6Charts.so.6",
    )


def windows_soubory() -> tuple[str, ...]:
    return ("QtCharts.pyd", "Qt6Charts.dll")


def overit_qtcharts(koren: Path | None = None) -> None:
    from PySide6.QtCharts import QChart, QChartView

    if QChart is None or QChartView is None:
        raise QtChartsNedostupne("PySide6.QtCharts se nepodařilo načíst.")
    root = pyside_koren() if koren is None else koren
    if sys.platform.startswith("linux"):
        chybejici = [str(cesta) for cesta in linuxove_knihovny(root) if not cesta.is_file()]
        if chybejici:
            raise QtChartsNedostupne(
                "Linuxová instalace PySide6 neobsahuje knihovny QtCharts:\n"
                + "\n".join(f"- {polozka}" for polozka in chybejici)
            )
    if sys.platform == "win32":
        chybejici = [
            nazev
            for nazev in windows_soubory()
            if not (root / nazev).is_file()
        ]
        if chybejici:
            raise QtChartsNedostupne(
                "Windows instalace PySide6 neobsahuje knihovny QtCharts:\n"
                + "\n".join(f"- {polozka}" for polozka in chybejici)
            )


def windows_povinne_soubory() -> tuple[str, ...]:
    """Relativní cesty, které musí obsahovat windowsový balíček."""
    return ("PySide6/QtCharts.pyd", "PySide6/Qt6Charts.dll")
