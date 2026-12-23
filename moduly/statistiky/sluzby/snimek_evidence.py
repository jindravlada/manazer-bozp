"""Snímek statistické evidence pro statistické výpočty.

Snímek načte evidenci jednou a drží cache vyhodnocení. Stránka statistik
ho může držet, dokud platí filtry a podkladová data. Samostatný výpočet
mimo stránku snímek po skončení zahodí. Metodiku ukazatelů nemění.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date
from functools import wraps
from typing import TypeVar

from moduly.kniha_urazu.modely.accident import Accident
from moduly.statistiky.jadro.modely import Hospitalizace, MesicniStatistickyVstup
from moduly.statistiky.jadro.profil import OtiskStatistickehoProfilu, StatistickyProfil
from moduly.statistiky.sluzby.historicka_evidence import (
    UlozenyHistorickyUraz,
    UlozenyHistorickyVstup,
    UlozenySouhrnnyUdaj,
)
from moduly.statistiky.sluzby.nemoci_souvisejici import UlozenaNemoc
from moduly.statistiky.sluzby.statisticke_zazemi import KategorieRozsahu
from moduly.statistiky.sluzby.ziva_evidence import ObdobiEvidence

_F = TypeVar("_F", bound=Callable)


@dataclass
class SnimekEvidence:
    """Načtená evidence a cache vyhodnocení jednoho přepočtu."""

    kniha: tuple[Accident, ...]
    dpn_knihy: dict[int, tuple[ObdobiEvidence, ...]]
    hospitalizace_knihy: dict[int, tuple[Hospitalizace, ...]]
    historicke_urazy: tuple[UlozenyHistorickyUraz, ...]
    souhrny: tuple[UlozenySouhrnnyUdaj, ...]
    historicke_vstupy: tuple[UlozenyHistorickyVstup, ...]
    mesicni_vstupy: tuple[MesicniStatistickyVstup, ...]
    hranice: date | None
    vekove_kategorie: tuple[KategorieRozsahu, ...]
    kategorie_delky_zamestnani: tuple[KategorieRozsahu, ...]
    nemoci: tuple[UlozenaNemoc, ...]
    potvrzeni_uplnosti: tuple = ()
    vyhodnoceni: dict[tuple, object] = field(default_factory=dict)


_AKTUALNI: ContextVar[SnimekEvidence | None] = ContextVar(
    "statisticky_snimek_evidence",
    default=None,
)
_DRZENY: ContextVar[SnimekEvidence | None] = ContextVar(
    "statisticky_drzeny_snimek_evidence",
    default=None,
)


def aktualni_snimek() -> SnimekEvidence | None:
    """Vrátí snímek aktuálního výpočtu, nebo None mimo výpočet."""
    return _AKTUALNI.get()


def drzeny_snimek_evidence() -> SnimekEvidence | None:
    """Vrátí snímek, který stránka drží, dokud zůstává platný."""
    return _DRZENY.get()


def drzet_snimek_evidence(snimek: SnimekEvidence | None) -> None:
    """Nastaví, nebo uvolní snímek držený pro další záložky a překreslení."""
    _DRZENY.set(snimek)


def nacti_snimek_evidence() -> SnimekEvidence:
    """Načte celou evidenci jedním průchodem. Nic neukládá."""
    from moduly.statistiky.sluzby.historicka_evidence import (
        nacti_historicke_urazy_z_databaze,
        nacti_historicke_vstupy_z_databaze,
        nacti_souhrnne_udaje_z_databaze,
    )
    from moduly.statistiky.sluzby.nemoci_souvisejici import nacti_nemoci_z_databaze
    from moduly.statistiky.sluzby.statisticke_zazemi import (
        nacti_hranici_zive_evidence_z_databaze,
        nacti_kategorie_delky_zamestnani_z_databaze,
        nacti_mesicni_vstupy_z_databaze,
        nacti_vekove_kategorie_z_databaze,
    )
    from moduly.statistiky.sluzby.uplnost_evidence import (
        nacti_potvrzeni_uplnosti_z_databaze,
    )
    from moduly.statistiky.sluzby.ziva_evidence import nacti_knihu_z_databaze

    kniha, dpn, hospitalizace = nacti_knihu_z_databaze()
    return SnimekEvidence(
        kniha=kniha,
        dpn_knihy=dpn,
        hospitalizace_knihy=hospitalizace,
        historicke_urazy=nacti_historicke_urazy_z_databaze(),
        souhrny=nacti_souhrnne_udaje_z_databaze(),
        historicke_vstupy=nacti_historicke_vstupy_z_databaze(),
        mesicni_vstupy=nacti_mesicni_vstupy_z_databaze(),
        hranice=nacti_hranici_zive_evidence_z_databaze(),
        vekove_kategorie=nacti_vekove_kategorie_z_databaze(),
        kategorie_delky_zamestnani=nacti_kategorie_delky_zamestnani_z_databaze(),
        nemoci=nacti_nemoci_z_databaze(),
        potvrzeni_uplnosti=nacti_potvrzeni_uplnosti_z_databaze(),
    )


@contextmanager
def otevrit_snimek_evidence() -> Iterator[SnimekEvidence]:
    """Otevře snímek pro výpočet. Platný držený snímek znovu použije."""
    existujici = aktualni_snimek()
    if existujici is not None:
        yield existujici
        return
    drzeny = drzeny_snimek_evidence()
    if drzeny is not None:
        token = _AKTUALNI.set(drzeny)
        try:
            yield drzeny
        finally:
            _AKTUALNI.reset(token)
        return
    snimek = nacti_snimek_evidence()
    token = _AKTUALNI.set(snimek)
    try:
        yield snimek
    finally:
        _AKTUALNI.reset(token)


def se_snimkem_evidence(funkce: _F) -> _F:
    """Spustí výpočet nad snímkem aktuálního přepočtu."""

    @wraps(funkce)
    def obal(*args, **kwargs):
        with otevrit_snimek_evidence():
            return funkce(*args, **kwargs)

    return obal  # type: ignore[return-value]


def klic_vyhodnoceni(
    zacatek: date,
    konec: date,
    rozhodny_den: date,
    rezim: str,
    profil: StatistickyProfil,
) -> tuple:
    """Klíč cache. Patří jen k aktuálnímu snímku."""
    otisk: OtiskStatistickehoProfilu = profil.otisk()
    return (zacatek, konec, rozhodny_den, rezim, otisk)
