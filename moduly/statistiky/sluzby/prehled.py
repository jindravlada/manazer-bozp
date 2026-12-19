"""Podklady stránky Souhrnný přehled.

Výsledky skládá z existujícího výpočetního jádra a skutečných dat Manažera.
Chybějící hodnotu nenahrazuje nulou a nevytváří demonstrační údaje.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from moduly.statistiky.jadro.dny_dpn import (
    STAV_NEDOSTUPNY,
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
    DnyOdPoslednihoUrazu,
    spocitat_dny_od_posledniho_urazu,
)
from moduly.statistiky.jadro.modely import ZDROJ_HISTORICKY, SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA, StatistickyProfil
from moduly.statistiky.jadro.relativni import DostupnyVysledek
from moduly.statistiky.jadro.vypocet import uraz_patri_do_obdobi
from moduly.statistiky.sluzby.historicka_evidence import nacti_historicke_urazy
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
    VysledekSpolecnehoVyhodnoceni,
    _historicky_uraz,
    _nastal_k_rozhodnemu_dni,
    _patri_do_ziveho_rezimu,
    _prekryva_knihu,
    _useky_knihy,
    spocitat_spolecne_vyhodnoceni,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    nacti_hranici_zive_evidence,
    nacti_profily,
    nacti_rocni_cile,
)
from moduly.statistiky.sluzby.ziva_evidence import nacti_urazy

PREDNASTAVENI_AKTUALNI_ROK = "aktualni_rok"
PREDNASTAVENI_PREDCHOZI_ROK = "predchozi_rok"
PREDNASTAVENI_AKTUALNI_MESIC = "aktualni_mesic"
PREDNASTAVENI_PREDCHOZI_MESIC = "predchozi_mesic"
PREDNASTAVENI_POSLEDNICH_12 = "poslednich_12"

STAV_UPLNY_ZOBRAZENI = "uplny"
STAV_NEUPLNY_ZOBRAZENI = "neuplny"
STAV_PRUBEZNY_ZOBRAZENI = "prubezny"
STAV_NEDOSTUPNY_ZOBRAZENI = "nedostupny"

NEUVEDENE_PRACOVISTE = "Neuvedeno"


@dataclass(frozen=True, slots=True)
class ZobrazenyUkazatel:
    nazev: str
    hodnota: str
    stav: str
    duvod: str | None


@dataclass(frozen=True, slots=True)
class BodGrafu:
    popisek: str
    hodnota: Decimal | int | None
    stav: str


@dataclass(frozen=True, slots=True)
class SouhrnnyPrehled:
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni
    karty: tuple[ZobrazenyUkazatel, ...]
    dalsi: tuple[ZobrazenyUkazatel, ...]
    odstup: DnyOdPoslednihoUrazu
    vyvoj_urazu: tuple[BodGrafu, ...]
    kumulativni_cetnost: tuple[BodGrafu, ...]
    cil_cetnosti: Decimal | None
    vyvoj_dnu_dpn: tuple[BodGrafu, ...]
    organizace: tuple[tuple[str, int], ...]
    organizace_uplna: bool


def vychozi_obdobi(dnes: date) -> SledovaneObdobi:
    return SledovaneObdobi(date(dnes.year, 1, 1), dnes)


def obdobi_prednastaveni(klic: str, dnes: date) -> SledovaneObdobi:
    if klic == PREDNASTAVENI_AKTUALNI_ROK:
        return vychozi_obdobi(dnes)
    if klic == PREDNASTAVENI_PREDCHOZI_ROK:
        return SledovaneObdobi(date(dnes.year - 1, 1, 1), date(dnes.year - 1, 12, 31))
    if klic == PREDNASTAVENI_AKTUALNI_MESIC:
        return SledovaneObdobi(date(dnes.year, dnes.month, 1), dnes)
    if klic == PREDNASTAVENI_PREDCHOZI_MESIC:
        prvni = date(dnes.year, dnes.month, 1)
        konec = prvni - timedelta(days=1)
        return SledovaneObdobi(date(konec.year, konec.month, 1), konec)
    if klic == PREDNASTAVENI_POSLEDNICH_12:
        mesic = dnes.month - 11
        rok = dnes.year
        while mesic <= 0:
            mesic += 12
            rok -= 1
        return SledovaneObdobi(date(rok, mesic, 1), dnes)
    raise ValueError("Neznámá časová předvolba.")


def dostupne_profily() -> tuple[StatistickyProfil, ...]:
    nactene = nacti_profily()
    if any(profil.identifikator == STANDARDNI_STATISTIKA.identifikator for profil in nactene):
        return nactene
    return (STANDARDNI_STATISTIKA, *nactene)


def sestavit_souhrnny_prehled(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    rezim: str,
    profil: StatistickyProfil,
) -> SouhrnnyPrehled:
    vyhodnoceni = spocitat_spolecne_vyhodnoceni(
        obdobi,
        rozhodny_den=rozhodny_den,
        rezim=rezim,
        profil=profil,
    )
    odstup = spocitat_dny_od_posledniho_urazu(
        vyhodnoceni.jednotlive_urazy,
        rozhodny_den=rozhodny_den,
        obdobi_pro_klasifikaci=obdobi,
    )
    absolutni = vyhodnoceni.podle_profilu.zakladni.absolutni
    stav_karet = (
        STAV_NEUPLNY_ZOBRAZENI
        if not vyhodnoceni.informace.uplne or absolutni.metodicky_nejednoznacne
        else STAV_UPLNY_ZOBRAZENI
    )
    karty = (
        _karta("Pracovní úrazy celkem", absolutni.celkem, stav_karet),
        _karta("Bez DPN", absolutni.bez_dpn, stav_karet),
        _karta("S DPN", absolutni.s_dpn, stav_karet),
        _karta("S DPN delší než 3 dny", absolutni.dpn_delsi_nez_3_kalendarni_dny, stav_karet),
        _karta("Závažné", absolutni.zavazne, stav_karet),
        _karta("Smrtelné", absolutni.smrtelne, stav_karet),
    )
    zakladni = vyhodnoceni.podle_profilu.zakladni
    dalsi = (
        _z_dostupneho("Četnost všech úrazů", zakladni.cetnost_vsech),
        _z_dostupneho("Četnost úrazů s DPN", zakladni.cetnost_s_dpn),
        _z_dostupneho("Četnost úrazů s DPN delší než 3 dny", zakladni.cetnost_dpn_delsi_nez_3),
        _z_ltif("LTIFR", vyhodnoceni.podle_profilu.ltifr),
        _z_ltif("LTISR", vyhodnoceni.podle_profilu.ltisr),
        _z_dnu("Celkový počet dnů DPN", vyhodnoceni.podle_profilu.metodicke_dny),
        _z_dostupneho("Průměrná délka ukončené DPN", zakladni.prumerna_delka_ukoncene_dpn),
        _z_dnu("Doba od posledního pracovního úrazu", odstup.od_posledniho_urazu),
        _z_dnu("Doba od posledního úrazu s DPN", odstup.od_posledniho_urazu_s_dpn),
    )
    mesice = _mesice(obdobi)
    vyvoj_urazu = []
    kumulativni = []
    vyvoj_dnu = []
    for zacatek, konec, popisek in mesice:
        cast = SledovaneObdobi(zacatek, konec)
        mesicni = spocitat_spolecne_vyhodnoceni(
            cast,
            rozhodny_den=rozhodny_den,
            rezim=rezim,
            profil=profil,
        )
        if konec < date(konec.year, konec.month, monthrange(konec.year, konec.month)[1]):
            stav_mesice = STAV_PRUBEZNY_ZOBRAZENI
        elif mesicni.informace.uplne:
            stav_mesice = STAV_UPLNY_ZOBRAZENI
        else:
            stav_mesice = STAV_NEUPLNY_ZOBRAZENI
        vyvoj_urazu.append(
            BodGrafu(popisek, mesicni.podle_profilu.zakladni.absolutni.celkem, stav_mesice)
        )
        vyvoj_dnu.append(_bod_dnu(popisek, mesicni.podle_profilu.metodicke_dny))
        kumul = spocitat_spolecne_vyhodnoceni(
            SledovaneObdobi(obdobi.zacatek, konec),
            rozhodny_den=rozhodny_den,
            rezim=rezim,
            profil=profil,
        )
        cetnost = kumul.podle_profilu.zakladni.cetnost_vsech
        kumulativni.append(_bod_dostupneho(popisek, cetnost))
    cil = _cil_cetnosti(obdobi)
    organizace, organizace_uplna = _organizace(obdobi, rozhodny_den, rezim, vyhodnoceni)
    return SouhrnnyPrehled(
        vyhodnoceni=vyhodnoceni,
        karty=karty,
        dalsi=dalsi,
        odstup=odstup,
        vyvoj_urazu=tuple(vyvoj_urazu),
        kumulativni_cetnost=tuple(kumulativni),
        cil_cetnosti=cil,
        vyvoj_dnu_dpn=tuple(vyvoj_dnu),
        organizace=organizace,
        organizace_uplna=organizace_uplna,
    )


def _karta(nazev: str, hodnota: int, stav: str) -> ZobrazenyUkazatel:
    return ZobrazenyUkazatel(nazev, str(hodnota), stav, None)


def _z_dostupneho(nazev: str, vysledek: DostupnyVysledek) -> ZobrazenyUkazatel:
    if not vysledek.dostupny or vysledek.hodnota is None:
        return ZobrazenyUkazatel(
            nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, vysledek.duvod
        )
    stav = STAV_UPLNY_ZOBRAZENI if vysledek.uplny else STAV_NEUPLNY_ZOBRAZENI
    return ZobrazenyUkazatel(nazev, _cislo(vysledek.hodnota), stav, vysledek.duvod)


def _z_ltif(nazev: str, ukazatel) -> ZobrazenyUkazatel:
    if not ukazatel.dostupny or ukazatel.hodnota is None:
        return ZobrazenyUkazatel(
            nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, ukazatel.duvod
        )
    if ukazatel.prubezny:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    elif ukazatel.uplny:
        stav = STAV_UPLNY_ZOBRAZENI
    else:
        stav = STAV_NEUPLNY_ZOBRAZENI
    return ZobrazenyUkazatel(nazev, _cislo(ukazatel.hodnota), stav, ukazatel.duvod)


def _z_dnu(nazev: str, vysledek) -> ZobrazenyUkazatel:
    if vysledek.stav == STAV_NEDOSTUPNY or vysledek.hodnota is None:
        return ZobrazenyUkazatel(
            nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, vysledek.duvod
        )
    if vysledek.stav == STAV_PRUBEZNY:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    elif vysledek.stav == STAV_UPLNY:
        stav = STAV_UPLNY_ZOBRAZENI
    else:
        stav = STAV_NEUPLNY_ZOBRAZENI
    return ZobrazenyUkazatel(nazev, str(vysledek.hodnota), stav, vysledek.duvod)


def _bod_dostupneho(popisek: str, vysledek: DostupnyVysledek) -> BodGrafu:
    if not vysledek.dostupny or vysledek.hodnota is None:
        return BodGrafu(popisek, None, STAV_NEDOSTUPNY_ZOBRAZENI)
    stav = STAV_UPLNY_ZOBRAZENI if vysledek.uplny else STAV_NEUPLNY_ZOBRAZENI
    hodnota = vysledek.hodnota if type(vysledek.hodnota) is Decimal else Decimal(vysledek.hodnota)
    return BodGrafu(popisek, hodnota, stav)


def _bod_dnu(popisek: str, vysledek) -> BodGrafu:
    if vysledek.stav == STAV_NEDOSTUPNY or vysledek.hodnota is None:
        return BodGrafu(popisek, None, STAV_NEDOSTUPNY_ZOBRAZENI)
    if vysledek.stav == STAV_PRUBEZNY:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    elif vysledek.stav == STAV_NEUPLNY:
        stav = STAV_NEUPLNY_ZOBRAZENI
    else:
        stav = STAV_UPLNY_ZOBRAZENI
    return BodGrafu(popisek, vysledek.hodnota, stav)


def _cislo(hodnota: Decimal | int) -> str:
    if type(hodnota) is int:
        return str(hodnota)
    text = format(hodnota.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _mesice(obdobi: SledovaneObdobi) -> tuple[tuple[date, date, str], ...]:
    nalezene: list[tuple[date, date, str]] = []
    rok = obdobi.zacatek.year
    mesic = obdobi.zacatek.month
    while (rok, mesic) <= (obdobi.konec.year, obdobi.konec.month):
        prvni = date(rok, mesic, 1)
        posledni = date(rok, mesic, monthrange(rok, mesic)[1])
        zacatek = obdobi.zacatek if obdobi.zacatek > prvni else prvni
        konec = obdobi.konec if obdobi.konec < posledni else posledni
        nalezene.append((zacatek, konec, f"{mesic:02d}/{rok}"))
        if mesic == 12:
            rok += 1
            mesic = 1
        else:
            mesic += 1
    return tuple(nalezene)


def _cil_cetnosti(obdobi: SledovaneObdobi) -> Decimal | None:
    if obdobi.zacatek.year != obdobi.konec.year:
        return None
    cile = nacti_rocni_cile(obdobi.zacatek.year)
    if not cile:
        return None
    return cile[0].cetnost_vsech


def _organizace(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
) -> tuple[tuple[tuple[str, int], ...], bool]:
    pocty: dict[str, int] = {}
    uplne = vyhodnoceni.prispevek_souhrnu.zapoctene == 0
    hranice = nacti_hranici_zive_evidence()
    zive = nacti_urazy(obdobi, rozhodny_den=rozhodny_den)
    kniha_useky = _useky_knihy(zive)
    if rezim in {REZIM_ZIVA, REZIM_SPOLECNA}:
        for polozka in zive:
            if not _patri_do_ziveho_rezimu(polozka, hranice, rezim):
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            if not uraz_patri_do_obdobi(polozka.uraz, obdobi, rozhodny_den):
                continue
            _pricti_pracoviste(pocty, polozka.charakteristika.pracoviste)
            if not polozka.charakteristika.pracoviste:
                uplne = False
    if rezim == REZIM_HISTORICKA:
        for polozka in zive:
            if polozka.uraz.zdroj != ZDROJ_HISTORICKY:
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            if not uraz_patri_do_obdobi(polozka.uraz, obdobi, rozhodny_den):
                continue
            _pricti_pracoviste(pocty, polozka.charakteristika.pracoviste)
            if not polozka.charakteristika.pracoviste:
                uplne = False
    if rezim in {REZIM_HISTORICKA, REZIM_SPOLECNA}:
        for ulozeny in nacti_historicke_urazy():
            if _prekryva_knihu(ulozeny, kniha_useky):
                uplne = False
                continue
            uraz = _historicky_uraz(ulozeny, rozhodny_den)
            if not _nastal_k_rozhodnemu_dni(uraz, rozhodny_den):
                continue
            if not uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den):
                continue
            _pricti_pracoviste(pocty, ulozeny.pracoviste)
            if not ulozeny.pracoviste:
                uplne = False
    return tuple(sorted(pocty.items(), key=lambda polozka: (-polozka[1], polozka[0]))), uplne


def _pricti_pracoviste(pocty: dict[str, int], pracoviste: str | None) -> None:
    nazev = pracoviste or NEUVEDENE_PRACOVISTE
    pocty[nazev] = pocty.get(nazev, 0) + 1
