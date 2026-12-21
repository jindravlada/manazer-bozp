"""Příspěvek měsíčních a ročních souhrnů k existujícímu výpočtu.

Souhrn nevytváří jednotlivé úrazy a roční souhrn se nedělí do měsíců.
Započte se jen tehdy, když sledované období pokrývá celé jeho období
a to období už skončilo k rozhodnému dni. Chybějící údaj zůstane chybějící.
Relativní ukazatele se přepočtou ze společného čitatele a jmenovatele.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from moduly.statistiky.jadro.dny_dpn import (
    STAV_NEUPLNY,
    STAV_UPLNY,
    VysledekPoctuDnu,
)
from moduly.statistiky.jadro.hospitalizace import VysledekHospitalizace
from moduly.statistiky.jadro.ltif import UkazatelLtif, _jmenovatel_hodin, _ukazatel
from moduly.statistiky.jadro.modely import SledovaneObdobi, SouhrnnyStatistickyUdaj
from moduly.statistiky.jadro.profil import (
    METODA_DNU_DPN_A,
    METODA_DNU_DPN_B,
    NeomezenaDelkaDpn,
    OtiskStatistickehoProfilu,
    VysledekPodleProfilu,
)
from moduly.statistiky.jadro.relativni import (
    DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    DUVOD_NULOVY_POCET_URAZU,
    DostupnyVysledek,
    ZakladniUkazatele,
    _cetnost,
    duvod_neuplne_cetnosti,
    _nedostupny,
    _podil_s_dpn,
)
from moduly.statistiky.jadro.vypocet import AbsolutniUkazateleUrazovosti

DUVOD_SOUHRN_MIMO_CELE_OBDOBI = (
    "Souhrnný údaj nelze započítat, protože sledované období nepokrývá celé jeho období."
)
DUVOD_SOUHRN_PO_ROZHODNEM_DNI = (
    "Souhrnný údaj k rozhodnému dni ještě neskončil."
)
DUVOD_CHYBEJICI_UDAJ_SOUHRNU = "Souhrnný údaj nemá všechny potřebné počty."
DUVOD_PRUMER_SE_SOUHRNEM = (
    "Průměrnou délku ukončené DPN nelze spojit se souhrnným údajem bez jednotlivých délek."
)
DUVOD_SOUHRN_BEZ_METODICKEHO_OREZU = (
    "Souhrnné dny DPN nelze upravit metodickým pravidlem bez rozložení do dnů."
)
DUVOD_LTIFR_PREKRYV_SMRTELNYCH = (
    "Souhrn neuvádí, kolik smrtelných úrazů se překrývá s úrazy s DPN."
)


@dataclass(frozen=True, slots=True)
class PrispevekSouhrnu:
    """Známé počty ze souhrnů a údaj, které ukazatele zůstaly neúplné."""

    pocet_celkem: int
    pocet_bez_dpn: int
    pocet_s_dpn: int
    pocet_dpn_delsi_nez_3: int
    pocet_zavaznych: int
    pocet_smrtelnych: int
    dny_dpn: int | None
    pocet_zsu: int | None
    pocet_umrti: int | None
    dny_hospitalizace: int | None
    celkem_uplny: bool
    bez_dpn_uplny: bool
    s_dpn_uplny: bool
    nad_tri_uplny: bool
    zavazne_uplny: bool
    smrtelne_uplny: bool
    dny_dpn_uplne: bool
    zsu_uplne: bool
    umrti_uplne: bool
    hospitalizace_uplne: bool
    zapoctene: int
    neurcene: int
    duvody: tuple[str, ...]


def usek_souhrnu(souhrn: SouhrnnyStatistickyUdaj) -> tuple[date, date]:
    if souhrn.mesic is None:
        return date(souhrn.rok, 1, 1), date(souhrn.rok, 12, 31)
    posledni = monthrange(souhrn.rok, souhrn.mesic)[1]
    return date(souhrn.rok, souhrn.mesic, 1), date(souhrn.rok, souhrn.mesic, posledni)


def souhrn_patri_do_obdobi(
    souhrn: SouhrnnyStatistickyUdaj,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> bool:
    zacatek, konec = usek_souhrnu(souhrn)
    if konec > rozhodny_den:
        return False
    return obdobi.zacatek <= zacatek and konec <= obdobi.konec


def souhrn_muze_patrit_do_obdobi(
    souhrn: SouhrnnyStatistickyUdaj,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> bool:
    if souhrn_patri_do_obdobi(souhrn, obdobi, rozhodny_den):
        return False
    zacatek, konec = usek_souhrnu(souhrn)
    if zacatek > rozhodny_den:
        return False
    return not (konec < obdobi.zacatek or zacatek > obdobi.konec)


def sestavit_prispevek_souhrnu(
    souhrny: list[SouhrnnyStatistickyUdaj] | tuple[SouhrnnyStatistickyUdaj, ...],
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> PrispevekSouhrnu:
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    pocty = {
        "pocet_celkem": 0,
        "pocet_bez_dpn": 0,
        "pocet_s_dpn": 0,
        "pocet_dpn_delsi_nez_3": 0,
        "pocet_zavaznych": 0,
        "pocet_smrtelnych": 0,
    }
    uplnost = {klic: True for klic in pocty}
    dny_dpn = 0
    dny_dpn_videne = False
    dny_dpn_uplne = True
    pocet_zsu = 0
    zsu_videne = False
    zsu_uplne = True
    pocet_umrti = 0
    umrti_videne = False
    umrti_uplne = True
    dny_hospitalizace = 0
    hospitalizace_videne = False
    hospitalizace_uplne = True
    zapoctene = 0
    neurcene = 0
    duvody: list[str] = []

    for souhrn in souhrny:
        if type(souhrn) is not SouhrnnyStatistickyUdaj:
            raise TypeError("Souhrn musí být SouhrnnyStatistickyUdaj.")
        if souhrn_patri_do_obdobi(souhrn, obdobi, rozhodny_den):
            zapoctene += 1
            for klic in pocty:
                hodnota = getattr(souhrn, klic)
                if hodnota is None:
                    uplnost[klic] = False
                    _pridej(duvody, DUVOD_CHYBEJICI_UDAJ_SOUHRNU)
                    if (
                        klic == "pocet_s_dpn"
                        and souhrn.pocet_dpn_delsi_nez_3 is not None
                    ):
                        pocty[klic] += souhrn.pocet_dpn_delsi_nez_3
                else:
                    pocty[klic] += hodnota
            dny_dpn, dny_dpn_videne, dny_dpn_uplne = _pricti_volitelne(
                souhrn.dny_dpn, dny_dpn, dny_dpn_videne, dny_dpn_uplne, duvody
            )
            pocet_zsu, zsu_videne, zsu_uplne = _pricti_volitelne(
                souhrn.pocet_zsu, pocet_zsu, zsu_videne, zsu_uplne, duvody
            )
            pocet_umrti, umrti_videne, umrti_uplne = _pricti_volitelne(
                souhrn.pocet_umrti, pocet_umrti, umrti_videne, umrti_uplne, duvody
            )
            dny_hospitalizace, hospitalizace_videne, hospitalizace_uplne = _pricti_volitelne(
                souhrn.dny_hospitalizace,
                dny_hospitalizace,
                hospitalizace_videne,
                hospitalizace_uplne,
                duvody,
            )
            continue
        if souhrn_muze_patrit_do_obdobi(souhrn, obdobi, rozhodny_den):
            neurcene += 1
            zacatek, konec = usek_souhrnu(souhrn)
            if konec > rozhodny_den:
                _pridej(duvody, DUVOD_SOUHRN_PO_ROZHODNEM_DNI)
            else:
                _pridej(duvody, DUVOD_SOUHRN_MIMO_CELE_OBDOBI)
            for klic in uplnost:
                uplnost[klic] = False
            dny_dpn_uplne = False
            zsu_uplne = False
            umrti_uplne = False
            hospitalizace_uplne = False

    return PrispevekSouhrnu(
        pocet_celkem=pocty["pocet_celkem"],
        pocet_bez_dpn=pocty["pocet_bez_dpn"],
        pocet_s_dpn=pocty["pocet_s_dpn"],
        pocet_dpn_delsi_nez_3=pocty["pocet_dpn_delsi_nez_3"],
        pocet_zavaznych=pocty["pocet_zavaznych"],
        pocet_smrtelnych=pocty["pocet_smrtelnych"],
        dny_dpn=dny_dpn if dny_dpn_videne else None,
        pocet_zsu=pocet_zsu if zsu_videne else None,
        pocet_umrti=pocet_umrti if umrti_videne else None,
        dny_hospitalizace=dny_hospitalizace if hospitalizace_videne else None,
        celkem_uplny=uplnost["pocet_celkem"] and neurcene == 0,
        bez_dpn_uplny=uplnost["pocet_bez_dpn"] and neurcene == 0,
        s_dpn_uplny=uplnost["pocet_s_dpn"] and neurcene == 0,
        nad_tri_uplny=uplnost["pocet_dpn_delsi_nez_3"] and neurcene == 0,
        zavazne_uplny=uplnost["pocet_zavaznych"] and neurcene == 0,
        smrtelne_uplny=uplnost["pocet_smrtelnych"] and neurcene == 0,
        dny_dpn_uplne=dny_dpn_uplne and neurcene == 0,
        zsu_uplne=zsu_uplne and neurcene == 0,
        umrti_uplne=umrti_uplne and neurcene == 0,
        hospitalizace_uplne=hospitalizace_uplne and neurcene == 0,
        zapoctene=zapoctene,
        neurcene=neurcene,
        duvody=tuple(duvody),
    )


def doplnit_vysledek_souhrny(
    vysledek: VysledekPodleProfilu,
    souhrny: list[SouhrnnyStatistickyUdaj] | tuple[SouhrnnyStatistickyUdaj, ...],
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> tuple[VysledekPodleProfilu, PrispevekSouhrnu]:
    """Doplní výsledek profilu o souhrny a přepočte relativní ukazatele."""
    prispevek = sestavit_prispevek_souhrnu(
        souhrny, obdobi, rozhodny_den=rozhodny_den
    )
    if prispevek.zapoctene == 0 and prispevek.neurcene == 0:
        return vysledek, prispevek

    jednotlive = vysledek.zakladni.absolutni
    absolutni = AbsolutniUkazateleUrazovosti(
        celkem=jednotlive.celkem + prispevek.pocet_celkem,
        bez_dpn=jednotlive.bez_dpn + prispevek.pocet_bez_dpn,
        s_dpn=jednotlive.s_dpn + prispevek.pocet_s_dpn,
        dpn_delsi_nez_3_kalendarni_dny=(
            jednotlive.dpn_delsi_nez_3_kalendarni_dny
            + prispevek.pocet_dpn_delsi_nez_3
        ),
        zavazne=jednotlive.zavazne + prispevek.pocet_zavaznych,
        smrtelne=jednotlive.smrtelne + prispevek.pocet_smrtelnych,
        metodicky_nejednoznacne=jednotlive.metodicky_nejednoznacne,
        celkem_uplny=jednotlive.celkem_uplny and prispevek.celkem_uplny,
        bez_dpn_uplny=jednotlive.bez_dpn_uplny and prispevek.bez_dpn_uplny,
        s_dpn_uplny=jednotlive.s_dpn_uplny and prispevek.s_dpn_uplny,
        nad_tri_uplny=jednotlive.nad_tri_uplny and prispevek.nad_tri_uplny,
        zavazne_uplny=jednotlive.zavazne_uplny and prispevek.zavazne_uplny,
        smrtelne_uplny=jednotlive.smrtelne_uplny and prispevek.smrtelne_uplny,
    )
    citatel_uplny = (
        absolutni.metodicky_nejednoznacne == 0
        and absolutni.s_dpn_uplny
        and absolutni.celkem_uplny
    )
    prumer = vysledek.zakladni.vstupy.prumerny_pocet_zamestnancu
    koeficient = vysledek.otisk.koeficient_cetnosti
    prumer_delky = vysledek.zakladni.prumerna_delka_ukoncene_dpn
    if prispevek.zapoctene and (
        prispevek.pocet_celkem > 0 or not prispevek.celkem_uplny
    ):
        prumer_delky = _nedostupny(DUVOD_PRUMER_SE_SOUHRNEM)
    zakladni = ZakladniUkazatele(
        vstupy=vysledek.zakladni.vstupy,
        absolutni=absolutni,
        cetnost_vsech=_cetnost(
            absolutni.celkem,
            prumer,
            koeficient,
            citatel_uplny=absolutni.celkem_uplny,
        ),
        cetnost_s_dpn=_cetnost(
            absolutni.s_dpn,
            prumer,
            koeficient,
            citatel_uplny=citatel_uplny,
            duvod_neuplny=duvod_neuplne_cetnosti(absolutni, nad_tri=False),
        ),
        cetnost_dpn_delsi_nez_3=_cetnost(
            absolutni.dpn_delsi_nez_3_kalendarni_dny,
            prumer,
            koeficient,
            citatel_uplny=(
                absolutni.metodicky_nejednoznacne == 0
                and absolutni.nad_tri_uplny
                and absolutni.celkem_uplny
            ),
            duvod_neuplny=duvod_neuplne_cetnosti(absolutni, nad_tri=True),
        ),
        podil_s_dpn_procenta=_podil_s_dpn(absolutni)
        if absolutni.s_dpn_uplny and absolutni.celkem_uplny
        else _neuplny_podil(absolutni),
        prumerna_delka_ukoncene_dpn=prumer_delky,
        pocet_probihajici_dpn=vysledek.zakladni.pocet_probihajici_dpn,
    )
    dny = _doplnit_dny(vysledek.metodicke_dny, prispevek, vysledek.otisk)
    jmenovatel, duvod_jmenovatele = _jmenovatel_hodin(
        vysledek.zakladni.vstupy.odpracovane_hodiny
    )
    ltifr = _doplnit_ltifr(vysledek.ltifr, prispevek, vysledek.otisk, jmenovatel, duvod_jmenovatele)
    ltisr = _doplnit_ltisr(vysledek.ltisr, dny, jmenovatel, duvod_jmenovatele)
    hospitalizace = _doplnit_hospitalizaci(
        vysledek.hospitalizace, prispevek, vysledek.otisk
    )
    return (
        VysledekPodleProfilu(
            otisk=vysledek.otisk,
            zakladni=zakladni,
            ltifr=ltifr,
            ltisr=ltisr,
            metodicke_dny=dny,
            hospitalizace=hospitalizace,
        ),
        prispevek,
    )


def _doplnit_dny(
    dny: VysledekPoctuDnu,
    prispevek: PrispevekSouhrnu,
    otisk: OtiskStatistickehoProfilu,
) -> VysledekPoctuDnu:
    if prispevek.zapoctene == 0:
        if prispevek.neurcene:
            return VysledekPoctuDnu(
                hodnota=dny.hodnota,
                stav=STAV_NEUPLNY,
                duvod=prispevek.duvody[0] if prispevek.duvody else DUVOD_SOUHRN_MIMO_CELE_OBDOBI,
            )
        return dny
    if not _souhrn_dny_metodicky_slucitelne(otisk):
        hodnota = dny.hodnota
        return VysledekPoctuDnu(
            hodnota=hodnota,
            stav=STAV_NEUPLNY,
            duvod=DUVOD_SOUHRN_BEZ_METODICKEHO_OREZU,
        )
    if prispevek.dny_dpn is None or not prispevek.dny_dpn_uplne:
        if dny.hodnota is None and prispevek.dny_dpn is None:
            hodnota = None
        else:
            hodnota = (dny.hodnota or 0) + (prispevek.dny_dpn or 0)
        return VysledekPoctuDnu(
            hodnota=hodnota,
            stav=STAV_NEUPLNY,
            duvod=DUVOD_CHYBEJICI_UDAJ_SOUHRNU,
        )
    if dny.hodnota is None:
        return VysledekPoctuDnu(
            hodnota=prispevek.dny_dpn,
            stav=STAV_NEUPLNY if dny.stav != STAV_UPLNY else STAV_UPLNY,
            duvod=dny.duvod,
        )
    stav = dny.stav if dny.stav == STAV_UPLNY and prispevek.dny_dpn_uplne else STAV_NEUPLNY
    return VysledekPoctuDnu(
        hodnota=dny.hodnota + prispevek.dny_dpn,
        stav=stav,
        duvod=None if stav == STAV_UPLNY else (dny.duvod or DUVOD_CHYBEJICI_UDAJ_SOUHRNU),
    )


def _doplnit_ltifr(
    ukazatel: UkazatelLtif,
    prispevek: PrispevekSouhrnu,
    otisk: OtiskStatistickehoProfilu,
    jmenovatel: int | None,
    duvod_jmenovatele: str | None,
) -> UkazatelLtif:
    nad_tri = otisk.minimalni_delka_dpn_ltifr >= 4
    dpn = prispevek.pocet_dpn_delsi_nez_3 if nad_tri else prispevek.pocet_s_dpn
    dpn_uplny = prispevek.nad_tri_uplny if nad_tri else prispevek.s_dpn_uplny
    citatel = ukazatel.citatel or 0
    uplny = ukazatel.citatel_uplny and dpn_uplny
    duvod = ukazatel.duvod
    if not dpn_uplny:
        duvod = DUVOD_CHYBEJICI_UDAJ_SOUHRNU
        uplny = False
    citatel += dpn
    if otisk.zahrnout_smrtelne_do_ltifr:
        if not prispevek.smrtelne_uplny:
            uplny = False
            duvod = DUVOD_CHYBEJICI_UDAJ_SOUHRNU
        elif prispevek.pocet_smrtelnych > 0:
            uplny = False
            duvod = DUVOD_LTIFR_PREKRYV_SMRTELNYCH
    return _ukazatel(
        citatel,
        uplny,
        ukazatel.citatel_prubezny,
        None if uplny else (duvod or DUVOD_NEJEDNOZNACNA_KLASIFIKACE),
        jmenovatel,
        duvod_jmenovatele,
        ukazatel.metodika,
        ukazatel.koeficient,
        None,
    )


def _doplnit_ltisr(
    ukazatel: UkazatelLtif,
    dny: VysledekPoctuDnu,
    jmenovatel: int | None,
    duvod_jmenovatele: str | None,
) -> UkazatelLtif:
    return _ukazatel(
        dny.hodnota,
        dny.stav == STAV_UPLNY,
        False,
        None if dny.stav == STAV_UPLNY else dny.duvod,
        jmenovatel,
        duvod_jmenovatele,
        ukazatel.metodika,
        ukazatel.koeficient,
        ukazatel.rozsah,
        citatel_chybi=dny.stav == STAV_NEUPLNY and dny.hodnota is None,
    )


def _doplnit_hospitalizaci(
    vysledek: VysledekHospitalizace,
    prispevek: PrispevekSouhrnu,
    otisk: OtiskStatistickehoProfilu,
) -> VysledekHospitalizace:
    if prispevek.zapoctene == 0 and prispevek.neurcene == 0:
        return vysledek
    if (
        otisk.minimalni_delka_hospitalizace != 1
        or not otisk.zahrnout_den_vzniku_hospitalizace
    ):
        skutecne = replace(
            vysledek.skutecne_dny,
            stav=STAV_NEUPLNY,
            duvod=DUVOD_SOUHRN_BEZ_METODICKEHO_OREZU,
        )
        return replace(vysledek, skutecne_dny=skutecne, metodicke_dny=skutecne)
    if prispevek.dny_hospitalizace is None or not prispevek.hospitalizace_uplne:
        if (
            vysledek.skutecne_dny.hodnota is None
            and prispevek.dny_hospitalizace is None
        ):
            hodnota = None
        else:
            hodnota = (vysledek.skutecne_dny.hodnota or 0) + (
                prispevek.dny_hospitalizace or 0
            )
        skutecne = VysledekPoctuDnu(
            hodnota=hodnota,
            stav=STAV_NEUPLNY,
            duvod=DUVOD_CHYBEJICI_UDAJ_SOUHRNU,
        )
        return replace(vysledek, skutecne_dny=skutecne, metodicke_dny=skutecne)
    skutecne = VysledekPoctuDnu(
        hodnota=(vysledek.skutecne_dny.hodnota or 0) + prispevek.dny_hospitalizace,
        stav=STAV_UPLNY if vysledek.skutecne_dny.stav == STAV_UPLNY else STAV_NEUPLNY,
        duvod=None
        if vysledek.skutecne_dny.stav == STAV_UPLNY
        else vysledek.skutecne_dny.duvod,
    )
    return replace(vysledek, skutecne_dny=skutecne, metodicke_dny=skutecne)


def _souhrn_dny_metodicky_slucitelne(otisk: OtiskStatistickehoProfilu) -> bool:
    return (
        otisk.zahrnout_den_vzniku_urazu is True
        and otisk.minimalni_delka_dpn_soucet == 1
        and isinstance(otisk.maximalni_delka_dpn, NeomezenaDelkaDpn)
        and otisk.metoda_dnu_dpn in {METODA_DNU_DPN_A, METODA_DNU_DPN_B}
    )


def _neuplny_podil(absolutni: AbsolutniUkazateleUrazovosti) -> DostupnyVysledek:
    if absolutni.celkem == 0:
        return _nedostupny(DUVOD_NULOVY_POCET_URAZU)
    hodnota = Decimal(absolutni.s_dpn) * Decimal(100) / Decimal(absolutni.celkem)
    return DostupnyVysledek(
        hodnota=hodnota,
        dostupny=True,
        uplny=False,
        duvod=DUVOD_CHYBEJICI_UDAJ_SOUHRNU,
    )


def _pricti_volitelne(
    hodnota: int | None,
    soucet: int,
    videne: bool,
    uplne: bool,
    duvody: list[str],
) -> tuple[int, bool, bool]:
    if hodnota is None:
        _pridej(duvody, DUVOD_CHYBEJICI_UDAJ_SOUHRNU)
        return soucet, videne, False
    return soucet + hodnota, True, uplne


def _pridej(duvody: list[str], duvod: str) -> None:
    if duvod not in duvody:
        duvody.append(duvod)
