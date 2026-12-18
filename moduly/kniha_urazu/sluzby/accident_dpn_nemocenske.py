"""Podklady k nemocenskému po souvislých úsecích DPN.

Oddělená období se nesčítají. Období, které začíná hned následující
kalendářní den, je pokračování téhož úseku. Výpočet předpokládá stejnou
pojištěnou činnost. Identita úseku je jeho první období a při pozdějším
prodloužení se nemění.

Výpočet nic neukládá. Rozhodný den předává volající.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from moduly.kniha_urazu.sluzby.accident_episode_service import (
    PrehledDpn,
    accident_episode_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    CSSZ_DPN_REQUIRED_AFTER_DAYS,
    is_cizi_zamestnanec_na_nasem_pracovisti,
)


@dataclass(frozen=True)
class UsekPodkladuNemocenskeho:
    """Jeden souvislý úsek. Povinnost vzniká až 15. kalendářním dnem."""

    identita_zdroj: str
    identita_obdobi: int | None
    zahajeni: date
    ukonceni: date | None
    delka_dnu: int
    probiha: bool
    vyzadovana: bool


@dataclass(frozen=True)
class VysledekPodkladuNemocenskeho:
    lze_vypocitat: bool
    vyjimka_cizi_zamestnanec: bool
    useky: tuple[UsekPodkladuNemocenskeho, ...]


def vypocitat_podklady_nemocenskeho(
    accident_id: int,
    *,
    rozhodny_den: date,
) -> VysledekPodkladuNemocenskeho:
    """Spočte povinnost podkladů pro každý souvislý úsek. Do databáze nezapisuje."""
    prehled = accident_episode_service.nacist_dpn(
        accident_id,
        rozhodny_den=rozhodny_den,
    )
    cizi = _je_cizi_zamestnanec(accident_id)
    return useky_podkladu_nemocenskeho(prehled, cizi_zamestnanec=cizi)


def useky_podkladu_nemocenskeho(
    prehled: PrehledDpn,
    *,
    cizi_zamestnanec: bool,
) -> VysledekPodkladuNemocenskeho:
    """Čistý výpočet z už sestaveného přehledu období."""
    if prehled.prekryv or prehled.neplatna_obdobi:
        return VysledekPodkladuNemocenskeho(
            lze_vypocitat=False,
            vyjimka_cizi_zamestnanec=cizi_zamestnanec,
            useky=(),
        )
    useky = tuple(
        _usek(span, cizi_zamestnanec=cizi_zamestnanec)
        for span in prehled.souvisla_obdobi
        if span.odkazy
    )
    return VysledekPodkladuNemocenskeho(
        lze_vypocitat=True,
        vyjimka_cizi_zamestnanec=cizi_zamestnanec,
        useky=useky,
    )


def _usek(span, *, cizi_zamestnanec: bool) -> UsekPodkladuNemocenskeho:
    zdroj, obdobi = span.odkazy[0]
    delka = span.delka_k_rozhodnemu_dni
    return UsekPodkladuNemocenskeho(
        identita_zdroj=zdroj,
        identita_obdobi=obdobi,
        zahajeni=span.zahajeni,
        ukonceni=span.ukonceni,
        delka_dnu=delka,
        probiha=span.probihajici,
        vyzadovana=(
            not cizi_zamestnanec and delka > CSSZ_DPN_REQUIRED_AFTER_DAYS
        ),
    )


def _je_cizi_zamestnanec(accident_id: int) -> bool:
    from core.database.session import transaction
    from moduly.kniha_urazu.modely.accident import Accident

    with transaction() as session:
        accident = session.get(Accident, accident_id)
        return is_cizi_zamestnanec_na_nasem_pracovisti(accident)
