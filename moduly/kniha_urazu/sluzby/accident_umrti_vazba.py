"""Jednosměrná vazba smrtelného druhu na evidované úmrtí.

Smrtelný druh nastaví stav úmrtí na Ano. Evidované úmrtí druh nemění.
Náhled drží rozpracovanou hodnotu, dokud je otevřené aspoň jedno místo.
"""

from __future__ import annotations

import weakref
from dataclasses import dataclass
from datetime import date

from moduly.kniha_urazu.modely.accident import STAV_NASLEDKU_ANO


def je_smrtelny_druh(druh_urazu: str | None) -> bool:
    """Stejné rozpoznání smrtelného druhu, jaké už používá kniha úrazů."""
    return "smrt" in (druh_urazu or "").lower()


def sjednotit_umrti_s_druhem(accident) -> None:
    """U smrtelného druhu nastaví Ano. Datum ani druh nemění."""
    if je_smrtelny_druh(getattr(accident, "druh_urazu", "")):
        accident.umrti_dusledek_stav = STAV_NASLEDKU_ANO


@dataclass(frozen=True)
class NahledUmrti:
    stav: str
    datum: date | None
    smrtelny: bool


_nahledy: dict[int, NahledUmrti] = {}
_posluchaci: dict[int, list[weakref.ref]] = {}


def aktualni_nahled(accident_id: int) -> NahledUmrti | None:
    return _nahledy.get(int(accident_id))


def registruj_nahled(accident_id: int, callback) -> None:
    """Callback(stav, datum, smrtelny, ulozeno). Slabá vazba, ať dialog může zaniknout."""
    aid = int(accident_id)
    _zahod_mrtve(aid)
    _posluchaci.setdefault(aid, []).append(weakref.ref(callback, lambda _ref, key=aid: _zahod_mrtve(key)))


def odhlas_nahled(accident_id: int, callback) -> None:
    aid = int(accident_id)
    zustava = []
    for ref in _posluchaci.get(aid, ()):
        cil = ref()
        if cil is not None and cil is not callback:
            zustava.append(ref)
    if zustava:
        _posluchaci[aid] = zustava
        return
    _posluchaci.pop(aid, None)
    _nahledy.pop(aid, None)


def publikuj_nahled(
    accident_id: int,
    *,
    stav: str,
    datum: date | None,
    smrtelny: bool,
    zdroj=None,
    ulozeno: bool = False,
) -> None:
    aid = int(accident_id)
    _nahledy[aid] = NahledUmrti(stav=stav, datum=datum, smrtelny=smrtelny)
    for ref in list(_posluchaci.get(aid, ())):
        callback = ref()
        if callback is None or callback is zdroj:
            continue
        callback(stav, datum, smrtelny, ulozeno)


def _zahod_mrtve(accident_id: int) -> None:
    zive = [ref for ref in _posluchaci.get(accident_id, ()) if ref() is not None]
    if zive:
        _posluchaci[accident_id] = zive
        return
    _posluchaci.pop(accident_id, None)
    _nahledy.pop(accident_id, None)
