"""Výpočet statistické záložky mimo hlavní vlákno.

Worker načte evidenci vlastní session, spočítá jen požadovanou záložku
a vrátí čistý výsledek. Widgety ani grafy sem nepatří.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import date

from core.widgets.long_operation_runner import LongOperationContext
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.prubeh_vypoctu import (
    nastavit_celkem_kroku,
    otevrit_prubeh_vypoctu,
    zkontrolovat_zruseni,
)
from moduly.statistiky.sluzby.snimek_evidence import (
    SnimekEvidence,
    drzet_snimek_evidence,
)

FAZE_NACITANI = "Načítám evidenci…"
FAZE_VYPOCTU = "Počítám {zalozka}…"
FAZE_VYPOCTU_BEZ_NAZVU = "Počítám statistiky…"


@dataclass(frozen=True)
class PozadavekVypoctuZalozky:
    """Čistý vstup workeru. Bez widgetů a bez GUI session."""

    generace: int
    zalozka: str
    zacatek: date
    konec: date
    rozhodny_den: date
    rezim: str
    profil: StatistickyProfil
    dnes: date
    snimek: SnimekEvidence | None = None
    casove_cleneni: str = ""
    casove_ukazatel: str = ""
    casove_zobrazeni: str = ""
    analyzy_cleneni: str = ""
    analyzy_ukazatel: str = ""
    analyzy_zobrazeni: str = ""
    analyzy_druhe_cleneni: str | None = None
    vysetrovani_zobrazeni: str = ""
    nemoci_zobrazeni: str = ""
    nemoci_ukazatel: str = ""
    kvalita_oblast: str = ""


@dataclass(frozen=True)
class VysledekVypoctuZalozky:
    """Spočítaná data pro vykreslení v hlavním vlákně."""

    generace: int
    zalozka: str
    snimek: SnimekEvidence
    data: object
    worker_thread_ident: int
    session_otevrena: bool


def _pocet_mesicu(zacatek: date, konec: date) -> int:
    if zacatek > konec:
        return 0
    return (konec.year - zacatek.year) * 12 + (konec.month - zacatek.month) + 1


def _odhad_kroku(pozadavek: PozadavekVypoctuZalozky) -> int:
    mesice = _pocet_mesicu(pozadavek.zacatek, pozadavek.konec)
    if pozadavek.zalozka == "Souhrnný přehled":
        return max(1, 1 + 2 * mesice)
    if pozadavek.zalozka == "Časové analýzy":
        return max(1, mesice)
    return 1


def spocitat_zalozku_ve_vlakne(
    kontext: LongOperationContext,
    pozadavek: object,
) -> VysledekVypoctuZalozky:
    """Spočítá jednu záložku ve worker vlákně. Volat jen z LongOperationRunner."""
    if not isinstance(pozadavek, PozadavekVypoctuZalozky):
        raise TypeError("Výpočet záložky očekává PozadavekVypoctuZalozky.")

    from core.database.session import get_session
    from moduly.statistiky.sluzby.snimek_evidence import nacti_snimek_evidence

    session = get_session()
    try:
        with otevrit_prubeh_vypoctu(kontext, celkem=_odhad_kroku(pozadavek)):
            kontext.set_phase(FAZE_NACITANI, indeterminate=True, atomic=False)
            zkontrolovat_zruseni()
            snimek = pozadavek.snimek if pozadavek.snimek is not None else nacti_snimek_evidence()
            drzet_snimek_evidence(snimek)
            try:
                kontext.set_phase(
                    FAZE_VYPOCTU.format(zalozka=pozadavek.zalozka),
                    indeterminate=False,
                    atomic=False,
                )
                nastavit_celkem_kroku(_odhad_kroku(pozadavek))
                zkontrolovat_zruseni()
                data = _spocitat_data(pozadavek)
                zkontrolovat_zruseni()
            finally:
                drzet_snimek_evidence(None)
        return VysledekVypoctuZalozky(
            generace=pozadavek.generace,
            zalozka=pozadavek.zalozka,
            snimek=snimek,
            data=data,
            worker_thread_ident=threading.get_ident(),
            session_otevrena=session is not None,
        )
    finally:
        session.expunge_all()
        session.close()


def _spocitat_data(pozadavek: PozadavekVypoctuZalozky) -> object:
    from moduly.statistiky.sluzby.analyzy_urazovosti import (
        CLENENI_ORGANIZACE,
        UKAZATEL_CELKEM as UKAZATEL_ANALYZ_CELKEM,
        ZOBRAZENI_SLOUPCE,
        sestavit_analyzu_urazovosti,
    )
    from moduly.statistiky.sluzby.casove_analyzy import (
        CLENENI_MESICNI,
        UKAZATEL_CELKEM,
        ZOBRAZENI_VYVOJ,
        sestavit_casovou_analyzu,
    )
    from moduly.statistiky.sluzby.kvalita_dat import sestavit_prehled_kvality_dat
    from moduly.statistiky.sluzby.nemoci_prehled import (
        UKAZATEL_UZNANE,
        ZOBRAZENI_PREHLED,
        sestavit_prehled_nemoci,
    )
    from moduly.statistiky.sluzby.prehled import sestavit_souhrnny_prehled
    from moduly.statistiky.sluzby.struktura_zamestnancu import sestavit_strukturu_zamestnancu
    from moduly.statistiky.sluzby.vysetrovani_opatreni import (
        ZOBRAZENI_VYSETROVANI,
        sestavit_prehled_vysetrovani_opatreni,
    )

    if pozadavek.zacatek > pozadavek.konec and pozadavek.zalozka != "Struktura zaměstnanců":
        return None
    obdobi = SledovaneObdobi(pozadavek.zacatek, pozadavek.konec)
    if pozadavek.zalozka == "Souhrnný přehled":
        return sestavit_souhrnny_prehled(
            obdobi,
            rozhodny_den=pozadavek.rozhodny_den,
            rezim=pozadavek.rezim,
            profil=pozadavek.profil,
        )
    if pozadavek.zalozka == "Časové analýzy":
        return sestavit_casovou_analyzu(
            obdobi,
            rozhodny_den=pozadavek.rozhodny_den,
            rezim=pozadavek.rezim,
            profil=pozadavek.profil,
            cleneni=pozadavek.casove_cleneni or CLENENI_MESICNI,
            ukazatel=pozadavek.casove_ukazatel or UKAZATEL_CELKEM,
            zobrazeni=pozadavek.casove_zobrazeni or ZOBRAZENI_VYVOJ,
        )
    if pozadavek.zalozka == "Analýzy úrazovosti":
        return sestavit_analyzu_urazovosti(
            obdobi,
            rozhodny_den=pozadavek.rozhodny_den,
            rezim=pozadavek.rezim,
            profil=pozadavek.profil,
            cleneni=pozadavek.analyzy_cleneni or CLENENI_ORGANIZACE,
            ukazatel=pozadavek.analyzy_ukazatel or UKAZATEL_ANALYZ_CELKEM,
            zobrazeni=pozadavek.analyzy_zobrazeni or ZOBRAZENI_SLOUPCE,
            druhe_cleneni=pozadavek.analyzy_druhe_cleneni,
        )
    if pozadavek.zalozka == "Vyšetřování a opatření":
        return sestavit_prehled_vysetrovani_opatreni(
            obdobi,
            rozhodny_den=pozadavek.rozhodny_den,
            rezim=pozadavek.rezim,
            profil=pozadavek.profil,
            zobrazeni=pozadavek.vysetrovani_zobrazeni or ZOBRAZENI_VYSETROVANI,
        )
    if pozadavek.zalozka == "Nemoci související s prací":
        return sestavit_prehled_nemoci(
            obdobi,
            rozhodny_den=pozadavek.rozhodny_den,
            profil=pozadavek.profil,
            zobrazeni=pozadavek.nemoci_zobrazeni or ZOBRAZENI_PREHLED,
            ukazatel=pozadavek.nemoci_ukazatel or UKAZATEL_UZNANE,
        )
    if pozadavek.zalozka == "Struktura zaměstnanců":
        return sestavit_strukturu_zamestnancu(pozadavek.dnes)
    if pozadavek.zalozka == "Kvalita dat":
        return sestavit_prehled_kvality_dat(
            obdobi,
            rozhodny_den=pozadavek.rozhodny_den,
            rezim=pozadavek.rezim,
            dnes=pozadavek.dnes,
        )
    raise ValueError(f"Neznámá záložka výpočtu: {pozadavek.zalozka}")
