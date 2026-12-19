"""Hospitalizace v důsledku pracovního úrazu.

Skutečný počet úrazů a skutečný počet dnů profil nemění. Metodický počet
úrazů i metodické dny vycházejí z téhož posouzení: den vzniku se případně
vyloučí a minimum rozhodne o zahrnutí úrazu. Metoda A nebo B pak určí jen dny.

Stejný kalendářní den se u jednoho úrazu započte jen jednou. Více hospitalizací
z něj nedělá víc úrazů. Druh závažného úrazu délku ani samotnou hospitalizaci
nepotvrzuje. Chybějící údaj není potvrzená absence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from moduly.statistiky.jadro.dny_dpn import (
    STAV_NEUPLNY,
    STAV_PRUBEZNY,
    STAV_UPLNY,
    VysledekPoctuDnu,
)
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    AnonymizovanyPracovniUraz,
    Hospitalizace,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.vypocet import uraz_patri_do_obdobi
METODA_DNU_HOSPITALIZACE_A = "a"
METODA_DNU_HOSPITALIZACE_B = "b"
_METODY = frozenset({METODA_DNU_HOSPITALIZACE_A, METODA_DNU_HOSPITALIZACE_B})


DUVOD_NEZNAMA_HOSPITALIZACE = "Stav hospitalizace není známý."
DUVOD_HOSPITALIZACE_BEZ_DELKY = "Potvrzená hospitalizace nemá údaj o dnech."
DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE = (
    "Neplatný nebo neúplný interval hospitalizace není započítán."
)
DUVOD_HISTORICKA_DELKA_HOSPITALIZACE_BEZ_ROZLOZENI = (
    "Historická délka hospitalizace bez intervalu nelze časově rozložit."
)
DUVOD_DELKA_HOSPITALIZACE_BEZ_POTVRZENI = (
    "Známá délka hospitalizace nemá potvrzenou použitelnost k rozhodnému dni."
)
DUVOD_NEZNAMY_STAV_HISTORICKE_HOSPITALIZACE = (
    "U historického záznamu nelze určit stav hospitalizace k rozhodnému dni."
)
DUVOD_VICENASOBNA_HISTORICKA_DELKA = (
    "Více historických délek hospitalizace bez intervalu nelze spolehlivě sečíst."
)
DUVOD_ROZPOR_HOSPITALIZACE = (
    "Potvrzená absence hospitalizace je v rozporu s uvedenou hospitalizací."
)
DUVOD_NELZE_VYLOUCIT_DEN_HOSPITALIZACE = (
    "Bez data vzniku úrazu nelze spolehlivě vyloučit den vzniku z dnů hospitalizace."
)
DUVOD_PRUBEZNA_HOSPITALIZACE = (
    "Výpočet zahrnuje hospitalizaci probíhající k rozhodnému dni."
)


@dataclass(frozen=True, slots=True)
class VysledekHospitalizace:
    """Skutečný a metodický počet úrazů s hospitalizací a oba součty dnů."""

    pocet_urazu: VysledekPoctuDnu
    metodicky_pocet_urazu: VysledekPoctuDnu
    skutecne_dny: VysledekPoctuDnu
    metodicke_dny: VysledekPoctuDnu


@dataclass(frozen=True, slots=True)
class _Cast:
    pocet: int
    metodicky_pocet: int
    skutecne: int
    metodicke: int
    duvody_poctu: tuple[str, ...]
    duvody_metodickeho_poctu: tuple[str, ...]
    duvody_skutecne: tuple[str, ...]
    duvody_metodicke: tuple[str, ...]
    prubezny_metodicky_pocet: bool
    prubezne_skutecne: bool
    prubezne_metodicke: bool


@dataclass(frozen=True, slots=True)
class _Metodika:
    dny: int
    prubezne: bool
    duvody: tuple[str, ...]
    pocet: int
    prubezny_pocet: bool
    duvody_poctu: tuple[str, ...]


def spocitat_hospitalizaci(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    minimalni_delka: int = 1,
    zahrnout_den_vzniku: bool = True,
    metoda: str = METODA_DNU_HOSPITALIZACE_A,
) -> VysledekHospitalizace:
    """Spočítá hospitalizaci k rozhodnému dni.

    Skutečný počet úrazů a skutečné dny nezávisí na metodě, minimu ani na
    vyloučení dne vzniku. Metodický počet úrazů používá totéž zahrnutí případu
    jako metodické dny.
    """
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    if type(minimalni_delka) is bool or type(minimalni_delka) is not int or minimalni_delka < 1:
        raise ValueError("Minimální délka hospitalizace musí být kladné celé číslo.")
    if type(zahrnout_den_vzniku) is not bool:
        raise TypeError("Zahrnutí dne vzniku do hospitalizace musí být ano, nebo ne.")
    if metoda not in _METODY:
        raise ValueError("Neznámá metoda výpočtu dnů hospitalizace.")

    pocet = 0
    metodicky_pocet = 0
    skutecne = 0
    metodicke = 0
    duvody_poctu: list[str] = []
    duvody_metodickeho_poctu: list[str] = []
    duvody_skutecne: list[str] = []
    duvody_metodicke: list[str] = []
    prubezny_metodicky_pocet = False
    prubezne_skutecne = False
    prubezne_metodicke = False
    for uraz in urazy:
        if type(uraz) is not AnonymizovanyPracovniUraz:
            raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")
        cast = _cast_urazu(
            uraz,
            obdobi,
            rozhodny_den,
            minimalni_delka,
            zahrnout_den_vzniku,
            metoda,
        )
        pocet += cast.pocet
        metodicky_pocet += cast.metodicky_pocet
        skutecne += cast.skutecne
        metodicke += cast.metodicke
        duvody_poctu.extend(cast.duvody_poctu)
        duvody_metodickeho_poctu.extend(cast.duvody_metodickeho_poctu)
        duvody_skutecne.extend(cast.duvody_skutecne)
        duvody_metodicke.extend(cast.duvody_metodicke)
        prubezny_metodicky_pocet = prubezny_metodicky_pocet or cast.prubezny_metodicky_pocet
        prubezne_skutecne = prubezne_skutecne or cast.prubezne_skutecne
        prubezne_metodicke = prubezne_metodicke or cast.prubezne_metodicke
    return VysledekHospitalizace(
        pocet_urazu=_vysledek(pocet, duvody_poctu, False),
        metodicky_pocet_urazu=_vysledek(
            metodicky_pocet,
            duvody_metodickeho_poctu,
            prubezny_metodicky_pocet,
        ),
        skutecne_dny=_vysledek(skutecne, duvody_skutecne, prubezne_skutecne),
        metodicke_dny=_vysledek(metodicke, duvody_metodicke, prubezne_metodicke),
    )


def _cast_urazu(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    minimum: int,
    zahrnout_den: bool,
    metoda: str,
) -> _Cast:
    zapocten = uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den)
    mnozina: set[date] = set()
    otevrene: list[tuple[date, date | None]] = []
    budouci = False
    duvody: list[str] = []
    kladne: list[int] = []
    for epizoda in uraz.hospitalizace:
        if epizoda.zahajeni is None and epizoda.ukonceni is None:
            delka, duvod = _historicka_epizoda(epizoda, uraz.zdroj)
            if duvod is not None:
                duvody.append(duvod)
            elif delka is not None and delka > 0:
                kladne.append(delka)
            continue
        if epizoda.zahajeni is None or (
            epizoda.ukonceni is not None and epizoda.ukonceni < epizoda.zahajeni
        ):
            duvody.append(DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE)
            continue
        if epizoda.zahajeni > rozhodny_den:
            budouci = True
            continue
        konec = rozhodny_den
        if epizoda.ukonceni is not None and epizoda.ukonceni <= rozhodny_den:
            konec = epizoda.ukonceni
        else:
            otevrene.append((epizoda.zahajeni, epizoda.ukonceni))
        mnozina.update(_dny_mezi(epizoda.zahajeni, konec))

    historicka: int | None = None
    existence = bool(mnozina) or bool(kladne)
    if len(kladne) > 1 or (kladne and mnozina):
        duvody.append(DUVOD_VICENASOBNA_HISTORICKA_DELKA)
    elif len(kladne) == 1 and not mnozina:
        historicka = kladne[0]

    rozpor = uraz.stav_hospitalizace == STAV_HOSPITALIZACE_NE and (
        existence or budouci or DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE in duvody
    )
    if rozpor:
        duvody.append(DUVOD_ROZPOR_HOSPITALIZACE)
    if (
        uraz.stav_hospitalizace == STAV_HOSPITALIZACE_ANO
        and not existence
        and not budouci
        and DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE not in duvody
        and DUVOD_DELKA_HOSPITALIZACE_BEZ_POTVRZENI not in duvody
    ):
        duvody.append(DUVOD_HOSPITALIZACE_BEZ_DELKY)
    neznamy = (
        uraz.stav_hospitalizace is None
        and not existence
        and not budouci
        and not duvody
    )

    duvody_poctu: list[str] = []
    if zapocten and (rozpor or neznamy or _duvod_brani_poctu(duvody, existence)):
        duvody_poctu.extend(_duvody_poctu(duvody, neznamy, rozpor))
    pocet = 1 if zapocten and existence and not rozpor else 0

    skutecne, prubezne_skutecne, duvody_skutecne = _skutecne_dny(
        mnozina,
        historicka,
        otevrene,
        obdobi,
        rozhodny_den,
        duvody,
        neznamy and zapocten,
    )
    metodika = _metodicke_dny(
        uraz,
        mnozina,
        historicka,
        otevrene,
        obdobi,
        rozhodny_den,
        zapocten,
        minimum,
        zahrnout_den,
        metoda,
        duvody,
        neznamy and zapocten,
    )
    return _Cast(
        pocet=pocet,
        metodicky_pocet=metodika.pocet,
        skutecne=skutecne,
        metodicke=metodika.dny,
        duvody_poctu=tuple(dict.fromkeys(duvody_poctu)),
        duvody_metodickeho_poctu=metodika.duvody_poctu,
        duvody_skutecne=tuple(dict.fromkeys(duvody_skutecne)),
        duvody_metodicke=metodika.duvody,
        prubezny_metodicky_pocet=metodika.prubezny_pocet,
        prubezne_skutecne=prubezne_skutecne,
        prubezne_metodicke=metodika.prubezne,
    )


def _historicka_epizoda(epizoda: Hospitalizace, zdroj: str | None) -> tuple[int | None, str | None]:
    if epizoda.znama_delka is None:
        return None, None
    if zdroj != ZDROJ_HISTORICKY or epizoda.znama_delka_plati_k_rozhodnemu_dni is not True:
        return None, DUVOD_DELKA_HOSPITALIZACE_BEZ_POTVRZENI
    return epizoda.znama_delka, None


def _duvod_brani_poctu(duvody: list[str], existence: bool) -> bool:
    if existence:
        return DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE in duvody
    return bool(duvody)


def _duvody_poctu(duvody: list[str], neznamy: bool, rozpor: bool) -> list[str]:
    vyber = [
        duvod
        for duvod in duvody
        if duvod
        in (
            DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE,
            DUVOD_DELKA_HOSPITALIZACE_BEZ_POTVRZENI,
            DUVOD_HOSPITALIZACE_BEZ_DELKY,
            DUVOD_ROZPOR_HOSPITALIZACE,
            DUVOD_VICENASOBNA_HISTORICKA_DELKA,
        )
    ]
    if neznamy:
        vyber.append(DUVOD_NEZNAMA_HOSPITALIZACE)
    if rozpor and DUVOD_ROZPOR_HOSPITALIZACE not in vyber:
        vyber.append(DUVOD_ROZPOR_HOSPITALIZACE)
    return vyber


def _skutecne_dny(
    mnozina: set[date],
    historicka: int | None,
    otevrene: list[tuple[date, date | None]],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    duvody: list[str],
    neznamy: bool,
) -> tuple[int, bool, list[str]]:
    vysledne = [duvod for duvod in duvody if duvod != DUVOD_HOSPITALIZACE_BEZ_DELKY or not mnozina]
    if historicka is not None:
        vysledne.append(DUVOD_HISTORICKA_DELKA_HOSPITALIZACE_BEZ_ROZLOZENI)
    if neznamy:
        vysledne.append(DUVOD_NEZNAMA_HOSPITALIZACE)
    dny = sum(1 for den in mnozina if obdobi.obsahuje(den))
    return dny, _otevrene_mohou_rust(otevrene, obdobi, rozhodny_den), vysledne


def _metodicke_dny(
    uraz: AnonymizovanyPracovniUraz,
    mnozina: set[date],
    historicka: int | None,
    otevrene: list[tuple[date, date | None]],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    zapocten: bool,
    minimum: int,
    zahrnout_den: bool,
    metoda: str,
    duvody: list[str],
    neznamy: bool,
) -> _Metodika:
    vysledne = list(duvody)
    if neznamy:
        vysledne.append(DUVOD_NEZNAMA_HOSPITALIZACE)
    if historicka is not None and not mnozina:
        return _metodicka_historie(
            uraz,
            historicka,
            zapocten,
            rozhodny_den,
            minimum,
            zahrnout_den,
            metoda,
            vysledne,
        )
    if not zahrnout_den and uraz.datum_vzniku is None and (mnozina or otevrene):
        vysledne.append(DUVOD_NELZE_VYLOUCIT_DEN_HOSPITALIZACE)
        return _metodika(0, False, vysledne, 0, False, zapocten)
    upravene = set(mnozina)
    if not zahrnout_den and uraz.datum_vzniku is not None:
        upravene.discard(uraz.datum_vzniku)
    if len(upravene) < minimum:
        return _metodika(
            0,
            _pod_minimem(
                otevrene,
                mnozina,
                obdobi,
                rozhodny_den,
                uraz.datum_vzniku,
                zahrnout_den,
                minimum,
                metoda,
                zapocten,
            ),
            vysledne,
            0,
            _delka_muze_splnit_minimum(
                otevrene,
                mnozina,
                uraz.datum_vzniku,
                zahrnout_den,
                minimum,
                zapocten,
            ),
            zapocten,
        )
    if metoda == METODA_DNU_HOSPITALIZACE_A:
        return _metodika(
            sum(1 for den in upravene if obdobi.obsahuje(den)),
            _otevrene_mohou_rust(otevrene, obdobi, rozhodny_den),
            vysledne,
            1 if zapocten else 0,
            False,
            zapocten,
        )
    return _metodika(
        len(upravene) if zapocten else 0,
        bool(otevrene) and zapocten,
        vysledne,
        1 if zapocten else 0,
        False,
        zapocten,
    )


def _metodicka_historie(
    uraz: AnonymizovanyPracovniUraz,
    delka: int,
    zapocten: bool,
    rozhodny_den: date,
    minimum: int,
    zahrnout_den: bool,
    metoda: str,
    duvody: list[str],
) -> _Metodika:
    if not zahrnout_den:
        duvody.append(DUVOD_NELZE_VYLOUCIT_DEN_HOSPITALIZACE)
        return _metodika(0, False, duvody, 0, False, zapocten)
    if delka < minimum:
        return _metodika(0, False, duvody, 0, False, zapocten)
    pocet = 1 if zapocten and uraz.datum_vzniku is not None and uraz.datum_vzniku <= rozhodny_den else 0
    if metoda == METODA_DNU_HOSPITALIZACE_A:
        duvody.append(DUVOD_HISTORICKA_DELKA_HOSPITALIZACE_BEZ_ROZLOZENI)
        duvody.append(DUVOD_NEZNAMY_STAV_HISTORICKE_HOSPITALIZACE)
        return _metodika(0, False, duvody, pocet, False, zapocten)
    if pocet == 0:
        return _metodika(0, False, duvody, 0, False, zapocten)
    duvody.append(DUVOD_NEZNAMY_STAV_HISTORICKE_HOSPITALIZACE)
    return _metodika(delka, False, duvody, pocet, False, zapocten)


def _metodika(
    dny: int,
    prubezne: bool,
    duvody: list[str],
    pocet: int,
    prubezny_pocet: bool,
    zapocten: bool,
) -> _Metodika:
    jedinecne = tuple(dict.fromkeys(duvody))
    return _Metodika(
        dny=dny,
        prubezne=prubezne,
        duvody=jedinecne,
        pocet=pocet,
        prubezny_pocet=prubezny_pocet,
        duvody_poctu=_duvody_metodickeho_poctu(jedinecne) if zapocten else (),
    )


_DUVODY_METODICKEHO_POCTU = frozenset(
    {
        DUVOD_NEZNAMA_HOSPITALIZACE,
        DUVOD_HOSPITALIZACE_BEZ_DELKY,
        DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE,
        DUVOD_DELKA_HOSPITALIZACE_BEZ_POTVRZENI,
        DUVOD_VICENASOBNA_HISTORICKA_DELKA,
        DUVOD_ROZPOR_HOSPITALIZACE,
        DUVOD_NELZE_VYLOUCIT_DEN_HOSPITALIZACE,
    }
)


def _duvody_metodickeho_poctu(duvody: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(duvod for duvod in duvody if duvod in _DUVODY_METODICKEHO_POCTU)


def _delka_muze_splnit_minimum(
    otevrene: list[tuple[date, date | None]],
    aktualni: set[date],
    datum_vzniku: date | None,
    zahrnout_den: bool,
    minimum: int,
    zapocten: bool,
) -> bool:
    if not zapocten:
        return False
    neomezeny, dny = _dny_po_znamem_konci(otevrene, aktualni, datum_vzniku, zahrnout_den)
    if not otevrene:
        return False
    if neomezeny:
        return True
    return len(dny) >= minimum


def _dny_po_znamem_konci(
    otevrene: list[tuple[date, date | None]],
    aktualni: set[date],
    datum_vzniku: date | None,
    zahrnout_den: bool,
) -> tuple[bool, set[date]]:
    neomezeny = any(ukonceni is None for _, ukonceni in otevrene)
    dny = set(aktualni)
    for zahajeni, ukonceni in otevrene:
        if ukonceni is None or ukonceni < zahajeni:
            continue
        dny.update(_dny_mezi(zahajeni, ukonceni))
    if not zahrnout_den and datum_vzniku is not None:
        dny.discard(datum_vzniku)
    return neomezeny, dny


def _pod_minimem(
    otevrene: list[tuple[date, date | None]],
    aktualni: set[date],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    datum_vzniku: date | None,
    zahrnout_den: bool,
    minimum: int,
    metoda: str,
    zapocten: bool,
) -> bool:
    if not otevrene:
        return False
    if any(ukonceni is None for _, ukonceni in otevrene):
        if metoda == METODA_DNU_HOSPITALIZACE_B:
            return zapocten
        dny = {den for den in aktualni if obdobi.obsahuje(den)}
        for zahajeni, ukonceni in otevrene:
            konec = obdobi.konec if ukonceni is None else min(ukonceni, obdobi.konec)
            start = zahajeni if zahajeni > rozhodny_den else rozhodny_den + timedelta(days=1)
            if start <= konec:
                dny.update(den for den in _dny_mezi(start, konec) if obdobi.obsahuje(den))
        if not zahrnout_den and datum_vzniku is not None:
            dny.discard(datum_vzniku)
        return bool(dny)
    _, dny = _dny_po_znamem_konci(otevrene, aktualni, datum_vzniku, zahrnout_den)
    if len(dny) < minimum:
        return False
    if metoda == METODA_DNU_HOSPITALIZACE_A:
        return any(obdobi.obsahuje(den) for den in dny)
    return zapocten


def _otevrene_mohou_rust(
    otevrene: list[tuple[date, date | None]],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> bool:
    prvni = rozhodny_den + timedelta(days=1)
    if prvni < obdobi.zacatek:
        prvni = obdobi.zacatek
    for zahajeni, ukonceni in otevrene:
        if ukonceni is None:
            posledni = obdobi.konec
        else:
            posledni = ukonceni if ukonceni < obdobi.konec else obdobi.konec
        if zahajeni <= posledni and prvni <= posledni:
            return True
    return False


def _dny_mezi(zacatek: date, konec: date) -> set[date]:
    dny: set[date] = set()
    den = zacatek
    while den <= konec:
        dny.add(den)
        den += timedelta(days=1)
    return dny


def _vysledek(hodnota: int, duvody: list[str], prubezny: bool) -> VysledekPoctuDnu:
    if duvody:
        return VysledekPoctuDnu(
            hodnota=hodnota,
            stav=STAV_NEUPLNY,
            duvod=" ".join(dict.fromkeys(duvody)),
        )
    if prubezny:
        return VysledekPoctuDnu(
            hodnota=hodnota,
            stav=STAV_PRUBEZNY,
            duvod=DUVOD_PRUBEZNA_HOSPITALIZACE,
        )
    return VysledekPoctuDnu(hodnota=hodnota, stav=STAV_UPLNY, duvod=None)
