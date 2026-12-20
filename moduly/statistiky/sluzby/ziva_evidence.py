"""Načtení živé evidence pro výpočetní jádro statistik.

Služba jen čte. Zdrojové úrazy, období, následky ani jejich administraci
nemění. Jádro dostane anonymizovaný úraz bez jména, osobního čísla
a kontaktních údajů. Chybějící údaj zůstane prázdný.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select

from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    Accident,
)
from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod
from moduly.kniha_urazu.modely.accident_hospitalization import AccidentHospitalization
from moduly.kniha_urazu.sluzby.accident_service import accident_service
from moduly.statistiky.jadro.druhy import druh_rika_bez_dpn
from moduly.statistiky.jadro.modely import (
    STAV_HOSPITALIZACE_ANO as JADRO_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE as JADRO_HOSPITALIZACE_NE,
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    Hospitalizace,
    MesicniStatistickyVstup,
    ObdobiDpn,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.nasledky_urazu import (
    NasledkyPracovnihoUrazu,
    UkazateleNasledkuUrazu,
    spocitat_nasledky_urazu,
)
from moduly.statistiky.jadro.nemoci import UkazateleNemoci
from moduly.statistiky.jadro.profil import StatistickyProfil, VysledekPodleProfilu, spocitat_podle_profilu
from moduly.statistiky.jadro.vypocet import KlasifikacePracovnihoUrazu, klasifikovat_pracovni_uraz
from moduly.statistiky.sluzby.nemoci_souvisejici import (
    UlozenaNemoc,
    nacti_nemoci,
    spocitat_evidenci,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    KategorieRozsahu,
    RocniCilUrazovosti,
    nacti_hranici_zive_evidence,
    nacti_kategorie_delky_zamestnani,
    nacti_mesicni_vstupy,
    nacti_profily,
    nacti_rocni_cile,
    nacti_vekove_kategorie,
)


@dataclass(frozen=True, slots=True)
class ObdobiEvidence:
    """Jedno uložené období. Chybějící datum se nedoplňuje."""

    zahajeni: date | None
    ukonceni: date | None


@dataclass(frozen=True, slots=True)
class StatistickaCharakteristika:
    """Evidované statistické údaje úrazu bez osobních a kontaktních údajů."""

    workplace_id: int | None
    pracoviste: str | None
    charakteristika_pracoviste: str | None
    okres_pracoviste: str | None
    ekonomicka_cinnost_pracoviste: str | None
    uraz_pracoviste_zamestnavatele: str | None
    druh_vykonavane_prace: str | None
    cz_isco_kod: str | None
    cz_isco_nazev: str | None
    pohlavi: str | None
    statni_obcanstvi: str | None
    vztah_k_zamestnavateli: str | None
    druh_zraneni: str | None
    zranena_cast_tela: str | None
    cinnost_pri_urazu: str | None
    zdroj_urazu: str | None
    pricina_urazu: str | None
    hromadny_uraz: str | None
    misto_urazu: str | None = None
    cas_urazu: str | None = None
    doba_od_zacatku_smeny: str | None = None


@dataclass(frozen=True, slots=True)
class NactenyUraz:
    """Úraz připravený pro jádro včetně anonymních statistických následků.

    Prvotní DPN i další období DPN jdou do objektu jádra. Jádro z nich
    spočítá jedinečné kalendářní dny případu.
    """

    accident_id: int
    uraz: AnonymizovanyPracovniUraz
    klasifikace: KlasifikacePracovnihoUrazu
    prvotni_dpn: ObdobiEvidence
    dalsi_dpn: tuple[ObdobiEvidence, ...]
    zsu_stav: str
    zsu_datum: date | None
    umrti_stav: str
    umrti_datum: date | None
    nasledky: NasledkyPracovnihoUrazu
    datum_narozeni: date | None
    den_vzniku_pravniho_vztahu: date | None
    vek_let: int | None
    delka_zamestnani_mesice: int | None
    vekova_kategorie: str | None
    kategorie_delky_zamestnani: str | None
    charakteristika: StatistickaCharakteristika


@dataclass(frozen=True, slots=True)
class PodkladyStatistik:
    """Všechny načtené podklady jednoho výpočtu. Nic z nich se neukládá."""

    urazy: tuple[NactenyUraz, ...]
    mesicni_vstupy: tuple[MesicniStatistickyVstup, ...]
    profily: tuple[StatistickyProfil, ...]
    rocni_cile: tuple[RocniCilUrazovosti, ...]
    nemoci: tuple[UlozenaNemoc, ...]
    hranice_zive_evidence: date | None
    vekove_kategorie: tuple[KategorieRozsahu, ...]
    kategorie_delky_zamestnani: tuple[KategorieRozsahu, ...]


@dataclass(frozen=True, slots=True)
class VysledekZiveEvidence:
    """Výpočet z načtených podkladů. Výsledek se neukládá jako zdroj."""

    podle_profilu: VysledekPodleProfilu
    nemoci: UkazateleNemoci
    nasledky: UkazateleNasledkuUrazu


def nacti_knihu_z_databaze() -> tuple[
    tuple[Accident, ...],
    dict[int, tuple[ObdobiEvidence, ...]],
    dict[int, tuple[Hospitalizace, ...]],
]:
    """Načte knihu úrazů a podřízená období hromadně. Nic neukládá."""
    kniha = tuple(accident_service.get_all())
    dpn, hospitalizace = _obdobi_vsech_urazu(tuple(int(accident.id) for accident in kniha))
    return kniha, dpn, hospitalizace


def nacti_urazy(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> tuple[NactenyUraz, ...]:
    """Načte úrazy Knihy a klasifikuje je existujícím jádrem.

    Úraz před nastavenou hranicí živé evidence dostane historický zdroj.
    Bez nastavené hranice zůstane zdrojem Kniha úrazů.
    """
    _overit_vstupy(obdobi, rozhodny_den)
    from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

    snimek = aktualni_snimek()
    if snimek is None:
        kniha, dpn, hospitalizace = nacti_knihu_z_databaze()
        hranice = nacti_hranici_zive_evidence()
        vekove = nacti_vekove_kategorie()
        delky = nacti_kategorie_delky_zamestnani()
    else:
        kniha = snimek.kniha
        dpn = snimek.dpn_knihy
        hospitalizace = snimek.hospitalizace_knihy
        hranice = snimek.hranice
        vekove = snimek.vekove_kategorie
        delky = snimek.kategorie_delky_zamestnani
    nactene: list[NactenyUraz] = []
    for accident in kniha:
        accident_id = int(accident.id)
        nactene.append(
            _nacteny_uraz(
                accident,
                obdobi,
                rozhodny_den,
                hranice,
                vekove,
                delky,
                dpn.get(accident_id, ()),
                hospitalizace.get(accident_id, ()),
            )
        )
    return tuple(nactene)


def nacti_podklady(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> PodkladyStatistik:
    """Načte úrazy, vstupy, profily, cíle, nemoci a nastavení. Nic nezapisuje."""
    return PodkladyStatistik(
        urazy=nacti_urazy(obdobi, rozhodny_den=rozhodny_den),
        mesicni_vstupy=nacti_mesicni_vstupy(),
        profily=nacti_profily(),
        rocni_cile=nacti_rocni_cile(),
        nemoci=nacti_nemoci(),
        hranice_zive_evidence=nacti_hranici_zive_evidence(),
        vekove_kategorie=nacti_vekove_kategorie(),
        kategorie_delky_zamestnani=nacti_kategorie_delky_zamestnani(),
    )


def spocitat_zivou_evidenci(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    profil: StatistickyProfil,
) -> VysledekZiveEvidence:
    """Spočítá ukazatele z načtených podkladů existujícími funkcemi jádra."""
    podklady = nacti_podklady(obdobi, rozhodny_den=rozhodny_den)
    urazy = tuple(polozka.uraz for polozka in podklady.urazy)
    return VysledekZiveEvidence(
        podle_profilu=spocitat_podle_profilu(
            urazy,
            obdobi,
            podklady.mesicni_vstupy,
            rozhodny_den=rozhodny_den,
            profil=profil,
        ),
        nemoci=spocitat_evidenci(obdobi, rozhodny_den=rozhodny_den),
        nasledky=spocitat_nasledky_urazu(
            tuple(polozka.nasledky for polozka in podklady.urazy),
            obdobi,
            rozhodny_den=rozhodny_den,
        ),
    )


def _nacteny_uraz(
    accident: Accident,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    hranice: date | None,
    vekove: tuple[KategorieRozsahu, ...],
    delky: tuple[KategorieRozsahu, ...],
    dalsi: tuple[ObdobiEvidence, ...],
    hospitalizace: tuple[Hospitalizace, ...],
) -> NactenyUraz:
    uraz = AnonymizovanyPracovniUraz(
        datum_vzniku=accident.accident_date,
        dpn_od=accident.dpn_od,
        dpn_do=accident.dpn_do,
        druh_urazu=accident.druh_urazu or "",
        bez_pracovni_neschopnosti=(
            True if druh_rika_bez_dpn(accident.druh_urazu or "") else None
        ),
        celkovy_pocet_zranenych=(
            accident.celkovy_pocet_zranenych
            if type(accident.celkovy_pocet_zranenych) is int
            else None
        ),
        zdroj=_zdroj(accident.accident_date, hranice),
        stav_hospitalizace=_stav_hospitalizace(accident.stav_hospitalizace),
        hospitalizace=hospitalizace,
        dalsi_obdobi_dpn=tuple(
            ObdobiDpn(polozka.zahajeni, polozka.ukonceni) for polozka in dalsi
        ),
    )
    vek = _vek(accident.datum_narozeni, accident.accident_date)
    delka = _mesice(accident.den_vzniku_pravniho_vztahu, accident.accident_date)
    return NactenyUraz(
        accident_id=int(accident.id),
        uraz=uraz,
        klasifikace=klasifikovat_pracovni_uraz(
            uraz,
            obdobi,
            rozhodny_den=rozhodny_den,
        ),
        prvotni_dpn=ObdobiEvidence(accident.dpn_od, accident.dpn_do),
        dalsi_dpn=dalsi,
        zsu_stav=accident.zsu_stav,
        zsu_datum=accident.zsu_datum,
        umrti_stav=accident.umrti_dusledek_stav,
        umrti_datum=accident.umrti_dusledek_datum,
        nasledky=NasledkyPracovnihoUrazu(
            zsu_stav=accident.zsu_stav,
            zsu_datum=accident.zsu_datum,
            umrti_stav=accident.umrti_dusledek_stav,
            umrti_datum=accident.umrti_dusledek_datum,
        ),
        datum_narozeni=accident.datum_narozeni,
        den_vzniku_pravniho_vztahu=accident.den_vzniku_pravniho_vztahu,
        vek_let=vek,
        delka_zamestnani_mesice=delka,
        vekova_kategorie=_zaradit(vek, vekove, mesice=False),
        kategorie_delky_zamestnani=_zaradit(delka, delky, mesice=True),
        charakteristika=_charakteristika(accident),
    )


def _obdobi_vsech_urazu(
    accident_ids: tuple[int, ...],
) -> tuple[
    dict[int, tuple[ObdobiEvidence, ...]],
    dict[int, tuple[Hospitalizace, ...]],
]:
    from core.database.session import get_session

    if not accident_ids:
        return {}, {}
    session = get_session()
    try:
        dpn_radky = session.scalars(
            select(AccidentDpnPeriod)
            .where(AccidentDpnPeriod.accident_id.in_(accident_ids))
            .order_by(
                AccidentDpnPeriod.accident_id,
                AccidentDpnPeriod.poradi,
                AccidentDpnPeriod.id,
            )
        ).all()
        hospitalizace_radky = session.scalars(
            select(AccidentHospitalization)
            .where(AccidentHospitalization.accident_id.in_(accident_ids))
            .order_by(
                AccidentHospitalization.accident_id,
                AccidentHospitalization.poradi,
                AccidentHospitalization.id,
            )
        ).all()
    finally:
        session.close()
    dpn: dict[int, list[ObdobiEvidence]] = {}
    hospitalizace: dict[int, list[Hospitalizace]] = {}
    for row in dpn_radky:
        dpn.setdefault(int(row.accident_id), []).append(
            ObdobiEvidence(row.zahajeni, row.ukonceni)
        )
    for row in hospitalizace_radky:
        hospitalizace.setdefault(int(row.accident_id), []).append(
            Hospitalizace(zahajeni=row.zahajeni, ukonceni=row.ukonceni)
        )
    return (
        {klic: tuple(hodnota) for klic, hodnota in dpn.items()},
        {klic: tuple(hodnota) for klic, hodnota in hospitalizace.items()},
    )


def _zdroj(datum_vzniku: date | None, hranice: date | None) -> str:
    if (
        hranice is not None
        and datum_vzniku is not None
        and datum_vzniku < hranice
    ):
        return ZDROJ_HISTORICKY
    return ZDROJ_KNIHA_URAZU


def _stav_hospitalizace(stav: str | None) -> str | None:
    if stav == STAV_HOSPITALIZACE_ANO:
        return JADRO_HOSPITALIZACE_ANO
    if stav == STAV_HOSPITALIZACE_NE:
        return JADRO_HOSPITALIZACE_NE
    return None


def _charakteristika(accident: Accident) -> StatistickaCharakteristika:
    pracoviste = _text(accident.workplace_name) or _text(accident.pracoviste)
    workplace_id = accident.workplace_id if type(accident.workplace_id) is int else None
    return StatistickaCharakteristika(
        workplace_id=workplace_id,
        pracoviste=pracoviste,
        charakteristika_pracoviste=_text(accident.charakteristika_pracoviste),
        okres_pracoviste=_text(accident.okres_pracoviste),
        ekonomicka_cinnost_pracoviste=_text(accident.ekonomicka_cinnost_pracoviste),
        uraz_pracoviste_zamestnavatele=_text(accident.uraz_pracoviste_zamestnavatele),
        druh_vykonavane_prace=_text(accident.druh_vykonavane_prace),
        cz_isco_kod=_text(accident.cz_isco_kod),
        cz_isco_nazev=_text(accident.cz_isco_nazev),
        pohlavi=_text(accident.pohlavi),
        statni_obcanstvi=_text(accident.statni_obcanstvi),
        vztah_k_zamestnavateli=_text(accident.vztah_k_zamestnavateli),
        druh_zraneni=_text(accident.druh_zraneni),
        zranena_cast_tela=_text(accident.zranena_cast_tela),
        cinnost_pri_urazu=_text(accident.cinnost_pri_urazu),
        zdroj_urazu=_text(accident.zdroj_urazu),
        pricina_urazu=_text(accident.pricina_urazu),
        hromadny_uraz=_text(accident.hromadny_uraz),
        misto_urazu=_text(accident.misto_urazu),
        cas_urazu=_text(accident.accident_time),
        doba_od_zacatku_smeny=_text(getattr(accident, "doba_od_zacatku_smeny", None)),
    )


def _text(value: object) -> str | None:
    if type(value) is not str:
        return None
    text = value.strip()
    return text or None


def _vek(narozeni: date | None, vznik: date | None) -> int | None:
    if narozeni is None or vznik is None or narozeni > vznik:
        return None
    roky = vznik.year - narozeni.year
    if (vznik.month, vznik.day) < (narozeni.month, narozeni.day):
        roky -= 1
    return roky


def _mesice(zacatek: date | None, vznik: date | None) -> int | None:
    if zacatek is None or vznik is None or zacatek > vznik:
        return None
    mesice = (vznik.year - zacatek.year) * 12 + (vznik.month - zacatek.month)
    if vznik.day < zacatek.day:
        mesice -= 1
    return mesice


def _zaradit(
    hodnota: int | None,
    kategorie: tuple[KategorieRozsahu, ...],
    *,
    mesice: bool,
) -> str | None:
    if hodnota is None:
        return None
    for polozka in kategorie:
        if hodnota < polozka.dolni:
            continue
        if polozka.horni is None:
            return polozka.nazev
        if mesice and hodnota < polozka.horni:
            return polozka.nazev
        if not mesice and hodnota <= polozka.horni:
            return polozka.nazev
    return None


def _overit_vstupy(obdobi: object, rozhodny_den: object) -> None:
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")
