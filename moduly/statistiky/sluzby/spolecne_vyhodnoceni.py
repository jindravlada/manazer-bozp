"""Společné vyhodnocení živé a historické evidence.

Služba jen čte. Výpočet předá existujícímu jádru. Nevytváří fiktivní úrazy,
nerozděluje roční souhrny do měsíců a chybějící údaj nenahrazuje nulou.
Neslučitelné klasifikace zdrojů a příčin zůstávají oddělené.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date

from moduly.statistiky.jadro.dny_dpn import STAV_NEUPLNY
from moduly.statistiky.jadro.modely import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    ZDROJ_HISTORICKY,
    AnonymizovanyPracovniUraz,
    Hospitalizace,
    MesicniStatistickyVstup,
    ObdobiDpn,
    RocniStatistickyVstup,
    SledovaneObdobi,
    SouhrnnyStatistickyUdaj,
)
from moduly.statistiky.jadro.nasledky_urazu import (
    NasledkyPracovnihoUrazu,
    UkazateleNasledkuUrazu,
    spocitat_nasledky_urazu,
)
from moduly.statistiky.jadro.nemoci import (
    STAV_ANO,
    STAV_NE,
    UkazateleNemoci,
    VysledekPoctu,
)
from moduly.statistiky.jadro.profil import (
    STANDARDNI_STATISTIKA,
    StatistickyProfil,
    VysledekPodleProfilu,
    spocitat_podle_profilu,
)
from moduly.statistiky.jadro.souhrny import (
    PrispevekSouhrnu,
    doplnit_vysledek_souhrny,
)
from moduly.statistiky.jadro.vypocet import (
    uraz_muze_patrit_do_obdobi,
    uraz_patri_do_obdobi,
)
from moduly.statistiky.sluzby.historicka_evidence import (
    UlozenyHistorickyUraz,
    UlozenyHistorickyVstup,
    UlozenySouhrnnyUdaj,
    nacti_historicke_urazy,
    nacti_historicke_vstupy,
    nacti_souhrnne_udaje,
)
from moduly.statistiky.sluzby.nemoci_souvisejici import spocitat_evidenci
from moduly.statistiky.sluzby.statisticke_zazemi import (
    nacti_hranici_zive_evidence,
    nacti_mesicni_vstupy,
)
from moduly.statistiky.sluzby.snimek_evidence import (
    aktualni_snimek,
    klic_vyhodnoceni,
    se_snimkem_evidence,
)
from moduly.statistiky.sluzby.ziva_evidence import NactenyUraz, nacti_urazy

REZIM_ZIVA = "ziva"
REZIM_HISTORICKA = "historicka"
REZIM_SPOLECNA = "spolecna"
_REZIMY = frozenset({REZIM_ZIVA, REZIM_HISTORICKA, REZIM_SPOLECNA})

KLASIFIKACE_KNIHY_ZDROJU = "současný číselník zdrojů Knihy úrazů"
KLASIFIKACE_KNIHY_PRICIN = "současný číselník příčin Knihy úrazů"
KLASIFIKACE_NEUVEDENA_ZDROJU = "neuvedená klasifikace zdrojů"
KLASIFIKACE_NEUVEDENA_PRICIN = "neuvedená klasifikace příčin"

DUVOD_NEURCENY_URAZ = (
    "Úraz bez přesného data nelze spolehlivě zařadit do sledovaného období."
)
DUVOD_PREKRYV_KNIHY = (
    "Historický údaj se překrývá s úrazem z Knihy úrazů a nebyl započten podruhé."
)
DUVOD_REZIM = "Režim vyhodnocení musí být živá evidence, historická evidence, nebo společné vyhodnocení."


@dataclass(frozen=True, slots=True)
class SkupinaKlasifikace:
    """Počty kódů jedné klasifikace. S jinou klasifikací se neslučuje."""

    klasifikace: str
    pocty: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class InformaceVyhodnoceni:
    dostupne: bool
    uplne: bool
    duvody: tuple[str, ...]
    neurcene_urazy: int
    neurcene_souhrny: int
    zapoctene_jednotlive_urazy: int
    zapoctene_souhrny: int


@dataclass(frozen=True, slots=True)
class VysledekSpolecnehoVyhodnoceni:
    rezim: str
    podle_profilu: VysledekPodleProfilu
    nasledky: UkazateleNasledkuUrazu
    nemoci: UkazateleNemoci | None
    prispevek_souhrnu: PrispevekSouhrnu
    zdroje: tuple[SkupinaKlasifikace, ...]
    priciny: tuple[SkupinaKlasifikace, ...]
    informace: InformaceVyhodnoceni
    jednotlive_urazy: tuple[AnonymizovanyPracovniUraz, ...]


@se_snimkem_evidence
def spocitat_spolecne_vyhodnoceni(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    rezim: str,
    profil: StatistickyProfil | None = None,
) -> VysledekSpolecnehoVyhodnoceni:
    """Spočítá ukazatele ve zvoleném režimu existujícím výpočetním jádrem."""
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    if rezim not in _REZIMY:
        raise ValueError(DUVOD_REZIM)
    pouzity_profil = STANDARDNI_STATISTIKA if profil is None else profil
    if type(pouzity_profil) is not StatistickyProfil:
        raise TypeError("Statistický profil musí být StatistickyProfil.")

    snimek = aktualni_snimek()
    klic = klic_vyhodnoceni(
        obdobi.zacatek,
        obdobi.konec,
        rozhodny_den,
        rezim,
        pouzity_profil,
    )
    if snimek is not None:
        ulozeny = snimek.vyhodnoceni.get(klic)
        if ulozeny is not None:
            return ulozeny

    from moduly.statistiky.sluzby.prubeh_vypoctu import hlasit_krok_vypoctu

    hlasit_krok_vypoctu()
    hranice = nacti_hranici_zive_evidence()
    zive = nacti_urazy(obdobi, rozhodny_den=rozhodny_den)
    historicke = nacti_historicke_urazy()
    souhrny = nacti_souhrnne_udaje()
    historicke_vstupy = nacti_historicke_vstupy()
    zive_vstupy = nacti_mesicni_vstupy()

    jednotlive: list[AnonymizovanyPracovniUraz] = []
    nasledky: list[NasledkyPracovnihoUrazu] = []
    zdroje_polozky: list[tuple[str, str | None]] = []
    priciny_polozky: list[tuple[str, str | None]] = []
    duvody: list[str] = []
    neurcene_urazy = 0
    kniha_useky = _useky_knihy(zive)

    if rezim in {REZIM_ZIVA, REZIM_SPOLECNA}:
        for polozka in zive:
            if not _patri_do_ziveho_rezimu(polozka, hranice, rezim):
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            jednotlive.append(polozka.uraz)
            nasledky.append(polozka.nasledky)
            if uraz_patri_do_obdobi(polozka.uraz, obdobi, rozhodny_den):
                zdroje_polozky.append(
                    (KLASIFIKACE_KNIHY_ZDROJU, polozka.charakteristika.zdroj_urazu)
                )
                priciny_polozky.append(
                    (KLASIFIKACE_KNIHY_PRICIN, polozka.charakteristika.pricina_urazu)
                )

    if rezim == REZIM_HISTORICKA:
        for polozka in zive:
            if polozka.uraz.zdroj != ZDROJ_HISTORICKY:
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            jednotlive.append(polozka.uraz)
            nasledky.append(polozka.nasledky)
            if uraz_patri_do_obdobi(polozka.uraz, obdobi, rozhodny_den):
                zdroje_polozky.append(
                    (KLASIFIKACE_KNIHY_ZDROJU, polozka.charakteristika.zdroj_urazu)
                )
                priciny_polozky.append(
                    (KLASIFIKACE_KNIHY_PRICIN, polozka.charakteristika.pricina_urazu)
                )

    if rezim in {REZIM_HISTORICKA, REZIM_SPOLECNA}:
        for ulozeny in historicke:
            uraz = _historicky_uraz(ulozeny, rozhodny_den)
            if _prekryva_knihu(ulozeny, kniha_useky):
                _pridej(duvody, DUVOD_PREKRYV_KNIHY)
                continue
            if not _nastal_k_rozhodnemu_dni(uraz, rozhodny_den):
                continue
            jednotlive.append(uraz)
            nasledky.append(
                NasledkyPracovnihoUrazu(
                    zsu_stav=ulozeny.zsu_stav,
                    zsu_datum=ulozeny.zsu_datum,
                    umrti_stav=ulozeny.umrti_stav,
                    umrti_datum=ulozeny.umrti_datum,
                )
            )
            if uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den):
                zdroje_polozky.append(
                    (
                        ulozeny.klasifikace_zdroju or KLASIFIKACE_NEUVEDENA_ZDROJU,
                        ulozeny.zdroj_urazu,
                    )
                )
                priciny_polozky.append(
                    (
                        ulozeny.klasifikace_pricin or KLASIFIKACE_NEUVEDENA_PRICIN,
                        ulozeny.pricina_urazu,
                    )
                )
            elif uraz_muze_patrit_do_obdobi(uraz, obdobi, rozhodny_den):
                neurcene_urazy += 1
                _pridej(duvody, DUVOD_NEURCENY_URAZ)

    mesicni, rocni = _vstupy_rezimu(
        rezim, zive_vstupy, historicke_vstupy
    )
    pouzite_souhrny = _souhrny_rezimu(rezim, souhrny, kniha_useky, duvody)
    jednotlive_n = tuple(jednotlive)
    vysledek = spocitat_podle_profilu(
        jednotlive_n,
        obdobi,
        mesicni,
        rozhodny_den=rozhodny_den,
        profil=pouzity_profil,
        rocni_vstupy=rocni,
    )
    vysledek, prispevek = doplnit_vysledek_souhrny(
        vysledek,
        pouzite_souhrny,
        obdobi,
        rozhodny_den=rozhodny_den,
    )
    for duvod in prispevek.duvody:
        _pridej(duvody, duvod)

    nasledky_vysledek = _nasledky_se_souhrny(
        tuple(nasledky),
        pouzite_souhrny,
        obdobi,
        rozhodny_den,
        prispevek,
    )
    nemoci = None
    if rezim in {REZIM_ZIVA, REZIM_SPOLECNA}:
        nemoci = spocitat_evidenci(obdobi, rozhodny_den=rozhodny_den)

    zapoctene = sum(
        1
        for uraz in jednotlive_n
        if uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den)
    )
    uplne = (
        neurcene_urazy == 0
        and prispevek.neurcene == 0
        and prispevek.celkem_uplny
        and not duvody
    )
    if vysledek.zakladni.absolutni.metodicky_nejednoznacne:
        uplne = False
    if not vysledek.zakladni.absolutni.nad_tri_uplny:
        uplne = False
        _pridej(
            duvody,
            "Hranice DPN delší než 3 dny není u všech úrazů určená.",
        )
    informace = InformaceVyhodnoceni(
        dostupne=True,
        uplne=uplne,
        duvody=tuple(duvody),
        neurcene_urazy=neurcene_urazy,
        neurcene_souhrny=prispevek.neurcene,
        zapoctene_jednotlive_urazy=zapoctene,
        zapoctene_souhrny=prispevek.zapoctene,
    )
    vysledek_vyhodnoceni = VysledekSpolecnehoVyhodnoceni(
        rezim=rezim,
        podle_profilu=vysledek,
        nasledky=nasledky_vysledek,
        nemoci=nemoci,
        prispevek_souhrnu=prispevek,
        zdroje=_skupiny(zdroje_polozky),
        priciny=_skupiny(priciny_polozky),
        informace=informace,
        jednotlive_urazy=jednotlive_n,
    )
    if snimek is not None:
        snimek.vyhodnoceni[klic] = vysledek_vyhodnoceni
    return vysledek_vyhodnoceni


def nacti_jednotlive_urazy_k_rozhodnemu_dni(
    rezim: str,
    *,
    rozhodny_den: date,
) -> tuple[AnonymizovanyPracovniUraz, ...]:
    """Načte jednotlivé úrazy zvoleného zdroje k rozhodnému dni.

    Začátek sledovaného období seznam neomezuje. Úraz po rozhodném dni
    se nezařadí. Úraz bez přesného data zůstane ve výsledku.
    """
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    if rezim not in _REZIMY:
        raise ValueError(DUVOD_REZIM)
    obdobi = SledovaneObdobi(rozhodny_den, rozhodny_den)
    hranice = nacti_hranici_zive_evidence()
    zive = nacti_urazy(obdobi, rozhodny_den=rozhodny_den)
    historicke = nacti_historicke_urazy()
    kniha_useky = _useky_knihy(zive)
    jednotlive: list[AnonymizovanyPracovniUraz] = []
    if rezim in {REZIM_ZIVA, REZIM_SPOLECNA}:
        for polozka in zive:
            if not _patri_do_ziveho_rezimu(polozka, hranice, rezim):
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            jednotlive.append(polozka.uraz)
    if rezim == REZIM_HISTORICKA:
        for polozka in zive:
            if polozka.uraz.zdroj != ZDROJ_HISTORICKY:
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            jednotlive.append(polozka.uraz)
    if rezim in {REZIM_HISTORICKA, REZIM_SPOLECNA}:
        for ulozeny in historicke:
            uraz = _historicky_uraz(ulozeny, rozhodny_den)
            if _prekryva_knihu(ulozeny, kniha_useky):
                continue
            if not _nastal_k_rozhodnemu_dni(uraz, rozhodny_den):
                continue
            jednotlive.append(uraz)
    return tuple(jednotlive)


def _nastal_k_rozhodnemu_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> bool:
    if uraz.datum_vzniku is None:
        return True
    return uraz.datum_vzniku <= rozhodny_den


def _patri_do_ziveho_rezimu(
    polozka: NactenyUraz,
    hranice: date | None,
    rezim: str,
) -> bool:
    if rezim == REZIM_SPOLECNA:
        return True
    if hranice is None:
        return polozka.uraz.zdroj != ZDROJ_HISTORICKY
    if polozka.uraz.datum_vzniku is None:
        return True
    return polozka.uraz.datum_vzniku >= hranice


def _historicky_uraz(
    ulozeny: UlozenyHistorickyUraz,
    rozhodny_den: date,
) -> AnonymizovanyPracovniUraz:
    dalsi = tuple(
        ObdobiDpn(polozka.zahajeni, polozka.ukonceni)
        for polozka in ulozeny.dalsi_obdobi_dpn
    )
    hospitalizace = tuple(
        Hospitalizace(zahajeni=polozka.zahajeni, ukonceni=polozka.ukonceni)
        for polozka in ulozeny.hospitalizace
    )
    delka = ulozeny.znama_delka_dpn
    pouzitelnost = None
    if (
        delka is not None
        and ulozeny.dpn_do is not None
        and ulozeny.dpn_do <= rozhodny_den
        and all(
            obdobi.ukonceni is not None and obdobi.ukonceni <= rozhodny_den
            for obdobi in ulozeny.dalsi_obdobi_dpn
        )
    ):
        pouzitelnost = True
    return AnonymizovanyPracovniUraz(
        datum_vzniku=ulozeny.datum_vzniku,
        dpn_od=ulozeny.dpn_od,
        dpn_do=ulozeny.dpn_do,
        druh_urazu=ulozeny.druh_urazu or "",
        bez_pracovni_neschopnosti=True if ulozeny.dpn_stav == STAV_NE else None,
        s_pracovni_neschopnosti=True if ulozeny.dpn_stav == STAV_ANO else None,
        celkovy_pocet_zranenych=ulozeny.celkovy_pocet_zranenych,
        zdroj=ZDROJ_HISTORICKY,
        znama_delka_dpn=delka,
        znama_delka_dpn_plati_k_rozhodnemu_dni=pouzitelnost,
        dpn_delsi_nez_3=(
            True
            if ulozeny.dpn_delsi_nez_3 == STAV_ANO
            else False
            if ulozeny.dpn_delsi_nez_3 == STAV_NE
            else None
        ),
        stav_hospitalizace=_stav_hospitalizace(ulozeny.stav_hospitalizace),
        hospitalizace=hospitalizace,
        dalsi_obdobi_dpn=dalsi,
        rok_vzniku=ulozeny.rok_vzniku,
        mesic_vzniku=ulozeny.mesic_vzniku,
    )


def _stav_hospitalizace(stav: str) -> str | None:
    if stav == STAV_ANO:
        return STAV_HOSPITALIZACE_ANO
    if stav == STAV_NE:
        return STAV_HOSPITALIZACE_NE
    return None


def _vstupy_rezimu(
    rezim: str,
    zive: tuple[MesicniStatistickyVstup, ...],
    historicke: tuple[UlozenyHistorickyVstup, ...],
) -> tuple[tuple[MesicniStatistickyVstup, ...], tuple[RocniStatistickyVstup, ...]]:
    mesicni: list[MesicniStatistickyVstup] = []
    rocni: list[RocniStatistickyVstup] = []
    if rezim in {REZIM_ZIVA, REZIM_SPOLECNA}:
        mesicni.extend(zive)
    if rezim in {REZIM_HISTORICKA, REZIM_SPOLECNA}:
        for vstup in historicke:
            if vstup.mesic is None:
                rocni.append(
                    RocniStatistickyVstup(
                        vstup.rok,
                        vstup.prumerny_pocet_zamestnancu,
                        vstup.odpracovane_hodiny,
                    )
                )
            else:
                mesicni.append(
                    MesicniStatistickyVstup(
                        vstup.rok,
                        vstup.mesic,
                        vstup.prumerny_pocet_zamestnancu,
                        vstup.odpracovane_hodiny,
                    )
                )
    return tuple(mesicni), tuple(rocni)


def _souhrny_rezimu(
    rezim: str,
    souhrny: tuple[UlozenySouhrnnyUdaj, ...],
    kniha_useky: tuple[tuple[date, date], ...],
    duvody: list[str],
) -> tuple[SouhrnnyStatistickyUdaj, ...]:
    if rezim == REZIM_ZIVA:
        return ()
    vysledek: list[SouhrnnyStatistickyUdaj] = []
    for souhrn in souhrny:
        jadro = SouhrnnyStatistickyUdaj(
            rok=souhrn.rok,
            mesic=souhrn.mesic,
            pocet_celkem=souhrn.pocet_celkem,
            pocet_bez_dpn=souhrn.pocet_bez_dpn,
            pocet_s_dpn=souhrn.pocet_s_dpn,
            pocet_dpn_delsi_nez_3=souhrn.pocet_dpn_delsi_nez_3,
            pocet_zavaznych=souhrn.pocet_zavaznych,
            pocet_smrtelnych=souhrn.pocet_smrtelnych,
            dny_dpn=souhrn.dny_dpn,
            pocet_zsu=souhrn.pocet_zsu,
            pocet_umrti=souhrn.pocet_umrti,
            dny_hospitalizace=souhrn.dny_hospitalizace,
            prumerna_delka_ukoncene_dpn=souhrn.prumerna_delka_ukoncene_dpn,
            klasifikace_zdroju=souhrn.klasifikace_zdroju,
            klasifikace_pricin=souhrn.klasifikace_pricin,
        )
        zacatek, konec = _usek_souhrnu(jadro)
        if any(not (konec < usek[0] or zacatek > usek[1]) for usek in kniha_useky):
            _pridej(duvody, DUVOD_PREKRYV_KNIHY)
            continue
        vysledek.append(jadro)
    return tuple(vysledek)


def _useky_knihy(zive: tuple[NactenyUraz, ...]) -> tuple[tuple[date, date], ...]:
    useky: list[tuple[date, date]] = []
    for polozka in zive:
        datum = polozka.uraz.datum_vzniku
        if datum is None:
            continue
        useky.append((datum, datum))
    return tuple(useky)


def _prekryva_knihu(
    ulozeny: UlozenyHistorickyUraz,
    kniha_useky: tuple[tuple[date, date], ...],
) -> bool:
    zacatek, konec = _usek_historickeho_urazu(ulozeny)
    return any(not (konec < usek[0] or zacatek > usek[1]) for usek in kniha_useky)


def _usek_historickeho_urazu(ulozeny: UlozenyHistorickyUraz) -> tuple[date, date]:
    if ulozeny.datum_vzniku is not None:
        return ulozeny.datum_vzniku, ulozeny.datum_vzniku
    if ulozeny.mesic_vzniku is None:
        return date(ulozeny.rok_vzniku, 1, 1), date(ulozeny.rok_vzniku, 12, 31)
    posledni = monthrange(ulozeny.rok_vzniku, ulozeny.mesic_vzniku)[1]
    return (
        date(ulozeny.rok_vzniku, ulozeny.mesic_vzniku, 1),
        date(ulozeny.rok_vzniku, ulozeny.mesic_vzniku, posledni),
    )


def _usek_souhrnu(souhrn: SouhrnnyStatistickyUdaj) -> tuple[date, date]:
    if souhrn.mesic is None:
        return date(souhrn.rok, 1, 1), date(souhrn.rok, 12, 31)
    posledni = monthrange(souhrn.rok, souhrn.mesic)[1]
    return date(souhrn.rok, souhrn.mesic, 1), date(souhrn.rok, souhrn.mesic, posledni)


def _nasledky_se_souhrny(
    nasledky: tuple[NasledkyPracovnihoUrazu, ...],
    souhrny: tuple[SouhrnnyStatistickyUdaj, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    prispevek: PrispevekSouhrnu,
) -> UkazateleNasledkuUrazu:
    zaklad = spocitat_nasledky_urazu(nasledky, obdobi, rozhodny_den=rozhodny_den)
    if prispevek.zapoctene == 0 and prispevek.neurcene == 0:
        return zaklad
    zsu = zaklad.pocet_zsu.hodnota
    umrti = zaklad.pocet_umrti.hodnota
    zsu_stav = zaklad.pocet_zsu.stav
    umrti_stav = zaklad.pocet_umrti.stav
    zsu_duvod = zaklad.pocet_zsu.duvod
    umrti_duvod = zaklad.pocet_umrti.duvod
    if prispevek.pocet_zsu is not None:
        zsu += prispevek.pocet_zsu
    if prispevek.pocet_umrti is not None:
        umrti += prispevek.pocet_umrti
    if not prispevek.zsu_uplne:
        zsu_stav = STAV_NEUPLNY
        zsu_duvod = prispevek.duvody[0] if prispevek.duvody else zsu_duvod
    if not prispevek.umrti_uplne:
        umrti_stav = STAV_NEUPLNY
        umrti_duvod = prispevek.duvody[0] if prispevek.duvody else umrti_duvod
    del souhrny
    return UkazateleNasledkuUrazu(
        pocet_zsu=VysledekPoctu(zsu, zsu_stav, zsu_duvod),
        pocet_umrti=VysledekPoctu(umrti, umrti_stav, umrti_duvod),
    )


def _skupiny(
    polozky: list[tuple[str, str | None]],
) -> tuple[SkupinaKlasifikace, ...]:
    podle: dict[str, dict[str, int]] = {}
    for klasifikace, kod in polozky:
        skupina = podle.setdefault(klasifikace, {})
        if kod is None:
            continue
        skupina[kod] = skupina.get(kod, 0) + 1
    return tuple(
        SkupinaKlasifikace(
            klasifikace=nazev,
            pocty=tuple(sorted(pocty.items())),
        )
        for nazev, pocty in sorted(podle.items())
    )


def _pridej(duvody: list[str], duvod: str) -> None:
    if duvod not in duvody:
        duvody.append(duvod)
