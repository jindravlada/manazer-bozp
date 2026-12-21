"""Uživatelský statistický profil a metodické výpočty, které z něj čtou.

Výpočetní jádro nevede aktivní profil. Každý výpočet dostane profil přímo
a do výsledku uloží jeho otisk. Profil nemění původní údaje úrazu, skutečnou
délku DPN, základní klasifikaci, absolutní počty, průměrnou skutečnou délku
ukončené DPN ani odstup od posledního úrazu.

Metodické dny se skládají v tomto pořadí: skutečný interval k rozhodnému
dni, případné vyloučení dne vzniku, podmínka minimální délky, strop délky
od prvního započitatelného dne a teprve potom metoda A nebo B a rozsah.
Minimální délka pro LTIFR používá stejný interval po případném vyloučení
dne vzniku, ale vlastní práh a strop délky se na ni neuplatní.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from moduly.statistiky.jadro.dny_dpn import (
    DUVOD_CHYBEJICI_UDAJE_DPN,
    DUVOD_DELKA_BEZ_POTVRZENE_POUZITELNOSTI,
    DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI,
    DUVOD_NEPLATNY_INTERVAL,
    DUVOD_NEZNAMY_STAV_HISTORICKE_DPN,
    DUVOD_PRUBEZNA_DPN,
    ROZSAH_POUZE_PROBIHAJICI_DPN,
    ROZSAH_POUZE_UKONCENE_DPN,
    ROZSAH_VSECHNY_DPN,
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
    VysledekPoctuDnu,
    _chybi_zacatek,
    _historicka_delka_bez_intervalu,
    _historicka_delka_je_pouzitelna,
    _neplatny_interval,
    _probiha_k_rozhodnemu_dni,
    _ukoncena_k_rozhodnemu_dni,
    _vysledek,
    spocitat_dny_dpn,
)
from moduly.statistiky.jadro.hospitalizace import (
    METODA_DNU_HOSPITALIZACE_A,
    METODA_DNU_HOSPITALIZACE_B,
    VysledekHospitalizace,
    spocitat_hospitalizaci,
)
from moduly.statistiky.jadro.ltif import (
    METODIKA_LTIFR_A,
    METODIKA_LTIFR_B,
    METODIKA_LTISR_A,
    METODIKA_LTISR_B,
    UkazatelLtif,
    _jmenovatel_hodin,
    _ukazatel,
)
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    RocniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_DELKA_DPN,
    DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    ZakladniUkazatele,
    sestavit_vstupy_obdobi,
    spocitat_zakladni_ukazatele,
)
from moduly.statistiky.jadro.obdobi_dpn import (
    dny_dpn_pripadu,
    ma_zaznam_obdobi_dpn,
)
from moduly.statistiky.jadro.vypocet import klasifikovat_pracovni_uraz


METODA_DNU_DPN_A = "a"
METODA_DNU_DPN_B = "b"
_METODY_DNU = frozenset({METODA_DNU_DPN_A, METODA_DNU_DPN_B})
_METODY_HOSPITALIZACE = frozenset({METODA_DNU_HOSPITALIZACE_A, METODA_DNU_HOSPITALIZACE_B})
_ROZSAHY = frozenset(
    {
        ROZSAH_VSECHNY_DPN,
        ROZSAH_POUZE_UKONCENE_DPN,
        ROZSAH_POUZE_PROBIHAJICI_DPN,
    }
)

DUVOD_HISTORIE_NEUPOZNI_PRAVIDLO = (
    "Historický údaj bez intervalu neumožňuje uplatnit metodické pravidlo dnů DPN."
)
DUVOD_NELZE_VYLOUCIT_DEN_VZNIKU = (
    "Bez data vzniku úrazu nelze spolehlivě vyloučit den vzniku z dnů DPN."
)

_PARAMETRY = (
    "identifikator",
    "nazev",
    "popis",
    "koeficient_cetnosti",
    "koeficient_ltifr",
    "koeficient_ltisr",
    "minimalni_delka_dpn_ltifr",
    "zahrnout_smrtelne_do_ltifr",
    "minimalni_delka_dpn_soucet",
    "zahrnout_den_vzniku_urazu",
    "maximalni_delka_dpn",
    "metoda_dnu_dpn",
    "rozsah_dpn",
    "minimalni_delka_hospitalizace",
    "zahrnout_den_vzniku_hospitalizace",
    "metoda_dnu_hospitalizace",
)


@dataclass(frozen=True, slots=True)
class NeomezenaDelkaDpn:
    """Samostatné vyjádření, že délka DPN na jeden úraz nemá strop."""


NEOMEZENA_DELKA_DPN = NeomezenaDelkaDpn()


@dataclass(frozen=True, slots=True)
class OtiskStatistickehoProfilu:
    """Neměnný otisk parametrů skutečně použitých při výpočtu."""

    identifikator: str
    nazev: str
    koeficient_cetnosti: Decimal
    koeficient_ltifr: Decimal
    koeficient_ltisr: Decimal
    minimalni_delka_dpn_ltifr: int
    zahrnout_smrtelne_do_ltifr: bool
    minimalni_delka_dpn_soucet: int
    zahrnout_den_vzniku_urazu: bool
    maximalni_delka_dpn: int | NeomezenaDelkaDpn
    metoda_dnu_dpn: str
    rozsah_dpn: str
    minimalni_delka_hospitalizace: int
    zahrnout_den_vzniku_hospitalizace: bool
    metoda_dnu_hospitalizace: str


class StatistickyProfil:
    """Dynamický profil bez verzí. Změna se projeví až v dalším výpočtu.

    Další metodické parametry lze přidat jako nové pole s vlastní výchozí
    hodnotou. Vestavěný profil změnu odmítne.
    """

    __slots__ = _PARAMETRY + ("nemenny", "_hotovy")

    def __init__(
        self,
        identifikator: str,
        nazev: str,
        *,
        popis: str | None = None,
        koeficient_cetnosti: Decimal | int = 100,
        koeficient_ltifr: Decimal | int = 1_000_000,
        koeficient_ltisr: Decimal | int = 1_000_000,
        minimalni_delka_dpn_ltifr: int = 1,
        zahrnout_smrtelne_do_ltifr: bool = True,
        minimalni_delka_dpn_soucet: int = 1,
        zahrnout_den_vzniku_urazu: bool = True,
        maximalni_delka_dpn: int | NeomezenaDelkaDpn = NEOMEZENA_DELKA_DPN,
        metoda_dnu_dpn: str = METODA_DNU_DPN_A,
        rozsah_dpn: str = ROZSAH_VSECHNY_DPN,
        minimalni_delka_hospitalizace: int = 1,
        zahrnout_den_vzniku_hospitalizace: bool = True,
        metoda_dnu_hospitalizace: str = METODA_DNU_HOSPITALIZACE_A,
        nemenny: bool = False,
    ) -> None:
        object.__setattr__(self, "_hotovy", False)
        self._uloz(
            _overit_parametry(
                identifikator=identifikator,
                nazev=nazev,
                popis=popis,
                koeficient_cetnosti=koeficient_cetnosti,
                koeficient_ltifr=koeficient_ltifr,
                koeficient_ltisr=koeficient_ltisr,
                minimalni_delka_dpn_ltifr=minimalni_delka_dpn_ltifr,
                zahrnout_smrtelne_do_ltifr=zahrnout_smrtelne_do_ltifr,
                minimalni_delka_dpn_soucet=minimalni_delka_dpn_soucet,
                zahrnout_den_vzniku_urazu=zahrnout_den_vzniku_urazu,
                maximalni_delka_dpn=maximalni_delka_dpn,
                metoda_dnu_dpn=metoda_dnu_dpn,
                rozsah_dpn=rozsah_dpn,
                minimalni_delka_hospitalizace=minimalni_delka_hospitalizace,
                zahrnout_den_vzniku_hospitalizace=zahrnout_den_vzniku_hospitalizace,
                metoda_dnu_hospitalizace=metoda_dnu_hospitalizace,
            )
        )
        object.__setattr__(self, "nemenny", bool(nemenny))
        object.__setattr__(self, "_hotovy", True)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_hotovy", False):
            raise AttributeError("Parametry profilu se mění metodou zmenit.")
        object.__setattr__(self, name, value)

    def zmenit(self, **zmeny: object) -> None:
        """Změní parametry pro další výpočet. Už vzniklé výsledky nemění."""
        if self.nemenny:
            raise ValueError("Vestavěný profil Standardní statistika nelze měnit.")
        nezname = set(zmeny) - set(_PARAMETRY)
        if nezname:
            raise TypeError("Neznámý parametr statistického profilu.")
        stav = {nazev: getattr(self, nazev) for nazev in _PARAMETRY}
        stav.update(zmeny)
        self._uloz(_overit_parametry(**stav))

    def otisk(self) -> OtiskStatistickehoProfilu:
        return OtiskStatistickehoProfilu(
            identifikator=self.identifikator,
            nazev=self.nazev,
            koeficient_cetnosti=self.koeficient_cetnosti,
            koeficient_ltifr=self.koeficient_ltifr,
            koeficient_ltisr=self.koeficient_ltisr,
            minimalni_delka_dpn_ltifr=self.minimalni_delka_dpn_ltifr,
            zahrnout_smrtelne_do_ltifr=self.zahrnout_smrtelne_do_ltifr,
            minimalni_delka_dpn_soucet=self.minimalni_delka_dpn_soucet,
            zahrnout_den_vzniku_urazu=self.zahrnout_den_vzniku_urazu,
            maximalni_delka_dpn=self.maximalni_delka_dpn,
            metoda_dnu_dpn=self.metoda_dnu_dpn,
            rozsah_dpn=self.rozsah_dpn,
            minimalni_delka_hospitalizace=self.minimalni_delka_hospitalizace,
            zahrnout_den_vzniku_hospitalizace=self.zahrnout_den_vzniku_hospitalizace,
            metoda_dnu_hospitalizace=self.metoda_dnu_hospitalizace,
        )

    def _uloz(self, parametry: dict[str, object]) -> None:
        for nazev, hodnota in parametry.items():
            object.__setattr__(self, nazev, hodnota)


@dataclass(frozen=True, slots=True)
class VysledekPodleProfilu:
    """Výpočet podle jednoho předaného profilu a otisk použitých parametrů."""

    otisk: OtiskStatistickehoProfilu
    zakladni: ZakladniUkazatele
    ltifr: UkazatelLtif
    ltisr: UkazatelLtif
    metodicke_dny: VysledekPoctuDnu
    hospitalizace: VysledekHospitalizace


def spocitat_podle_profilu(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    vstupy: list[MesicniStatistickyVstup] | tuple[MesicniStatistickyVstup, ...],
    *,
    rozhodny_den: date,
    profil: StatistickyProfil,
    rocni_vstupy: list[RocniStatistickyVstup] | tuple[RocniStatistickyVstup, ...] = (),
) -> VysledekPodleProfilu:
    """Spočítá četnost, LTIFR a LTISR podle předaného profilu.

    Otisk se pořídí na začátku. Pozdější změna profilu tento výsledek nemění.
    Roční vstup se do měsíců nerozděluje.
    """
    if type(profil) is not StatistickyProfil:
        raise TypeError("Statistický profil musí být StatistickyProfil.")
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    otisk = profil.otisk()
    zakladni = spocitat_zakladni_ukazatele(
        urazy,
        obdobi,
        vstupy,
        rozhodny_den=rozhodny_den,
        koeficient=otisk.koeficient_cetnosti,
        rocni_vstupy=rocni_vstupy,
    )
    dny = _metodicke_dny(urazy, obdobi, rozhodny_den, otisk)
    jmenovatel, duvod_jmenovatele = _jmenovatel_hodin(
        sestavit_vstupy_obdobi(obdobi, vstupy, rocni_vstupy).odpracovane_hodiny
    )
    pocet, uplny, prubezny = _citatel_ltifr(urazy, obdobi, rozhodny_den, otisk)
    if prubezny:
        duvod_ltifr = DUVOD_PRUBEZNA_DPN
    elif not uplny:
        duvod_ltifr = _duvod_neuplneho_ltifr(urazy, obdobi, rozhodny_den, otisk)
    else:
        duvod_ltifr = None
    return VysledekPodleProfilu(
        otisk=otisk,
        zakladni=zakladni,
        ltifr=_ukazatel(
            pocet,
            uplny,
            prubezny,
            duvod_ltifr,
            jmenovatel,
            duvod_jmenovatele,
            _metodika_ltifr(otisk),
            otisk.koeficient_ltifr,
            None,
        ),
        ltisr=_ukazatel(
            dny.hodnota,
            dny.stav == STAV_UPLNY,
            dny.stav == STAV_PRUBEZNY,
            None if dny.stav == STAV_UPLNY else dny.duvod,
            jmenovatel,
            duvod_jmenovatele,
            METODIKA_LTISR_A if otisk.metoda_dnu_dpn == METODA_DNU_DPN_A else METODIKA_LTISR_B,
            otisk.koeficient_ltisr,
            otisk.rozsah_dpn,
            citatel_chybi=dny.stav == STAV_NEUPLNY and dny.hodnota is None,
        ),
        metodicke_dny=dny,
        hospitalizace=spocitat_hospitalizaci(
            urazy,
            obdobi,
            rozhodny_den=rozhodny_den,
            minimalni_delka=otisk.minimalni_delka_hospitalizace,
            zahrnout_den_vzniku=otisk.zahrnout_den_vzniku_hospitalizace,
            metoda=otisk.metoda_dnu_hospitalizace,
        ),
    )


def _metodicke_dny(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
) -> VysledekPoctuDnu:
    if _bez_metodickeho_orezu(otisk):
        dny = spocitat_dny_dpn(
            urazy,
            obdobi,
            rozhodny_den=rozhodny_den,
            rozsah=otisk.rozsah_dpn,
        )
        if otisk.metoda_dnu_dpn == METODA_DNU_DPN_A:
            vysledek = dny.ve_sledovanem_obdobi
        else:
            vysledek = dny.podle_vzniku_urazu
        return _doplnit_prubeznost_rozsahu(vysledek, urazy, obdobi, rozhodny_den, otisk)
    soucet = 0
    duvody: list[str] = []
    prubezny = False
    for uraz in urazy:
        if type(uraz) is not AnonymizovanyPracovniUraz:
            raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")
        cast, duvody_casti, rust = _metodicke_dny_urazu(uraz, obdobi, rozhodny_den, otisk)
        soucet += cast
        duvody.extend(duvody_casti)
        prubezny = prubezny or rust
    return _vysledek(soucet, duvody, prubezny)


def _metodicke_dny_urazu(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
) -> tuple[int, tuple[str, ...], bool]:
    klasifikace = klasifikovat_pracovni_uraz(uraz, obdobi, rozhodny_den=rozhodny_den)
    if _neplatny_interval(uraz) or _chybi_zacatek(uraz):
        return 0, (DUVOD_NEPLATNY_INTERVAL,), False
    if ma_zaznam_obdobi_dpn(uraz):
        return _dny_z_intervalu(uraz, obdobi, rozhodny_den, otisk, klasifikace.zapocten)
    potvrzene_bez = klasifikace.bez_dpn and not klasifikace.metodicky_nejednoznacny
    return _historie_s_profilem(uraz, rozhodny_den, otisk, potvrzene_bez, klasifikace.zapocten)


def _dny_z_intervalu(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
    ve_obdobi: bool,
) -> tuple[int, tuple[str, ...], bool]:
    if not otisk.zahrnout_den_vzniku_urazu and uraz.datum_vzniku is None:
        return 0, (DUVOD_NELZE_VYLOUCIT_DEN_VZNIKU,), False
    dny, probiha = _dny_k_rozhodnemu_dni(uraz, rozhodny_den, otisk)
    if dny is None:
        return 0, (DUVOD_NELZE_VYLOUCIT_DEN_VZNIKU,), False
    pocet = _prispevek_dnu(dny, probiha, obdobi, otisk, ve_obdobi)
    return pocet, (), _soucet_se_muze_zmenit(
        uraz,
        obdobi,
        rozhodny_den,
        otisk,
        ve_obdobi,
        pocet,
    )


def _historie_s_profilem(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
    potvrzene_bez: bool,
    ve_obdobi: bool,
) -> tuple[int, tuple[str, ...], bool]:
    historicka = _historicka_delka_bez_intervalu(uraz)
    if potvrzene_bez and not (historicka is not None and historicka > 0):
        return 0, (), False
    if historicka == 0 and _historicka_delka_je_pouzitelna(uraz):
        return 0, (), False
    if historicka is not None and historicka > 0 and not _historicka_delka_je_pouzitelna(uraz):
        if otisk.metoda_dnu_dpn == METODA_DNU_DPN_A:
            return 0, (DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI,), False
        return 0, (DUVOD_DELKA_BEZ_POTVRZENE_POUZITELNOSTI,), False
    if historicka is not None and historicka > 0 and _historicka_delka_je_pouzitelna(uraz):
        if not otisk.zahrnout_den_vzniku_urazu:
            return 0, (DUVOD_HISTORIE_NEUPOZNI_PRAVIDLO,), False
        if historicka < otisk.minimalni_delka_dpn_soucet:
            return 0, (), False
        if otisk.metoda_dnu_dpn == METODA_DNU_DPN_A:
            return 0, (DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI, DUVOD_NEZNAMY_STAV_HISTORICKE_DPN), False
        if not ve_obdobi or uraz.datum_vzniku is None or uraz.datum_vzniku > rozhodny_den:
            return 0, (), False
        if otisk.rozsah_dpn != ROZSAH_VSECHNY_DPN:
            return 0, (DUVOD_NEZNAMY_STAV_HISTORICKE_DPN,), False
        orez = _orez_delku(historicka, otisk.maximalni_delka_dpn)
        return orez, (DUVOD_NEZNAMY_STAV_HISTORICKE_DPN,), False
    if uraz.znama_delka_dpn is not None:
        return 0, (DUVOD_DELKA_BEZ_POTVRZENE_POUZITELNOSTI,), False
    return 0, (DUVOD_CHYBEJICI_UDAJE_DPN,), False


def _duvod_neuplneho_ltifr(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
) -> str:
    nejednoznacne = False
    delka_chybi = False
    for uraz in urazy:
        klasifikace = klasifikovat_pracovni_uraz(uraz, obdobi, rozhodny_den=rozhodny_den)
        if not klasifikace.zapocten:
            continue
        if klasifikace.metodicky_nejednoznacny or not klasifikace.dpn_urceno:
            nejednoznacne = True
        if (
            otisk.minimalni_delka_dpn_ltifr >= 4
            and not klasifikace.nad_tri_urceno
            and not klasifikace.metodicky_nejednoznacny
        ):
            delka_chybi = True
        elif (
            klasifikace.s_dpn
            and not ma_zaznam_obdobi_dpn(uraz)
            and uraz.znama_delka_dpn is None
            and not _historicky_priznak_rozhodne_ltifr(uraz, otisk)
            and not klasifikace.metodicky_nejednoznacny
        ):
            delka_chybi = True
    casti = []
    if nejednoznacne:
        casti.append(DUVOD_NEJEDNOZNACNA_KLASIFIKACE)
    if delka_chybi:
        casti.append(DUVOD_CHYBEJICI_DELKA_DPN)
    return " ".join(casti) if casti else DUVOD_NEJEDNOZNACNA_KLASIFIKACE


def _citatel_ltifr(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
) -> tuple[int, bool, bool]:
    pocet = 0
    uplny = True
    prubezny = False
    for uraz in urazy:
        if type(uraz) is not AnonymizovanyPracovniUraz:
            raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")
        klasifikace = klasifikovat_pracovni_uraz(uraz, obdobi, rozhodny_den=rozhodny_den)
        if not klasifikace.zapocten:
            continue
        if klasifikace.metodicky_nejednoznacny or not klasifikace.dpn_urceno:
            uplny = False
        if otisk.minimalni_delka_dpn_ltifr >= 4 and not klasifikace.nad_tri_urceno:
            uplny = False
        dpn, muze_splnit = _ltifr_splnuje_delku(uraz, klasifikace.s_dpn, rozhodny_den, otisk)
        if (
            klasifikace.s_dpn
            and not ma_zaznam_obdobi_dpn(uraz)
            and not dpn
            and not muze_splnit
            and not _historicky_priznak_rozhodne_ltifr(uraz, otisk)
            and (
                uraz.znama_delka_dpn is None
                or (
                    not otisk.zahrnout_den_vzniku_urazu
                    and uraz.datum_vzniku is None
                )
            )
        ):
            uplny = False
        smrtelny = otisk.zahrnout_smrtelne_do_ltifr and klasifikace.smrtelny
        if dpn or smrtelny:
            pocet += 1
        elif muze_splnit:
            prubezny = True
    # Neúplnost má přednost. Výchozí profil tak zachová označení nejednoznačných případů.
    if not uplny:
        prubezny = False
    return pocet, uplny, prubezny


def _ltifr_splnuje_delku(
    uraz: AnonymizovanyPracovniUraz,
    s_dpn: bool,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
) -> tuple[bool, bool]:
    """Vrátí, zda případ už splňuje minimum LTIFR a zda ho může splnit později.

    Při zahrnutém dni vzniku a minimu jeden den zůstává dosavadní příznak s DPN.
    Jinak se délka bere až po případném vyloučení dne vzniku a před stropem.
    """
    minimum = otisk.minimalni_delka_dpn_ltifr
    if otisk.zahrnout_den_vzniku_urazu and minimum == 1:
        return s_dpn, False
    if not ma_zaznam_obdobi_dpn(uraz):
        return _ltifr_z_historicke_delky(uraz, s_dpn, otisk)
    if _neplatny_interval(uraz) or _chybi_zacatek(uraz):
        return False, False
    if not otisk.zahrnout_den_vzniku_urazu and uraz.datum_vzniku is None:
        return False, False
    dny, probiha = _dny_k_rozhodnemu_dni(uraz, rozhodny_den, otisk)
    if dny is None:
        return False, False
    if len(dny) >= minimum:
        return True, False
    if not probiha:
        return False, False
    konec = _konec_probihajicich_obdobi(uraz, rozhodny_den)
    if konec is None:
        return False, True
    konecne = _dny_pripadu_s_profilem(uraz, konec, otisk)
    return False, konecne is not None and len(konecne) >= minimum


def _historicky_priznak_rozhodne_ltifr(
    uraz: AnonymizovanyPracovniUraz,
    otisk: OtiskStatistickehoProfilu,
) -> bool:
    """Příznak nad 3 dny rozhodne LTIFR jen tam, kde z něj plyne splnění minima."""
    if uraz.zdroj != ZDROJ_HISTORICKY or uraz.znama_delka_dpn is not None:
        return False
    if not otisk.zahrnout_den_vzniku_urazu:
        return False
    if uraz.dpn_delsi_nez_3 is True and otisk.minimalni_delka_dpn_ltifr <= 4:
        return True
    return uraz.dpn_delsi_nez_3 is False and otisk.minimalni_delka_dpn_ltifr >= 4


def _ltifr_z_historicke_delky(
    uraz: AnonymizovanyPracovniUraz,
    s_dpn: bool,
    otisk: OtiskStatistickehoProfilu,
) -> tuple[bool, bool]:
    """Porovná známou historickou délku s minimem LTIFR, pokud to pravidlo dovolí."""
    if not s_dpn or uraz.zdroj != ZDROJ_HISTORICKY:
        return False, False
    delka = uraz.znama_delka_dpn
    if not otisk.zahrnout_den_vzniku_urazu:
        return False, False
    if delka is None:
        if uraz.dpn_delsi_nez_3 is True and otisk.minimalni_delka_dpn_ltifr <= 4:
            return True, False
        return False, False
    return delka >= otisk.minimalni_delka_dpn_ltifr, False


def _doplnit_prubeznost_rozsahu(
    vysledek: VysledekPoctuDnu,
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
) -> VysledekPoctuDnu:
    """U rozsahu ukončených nebo probíhajících DPN doplní průběžnost podle možného konce.

    Součet dnů a dosavadní průběžnost metody A nebo B zůstávají. Neúplný výsledek
    se nemění. Rozsah všech DPN už průběžnost určil stávající výpočet.
    """
    if vysledek.stav != STAV_UPLNY or otisk.rozsah_dpn == ROZSAH_VSECHNY_DPN:
        return vysledek
    for uraz in urazy:
        if type(uraz) is not AnonymizovanyPracovniUraz:
            raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")
        if not ma_zaznam_obdobi_dpn(uraz) or _neplatny_interval(uraz) or _chybi_zacatek(uraz):
            continue
        klasifikace = klasifikovat_pracovni_uraz(uraz, obdobi, rozhodny_den=rozhodny_den)
        dny, probiha = _dny_k_rozhodnemu_dni(uraz, rozhodny_den, otisk)
        if dny is None:
            continue
        pocet = _prispevek_dnu(dny, probiha, obdobi, otisk, klasifikace.zapocten)
        if _soucet_se_muze_zmenit(uraz, obdobi, rozhodny_den, otisk, klasifikace.zapocten, pocet):
            return _vysledek(vysledek.hodnota or 0, [], True)
    return vysledek


def _dny_k_rozhodnemu_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
) -> tuple[list[date] | None, bool]:
    if not ma_zaznam_obdobi_dpn(uraz):
        return [], False
    probiha = _probiha_k_rozhodnemu_dni(uraz, rozhodny_den)
    if not probiha and not _ukoncena_k_rozhodnemu_dni(uraz, rozhodny_den):
        return [], False
    dny = _dny_pripadu_s_profilem(uraz, rozhodny_den, otisk)
    if dny is None:
        return None, probiha
    return dny, probiha


def _dny_od_do(
    zacatek: date,
    konec: date,
    datum_vzniku: date | None,
    otisk: OtiskStatistickehoProfilu,
) -> list[date] | None:
    if not otisk.zahrnout_den_vzniku_urazu and datum_vzniku is None:
        return None
    dny: list[date] = []
    den = zacatek
    while den <= konec:
        if otisk.zahrnout_den_vzniku_urazu or den != datum_vzniku:
            dny.append(den)
        den += timedelta(days=1)
    return dny


def _prispevek_dnu(
    dny: list[date],
    probiha: bool,
    obdobi: SledovaneObdobi,
    otisk: OtiskStatistickehoProfilu,
    ve_obdobi: bool,
) -> int:
    rozsah = otisk.rozsah_dpn
    if rozsah == ROZSAH_POUZE_UKONCENE_DPN and probiha:
        return 0
    if rozsah == ROZSAH_POUZE_PROBIHAJICI_DPN and not probiha:
        return 0
    if len(dny) < otisk.minimalni_delka_dpn_soucet:
        return 0
    zapoctene = _orez_od_prvniho_dne(dny, otisk.maximalni_delka_dpn)
    if otisk.metoda_dnu_dpn == METODA_DNU_DPN_A:
        return sum(1 for den in zapoctene if obdobi.obsahuje(den))
    if ve_obdobi:
        return len(zapoctene)
    return 0


def _soucet_se_muze_zmenit(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
    ve_obdobi: bool,
    aktualni: int,
) -> bool:
    """Rozliší, zda další trvání nebo ukončení DPN může změnit metodický součet."""
    if not ma_zaznam_obdobi_dpn(uraz) or not _probiha_k_rozhodnemu_dni(uraz, rozhodny_den):
        return False
    if not otisk.zahrnout_den_vzniku_urazu and uraz.datum_vzniku is None:
        return False
    if otisk.rozsah_dpn == ROZSAH_POUZE_PROBIHAJICI_DPN and aktualni != 0:
        return True
    if _konec_probihajicich_obdobi(uraz, rozhodny_den) is not None:
        return _znamy_konec_meni_soucet(uraz, obdobi, rozhodny_den, otisk, ve_obdobi, aktualni)
    return _neznamy_konec_meni_soucet(uraz, obdobi, rozhodny_den, otisk, ve_obdobi, aktualni)


def _znamy_konec_meni_soucet(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
    ve_obdobi: bool,
    aktualni: int,
) -> bool:
    konec = _konec_probihajicich_obdobi(uraz, rozhodny_den)
    if konec is None:
        return False
    if otisk.rozsah_dpn == ROZSAH_POUZE_PROBIHAJICI_DPN:
        posledni = konec - timedelta(days=1)
        if posledni <= rozhodny_den:
            return False
        return _prispevek_ke_dni(uraz, posledni, True, obdobi, otisk, ve_obdobi) != aktualni
    return _prispevek_ke_dni(uraz, konec, False, obdobi, otisk, ve_obdobi) != aktualni


def _neznamy_konec_meni_soucet(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
    ve_obdobi: bool,
    aktualni: int,
) -> bool:
    mezniky = [rozhodny_den + timedelta(days=1)]
    cile = [otisk.minimalni_delka_dpn_soucet]
    if type(otisk.maximalni_delka_dpn) is int:
        cile.append(otisk.maximalni_delka_dpn)
    for cil in cile:
        mezniky.append(_datum_dosazeni_delky(uraz, rozhodny_den, otisk, cil))
    if otisk.metoda_dnu_dpn == METODA_DNU_DPN_A and obdobi.konec > rozhodny_den:
        mezniky.append(obdobi.konec)
    for den in mezniky:
        if den <= rozhodny_den:
            continue
        if _prispevek_ke_dni(uraz, den, True, obdobi, otisk, ve_obdobi) != aktualni:
            return True
        if (
            otisk.rozsah_dpn != ROZSAH_VSECHNY_DPN
            and _prispevek_ke_dni(uraz, den, False, obdobi, otisk, ve_obdobi) != aktualni
        ):
            return True
    return False


def _prispevek_ke_dni(
    uraz: AnonymizovanyPracovniUraz,
    konec: date,
    probiha: bool,
    obdobi: SledovaneObdobi,
    otisk: OtiskStatistickehoProfilu,
    ve_obdobi: bool,
) -> int:
    if not ma_zaznam_obdobi_dpn(uraz):
        return 0
    dny = _dny_pripadu_s_profilem(uraz, konec, otisk)
    if dny is None:
        return 0
    return _prispevek_dnu(dny, probiha, obdobi, otisk, ve_obdobi)


def _dny_pripadu_s_profilem(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
) -> list[date] | None:
    if not otisk.zahrnout_den_vzniku_urazu and uraz.datum_vzniku is None:
        return None
    dny = dny_dpn_pripadu(uraz, rozhodny_den, otevrena_do=rozhodny_den)
    if dny is None:
        return None
    if otisk.zahrnout_den_vzniku_urazu or uraz.datum_vzniku is None:
        return list(dny)
    return [den for den in dny if den != uraz.datum_vzniku]


def _konec_uzavrenych_obdobi(uraz: AnonymizovanyPracovniUraz) -> date:
    konce = [
        obdobi.ukonceni
        for obdobi in uraz.dalsi_obdobi_dpn
        if obdobi.ukonceni is not None
    ]
    if uraz.dpn_do is not None:
        konce.append(uraz.dpn_do)
    if not konce:
        raise ValueError("Uzavřená období DPN nemají konec.")
    return max(konce)


def _konec_probihajicich_obdobi(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> date | None:
    konce: list[date] = []
    kandidati = []
    if uraz.dpn_od is not None or uraz.dpn_do is not None:
        kandidati.append((uraz.dpn_od, uraz.dpn_do))
    kandidati.extend((obdobi.zahajeni, obdobi.ukonceni) for obdobi in uraz.dalsi_obdobi_dpn)
    for zacatek, konec in kandidati:
        if zacatek is None or zacatek > rozhodny_den:
            continue
        if konec is None:
            return None
        if konec > rozhodny_den:
            konce.append(konec)
    if not konce:
        return None
    return max(konce)


def _datum_dosazeni_delky(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
    otisk: OtiskStatistickehoProfilu,
    cil: int,
) -> date:
    den = rozhodny_den
    for _ in range(3660):
        den += timedelta(days=1)
        dny = _dny_pripadu_s_profilem(uraz, den, otisk)
        if dny is not None and len(dny) >= cil:
            return den
    return den


def _orez_od_prvniho_dne(
    dny: list[date],
    limit: int | NeomezenaDelkaDpn,
) -> list[date]:
    if type(limit) is not int:
        return dny
    return dny[:limit]


def _orez_delku(delka: int, limit: int | NeomezenaDelkaDpn) -> int:
    if type(limit) is not int:
        return delka
    return delka if delka < limit else limit


def _bez_metodickeho_orezu(otisk: OtiskStatistickehoProfilu) -> bool:
    return (
        otisk.zahrnout_den_vzniku_urazu is True
        and otisk.minimalni_delka_dpn_soucet == 1
        and type(otisk.maximalni_delka_dpn) is NeomezenaDelkaDpn
    )


def _metodika_ltifr(otisk: OtiskStatistickehoProfilu) -> str:
    if otisk.minimalni_delka_dpn_ltifr == 1 and otisk.zahrnout_smrtelne_do_ltifr:
        return METODIKA_LTIFR_A
    if otisk.minimalni_delka_dpn_ltifr == 4 and otisk.zahrnout_smrtelne_do_ltifr:
        return METODIKA_LTIFR_B
    return "ltifr_profil"


def _overit_parametry(**parametry: object) -> dict[str, object]:
    identifikator = _text(parametry["identifikator"], "Identifikátor profilu")
    nazev = _text(parametry["nazev"], "Název profilu")
    popis = parametry["popis"]
    if popis is not None and type(popis) is not str:
        raise TypeError("Popis profilu musí být text.")
    return {
        "identifikator": identifikator,
        "nazev": nazev,
        "popis": popis,
        "koeficient_cetnosti": _koeficient(parametry["koeficient_cetnosti"], "Koeficient četnosti"),
        "koeficient_ltifr": _koeficient(parametry["koeficient_ltifr"], "Koeficient LTIFR"),
        "koeficient_ltisr": _koeficient(parametry["koeficient_ltisr"], "Koeficient LTISR"),
        "minimalni_delka_dpn_ltifr": _kladna_delka(
            parametry["minimalni_delka_dpn_ltifr"],
            "Minimální délka DPN pro LTIFR",
        ),
        "zahrnout_smrtelne_do_ltifr": _logicka(
            parametry["zahrnout_smrtelne_do_ltifr"],
            "Zahrnutí smrtelných úrazů",
        ),
        "minimalni_delka_dpn_soucet": _kladna_delka(
            parametry["minimalni_delka_dpn_soucet"],
            "Minimální délka DPN pro součet dnů",
        ),
        "zahrnout_den_vzniku_urazu": _logicka(
            parametry["zahrnout_den_vzniku_urazu"],
            "Zahrnutí dne vzniku úrazu",
        ),
        "maximalni_delka_dpn": _maximalni_delka(parametry["maximalni_delka_dpn"]),
        "metoda_dnu_dpn": _vyber(parametry["metoda_dnu_dpn"], _METODY_DNU, "Metoda výpočtu dnů DPN"),
        "rozsah_dpn": _vyber(parametry["rozsah_dpn"], _ROZSAHY, "Rozsah započítávaných DPN"),
        "minimalni_delka_hospitalizace": _kladna_delka(
            parametry["minimalni_delka_hospitalizace"],
            "Minimální délka hospitalizace",
        ),
        "zahrnout_den_vzniku_hospitalizace": _logicka(
            parametry["zahrnout_den_vzniku_hospitalizace"],
            "Zahrnutí dne vzniku do hospitalizace",
        ),
        "metoda_dnu_hospitalizace": _vyber(
            parametry["metoda_dnu_hospitalizace"],
            _METODY_HOSPITALIZACE,
            "Metoda výpočtu dnů hospitalizace",
        ),
    }


def _text(value: object, nazev: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{nazev} musí být neprázdný text.")
    return value.strip()


def _koeficient(value: object, nazev: str) -> Decimal:
    if type(value) is bool or type(value) not in (int, Decimal):
        raise TypeError(f"{nazev} musí být celé číslo nebo Decimal.")
    number = Decimal(value) if type(value) is int else value
    if not number.is_finite() or number <= 0:
        raise ValueError(f"{nazev} musí být kladný.")
    return number


def _kladna_delka(value: object, nazev: str) -> int:
    if type(value) is bool or type(value) is not int:
        raise TypeError(f"{nazev} musí být celé číslo.")
    if value < 1:
        raise ValueError(f"{nazev} musí být kladná.")
    return value


def _maximalni_delka(value: object) -> int | NeomezenaDelkaDpn:
    if isinstance(value, NeomezenaDelkaDpn):
        return NEOMEZENA_DELKA_DPN
    if type(value) is bool or type(value) is not int:
        raise TypeError("Maximální délka DPN musí být kladné celé číslo nebo neomezená.")
    if value < 1:
        raise ValueError("Maximální délka DPN musí být kladná.")
    return value


def _logicka(value: object, nazev: str) -> bool:
    if type(value) is not bool:
        raise TypeError(f"{nazev} musí být ano, nebo ne.")
    return value


def _vyber(value: object, povolene: frozenset[str], nazev: str) -> str:
    if type(value) is not str or value not in povolene:
        raise ValueError(f"{nazev} má neznámou hodnotu.")
    return value


STANDARDNI_STATISTIKA = StatistickyProfil(
    "standardni-statistika",
    "Standardní statistika",
    nemenny=True,
)
