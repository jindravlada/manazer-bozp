"""Sestavení anonymního snímku statistického exportu.

Služba jen čte existující výpočty záložek. Nový výpočet ukazatelů
nevzniká. Snímek zachová filtry, metodiku, jednotky, úplnost a důvody
nedostupnosti. Kvalita dat se skládá jen souhrnně.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from moduly.statistiky.jadro.export_model import (
    EXPORTNI_PREHLEDY,
    JEDNOTKA_CETNOST,
    JEDNOTKA_DNY,
    JEDNOTKA_LTIF,
    JEDNOTKA_MESICE,
    JEDNOTKA_POCET,
    JEDNOTKA_PODIL,
    JEDNOTKA_PROCENTA,
    JEDNOTKA_ROKY,
    PREHLED_ANALYZY,
    PREHLED_CASOVE,
    PREHLED_KVALITA,
    PREHLED_NEMOCI,
    PREHLED_SOUHRN,
    PREHLED_STRUKTURA,
    PREHLED_VYSETROVANI,
    ROZSAH_AKTUALNI,
    ROZSAH_VSECHNA,
    ROZSAHY_ZOBRAZENI,
    TYP_GRAFU_CARA,
    TYP_GRAFU_KOLAC,
    TYP_GRAFU_KOMBINACE,
    TYP_GRAFU_PARETO,
    TYP_GRAFU_RADY,
    TYP_GRAFU_SLOUPCE,
    TYP_GRAFU_SLOUPCE_SVISLE,
    BodGrafuExportu,
    FiltryExportu,
    GrafExportu,
    MetodikaExportu,
    MistniVolbyExportu,
    PrehledExportu,
    RadaGrafuExportu,
    SloupecExportu,
    SnimekExportuStatistik,
    TabulkaExportu,
    VyberPrehleduExportu,
    bunka_hodnoty_ukazatele,
    ciselna_bunka,
    textova_bunka,
    ukazatel,
)
from moduly.statistiky.jadro.kvalita_dat import (
    OBLAST_ZAMESTNANCI,
    OBLASTI,
    POZNAMKA_DIAGNOSTIKA,
    kratky_duvod,
)
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.jadro.struktura_zamestnancu import NEZJISTENO as NEZJISTENO_STRUKTURA
from moduly.statistiky.sluzby.analyzy_urazovosti import (
    CLENENI as CLENENI_ANALYZ,
    CLENENI_ORGANIZACE,
    UKAZATELE as UKAZATELE_ANALYZ,
    UKAZATEL_CELKEM as UKAZATEL_ANALYZ_CELKEM,
    ZOBRAZENI as ZOBRAZENI_ANALYZ,
    ZOBRAZENI_KOMBINACE,
    ZOBRAZENI_PARETO,
    ZOBRAZENI_KOLAC,
    ZOBRAZENI_SLOUPCE,
    ZOBRAZENI_SLOUPCE_SVISLE,
    povolena_zobrazeni as povolena_zobrazeni_analyz,
    sestavit_analyzu_urazovosti,
    vychozi_zobrazeni as vychozi_zobrazeni_analyz,
)
from moduly.statistiky.sluzby.casove_analyzy import (
    CLENENI as CLENENI_CASOVE,
    CLENENI_MESICNI,
    UKAZATEL_CELKEM as UKAZATEL_CASOVE_CELKEM,
    ZOBRAZENI as ZOBRAZENI_CASOVE,
    ZOBRAZENI_MEZIROCNI,
    ZOBRAZENI_VYVOJ,
    povolena_zobrazeni as povolena_zobrazeni_casova,
    sestavit_casovou_analyzu,
)
from moduly.statistiky.sluzby.historicka_evidence import nacti_historicke_vstupy
from moduly.statistiky.sluzby.kvalita_dat import sestavit_prehled_kvality_dat
from moduly.statistiky.sluzby.nemoci_prehled import (
    UKAZATEL_DNY,
    UKAZATEL_DNY_PRIPADU,
    UKAZATEL_UZNANE,
    ZOBRAZENI as ZOBRAZENI_NEMOCI,
    ZOBRAZENI_MEZIROCNI as ZOBRAZENI_NEMOCI_MEZIROCNI,
    ZOBRAZENI_PREHLED,
    ZOBRAZENI_VYVOJ as ZOBRAZENI_NEMOCI_VYVOJ,
    sestavit_prehled_nemoci,
)
from moduly.statistiky.sluzby.prehled import (
    NAZEV_GRAFU_KUMULATIVNI_CETNOSTI,
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    _posledni_uplne_pokryte_obdobi,
    _prumer_dostupnych_zamestnancu,
    _zobrazit_cetnost,
    _zobrazit_ltif,
    sestavit_souhrnny_prehled,
)
from moduly.statistiky.sluzby.snimek_evidence import se_snimkem_evidence
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
    _vstupy_rezimu,
    spocitat_spolecne_vyhodnoceni,
)
from moduly.statistiky.sluzby.statisticke_zazemi import nacti_mesicni_vstupy
from moduly.statistiky.sluzby.struktura_zamestnancu import sestavit_strukturu_zamestnancu
from moduly.statistiky.sluzby.vysetrovani_opatreni import (
    ZOBRAZENI as ZOBRAZENI_VYSETROVANI,
    ZOBRAZENI_VYSETROVANI as ZOBRAZENI_STAV_VYSETROVANI,
    ZOBRAZENI_VYVOJ as ZOBRAZENI_VYSETROVANI_VYVOJ,
    sestavit_prehled_vysetrovani_opatreni,
)
ZOBRAZENI_POHLAVI = "pohlavi"
ZOBRAZENI_VEK = "vek"
ZOBRAZENI_DELKA = "delka"
ZOBRAZENI_PROFESE = "profese"
ZOBRAZENI_ORGANIZACE = "organizace"
ZOBRAZENI_VEK_POHLAVI = "vek_pohlavi"
ZOBRAZENI_VEK_PROFESE = "vek_profese"
ZOBRAZENI_STRUKTURA = (
    (ZOBRAZENI_POHLAVI, "Zastoupení mužů a žen"),
    (ZOBRAZENI_VEK, "Věková struktura"),
    (ZOBRAZENI_DELKA, "Struktura podle délky zaměstnání"),
    (ZOBRAZENI_PROFESE, "Struktura podle profesí (CZ-ISCO)"),
    (ZOBRAZENI_ORGANIZACE, "Struktura podle organizačního zařazení"),
    (ZOBRAZENI_VEK_POHLAVI, "Průměrný věk podle pohlaví"),
    (ZOBRAZENI_VEK_PROFESE, "Průměrný věk podle profesí"),
)

_NAZVY_PREHLEDU = dict(EXPORTNI_PREHLEDY)
_REZIMY = frozenset({REZIM_ZIVA, REZIM_HISTORICKA, REZIM_SPOLECNA})
_NAZVY_REZIMU = {
    REZIM_SPOLECNA: "Společné vyhodnocení",
    REZIM_ZIVA: "Pouze živá evidence",
    REZIM_HISTORICKA: "Pouze historická evidence",
}


def vychozi_volby(klic: str) -> MistniVolbyExportu:
    if klic == PREHLED_CASOVE:
        return MistniVolbyExportu(
            zobrazeni=ZOBRAZENI_VYVOJ,
            ukazatel=UKAZATEL_CASOVE_CELKEM,
            cleneni=CLENENI_MESICNI,
        )
    if klic == PREHLED_ANALYZY:
        return MistniVolbyExportu(
            zobrazeni=ZOBRAZENI_SLOUPCE,
            ukazatel=UKAZATEL_ANALYZ_CELKEM,
            cleneni=CLENENI_ORGANIZACE,
        )
    if klic == PREHLED_VYSETROVANI:
        return MistniVolbyExportu(zobrazeni=ZOBRAZENI_STAV_VYSETROVANI)
    if klic == PREHLED_NEMOCI:
        return MistniVolbyExportu(zobrazeni=ZOBRAZENI_PREHLED, ukazatel=UKAZATEL_UZNANE)
    if klic == PREHLED_STRUKTURA:
        return MistniVolbyExportu(zobrazeni=ZOBRAZENI_POHLAVI)
    if klic == PREHLED_KVALITA:
        return MistniVolbyExportu(oblast=OBLASTI[0][0], zobrazeni=OBLASTI[0][0])
    return MistniVolbyExportu(zobrazeni="prehled")


def vychozi_vyber(*, rozsah_zobrazeni: str = ROZSAH_AKTUALNI) -> tuple[VyberPrehleduExportu, ...]:
    return tuple(
        VyberPrehleduExportu(klic, rozsah_zobrazeni, vychozi_volby(klic))
        for klic, _nazev in EXPORTNI_PREHLEDY
    )


@se_snimkem_evidence
def sestavit_snimek_exportu(
    *,
    zacatek: date,
    konec: date,
    rozhodny_den: date,
    rezim: str,
    profil: StatistickyProfil,
    den_struktury: date,
    vyber: tuple[VyberPrehleduExportu, ...] | list[VyberPrehleduExportu],
    den_kvality_zamestnancu: date | None = None,
) -> SnimekExportuStatistik:
    if type(zacatek) is not date or type(konec) is not date or type(rozhodny_den) is not date:
        raise TypeError("Filtry exportu musí být data.")
    if type(den_struktury) is not date:
        raise TypeError("Den vyhodnocení struktury zaměstnanců musí být datum.")
    den_zamestnancu = den_kvality_zamestnancu or den_struktury
    if type(den_zamestnancu) is not date:
        raise TypeError("Den vyhodnocení zaměstnanců musí být datum.")
    if zacatek > konec:
        raise ValueError("Začátek sledovaného období nesmí být po jeho konci.")
    if rezim not in _REZIMY:
        raise ValueError("Neznámý zdroj evidence.")
    if type(profil) is not StatistickyProfil:
        raise TypeError("Metodický profil musí být StatistickyProfil.")
    vybrane = tuple(vyber)
    if not vybrane:
        raise ValueError("Export potřebuje alespoň jeden přehled.")
    filtry = FiltryExportu(
        zacatek=zacatek,
        konec=konec,
        rozhodny_den=rozhodny_den,
        rezim=rezim,
        metodika=MetodikaExportu(profil.identifikator, profil.nazev, profil.otisk()),
        den_struktury=den_struktury,
        den_kvality_zamestnancu=den_zamestnancu,
    )
    obdobi = SledovaneObdobi(zacatek, konec)
    cache: dict[str, object] = {}
    prehledy: list[PrehledExportu] = []
    videne: set[tuple[str, str, str | None, str | None, str | None, str | None]] = set()
    for polozka in vybrane:
        if polozka.klic not in _NAZVY_PREHLEDU:
            raise ValueError("Neznámý statistický přehled.")
        if polozka.rozsah_zobrazeni not in ROZSAHY_ZOBRAZENI:
            raise ValueError("Rozsah zobrazení musí být aktuální, nebo všechna dostupná.")
        for volby in _rozsah_voleb(polozka):
            klic_pohledu = (
                polozka.klic,
                volby.zobrazeni or "",
                volby.ukazatel,
                volby.cleneni,
                volby.druhe_cleneni,
                volby.oblast,
            )
            if klic_pohledu in videne:
                continue
            videne.add(klic_pohledu)
            prehledy.append(
                _sestavit_prehled(
                    polozka.klic,
                    volby,
                    obdobi=obdobi,
                    filtry=filtry,
                    profil=profil,
                    cache=cache,
                )
            )
    return SnimekExportuStatistik(filtry, vybrane, tuple(prehledy))


def _rozsah_voleb(vyber: VyberPrehleduExportu) -> tuple[MistniVolbyExportu, ...]:
    zaklad = _doplnit_volby(vyber.klic, vyber.volby)
    if vyber.rozsah_zobrazeni == ROZSAH_AKTUALNI:
        return (zaklad,)
    if vyber.klic == PREHLED_SOUHRN:
        return (zaklad,)
    if vyber.klic == PREHLED_CASOVE:
        return tuple(
            MistniVolbyExportu(
                zobrazeni=zobrazeni,
                ukazatel=zaklad.ukazatel,
                cleneni=zaklad.cleneni,
            )
            for zobrazeni in povolena_zobrazeni_casova(zaklad.cleneni or CLENENI_MESICNI)
        )
    if vyber.klic == PREHLED_ANALYZY:
        return tuple(
            MistniVolbyExportu(
                zobrazeni=zobrazeni,
                ukazatel=zaklad.ukazatel,
                cleneni=zaklad.cleneni,
                druhe_cleneni=zaklad.druhe_cleneni if zobrazeni == ZOBRAZENI_KOMBINACE else None,
            )
            for zobrazeni in povolena_zobrazeni_analyz(
                zaklad.cleneni or CLENENI_ORGANIZACE,
                zaklad.druhe_cleneni,
            )
        )
    if vyber.klic == PREHLED_VYSETROVANI:
        return tuple(MistniVolbyExportu(zobrazeni=klic) for klic, _nazev in ZOBRAZENI_VYSETROVANI)
    if vyber.klic == PREHLED_NEMOCI:
        return tuple(
            MistniVolbyExportu(zobrazeni=klic, ukazatel=zaklad.ukazatel)
            for klic, _nazev in ZOBRAZENI_NEMOCI
        )
    if vyber.klic == PREHLED_STRUKTURA:
        return tuple(MistniVolbyExportu(zobrazeni=klic) for klic, _nazev in ZOBRAZENI_STRUKTURA)
    return tuple(
        MistniVolbyExportu(oblast=klic, zobrazeni=klic) for klic, _nazev in OBLASTI
    )


def _doplnit_volby(klic: str, volby: MistniVolbyExportu) -> MistniVolbyExportu:
    vychozi = vychozi_volby(klic)
    zobrazeni = volby.zobrazeni or vychozi.zobrazeni
    if klic == PREHLED_ANALYZY and not volby.zobrazeni:
        zobrazeni = vychozi_zobrazeni_analyz(volby.cleneni or vychozi.cleneni or CLENENI_ORGANIZACE)
    return MistniVolbyExportu(
        zobrazeni=zobrazeni,
        ukazatel=volby.ukazatel or vychozi.ukazatel,
        cleneni=volby.cleneni or vychozi.cleneni,
        druhe_cleneni=volby.druhe_cleneni or vychozi.druhe_cleneni,
        oblast=volby.oblast or vychozi.oblast,
    )


def _sestavit_prehled(
    klic: str,
    volby: MistniVolbyExportu,
    *,
    obdobi: SledovaneObdobi,
    filtry: FiltryExportu,
    profil: StatistickyProfil,
    cache: dict[str, object],
) -> PrehledExportu:
    if klic == PREHLED_SOUHRN:
        return _souhrn(obdobi, filtry, profil, cache)
    if klic == PREHLED_CASOVE:
        return _casove(obdobi, filtry, profil, volby)
    if klic == PREHLED_ANALYZY:
        return _analyzy(obdobi, filtry, profil, volby)
    if klic == PREHLED_VYSETROVANI:
        return _vysetrovani(obdobi, filtry, profil, volby)
    if klic == PREHLED_NEMOCI:
        return _nemoci(obdobi, filtry, profil, volby)
    if klic == PREHLED_STRUKTURA:
        return _struktura(filtry, volby, cache)
    return _kvalita(obdobi, filtry, volby, cache)


def _souhrn(
    obdobi: SledovaneObdobi,
    filtry: FiltryExportu,
    profil: StatistickyProfil,
    cache: dict[str, object],
) -> PrehledExportu:
    prehled = cache.get("souhrn")
    if prehled is None:
        prehled = sestavit_souhrnny_prehled(
            obdobi,
            rozhodny_den=filtry.rozhodny_den,
            rezim=filtry.rezim,
            profil=profil,
        )
        cache["souhrn"] = prehled
    vyhodnoceni = prehled.vyhodnoceni
    absolutni = vyhodnoceni.podle_profilu.zakladni.absolutni
    zakladni = vyhodnoceni.podle_profilu.zakladni
    mesicni, rocni = _vstupy_rezimu(
        filtry.rezim,
        nacti_mesicni_vstupy(),
        nacti_historicke_vstupy(),
    )
    karty_poctu = (
        ("celkem", "Pracovní úrazy celkem", absolutni.celkem, prehled.karty[0]),
        ("bez_dpn", "Bez DPN", absolutni.bez_dpn, prehled.karty[1]),
        ("s_dpn", "S DPN", absolutni.s_dpn, prehled.karty[2]),
        (
            "nad_tri",
            "S DPN delší než 3 dny",
            absolutni.dpn_delsi_nez_3_kalendarni_dny,
            prehled.karty[3],
        ),
        ("zavazne", "Závažné", absolutni.zavazne, prehled.karty[4]),
        ("smrtelne", "Smrtelné", absolutni.smrtelne, prehled.karty[5]),
    )
    karty = [
        ukazatel(
            klic,
            nazev,
            hodnota,
            JEDNOTKA_POCET,
            karta.stav,
            karta.duvod,
            dolni_hranice=karta.stav == STAV_NEUPLNY_ZOBRAZENI,
        )
        for klic, nazev, hodnota, karta in karty_poctu
    ]
    cetnosti = (
        (
            "cetnost_vsech",
            prehled.dalsi[0],
            zakladni.cetnost_vsech,
            absolutni.celkem,
            True,
        ),
        (
            "cetnost_s_dpn",
            prehled.dalsi[1],
            zakladni.cetnost_s_dpn,
            absolutni.s_dpn,
            zakladni.cetnost_s_dpn.uplny,
        ),
        (
            "cetnost_nad_tri",
            prehled.dalsi[2],
            zakladni.cetnost_dpn_delsi_nez_3,
            absolutni.dpn_delsi_nez_3_kalendarni_dny,
            zakladni.cetnost_dpn_delsi_nez_3.uplny,
        ),
    )
    for klic, karta, jadro, pocet, citatel_uplny in cetnosti:
        karty.append(
            ukazatel(
                klic,
                karta.nazev,
                _hodnota_cetnosti(
                    karta,
                    jadro,
                    pocet,
                    obdobi,
                    filtry,
                    mesicni,
                    rocni,
                    vyhodnoceni.podle_profilu.otisk.koeficient_cetnosti,
                    citatel_uplny,
                ),
                JEDNOTKA_CETNOST,
                karta.stav,
                karta.duvod,
                dolni_hranice=karta.hodnota.startswith("nejméně "),
            )
        )
    karty.append(
        ukazatel(
            "ltifr",
            prehled.dalsi[3].nazev,
            _hodnota_ltif(prehled.dalsi[3], vyhodnoceni, obdobi, filtry, profil, mesicni, rocni, "ltifr"),
            JEDNOTKA_LTIF,
            prehled.dalsi[3].stav,
            prehled.dalsi[3].duvod,
            dolni_hranice=prehled.dalsi[3].hodnota.startswith("nejméně "),
        )
    )
    karty.append(
        ukazatel(
            "ltisr",
            prehled.dalsi[4].nazev,
            _hodnota_ltif(prehled.dalsi[4], vyhodnoceni, obdobi, filtry, profil, mesicni, rocni, "ltisr"),
            JEDNOTKA_LTIF,
            prehled.dalsi[4].stav,
            prehled.dalsi[4].duvod,
            dolni_hranice=prehled.dalsi[4].hodnota.startswith("nejméně "),
        )
    )
    dny = vyhodnoceni.podle_profilu.metodicke_dny
    karty.append(
        ukazatel(
            "dny_dpn",
            prehled.dalsi[5].nazev,
            None if prehled.dalsi[5].stav == STAV_NEDOSTUPNY_ZOBRAZENI else dny.hodnota,
            JEDNOTKA_DNY,
            prehled.dalsi[5].stav,
            _duvod_s_napovedou(prehled.dalsi[5]),
            dolni_hranice=prehled.dalsi[5].hodnota.startswith("nejméně "),
        )
    )
    prumer = zakladni.prumerna_delka_ukoncene_dpn
    karty.append(
        ukazatel(
            "prumer_dpn",
            prehled.dalsi[6].nazev,
            None
            if prehled.dalsi[6].stav == STAV_NEDOSTUPNY_ZOBRAZENI
            else _decimal(prumer.hodnota),
            JEDNOTKA_DNY,
            prehled.dalsi[6].stav,
            _duvod_s_napovedou(prehled.dalsi[6]),
        )
    )
    karty.append(
        ukazatel(
            "odstup",
            prehled.dalsi[7].nazev,
            None
            if prehled.dalsi[7].stav == STAV_NEDOSTUPNY_ZOBRAZENI
            else prehled.odstup.od_posledniho_urazu.hodnota,
            JEDNOTKA_DNY,
            prehled.dalsi[7].stav,
            _duvod_s_napovedou(prehled.dalsi[7]),
            horni_hranice=prehled.dalsi[7].hodnota.startswith("nejvýše "),
        )
    )
    karty.append(
        ukazatel(
            "odstup_dpn",
            prehled.dalsi[8].nazev,
            None
            if prehled.dalsi[8].stav == STAV_NEDOSTUPNY_ZOBRAZENI
            else prehled.odstup.od_posledniho_urazu_s_dpn.hodnota,
            JEDNOTKA_DNY,
            prehled.dalsi[8].stav,
            _duvod_s_napovedou(prehled.dalsi[8]),
            horni_hranice=prehled.dalsi[8].hodnota.startswith("nejvýše "),
        )
    )
    tabulka = TabulkaExportu(
        "Ukazatele souhrnného přehledu",
        (
            SloupecExportu("ukazatel", "Ukazatel"),
            SloupecExportu("hodnota", "Hodnota"),
            SloupecExportu("jednotka", "Jednotka"),
            SloupecExportu("stav", "Stav"),
            SloupecExportu("duvod", "Důvod"),
        ),
        tuple(
            (
                textova_bunka(karta.nazev),
                bunka_hodnoty_ukazatele(karta.hodnota),
                textova_bunka(karta.hodnota.jednotka),
                textova_bunka(karta.hodnota.stav),
                textova_bunka(karta.hodnota.duvod or ""),
            )
            for karta in karty
        ),
    )
    grafy = (
        _graf_bodu("vyvoj_urazu", "Vývoj počtu pracovních úrazů", TYP_GRAFU_CARA, JEDNOTKA_POCET, prehled.vyvoj_urazu),
        _graf_bodu(
            "kumulativni_cetnost",
            NAZEV_GRAFU_KUMULATIVNI_CETNOSTI,
            TYP_GRAFU_CARA,
            JEDNOTKA_CETNOST,
            prehled.kumulativni_cetnost,
            cil=prehled.cil_cetnosti,
        ),
        _graf_bodu("vyvoj_dnu", "Vývoj dnů DPN", TYP_GRAFU_CARA, JEDNOTKA_DNY, prehled.vyvoj_dnu_dpn),
        GrafExportu(
            "organizace",
            "Pracovní úrazy podle organizačního zařazení",
            TYP_GRAFU_SLOUPCE,
            JEDNOTKA_POCET,
            (
                RadaGrafuExportu(
                    "Pracovní úrazy",
                    tuple(
                        BodGrafuExportu(nazev, pocet, STAV_UPLNY_ZOBRAZENI if prehled.organizace_uplna else STAV_NEUPLNY_ZOBRAZENI)
                        for nazev, pocet in prehled.organizace
                    ),
                ),
            ),
        ),
    )
    duvody = tuple(
        dict.fromkeys(
            (
                *vyhodnoceni.informace.duvody,
                *prehled.duvody_vstupu,
                *(karta.hodnota.duvod for karta in karty if karta.hodnota.duvod),
            )
        )
    )
    stav = STAV_UPLNY_ZOBRAZENI
    if not vyhodnoceni.informace.uplne or prehled.duvody_vstupu:
        stav = STAV_NEUPLNY_ZOBRAZENI
    elif obdobi.zacatek <= filtry.rozhodny_den <= obdobi.konec:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    return PrehledExportu(
        PREHLED_SOUHRN,
        _NAZVY_PREHLEDU[PREHLED_SOUHRN],
        "prehled",
        "Souhrnný přehled",
        MistniVolbyExportu(zobrazeni="prehled"),
        True,
        None,
        tuple(karty),
        (tabulka, _tabulka_potvrzeni_uplnosti()),
        grafy,
        "Souhrnný přehled používá společné filtry, rozhodné datum a metodický profil.",
        stav,
        duvody,
        (
            _NAZVY_REZIMU[filtry.rezim],
            prehled.dalsi[5].napoveda or "",
            prehled.dalsi[6].napoveda or "",
            prehled.dalsi[7].napoveda or "",
            prehled.dalsi[8].napoveda or "",
        ),
    )


def _casove(
    obdobi: SledovaneObdobi,
    filtry: FiltryExportu,
    profil: StatistickyProfil,
    volby: MistniVolbyExportu,
) -> PrehledExportu:
    analyza = sestavit_casovou_analyzu(
        obdobi,
        rozhodny_den=filtry.rozhodny_den,
        rezim=filtry.rezim,
        profil=profil,
        cleneni=volby.cleneni or CLENENI_MESICNI,
        ukazatel=volby.ukazatel or UKAZATEL_CASOVE_CELKEM,
        zobrazeni=volby.zobrazeni or ZOBRAZENI_VYVOJ,
    )
    jednotka = JEDNOTKA_POCET if analyza.cele else _jednotka_ukazatele(analyza.ukazatel)
    sloupce = [SloupecExportu("rada", "Řada")] if analyza.zobrazeni == ZOBRAZENI_MEZIROCNI else []
    sloupce.extend(
        (
            SloupecExportu("obdobi", "Období"),
            SloupecExportu("vypocet", "Období výpočtu"),
            SloupecExportu("hodnota", "Hodnota", jednotka),
            SloupecExportu("stav", "Stav"),
            SloupecExportu("cil", "Cíl", jednotka),
            SloupecExportu("poznamka", "Poznámka"),
        )
    )
    radky = []
    rady = []
    for rada in analyza.rady:
        body = []
        for bod in rada.body:
            body.append(
                BodGrafuExportu(
                    bod.popisek,
                    bod.hodnota,
                    bod.stav,
                    bod.poznamka or "",
                    bod.cil,
                    bod.dolni_hranice,
                )
            )
            bunky = []
            if analyza.zobrazeni == ZOBRAZENI_MEZIROCNI:
                bunky.append(textova_bunka(rada.nazev))
            bunky.extend(
                (
                    textova_bunka(bod.popisek),
                    textova_bunka(
                        f"{bod.obdobi_vypoctu.zacatek.isoformat()}–{bod.obdobi_vypoctu.konec.isoformat()}"
                    ),
                    (
                        textova_bunka(
                            f"nejméně {bod.hodnota}",
                            stav=bod.stav,
                            duvod=bod.poznamka,
                        )
                        if bod.dolni_hranice and bod.hodnota is not None
                        else ciselna_bunka(bod.hodnota, stav=bod.stav, duvod=bod.poznamka)
                    ),
                    textova_bunka(bod.stav),
                    ciselna_bunka(bod.cil),
                    textova_bunka(bod.poznamka or ""),
                )
            )
            radky.append(tuple(bunky))
        rady.append(RadaGrafuExportu(rada.nazev, tuple(body)))
    stav = _stav_bodu(tuple(bod for rada in analyza.rady for bod in rada.body))
    duvody = tuple(
        dict.fromkeys(
            bod.poznamka
            for rada in analyza.rady
            for bod in rada.body
            if bod.poznamka
        )
    )
    return PrehledExportu(
        PREHLED_CASOVE,
        _NAZVY_PREHLEDU[PREHLED_CASOVE],
        analyza.zobrazeni,
        dict(ZOBRAZENI_CASOVE)[analyza.zobrazeni],
        MistniVolbyExportu(
            zobrazeni=analyza.zobrazeni,
            ukazatel=analyza.ukazatel,
            cleneni=analyza.cleneni,
        ),
        True,
        None,
        (),
        (TabulkaExportu(analyza.nazev_ukazatele, tuple(sloupce), tuple(radky)),),
        (
            GrafExportu(
                "casova_analyza",
                analyza.nazev_ukazatele,
                TYP_GRAFU_RADY if len(rady) > 1 else TYP_GRAFU_CARA,
                jednotka,
                tuple(rady),
                analyza.cil_cary,
            ),
        ),
        analyza.informace,
        stav,
        duvody,
        tuple(
            cast
            for cast in (
                dict(CLENENI_CASOVE).get(analyza.cleneni),
                analyza.upozorneni,
            )
            if cast
        ),
    )


def _analyzy(
    obdobi: SledovaneObdobi,
    filtry: FiltryExportu,
    profil: StatistickyProfil,
    volby: MistniVolbyExportu,
) -> PrehledExportu:
    analyza = sestavit_analyzu_urazovosti(
        obdobi,
        rozhodny_den=filtry.rozhodny_den,
        rezim=filtry.rezim,
        profil=profil,
        cleneni=volby.cleneni or CLENENI_ORGANIZACE,
        ukazatel=volby.ukazatel or UKAZATEL_ANALYZ_CELKEM,
        zobrazeni=volby.zobrazeni
        or vychozi_zobrazeni_analyz(volby.cleneni or CLENENI_ORGANIZACE),
        druhe_cleneni=volby.druhe_cleneni,
    )
    kombinace = analyza.zobrazeni == ZOBRAZENI_KOMBINACE
    sloupce = (
        (
            SloupecExportu("cleneni", "Členění"),
            SloupecExportu("druhe", "Druhé členění"),
            SloupecExportu("pocet", "Počet", JEDNOTKA_POCET),
            SloupecExportu("podil", "Podíl", JEDNOTKA_PROCENTA),
            SloupecExportu("uplnost", "Úplnost"),
            SloupecExportu("poznamka", "Poznámka"),
        )
        if kombinace
        else (
            SloupecExportu("kategorie", "Kategorie"),
            SloupecExportu("pocet", "Počet", JEDNOTKA_POCET),
            SloupecExportu("podil", "Podíl", JEDNOTKA_PROCENTA),
            SloupecExportu("uplnost", "Úplnost"),
            SloupecExportu("poznamka", "Poznámka"),
            *(
                (SloupecExportu("kod", "Kód"),)
                if analyza.zobrazeni == ZOBRAZENI_PARETO
                else ()
            ),
        )
    )
    radky = []
    for radek in analyza.radky:
        if kombinace:
            kategorie, druha, pocet, _podil, uplnost, poznamka = radek
            radky.append(
                (
                    textova_bunka(kategorie),
                    textova_bunka(druha),
                    ciselna_bunka(int(pocet)),
                    ciselna_bunka(_podil_procent(int(pocet), analyza.pocet_urazu)),
                    textova_bunka(uplnost),
                    textova_bunka(poznamka),
                )
            )
        else:
            kategorie, pocet, _podil, uplnost, poznamka, *kod = radek
            bunka = [
                textova_bunka(kategorie),
                ciselna_bunka(int(pocet)),
                ciselna_bunka(_podil_procent(int(pocet), analyza.pocet_urazu)),
                textova_bunka(uplnost),
                textova_bunka(poznamka),
            ]
            if analyza.zobrazeni == ZOBRAZENI_PARETO:
                bunka.append(textova_bunka(kod[0] if kod else ""))
            radky.append(tuple(bunka))
    if analyza.zobrazeni == ZOBRAZENI_KOMBINACE:
        graf = GrafExportu(
            "kombinace",
            analyza.nazev_grafu,
            TYP_GRAFU_KOMBINACE,
            JEDNOTKA_POCET,
            tuple(
                RadaGrafuExportu(
                    nazev,
                    tuple(BodGrafuExportu(druha, pocet, analyza.stav) for druha, pocet in rady),
                )
                for nazev, rady in analyza.kombinace
            ),
        )
    elif analyza.zobrazeni == ZOBRAZENI_PARETO:
        graf = GrafExportu(
            "pareto",
            analyza.nazev_grafu,
            TYP_GRAFU_PARETO,
            JEDNOTKA_POCET,
            (
                RadaGrafuExportu(
                    analyza.nazev_ukazatele,
                    tuple(BodGrafuExportu(nazev, pocet, analyza.stav) for nazev, pocet in analyza.skupiny),
                ),
            ),
            kumulativni=analyza.kumulativni,
        )
    else:
        if analyza.zobrazeni == ZOBRAZENI_SLOUPCE_SVISLE:
            typ_grafu = TYP_GRAFU_SLOUPCE_SVISLE
        elif analyza.zobrazeni == ZOBRAZENI_KOLAC:
            typ_grafu = TYP_GRAFU_KOLAC
        else:
            typ_grafu = TYP_GRAFU_SLOUPCE
        graf = GrafExportu(
            "analyza",
            analyza.nazev_grafu,
            typ_grafu,
            JEDNOTKA_POCET,
            (
                RadaGrafuExportu(
                    analyza.nazev_ukazatele,
                    tuple(BodGrafuExportu(nazev, pocet, analyza.stav) for nazev, pocet in analyza.skupiny),
                ),
            ),
        )
    duvody = []
    if analyza.souhrny_mimo_cleneni:
        duvody.append(
            "Historické souhrny se do kategorií nerozdělují."
        )
    if any(radek[0].text == "Nezjištěno" or (kombinace and radek[1].text == "Nezjištěno") for radek in radky):
        duvody.append("Chybějící zařazení není nula.")
    return PrehledExportu(
        PREHLED_ANALYZY,
        _NAZVY_PREHLEDU[PREHLED_ANALYZY],
        analyza.zobrazeni,
        dict(ZOBRAZENI_ANALYZ)[analyza.zobrazeni],
        MistniVolbyExportu(
            zobrazeni=analyza.zobrazeni,
            ukazatel=analyza.ukazatel,
            cleneni=analyza.cleneni,
            druhe_cleneni=analyza.druhe_cleneni,
        ),
        True,
        None,
        (
            ukazatel(
                "pocet_urazu",
                "Jednotlivé úrazy v ukazateli",
                analyza.pocet_urazu,
                JEDNOTKA_POCET,
                analyza.stav,
                dolni_hranice=(
                    analyza.stav == STAV_NEUPLNY_ZOBRAZENI
                    and "Známé minimum je 0." in analyza.informace
                ),
            ),
            ukazatel("pocet_zarazeni", "Počet zařazení", analyza.pocet_zarazeni, JEDNOTKA_POCET, analyza.stav),
            ukazatel(
                "souhrny",
                "Úrazy historických souhrnů mimo členění",
                analyza.souhrny_mimo_cleneni,
                JEDNOTKA_POCET,
                STAV_NEUPLNY_ZOBRAZENI if analyza.souhrny_mimo_cleneni else STAV_UPLNY_ZOBRAZENI,
            ),
        ),
        (TabulkaExportu(analyza.nazev_grafu, sloupce, tuple(radky)),),
        (graf,),
        analyza.informace,
        analyza.stav,
        tuple(duvody),
        (dict(CLENENI_ANALYZ)[analyza.cleneni], dict(UKAZATELE_ANALYZ)[analyza.ukazatel]),
    )


def _vysetrovani(
    obdobi: SledovaneObdobi,
    filtry: FiltryExportu,
    profil: StatistickyProfil,
    volby: MistniVolbyExportu,
) -> PrehledExportu:
    prehled = sestavit_prehled_vysetrovani_opatreni(
        obdobi,
        rozhodny_den=filtry.rozhodny_den,
        rezim=filtry.rezim,
        profil=profil,
        zobrazeni=volby.zobrazeni or ZOBRAZENI_STAV_VYSETROVANI,
    )
    znamy = prehled.urazy_s_vysetrovanim + prehled.urazy_bez_vysetrovani
    karty = (
        ukazatel("pocet_urazu", "Pracovní úrazy", prehled.pocet_urazu, JEDNOTKA_POCET, prehled.stav),
        ukazatel("s_vysetrovanim", "Úrazy s evidovaným vyšetřováním", prehled.urazy_s_vysetrovanim, JEDNOTKA_POCET, prehled.stav),
        ukazatel("bez_vysetrovani", "Úrazy bez evidovaného vyšetřování", prehled.urazy_bez_vysetrovani, JEDNOTKA_POCET, prehled.stav),
        ukazatel("s_dokoncenym", "Úrazy s dokončeným vyšetřováním", prehled.urazy_s_dokoncenym, JEDNOTKA_POCET, prehled.stav),
        ukazatel("nezjistene", "Úrazy s nezjištěným stavem vyšetřování", prehled.urazy_nezjistene, JEDNOTKA_POCET, prehled.stav),
        ukazatel(
            "podil_dokoncenych",
            "Podíl úrazů s dokončeným vyšetřováním",
            _podil_procent(prehled.urazy_s_dokoncenym, znamy),
            JEDNOTKA_PROCENTA,
            STAV_NEDOSTUPNY_ZOBRAZENI if znamy <= 0 else prehled.stav,
            None if znamy > 0 else "Podíl nelze spočítat, protože není známý stav vyšetřování.",
        ),
        ukazatel(
            "pocet_opatreni",
            "Nápravná opatření",
            prehled.pocet_opatreni,
            JEDNOTKA_POCET,
            STAV_NEDOSTUPNY_ZOBRAZENI if prehled.pocet_opatreni is None else prehled.stav,
            None if prehled.pocet_opatreni is not None else "Nápravná opatření historických úrazů bez vazby na Knihu úrazů nejsou dostupná.",
        ),
        ukazatel("splnena", "Splněná opatření", prehled.opatreni_splnena, JEDNOTKA_POCET, prehled.stav if prehled.opatreni_splnena is not None else STAV_NEDOSTUPNY_ZOBRAZENI),
        ukazatel("v_terminu", "Nesplněná opatření v termínu", prehled.opatreni_nesplnena_v_terminu, JEDNOTKA_POCET, prehled.stav if prehled.opatreni_nesplnena_v_terminu is not None else STAV_NEDOSTUPNY_ZOBRAZENI),
        ukazatel("po_terminu", "Nesplněná opatření po termínu", prehled.opatreni_nesplnena_po_terminu, JEDNOTKA_POCET, prehled.stav if prehled.opatreni_nesplnena_po_terminu is not None else STAV_NEDOSTUPNY_ZOBRAZENI),
        ukazatel("ceka", "Opatření čekající na kontrolu", prehled.opatreni_ceka_kontrola, JEDNOTKA_POCET, prehled.stav if prehled.opatreni_ceka_kontrola is not None else STAV_NEDOSTUPNY_ZOBRAZENI),
        ukazatel(
            "podil_splnenych",
            "Podíl splněných opatření",
            _decimal_z_podilu(prehled.podil_splnenych),
            JEDNOTKA_PROCENTA,
            STAV_NEDOSTUPNY_ZOBRAZENI if prehled.podil_splnenych == "Nedostupné" else prehled.stav,
        ),
        ukazatel(
            "podil_v_terminu",
            "Podíl opatření splněných v termínu",
            None if prehled.podil_v_terminu == "Nedostupné" else _decimal_z_podilu(prehled.podil_v_terminu),
            JEDNOTKA_PROCENTA,
            STAV_NEDOSTUPNY_ZOBRAZENI if prehled.podil_v_terminu == "Nedostupné" else prehled.stav,
        ),
    )
    radky = []
    for nazev, hodnota, poznamka in prehled.radky:
        radky.append(
            (
                textova_bunka(nazev),
                _bunka_z_textu(hodnota),
                textova_bunka(poznamka),
            )
        )
    if prehled.zobrazeni == ZOBRAZENI_VYSETROVANI_VYVOJ:
        graf = _graf_bodu("vyvoj_opatreni", prehled.nazev_grafu, TYP_GRAFU_CARA, JEDNOTKA_POCET, prehled.body)
    else:
        graf = GrafExportu(
            "stav",
            prehled.nazev_grafu,
            TYP_GRAFU_SLOUPCE,
            JEDNOTKA_POCET,
            (
                RadaGrafuExportu(
                    prehled.nazev_grafu,
                    tuple(BodGrafuExportu(nazev, pocet, prehled.stav) for nazev, pocet in prehled.skupiny),
                ),
            ),
        )
    duvody = []
    if prehled.urazy_nezjistene:
        duvody.append("Úrazy bez údajů o vyšetřování jsou vedeny jako Nezjištěno.")
    if prehled.pocet_opatreni is None:
        duvody.append("Nápravná opatření historických úrazů bez vazby na Knihu úrazů nejsou dostupná.")
    return PrehledExportu(
        PREHLED_VYSETROVANI,
        _NAZVY_PREHLEDU[PREHLED_VYSETROVANI],
        prehled.zobrazeni,
        dict(ZOBRAZENI_VYSETROVANI)[prehled.zobrazeni],
        MistniVolbyExportu(zobrazeni=prehled.zobrazeni),
        True,
        None,
        karty,
        (
            TabulkaExportu(
                prehled.nazev_grafu,
                (
                    SloupecExportu("ukazatel", "Ukazatel"),
                    SloupecExportu("hodnota", "Hodnota"),
                    SloupecExportu("poznamka", "Poznámka"),
                ),
                tuple(radky),
            ),
        ),
        (graf,),
        prehled.informace,
        prehled.stav,
        tuple(duvody),
    )


def _nemoci(
    obdobi: SledovaneObdobi,
    filtry: FiltryExportu,
    profil: StatistickyProfil,
    volby: MistniVolbyExportu,
) -> PrehledExportu:
    prehled = sestavit_prehled_nemoci(
        obdobi,
        rozhodny_den=filtry.rozhodny_den,
        profil=profil,
        zobrazeni=volby.zobrazeni or ZOBRAZENI_PREHLED,
        ukazatel=volby.ukazatel or UKAZATEL_UZNANE,
    )
    karty = tuple(
        ukazatel(
            f"karta_{index}",
            karta.nazev,
            int(karta.hodnota),
            JEDNOTKA_DNY if "dny" in karta.nazev.lower() or "DPN" in karta.nazev else JEDNOTKA_POCET,
            karta.stav,
            karta.duvod,
        )
        for index, karta in enumerate(prehled.karty)
    )
    radky = []
    for radek in prehled.radky:
        bunky = [textova_bunka(radek[0])]
        if prehled.zobrazeni == ZOBRAZENI_NEMOCI_MEZIROCNI:
            bunky.append(textova_bunka(radek[1]))
            hodnota, stav, poznamka = radek[2], radek[3], radek[4]
        elif prehled.zobrazeni == ZOBRAZENI_PREHLED:
            hodnota, stav, poznamka = radek[1], radek[2], radek[3]
        else:
            hodnota, stav, poznamka = radek[1], radek[2], radek[3]
        bunky.extend(
            (
                ciselna_bunka(int(hodnota), stav=stav, duvod=poznamka or None),
                textova_bunka(stav),
                textova_bunka(poznamka),
            )
        )
        radky.append(tuple(bunky))
    ukazatel_nemoci = volby.ukazatel or UKAZATEL_UZNANE
    jednotka_casu = (
        JEDNOTKA_DNY
        if ukazatel_nemoci in {UKAZATEL_DNY, UKAZATEL_DNY_PRIPADU}
        else JEDNOTKA_POCET
    )
    sloupce = [SloupecExportu("popisek", prehled.sloupce[0])]
    if prehled.zobrazeni == ZOBRAZENI_NEMOCI_MEZIROCNI:
        sloupce.append(SloupecExportu("mesic", "Měsíc"))
    sloupce.extend(
        (
            SloupecExportu(
                "hodnota",
                "Hodnota",
                JEDNOTKA_POCET if prehled.zobrazeni == ZOBRAZENI_PREHLED else jednotka_casu,
            ),
            SloupecExportu("stav", "Stav"),
            SloupecExportu("poznamka", "Poznámka"),
        )
    )
    if prehled.zobrazeni == ZOBRAZENI_NEMOCI_MEZIROCNI:
        grafy = (
            GrafExportu(
                "mezirocni",
                prehled.nazev_grafu,
                TYP_GRAFU_RADY,
                jednotka_casu,
                tuple(
                    RadaGrafuExportu(
                        nazev,
                        tuple(
                            BodGrafuExportu(
                                bod.popisek,
                                bod.hodnota,
                                bod.stav,
                                bod.doplnek,
                                dolni_hranice=bod.dolni_hranice,
                            )
                            for bod in body
                        ),
                    )
                    for nazev, body in prehled.rady
                ),
            ),
        )
    elif prehled.zobrazeni == ZOBRAZENI_NEMOCI_VYVOJ:
        grafy = (
            _graf_bodu("vyvoj", prehled.nazev_grafu, TYP_GRAFU_CARA, jednotka_casu, prehled.body),
        )
    else:
        karty_poctu = tuple(karta for karta in karty if karta.hodnota.jednotka == JEDNOTKA_POCET)
        karty_dnu = tuple(karta for karta in karty if karta.hodnota.jednotka == JEDNOTKA_DNY)
        grafy = (
            GrafExportu(
                "prehled_pocty",
                "Počet případů a následků",
                TYP_GRAFU_SLOUPCE,
                JEDNOTKA_POCET,
                (
                    RadaGrafuExportu(
                        "Počet",
                        tuple(
                            BodGrafuExportu(
                                karta.nazev,
                                karta.hodnota.hodnota,
                                karta.hodnota.stav,
                                karta.hodnota.duvod or "",
                            )
                            for karta in karty_poctu
                        ),
                    ),
                ),
            ),
            GrafExportu(
                "prehled_dny",
                "Kalendářní dny DPN",
                TYP_GRAFU_SLOUPCE,
                JEDNOTKA_DNY,
                (
                    RadaGrafuExportu(
                        "Dny",
                        tuple(
                            BodGrafuExportu(
                                karta.nazev,
                                karta.hodnota.hodnota,
                                karta.hodnota.stav,
                                karta.hodnota.duvod or "",
                            )
                            for karta in karty_dnu
                        ),
                    ),
                ),
            ),
        )
    duvody = tuple(
        dict.fromkeys(
            karta.duvod for karta in prehled.karty if karta.duvod
        )
    )
    return PrehledExportu(
        PREHLED_NEMOCI,
        _NAZVY_PREHLEDU[PREHLED_NEMOCI],
        prehled.zobrazeni,
        dict(ZOBRAZENI_NEMOCI)[prehled.zobrazeni],
        MistniVolbyExportu(zobrazeni=prehled.zobrazeni, ukazatel=volby.ukazatel or UKAZATEL_UZNANE),
        True,
        None,
        karty,
        (TabulkaExportu(prehled.nazev_grafu, tuple(sloupce), tuple(radky)),),
        grafy,
        prehled.informace,
        prehled.stav,
        duvody,
        ("Zdroj evidence úrazů ani metodický profil ukazatele nemocí nemění.",),
    )


def _struktura(
    filtry: FiltryExportu,
    volby: MistniVolbyExportu,
    cache: dict[str, object],
) -> PrehledExportu:
    prehled = cache.get("struktura")
    if prehled is None:
        prehled = sestavit_strukturu_zamestnancu(filtry.den_struktury)
        cache["struktura"] = prehled
    zobrazeni = volby.zobrazeni or ZOBRAZENI_POHLAVI
    zjisteno = prehled.muzi + prehled.zeny
    stav_pohlavi = (
        STAV_NEDOSTUPNY_ZOBRAZENI
        if prehled.celkem <= 0
        else STAV_UPLNY_ZOBRAZENI
        if zjisteno == prehled.celkem
        else STAV_NEUPLNY_ZOBRAZENI
    )
    karty = (
        ukazatel(
            "celkem",
            "Aktivní zaměstnanci",
            prehled.celkem,
            JEDNOTKA_POCET,
            STAV_UPLNY_ZOBRAZENI,
            "Pouze aktivní záznamy centrální evidence.",
        ),
        ukazatel("muzi", "Muži", prehled.muzi, JEDNOTKA_POCET, stav_pohlavi, _uplnost_text(zjisteno, prehled.celkem)),
        ukazatel("zeny", "Ženy", prehled.zeny, JEDNOTKA_POCET, stav_pohlavi, _uplnost_text(zjisteno, prehled.celkem)),
        ukazatel(
            "prumerny_vek",
            "Průměrný věk",
            prehled.prumerny_vek.hodnota,
            JEDNOTKA_ROKY,
            STAV_NEDOSTUPNY_ZOBRAZENI
            if prehled.prumerny_vek.hodnota is None
            else STAV_UPLNY_ZOBRAZENI
            if prehled.prumerny_vek.zapocteno == prehled.prumerny_vek.celkem
            else STAV_NEUPLNY_ZOBRAZENI,
            _uplnost_text(prehled.prumerny_vek.zapocteno, prehled.prumerny_vek.celkem),
        ),
        ukazatel(
            "prumerna_delka",
            "Průměrná délka zaměstnání",
            prehled.prumerna_delka.hodnota,
            JEDNOTKA_MESICE,
            STAV_NEDOSTUPNY_ZOBRAZENI
            if prehled.prumerna_delka.hodnota is None
            else STAV_UPLNY_ZOBRAZENI
            if prehled.prumerna_delka.zapocteno == prehled.prumerna_delka.celkem
            else STAV_NEUPLNY_ZOBRAZENI,
            _uplnost_text(prehled.prumerna_delka.zapocteno, prehled.prumerna_delka.celkem),
        ),
    )
    if zobrazeni in {ZOBRAZENI_VEK_POHLAVI, ZOBRAZENI_VEK_PROFESE}:
        skupiny = prehled.vek_podle_pohlavi if zobrazeni == ZOBRAZENI_VEK_POHLAVI else prehled.vek_podle_profese
        tabulka = TabulkaExportu(
            dict(ZOBRAZENI_STRUKTURA)[zobrazeni],
            (
                SloupecExportu("skupina", "Skupina"),
                SloupecExportu("prumer", "Průměrný věk", JEDNOTKA_ROKY),
                SloupecExportu("zapocteno", "Zahrnuto", JEDNOTKA_POCET),
                SloupecExportu("celkem", "Celkem", JEDNOTKA_POCET),
                SloupecExportu("uplnost", "Úplnost", JEDNOTKA_PODIL),
            ),
            tuple(
                (
                    textova_bunka(item.nazev),
                    ciselna_bunka(item.prumer, stav=STAV_NEDOSTUPNY_ZOBRAZENI if item.prumer is None else STAV_UPLNY_ZOBRAZENI),
                    ciselna_bunka(item.zapocteno),
                    ciselna_bunka(item.celkem),
                    ciselna_bunka(None if item.celkem <= 0 else item.zapocteno / item.celkem),
                )
                for item in skupiny
            ),
        )
        graf = GrafExportu(
            zobrazeni,
            dict(ZOBRAZENI_STRUKTURA)[zobrazeni],
            TYP_GRAFU_SLOUPCE,
            JEDNOTKA_ROKY,
            (
                RadaGrafuExportu(
                    "Průměrný věk",
                    tuple(
                        BodGrafuExportu(
                            item.nazev,
                            item.prumer,
                            STAV_NEDOSTUPNY_ZOBRAZENI if item.prumer is None else STAV_UPLNY_ZOBRAZENI,
                        )
                        for item in skupiny
                    ),
                ),
            ),
        )
    else:
        skupiny = {
            ZOBRAZENI_POHLAVI: prehled.pohlavi,
            ZOBRAZENI_VEK: prehled.vek,
            ZOBRAZENI_DELKA: prehled.delka,
            ZOBRAZENI_PROFESE: prehled.profese,
            ZOBRAZENI_ORGANIZACE: prehled.organizace,
        }[zobrazeni]
        celkem = sum(item.pocet for item in skupiny)
        tabulka = TabulkaExportu(
            dict(ZOBRAZENI_STRUKTURA)[zobrazeni],
            (
                SloupecExportu("skupina", "Skupina"),
                SloupecExportu("pocet", "Počet", JEDNOTKA_POCET),
                SloupecExportu("podil", "Podíl", JEDNOTKA_PROCENTA),
                SloupecExportu("poznamka", "Poznámka"),
            ),
            tuple(
                (
                    textova_bunka(item.nazev),
                    ciselna_bunka(item.pocet),
                    ciselna_bunka(_podil_procent(item.pocet, celkem)),
                    textova_bunka("Chybějící údaj." if item.nazev == NEZJISTENO_STRUKTURA else ""),
                )
                for item in skupiny
            ),
        )
        graf = GrafExportu(
            zobrazeni,
            dict(ZOBRAZENI_STRUKTURA)[zobrazeni],
            TYP_GRAFU_KOLAC if zobrazeni == ZOBRAZENI_POHLAVI else TYP_GRAFU_SLOUPCE,
            JEDNOTKA_POCET,
            (
                RadaGrafuExportu(
                    "Zaměstnanci",
                    tuple(BodGrafuExportu(item.nazev, item.pocet, STAV_UPLNY_ZOBRAZENI) for item in skupiny),
                ),
            ),
        )
    stav = STAV_UPLNY_ZOBRAZENI
    if prehled.celkem <= 0:
        stav = STAV_NEDOSTUPNY_ZOBRAZENI
    elif (
        zjisteno != prehled.celkem
        or prehled.prumerny_vek.zapocteno != prehled.prumerny_vek.celkem
        or prehled.prumerna_delka.zapocteno != prehled.prumerna_delka.celkem
    ):
        stav = STAV_NEUPLNY_ZOBRAZENI
    return PrehledExportu(
        PREHLED_STRUKTURA,
        _NAZVY_PREHLEDU[PREHLED_STRUKTURA],
        zobrazeni,
        dict(ZOBRAZENI_STRUKTURA)[zobrazeni],
        MistniVolbyExportu(zobrazeni=zobrazeni),
        False,
        prehled.rozhodny_den,
        karty,
        (tabulka,),
        (graf,),
        (
            f"Vyhodnoceno k {prehled.rozhodny_den.day:02d}.{prehled.rozhodny_den.month:02d}."
            f"{prehled.rozhodny_den.year}. Započítáni jsou pouze aktivní zaměstnanci "
            "z centrální evidence. Společné statistické filtry se nepoužívají."
        ),
        stav,
        tuple(karta.hodnota.duvod for karta in karty if karta.hodnota.duvod),
        ("Průměrná délka zaměstnání zůstává v dokončených měsících.",),
    )


def _kvalita(
    obdobi: SledovaneObdobi,
    filtry: FiltryExportu,
    volby: MistniVolbyExportu,
    cache: dict[str, object],
) -> PrehledExportu:
    prehled = cache.get("kvalita")
    if prehled is None:
        prehled = sestavit_prehled_kvality_dat(
            obdobi,
            rozhodny_den=filtry.rozhodny_den,
            rezim=filtry.rezim,
            dnes=filtry.den_kvality_zamestnancu,
        )
        cache["kvalita"] = prehled
    klic_oblasti = volby.oblast or volby.zobrazeni or OBLASTI[0][0]
    oblast = prehled.oblast(klic_oblasti)
    stav = (
        STAV_NEDOSTUPNY_ZOBRAZENI
        if oblast.celkem <= 0
        else STAV_UPLNY_ZOBRAZENI
        if oblast.neuplne == 0 and oblast.rozporne == 0
        else STAV_NEUPLNY_ZOBRAZENI
    )
    karty = (
        ukazatel("zaznamy", "Záznamy", oblast.celkem, JEDNOTKA_POCET, stav),
        ukazatel("uplne", "Úplné", oblast.uplne, JEDNOTKA_POCET, STAV_UPLNY_ZOBRAZENI),
        ukazatel(
            "neuplne",
            "Neúplné",
            oblast.neuplne,
            JEDNOTKA_POCET,
            STAV_NEUPLNY_ZOBRAZENI if oblast.neuplne else STAV_UPLNY_ZOBRAZENI,
        ),
        ukazatel(
            "rozporne",
            "Rozporné",
            oblast.rozporne,
            JEDNOTKA_POCET,
            STAV_NEUPLNY_ZOBRAZENI if oblast.rozporne else STAV_UPLNY_ZOBRAZENI,
        ),
        ukazatel(
            "podil",
            "Podíl úplných záznamů",
            oblast.uplnost,
            JEDNOTKA_PODIL,
            stav,
            None if oblast.celkem > 0 else "Podíl úplných záznamů nelze určit.",
        ),
    )
    tabulka = TabulkaExportu(
        oblast.nazev,
        (
            SloupecExportu("duvod", "Důvod"),
            SloupecExportu("kratky", "Zkrácený důvod"),
            SloupecExportu("pocet", "Počet", JEDNOTKA_POCET),
        ),
        tuple(
            (
                textova_bunka(duvod),
                textova_bunka(kratky_duvod(duvod)),
                ciselna_bunka(pocet),
            )
            for duvod, pocet in oblast.duvody
        ),
    )
    graf = GrafExportu(
        "duvody",
        oblast.nazev,
        TYP_GRAFU_SLOUPCE,
        JEDNOTKA_POCET,
        (
            RadaGrafuExportu(
                "Záznamy",
                tuple(
                    BodGrafuExportu(kratky_duvod(duvod), pocet, stav)
                    for duvod, pocet in oblast.duvody
                    if pocet > 0
                ),
            ),
        ),
    )
    zamestnanci = oblast.klic == OBLAST_ZAMESTNANCI
    informace = (
        f"{oblast.nazev}. Vyhodnoceno k {filtry.den_kvality_zamestnancu.strftime('%d.%m.%Y')}."
        if zamestnanci
        else (
            f"{oblast.nazev}. Období {filtry.zacatek.strftime('%d.%m.%Y')}–"
            f"{filtry.konec.strftime('%d.%m.%Y')}, rozhodné datum "
            f"{filtry.rozhodny_den.strftime('%d.%m.%Y')}."
        )
    )
    return PrehledExportu(
        PREHLED_KVALITA,
        _NAZVY_PREHLEDU[PREHLED_KVALITA],
        oblast.klic,
        oblast.nazev,
        MistniVolbyExportu(oblast=oblast.klic, zobrazeni=oblast.klic),
        not zamestnanci,
        filtry.den_kvality_zamestnancu if zamestnanci else None,
        karty,
        (tabulka,),
        (graf,),
        f"{informace} {oblast.poznamka} {POZNAMKA_DIAGNOSTIKA} Export je pouze souhrnný.",
        stav,
        tuple(duvod for duvod, _pocet in oblast.duvody),
        ("Export neuvádí konkrétní zaměstnance ani pracovní úrazy.",),
    )


def _graf_bodu(klic, nazev, typ, jednotka, body, cil=None) -> GrafExportu:
    return GrafExportu(
        klic,
        nazev,
        typ,
        jednotka,
        (
            RadaGrafuExportu(
                nazev,
                tuple(
                    BodGrafuExportu(
                        bod.popisek,
                        bod.hodnota,
                        bod.stav,
                        bod.doplnek,
                        dolni_hranice=bod.dolni_hranice,
                    )
                    for bod in body
                ),
            ),
        ),
        cil,
    )


def _hodnota_cetnosti(
    karta,
    jadro,
    pocet,
    obdobi,
    filtry,
    mesicni,
    rocni,
    koeficient,
    citatel_uplny,
):
    zobrazeny = _zobrazit_cetnost(
        karta.nazev,
        jadro,
        pocet,
        obdobi,
        filtry.rozhodny_den,
        mesicni,
        rocni,
        koeficient,
        citatel_uplny=citatel_uplny,
    )
    if zobrazeny.stav == STAV_NEDOSTUPNY_ZOBRAZENI or zobrazeny.hodnota == "Nedostupné":
        return None
    if zobrazeny.duvod and "Průběžný odhad" in zobrazeny.duvod:
        prumer, _pouzite, _aktualni, _historicke = _prumer_dostupnych_zamestnancu(
            obdobi,
            filtry.rozhodny_den,
            mesicni,
            rocni,
        )
        if prumer is None or prumer == 0:
            return None
        return Decimal(pocet) * koeficient / prumer
    if jadro.dostupny and jadro.hodnota is not None:
        return _decimal(jadro.hodnota)
    return _decimal_z_textu(zobrazeny.hodnota)


def _hodnota_ltif(karta, vyhodnoceni, obdobi, filtry, profil, mesicni, rocni, pole):
    zobrazeny = _zobrazit_ltif(
        karta.nazev,
        vyhodnoceni,
        obdobi,
        filtry.rozhodny_den,
        filtry.rezim,
        profil,
        mesicni,
        rocni,
        pole,
    )
    if zobrazeny.stav == STAV_NEDOSTUPNY_ZOBRAZENI or zobrazeny.hodnota == "Nedostupné":
        return None
    jadro = getattr(vyhodnoceni.podle_profilu, pole)
    if (
        jadro.dostupny
        and jadro.hodnota is not None
        and "Období výpočtu:" not in (zobrazeny.duvod or "")
    ):
        return _decimal(jadro.hodnota)
    if zobrazeny.duvod and zobrazeny.duvod.startswith("Období výpočtu:"):
        zkracene, _chybejici, _aktualni = _posledni_uplne_pokryte_obdobi(
            obdobi,
            filtry.rozhodny_den,
            mesicni,
            rocni,
        )
        if zkracene is None:
            return None
        zkracene_vyhodnoceni = spocitat_spolecne_vyhodnoceni(
            zkracene,
            rozhodny_den=filtry.rozhodny_den,
            rezim=filtry.rezim,
            profil=profil,
        )
        zkraceny = getattr(zkracene_vyhodnoceni.podle_profilu, pole)
        return None if zkraceny.hodnota is None else _decimal(zkraceny.hodnota)
    return _decimal_z_textu(zobrazeny.hodnota)


def _jednotka_ukazatele(ukazatel: str) -> str:
    if ukazatel.startswith("cetnost"):
        return JEDNOTKA_CETNOST
    if ukazatel in {"ltifr", "ltisr"}:
        return JEDNOTKA_LTIF
    if ukazatel in {"dny_dpn", "prumerna_delka_ukoncene_dpn"}:
        return JEDNOTKA_DNY
    if ukazatel == "podil_s_dpn":
        return JEDNOTKA_PROCENTA
    return JEDNOTKA_POCET


def _stav_bodu(body) -> str:
    stavy = {bod.stav for bod in body}
    if not body:
        return STAV_NEDOSTUPNY_ZOBRAZENI
    if STAV_NEUPLNY_ZOBRAZENI in stavy:
        return STAV_NEUPLNY_ZOBRAZENI
    if STAV_NEDOSTUPNY_ZOBRAZENI in stavy:
        return STAV_NEUPLNY_ZOBRAZENI
    if STAV_PRUBEZNY_ZOBRAZENI in stavy:
        return STAV_PRUBEZNY_ZOBRAZENI
    return STAV_UPLNY_ZOBRAZENI


def _podil_procent(pocet: int, zaklad: int) -> Decimal | None:
    if zaklad <= 0:
        return None
    return Decimal(pocet) * Decimal(100) / Decimal(zaklad)


def _decimal_z_podilu(text: str) -> Decimal | None:
    if text == "Nedostupné":
        return None
    cislo = text.replace("%", "").replace(" ", "").replace(",", ".")
    return Decimal(cislo)


def _bunka_z_textu(text: str):
    if text == "Nedostupné":
        return ciselna_bunka(None, stav=STAV_NEDOSTUPNY_ZOBRAZENI)
    if text.endswith("%"):
        return ciselna_bunka(_decimal_z_podilu(text))
    if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
        return ciselna_bunka(int(text))
    return textova_bunka(text)


def _decimal(hodnota) -> Decimal | None:
    if hodnota is None:
        return None
    if type(hodnota) is Decimal:
        return hodnota
    return Decimal(hodnota)


def _decimal_z_textu(text: str) -> Decimal | None:
    if text == "Nedostupné":
        return None
    if text.startswith("nejméně "):
        text = text.removeprefix("nejméně ")
    return Decimal(text.replace(",", "."))


def _uplnost_text(zapocteno: int, celkem: int) -> str:
    if celkem <= 0:
        return "Úplnost údajů nelze určit."
    return f"Zahrnuto {zapocteno} z {celkem} zaměstnanců."


def _duvod_s_napovedou(karta) -> str | None:
    duvod = karta.duvod
    napoveda = getattr(karta, "napoveda", None)
    if duvod and napoveda:
        return f"{duvod} {napoveda}"
    return duvod or napoveda


def _tabulka_potvrzeni_uplnosti() -> TabulkaExportu:
    from moduly.statistiky.sluzby.uplnost_evidence import nacti_potvrzeni_uplnosti

    radky = tuple(
        (
            textova_bunka(f"{polozka.obdobi_od.day}.{polozka.obdobi_od.month}.{polozka.obdobi_od.year}"),
            textova_bunka(f"{polozka.obdobi_do.day}.{polozka.obdobi_do.month}.{polozka.obdobi_do.year}"),
            textova_bunka(polozka.potvrzeno_dne.strftime("%d.%m.%Y %H:%M")),
            textova_bunka(polozka.poznamka or ""),
        )
        for polozka in nacti_potvrzeni_uplnosti()
    )
    return TabulkaExportu(
        "Potvrzená úplnost historické evidence",
        (
            SloupecExportu("od", "Od"),
            SloupecExportu("do", "Do"),
            SloupecExportu("potvrzeno", "Potvrzeno dne"),
            SloupecExportu("poznamka", "Poznámka"),
        ),
        radky,
    )
