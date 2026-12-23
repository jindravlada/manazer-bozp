"""Analýzy úrazovosti podle evidovaných členění.

Počítá jen jednotlivé úrazy. Historické souhrny do kategorií nerozděluje.
Chybějící zařazení zobrazí jako Nezjištěno a nenahradí je nulou.
Vícenásobné zařazení jednoho úrazu započte do každé uvedené kategorie.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from moduly.statistiky.jadro.modely import ZDROJ_HISTORICKY, SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.jadro.vypocet import klasifikovat_pracovni_uraz, uraz_patri_do_obdobi
from moduly.statistiky.sluzby.historicka_evidence import nacti_historicke_urazy
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    uplnost_poctu,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    KLASIFIKACE_KNIHY_PRICIN,
    KLASIFIKACE_KNIHY_ZDROJU,
    KLASIFIKACE_NEUVEDENA_PRICIN,
    KLASIFIKACE_NEUVEDENA_ZDROJU,
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
    _historicky_uraz,
    _nastal_k_rozhodnemu_dni,
    _patri_do_ziveho_rezimu,
    _prekryva_knihu,
    _useky_knihy,
    spocitat_spolecne_vyhodnoceni,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    nacti_hranici_zive_evidence,
    nacti_kategorie_delky_zamestnani,
    nacti_vekove_kategorie,
)
from moduly.statistiky.sluzby.snimek_evidence import se_snimkem_evidence
from moduly.statistiky.sluzby.ziva_evidence import _zaradit, nacti_urazy

CLENENI_ORGANIZACE = "organizace"
CLENENI_PROFESE = "profese"
CLENENI_CHARAKTERISTIKA = "charakteristika_pracoviste"
CLENENI_ZDROJ = "zdroj"
CLENENI_PRICINA = "pricina"
CLENENI_CINNOST = "cinnost"
CLENENI_DRUH_ZRANENI = "druh_zraneni"
CLENENI_CAST_TELA = "cast_tela"
CLENENI_POHLAVI = "pohlavi"
CLENENI_VEK = "vek"
CLENENI_DELKA = "delka_zamestnani"
CLENENI_MESIC = "mesic"
CLENENI_MESIC_V_ROCE = "mesic_v_roce"
CLENENI_DEN = "den_v_tydnu"
CLENENI_HODINA = "hodina"
CLENENI_DOBA_SMENY = "doba_od_zacatku_smeny"

UKAZATEL_CELKEM = "celkem"
UKAZATEL_BEZ_DPN = "bez_dpn"
UKAZATEL_S_DPN = "s_dpn"
UKAZATEL_NAD_TRI = "dpn_delsi_nez_3"
UKAZATEL_ZAVAZNE = "zavazne"
UKAZATEL_SMRTELNE = "smrtelne"

ZOBRAZENI_SLOUPCE = "sloupce"
ZOBRAZENI_SLOUPCE_SVISLE = "sloupce_svisle"
ZOBRAZENI_KOLAC = "kolac"
ZOBRAZENI_PARETO = "pareto"
ZOBRAZENI_KOMBINACE = "kombinace"

NEZJISTENO = "Nezjištěno"
_DVE_MISTA = Decimal("0.01")
_MESICE = (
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
_DNY = (
    "Pondělí",
    "Úterý",
    "Středa",
    "Čtvrtek",
    "Pátek",
    "Sobota",
    "Neděle",
)
_HODINY = tuple(f"{hodina:02d}" for hodina in range(24))
_DOBA_SMENY = tuple(f"{hodina}. hodina" for hodina in range(1, 13)) + ("12 hodin a více",)
_CASOVA_CLENENI = frozenset(
    {CLENENI_MESIC_V_ROCE, CLENENI_DEN, CLENENI_HODINA, CLENENI_DOBA_SMENY}
)
_VICENASOBNA = frozenset(
    {CLENENI_ZDROJ, CLENENI_PRICINA, CLENENI_DRUH_ZRANENI, CLENENI_CAST_TELA}
)

CLENENI = (
    (CLENENI_ORGANIZACE, "Organizační zařazení"),
    (CLENENI_PROFESE, "Profese"),
    (CLENENI_CHARAKTERISTIKA, "Charakteristika pracoviště"),
    (CLENENI_ZDROJ, "Zdroj úrazu"),
    (CLENENI_PRICINA, "Příčina úrazu"),
    (CLENENI_CINNOST, "Činnost při úrazu"),
    (CLENENI_DRUH_ZRANENI, "Druh zranění"),
    (CLENENI_CAST_TELA, "Zraněná část těla"),
    (CLENENI_POHLAVI, "Pohlaví"),
    (CLENENI_VEK, "Věková kategorie"),
    (CLENENI_DELKA, "Délka zaměstnání"),
    (CLENENI_MESIC, "Měsíc"),
    (CLENENI_MESIC_V_ROCE, "Měsíc v roce"),
    (CLENENI_DEN, "Den v týdnu"),
    (CLENENI_HODINA, "Hodina vzniku úrazu"),
    (CLENENI_DOBA_SMENY, "Doba od začátku směny"),
)
UKAZATELE = (
    (UKAZATEL_CELKEM, "Všechny"),
    (UKAZATEL_BEZ_DPN, "Bez DPN"),
    (UKAZATEL_S_DPN, "S DPN"),
    (UKAZATEL_NAD_TRI, "S DPN delší než 3 dny"),
    (UKAZATEL_ZAVAZNE, "Závažné"),
    (UKAZATEL_SMRTELNE, "Smrtelné"),
)
ZOBRAZENI = (
    (ZOBRAZENI_SLOUPCE_SVISLE, "Svislý sloupcový graf"),
    (ZOBRAZENI_SLOUPCE, "Vodorovný sloupcový graf"),
    (ZOBRAZENI_KOLAC, "Koláčový graf"),
    (ZOBRAZENI_PARETO, "Paretův diagram"),
    (ZOBRAZENI_KOMBINACE, "Kombinace dvou členění"),
)
_NAZVY_CLENENI = dict(CLENENI)
_NAZVY_UKAZATELU = dict(UKAZATELE)
_PODLE_CLENENI = {
    CLENENI_ORGANIZACE: "organizačního zařazení",
    CLENENI_PROFESE: "profese",
    CLENENI_CHARAKTERISTIKA: "charakteristiky pracoviště",
    CLENENI_ZDROJ: "zdroje úrazu",
    CLENENI_PRICINA: "příčiny úrazu",
    CLENENI_CINNOST: "činnosti při úrazu",
    CLENENI_DRUH_ZRANENI: "druhu zranění",
    CLENENI_CAST_TELA: "zraněné části těla",
    CLENENI_POHLAVI: "pohlaví",
    CLENENI_VEK: "věkových kategorií",
    CLENENI_DELKA: "délky zaměstnání",
    CLENENI_MESIC: "měsíce vzniku",
    CLENENI_MESIC_V_ROCE: "měsíce v roce",
    CLENENI_DEN: "dne v týdnu",
    CLENENI_HODINA: "hodiny vzniku úrazu",
    CLENENI_DOBA_SMENY: "doby od začátku směny",
}
_ZAKLAD_NADPISU = {
    UKAZATEL_CELKEM: "Pracovní úrazy",
    UKAZATEL_BEZ_DPN: "Pracovní úrazy bez DPN",
    UKAZATEL_S_DPN: "Pracovní úrazy s DPN",
    UKAZATEL_NAD_TRI: "Pracovní úrazy s DPN delší než 3 dny",
    UKAZATEL_ZAVAZNE: "Závažné pracovní úrazy",
    UKAZATEL_SMRTELNE: "Smrtelné pracovní úrazy",
}
_RIZIKOVA_CLENENI = frozenset({CLENENI_ORGANIZACE, CLENENI_PROFESE})
_KLASIFIKACE_PRIPONA = re.compile(r"\s*\[[^\]]+\]\s*$")
_KOD_KATEGORIE = re.compile(r"^(\d+(?:[./-]\d+)*)\b")
_MAX_KRATKY_POPISEK = 12


@dataclass(frozen=True, slots=True)
class RadekAnalyzyUrazovosti:
    kategorie: str
    pocet: int
    podil: str
    uplnost: str
    poznamka: str
    druha_kategorie: str = ""


@dataclass(frozen=True, slots=True)
class AnalyzaUrazovosti:
    cleneni: str
    druhe_cleneni: str | None
    ukazatel: str
    zobrazeni: str
    nazev_ukazatele: str
    nazev_grafu: str
    informace: str
    sloupce: tuple[str, ...]
    radky: tuple[tuple[str, ...], ...]
    skupiny: tuple[tuple[str, int], ...]
    kombinace: tuple[tuple[str, tuple[tuple[str, int], ...]], ...]
    kumulativni: tuple[Decimal, ...]
    kolac_povolen: bool
    vicenasobne: bool
    pocet_urazu: int
    pocet_zarazeni: int
    souhrny_mimo_cleneni: int
    stav: str


@dataclass(frozen=True, slots=True)
class _Pripad:
    pracoviste: str | None
    cz_isco_kod: str | None
    cz_isco_nazev: str | None
    charakteristika_pracoviste: str | None
    zdroj_urazu: str | None
    pricina_urazu: str | None
    klasifikace_zdroju: str | None
    klasifikace_pricin: str | None
    cinnost_pri_urazu: str | None
    druh_zraneni: str | None
    zranena_cast_tela: str | None
    pohlavi: str | None
    vek_let: int | None
    delka_zamestnani_mesice: int | None
    datum_vzniku: date | None
    mesic_vzniku: int | None
    rok_vzniku: int | None
    cas_urazu: str | None
    doba_od_zacatku_smeny: str | None
    patri: bool
    bez_dpn: bool
    s_dpn: bool
    nad_tri: bool
    zavazny: bool
    smrtelny: bool
    nejednoznacny: bool


def vychozi_zobrazeni(cleneni: str) -> str:
    if cleneni in _CASOVA_CLENENI:
        return ZOBRAZENI_SLOUPCE_SVISLE
    return ZOBRAZENI_SLOUPCE


def povolena_zobrazeni(cleneni: str, druhe_cleneni: str | None = None) -> tuple[str, ...]:
    sloupce = (
        (ZOBRAZENI_SLOUPCE_SVISLE, ZOBRAZENI_SLOUPCE)
        if cleneni in _CASOVA_CLENENI
        else (ZOBRAZENI_SLOUPCE,)
    )
    if cleneni in _VICENASOBNA or (druhe_cleneni in _VICENASOBNA):
        return sloupce + (ZOBRAZENI_PARETO, ZOBRAZENI_KOMBINACE)
    return sloupce + (ZOBRAZENI_KOLAC, ZOBRAZENI_PARETO, ZOBRAZENI_KOMBINACE)


@se_snimkem_evidence
def sestavit_analyzu_urazovosti(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    rezim: str,
    profil: StatistickyProfil,
    cleneni: str,
    ukazatel: str,
    zobrazeni: str,
    druhe_cleneni: str | None = None,
) -> AnalyzaUrazovosti:
    if cleneni not in _NAZVY_CLENENI:
        raise ValueError("Neznámé analytické členění.")
    if ukazatel not in _NAZVY_UKAZATELU:
        raise ValueError("Neznámý ukazatel analýzy úrazovosti.")
    if zobrazeni == ZOBRAZENI_KOMBINACE:
        if druhe_cleneni not in _NAZVY_CLENENI or druhe_cleneni == cleneni:
            druhe_cleneni = _vychozi_druhe_cleneni(cleneni)
    else:
        druhe_cleneni = None
    if zobrazeni not in povolena_zobrazeni(cleneni, druhe_cleneni):
        zobrazeni = vychozi_zobrazeni(cleneni)

    vyhodnoceni = spocitat_spolecne_vyhodnoceni(
        obdobi,
        rozhodny_den=rozhodny_den,
        rezim=rezim,
        profil=profil,
    )
    pripady = tuple(
        pripad
        for pripad in _nacti_pripady(obdobi, rozhodny_den, rezim)
        if pripad.patri and _patri_ukazateli(pripad, ukazatel)
    )
    vekove = nacti_vekove_kategorie()
    delky = nacti_kategorie_delky_zamestnani()
    popisky_profesi = _popisky_profesi(pripady)
    vicenasobne = cleneni in _VICENASOBNA or (
        druhe_cleneni in _VICENASOBNA if druhe_cleneni else False
    )
    if zobrazeni == ZOBRAZENI_KOMBINACE and druhe_cleneni is not None:
        radky, kombinace, pocet_zarazeni = _kombinovane_radky(
            pripady, cleneni, druhe_cleneni, vekove, delky, obdobi, popisky_profesi
        )
        skupiny = tuple(
            (nazev, sum(pocet for _druha, pocet in rady))
            for nazev, rady in kombinace
        )
        kumulativni: tuple[Decimal, ...] = ()
    else:
        radky, skupiny, pocet_zarazeni = _jednoduche_radky(
            pripady,
            cleneni,
            vekove,
            delky,
            obdobi,
            popisky_profesi,
            vicenasobne=cleneni in _VICENASOBNA,
        )
        kombinace = ()
        if zobrazeni == ZOBRAZENI_PARETO:
            skupiny = tuple(
                sorted(
                    (polozka for polozka in skupiny if polozka[1] > 0),
                    key=lambda polozka: (-polozka[1], polozka[0]),
                )
            )
            kumulativni = _kumulativni(skupiny, pocet_zarazeni if cleneni in _VICENASOBNA else len(pripady))
        else:
            kumulativni = ()
    souhrny = _souhrny_ukazatele(vyhodnoceni, ukazatel)
    uplnost = _uplnost_ukazatele_analyzy(vyhodnoceni, ukazatel)
    stav = STAV_UPLNY_ZOBRAZENI
    if not pripady and souhrny == 0:
        if (
            uplnost
            and not vyhodnoceni.informace.neurcene_urazy
            and not vyhodnoceni.prispevek_souhrnu.neurcene
        ):
            stav = STAV_NEDOSTUPNY_ZOBRAZENI
        else:
            stav = STAV_NEUPLNY_ZOBRAZENI
    elif (
        souhrny
        or vyhodnoceni.informace.neurcene_urazy
        or any(pripad.nejednoznacny for pripad in pripady)
        or any(radek.kategorie == NEZJISTENO or radek.druha_kategorie == NEZJISTENO for radek in radky)
        or not uplnost
    ):
        stav = STAV_NEUPLNY_ZOBRAZENI
    informace = _informace(
        pripady,
        cleneni,
        druhe_cleneni,
        ukazatel,
        zobrazeni,
        vicenasobne,
        pocet_zarazeni,
        souhrny,
        vyhodnoceni.informace.neurcene_urazy,
        profil,
        stav,
    )
    sloupce = (
        ("Členění", "Druhé členění", "Počet", "Podíl", "Úplnost", "Poznámka")
        if zobrazeni == ZOBRAZENI_KOMBINACE
        else ("Kategorie", "Počet", "Podíl", "Úplnost", "Poznámka")
    )
    kody_pareto = (
        mapa_popisku_pareto(tuple(nazev for nazev, _pocet in skupiny))
        if zobrazeni == ZOBRAZENI_PARETO
        else {}
    )
    if zobrazeni == ZOBRAZENI_PARETO:
        sloupce = (*sloupce, "Kód")
    return AnalyzaUrazovosti(
        cleneni=cleneni,
        druhe_cleneni=druhe_cleneni,
        ukazatel=ukazatel,
        zobrazeni=zobrazeni,
        nazev_ukazatele=_NAZVY_UKAZATELU[ukazatel],
        nazev_grafu=_nazev_grafu(ukazatel, cleneni, druhe_cleneni, zobrazeni, vicenasobne),
        informace=informace,
        sloupce=sloupce,
        radky=tuple(
            _radek_tabulky(radek, zobrazeni, kody_pareto) for radek in radky
        ),
        skupiny=skupiny,
        kombinace=kombinace,
        kumulativni=kumulativni,
        kolac_povolen=cleneni not in _VICENASOBNA,
        vicenasobne=vicenasobne,
        pocet_urazu=len(pripady),
        pocet_zarazeni=pocet_zarazeni,
        souhrny_mimo_cleneni=souhrny,
        stav=stav,
    )


def _vychozi_druhe_cleneni(cleneni: str) -> str:
    for klic, _nazev in CLENENI:
        if klic != cleneni:
            return klic
    return CLENENI_POHLAVI


def _nacti_pripady(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
) -> tuple[_Pripad, ...]:
    hranice = nacti_hranici_zive_evidence()
    zive = nacti_urazy(obdobi, rozhodny_den=rozhodny_den)
    kniha_useky = _useky_knihy(zive)
    pripady: list[_Pripad] = []
    if rezim in {REZIM_ZIVA, REZIM_SPOLECNA}:
        for polozka in zive:
            if not _patri_do_ziveho_rezimu(polozka, hranice, rezim):
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            pripady.append(
                _pripad_z_urazu(
                    polozka.uraz,
                    obdobi,
                    rozhodny_den,
                    pracoviste=polozka.charakteristika.pracoviste,
                    cz_isco_kod=polozka.charakteristika.cz_isco_kod,
                    cz_isco_nazev=polozka.charakteristika.cz_isco_nazev,
                    charakteristika_pracoviste=polozka.charakteristika.charakteristika_pracoviste,
                    zdroj_urazu=polozka.charakteristika.zdroj_urazu,
                    pricina_urazu=polozka.charakteristika.pricina_urazu,
                    klasifikace_zdroju=KLASIFIKACE_KNIHY_ZDROJU,
                    klasifikace_pricin=KLASIFIKACE_KNIHY_PRICIN,
                    cinnost_pri_urazu=polozka.charakteristika.cinnost_pri_urazu,
                    druh_zraneni=polozka.charakteristika.druh_zraneni,
                    zranena_cast_tela=polozka.charakteristika.zranena_cast_tela,
                    pohlavi=polozka.charakteristika.pohlavi,
                    vek_let=polozka.vek_let,
                    delka_zamestnani_mesice=polozka.delka_zamestnani_mesice,
                    cas_urazu=polozka.charakteristika.cas_urazu,
                    doba_od_zacatku_smeny=polozka.charakteristika.doba_od_zacatku_smeny,
                )
            )
    if rezim == REZIM_HISTORICKA:
        for polozka in zive:
            if polozka.uraz.zdroj != ZDROJ_HISTORICKY:
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            pripady.append(
                _pripad_z_urazu(
                    polozka.uraz,
                    obdobi,
                    rozhodny_den,
                    pracoviste=polozka.charakteristika.pracoviste,
                    cz_isco_kod=polozka.charakteristika.cz_isco_kod,
                    cz_isco_nazev=polozka.charakteristika.cz_isco_nazev,
                    charakteristika_pracoviste=polozka.charakteristika.charakteristika_pracoviste,
                    zdroj_urazu=polozka.charakteristika.zdroj_urazu,
                    pricina_urazu=polozka.charakteristika.pricina_urazu,
                    klasifikace_zdroju=KLASIFIKACE_KNIHY_ZDROJU,
                    klasifikace_pricin=KLASIFIKACE_KNIHY_PRICIN,
                    cinnost_pri_urazu=polozka.charakteristika.cinnost_pri_urazu,
                    druh_zraneni=polozka.charakteristika.druh_zraneni,
                    zranena_cast_tela=polozka.charakteristika.zranena_cast_tela,
                    pohlavi=polozka.charakteristika.pohlavi,
                    vek_let=polozka.vek_let,
                    delka_zamestnani_mesice=polozka.delka_zamestnani_mesice,
                    cas_urazu=polozka.charakteristika.cas_urazu,
                    doba_od_zacatku_smeny=polozka.charakteristika.doba_od_zacatku_smeny,
                )
            )
    if rezim in {REZIM_HISTORICKA, REZIM_SPOLECNA}:
        vekove = nacti_vekove_kategorie()
        delky = nacti_kategorie_delky_zamestnani()
        for ulozeny in nacti_historicke_urazy():
            if _prekryva_knihu(ulozeny, kniha_useky):
                continue
            uraz = _historicky_uraz(ulozeny, rozhodny_den)
            if not _nastal_k_rozhodnemu_dni(uraz, rozhodny_den):
                continue
            pripady.append(
                _pripad_z_urazu(
                    uraz,
                    obdobi,
                    rozhodny_den,
                    pracoviste=ulozeny.pracoviste,
                    cz_isco_kod=ulozeny.cz_isco_kod,
                    cz_isco_nazev=ulozeny.cz_isco_nazev,
                    charakteristika_pracoviste=ulozeny.charakteristika_pracoviste,
                    zdroj_urazu=ulozeny.zdroj_urazu,
                    pricina_urazu=ulozeny.pricina_urazu,
                    klasifikace_zdroju=ulozeny.klasifikace_zdroju or KLASIFIKACE_NEUVEDENA_ZDROJU,
                    klasifikace_pricin=ulozeny.klasifikace_pricin or KLASIFIKACE_NEUVEDENA_PRICIN,
                    cinnost_pri_urazu=ulozeny.cinnost_pri_urazu,
                    druh_zraneni=ulozeny.druh_zraneni,
                    zranena_cast_tela=ulozeny.zranena_cast_tela,
                    pohlavi=ulozeny.pohlavi,
                    vek_let=ulozeny.vek_let,
                    delka_zamestnani_mesice=ulozeny.delka_zamestnani_mesice,
                    cas_urazu=ulozeny.cas_urazu,
                    doba_od_zacatku_smeny=ulozeny.doba_od_zacatku_smeny,
                    vekova_kategorie=_zaradit(ulozeny.vek_let, vekove, mesice=False),
                    kategorie_delky=_zaradit(
                        ulozeny.delka_zamestnani_mesice, delky, mesice=True
                    ),
                )
            )
    return tuple(pripady)


def _pripad_z_urazu(uraz, obdobi, rozhodny_den, **udaje) -> _Pripad:
    klasifikace = klasifikovat_pracovni_uraz(uraz, obdobi, rozhodny_den=rozhodny_den)
    rok = uraz.datum_vzniku.year if uraz.datum_vzniku is not None else uraz.rok_vzniku
    mesic = uraz.datum_vzniku.month if uraz.datum_vzniku is not None else uraz.mesic_vzniku
    return _Pripad(
        pracoviste=udaje["pracoviste"],
        cz_isco_kod=udaje["cz_isco_kod"],
        cz_isco_nazev=udaje["cz_isco_nazev"],
        charakteristika_pracoviste=udaje["charakteristika_pracoviste"],
        zdroj_urazu=udaje["zdroj_urazu"],
        pricina_urazu=udaje["pricina_urazu"],
        klasifikace_zdroju=udaje["klasifikace_zdroju"],
        klasifikace_pricin=udaje["klasifikace_pricin"],
        cinnost_pri_urazu=udaje["cinnost_pri_urazu"],
        druh_zraneni=udaje["druh_zraneni"],
        zranena_cast_tela=udaje["zranena_cast_tela"],
        pohlavi=udaje["pohlavi"],
        vek_let=udaje["vek_let"],
        delka_zamestnani_mesice=udaje["delka_zamestnani_mesice"],
        datum_vzniku=uraz.datum_vzniku,
        mesic_vzniku=mesic,
        rok_vzniku=rok,
        cas_urazu=udaje["cas_urazu"],
        doba_od_zacatku_smeny=udaje.get("doba_od_zacatku_smeny"),
        patri=bool(klasifikace.zapocten and uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den)),
        bez_dpn=klasifikace.bez_dpn,
        s_dpn=klasifikace.s_dpn,
        nad_tri=klasifikace.dpn_delsi_nez_3_kalendarni_dny,
        zavazny=klasifikace.zavazny,
        smrtelny=klasifikace.smrtelny,
        nejednoznacny=klasifikace.metodicky_nejednoznacny,
    )


def _patri_ukazateli(pripad: _Pripad, ukazatel: str) -> bool:
    if ukazatel == UKAZATEL_CELKEM:
        return True
    if ukazatel == UKAZATEL_BEZ_DPN:
        return pripad.bez_dpn
    if ukazatel == UKAZATEL_S_DPN:
        return pripad.s_dpn
    if ukazatel == UKAZATEL_NAD_TRI:
        return pripad.nad_tri
    if ukazatel == UKAZATEL_ZAVAZNE:
        return pripad.zavazny
    return pripad.smrtelny


def _hodnoty(
    pripad: _Pripad,
    cleneni: str,
    vekove,
    delky,
    obdobi: SledovaneObdobi,
    popisky_profesi: dict[str, str],
) -> tuple[str, ...]:
    if cleneni == CLENENI_ORGANIZACE:
        return (_text_nebo_nezjisteno(pripad.pracoviste),)
    if cleneni == CLENENI_PROFESE:
        return (popisky_profesi.get(_klic_profese(pripad), _profese(pripad)),)
    if cleneni == CLENENI_CHARAKTERISTIKA:
        return (_text_nebo_nezjisteno(pripad.charakteristika_pracoviste),)
    if cleneni == CLENENI_ZDROJ:
        return _vicenasobne(pripad.zdroj_urazu, pripad.klasifikace_zdroju)
    if cleneni == CLENENI_PRICINA:
        return _vicenasobne(pripad.pricina_urazu, pripad.klasifikace_pricin)
    if cleneni == CLENENI_CINNOST:
        return (_text_nebo_nezjisteno(pripad.cinnost_pri_urazu),)
    if cleneni == CLENENI_DRUH_ZRANENI:
        return _vicenasobne(pripad.druh_zraneni, None)
    if cleneni == CLENENI_CAST_TELA:
        return _vicenasobne(pripad.zranena_cast_tela, None)
    if cleneni == CLENENI_POHLAVI:
        return (_text_nebo_nezjisteno(pripad.pohlavi),)
    if cleneni == CLENENI_VEK:
        return (_text_nebo_nezjisteno(_zaradit(pripad.vek_let, vekove, mesice=False)),)
    if cleneni == CLENENI_DELKA:
        return (
            _text_nebo_nezjisteno(
                _zaradit(pripad.delka_zamestnani_mesice, delky, mesice=True)
            ),
        )
    if cleneni == CLENENI_MESIC:
        return (_mesic(pripad, obdobi),)
    if cleneni == CLENENI_MESIC_V_ROCE:
        if pripad.mesic_vzniku is None:
            return (NEZJISTENO,)
        return (_MESICE[pripad.mesic_vzniku - 1],)
    if cleneni == CLENENI_DEN:
        if pripad.datum_vzniku is None:
            return (NEZJISTENO,)
        return (_DNY[pripad.datum_vzniku.weekday()],)
    if cleneni == CLENENI_DOBA_SMENY:
        return (_kategorie_doby_smeny(pripad.doba_od_zacatku_smeny),)
    if pripad.cas_urazu is None:
        return (NEZJISTENO,)
    hodina = _hodina(pripad.cas_urazu)
    return (NEZJISTENO if hodina is None else f"{hodina:02d}",)


def _profese(pripad: _Pripad) -> str:
    if pripad.cz_isco_kod:
        return pripad.cz_isco_nazev or pripad.cz_isco_kod
    if pripad.cz_isco_nazev:
        return pripad.cz_isco_nazev
    return NEZJISTENO


def _klic_profese(pripad: _Pripad) -> str:
    if pripad.cz_isco_kod:
        return f"kod:{pripad.cz_isco_kod}"
    if pripad.cz_isco_nazev:
        return f"nazev:{pripad.cz_isco_nazev}"
    return NEZJISTENO


def _popisky_profesi(pripady: tuple[_Pripad, ...]) -> dict[str, str]:
    nazvy: dict[str, set[str]] = {}
    for pripad in pripady:
        klic = _klic_profese(pripad)
        nazvy.setdefault(klic, set()).add(_profese(pripad))
    popisky: dict[str, str] = {}
    for klic, hodnoty in nazvy.items():
        if len(hodnoty) == 1:
            popisky[klic] = next(iter(hodnoty))
        elif klic.startswith("kod:"):
            popisky[klic] = klic[4:]
        else:
            popisky[klic] = sorted(hodnoty)[0]
    return popisky


def _vicenasobne(hodnota: str | None, klasifikace: str | None) -> tuple[str, ...]:
    if not hodnota:
        return (NEZJISTENO,)
    casti = tuple(cast.strip() for cast in hodnota.split(";") if cast.strip())
    if not casti:
        return (NEZJISTENO,)
    if klasifikace:
        return tuple(f"{cast} [{klasifikace}]" for cast in casti)
    return casti


def _mesic(pripad: _Pripad, obdobi: SledovaneObdobi) -> str:
    if pripad.mesic_vzniku is None or pripad.rok_vzniku is None:
        return NEZJISTENO
    if obdobi.zacatek.year == obdobi.konec.year:
        return _MESICE[pripad.mesic_vzniku - 1]
    return f"{pripad.mesic_vzniku:02d}/{pripad.rok_vzniku}"


def _kategorie_doby_smeny(hodnota: str | None) -> str:
    from moduly.kniha_urazu.sluzby.doba_od_zacatku_smeny import (
        normalizovat_dobu_od_zacatku_smeny,
    )

    try:
        normalizovana = normalizovat_dobu_od_zacatku_smeny(hodnota)
    except ValueError:
        return NEZJISTENO
    if normalizovana is None:
        return NEZJISTENO
    hodiny = int(normalizovana.split(":")[0])
    if hodiny >= 12:
        return "12 hodin a více"
    return f"{hodiny + 1}. hodina"


def _pravidelne_kategorie(cleneni: str) -> tuple[str, ...]:
    if cleneni == CLENENI_MESIC_V_ROCE:
        return _MESICE
    if cleneni == CLENENI_DEN:
        return _DNY
    if cleneni == CLENENI_HODINA:
        return _HODINY
    if cleneni == CLENENI_DOBA_SMENY:
        return _DOBA_SMENY
    return ()


def _poradi_kategorie(cleneni: str, nazev: str) -> tuple[int, str]:
    if nazev == NEZJISTENO:
        return (10_000, nazev)
    pravidelne = _pravidelne_kategorie(cleneni)
    if nazev in pravidelne:
        return (pravidelne.index(nazev), nazev)
    return (9_000, nazev)


def _hodina(text: str) -> int | None:
    cast = text.strip().split(":")[0]
    if not cast.isdigit():
        return None
    hodina = int(cast)
    if hodina < 0 or hodina > 23:
        return None
    return hodina


def _text_nebo_nezjisteno(hodnota: str | None) -> str:
    if hodnota is None or not str(hodnota).strip():
        return NEZJISTENO
    return str(hodnota).strip()


def _jednoduche_radky(
    pripady,
    cleneni,
    vekove,
    delky,
    obdobi,
    popisky_profesi,
    *,
    vicenasobne: bool,
):
    pocty: dict[str, int] = {}
    popisky: dict[str, str] = {}
    zarazeni = 0
    for pripad in pripady:
        hodnoty = _hodnoty(pripad, cleneni, vekove, delky, obdobi, popisky_profesi)
        klice = (
            tuple(_klic_profese(pripad) for _ in hodnoty)
            if cleneni == CLENENI_PROFESE
            else hodnoty
        )
        for klic, popisek in zip(klice, hodnoty, strict=True):
            pocty[klic] = pocty.get(klic, 0) + 1
            popisky.setdefault(klic, popisek)
            zarazeni += 1
    if cleneni in _CASOVA_CLENENI and pripady:
        for nazev in _pravidelne_kategorie(cleneni):
            pocty.setdefault(nazev, 0)
            popisky.setdefault(nazev, nazev)
        serazene = sorted(
            pocty.items(),
            key=lambda polozka: _poradi_kategorie(cleneni, popisky[polozka[0]]),
        )
    else:
        serazene = sorted(
            pocty.items(),
            key=lambda polozka: (-polozka[1], popisky[polozka[0]]),
        )
    radky = []
    skupiny = []
    for klic, pocet in serazene:
        popisek = popisky[klic]
        poznamka = ""
        if vicenasobne:
            poznamka = (
                "Úraz s více hodnotami je započten v každé kategorii. "
                "Podíl je počet úrazů v kategorii dělený počtem úrazů ukazatele."
            )
        if popisek == NEZJISTENO:
            poznamka = "Chybějící zařazení není nula."
        radky.append(
            RadekAnalyzyUrazovosti(
                popisek,
                pocet,
                _podil(pocet, len(pripady)),
                "Nezjištěno" if popisek == NEZJISTENO else "Úplný",
                poznamka,
            )
        )
        skupiny.append((popisek, pocet))
    return tuple(radky), tuple(skupiny), zarazeni


def _kombinovane_radky(pripady, cleneni, druhe, vekove, delky, obdobi, popisky_profesi):
    pocty: dict[tuple[str, str], int] = {}
    popisky: dict[tuple[str, str], tuple[str, str]] = {}
    zarazeni = 0
    for pripad in pripady:
        prvni = _hodnoty(pripad, cleneni, vekove, delky, obdobi, popisky_profesi)
        druhe_hodnoty = _hodnoty(pripad, druhe, vekove, delky, obdobi, popisky_profesi)
        klice_a = (
            tuple(_klic_profese(pripad) for _ in prvni)
            if cleneni == CLENENI_PROFESE
            else prvni
        )
        klice_b = (
            tuple(_klic_profese(pripad) for _ in druhe_hodnoty)
            if druhe == CLENENI_PROFESE
            else druhe_hodnoty
        )
        for klic_a, popisek_a in zip(klice_a, prvni, strict=True):
            for klic_b, popisek_b in zip(klice_b, druhe_hodnoty, strict=True):
                klic = (klic_a, klic_b)
                pocty[klic] = pocty.get(klic, 0) + 1
                popisky.setdefault(klic, (popisek_a, popisek_b))
                zarazeni += 1
    soucty: dict[str, int] = {}
    for klic, pocet in pocty.items():
        soucty[popisky[klic][0]] = soucty.get(popisky[klic][0], 0) + pocet
    radky = []
    skupiny: dict[str, list[tuple[str, int]]] = {}
    def _klic_kombinace(polozka):
        a, b = popisky[polozka[0]]
        prvni = (
            _poradi_kategorie(cleneni, a)
            if cleneni in _CASOVA_CLENENI
            else (-soucty[a], a)
        )
        druha = (
            _poradi_kategorie(druhe, b)
            if druhe in _CASOVA_CLENENI
            else (-polozka[1], b)
        )
        return (prvni, druha)

    for klic, pocet in sorted(pocty.items(), key=_klic_kombinace):
        a, b = popisky[klic]
        radky.append(
            RadekAnalyzyUrazovosti(
                a,
                pocet,
                _podil(pocet, len(pripady)),
                "Nezjištěno" if NEZJISTENO in {a, b} else "Úplný",
                "Kombinace používá stejná pravidla zařazení jako samostatná členění.",
                b,
            )
        )
        skupiny.setdefault(a, []).append((b, pocet))
    kombinace = tuple(
        (nazev, tuple(rady))
        for nazev, rady in sorted(
            skupiny.items(),
            key=lambda polozka: (
                _poradi_kategorie(cleneni, polozka[0])
                if cleneni in _CASOVA_CLENENI
                else (-soucty[polozka[0]], polozka[0])
            ),
        )
    )
    return tuple(radky), kombinace, zarazeni


def _kumulativni(skupiny: tuple[tuple[str, int], ...], zaklad: int) -> tuple[Decimal, ...]:
    if zaklad <= 0:
        return ()
    soucet = 0
    vysledek = []
    for _nazev, pocet in skupiny:
        soucet += pocet
        vysledek.append(
            (Decimal(soucet) * Decimal(100) / Decimal(zaklad)).quantize(
                _DVE_MISTA, rounding=ROUND_HALF_UP
            )
        )
    return tuple(vysledek)


def _podil(pocet: int, zaklad: int) -> str:
    if zaklad <= 0:
        return "Nedostupné"
    hodnota = (Decimal(pocet) * Decimal(100) / Decimal(zaklad)).quantize(
        _DVE_MISTA, rounding=ROUND_HALF_UP
    )
    return f"{hodnota:.2f} %".replace(".", ",")


def _uplnost_ukazatele_analyzy(vyhodnoceni, ukazatel: str) -> bool:
    klic = {
        UKAZATEL_CELKEM: "celkem",
        UKAZATEL_BEZ_DPN: "bez_dpn",
        UKAZATEL_S_DPN: "s_dpn",
        UKAZATEL_NAD_TRI: "nad_tri",
        UKAZATEL_ZAVAZNE: "zavazne",
        UKAZATEL_SMRTELNE: "smrtelne",
    }[ukazatel]
    return uplnost_poctu(vyhodnoceni, klic)


def _souhrny_ukazatele(vyhodnoceni, ukazatel: str) -> int:
    prispevek = vyhodnoceni.prispevek_souhrnu
    if ukazatel == UKAZATEL_CELKEM:
        return prispevek.pocet_celkem
    if ukazatel == UKAZATEL_BEZ_DPN:
        return prispevek.pocet_bez_dpn
    if ukazatel == UKAZATEL_S_DPN:
        return prispevek.pocet_s_dpn
    if ukazatel == UKAZATEL_NAD_TRI:
        return prispevek.pocet_dpn_delsi_nez_3
    if ukazatel == UKAZATEL_ZAVAZNE:
        return prispevek.pocet_zavaznych
    return prispevek.pocet_smrtelnych


def _informace(
    pripady,
    cleneni,
    druhe_cleneni,
    ukazatel,
    zobrazeni,
    vicenasobne,
    pocet_zarazeni,
    souhrny,
    neurcene,
    profil,
    stav: str,
) -> str:
    casti = [
        f"Ukazatel: {_NAZVY_UKAZATELU[ukazatel]}.",
        f"Členění: {_NAZVY_CLENENI[cleneni]}.",
        f"Jednotlivé úrazy v ukazateli: {len(pripady)}.",
        f"Metodický profil: {profil.nazev}.",
    ]
    if druhe_cleneni:
        casti.append(f"Druhé členění: {_NAZVY_CLENENI[druhe_cleneni]}.")
    if cleneni in _RIZIKOVA_CLENENI or druhe_cleneni in _RIZIKOVA_CLENENI:
        casti.append(
            "Absolutní počty podle profese nebo pracoviště nejsou mírou rizikovosti, "
            "protože chybí odpovídající jmenovatelé."
        )
    if vicenasobne:
        casti.append(
            "Úraz s více hodnotami se započte do každé uvedené kategorie. "
            "Podíl v tabulce je počet úrazů v kategorii dělený počtem úrazů ukazatele, "
            "proto součet podílů může přesáhnout 100 %."
        )
    if zobrazeni == ZOBRAZENI_PARETO and cleneni in _VICENASOBNA:
        casti.append(
            "Kumulativní podíl Paretova diagramu vychází z celkového počtu zařazení, "
            f"nikoli z počtu unikátních úrazů. Počet zařazení: {pocet_zarazeni}."
        )
    if cleneni in _VICENASOBNA or (druhe_cleneni in _VICENASOBNA if druhe_cleneni else False):
        casti.append("Koláčový graf se u tohoto členění nepoužije, protože kategorie nejsou vzájemně výlučné.")
    if souhrny:
        casti.append(
            f"Historické souhrny obsahují {souhrny} úrazů vybraného ukazatele a do kategorií se nerozdělují."
        )
    if neurcene:
        casti.append("Některé úrazy bez přesného data nelze spolehlivě zařadit do sledovaného období.")
    if not pripady and not souhrny:
        if stav == STAV_NEUPLNY_ZOBRAZENI:
            casti.append(
                "Známé minimum je 0. Výsledek není úplný, protože u některých úrazů chybí údaj pro zařazení do ukazatele."
            )
        else:
            casti.append("Pro zvolené členění nejsou dostupné žádné jednotlivé úrazy.")
    return " ".join(casti)


def _nazev_grafu(
    ukazatel: str,
    cleneni: str,
    druhe_cleneni: str | None,
    zobrazeni: str,
    vicenasobne: bool,
) -> str:
    nazev = f"{_ZAKLAD_NADPISU[ukazatel]} podle {_PODLE_CLENENI[cleneni]}"
    if druhe_cleneni:
        nazev += f" a {_PODLE_CLENENI[druhe_cleneni]}"
    if zobrazeni == ZOBRAZENI_PARETO and vicenasobne:
        nazev += " — kumulativní podíl z počtu zařazení"
    return nazev


def _ocistit_nazev_pareto(nazev: str) -> str:
    ocisteny = _KLASIFIKACE_PRIPONA.sub("", nazev).strip()
    return ocisteny or nazev


def kratke_popisky_pareto(nazvy: tuple[str, ...]) -> tuple[str, ...]:
    """Krátké jednoznačné popisky osy X. Úplný název zůstává v tabulce."""
    ocistene = tuple(_ocistit_nazev_pareto(nazev) for nazev in nazvy)
    kody = []
    for text in ocistene:
        shoda = _KOD_KATEGORIE.match(text)
        kody.append(shoda.group(1) if shoda else None)
    nalezene = [kod for kod in kody if kod]
    kody_jednoznacne = len(nalezene) == len(set(nalezene))
    vysledek: list[str] = []
    pouzite: set[str] = set()
    for index, (ocisteny, kod) in enumerate(zip(ocistene, kody), start=1):
        if kod and kody_jednoznacne:
            popisek = kod
        elif len(ocisteny) <= _MAX_KRATKY_POPISEK and ocistene.count(ocisteny) == 1:
            popisek = ocisteny
        else:
            popisek = f"P{index}"
        if popisek in pouzite:
            popisek = f"P{index}"
        pouzite.add(popisek)
        vysledek.append(popisek)
    return tuple(vysledek)


def mapa_popisku_pareto(nazvy: tuple[str, ...]) -> dict[str, str]:
    return dict(zip(nazvy, kratke_popisky_pareto(nazvy), strict=True))


def _radek_tabulky(
    radek: RadekAnalyzyUrazovosti,
    zobrazeni: str,
    kody_pareto: dict[str, str] | None = None,
) -> tuple[str, ...]:
    if zobrazeni == ZOBRAZENI_KOMBINACE:
        return (
            radek.kategorie,
            radek.druha_kategorie,
            str(radek.pocet),
            radek.podil,
            radek.uplnost,
            radek.poznamka,
        )
    zaklad = (
        radek.kategorie,
        str(radek.pocet),
        radek.podil,
        radek.uplnost,
        radek.poznamka,
    )
    if zobrazeni == ZOBRAZENI_PARETO:
        return (*zaklad, (kody_pareto or {}).get(radek.kategorie, ""))
    return zaklad
