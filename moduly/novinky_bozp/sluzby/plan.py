"""Kdy automaticky zkontrolovat novinky. Bez sítě a bez uživatelského rozhraní."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

PRAGUE = ZoneInfo("Europe/Prague")
GATE_TIME = time(9, 0)
OPAKOVANI_MINUT = (15, 30, 60, 120, 180)
FORMAT_AUTO = "manazer-bozp-novinky-automaticka-kontrola"
_POSLUCHACI: list = []
_OBSAH: list = []


@dataclass(frozen=True)
class Rozhodnuti:
    kontrolovat: bool
    cekat_sekund: int


def nyni() -> datetime:
    return datetime.now(PRAGUE)


def brana(okamzik: datetime) -> datetime:
    """Poslední pondělí 9:00, které už nastalo."""
    mistni = _praha(okamzik)
    pondeli = mistni.date() - timedelta(days=mistni.weekday())
    brana_tydne = datetime.combine(pondeli, GATE_TIME, tzinfo=PRAGUE)
    if mistni < brana_tydne:
        brana_tydne -= timedelta(days=7)
    return brana_tydne


def dalsi_brana(okamzik: datetime) -> datetime:
    return brana(okamzik) + timedelta(days=7)


def ocekavany_tyden(okamzik: datetime) -> str:
    """Týden, který měl být zveřejněn v poslední pondělí 9:00."""
    nedele = (brana(okamzik) - timedelta(days=1)).date()
    iso = nedele.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def ma_se_kontrolovat(okamzik: datetime, *, povoleno: bool, ulozene_tydny: set[str]) -> bool:
    if not povoleno:
        return False
    mistni = _praha(okamzik)
    pondeli = mistni.date() - timedelta(days=mistni.weekday())
    tato_brana = datetime.combine(pondeli, GATE_TIME, tzinfo=PRAGUE)
    if mistni >= tato_brana:
        return True
    return ocekavany_tyden(okamzik) not in ulozene_tydny


def cekani_po_kontrole(
    okamzik: datetime,
    *,
    povoleno: bool,
    ulozene_tydny: set[str],
    stazeno: bool,
    opakovani: int,
) -> int:
    """Sekundy do dalšího tichého pokusu. Nula znamená dál nekontrolovat."""
    if not povoleno:
        return 0
    if ocekavany_tyden(okamzik) in ulozene_tydny:
        return _do_brany(okamzik)
    krok = OPAKOVANI_MINUT[min(max(opakovani, 0), len(OPAKOVANI_MINUT) - 1)]
    return max(1, min(krok * 60, _do_brany(okamzik)))


def rozhodni(
    okamzik: datetime,
    *,
    povoleno: bool,
    ulozene_tydny: set[str],
) -> Rozhodnuti:
    if ma_se_kontrolovat(okamzik, povoleno=povoleno, ulozene_tydny=ulozene_tydny):
        return Rozhodnuti(True, 0)
    if not povoleno:
        return Rozhodnuti(False, 0)
    return Rozhodnuti(False, _do_brany(okamzik))


def automaticka_kontrola_povolena(uloziste: Path) -> bool:
    path = Path(uloziste) / "automaticka-kontrola.json"
    if not path.is_file() or path.is_symlink():
        return True
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return True
    if not isinstance(payload, dict) or payload.get("format") != FORMAT_AUTO:
        return True
    return bool(payload.get("povoleno", True))


def nastav_automatickou_kontrolu(uloziste: Path, povoleno: bool) -> None:
    root = Path(uloziste)
    if root.is_symlink():
        return
    root.mkdir(parents=True, exist_ok=True)
    path = root / "automaticka-kontrola.json"
    temporary = path.with_name(".automaticka-kontrola.json.tmp")
    payload = {
        "format": FORMAT_AUTO,
        "format_version": 1,
        "povoleno": bool(povoleno),
    }
    temporary.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    temporary.replace(path)
    for callback in list(_POSLUCHACI):
        try:
            callback(bool(povoleno))
        except Exception:
            continue


def sledovat_automatickou_kontrolu(callback) -> None:
    if callback not in _POSLUCHACI:
        _POSLUCHACI.append(callback)


def prestan_sledovat(callback) -> None:
    if callback in _POSLUCHACI:
        _POSLUCHACI.remove(callback)


def sledovat_obsah(callback) -> None:
    if callback not in _OBSAH:
        _OBSAH.append(callback)


def prestan_sledovat_obsah(callback) -> None:
    if callback in _OBSAH:
        _OBSAH.remove(callback)


def oznam_obsah() -> None:
    for callback in list(_OBSAH):
        try:
            callback()
        except Exception:
            continue


def _praha(okamzik: datetime) -> datetime:
    if okamzik.tzinfo is None:
        raise ValueError("čas musí mít časové pásmo")
    return okamzik.astimezone(PRAGUE)


def _do_brany(okamzik: datetime) -> int:
    zbyva = (dalsi_brana(okamzik) - _praha(okamzik)).total_seconds()
    return max(1, int(zbyva))
