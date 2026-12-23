"""Podklady stránky Souhrnný přehled.

Výsledky skládá z existujícího výpočetního jádra a skutečných dat Manažera.
Chybějící hodnotu nenahrazuje nulou a nevytváří demonstrační údaje.
Průběžné období vyhodnotí z dostupných vstupů, aniž by jádro měnilo přesnost.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from moduly.statistiky.jadro.metodika_ukazatelu import (
    text_metodiky_dnu_dpn,
    text_odstupu_od_urazu,
    text_prumerne_delky_dpn,
)
from moduly.statistiky.jadro.dny_dpn import (
    STAV_NEDOSTUPNY,
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
    DnyOdPoslednihoUrazu,
)
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    MesicniStatistickyVstup,
    RocniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA, StatistickyProfil
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_HODINY,
    DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
    DUVOD_NULOVY_POCET_ZAMESTNANCU,
    DostupnyVysledek,
)
from moduly.statistiky.jadro.vypocet import uraz_patri_do_obdobi
from moduly.statistiky.jadro.souhrny import souhrn_muze_patrit_do_obdobi, souhrn_patri_do_obdobi
from moduly.statistiky.sluzby.historicka_evidence import (
    nacti_historicke_urazy,
    nacti_historicke_vstupy,
    nacti_souhrnne_udaje,
)
from moduly.statistiky.sluzby.odstup_urazu import (
    spocitat_odstup_pro_evidenci,
    text_odstupu,
)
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
    _vstupy_rezimu,
    spocitat_spolecne_vyhodnoceni,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    nacti_hranici_zive_evidence,
    nacti_mesicni_vstupy,
    nacti_profily,
    nacti_rocni_cile,
)
from moduly.statistiky.sluzby.snimek_evidence import se_snimkem_evidence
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

NAZEV_GRAFU_KUMULATIVNI_CETNOSTI = "Kumulativní četnost všech pracovních úrazů"

NEUVEDENE_PRACOVISTE = "Neuvedeno"
_DVE_MISTA = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class ZobrazenyUkazatel:
    nazev: str
    hodnota: str
    stav: str
    duvod: str | None
    napoveda: str | None = None


@dataclass(frozen=True, slots=True)
class BodGrafu:
    popisek: str
    hodnota: Decimal | int | None
    stav: str
    doplnek: str = ""
    dolni_hranice: bool = False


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
    duvody_vstupu: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _MesicObdobi:
    rok: int
    mesic: int
    dny: int
    uplny: bool
    zacatek: date
    konec: date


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


@se_snimkem_evidence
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
    odstup = spocitat_odstup_pro_evidenci(
        rozhodny_den=rozhodny_den,
        rezim=rezim,
    )
    mesicni, rocni = _vstupy_rezimu(
        rezim,
        nacti_mesicni_vstupy(),
        nacti_historicke_vstupy(),
    )
    absolutni = vyhodnoceni.podle_profilu.zakladni.absolutni
    karty = (
        _karta_poctu("Pracovní úrazy celkem", absolutni.celkem, vyhodnoceni, "celkem"),
        _karta_poctu("Bez DPN", absolutni.bez_dpn, vyhodnoceni, "bez_dpn"),
        _karta_poctu("S DPN", absolutni.s_dpn, vyhodnoceni, "s_dpn"),
        _karta_poctu(
            "S DPN delší než 3 dny",
            absolutni.dpn_delsi_nez_3_kalendarni_dny,
            vyhodnoceni,
            "nad_tri",
        ),
        _karta_poctu("Závažné", absolutni.zavazne, vyhodnoceni, "zavazne"),
        _karta_poctu("Smrtelné", absolutni.smrtelne, vyhodnoceni, "smrtelne"),
    )
    zakladni = vyhodnoceni.podle_profilu.zakladni
    koeficient = vyhodnoceni.podle_profilu.otisk.koeficient_cetnosti
    cetnost_vsech = _zobrazit_cetnost(
        "Četnost všech úrazů",
        zakladni.cetnost_vsech,
        absolutni.celkem,
        obdobi,
        rozhodny_den,
        mesicni,
        rocni,
        koeficient,
        citatel_uplny=uplnost_poctu(vyhodnoceni, "celkem"),
    )
    cetnost_s_dpn = _zobrazit_cetnost(
        "Četnost úrazů s DPN",
        zakladni.cetnost_s_dpn,
        absolutni.s_dpn,
        obdobi,
        rozhodny_den,
        mesicni,
        rocni,
        koeficient,
        citatel_uplny=uplnost_poctu(vyhodnoceni, "s_dpn"),
    )
    cetnost_nad_3 = _zobrazit_cetnost(
        "Četnost úrazů s DPN delší než 3 dny",
        zakladni.cetnost_dpn_delsi_nez_3,
        absolutni.dpn_delsi_nez_3_kalendarni_dny,
        obdobi,
        rozhodny_den,
        mesicni,
        rocni,
        koeficient,
        citatel_uplny=uplnost_poctu(vyhodnoceni, "nad_tri"),
    )
    ltifr = _zobrazit_ltif(
        "LTIFR",
        vyhodnoceni,
        obdobi,
        rozhodny_den,
        rezim,
        profil,
        mesicni,
        rocni,
        "ltifr",
    )
    ltisr = _zobrazit_ltif(
        "LTISR",
        vyhodnoceni,
        obdobi,
        rozhodny_den,
        rezim,
        profil,
        mesicni,
        rocni,
        "ltisr",
    )
    dalsi = (
        cetnost_vsech,
        cetnost_s_dpn,
        cetnost_nad_3,
        ltifr,
        ltisr,
        _z_dnu(
            "Celkový počet dnů DPN",
            vyhodnoceni.podle_profilu.metodicke_dny,
            napoveda=text_metodiky_dnu_dpn(profil),
        ),
        _z_prumeru(
            "Průměrná délka ukončené DPN",
            zakladni.prumerna_delka_ukoncene_dpn,
            napoveda=text_prumerne_delky_dpn(),
        ),
        _z_odstupu(
            "Doba od posledního pracovního úrazu",
            odstup.od_posledniho_urazu,
            datum_urazu=odstup.datum_posledniho_urazu,
            rozhodny_den=rozhodny_den,
            rezim=rezim,
            s_dpn=False,
        ),
        _z_odstupu(
            "Doba od posledního úrazu s DPN",
            odstup.od_posledniho_urazu_s_dpn,
            datum_urazu=odstup.datum_posledniho_urazu_s_dpn,
            rozhodny_den=rozhodny_den,
            rezim=rezim,
            s_dpn=True,
        ),
    )
    mesice = _mesice(obdobi)
    vyvoj_urazu = []
    kumulativni = []
    vyvoj_dnu = []
    for zacatek, konec, popisek in mesice:
        cast = SledovaneObdobi(zacatek, konec)
        mesicni_vyhodnoceni = spocitat_spolecne_vyhodnoceni(
            cast,
            rozhodny_den=rozhodny_den,
            rezim=rezim,
            profil=profil,
        )
        if konec < date(konec.year, konec.month, monthrange(konec.year, konec.month)[1]):
            stav_mesice = STAV_PRUBEZNY_ZOBRAZENI
        elif mesicni_vyhodnoceni.informace.uplne:
            stav_mesice = STAV_UPLNY_ZOBRAZENI
        else:
            stav_mesice = STAV_NEUPLNY_ZOBRAZENI
        vyvoj_urazu.append(
            _bod_poctu_urazu(
                popisek,
                mesicni_vyhodnoceni,
                stav_mesice,
                cast,
                rozhodny_den,
                rezim,
            )
        )
        vyvoj_dnu.append(_bod_dnu(popisek, mesicni_vyhodnoceni.podle_profilu.metodicke_dny))
        kumul_obdobi = SledovaneObdobi(obdobi.zacatek, konec)
        kumul = spocitat_spolecne_vyhodnoceni(
            kumul_obdobi,
            rozhodny_den=rozhodny_den,
            rezim=rezim,
            profil=profil,
        )
        kumulativni.append(
            _bod_cetnosti(
                popisek,
                kumul,
                kumul_obdobi,
                rozhodny_den,
                mesicni,
                rocni,
            )
        )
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
        duvody_vstupu=_duvody_vstupu(dalsi[:5]),
    )


_UPLNOST_POCTU = {
    "celkem": "celkem_uplny",
    "bez_dpn": "bez_dpn_uplny",
    "s_dpn": "s_dpn_uplny",
    "nad_tri": "nad_tri_uplny",
    "zavazne": "zavazne_uplny",
    "smrtelne": "smrtelne_uplny",
}


def uplnost_poctu(vyhodnoceni: VysledekSpolecnehoVyhodnoceni, ukazatel: str) -> bool:
    """Úplnost jednoho počtu. Neurčené úrazy a souhrny ji ruší u všech ukazatelů."""
    if (
        vyhodnoceni.informace.neurcene_urazy
        or vyhodnoceni.prispevek_souhrnu.neurcene
    ):
        return False
    absolutni = vyhodnoceni.podle_profilu.zakladni.absolutni
    if ukazatel in {"s_dpn", "nad_tri", "bez_dpn"} and absolutni.metodicky_nejednoznacne:
        return False
    return bool(getattr(absolutni, _UPLNOST_POCTU[ukazatel]))


def text_poctu(hodnota: int, *, uplny: bool, dostupny: bool = True) -> str:
    if not dostupny:
        return "Nedostupné"
    if not uplny:
        return f"nejméně {hodnota}"
    return str(hodnota)


def _karta_poctu(
    nazev: str,
    hodnota: int,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
    ukazatel: str,
) -> ZobrazenyUkazatel:
    uplny = uplnost_poctu(vyhodnoceni, ukazatel)
    stav = STAV_UPLNY_ZOBRAZENI if uplny else STAV_NEUPLNY_ZOBRAZENI
    duvod = None if uplny else "Zobrazené číslo je známé minimum."
    return ZobrazenyUkazatel(nazev, text_poctu(hodnota, uplny=uplny), stav, duvod)


def _z_dostupneho(nazev: str, vysledek: DostupnyVysledek) -> ZobrazenyUkazatel:
    if not vysledek.dostupny or vysledek.hodnota is None:
        return ZobrazenyUkazatel(
            nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, vysledek.duvod
        )
    stav = STAV_UPLNY_ZOBRAZENI if vysledek.uplny else STAV_NEUPLNY_ZOBRAZENI
    return ZobrazenyUkazatel(nazev, _relativni(vysledek.hodnota), stav, vysledek.duvod)


def _text_cetnosti(hodnota: Decimal | int, *, zname_minimum: bool) -> str:
    text = _relativni(hodnota)
    if zname_minimum:
        return f"nejméně {text}"
    return text


def _cetnost_je_zname_minimum(
    *,
    stav: str,
    duvod: str | None,
    jmenovatel_znamy: bool,
) -> bool:
    """Známé minimum jen při neúplném čitateli a spolehlivě známém kladném jmenovateli."""
    if stav != STAV_NEUPLNY_ZOBRAZENI or not jmenovatel_znamy:
        return False
    if duvod and "Průběžný odhad" in duvod:
        return False
    return True


def _z_prumeru(
    nazev: str,
    vysledek: DostupnyVysledek,
    *,
    napoveda: str | None = None,
) -> ZobrazenyUkazatel:
    zobrazeny = _z_dostupneho(nazev, vysledek)
    if napoveda is None:
        return zobrazeny
    return ZobrazenyUkazatel(
        zobrazeny.nazev,
        zobrazeny.hodnota,
        zobrazeny.stav,
        zobrazeny.duvod,
        napoveda,
    )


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
    zname_minimum = _cetnost_je_zname_minimum(
        stav=stav,
        duvod=ukazatel.duvod,
        jmenovatel_znamy=ukazatel.jmenovatel is not None and ukazatel.jmenovatel > 0,
    )
    return ZobrazenyUkazatel(
        nazev,
        _text_cetnosti(ukazatel.hodnota, zname_minimum=zname_minimum),
        stav,
        ukazatel.duvod,
    )


def _z_odstupu(
    nazev: str,
    vysledek,
    *,
    datum_urazu: date | None = None,
    rozhodny_den: date | None = None,
    rezim: str | None = None,
    s_dpn: bool = False,
) -> ZobrazenyUkazatel:
    napoveda = None
    if rozhodny_den is not None and rezim is not None:
        napoveda = text_odstupu_od_urazu(
            datum_urazu=datum_urazu,
            rozhodny_den=rozhodny_den,
            rezim=rezim,
            s_dpn=s_dpn,
        )
    if vysledek.stav == STAV_NEDOSTUPNY or vysledek.hodnota is None:
        text = vysledek.duvod or "Nedostupné"
        return ZobrazenyUkazatel(
            nazev, text, STAV_NEDOSTUPNY_ZOBRAZENI, vysledek.duvod, napoveda
        )
    if vysledek.stav == STAV_UPLNY:
        stav = STAV_UPLNY_ZOBRAZENI
    else:
        stav = STAV_NEUPLNY_ZOBRAZENI
    duvod = vysledek.duvod
    if stav == STAV_UPLNY_ZOBRAZENI and rozhodny_den is not None:
        datum = "neuvedeno" if datum_urazu is None else (
            f"{datum_urazu.day}.{datum_urazu.month}.{datum_urazu.year}"
        )
        duvod = (
            f"{datum} · k {rozhodny_den.day}.{rozhodny_den.month}.{rozhodny_den.year} · dny"
        )
    return ZobrazenyUkazatel(
        nazev,
        text_odstupu(int(vysledek.hodnota), stav=vysledek.stav),
        stav,
        duvod,
        napoveda,
    )


def _z_dnu(nazev: str, vysledek, *, napoveda: str | None = None) -> ZobrazenyUkazatel:
    if vysledek.stav == STAV_NEDOSTUPNY or vysledek.hodnota is None:
        return ZobrazenyUkazatel(
            nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, vysledek.duvod, napoveda
        )
    if vysledek.stav == STAV_PRUBEZNY:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    elif vysledek.stav == STAV_UPLNY:
        stav = STAV_UPLNY_ZOBRAZENI
    else:
        stav = STAV_NEUPLNY_ZOBRAZENI
    if stav == STAV_NEUPLNY_ZOBRAZENI and vysledek.hodnota == 0:
        return ZobrazenyUkazatel(
            nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, vysledek.duvod, napoveda
        )
    if stav == STAV_NEUPLNY_ZOBRAZENI:
        return ZobrazenyUkazatel(
            nazev,
            text_poctu(int(vysledek.hodnota), uplny=False),
            stav,
            vysledek.duvod,
            napoveda,
        )
    return ZobrazenyUkazatel(
        nazev, _cele(vysledek.hodnota), stav, vysledek.duvod, napoveda
    )


def _bod_dostupneho(popisek: str, vysledek: DostupnyVysledek) -> BodGrafu:
    if not vysledek.dostupny or vysledek.hodnota is None:
        return BodGrafu(popisek, None, STAV_NEDOSTUPNY_ZOBRAZENI)
    stav = STAV_UPLNY_ZOBRAZENI if vysledek.uplny else STAV_NEUPLNY_ZOBRAZENI
    hodnota = vysledek.hodnota if type(vysledek.hodnota) is Decimal else Decimal(vysledek.hodnota)
    return BodGrafu(popisek, hodnota, stav)


def _bod_poctu_urazu(
    popisek: str,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
    stav_mesice: str,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
) -> BodGrafu:
    """Bod počtu úrazů. Chybějící historický údaj není skutečná nula.

    Stav bodu se řídí úplností počtu úrazů, ne úplností jiných ukazatelů.
    """
    celkem = vyhodnoceni.podle_profilu.zakladni.absolutni.celkem
    pocet_uplny = (
        vyhodnoceni.informace.neurcene_urazy == 0
        and vyhodnoceni.prispevek_souhrnu.celkem_uplny
        and vyhodnoceni.prispevek_souhrnu.neurcene == 0
    )
    if (not pocet_uplny and celkem == 0) or (
        celkem == 0 and _historicky_mesic_bez_evidence(obdobi, rozhodny_den, rezim)
    ):
        stav = (
            STAV_PRUBEZNY_ZOBRAZENI
            if stav_mesice == STAV_PRUBEZNY_ZOBRAZENI
            else STAV_NEDOSTUPNY_ZOBRAZENI
            if pocet_uplny
            else STAV_NEUPLNY_ZOBRAZENI
        )
        return BodGrafu(popisek, None, stav)
    if stav_mesice == STAV_PRUBEZNY_ZOBRAZENI:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    elif pocet_uplny:
        stav = STAV_UPLNY_ZOBRAZENI
    else:
        stav = STAV_NEUPLNY_ZOBRAZENI
    return BodGrafu(popisek, celkem, stav, dolni_hranice=not pocet_uplny)


def _historicky_mesic_bez_evidence(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
) -> bool:
    from moduly.statistiky.sluzby.uplnost_evidence import (
        historicky_mesic_bez_dolozene_uplnosti,
    )

    return historicky_mesic_bez_dolozene_uplnosti(obdobi, rozhodny_den, rezim)


def _bod_dnu(popisek: str, vysledek) -> BodGrafu:
    if vysledek.stav == STAV_NEDOSTUPNY or vysledek.hodnota is None:
        return BodGrafu(popisek, None, STAV_NEDOSTUPNY_ZOBRAZENI)
    if vysledek.stav == STAV_PRUBEZNY:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    elif vysledek.stav == STAV_NEUPLNY:
        stav = STAV_NEUPLNY_ZOBRAZENI
    else:
        stav = STAV_UPLNY_ZOBRAZENI
    if stav == STAV_NEUPLNY_ZOBRAZENI and vysledek.hodnota == 0:
        return BodGrafu(popisek, None, STAV_NEDOSTUPNY_ZOBRAZENI)
    return BodGrafu(
        popisek,
        vysledek.hodnota,
        stav,
        dolni_hranice=stav == STAV_NEUPLNY_ZOBRAZENI,
    )


def _relativni(hodnota: Decimal | int) -> str:
    cislo = Decimal(hodnota).quantize(_DVE_MISTA, rounding=ROUND_HALF_UP)
    return format(cislo, "f").replace(".", ",")


def _cele(hodnota: Decimal | int) -> str:
    if type(hodnota) is int:
        return str(hodnota)
    return str(int(hodnota))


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


def _mesice_obdobi(obdobi: SledovaneObdobi) -> tuple[_MesicObdobi, ...]:
    nalezene: list[_MesicObdobi] = []
    for zacatek, konec, _popisek in _mesice(obdobi):
        posledni = date(konec.year, konec.month, monthrange(konec.year, konec.month)[1])
        prvni = date(zacatek.year, zacatek.month, 1)
        nalezene.append(
            _MesicObdobi(
                rok=zacatek.year,
                mesic=zacatek.month,
                dny=(konec - zacatek).days + 1,
                uplny=zacatek == prvni and konec == posledni,
                zacatek=zacatek,
                konec=konec,
            )
        )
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


def _obdobi_prubezne(obdobi: SledovaneObdobi, rozhodny_den: date) -> bool:
    return obdobi.zacatek <= rozhodny_den <= obdobi.konec


def _mesic_otevreny(mesic: _MesicObdobi, rozhodny_den: date) -> bool:
    posledni = date(mesic.rok, mesic.mesic, monthrange(mesic.rok, mesic.mesic)[1])
    return (not mesic.uplny) or posledni > rozhodny_den


def _index_mesicu(
    vstupy: tuple[MesicniStatistickyVstup, ...],
) -> dict[tuple[int, int], MesicniStatistickyVstup]:
    return {(vstup.rok, vstup.mesic): vstup for vstup in vstupy}


def _index_roku(
    vstupy: tuple[RocniStatistickyVstup, ...],
) -> dict[int, RocniStatistickyVstup]:
    return {vstup.rok: vstup for vstup in vstupy}


def _rok_plne_pokryt(obdobi: SledovaneObdobi, rok: int) -> bool:
    return obdobi.zacatek <= date(rok, 1, 1) and date(rok, 12, 31) <= obdobi.konec


def _pocet_zamestnancu_mesice(
    mesic: _MesicObdobi,
    obdobi: SledovaneObdobi,
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
    podle_roku: dict[int, RocniStatistickyVstup],
) -> Decimal | None:
    if _rok_plne_pokryt(obdobi, mesic.rok) and mesic.rok in podle_roku:
        return podle_roku[mesic.rok].prumerny_pocet_zamestnancu
    vstup = podle_mesice.get((mesic.rok, mesic.mesic))
    if vstup is None:
        return None
    return vstup.prumerny_pocet_zamestnancu


def _hodiny_mesice(
    mesic: _MesicObdobi,
    obdobi: SledovaneObdobi,
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
    podle_roku: dict[int, RocniStatistickyVstup],
) -> int | None:
    if _rok_plne_pokryt(obdobi, mesic.rok) and mesic.rok in podle_roku:
        return podle_roku[mesic.rok].odpracovane_hodiny
    vstup = podle_mesice.get((mesic.rok, mesic.mesic))
    if vstup is None:
        return None
    return vstup.odpracovane_hodiny


def _popisek_mesice(rok: int, mesic: int) -> str:
    return f"{mesic:02d}/{rok}"


def _seznam_mesicu(mesice: tuple[tuple[int, int], ...] | list[tuple[int, int]]) -> str:
    from moduly.statistiky.jadro.kvalita_dat import text_intervalu_mesicu

    return text_intervalu_mesicu(mesice)


def _datum_text(den: date) -> str:
    return f"{den.day:02d}.{den.month:02d}.{den.year}"


def _rozsah_mesicu(pouzite: list[_MesicObdobi]) -> str:
    if not pouzite:
        return ""
    prvni = pouzite[0]
    posledni = pouzite[-1]
    if (prvni.rok, prvni.mesic) == (posledni.rok, posledni.mesic):
        return _popisek_mesice(prvni.rok, prvni.mesic)
    souvisle = True
    ocekavany = (prvni.rok, prvni.mesic)
    for mesic in pouzite:
        if (mesic.rok, mesic.mesic) != ocekavany:
            souvisle = False
            break
        if mesic.mesic == 12:
            ocekavany = (mesic.rok + 1, 1)
        else:
            ocekavany = (mesic.rok, mesic.mesic + 1)
    if souvisle:
        return (
            f"{_popisek_mesice(prvni.rok, prvni.mesic)}–"
            f"{_popisek_mesice(posledni.rok, posledni.mesic)}"
        )
    return _seznam_mesicu([(mesic.rok, mesic.mesic) for mesic in pouzite])


def _prumer_dostupnych_zamestnancu(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    mesicni: tuple[MesicniStatistickyVstup, ...],
    rocni: tuple[RocniStatistickyVstup, ...],
) -> tuple[Decimal | None, list[_MesicObdobi], list[tuple[int, int]], list[tuple[int, int]]]:
    podle_mesice = _index_mesicu(mesicni)
    podle_roku = _index_roku(rocni)
    pouzite: list[_MesicObdobi] = []
    chybi_aktualni: list[tuple[int, int]] = []
    chybi_historicke: list[tuple[int, int]] = []
    vaha = 0
    soucet = Decimal(0)
    for mesic in _mesice_obdobi(obdobi):
        pocet = _pocet_zamestnancu_mesice(mesic, obdobi, podle_mesice, podle_roku)
        klic = (mesic.rok, mesic.mesic)
        if pocet is None:
            if _mesic_otevreny(mesic, rozhodny_den):
                chybi_aktualni.append(klic)
            else:
                chybi_historicke.append(klic)
            continue
        pouzite.append(mesic)
        vaha += mesic.dny
        soucet += pocet * mesic.dny
    if vaha == 0:
        return None, pouzite, chybi_aktualni, chybi_historicke
    return soucet / Decimal(vaha), pouzite, chybi_aktualni, chybi_historicke


def _zobrazit_cetnost(
    nazev: str,
    jadro: DostupnyVysledek,
    pocet: int,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    mesicni: tuple[MesicniStatistickyVstup, ...],
    rocni: tuple[RocniStatistickyVstup, ...],
    koeficient: Decimal,
    *,
    citatel_uplny: bool,
) -> ZobrazenyUkazatel:
    prumer, pouzite, chybi_aktualni, chybi_historicke = _prumer_dostupnych_zamestnancu(
        obdobi,
        rozhodny_den,
        mesicni,
        rocni,
    )
    if chybi_historicke:
        duvod = (
            "Chybí počet zaměstnanců za "
            + _seznam_mesicu(chybi_historicke)
            + "."
        )
        if chybi_aktualni:
            duvod += " Chybí také údaj otevřeného měsíce."
        return ZobrazenyUkazatel(nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, duvod)
    if jadro.dostupny and jadro.hodnota is not None and not chybi_aktualni:
        stav = STAV_UPLNY_ZOBRAZENI if jadro.uplny else STAV_NEUPLNY_ZOBRAZENI
        if _obdobi_prubezne(obdobi, rozhodny_den) and jadro.uplny:
            stav = STAV_PRUBEZNY_ZOBRAZENI
        duvod = jadro.duvod
        if stav == STAV_PRUBEZNY_ZOBRAZENI and duvod is None:
            duvod = "Sledované období je průběžné."
        zname_minimum = _cetnost_je_zname_minimum(
            stav=stav,
            duvod=duvod,
            jmenovatel_znamy=True,
        )
        return ZobrazenyUkazatel(
            nazev,
            _text_cetnosti(jadro.hodnota, zname_minimum=zname_minimum),
            stav,
            duvod,
        )
    if not chybi_aktualni:
        zobrazeny = _z_dostupneho(nazev, jadro)
        if zobrazeny.hodnota == "Nedostupné":
            return zobrazeny
        zname_minimum = _cetnost_je_zname_minimum(
            stav=zobrazeny.stav,
            duvod=zobrazeny.duvod,
            jmenovatel_znamy=jadro.dostupny and jadro.hodnota is not None,
        )
        if not zname_minimum:
            return zobrazeny
        return ZobrazenyUkazatel(
            nazev,
            _text_cetnosti(jadro.hodnota, zname_minimum=True),
            zobrazeny.stav,
            zobrazeny.duvod,
        )
    if prumer is None:
        return ZobrazenyUkazatel(
            nazev,
            "Nedostupné",
            STAV_NEDOSTUPNY_ZOBRAZENI,
            jadro.duvod or DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
        )
    if prumer == 0:
        return ZobrazenyUkazatel(
            nazev,
            "Nedostupné",
            STAV_NEDOSTUPNY_ZOBRAZENI,
            DUVOD_NULOVY_POCET_ZAMESTNANCU,
        )
    hodnota = Decimal(pocet) * koeficient / prumer
    stav = STAV_PRUBEZNY_ZOBRAZENI if citatel_uplny else STAV_NEUPLNY_ZOBRAZENI
    duvod = (
        "Průběžný odhad. Jmenovatel: průměrný počet zaměstnanců "
        f"{_relativni(prumer)} z dostupných měsíců {_rozsah_mesicu(pouzite)}."
    )
    if not citatel_uplny and jadro.duvod:
        duvod = f"{jadro.duvod} {duvod}"
    return ZobrazenyUkazatel(nazev, _relativni(hodnota), stav, duvod)


def _bod_cetnosti(
    popisek: str,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    mesicni: tuple[MesicniStatistickyVstup, ...],
    rocni: tuple[RocniStatistickyVstup, ...],
) -> BodGrafu:
    zakladni = vyhodnoceni.podle_profilu.zakladni
    ukazatel = _zobrazit_cetnost(
        "Četnost všech úrazů",
        zakladni.cetnost_vsech,
        zakladni.absolutni.celkem,
        obdobi,
        rozhodny_den,
        mesicni,
        rocni,
        vyhodnoceni.podle_profilu.otisk.koeficient_cetnosti,
        citatel_uplny=True,
    )
    if ukazatel.hodnota == "Nedostupné":
        return BodGrafu(popisek, None, STAV_NEDOSTUPNY_ZOBRAZENI)
    jadro = zakladni.cetnost_vsech
    if jadro.dostupny and jadro.hodnota is not None:
        hodnota = jadro.hodnota if type(jadro.hodnota) is Decimal else Decimal(jadro.hodnota)
        return BodGrafu(
            popisek,
            hodnota,
            ukazatel.stav,
            dolni_hranice=ukazatel.hodnota.startswith("nejméně "),
        )
    prumer, _pouzite, _aktualni, _historicke = _prumer_dostupnych_zamestnancu(
        obdobi,
        rozhodny_den,
        mesicni,
        rocni,
    )
    if prumer is None or prumer == 0:
        return BodGrafu(popisek, None, STAV_NEDOSTUPNY_ZOBRAZENI)
    hodnota = (
        Decimal(zakladni.absolutni.celkem)
        * vyhodnoceni.podle_profilu.otisk.koeficient_cetnosti
        / prumer
    )
    return BodGrafu(popisek, hodnota, ukazatel.stav)


def _mesic_uplny_k_rozhodnemu_dni(mesic: _MesicObdobi, rozhodny_den: date) -> bool:
    posledni = date(mesic.rok, mesic.mesic, monthrange(mesic.rok, mesic.mesic)[1])
    return mesic.uplny and posledni <= rozhodny_den


def _posledni_uplne_pokryte_obdobi(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    mesicni: tuple[MesicniStatistickyVstup, ...],
    rocni: tuple[RocniStatistickyVstup, ...],
) -> tuple[SledovaneObdobi | None, list[tuple[int, int]], bool]:
    podle_mesice = _index_mesicu(mesicni)
    podle_roku = _index_roku(rocni)
    pokryte: list[_MesicObdobi] = []
    chybejici: list[tuple[int, int]] = []
    preruseno = False
    ma_otevreny = False
    for mesic in _mesice_obdobi(obdobi):
        klic = (mesic.rok, mesic.mesic)
        if not _mesic_uplny_k_rozhodnemu_dni(mesic, rozhodny_den):
            ma_otevreny = True
            continue
        hodiny = _hodiny_mesice(mesic, obdobi, podle_mesice, podle_roku)
        if hodiny is None:
            chybejici.append(klic)
            preruseno = True
            continue
        if preruseno:
            continue
        pokryte.append(mesic)
    if not pokryte:
        return None, chybejici, ma_otevreny
    return (
        SledovaneObdobi(pokryte[0].zacatek, pokryte[-1].konec),
        chybejici,
        ma_otevreny,
    )


def _hodiny_aktualniho_mesice_nedostupne(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    mesicni: tuple[MesicniStatistickyVstup, ...],
    rocni: tuple[RocniStatistickyVstup, ...],
) -> bool:
    for mesic in _mesice_obdobi(obdobi):
        if not _mesic_otevreny(mesic, rozhodny_den):
            continue
        if not _mesic_uplny_k_rozhodnemu_dni(mesic, rozhodny_den):
            return True
        hodiny = _hodiny_mesice(
            mesic,
            obdobi,
            _index_mesicu(mesicni),
            _index_roku(rocni),
        )
        if hodiny is None:
            return True
    return False


def _zobrazit_ltif(
    nazev: str,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
    profil: StatistickyProfil,
    mesicni: tuple[MesicniStatistickyVstup, ...],
    rocni: tuple[RocniStatistickyVstup, ...],
    pole: str,
) -> ZobrazenyUkazatel:
    ukazatel = getattr(vyhodnoceni.podle_profilu, pole)
    aktualni_nedostupne = _hodiny_aktualniho_mesice_nedostupne(
        obdobi,
        rozhodny_den,
        mesicni,
        rocni,
    )
    if ukazatel.dostupny and ukazatel.hodnota is not None and not aktualni_nedostupne:
        zobrazeny = _z_ltif(nazev, ukazatel)
        if _obdobi_prubezne(obdobi, rozhodny_den) and zobrazeny.stav == STAV_UPLNY_ZOBRAZENI:
            return ZobrazenyUkazatel(
                nazev,
                zobrazeny.hodnota,
                STAV_PRUBEZNY_ZOBRAZENI,
                zobrazeny.duvod or "Sledované období je průběžné.",
            )
        return zobrazeny
    if not aktualni_nedostupne:
        return _z_ltif(nazev, ukazatel)
    zkracene, chybejici, _aktualni = _posledni_uplne_pokryte_obdobi(
        obdobi,
        rozhodny_den,
        mesicni,
        rocni,
    )
    if zkracene is None:
        duvod = ukazatel.duvod or DUVOD_CHYBEJICI_HODINY
        if chybejici:
            duvod = "Chybí odpracované hodiny za " + _seznam_mesicu(chybejici) + "."
        return ZobrazenyUkazatel(nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, duvod)
    zkracene_vyhodnoceni = spocitat_spolecne_vyhodnoceni(
        zkracene,
        rozhodny_den=rozhodny_den,
        rezim=rezim,
        profil=profil,
    )
    zkraceny = getattr(zkracene_vyhodnoceni.podle_profilu, pole)
    if not zkraceny.dostupny or zkraceny.hodnota is None:
        duvod = zkraceny.duvod or ukazatel.duvod
        if chybejici:
            chybi = "Chybí odpracované hodiny za " + _seznam_mesicu(chybejici) + "."
            duvod = f"{chybi} {duvod}" if duvod else chybi
        return ZobrazenyUkazatel(nazev, "Nedostupné", STAV_NEDOSTUPNY_ZOBRAZENI, duvod)
    duvod = (
        f"Období výpočtu: {_datum_text(zkracene.zacatek)}–{_datum_text(zkracene.konec)}."
    )
    if zkraceny.jmenovatel is not None:
        duvod += f" Jmenovatel: {zkraceny.jmenovatel} odpracovaných hodin."
    if chybejici:
        duvod += " Chybí odpracované hodiny za " + _seznam_mesicu(chybejici) + "."
        stav = STAV_NEUPLNY_ZOBRAZENI
    elif zkraceny.prubezny:
        stav = STAV_PRUBEZNY_ZOBRAZENI
        if zkraceny.duvod:
            duvod += f" {zkraceny.duvod}"
    else:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    return ZobrazenyUkazatel(nazev, _relativni(zkraceny.hodnota), stav, duvod)


def _duvody_vstupu(ukazatele: tuple[ZobrazenyUkazatel, ...]) -> tuple[str, ...]:
    duvody: list[str] = []
    for ukazatel in ukazatele:
        if ukazatel.stav not in {STAV_NEDOSTUPNY_ZOBRAZENI, STAV_NEUPLNY_ZOBRAZENI}:
            continue
        if not ukazatel.duvod or ukazatel.duvod in duvody:
            continue
        duvody.append(ukazatel.duvod)
    return tuple(duvody)
