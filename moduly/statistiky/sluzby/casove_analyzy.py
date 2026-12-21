"""Časové analýzy úrazovosti.

Každý bod znovu spočítá ukazatel z existujícího společného vyhodnocení.
Relativní ukazatele vznikají z čitatele a jmenovatele daného období.
Chybějící údaj zůstane chybějící. Roční historický souhrn se nedělí
do měsíců. Prognóza budoucího vývoje se nevytváří.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.historicka_evidence import (
    nacti_historicke_urazy,
    nacti_historicke_vstupy,
    nacti_souhrnne_udaje,
)
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
    _bod_dnu,
    _bod_poctu_urazu,
    _cele,
    _datum_text,
    _historicky_mesic_bez_evidence,
    _relativni,
    _zobrazit_cetnost,
    _zobrazit_ltif,
    uplnost_poctu,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
    VysledekSpolecnehoVyhodnoceni,
    _vstupy_rezimu,
    spocitat_spolecne_vyhodnoceni,
)
from moduly.statistiky.sluzby.snimek_evidence import se_snimkem_evidence
from moduly.statistiky.sluzby.statisticke_zazemi import (
    nacti_hranici_zive_evidence,
    nacti_mesicni_vstupy,
    nacti_rocni_cile,
)

CLENENI_MESICNI = "mesicni"
CLENENI_CTVRTLETNI = "ctvrtletni"
CLENENI_POLOLETNI = "pololetni"
CLENENI_ROCNI = "rocni"

ZOBRAZENI_VYVOJ = "vyvoj"
ZOBRAZENI_KUMULATIVNI = "kumulativni"
ZOBRAZENI_MEZIROCNI = "mezirocni"
ZOBRAZENI_R12 = "r12"

UKAZATEL_CELKEM = "celkem"
UKAZATEL_BEZ_DPN = "bez_dpn"
UKAZATEL_S_DPN = "s_dpn"
UKAZATEL_NAD_TRI = "dpn_delsi_nez_3"
UKAZATEL_ZAVAZNE = "zavazne"
UKAZATEL_SMRTELNE = "smrtelne"
UKAZATEL_CETNOST_VSECH = "cetnost_vsech"
UKAZATEL_CETNOST_S_DPN = "cetnost_s_dpn"
UKAZATEL_CETNOST_NAD_TRI = "cetnost_dpn_delsi_nez_3"
UKAZATEL_LTIFR = "ltifr"
UKAZATEL_LTISR = "ltisr"
UKAZATEL_DNY_DPN = "dny_dpn"
UKAZATEL_PRUMER_DPN = "prumerna_delka_ukoncene_dpn"
UKAZATEL_PODIL_S_DPN = "podil_s_dpn"

CLENENI = (
    (CLENENI_MESICNI, "Měsíční"),
    (CLENENI_CTVRTLETNI, "Čtvrtletní"),
    (CLENENI_POLOLETNI, "Pololetní"),
    (CLENENI_ROCNI, "Roční"),
)
ZOBRAZENI = (
    (ZOBRAZENI_VYVOJ, "Vývoj ukazatele v čase"),
    (ZOBRAZENI_KUMULATIVNI, "Kumulativní vývoj"),
    (ZOBRAZENI_MEZIROCNI, "Meziroční porovnání"),
    (ZOBRAZENI_R12, "Klouzavých 12 dokončených měsíců"),
)
UKAZATELE = (
    (UKAZATEL_CELKEM, "Pracovní úrazy celkem"),
    (UKAZATEL_BEZ_DPN, "Úrazy bez DPN"),
    (UKAZATEL_S_DPN, "Úrazy s DPN"),
    (UKAZATEL_NAD_TRI, "Úrazy s DPN delší než 3 dny"),
    (UKAZATEL_ZAVAZNE, "Závažné úrazy"),
    (UKAZATEL_SMRTELNE, "Smrtelné úrazy"),
    (UKAZATEL_CETNOST_VSECH, "Četnost všech úrazů"),
    (UKAZATEL_CETNOST_S_DPN, "Četnost úrazů s DPN"),
    (UKAZATEL_CETNOST_NAD_TRI, "Četnost úrazů s DPN delší než 3 dny"),
    (UKAZATEL_LTIFR, "LTIFR"),
    (UKAZATEL_LTISR, "LTISR"),
    (UKAZATEL_DNY_DPN, "Počet dnů DPN"),
    (UKAZATEL_PRUMER_DPN, "Průměrná délka ukončené DPN"),
    (UKAZATEL_PODIL_S_DPN, "Podíl úrazů s DPN"),
)

_NAZVY_UKAZATELU = dict(UKAZATELE)
_CELE_UKAZATELE = frozenset(
    {
        UKAZATEL_CELKEM,
        UKAZATEL_BEZ_DPN,
        UKAZATEL_S_DPN,
        UKAZATEL_NAD_TRI,
        UKAZATEL_ZAVAZNE,
        UKAZATEL_SMRTELNE,
        UKAZATEL_DNY_DPN,
    }
)
_ABSOLUTNI = {
    UKAZATEL_CELKEM: ("celkem", "celkem_uplny"),
    UKAZATEL_BEZ_DPN: ("bez_dpn", "bez_dpn_uplny"),
    UKAZATEL_S_DPN: ("s_dpn", "s_dpn_uplny"),
    UKAZATEL_NAD_TRI: ("dpn_delsi_nez_3_kalendarni_dny", "nad_tri_uplny"),
    UKAZATEL_ZAVAZNE: ("zavazne", "zavazne_uplny"),
    UKAZATEL_SMRTELNE: ("smrtelne", "smrtelne_uplny"),
}
_CETNOSTI = {
    UKAZATEL_CETNOST_VSECH: ("cetnost_vsech", "celkem", True),
    UKAZATEL_CETNOST_S_DPN: ("cetnost_s_dpn", "s_dpn", False),
    UKAZATEL_CETNOST_NAD_TRI: ("cetnost_dpn_delsi_nez_3", "dpn_delsi_nez_3_kalendarni_dny", False),
}
_CILE = {
    UKAZATEL_CELKEM: "pocet_celkem",
    UKAZATEL_BEZ_DPN: "pocet_bez_dpn",
    UKAZATEL_S_DPN: "pocet_s_dpn",
    UKAZATEL_NAD_TRI: "pocet_dpn_delsi_nez_3",
    UKAZATEL_ZAVAZNE: "pocet_zavaznych",
    UKAZATEL_SMRTELNE: "pocet_smrtelnych",
    UKAZATEL_CETNOST_VSECH: "cetnost_vsech",
    UKAZATEL_CETNOST_S_DPN: "cetnost_s_dpn",
    UKAZATEL_CETNOST_NAD_TRI: "cetnost_dpn_delsi_nez_3",
    UKAZATEL_LTIFR: "ltifr",
    UKAZATEL_LTISR: "ltisr",
    UKAZATEL_PRUMER_DPN: "prumerna_delka_ukoncene_dpn",
}
_MESICE_NAZVY = (
    "Leden",
    "Únor",
    "Březen",
    "Duben",
    "Květen",
    "Červen",
    "Červenec",
    "Srpen",
    "Září",
    "Říjen",
    "Listopad",
    "Prosinec",
)
_STAV_TEXT = {
    STAV_UPLNY_ZOBRAZENI: "Úplný",
    STAV_NEUPLNY_ZOBRAZENI: "Neúplný",
    STAV_PRUBEZNY_ZOBRAZENI: "Průběžný",
    STAV_NEDOSTUPNY_ZOBRAZENI: "Nedostupný",
}
ZPRAVA_JEDEN_ROK = (
    "Sledované období obsahuje jen jeden rok. "
    "Pro meziroční porovnání je vhodné rozšířit sledované období."
)
ZPRAVA_R12_JEN_MESICNE = (
    "Klouzavých 12 dokončených měsíců se zobrazuje jen při měsíčním členění."
)
ZPRAVA_MEZIROCNI_BEZ_ROKU = (
    "Meziroční porovnání potřebuje členění uvnitř roku, nikoli roční souhrn."
)


@dataclass(frozen=True, slots=True)
class BodCasoveAnalyzy:
    popisek: str
    hodnota: Decimal | int | None
    stav: str
    obdobi_vypoctu: SledovaneObdobi
    poznamka: str | None
    cil: Decimal | int | None
    klic_osy: str
    dolni_hranice: bool = False


@dataclass(frozen=True, slots=True)
class RadaCasoveAnalyzy:
    nazev: str
    body: tuple[BodCasoveAnalyzy, ...]


@dataclass(frozen=True, slots=True)
class CasovaAnalyza:
    cleneni: str
    ukazatel: str
    zobrazeni: str
    nazev_ukazatele: str
    rady: tuple[RadaCasoveAnalyzy, ...]
    osa: tuple[str, ...]
    popisky_osy: tuple[str, ...]
    cil_cary: Decimal | int | None
    cele: bool
    informace: str
    upozorneni: str | None
    sloupce: tuple[str, ...]
    radky: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class _Usek:
    popisek: str
    klic_osy: str
    zacatek: date
    konec: date
    kalendar_zacatek: date
    kalendar_konec: date
    rok: int


class _ZdrojVyhodnoceni:
    def __init__(
        self,
        *,
        rozhodny_den: date,
        rezim: str,
        profil: StatistickyProfil,
    ) -> None:
        self.rozhodny_den = rozhodny_den
        self.rezim = rezim
        self.profil = profil
        self.mesicni, self.rocni = _vstupy_rezimu(
            rezim,
            nacti_mesicni_vstupy(),
            nacti_historicke_vstupy(),
        )
        self._cache: dict[tuple[date, date], VysledekSpolecnehoVyhodnoceni] = {}

    def spocitat(self, obdobi: SledovaneObdobi) -> VysledekSpolecnehoVyhodnoceni:
        klic = (obdobi.zacatek, obdobi.konec)
        if klic not in self._cache:
            self._cache[klic] = spocitat_spolecne_vyhodnoceni(
                obdobi,
                rozhodny_den=self.rozhodny_den,
                rezim=self.rezim,
                profil=self.profil,
            )
        return self._cache[klic]


def povolena_zobrazeni(cleneni: str) -> tuple[str, ...]:
    if cleneni == CLENENI_MESICNI:
        return (ZOBRAZENI_VYVOJ, ZOBRAZENI_KUMULATIVNI, ZOBRAZENI_MEZIROCNI, ZOBRAZENI_R12)
    if cleneni == CLENENI_ROCNI:
        return (ZOBRAZENI_VYVOJ, ZOBRAZENI_KUMULATIVNI)
    return (ZOBRAZENI_VYVOJ, ZOBRAZENI_KUMULATIVNI, ZOBRAZENI_MEZIROCNI)


@se_snimkem_evidence
def sestavit_casovou_analyzu(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    rezim: str,
    profil: StatistickyProfil,
    cleneni: str,
    ukazatel: str,
    zobrazeni: str,
) -> CasovaAnalyza:
    if cleneni not in dict(CLENENI):
        raise ValueError("Neznámé časové členění.")
    if ukazatel not in _NAZVY_UKAZATELU:
        raise ValueError("Neznámý sledovaný ukazatel.")
    if zobrazeni not in povolena_zobrazeni(cleneni):
        raise ValueError("Tato kombinace ukazatele a zobrazení není metodicky použitelná.")
    zdroj = _ZdrojVyhodnoceni(rozhodny_den=rozhodny_den, rezim=rezim, profil=profil)
    if zobrazeni == ZOBRAZENI_R12:
        rady, osa, popisky = _rady_r12(obdobi, zdroj, ukazatel)
        upozorneni = None
    elif zobrazeni == ZOBRAZENI_MEZIROCNI:
        rady, osa, popisky = _rady_mezirocni(obdobi, zdroj, ukazatel, cleneni)
        roky = {bod.obdobi_vypoctu.zacatek.year for rada in rady for bod in rada.body}
        upozorneni = ZPRAVA_JEDEN_ROK if len(roky) <= 1 else None
    elif zobrazeni == ZOBRAZENI_KUMULATIVNI:
        rady, osa, popisky = _rady_kumulativni(obdobi, zdroj, ukazatel, cleneni)
        upozorneni = None
    else:
        rady, osa, popisky = _rady_vyvoj(obdobi, zdroj, ukazatel, cleneni)
        upozorneni = None
    cil_cary = _cil_cary(obdobi, ukazatel, cleneni, zobrazeni)
    informace = _informace(obdobi, rozhodny_den, rady, zobrazeni, upozorneni)
    return CasovaAnalyza(
        cleneni=cleneni,
        ukazatel=ukazatel,
        zobrazeni=zobrazeni,
        nazev_ukazatele=_NAZVY_UKAZATELU[ukazatel],
        rady=rady,
        osa=osa,
        popisky_osy=popisky,
        cil_cary=cil_cary,
        cele=ukazatel in _CELE_UKAZATELE,
        informace=informace,
        upozorneni=upozorneni,
        sloupce=_sloupce(zobrazeni),
        radky=_radky(rady, zobrazeni, ukazatel in _CELE_UKAZATELE),
    )


def body_grafu(rada: RadaCasoveAnalyzy, osa: tuple[str, ...]) -> tuple[BodGrafu, ...]:
    podle_klice = {bod.klic_osy: bod for bod in rada.body}
    vysledek = []
    for klic in osa:
        bod = podle_klice.get(klic)
        if bod is None:
            vysledek.append(BodGrafu(klic, None, STAV_NEDOSTUPNY_ZOBRAZENI))
            continue
        doplnek = (
            f"Období výpočtu: {_datum_text(bod.obdobi_vypoctu.zacatek)}"
            f"–{_datum_text(bod.obdobi_vypoctu.konec)}"
        )
        if bod.poznamka:
            doplnek = f"{doplnek}\n{bod.poznamka}"
        vysledek.append(
            BodGrafu(bod.popisek, bod.hodnota, bod.stav, doplnek, bod.dolni_hranice)
        )
    return tuple(vysledek)


def _rady_vyvoj(
    obdobi: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
    ukazatel: str,
    cleneni: str,
) -> tuple[tuple[RadaCasoveAnalyzy, ...], tuple[str, ...], tuple[str, ...]]:
    body = []
    for usek in _useky(obdobi, zdroj.rozhodny_den, cleneni):
        body.append(_bod_useku(usek, SledovaneObdobi(usek.zacatek, usek.konec), zdroj, ukazatel, cleneni, obdobi))
    rada = RadaCasoveAnalyzy(_NAZVY_UKAZATELU[ukazatel], tuple(body))
    osa = tuple(bod.klic_osy for bod in body)
    popisky = _popisky_mesicni_osy(tuple(body), cleneni)
    return (rada,), osa, popisky


def _rady_kumulativni(
    obdobi: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
    ukazatel: str,
    cleneni: str,
) -> tuple[tuple[RadaCasoveAnalyzy, ...], tuple[str, ...], tuple[str, ...]]:
    body = []
    for usek in _useky(obdobi, zdroj.rozhodny_den, cleneni):
        vypocet = SledovaneObdobi(obdobi.zacatek, usek.konec)
        body.append(_bod_useku(usek, vypocet, zdroj, ukazatel, cleneni, obdobi))
    rada = RadaCasoveAnalyzy(_NAZVY_UKAZATELU[ukazatel], tuple(body))
    osa = tuple(bod.klic_osy for bod in body)
    popisky = _popisky_mesicni_osy(tuple(body), cleneni)
    return (rada,), osa, popisky


def _rady_r12(
    obdobi: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
    ukazatel: str,
) -> tuple[tuple[RadaCasoveAnalyzy, ...], tuple[str, ...], tuple[str, ...]]:
    body = []
    for rok, mesic in _dokoncene_mesice_ve_filtru(obdobi, zdroj.rozhodny_den):
        konec = date(rok, mesic, monthrange(rok, mesic)[1])
        zacatek_rok, zacatek_mesic = _posun_mesice(rok, mesic, -11)
        zacatek = date(zacatek_rok, zacatek_mesic, 1)
        vypocet = SledovaneObdobi(zacatek, konec)
        usek = _Usek(
            popisek=f"{mesic:02d}/{rok}",
            klic_osy=f"{rok:04d}-{mesic:02d}",
            zacatek=konec.replace(day=1),
            konec=konec,
            kalendar_zacatek=date(rok, mesic, 1),
            kalendar_konec=konec,
            rok=rok,
        )
        bod = _bod_useku(usek, vypocet, zdroj, ukazatel, CLENENI_MESICNI, obdobi)
        hodnota = bod.hodnota
        stav = bod.stav
        poznamka = bod.poznamka
        if not _r12_okno_ma_uplnou_evidenci(vypocet, zdroj):
            hodnota = None
            stav = STAV_NEDOSTUPNY_ZOBRAZENI
            duvod = (
                "R12 nelze spočítat, protože v okně chybí měsíční evidence "
                "nebo roční souhrn nepokrývá celé okno. Chybějící údaj není pokles."
            )
            poznamka = duvod if not poznamka else f"{poznamka} {duvod}"
        if vypocet.zacatek < obdobi.zacatek:
            doplnek = "Výpočet používá dokončené měsíce i před začátkem sledovaného období."
            poznamka = doplnek if not poznamka else f"{poznamka} {doplnek}"
        if hodnota is None and (poznamka is None or "Chybějící údaj není nula." not in poznamka):
            poznamka = (
                "Chybějící údaj není nula."
                if not poznamka
                else f"{poznamka} Chybějící údaj není nula."
            )
        body.append(
            BodCasoveAnalyzy(
                bod.popisek,
                hodnota,
                stav,
                bod.obdobi_vypoctu,
                poznamka,
                None,
                bod.klic_osy,
                bod.dolni_hranice if hodnota is not None else False,
            )
        )
    rada = RadaCasoveAnalyzy(f"R12 {_NAZVY_UKAZATELU[ukazatel]}", tuple(body))
    osa = tuple(bod.klic_osy for bod in body)
    popisky = _popisky_mesicni_osy(tuple(body), CLENENI_MESICNI)
    return (rada,), osa, popisky


def _rady_mezirocni(
    obdobi: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
    ukazatel: str,
    cleneni: str,
) -> tuple[tuple[RadaCasoveAnalyzy, ...], tuple[str, ...], tuple[str, ...]]:
    osa, popisky = _osa_mezirocni(cleneni)
    rady = []
    for rok in range(obdobi.zacatek.year, obdobi.konec.year + 1):
        body = []
        for usek in _useky_roku(rok, obdobi, zdroj.rozhodny_den, cleneni, mezirocni=True):
            body.append(
                _bod_useku(
                    usek,
                    SledovaneObdobi(usek.zacatek, usek.konec),
                    zdroj,
                    ukazatel,
                    cleneni,
                    obdobi,
                )
            )
        if body:
            rady.append(RadaCasoveAnalyzy(str(rok), tuple(body)))
    return tuple(rady), osa, popisky


def _bod_useku(
    usek: _Usek,
    vypocet: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
    ukazatel: str,
    cleneni: str,
    filtr: SledovaneObdobi,
) -> BodCasoveAnalyzy:
    vyhodnoceni = zdroj.spocitat(vypocet)
    hodnota, stav, duvod, dolni_hranice = _hodnota_ukazatele(
        ukazatel, vyhodnoceni, vypocet, zdroj
    )
    stav_useku = _stav_useku(usek, zdroj.rozhodny_den)
    if hodnota is None:
        stav = STAV_NEDOSTUPNY_ZOBRAZENI if stav != STAV_NEUPLNY_ZOBRAZENI else stav
    elif stav_useku == STAV_PRUBEZNY_ZOBRAZENI and stav == STAV_UPLNY_ZOBRAZENI:
        stav = STAV_PRUBEZNY_ZOBRAZENI
    elif stav_useku == STAV_NEUPLNY_ZOBRAZENI and stav == STAV_UPLNY_ZOBRAZENI:
        stav = STAV_NEUPLNY_ZOBRAZENI
    poznamky = []
    if stav_useku == STAV_PRUBEZNY_ZOBRAZENI:
        poznamky.append("Období není dokončené.")
    elif stav_useku == STAV_NEUPLNY_ZOBRAZENI:
        poznamky.append("Období není celé pokryté sledovaným filtrem.")
    if duvod:
        poznamky.append(duvod)
    if hodnota is None:
        poznamky.append("Chybějící údaj není nula.")
    cil = _cil_bodu(ukazatel, cleneni, vypocet, filtr)
    return BodCasoveAnalyzy(
        usek.popisek,
        hodnota,
        stav,
        vypocet,
        " ".join(poznamky) if poznamky else None,
        cil,
        usek.klic_osy,
        dolni_hranice,
    )


def _hodnota_ukazatele(
    ukazatel: str,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
    obdobi: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
) -> tuple[Decimal | int | None, str, str | None, bool]:
    if ukazatel in _ABSOLUTNI:
        hodnota, stav, duvod = _hodnota_poctu(ukazatel, vyhodnoceni, obdobi, zdroj)
        dolni = (
            hodnota is not None
            and stav == STAV_NEUPLNY_ZOBRAZENI
        )
        return hodnota, stav, duvod, dolni
    if ukazatel in _CETNOSTI:
        hodnota, stav, duvod, dolni = _hodnota_cetnosti(
            ukazatel, vyhodnoceni, obdobi, zdroj
        )
        return hodnota, stav, duvod, dolni
    if ukazatel in {UKAZATEL_LTIFR, UKAZATEL_LTISR}:
        hodnota, stav, duvod = _hodnota_ltif(ukazatel, vyhodnoceni, obdobi, zdroj)
        dolni = (
            hodnota is not None
            and stav == STAV_NEUPLNY_ZOBRAZENI
            and (duvod is None or "Období výpočtu:" not in duvod)
        )
        return hodnota, stav, duvod, dolni
    if ukazatel == UKAZATEL_DNY_DPN:
        bod = _bod_dnu("", vyhodnoceni.podle_profilu.metodicke_dny)
        return (
            bod.hodnota,
            bod.stav,
            vyhodnoceni.podle_profilu.metodicke_dny.duvod,
            bod.dolni_hranice,
        )
    zakladni = vyhodnoceni.podle_profilu.zakladni
    vysledek = (
        zakladni.prumerna_delka_ukoncene_dpn
        if ukazatel == UKAZATEL_PRUMER_DPN
        else zakladni.podil_s_dpn_procenta
    )
    if not vysledek.dostupny or vysledek.hodnota is None:
        return None, STAV_NEDOSTUPNY_ZOBRAZENI, vysledek.duvod, False
    stav = STAV_UPLNY_ZOBRAZENI if vysledek.uplny else STAV_NEUPLNY_ZOBRAZENI
    hodnota = vysledek.hodnota if type(vysledek.hodnota) is Decimal else Decimal(vysledek.hodnota)
    return hodnota, stav, vysledek.duvod, False


def _hodnota_poctu(
    ukazatel: str,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
    obdobi: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
) -> tuple[int | None, str, str | None]:
    if ukazatel == UKAZATEL_CELKEM:
        stav_mesice = (
            STAV_PRUBEZNY_ZOBRAZENI
            if obdobi.zacatek <= zdroj.rozhodny_den <= obdobi.konec
            and obdobi.konec < date(obdobi.konec.year, obdobi.konec.month, monthrange(obdobi.konec.year, obdobi.konec.month)[1])
            else STAV_UPLNY_ZOBRAZENI
        )
        bod = _bod_poctu_urazu(
            "",
            vyhodnoceni,
            stav_mesice,
            obdobi,
            zdroj.rozhodny_den,
            zdroj.rezim,
        )
        duvod = None if bod.hodnota is not None else "Počet úrazů není úplný."
        return bod.hodnota if bod.hodnota is None or type(bod.hodnota) is int else int(bod.hodnota), bod.stav, duvod
    pole, _priznak = _ABSOLUTNI[ukazatel]
    klic = {
        UKAZATEL_BEZ_DPN: "bez_dpn",
        UKAZATEL_S_DPN: "s_dpn",
        UKAZATEL_NAD_TRI: "nad_tri",
        UKAZATEL_ZAVAZNE: "zavazne",
        UKAZATEL_SMRTELNE: "smrtelne",
    }[ukazatel]
    pocet = getattr(vyhodnoceni.podle_profilu.zakladni.absolutni, pole)
    uplny = uplnost_poctu(vyhodnoceni, klic)
    if pocet == 0 and _historicky_mesic_bez_evidence(obdobi, zdroj.rozhodny_den, zdroj.rezim):
        stav = STAV_NEDOSTUPNY_ZOBRAZENI if uplny else STAV_NEUPLNY_ZOBRAZENI
        return None, stav, "Počet úrazů není úplný."
    stav = STAV_UPLNY_ZOBRAZENI if uplny else STAV_NEUPLNY_ZOBRAZENI
    duvod = None if uplny else "Zobrazené číslo je známé minimum."
    return pocet, stav, duvod


def _hodnota_cetnosti(
    ukazatel: str,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
    obdobi: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
) -> tuple[Decimal | None, str, str | None, bool]:
    pole, pocet_pole, vsechny = _CETNOSTI[ukazatel]
    zakladni = vyhodnoceni.podle_profilu.zakladni
    jadro = getattr(zakladni, pole)
    pocet = getattr(zakladni.absolutni, pocet_pole)
    klic = {
        UKAZATEL_CETNOST_VSECH: "celkem",
        UKAZATEL_CETNOST_S_DPN: "s_dpn",
        UKAZATEL_CETNOST_NAD_TRI: "nad_tri",
    }[ukazatel]
    citatel_uplny = True if vsechny else uplnost_poctu(vyhodnoceni, klic)
    if pocet == 0 and _historicky_mesic_bez_evidence(
        obdobi, zdroj.rozhodny_den, zdroj.rezim
    ):
        stav = (
            STAV_NEDOSTUPNY_ZOBRAZENI
            if citatel_uplny
            else STAV_NEUPLNY_ZOBRAZENI
        )
        return None, stav, "Počet úrazů není úplný.", False
    zobrazeny = _zobrazit_cetnost(
        _NAZVY_UKAZATELU[ukazatel],
        jadro,
        pocet,
        obdobi,
        zdroj.rozhodny_den,
        zdroj.mesicni,
        zdroj.rocni,
        vyhodnoceni.podle_profilu.otisk.koeficient_cetnosti,
        citatel_uplny=citatel_uplny,
    )
    dolni = zobrazeny.hodnota.startswith("nejméně ")
    if zobrazeny.hodnota == "Nedostupné":
        return None, STAV_NEDOSTUPNY_ZOBRAZENI, zobrazeny.duvod, False
    if jadro.dostupny and jadro.hodnota is not None:
        hodnota = jadro.hodnota if type(jadro.hodnota) is Decimal else Decimal(jadro.hodnota)
        return hodnota, zobrazeny.stav, zobrazeny.duvod, dolni
    from moduly.statistiky.sluzby.prehled import _prumer_dostupnych_zamestnancu

    prumer, _pouzite, _aktualni, _historicke = _prumer_dostupnych_zamestnancu(
        obdobi,
        zdroj.rozhodny_den,
        zdroj.mesicni,
        zdroj.rocni,
    )
    if prumer is None or prumer == 0:
        return None, STAV_NEDOSTUPNY_ZOBRAZENI, zobrazeny.duvod, False
    hodnota = (
        Decimal(pocet)
        * vyhodnoceni.podle_profilu.otisk.koeficient_cetnosti
        / prumer
    )
    return hodnota, zobrazeny.stav, zobrazeny.duvod, False


def _hodnota_ltif(
    ukazatel: str,
    vyhodnoceni: VysledekSpolecnehoVyhodnoceni,
    obdobi: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
) -> tuple[Decimal | None, str, str | None]:
    zobrazeny = _zobrazit_ltif(
        _NAZVY_UKAZATELU[ukazatel],
        vyhodnoceni,
        obdobi,
        zdroj.rozhodny_den,
        zdroj.rezim,
        zdroj.profil,
        zdroj.mesicni,
        zdroj.rocni,
        ukazatel,
    )
    if zobrazeny.hodnota == "Nedostupné":
        return None, STAV_NEDOSTUPNY_ZOBRAZENI, zobrazeny.duvod
    jadro = getattr(vyhodnoceni.podle_profilu, ukazatel)
    if jadro.dostupny and jadro.hodnota is not None and "Období výpočtu:" not in (zobrazeny.duvod or ""):
        hodnota = jadro.hodnota if type(jadro.hodnota) is Decimal else Decimal(jadro.hodnota)
        return hodnota, zobrazeny.stav, zobrazeny.duvod
    if zobrazeny.duvod and zobrazeny.duvod.startswith("Období výpočtu:"):
        return None, STAV_NEDOSTUPNY_ZOBRAZENI, (
            "LTIF ukazatel tohoto bodu nelze zkrátit na jiné období, "
            "protože by se změnil význam časového bodu."
        )
    hodnota = Decimal(zobrazeny.hodnota.replace(",", "."))
    return hodnota, zobrazeny.stav, zobrazeny.duvod


def _stav_useku(usek: _Usek, rozhodny_den: date) -> str:
    if usek.konec > rozhodny_den or (
        usek.zacatek <= rozhodny_den <= usek.konec and usek.konec < usek.kalendar_konec
    ):
        return STAV_PRUBEZNY_ZOBRAZENI
    if usek.zacatek <= rozhodny_den < usek.kalendar_konec and usek.konec >= rozhodny_den:
        return STAV_PRUBEZNY_ZOBRAZENI
    if usek.zacatek != usek.kalendar_zacatek or usek.konec != usek.kalendar_konec:
        return STAV_NEUPLNY_ZOBRAZENI
    return STAV_UPLNY_ZOBRAZENI


def _useky(obdobi: SledovaneObdobi, rozhodny_den: date, cleneni: str) -> tuple[_Usek, ...]:
    nalezene: list[_Usek] = []
    for rok in range(obdobi.zacatek.year, obdobi.konec.year + 1):
        nalezene.extend(_useky_roku(rok, obdobi, rozhodny_den, cleneni))
    return tuple(nalezene)


def _useky_roku(
    rok: int,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    cleneni: str,
    *,
    mezirocni: bool = False,
) -> tuple[_Usek, ...]:
    nalezene: list[_Usek] = []
    for popisek, klic, zacatek, konec in _kalendarni_useky(rok, cleneni):
        if not mezirocni:
            klic = f"{rok:04d}-{klic}"
        if zacatek > rozhodny_den or zacatek > obdobi.konec or konec < obdobi.zacatek:
            continue
        usek_zacatek = max(zacatek, obdobi.zacatek)
        usek_konec = min(konec, obdobi.konec, rozhodny_den)
        if usek_zacatek > usek_konec:
            continue
        nalezene.append(
            _Usek(
                popisek if cleneni != CLENENI_ROCNI else str(rok),
                klic,
                usek_zacatek,
                usek_konec,
                zacatek,
                konec,
                rok,
            )
        )
    return tuple(nalezene)


def _kalendarni_useky(rok: int, cleneni: str) -> tuple[tuple[str, str, date, date], ...]:
    if cleneni == CLENENI_MESICNI:
        return tuple(
            (
                f"{mesic:02d}/{rok}",
                f"{mesic:02d}",
                date(rok, mesic, 1),
                date(rok, mesic, monthrange(rok, mesic)[1]),
            )
            for mesic in range(1, 13)
        )
    if cleneni == CLENENI_CTVRTLETNI:
        return tuple(
            (
                f"{ctvrtleti}. čtvrtletí {rok}",
                f"Q{ctvrtleti}",
                date(rok, 1 + (ctvrtleti - 1) * 3, 1),
                date(
                    rok,
                    ctvrtleti * 3,
                    monthrange(rok, ctvrtleti * 3)[1],
                ),
            )
            for ctvrtleti in range(1, 5)
        )
    if cleneni == CLENENI_POLOLETNI:
        return (
            ("1. pololetí " + str(rok), "H1", date(rok, 1, 1), date(rok, 6, 30)),
            ("2. pololetí " + str(rok), "H2", date(rok, 7, 1), date(rok, 12, 31)),
        )
    return ((str(rok), str(rok), date(rok, 1, 1), date(rok, 12, 31)),)


def _osa_mezirocni(cleneni: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if cleneni == CLENENI_MESICNI:
        klice = tuple(f"{mesic:02d}" for mesic in range(1, 13))
        popisky = _MESICE_NAZVY
        return klice, popisky
    if cleneni == CLENENI_CTVRTLETNI:
        klice = tuple(f"Q{cislo}" for cislo in range(1, 5))
        return klice, klice
    return ("H1", "H2"), ("1. pololetí", "2. pololetí")


def _popisky_mesicni_osy(
    body: tuple[BodCasoveAnalyzy, ...],
    cleneni: str,
) -> tuple[str, ...]:
    if cleneni != CLENENI_MESICNI:
        return tuple(bod.popisek for bod in body)
    roky = {
        bod.popisek.split("/")[1]
        for bod in body
        if "/" in bod.popisek
    }
    if len(roky) <= 1:
        return tuple(bod.popisek for bod in body)
    popisky = []
    for bod in body:
        mesic, rok = bod.popisek.split("/")
        popisky.append(f"{mesic}\n{rok}")
    return tuple(popisky)


def _r12_okno_ma_uplnou_evidenci(
    vypocet: SledovaneObdobi,
    zdroj: _ZdrojVyhodnoceni,
) -> bool:
    """R12 smí ukázat hodnotu jen tehdy, když je celé okno doložené.

    Roční souhrn se do měsíců nedělí. Neúplné měsíce se nesmí započítat
    jako nula, protože by vznikl zdánlivý pokles.
    """
    if zdroj.rezim == REZIM_ZIVA:
        return True
    if _okno_je_cely_rok_s_rocnim_souhrnem(vypocet):
        return True
    rok = vypocet.zacatek.year
    mesic = vypocet.zacatek.month
    while (rok, mesic) <= (vypocet.konec.year, vypocet.konec.month):
        if not _mesic_ma_dolozene_urazy(rok, mesic, zdroj):
            return False
        if mesic == 12:
            rok += 1
            mesic = 1
        else:
            mesic += 1
    return True


def _okno_je_cely_rok_s_rocnim_souhrnem(vypocet: SledovaneObdobi) -> bool:
    if vypocet.zacatek != date(vypocet.zacatek.year, 1, 1):
        return False
    if vypocet.konec != date(vypocet.zacatek.year, 12, 31):
        return False
    for souhrn in nacti_souhrnne_udaje():
        if souhrn.rok == vypocet.zacatek.year and souhrn.mesic is None:
            return souhrn.pocet_celkem is not None
    return False


def _mesic_ma_dolozene_urazy(rok: int, mesic: int, zdroj: _ZdrojVyhodnoceni) -> bool:
    zacatek = date(rok, mesic, 1)
    hranice = nacti_hranici_zive_evidence()
    potrebuje_historii = zdroj.rezim == REZIM_HISTORICKA or (
        zdroj.rezim == REZIM_SPOLECNA and hranice is not None and zacatek < hranice
    )
    if potrebuje_historii and not _historicky_mesic_dolozen(rok, mesic):
        return False
    return True


def _historicky_mesic_dolozen(rok: int, mesic: int) -> bool:
    for souhrn in nacti_souhrnne_udaje():
        if souhrn.rok == rok and souhrn.mesic == mesic and souhrn.pocet_celkem is not None:
            return True
    for uraz in nacti_historicke_urazy():
        if uraz.datum_vzniku is not None and uraz.datum_vzniku.year == rok and uraz.datum_vzniku.month == mesic:
            return True
        if uraz.rok_vzniku == rok and uraz.mesic_vzniku == mesic and uraz.datum_vzniku is None:
            return True
    return False


def _dokoncene_mesice_ve_filtru(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> tuple[tuple[int, int], ...]:
    nalezene: list[tuple[int, int]] = []
    rok = obdobi.zacatek.year
    mesic = obdobi.zacatek.month
    while (rok, mesic) <= (obdobi.konec.year, obdobi.konec.month):
        konec = date(rok, mesic, monthrange(rok, mesic)[1])
        if obdobi.zacatek <= konec <= obdobi.konec and konec <= rozhodny_den:
            nalezene.append((rok, mesic))
        if mesic == 12:
            rok += 1
            mesic = 1
        else:
            mesic += 1
    return tuple(nalezene)


def _posun_mesice(rok: int, mesic: int, posun: int) -> tuple[int, int]:
    index = rok * 12 + (mesic - 1) + posun
    return index // 12, index % 12 + 1


def _cil_roku(rok: int, ukazatel: str) -> Decimal | int | None:
    pole = _CILE.get(ukazatel)
    if pole is None:
        return None
    cile = nacti_rocni_cile(rok)
    if not cile:
        return None
    return getattr(cile[0], pole)


def _cil_bodu(
    ukazatel: str,
    cleneni: str,
    vypocet: SledovaneObdobi,
    filtr: SledovaneObdobi,
) -> Decimal | int | None:
    if vypocet.zacatek.year != vypocet.konec.year and ukazatel in _CELE_UKAZATELE:
        return None
    if ukazatel in _CELE_UKAZATELE and cleneni != CLENENI_ROCNI:
        if not (
            vypocet.zacatek == date(vypocet.zacatek.year, 1, 1)
            and vypocet.konec.month == 12
            and vypocet.konec.day == 31
        ):
            return None
    if vypocet.zacatek.year != vypocet.konec.year:
        return None
    if filtr.zacatek.year != filtr.konec.year and ukazatel not in _CELE_UKAZATELE:
        return _cil_roku(vypocet.konec.year, ukazatel)
    return _cil_roku(vypocet.konec.year, ukazatel)


def _cil_cary(
    obdobi: SledovaneObdobi,
    ukazatel: str,
    cleneni: str,
    zobrazeni: str,
) -> Decimal | int | None:
    if zobrazeni in {ZOBRAZENI_MEZIROCNI, ZOBRAZENI_R12}:
        return None
    if obdobi.zacatek.year != obdobi.konec.year:
        return None
    if ukazatel in _CELE_UKAZATELE and zobrazeni != ZOBRAZENI_KUMULATIVNI and cleneni != CLENENI_ROCNI:
        return None
    if ukazatel in _CELE_UKAZATELE and zobrazeni == ZOBRAZENI_KUMULATIVNI:
        return _cil_roku(obdobi.zacatek.year, ukazatel)
    if ukazatel in _CELE_UKAZATELE and cleneni == CLENENI_ROCNI:
        return _cil_roku(obdobi.zacatek.year, ukazatel)
    if ukazatel in _CELE_UKAZATELE:
        return None
    return _cil_roku(obdobi.zacatek.year, ukazatel)


def _informace(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rady: tuple[RadaCasoveAnalyzy, ...],
    zobrazeni: str,
    upozorneni: str | None,
) -> str:
    body = [bod for rada in rady for bod in rada.body]
    if not body:
        zaklad = "Pro zvolené členění a zobrazení nejsou ve sledovaném období žádné body."
    else:
        stavy = {bod.stav for bod in body}
        chybi = any(bod.hodnota is None for bod in body)
        prubezne = STAV_PRUBEZNY_ZOBRAZENI in stavy or (
            obdobi.zacatek <= rozhodny_den <= obdobi.konec
        )
        neuplne = STAV_NEUPLNY_ZOBRAZENI in stavy or chybi
        if neuplne and prubezne:
            zaklad = "Výsledky jsou dostupné, ale nejsou úplné. Sledované období je průběžné."
        elif neuplne:
            zaklad = "Výsledky jsou dostupné, ale nejsou úplné."
        elif prubezne:
            zaklad = "Výsledky jsou dostupné. Sledované období je průběžné."
        else:
            zaklad = "Výsledky jsou dostupné a úplné."
        if chybi:
            zaklad += " Chybějící údaj není zobrazen jako nula."
    if zobrazeni == ZOBRAZENI_R12:
        zaklad += (
            " Každý bod R12 používá 12 dokončených kalendářních měsíců. "
            "Skutečné období výpočtu je v tabulce a v nápovědě bodu."
        )
    if upozorneni:
        zaklad += " " + upozorneni
    return zaklad


def _sloupce(zobrazeni: str) -> tuple[str, ...]:
    if zobrazeni == ZOBRAZENI_MEZIROCNI:
        return ("Rok", "Členění", "Období výpočtu", "Hodnota", "Stav", "Cíl", "Poznámka")
    return ("Období", "Období výpočtu", "Hodnota", "Stav", "Cíl", "Poznámka")


def _radky(
    rady: tuple[RadaCasoveAnalyzy, ...],
    zobrazeni: str,
    cele: bool,
) -> tuple[tuple[str, ...], ...]:
    radky = []
    for rada in rady:
        for bod in rada.body:
            if bod.hodnota is None:
                hodnota = "Nedostupné"
            elif bod.dolni_hranice:
                hodnota = f"nejméně {_cele(bod.hodnota) if cele else _relativni(bod.hodnota)}"
            else:
                hodnota = _cele(bod.hodnota) if cele else _relativni(bod.hodnota)
            cil = "" if bod.cil is None else (
                _cele(bod.cil) if cele else _relativni(bod.cil)
            )
            obdobi = (
                f"{_datum_text(bod.obdobi_vypoctu.zacatek)}–"
                f"{_datum_text(bod.obdobi_vypoctu.konec)}"
            )
            stav = _STAV_TEXT.get(bod.stav, bod.stav)
            poznamka = bod.poznamka or ""
            if zobrazeni == ZOBRAZENI_MEZIROCNI:
                radky.append((rada.nazev, bod.popisek, obdobi, hodnota, stav, cil, poznamka))
            else:
                radky.append((bod.popisek, obdobi, hodnota, stav, cil, poznamka))
    return tuple(radky)
