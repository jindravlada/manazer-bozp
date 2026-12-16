"""Dny pracovní neschopnosti a odstup od posledního úrazu.

Výpočty nemají strop délky DPN, nevynechávají den vzniku úrazu a nestanovují
minimální délku absence. Ta zůstávají pro pozdější uživatelská pravidla.
Profily, LTIFR a LTISR se zde nepočítají.

Rozsah započítávaných DPN mění jen tyto denní součty. Počty úrazů, četnost
a odstup od posledního úrazu na něj nenavazují.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    AnonymizovanyPracovniUraz,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.vypocet import klasifikovat_pracovni_uraz


STAV_UPLNY = "uplny"
STAV_NEUPLNY = "neuplny"
STAV_PRUBEZNY = "prubezny"
STAV_NEDOSTUPNY = "nedostupny"

ROZSAH_VSECHNY_DPN = "vsechny_dpn"
ROZSAH_POUZE_UKONCENE_DPN = "pouze_ukoncene_dpn"
ROZSAH_POUZE_PROBIHAJICI_DPN = "pouze_probihajici_dpn"
_ROZSAHY_DPN = frozenset(
    {
        ROZSAH_VSECHNY_DPN,
        ROZSAH_POUZE_UKONCENE_DPN,
        ROZSAH_POUZE_PROBIHAJICI_DPN,
    }
)

DUVOD_PRUBEZNA_DPN = "Výpočet zahrnuje DPN probíhající k rozhodnému dni."
DUVOD_NEPLATNY_INTERVAL = "Neplatný nebo neúplný interval DPN není započítán."
DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI = (
    "Historická délka DPN bez intervalu nelze časově rozložit."
)
DUVOD_CHYBEJICI_UDAJE_DPN = "Chybí údaje pro započítání dnů DPN."
DUVOD_DELKA_BEZ_POTVRZENE_POUZITELNOSTI = (
    "Známá délka DPN nemá potvrzenou použitelnost k rozhodnému dni."
)
DUVOD_NEZNAMY_STAV_HISTORICKE_DPN = (
    "U historického záznamu nelze určit stav DPN k rozhodnému dni."
)
DUVOD_NELZE_POSLEDNI_URAZ = "Poslední pracovní úraz nelze spolehlivě určit."
DUVOD_NELZE_POSLEDNI_URAZ_S_DPN = (
    "Poslední pracovní úraz s DPN nelze spolehlivě určit."
)
DUVOD_NEPOTVRZENA_UPLNOST_EVIDENCE = (
    "Úplnost evidence od posledního pracovního úrazu do rozhodného dne není potvrzena."
)
DUVOD_NEPOTVRZENA_UPLNOST_EVIDENCE_S_DPN = (
    "Úplnost evidence od posledního pracovního úrazu s DPN "
    "do rozhodného dne není potvrzena."
)


@dataclass(frozen=True, slots=True)
class VysledekPoctuDnu:
    """Počet dnů se stavem úplný, neúplný, průběžný nebo nedostupný.

    Nedostupný výsledek nemá hodnotu. Neúplný má jen dny, které šlo
    spolehlivě započítat, a chybějící údaj nenahrazuje nulou navíc.
    """

    hodnota: int | None
    stav: str
    duvod: str | None


@dataclass(frozen=True, slots=True)
class DnyDpn:
    """Metoda A podle průniku s obdobím a metoda B podle data vzniku.

    ``rozsah`` je zvolený režim započítávaných DPN.
    """

    ve_sledovanem_obdobi: VysledekPoctuDnu
    podle_vzniku_urazu: VysledekPoctuDnu
    rozsah: str


@dataclass(frozen=True, slots=True)
class DnyOdPoslednihoUrazu:
    """Odstup od posledního úrazu nezávisle na statistickém období.

    Datum evidence říká, odkdy je příslušná historie potvrzena jako úplná
    až do rozhodného dne. None znamená, že úplnost potvrzena není.
    """

    od_posledniho_urazu: VysledekPoctuDnu
    od_posledniho_urazu_s_dpn: VysledekPoctuDnu
    evidence_posledniho_urazu_od: date | None
    evidence_posledniho_urazu_s_dpn_od: date | None


def spocitat_dny_dpn(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    rozsah: str = ROZSAH_VSECHNY_DPN,
) -> DnyDpn:
    """Spočítá dny DPN metodou A i B k předanému rozhodnému dni.

    Výchozí rozsah zahrnuje ukončené i probíhající DPN. Probíhající se
    započítají nejvýše do rozhodného dne.
    """
    _zkontrolovat_obdobi(obdobi, rozhodny_den)
    if rozsah not in _ROZSAHY_DPN:
        raise ValueError("Neznámý rozsah započítávaných DPN.")
    dny_a = 0
    dny_b = 0
    duvody_a: list[str] = []
    duvody_b: list[str] = []
    prubezna_a = False
    prubezna_b = False

    for uraz in urazy:
        if type(uraz) is not AnonymizovanyPracovniUraz:
            raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")
        klasifikace = klasifikovat_pracovni_uraz(
            uraz,
            obdobi,
            rozhodny_den=rozhodny_den,
        )
        potvrzene_bez = klasifikace.bez_dpn and not klasifikace.metodicky_nejednoznacny
        cast_a, duvody_casti_a, rust_a = _dny_ve_obdobi(
            uraz,
            obdobi,
            rozhodny_den,
            potvrzene_bez,
            rozsah,
        )
        cast_b, duvody_casti_b, probiha_b = _dny_podle_vzniku(
            uraz,
            klasifikace.zapocten,
            klasifikace.delka_dpn_k_rozhodnemu_dni,
            potvrzene_bez,
            rozhodny_den,
            rozsah,
        )
        dny_a += cast_a
        dny_b += cast_b
        duvody_a.extend(duvody_casti_a)
        duvody_b.extend(duvody_casti_b)
        prubezna_a = prubezna_a or rust_a
        prubezna_b = prubezna_b or probiha_b

    return DnyDpn(
        ve_sledovanem_obdobi=_vysledek(dny_a, duvody_a, prubezna_a),
        podle_vzniku_urazu=_vysledek(dny_b, duvody_b, prubezna_b),
        rozsah=rozsah,
    )


def spocitat_dny_od_posledniho_urazu(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    *,
    rozhodny_den: date,
    obdobi_pro_klasifikaci: SledovaneObdobi | None = None,
    evidence_posledniho_urazu_od: date | None = None,
    evidence_posledniho_urazu_s_dpn_od: date | None = None,
) -> DnyOdPoslednihoUrazu:
    """Spočítá odstup od posledního úrazu a od posledního úrazu s DPN.

    Období slouží jen klasifikaci DPN. Samotný odstup se jím neomezuje.
    Datum evidence potvrzuje úplnost příslušných úrazů od tohoto dne včetně
    do rozhodného dne. Bez něj se ukazatel nepokládá za dostupný.
    Starší mezera před potvrzeným úsekem výpočet sama nezastaví.
    """
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    _volitelne_datum_evidence(
        evidence_posledniho_urazu_od,
        "Začátek úplné evidence úrazů",
    )
    _volitelne_datum_evidence(
        evidence_posledniho_urazu_s_dpn_od,
        "Začátek úplné evidence úrazů s DPN",
    )
    obdobi = obdobi_pro_klasifikaci or SledovaneObdobi(rozhodny_den, rozhodny_den)
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if any(type(uraz) is not AnonymizovanyPracovniUraz for uraz in urazy):
        raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")

    return DnyOdPoslednihoUrazu(
        od_posledniho_urazu=_odstup_od_posledniho_urazu(
            urazy,
            rozhodny_den,
            evidence_posledniho_urazu_od,
        ),
        od_posledniho_urazu_s_dpn=_odstup_od_posledniho_urazu_s_dpn(
            urazy,
            obdobi,
            rozhodny_den,
            evidence_posledniho_urazu_s_dpn_od,
        ),
        evidence_posledniho_urazu_od=evidence_posledniho_urazu_od,
        evidence_posledniho_urazu_s_dpn_od=evidence_posledniho_urazu_s_dpn_od,
    )


def _dny_ve_obdobi(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    potvrzene_bez: bool,
    rozsah: str,
) -> tuple[int, tuple[str, ...], bool]:
    if _neplatny_interval(uraz) or _chybi_zacatek(uraz):
        return 0, (DUVOD_NEPLATNY_INTERVAL,), False
    if uraz.dpn_od is not None:
        if not _patri_do_rozsahu(uraz, rozhodny_den, rozsah):
            return 0, (), False
        konec = rozhodny_den if _probiha_k_rozhodnemu_dni(uraz, rozhodny_den) else uraz.dpn_do
        if konec is None:
            return 0, (DUVOD_CHYBEJICI_UDAJE_DPN,), False
        return (
            _prunik(uraz.dpn_od, konec, obdobi),
            (),
            _pocet_ve_obdobi_muze_rust(uraz, obdobi, rozhodny_den),
        )
    return _historie_nebo_chybejici(uraz, potvrzene_bez, rozsah, metoda_a=True)


def _dny_podle_vzniku(
    uraz: AnonymizovanyPracovniUraz,
    ve_obdobi: bool,
    delka_k_dni: int | None,
    potvrzene_bez: bool,
    rozhodny_den: date,
    rozsah: str,
) -> tuple[int, tuple[str, ...], bool]:
    if not ve_obdobi:
        return 0, (), False
    if _neplatny_interval(uraz) or _chybi_zacatek(uraz):
        return 0, (DUVOD_NEPLATNY_INTERVAL,), False
    if uraz.dpn_od is not None:
        if not _patri_do_rozsahu(uraz, rozhodny_den, rozsah):
            return 0, (), False
        if delka_k_dni is None:
            return 0, (DUVOD_CHYBEJICI_UDAJE_DPN,), False
        return delka_k_dni, (), _probiha_k_rozhodnemu_dni(uraz, rozhodny_den)
    return _historie_nebo_chybejici(
        uraz,
        potvrzene_bez,
        rozsah,
        metoda_a=False,
        rozhodny_den=rozhodny_den,
    )


def _historie_nebo_chybejici(
    uraz: AnonymizovanyPracovniUraz,
    potvrzene_bez: bool,
    rozsah: str,
    *,
    metoda_a: bool,
    rozhodny_den: date | None = None,
) -> tuple[int, tuple[str, ...], bool]:
    if potvrzene_bez and not _kladna_znama_delka(uraz):
        return 0, (), False
    historicka = _historicka_delka_bez_intervalu(uraz)
    if historicka == 0 and _historicka_delka_je_pouzitelna(uraz):
        return 0, (), False
    if historicka is not None and historicka > 0 and not _historicka_delka_je_pouzitelna(uraz):
        if metoda_a:
            return 0, (DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI,), False
        return 0, (DUVOD_DELKA_BEZ_POTVRZENE_POUZITELNOSTI,), False
    if historicka is not None and historicka > 0 and _historicka_delka_je_pouzitelna(uraz):
        return _historicka_delka_s_neznamym_stavem(
            uraz,
            historicka,
            rozsah,
            metoda_a=metoda_a,
            rozhodny_den=rozhodny_den,
        )
    if uraz.znama_delka_dpn is not None:
        return 0, (DUVOD_DELKA_BEZ_POTVRZENE_POUZITELNOSTI,), False
    return 0, (DUVOD_CHYBEJICI_UDAJE_DPN,), False


def _historicka_delka_s_neznamym_stavem(
    uraz: AnonymizovanyPracovniUraz,
    delka: int,
    rozsah: str,
    *,
    metoda_a: bool,
    rozhodny_den: date | None,
) -> tuple[int, tuple[str, ...], bool]:
    """Délka bez intervalu nemá zjistitelný stav ukončení.

    Do všech DPN se u metody B dny započtou, výsledek ale zůstane neúplný.
    Do režimu jen ukončených nebo jen probíhajících se nepřiřadí.
    Metoda A je neumí rozložit v čase.
    """
    if metoda_a:
        return 0, (DUVOD_HISTORICKA_DELKA_BEZ_ROZLOZENI, DUVOD_NEZNAMY_STAV_HISTORICKE_DPN), False
    if uraz.datum_vzniku is None or rozhodny_den is None or uraz.datum_vzniku > rozhodny_den:
        return 0, (), False
    if rozsah == ROZSAH_VSECHNY_DPN:
        return delka, (DUVOD_NEZNAMY_STAV_HISTORICKE_DPN,), False
    return 0, (DUVOD_NEZNAMY_STAV_HISTORICKE_DPN,), False


def _kladna_znama_delka(uraz: AnonymizovanyPracovniUraz) -> bool:
    return uraz.znama_delka_dpn is not None and uraz.znama_delka_dpn > 0


def _historicka_delka_bez_intervalu(uraz: AnonymizovanyPracovniUraz) -> int | None:
    if uraz.zdroj != ZDROJ_HISTORICKY:
        return None
    if uraz.dpn_od is not None or uraz.dpn_do is not None:
        return None
    return uraz.znama_delka_dpn


def _historicka_delka_je_pouzitelna(uraz: AnonymizovanyPracovniUraz) -> bool:
    return (
        _historicka_delka_bez_intervalu(uraz) is not None
        and uraz.znama_delka_dpn_plati_k_rozhodnemu_dni is True
    )


def _neplatny_interval(uraz: AnonymizovanyPracovniUraz) -> bool:
    return (
        uraz.dpn_od is not None
        and uraz.dpn_do is not None
        and uraz.dpn_do < uraz.dpn_od
    )


def _chybi_zacatek(uraz: AnonymizovanyPracovniUraz) -> bool:
    return uraz.dpn_od is None and uraz.dpn_do is not None


def _ukoncena_k_rozhodnemu_dni(uraz: AnonymizovanyPracovniUraz, rozhodny_den: date) -> bool:
    """Stejné pravidlo jako u průměrné délky ukončené DPN."""
    return (
        uraz.dpn_od is not None
        and uraz.dpn_do is not None
        and uraz.dpn_od <= uraz.dpn_do <= rozhodny_den
    )


def _probiha_k_rozhodnemu_dni(uraz: AnonymizovanyPracovniUraz, rozhodny_den: date) -> bool:
    """Stejné pravidlo jako u počtu probíhající DPN v základních ukazatelích."""
    if uraz.dpn_od is None or uraz.dpn_od > rozhodny_den:
        return False
    if uraz.dpn_do is None:
        return True
    if uraz.dpn_do < uraz.dpn_od:
        return False
    return uraz.dpn_do > rozhodny_den


def _patri_do_rozsahu(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
    rozsah: str,
) -> bool:
    ukoncena = _ukoncena_k_rozhodnemu_dni(uraz, rozhodny_den)
    probiha = _probiha_k_rozhodnemu_dni(uraz, rozhodny_den)
    if rozsah == ROZSAH_VSECHNY_DPN:
        return ukoncena or probiha
    if rozsah == ROZSAH_POUZE_UKONCENE_DPN:
        return ukoncena
    return probiha


def _pocet_ve_obdobi_muze_rust(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> bool:
    """Metoda A je průběžná jen tehdy, když ve sledovaném období mohou přibýt dny."""
    if not _probiha_k_rozhodnemu_dni(uraz, rozhodny_den) or uraz.dpn_od is None:
        return False
    prvni = rozhodny_den + timedelta(days=1)
    if prvni < obdobi.zacatek:
        prvni = obdobi.zacatek
    if uraz.dpn_do is None:
        posledni = obdobi.konec
    else:
        posledni = uraz.dpn_do if uraz.dpn_do < obdobi.konec else obdobi.konec
    return prvni <= posledni


def _prunik(zacatek: date, konec: date, obdobi: SledovaneObdobi) -> int:
    od = zacatek if zacatek > obdobi.zacatek else obdobi.zacatek
    do = konec if konec < obdobi.konec else obdobi.konec
    if od > do:
        return 0
    return (do - od).days + 1


def _odstup_od_posledniho_urazu(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    rozhodny_den: date,
    evidence_od: date | None,
) -> VysledekPoctuDnu:
    if not _evidence_kryje_rozhodny_den(evidence_od, rozhodny_den):
        return _nedostupny(DUVOD_NEPOTVRZENA_UPLNOST_EVIDENCE)
    if any(uraz.datum_vzniku is None for uraz in urazy):
        return _nedostupny(DUVOD_NELZE_POSLEDNI_URAZ)
    okno = _urazy_v_potvrzene_evidenci(urazy, evidence_od, rozhodny_den)
    if not okno:
        return _nedostupny(DUVOD_NELZE_POSLEDNI_URAZ)
    posledni = max(vznik for vznik in okno if vznik is not None)
    return _dostupny((rozhodny_den - posledni).days)


def _odstup_od_posledniho_urazu_s_dpn(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    evidence_od: date | None,
) -> VysledekPoctuDnu:
    if not _evidence_kryje_rozhodny_den(evidence_od, rozhodny_den):
        return _nedostupny(DUVOD_NEPOTVRZENA_UPLNOST_EVIDENCE_S_DPN)
    if any(uraz.datum_vzniku is None for uraz in urazy):
        return _nedostupny(DUVOD_NELZE_POSLEDNI_URAZ_S_DPN)
    okno = [
        uraz
        for uraz in urazy
        if uraz.datum_vzniku is not None
        and evidence_od is not None
        and evidence_od <= uraz.datum_vzniku <= rozhodny_den
    ]
    if not okno:
        return _nedostupny(DUVOD_NELZE_POSLEDNI_URAZ_S_DPN)
    jasne: list[date] = []
    nejiste: list[date] = []
    for uraz in okno:
        klasifikace = klasifikovat_pracovni_uraz(
            uraz,
            obdobi,
            rozhodny_den=rozhodny_den,
        )
        vznik = uraz.datum_vzniku
        if vznik is None:
            continue
        if klasifikace.metodicky_nejednoznacny:
            nejiste.append(vznik)
        elif klasifikace.s_dpn:
            jasne.append(vznik)
    if not jasne or any(den > max(jasne) for den in nejiste):
        return _nedostupny(DUVOD_NELZE_POSLEDNI_URAZ_S_DPN)
    return _dostupny((rozhodny_den - max(jasne)).days)


def _evidence_kryje_rozhodny_den(evidence_od: date | None, rozhodny_den: date) -> bool:
    return evidence_od is not None and evidence_od <= rozhodny_den


def _urazy_v_potvrzene_evidenci(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    evidence_od: date | None,
    rozhodny_den: date,
) -> list[date | None]:
    return [
        uraz.datum_vzniku
        for uraz in urazy
        if uraz.datum_vzniku is not None
        and evidence_od is not None
        and evidence_od <= uraz.datum_vzniku <= rozhodny_den
    ]


def _volitelne_datum_evidence(hodnota: date | None, nazev: str) -> None:
    if hodnota is not None and type(hodnota) is not date:
        raise TypeError(f"{nazev} musí být datum.")


def _vysledek(dny: int, duvody: list[str], prubezny: bool) -> VysledekPoctuDnu:
    if duvody:
        return VysledekPoctuDnu(
            hodnota=dny,
            stav=STAV_NEUPLNY,
            duvod=" ".join(dict.fromkeys(duvody)),
        )
    if prubezny:
        return VysledekPoctuDnu(
            hodnota=dny,
            stav=STAV_PRUBEZNY,
            duvod=DUVOD_PRUBEZNA_DPN,
        )
    return _dostupny(dny)


def _dostupny(dny: int) -> VysledekPoctuDnu:
    return VysledekPoctuDnu(hodnota=dny, stav=STAV_UPLNY, duvod=None)


def _nedostupny(duvod: str) -> VysledekPoctuDnu:
    return VysledekPoctuDnu(hodnota=None, stav=STAV_NEDOSTUPNY, duvod=duvod)


def _zkontrolovat_obdobi(obdobi: SledovaneObdobi, rozhodny_den: date) -> None:
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
