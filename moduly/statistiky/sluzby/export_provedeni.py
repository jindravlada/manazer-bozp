"""Provedení statistického exportu z dialogu.

Používá už sestavený snímek a existující formátové služby.
Nové statistické výpočty nevznikají. Existující soubory se nepřepisují.
Při chybě se odstraní jen výstupy vzniklé v tomto běhu.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from moduly.statistiky.jadro.export_model import SnimekExportuStatistik
from moduly.statistiky.sluzby.export_csv import exportovat_csv
from moduly.statistiky.sluzby.export_odt import exportovat_odt
from moduly.statistiky.sluzby.export_png import exportovat_png
from moduly.statistiky.sluzby.export_xlsx import exportovat_xlsx

FORMAT_ODT = "odt"
FORMAT_XLSX = "xlsx"
FORMAT_CSV = "csv"
FORMAT_PNG = "png"
FORMATY = (FORMAT_ODT, FORMAT_XLSX, FORMAT_CSV, FORMAT_PNG)
FORMATY_SOUBOR = frozenset({FORMAT_ODT, FORMAT_XLSX})
FORMATY_SLOZKA = frozenset({FORMAT_CSV, FORMAT_PNG})


class ExportStatistikChyba(Exception):
    """Chyba statistického exportu srozumitelná pro dialog."""


@dataclass(frozen=True, slots=True)
class VysledekExportuStatistik:
    format: str
    cil: Path
    soubory: tuple[Path, ...]

    @property
    def slozka(self) -> bool:
        return self.format in FORMATY_SLOZKA


def vychozi_nazev_souboru(format: str, zacatek, konec) -> str:
    obdobi = f"{zacatek.isoformat()}_{konec.isoformat()}"
    if format == FORMAT_ODT:
        return f"Statisticka_zprava_{obdobi}.odt"
    if format == FORMAT_XLSX:
        return f"Statistiky_{obdobi}.xlsx"
    raise ValueError("Výchozí název souboru platí jen pro ODT a XLSX.")


def provest_export_statistik(
    snimek: SnimekExportuStatistik,
    format: str,
    cil: Path | str,
    *,
    zahrnout_grafy: bool = True,
) -> VysledekExportuStatistik:
    if type(snimek) is not SnimekExportuStatistik:
        raise TypeError("Export vyžaduje SnimekExportuStatistik.")
    if format not in FORMATY:
        raise ValueError("Neznámý formát exportu.")
    cesta = Path(cil)
    if format in FORMATY_SOUBOR:
        return _export_souboru(snimek, format, cesta, zahrnout_grafy=zahrnout_grafy)
    return _export_slozky(snimek, format, cesta)


def _export_souboru(
    snimek: SnimekExportuStatistik,
    format: str,
    cil: Path,
    *,
    zahrnout_grafy: bool,
) -> VysledekExportuStatistik:
    pripona = ".odt" if format == FORMAT_ODT else ".xlsx"
    if cil.suffix.lower() != pripona:
        cil = cil.with_suffix(pripona)
    if cil.exists():
        raise ExportStatistikChyba(
            f"Soubor už existuje a nebude přepsán:\n{cil}"
        )
    cil.parent.mkdir(parents=True, exist_ok=True)
    tmp = cil.with_name(f".{cil.name}.partial")
    if tmp.exists():
        tmp.unlink()
    try:
        if format == FORMAT_ODT:
            exportovat_odt(snimek, tmp, zahrnout_grafy=zahrnout_grafy)
        else:
            exportovat_xlsx(snimek, tmp)
        if cil.exists():
            raise ExportStatistikChyba(
                f"Soubor už existuje a nebude přepsán:\n{cil}"
            )
        tmp.replace(cil)
    except Exception:
        _smazat_pokud_existuje(tmp)
        raise
    return VysledekExportuStatistik(format, cil, (cil,))


def _export_slozky(
    snimek: SnimekExportuStatistik,
    format: str,
    cil: Path,
) -> VysledekExportuStatistik:
    if cil.exists() and not cil.is_dir():
        raise ExportStatistikChyba(f"Cílová cesta není složka:\n{cil}")
    cil.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="statistiky-export-", dir=cil))
    presunute: list[Path] = []
    try:
        if format == FORMAT_CSV:
            soubory = exportovat_csv(snimek, tmp)
        else:
            if not any(prehled.grafy for prehled in snimek.prehledy):
                raise ExportStatistikChyba("Vybrané přehledy neobsahují grafy.")
            soubory = exportovat_png(snimek, tmp)
        konflikty = [cil / soubor.name for soubor in soubory if (cil / soubor.name).exists()]
        if konflikty:
            raise ExportStatistikChyba(
                "Cílová složka už obsahuje soubory exportu a ty nebudou přepsány:\n"
                + "\n".join(str(cesta) for cesta in konflikty)
            )
        for soubor in soubory:
            cilovy = cil / soubor.name
            soubor.replace(cilovy)
            presunute.append(cilovy)
    except Exception:
        for cesta in presunute:
            _smazat_pokud_existuje(cesta)
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return VysledekExportuStatistik(format, cil, tuple(presunute))


def _smazat_pokud_existuje(cesta: Path) -> None:
    try:
        if cesta.is_file():
            cesta.unlink()
    except OSError:
        pass
