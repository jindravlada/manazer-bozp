"""Uložení historické evidence pracovních úrazů.

Evidence je oddělená od Knihy úrazů. Služba neukládá osobní údaje,
nedoplňuje chybějící datum ani nulu a číselníky zdrojů a příčin nepřevádí.
Zápis i odstranění dávky proběhnou v jedné transakci.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from moduly.statistiky.jadro.nemoci import STAV_ANO, STAV_NE, STAV_NEZJISTENO, STAVY_NASLEDKU
from moduly.statistiky.modely.historicka_evidence import (
    HistorickaHospitalizace,
    HistorickaImportniDavka,
    HistorickeDpnObdobi,
    HistorickyPracovniUraz,
    HistorickySouhrnnyUdaj,
    HistorickyStatistickyVstup,
)
from moduly.statistiky.modely.statisticke_zazemi import UlozenaHraniceEvidence, UlozenyMesicniVstup

CHYBA_OZNACENI = "Označení importní dávky musí být neprázdný text."
CHYBA_DAVKA = "Importní dávka nebyla nalezena."
CHYBA_URAZ = "Historický pracovní úraz nebyl nalezen."
CHYBA_ROK = "Rok vzniku úrazu je povinný a musí být v rozsahu 1 až 9999."
CHYBA_MESIC = "Měsíc musí být v rozsahu 1 až 12, nebo chybět."
CHYBA_DATUM = "Datum vzniku úrazu musí být datum, nebo chybět."
CHYBA_DATUM_ROK = "Datum vzniku úrazu musí patřit do uvedeného roku."
CHYBA_DATUM_MESIC = "Datum vzniku úrazu musí patřit do uvedeného měsíce."
CHYBA_STAV = "Stav musí být Nezjištěno, Ne, nebo Ano."
CHYBA_DATUM_STAV = "Datum následku lze uložit jen při stavu Ano."
CHYBA_DELKA = "Známá délka musí být nezáporné celé číslo, nebo chybět."
CHYBA_DPN_NE = "Při potvrzené nepřítomnosti DPN nelze uložit období ani kladnou délku."
CHYBA_DPN_NAD3_STAV = "Při DPN delší než 3 dny musí být DPN Ano."
CHYBA_DPN_NAD3_DELKA = "Údaj DPN delší než 3 dny odporuje známé délce DPN."
CHYBA_DPN_NAD3_DRUH = "Údaj DPN delší než 3 dny odporuje druhu úrazu."
CHYBA_OBDOBI = "Období musí mít začátek, nebo zůstat bez data."
CHYBA_OBDOBI_PORADI = "Ukončení období nesmí předcházet jeho zahájení."
CHYBA_KLASIFIKACE_ZDROJ = "U zdroje úrazu musí zůstat označení použité klasifikace."
CHYBA_KLASIFIKACE_PRICINA = "U příčiny úrazu musí zůstat označení použité klasifikace."
CHYBA_TEXT = "Textový údaj musí být text, nebo chybět."
CHYBA_CAS_URAZU = (
    "Čas vzniku úrazu musí být ve tvaru HH:MM v rozsahu 00:00 až 23:59, nebo chybět."
)
CHYBA_SOUHRN_UDAJ = "Souhrnný údaj musí obsahovat aspoň jednu hodnotu."
CHYBA_POCET = "Počet musí být nezáporné celé číslo, nebo chybět."
CHYBA_PRUMER = "Průměrná délka musí být nezáporné číslo, nebo chybět."
CHYBA_VSTUP_UDAJ = "Historický statistický vstup musí obsahovat aspoň jeden údaj."
CHYBA_HODINY = "Počet odpracovaných hodin musí být nezáporné celé číslo, nebo chybět."
CHYBA_ZAMESTNANCI = "Průměrný počet zaměstnanců musí být nezáporné číslo, nebo chybět."
CHYBA_HRANICE = "Historický údaj musí ležet před hranicí živé evidence."
CHYBA_KNIHA = "Období už obsahuje pracovní úraz z Knihy úrazů."
CHYBA_PREKRYV_URAZ = "Jednotlivé historické úrazy a souhrnné údaje se v témže období nesmí překrývat."
CHYBA_PREKRYV_SOUHRN = "Měsíční a roční souhrn téhož roku se nesmí překrývat."
CHYBA_PREKRYV_VSTUP = "Historické statistické vstupy se nesmí překrývat s jiným vstupem téhož období."
CHYBA_PREKRYV_ZIVY = "Historický statistický vstup se nesmí překrývat s živým měsíčním vstupem."
CHYBA_HRANICE_DATA = "Hranice živé evidence by překryla už uloženou historickou evidenci."
CHYBA_ZIVY_VSTUP = "Živý měsíční vstup by překryl historický statistický vstup."
CHYBA_OPAKOVANY = "Stejná historická data už byla importována."
CHYBA_PRAZDNY = "Importní dávka neobsahuje žádný údaj."
CHYBA_ULOZENI = "Historický údaj nelze uložit."

_SOUHRNNE_POCTY = (
    "pocet_celkem",
    "pocet_bez_dpn",
    "pocet_s_dpn",
    "pocet_dpn_delsi_nez_3",
    "pocet_zavaznych",
    "pocet_smrtelnych",
    "pocet_zsu",
    "pocet_umrti",
    "dny_dpn",
    "dny_hospitalizace",
)


class HistorickaEvidenceChyba(Exception):
    """Údaj nelze uložit. Databáze zůstává beze změny."""


@dataclass(frozen=True, slots=True)
class ObdobiHistorickeDpn:
    zahajeni: date | None = None
    ukonceni: date | None = None


@dataclass(frozen=True, slots=True)
class ObdobiHistorickeHospitalizace:
    zahajeni: date | None = None
    ukonceni: date | None = None


@dataclass(frozen=True, slots=True)
class UlozenaDavka:
    id: int
    oznaceni: str
    zalozeno: datetime


@dataclass(frozen=True, slots=True)
class UlozenyHistorickyUraz:
    id: int
    davka_id: int
    rok_vzniku: int
    mesic_vzniku: int | None
    datum_vzniku: date | None
    druh_urazu: str | None
    dpn_stav: str
    dpn_od: date | None
    dpn_do: date | None
    znama_delka_dpn: int | None
    dpn_delsi_nez_3: str
    dalsi_obdobi_dpn: tuple[ObdobiHistorickeDpn, ...]
    stav_hospitalizace: str
    hospitalizace: tuple[ObdobiHistorickeHospitalizace, ...]
    zsu_stav: str
    zsu_datum: date | None
    umrti_stav: str
    umrti_datum: date | None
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
    klasifikace_zdroju: str | None
    klasifikace_pricin: str | None
    hromadny_uraz: str | None
    celkovy_pocet_zranenych: int | None
    vek_let: int | None
    delka_zamestnani_mesice: int | None
    doba_od_zacatku_smeny: str | None = None
    cas_urazu: str | None = None
    misto_urazu: str | None = None


@dataclass(frozen=True, slots=True)
class UlozenySouhrnnyUdaj:
    id: int
    davka_id: int
    rok: int
    mesic: int | None
    pocet_celkem: int | None
    pocet_bez_dpn: int | None
    pocet_s_dpn: int | None
    pocet_dpn_delsi_nez_3: int | None
    pocet_zavaznych: int | None
    pocet_smrtelnych: int | None
    pocet_zsu: int | None
    pocet_umrti: int | None
    dny_dpn: int | None
    dny_hospitalizace: int | None
    prumerna_delka_ukoncene_dpn: Decimal | None
    klasifikace_zdroju: str | None
    klasifikace_pricin: str | None


@dataclass(frozen=True, slots=True)
class UlozenyHistorickyVstup:
    id: int
    davka_id: int
    rok: int
    mesic: int | None
    prumerny_pocet_zamestnancu: Decimal | None
    odpracovane_hodiny: int | None


def zalozit_davku(oznaceni: str) -> int:
    """Založí prázdnou importní dávku a vrátí její identifikátor."""
    text = _povinny_text(oznaceni, CHYBA_OZNACENI)
    from core.database.session import transaction

    with transaction() as session:
        row = HistorickaImportniDavka(oznaceni=text, zalozeno=datetime.now())
        session.add(row)
        session.flush()
        return int(row.id)


def nacti_davky() -> tuple[UlozenaDavka, ...]:
    from core.database.session import get_session

    session = get_session()
    try:
        rows = session.scalars(
            select(HistorickaImportniDavka).order_by(HistorickaImportniDavka.id)
        ).all()
        return tuple(UlozenaDavka(int(row.id), row.oznaceni, row.zalozeno) for row in rows)
    finally:
        session.close()


def odstranit_davku(davka_id: int) -> None:
    """Odstraní celou dávku a jen její záznamy. Ostatní dávky zůstanou."""
    _kladne_id(davka_id, CHYBA_DAVKA)
    from core.database.session import transaction

    from moduly.statistiky.sluzby.uplnost_evidence import (
        potvrzeni_dotcena_davkou,
        zrusit_potvrzeni_v_session,
    )

    dotcena = potvrzeni_dotcena_davkou(davka_id)
    with transaction() as session:
        row = session.get(HistorickaImportniDavka, davka_id)
        if row is None:
            raise HistorickaEvidenceChyba(CHYBA_DAVKA)
        urazy = session.scalars(
            select(HistorickyPracovniUraz.id).where(
                HistorickyPracovniUraz.davka_id == davka_id
            )
        ).all()
        if urazy:
            session.execute(
                delete(HistorickeDpnObdobi).where(HistorickeDpnObdobi.uraz_id.in_(urazy))
            )
            session.execute(
                delete(HistorickaHospitalizace).where(
                    HistorickaHospitalizace.uraz_id.in_(urazy)
                )
            )
        session.execute(
            delete(HistorickyPracovniUraz).where(HistorickyPracovniUraz.davka_id == davka_id)
        )
        session.execute(
            delete(HistorickySouhrnnyUdaj).where(HistorickySouhrnnyUdaj.davka_id == davka_id)
        )
        session.execute(
            delete(HistorickyStatistickyVstup).where(
                HistorickyStatistickyVstup.davka_id == davka_id
            )
        )
        zrusit_potvrzeni_v_session(session, dotcena)
        session.delete(row)


def otisk_importu_existuje(otisk: str) -> bool:
    if type(otisk) is not str or not otisk:
        return False
    from core.database.session import get_session

    session = get_session()
    try:
        row = session.scalar(
            select(HistorickaImportniDavka.id).where(HistorickaImportniDavka.otisk == otisk)
        )
        return row is not None
    finally:
        session.close()


def zapsat_importni_davku(
    *,
    oznaceni: str,
    otisk: str,
    format_verze: str,
    urazy: list[dict] | tuple[dict, ...],
    souhrny: list[dict] | tuple[dict, ...],
    vstupy: list[dict] | tuple[dict, ...],
) -> int:
    """Zapíše celou importní dávku v jedné transakci. Při chybě nezůstane nic."""
    text = _povinny_text(oznaceni, CHYBA_OZNACENI)
    if type(otisk) is not str or len(otisk) != 64:
        raise HistorickaEvidenceChyba(CHYBA_ULOZENI)
    if not urazy and not souhrny and not vstupy:
        raise HistorickaEvidenceChyba(CHYBA_PRAZDNY)
    pripravene_urazy = [_pripravit_uraz(davka_id=1, **polozka) for polozka in urazy]
    from core.database.session import transaction
    from moduly.statistiky.sluzby.uplnost_evidence import (
        potvrzeni_dotcena_importem,
        zrusit_potvrzeni_v_session,
    )

    dotcena = potvrzeni_dotcena_importem(urazy, souhrny)
    try:
        with transaction() as session:
            if session.scalar(
                select(HistorickaImportniDavka.id).where(
                    HistorickaImportniDavka.otisk == otisk
                )
            ):
                raise HistorickaEvidenceChyba(CHYBA_OPAKOVANY)
            davka = HistorickaImportniDavka(
                oznaceni=text,
                zalozeno=datetime.now(),
                otisk=otisk,
                format_verze=format_verze,
            )
            session.add(davka)
            session.flush()
            for priprava in pripravene_urazy:
                _zapsat_uraz_v_davce(session, int(davka.id), priprava)
            for polozka in souhrny:
                _zapsat_souhrn_v_davce(session, int(davka.id), polozka)
            for polozka in vstupy:
                _zapsat_vstup_v_davce(session, int(davka.id), polozka)
            zrusit_potvrzeni_v_session(session, dotcena)
            return int(davka.id)
    except IntegrityError as exc:
        raise HistorickaEvidenceChyba(_zprava_integrity(exc)) from exc


def _zapsat_uraz_v_davce(session, davka_id: int, priprava: dict) -> None:
    _overit_hranici_obdobi(
        session,
        priprava["rok_vzniku"],
        priprava["mesic_vzniku"],
        priprava["datum_vzniku"],
    )
    _overit_knihu(
        session,
        priprava["rok_vzniku"],
        priprava["mesic_vzniku"],
        priprava["datum_vzniku"],
    )
    _overit_souhrn_proti_urazu(
        session,
        priprava["rok_vzniku"],
        priprava["mesic_vzniku"],
    )
    row = HistorickyPracovniUraz(davka_id=davka_id)
    session.add(row)
    for klic, hodnota in priprava.items():
        if klic in {"dalsi_obdobi_dpn", "hospitalizace", "davka_id"}:
            continue
        setattr(row, klic, hodnota)
    session.flush()
    for poradi, obdobi in enumerate(priprava["dalsi_obdobi_dpn"], start=1):
        session.add(
            HistorickeDpnObdobi(
                uraz_id=row.id,
                poradi=poradi,
                zahajeni=obdobi.zahajeni,
                ukonceni=obdobi.ukonceni,
            )
        )
    for poradi, obdobi in enumerate(priprava["hospitalizace"], start=1):
        session.add(
            HistorickaHospitalizace(
                uraz_id=row.id,
                poradi=poradi,
                zahajeni=obdobi.zahajeni,
                ukonceni=obdobi.ukonceni,
            )
        )
    session.flush()


def _zapsat_souhrn_v_davce(session, davka_id: int, polozka: dict) -> None:
    rok = polozka["rok"]
    mesic = polozka.get("mesic")
    _rok(rok)
    _mesic(mesic)
    pocty = {klic: _volitelny_pocet(polozka.get(klic)) for klic in _SOUHRNNE_POCTY}
    prumer = _volitelny_prumer(polozka.get("prumerna_delka_ukoncene_dpn"))
    if all(hodnota is None for hodnota in pocty.values()) and prumer is None:
        raise HistorickaEvidenceChyba(CHYBA_SOUHRN_UDAJ)
    _overit_hranici_obdobi(session, rok, mesic, None)
    _overit_knihu(session, rok, mesic, None)
    _overit_uraz_proti_souhrnu(session, rok, mesic)
    _overit_souhrn_obdobi(session, rok, mesic, None)
    row = HistorickySouhrnnyUdaj(davka_id=davka_id, rok=rok, mesic=mesic)
    for klic, hodnota in pocty.items():
        setattr(row, klic, hodnota)
    row.prumerna_delka_ukoncene_dpn = None if prumer is None else format(prumer, "f")
    row.klasifikace_zdroju = _volitelny_text(polozka.get("klasifikace_zdroju"))
    row.klasifikace_pricin = _volitelny_text(polozka.get("klasifikace_pricin"))
    session.add(row)
    session.flush()


def _zapsat_vstup_v_davce(session, davka_id: int, polozka: dict) -> None:
    rok = polozka["rok"]
    mesic = polozka.get("mesic")
    _rok(rok)
    _mesic(mesic)
    zamestnanci = _volitelni_zamestnanci(polozka.get("prumerny_pocet_zamestnancu"))
    hodiny = _volitelne_hodiny(polozka.get("odpracovane_hodiny"))
    if zamestnanci is None and hodiny is None:
        raise HistorickaEvidenceChyba(CHYBA_VSTUP_UDAJ)
    _overit_hranici_obdobi(session, rok, mesic, None)
    _overit_vstup_obdobi(session, rok, mesic, None)
    _overit_zivy_vstup(session, rok, mesic)
    session.add(
        HistorickyStatistickyVstup(
            davka_id=davka_id,
            rok=rok,
            mesic=mesic,
            prumerny_pocet_zamestnancu=(
                None if zamestnanci is None else format(zamestnanci, "f")
            ),
            odpracovane_hodiny=hodiny,
        )
    )
    session.flush()


def ulozit_historicky_uraz(
    *,
    davka_id: int,
    rok_vzniku: int,
    uraz_id: int | None = None,
    mesic_vzniku: int | None = None,
    datum_vzniku: date | None = None,
    druh_urazu: str | None = None,
    dpn_stav: str = STAV_NEZJISTENO,
    dpn_od: date | None = None,
    dpn_do: date | None = None,
    znama_delka_dpn: int | None = None,
    dpn_delsi_nez_3: str = STAV_NEZJISTENO,
    dalsi_obdobi_dpn: tuple[ObdobiHistorickeDpn, ...] | list[ObdobiHistorickeDpn] = (),
    stav_hospitalizace: str = STAV_NEZJISTENO,
    hospitalizace: tuple[ObdobiHistorickeHospitalizace, ...]
    | list[ObdobiHistorickeHospitalizace] = (),
    zsu_stav: str = STAV_NEZJISTENO,
    zsu_datum: date | None = None,
    umrti_stav: str = STAV_NEZJISTENO,
    umrti_datum: date | None = None,
    pracoviste: str | None = None,
    charakteristika_pracoviste: str | None = None,
    okres_pracoviste: str | None = None,
    ekonomicka_cinnost_pracoviste: str | None = None,
    uraz_pracoviste_zamestnavatele: str | None = None,
    druh_vykonavane_prace: str | None = None,
    cz_isco_kod: str | None = None,
    cz_isco_nazev: str | None = None,
    pohlavi: str | None = None,
    statni_obcanstvi: str | None = None,
    vztah_k_zamestnavateli: str | None = None,
    druh_zraneni: str | None = None,
    zranena_cast_tela: str | None = None,
    cinnost_pri_urazu: str | None = None,
    zdroj_urazu: str | None = None,
    pricina_urazu: str | None = None,
    klasifikace_zdroju: str | None = None,
    klasifikace_pricin: str | None = None,
    hromadny_uraz: str | None = None,
    celkovy_pocet_zranenych: int | None = None,
    vek_let: int | None = None,
    delka_zamestnani_mesice: int | None = None,
    doba_od_zacatku_smeny: str | None = None,
    cas_urazu: str | None = None,
    misto_urazu: str | None = None,
) -> int:
    """Uloží jeden anonymizovaný historický úraz. Chybějící datum nedoplní."""
    priprava = _pripravit_uraz(
        davka_id=davka_id,
        rok_vzniku=rok_vzniku,
        mesic_vzniku=mesic_vzniku,
        datum_vzniku=datum_vzniku,
        druh_urazu=druh_urazu,
        dpn_stav=dpn_stav,
        dpn_od=dpn_od,
        dpn_do=dpn_do,
        znama_delka_dpn=znama_delka_dpn,
        dpn_delsi_nez_3=dpn_delsi_nez_3,
        dalsi_obdobi_dpn=dalsi_obdobi_dpn,
        stav_hospitalizace=stav_hospitalizace,
        hospitalizace=hospitalizace,
        zsu_stav=zsu_stav,
        zsu_datum=zsu_datum,
        umrti_stav=umrti_stav,
        umrti_datum=umrti_datum,
        pracoviste=pracoviste,
        charakteristika_pracoviste=charakteristika_pracoviste,
        okres_pracoviste=okres_pracoviste,
        ekonomicka_cinnost_pracoviste=ekonomicka_cinnost_pracoviste,
        uraz_pracoviste_zamestnavatele=uraz_pracoviste_zamestnavatele,
        druh_vykonavane_prace=druh_vykonavane_prace,
        cz_isco_kod=cz_isco_kod,
        cz_isco_nazev=cz_isco_nazev,
        pohlavi=pohlavi,
        statni_obcanstvi=statni_obcanstvi,
        vztah_k_zamestnavateli=vztah_k_zamestnavateli,
        druh_zraneni=druh_zraneni,
        zranena_cast_tela=zranena_cast_tela,
        cinnost_pri_urazu=cinnost_pri_urazu,
        zdroj_urazu=zdroj_urazu,
        pricina_urazu=pricina_urazu,
        klasifikace_zdroju=klasifikace_zdroju,
        klasifikace_pricin=klasifikace_pricin,
        hromadny_uraz=hromadny_uraz,
        celkovy_pocet_zranenych=celkovy_pocet_zranenych,
        vek_let=vek_let,
        delka_zamestnani_mesice=delka_zamestnani_mesice,
        doba_od_zacatku_smeny=doba_od_zacatku_smeny,
        cas_urazu=cas_urazu,
        misto_urazu=misto_urazu,
    )
    if uraz_id is not None:
        _kladne_id(uraz_id, CHYBA_URAZ)
    from core.database.session import get_session, transaction
    from moduly.statistiky.sluzby.uplnost_evidence import (
        potvrzeni_dotcena_zmenou_urazu,
        zrusit_potvrzeni_v_session,
    )

    puvodni_rok = puvodni_mesic = puvodni_datum = None
    if uraz_id is not None:
        session = get_session()
        try:
            puvodni = session.get(HistorickyPracovniUraz, uraz_id)
            if puvodni is not None:
                puvodni_rok = puvodni.rok_vzniku
                puvodni_mesic = puvodni.mesic_vzniku
                puvodni_datum = puvodni.datum_vzniku
        finally:
            session.close()
    dotcena = potvrzeni_dotcena_zmenou_urazu(
        puvodni_rok=puvodni_rok,
        puvodni_mesic=puvodni_mesic,
        puvodni_datum=puvodni_datum,
        novy_rok=priprava["rok_vzniku"],
        novy_mesic=priprava["mesic_vzniku"],
        nove_datum=priprava["datum_vzniku"],
    )

    try:
        with transaction() as session:
            _vyzadovat_davku(session, davka_id)
            _overit_hranici_obdobi(
                session,
                priprava["rok_vzniku"],
                priprava["mesic_vzniku"],
                priprava["datum_vzniku"],
            )
            _overit_knihu(
                session,
                priprava["rok_vzniku"],
                priprava["mesic_vzniku"],
                priprava["datum_vzniku"],
            )
            _overit_souhrn_proti_urazu(
                session,
                priprava["rok_vzniku"],
                priprava["mesic_vzniku"],
            )
            if uraz_id is None:
                row = HistorickyPracovniUraz(davka_id=davka_id)
                session.add(row)
            else:
                row = session.get(HistorickyPracovniUraz, uraz_id)
                if row is None or row.davka_id != davka_id:
                    raise HistorickaEvidenceChyba(CHYBA_URAZ)
            for klic, hodnota in priprava.items():
                if klic in {"dalsi_obdobi_dpn", "hospitalizace"}:
                    continue
                setattr(row, klic, hodnota)
            session.flush()
            session.execute(
                delete(HistorickeDpnObdobi).where(HistorickeDpnObdobi.uraz_id == row.id)
            )
            session.execute(
                delete(HistorickaHospitalizace).where(
                    HistorickaHospitalizace.uraz_id == row.id
                )
            )
            for poradi, obdobi in enumerate(priprava["dalsi_obdobi_dpn"], start=1):
                session.add(
                    HistorickeDpnObdobi(
                        uraz_id=row.id,
                        poradi=poradi,
                        zahajeni=obdobi.zahajeni,
                        ukonceni=obdobi.ukonceni,
                    )
                )
            for poradi, obdobi in enumerate(priprava["hospitalizace"], start=1):
                session.add(
                    HistorickaHospitalizace(
                        uraz_id=row.id,
                        poradi=poradi,
                        zahajeni=obdobi.zahajeni,
                        ukonceni=obdobi.ukonceni,
                    )
                )
            zrusit_potvrzeni_v_session(session, dotcena)
            return int(row.id)
    except IntegrityError as exc:
        raise HistorickaEvidenceChyba(_zprava_integrity(exc)) from exc


def nacti_historicke_urazy(davka_id: int | None = None) -> tuple[UlozenyHistorickyUraz, ...]:
    if davka_id is None:
        from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

        snimek = aktualni_snimek()
        if snimek is not None:
            return snimek.historicke_urazy
    return nacti_historicke_urazy_z_databaze(davka_id)


def nacti_historicke_urazy_z_databaze(
    davka_id: int | None = None,
) -> tuple[UlozenyHistorickyUraz, ...]:
    from core.database.session import get_session

    session = get_session()
    try:
        dotaz = select(HistorickyPracovniUraz).order_by(HistorickyPracovniUraz.id)
        if davka_id is not None:
            _kladne_id(davka_id, CHYBA_DAVKA)
            dotaz = dotaz.where(HistorickyPracovniUraz.davka_id == davka_id)
        rows = session.scalars(dotaz).all()
        dpn, hospitalizace = _podrizene_historickych_urazu(
            session,
            tuple(int(row.id) for row in rows),
        )
        return tuple(
            _nacteny_uraz(
                row,
                dpn.get(int(row.id), ()),
                hospitalizace.get(int(row.id), ()),
            )
            for row in rows
        )
    finally:
        session.close()


def ulozit_souhrnny_udaj(
    *,
    davka_id: int,
    rok: int,
    mesic: int | None = None,
    souhrn_id: int | None = None,
    pocet_celkem: int | None = None,
    pocet_bez_dpn: int | None = None,
    pocet_s_dpn: int | None = None,
    pocet_dpn_delsi_nez_3: int | None = None,
    pocet_zavaznych: int | None = None,
    pocet_smrtelnych: int | None = None,
    pocet_zsu: int | None = None,
    pocet_umrti: int | None = None,
    dny_dpn: int | None = None,
    dny_hospitalizace: int | None = None,
    prumerna_delka_ukoncene_dpn: object = None,
    klasifikace_zdroju: str | None = None,
    klasifikace_pricin: str | None = None,
) -> int:
    """Uloží měsíční nebo roční souhrn. None zůstane chybějící hodnotou."""
    _rok(rok)
    _mesic(mesic)
    pocty = {
        "pocet_celkem": _volitelny_pocet(pocet_celkem),
        "pocet_bez_dpn": _volitelny_pocet(pocet_bez_dpn),
        "pocet_s_dpn": _volitelny_pocet(pocet_s_dpn),
        "pocet_dpn_delsi_nez_3": _volitelny_pocet(pocet_dpn_delsi_nez_3),
        "pocet_zavaznych": _volitelny_pocet(pocet_zavaznych),
        "pocet_smrtelnych": _volitelny_pocet(pocet_smrtelnych),
        "pocet_zsu": _volitelny_pocet(pocet_zsu),
        "pocet_umrti": _volitelny_pocet(pocet_umrti),
        "dny_dpn": _volitelny_pocet(dny_dpn),
        "dny_hospitalizace": _volitelny_pocet(dny_hospitalizace),
    }
    prumer = _volitelny_prumer(prumerna_delka_ukoncene_dpn)
    if all(hodnota is None for hodnota in pocty.values()) and prumer is None:
        raise HistorickaEvidenceChyba(CHYBA_SOUHRN_UDAJ)
    if souhrn_id is not None:
        _kladne_id(souhrn_id, CHYBA_ULOZENI)
    from core.database.session import get_session, transaction
    from moduly.statistiky.sluzby.uplnost_evidence import (
        potvrzeni_dotcena_zmenou_souhrnu,
        zrusit_potvrzeni_v_session,
    )

    puvodni_rok = puvodni_mesic = None
    if souhrn_id is not None:
        session = get_session()
        try:
            puvodni = session.get(HistorickySouhrnnyUdaj, souhrn_id)
            if puvodni is not None:
                puvodni_rok = puvodni.rok
                puvodni_mesic = puvodni.mesic
        finally:
            session.close()
    dotcena = potvrzeni_dotcena_zmenou_souhrnu(
        puvodni_rok=puvodni_rok,
        puvodni_mesic=puvodni_mesic,
        novy_rok=rok,
        novy_mesic=mesic,
    )

    try:
        with transaction() as session:
            _vyzadovat_davku(session, davka_id)
            _overit_hranici_obdobi(session, rok, mesic, None)
            _overit_knihu(session, rok, mesic, None)
            _overit_uraz_proti_souhrnu(session, rok, mesic)
            _overit_souhrn_obdobi(session, rok, mesic, souhrn_id)
            if souhrn_id is None:
                row = HistorickySouhrnnyUdaj(davka_id=davka_id)
                session.add(row)
            else:
                row = session.get(HistorickySouhrnnyUdaj, souhrn_id)
                if row is None or row.davka_id != davka_id:
                    raise HistorickaEvidenceChyba(CHYBA_ULOZENI)
            row.rok = rok
            row.mesic = mesic
            for klic, hodnota in pocty.items():
                setattr(row, klic, hodnota)
            row.prumerna_delka_ukoncene_dpn = None if prumer is None else format(prumer, "f")
            row.klasifikace_zdroju = _volitelny_text(klasifikace_zdroju)
            row.klasifikace_pricin = _volitelny_text(klasifikace_pricin)
            session.flush()
            zrusit_potvrzeni_v_session(session, dotcena)
            return int(row.id)
    except IntegrityError as exc:
        raise HistorickaEvidenceChyba(_zprava_integrity(exc)) from exc


def nacti_souhrnne_udaje(davka_id: int | None = None) -> tuple[UlozenySouhrnnyUdaj, ...]:
    if davka_id is None:
        from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

        snimek = aktualni_snimek()
        if snimek is not None:
            return snimek.souhrny
    return nacti_souhrnne_udaje_z_databaze(davka_id)


def nacti_souhrnne_udaje_z_databaze(
    davka_id: int | None = None,
) -> tuple[UlozenySouhrnnyUdaj, ...]:
    from core.database.session import get_session

    session = get_session()
    try:
        dotaz = select(HistorickySouhrnnyUdaj).order_by(
            HistorickySouhrnnyUdaj.rok,
            HistorickySouhrnnyUdaj.mesic,
            HistorickySouhrnnyUdaj.id,
        )
        if davka_id is not None:
            _kladne_id(davka_id, CHYBA_DAVKA)
            dotaz = dotaz.where(HistorickySouhrnnyUdaj.davka_id == davka_id)
        return tuple(_nacteny_souhrn(row) for row in session.scalars(dotaz).all())
    finally:
        session.close()


def ulozit_historicky_vstup(
    *,
    davka_id: int,
    rok: int,
    mesic: int | None = None,
    vstup_id: int | None = None,
    prumerny_pocet_zamestnancu: object = None,
    odpracovane_hodiny: object = None,
) -> int:
    """Uloží měsíční nebo roční historický statistický vstup."""
    _rok(rok)
    _mesic(mesic)
    zamestnanci = _volitelni_zamestnanci(prumerny_pocet_zamestnancu)
    hodiny = _volitelne_hodiny(odpracovane_hodiny)
    if zamestnanci is None and hodiny is None:
        raise HistorickaEvidenceChyba(CHYBA_VSTUP_UDAJ)
    if vstup_id is not None:
        _kladne_id(vstup_id, CHYBA_ULOZENI)
    from core.database.session import transaction

    try:
        with transaction() as session:
            _vyzadovat_davku(session, davka_id)
            _overit_hranici_obdobi(session, rok, mesic, None)
            _overit_vstup_obdobi(session, rok, mesic, vstup_id)
            _overit_zivy_vstup(session, rok, mesic)
            if vstup_id is None:
                row = HistorickyStatistickyVstup(davka_id=davka_id)
                session.add(row)
            else:
                row = session.get(HistorickyStatistickyVstup, vstup_id)
                if row is None or row.davka_id != davka_id:
                    raise HistorickaEvidenceChyba(CHYBA_ULOZENI)
            row.rok = rok
            row.mesic = mesic
            row.prumerny_pocet_zamestnancu = (
                None if zamestnanci is None else format(zamestnanci, "f")
            )
            row.odpracovane_hodiny = hodiny
            session.flush()
            return int(row.id)
    except IntegrityError as exc:
        raise HistorickaEvidenceChyba(_zprava_integrity(exc)) from exc


def nacti_historicke_vstupy(davka_id: int | None = None) -> tuple[UlozenyHistorickyVstup, ...]:
    if davka_id is None:
        from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

        snimek = aktualni_snimek()
        if snimek is not None:
            return snimek.historicke_vstupy
    return nacti_historicke_vstupy_z_databaze(davka_id)


def nacti_historicke_vstupy_z_databaze(
    davka_id: int | None = None,
) -> tuple[UlozenyHistorickyVstup, ...]:
    from core.database.session import get_session

    session = get_session()
    try:
        dotaz = select(HistorickyStatistickyVstup).order_by(
            HistorickyStatistickyVstup.rok,
            HistorickyStatistickyVstup.mesic,
            HistorickyStatistickyVstup.id,
        )
        if davka_id is not None:
            _kladne_id(davka_id, CHYBA_DAVKA)
            dotaz = dotaz.where(HistorickyStatistickyVstup.davka_id == davka_id)
        return tuple(_nacteny_vstup(row) for row in session.scalars(dotaz).all())
    finally:
        session.close()


def overit_hranici_proti_historicke_evidenci(den: date | None) -> None:
    """Odmítne hranici, která by nechala historický údaj v živém období."""
    if den is None:
        return
    if type(den) is not date:
        raise HistorickaEvidenceChyba(CHYBA_HRANICE)
    from core.database.session import get_session

    session = get_session()
    try:
        if _historie_zasahuje_od(session, den):
            raise HistorickaEvidenceChyba(CHYBA_HRANICE_DATA)
    finally:
        session.close()


def overit_zivy_mesicni_vstup(rok: int, mesic: int) -> None:
    """Odmítne živý měsíční vstup, který by překryl historický vstup."""
    from core.database.session import get_session

    session = get_session()
    try:
        if _historicky_vstup_pokryva(session, rok, mesic):
            raise HistorickaEvidenceChyba(CHYBA_ZIVY_VSTUP)
    finally:
        session.close()


def _pripravit_uraz(**udaje) -> dict:
    rok = udaje["rok_vzniku"]
    _rok(rok)
    mesic = udaje["mesic_vzniku"]
    _mesic(mesic)
    datum = udaje["datum_vzniku"]
    if datum is not None and type(datum) is not date:
        raise HistorickaEvidenceChyba(CHYBA_DATUM)
    if datum is not None and datum.year != rok:
        raise HistorickaEvidenceChyba(CHYBA_DATUM_ROK)
    if datum is not None and mesic is not None and datum.month != mesic:
        raise HistorickaEvidenceChyba(CHYBA_DATUM_MESIC)
    if datum is not None and mesic is None:
        mesic = datum.month
    dpn_stav = _stav(udaje["dpn_stav"])
    hospitalizace_stav = _stav(udaje["stav_hospitalizace"])
    zsu_stav = _stav(udaje["zsu_stav"])
    umrti_stav = _stav(udaje["umrti_stav"])
    dpn_od = _volitelne_datum(udaje["dpn_od"])
    dpn_do = _volitelne_datum(udaje["dpn_do"])
    if dpn_od is not None and dpn_do is not None and dpn_do < dpn_od:
        raise HistorickaEvidenceChyba(CHYBA_OBDOBI_PORADI)
    delka = _volitelny_pocet(udaje["znama_delka_dpn"], CHYBA_DELKA)
    nad3 = _stav(udaje.get("dpn_delsi_nez_3", STAV_NEZJISTENO))
    dalsi = _obdobi_dpn(udaje["dalsi_obdobi_dpn"])
    hospitalizace = _obdobi_hospitalizace(udaje["hospitalizace"])
    if dpn_stav == STAV_NE and (
        dpn_od is not None
        or dpn_do is not None
        or dalsi
        or (delka is not None and delka > 0)
    ):
        raise HistorickaEvidenceChyba(CHYBA_DPN_NE)
    _overit_dpn_delsi_nez_3(
        dpn_stav=dpn_stav,
        nad3=nad3,
        delka=delka,
        dpn_od=dpn_od,
        dpn_do=dpn_do,
        dalsi=dalsi,
        druh_urazu=udaje["druh_urazu"],
    )
    zsu_datum = _datum_nasledku(zsu_stav, udaje["zsu_datum"])
    umrti_datum = _datum_nasledku(umrti_stav, udaje["umrti_datum"])
    zdroj = _volitelny_text(udaje["zdroj_urazu"])
    pricina = _volitelny_text(udaje["pricina_urazu"])
    klas_zdroj = _volitelny_text(udaje["klasifikace_zdroju"])
    klas_pricina = _volitelny_text(udaje["klasifikace_pricin"])
    if zdroj is not None and klas_zdroj is None:
        raise HistorickaEvidenceChyba(CHYBA_KLASIFIKACE_ZDROJ)
    if pricina is not None and klas_pricina is None:
        raise HistorickaEvidenceChyba(CHYBA_KLASIFIKACE_PRICINA)
    return {
        "davka_id": udaje["davka_id"],
        "rok_vzniku": rok,
        "mesic_vzniku": mesic,
        "datum_vzniku": datum,
        "druh_urazu": _volitelny_text(udaje["druh_urazu"]),
        "dpn_stav": dpn_stav,
        "dpn_od": dpn_od,
        "dpn_do": dpn_do,
        "znama_delka_dpn": delka,
        "dpn_delsi_nez_3": nad3,
        "dalsi_obdobi_dpn": dalsi,
        "stav_hospitalizace": hospitalizace_stav,
        "hospitalizace": hospitalizace,
        "zsu_stav": zsu_stav,
        "zsu_datum": zsu_datum,
        "umrti_stav": umrti_stav,
        "umrti_datum": umrti_datum,
        "pracoviste": _volitelny_text(udaje["pracoviste"]),
        "charakteristika_pracoviste": _volitelny_text(udaje["charakteristika_pracoviste"]),
        "okres_pracoviste": _volitelny_text(udaje["okres_pracoviste"]),
        "ekonomicka_cinnost_pracoviste": _volitelny_text(
            udaje["ekonomicka_cinnost_pracoviste"]
        ),
        "uraz_pracoviste_zamestnavatele": _volitelny_text(
            udaje["uraz_pracoviste_zamestnavatele"]
        ),
        "druh_vykonavane_prace": _volitelny_text(udaje["druh_vykonavane_prace"]),
        "cz_isco_kod": _volitelny_text(udaje["cz_isco_kod"]),
        "cz_isco_nazev": _volitelny_text(udaje["cz_isco_nazev"]),
        "pohlavi": _volitelny_text(udaje["pohlavi"]),
        "statni_obcanstvi": _volitelny_text(udaje["statni_obcanstvi"]),
        "vztah_k_zamestnavateli": _volitelny_text(udaje["vztah_k_zamestnavateli"]),
        "druh_zraneni": _volitelny_text(udaje["druh_zraneni"]),
        "zranena_cast_tela": _volitelny_text(udaje["zranena_cast_tela"]),
        "cinnost_pri_urazu": _volitelny_text(udaje["cinnost_pri_urazu"]),
        "zdroj_urazu": zdroj,
        "pricina_urazu": pricina,
        "klasifikace_zdroju": klas_zdroj,
        "klasifikace_pricin": klas_pricina,
        "hromadny_uraz": _volitelny_text(udaje["hromadny_uraz"]),
        "celkovy_pocet_zranenych": _volitelny_pocet(udaje["celkovy_pocet_zranenych"]),
        "vek_let": _volitelny_pocet(udaje["vek_let"]),
        "delka_zamestnani_mesice": _volitelny_pocet(udaje["delka_zamestnani_mesice"]),
        "doba_od_zacatku_smeny": _volitelna_doba_smeny(udaje.get("doba_od_zacatku_smeny")),
        "cas_urazu": _volitelny_cas_urazu(udaje.get("cas_urazu")),
        "misto_urazu": _volitelny_text(udaje.get("misto_urazu")),
    }


def _podrizene_historickych_urazu(
    session,
    uraz_ids: tuple[int, ...],
) -> tuple[
    dict[int, tuple[HistorickeDpnObdobi, ...]],
    dict[int, tuple[HistorickaHospitalizace, ...]],
]:
    if not uraz_ids:
        return {}, {}
    dpn_radky = session.scalars(
        select(HistorickeDpnObdobi)
        .where(HistorickeDpnObdobi.uraz_id.in_(uraz_ids))
        .order_by(
            HistorickeDpnObdobi.uraz_id,
            HistorickeDpnObdobi.poradi,
            HistorickeDpnObdobi.id,
        )
    ).all()
    hospitalizace_radky = session.scalars(
        select(HistorickaHospitalizace)
        .where(HistorickaHospitalizace.uraz_id.in_(uraz_ids))
        .order_by(
            HistorickaHospitalizace.uraz_id,
            HistorickaHospitalizace.poradi,
            HistorickaHospitalizace.id,
        )
    ).all()
    dpn: dict[int, list[HistorickeDpnObdobi]] = {}
    hospitalizace: dict[int, list[HistorickaHospitalizace]] = {}
    for row in dpn_radky:
        dpn.setdefault(int(row.uraz_id), []).append(row)
    for row in hospitalizace_radky:
        hospitalizace.setdefault(int(row.uraz_id), []).append(row)
    return (
        {klic: tuple(hodnota) for klic, hodnota in dpn.items()},
        {klic: tuple(hodnota) for klic, hodnota in hospitalizace.items()},
    )


def _nacteny_uraz(
    row: HistorickyPracovniUraz,
    dpn: tuple[HistorickeDpnObdobi, ...],
    hospitalizace: tuple[HistorickaHospitalizace, ...],
) -> UlozenyHistorickyUraz:
    return UlozenyHistorickyUraz(
        id=int(row.id),
        davka_id=int(row.davka_id),
        rok_vzniku=row.rok_vzniku,
        mesic_vzniku=row.mesic_vzniku,
        datum_vzniku=row.datum_vzniku,
        druh_urazu=row.druh_urazu,
        dpn_stav=row.dpn_stav,
        dpn_od=row.dpn_od,
        dpn_do=row.dpn_do,
        znama_delka_dpn=row.znama_delka_dpn,
        dpn_delsi_nez_3=row.dpn_delsi_nez_3 or STAV_NEZJISTENO,
        dalsi_obdobi_dpn=tuple(
            ObdobiHistorickeDpn(polozka.zahajeni, polozka.ukonceni) for polozka in dpn
        ),
        stav_hospitalizace=row.stav_hospitalizace,
        hospitalizace=tuple(
            ObdobiHistorickeHospitalizace(polozka.zahajeni, polozka.ukonceni)
            for polozka in hospitalizace
        ),
        zsu_stav=row.zsu_stav,
        zsu_datum=row.zsu_datum,
        umrti_stav=row.umrti_stav,
        umrti_datum=row.umrti_datum,
        pracoviste=row.pracoviste,
        charakteristika_pracoviste=row.charakteristika_pracoviste,
        okres_pracoviste=row.okres_pracoviste,
        ekonomicka_cinnost_pracoviste=row.ekonomicka_cinnost_pracoviste,
        uraz_pracoviste_zamestnavatele=row.uraz_pracoviste_zamestnavatele,
        druh_vykonavane_prace=row.druh_vykonavane_prace,
        cz_isco_kod=row.cz_isco_kod,
        cz_isco_nazev=row.cz_isco_nazev,
        pohlavi=row.pohlavi,
        statni_obcanstvi=row.statni_obcanstvi,
        vztah_k_zamestnavateli=row.vztah_k_zamestnavateli,
        druh_zraneni=row.druh_zraneni,
        zranena_cast_tela=row.zranena_cast_tela,
        cinnost_pri_urazu=row.cinnost_pri_urazu,
        zdroj_urazu=row.zdroj_urazu,
        pricina_urazu=row.pricina_urazu,
        klasifikace_zdroju=row.klasifikace_zdroju,
        klasifikace_pricin=row.klasifikace_pricin,
        hromadny_uraz=row.hromadny_uraz,
        celkovy_pocet_zranenych=row.celkovy_pocet_zranenych,
        vek_let=row.vek_let,
        delka_zamestnani_mesice=row.delka_zamestnani_mesice,
        doba_od_zacatku_smeny=row.doba_od_zacatku_smeny,
        cas_urazu=row.cas_urazu,
        misto_urazu=row.misto_urazu,
    )


def _nacteny_souhrn(row: HistorickySouhrnnyUdaj) -> UlozenySouhrnnyUdaj:
    prumer = (
        None
        if row.prumerna_delka_ukoncene_dpn is None
        else Decimal(row.prumerna_delka_ukoncene_dpn)
    )
    return UlozenySouhrnnyUdaj(
        id=int(row.id),
        davka_id=int(row.davka_id),
        rok=row.rok,
        mesic=row.mesic,
        pocet_celkem=row.pocet_celkem,
        pocet_bez_dpn=row.pocet_bez_dpn,
        pocet_s_dpn=row.pocet_s_dpn,
        pocet_dpn_delsi_nez_3=row.pocet_dpn_delsi_nez_3,
        pocet_zavaznych=row.pocet_zavaznych,
        pocet_smrtelnych=row.pocet_smrtelnych,
        pocet_zsu=row.pocet_zsu,
        pocet_umrti=row.pocet_umrti,
        dny_dpn=row.dny_dpn,
        dny_hospitalizace=row.dny_hospitalizace,
        prumerna_delka_ukoncene_dpn=prumer,
        klasifikace_zdroju=row.klasifikace_zdroju,
        klasifikace_pricin=row.klasifikace_pricin,
    )


def _nacteny_vstup(row: HistorickyStatistickyVstup) -> UlozenyHistorickyVstup:
    zamestnanci = (
        None
        if row.prumerny_pocet_zamestnancu is None
        else Decimal(row.prumerny_pocet_zamestnancu)
    )
    return UlozenyHistorickyVstup(
        id=int(row.id),
        davka_id=int(row.davka_id),
        rok=row.rok,
        mesic=row.mesic,
        prumerny_pocet_zamestnancu=zamestnanci,
        odpracovane_hodiny=row.odpracovane_hodiny,
    )


def _vyzadovat_davku(session, davka_id: int) -> None:
    _kladne_id(davka_id, CHYBA_DAVKA)
    if session.get(HistorickaImportniDavka, davka_id) is None:
        raise HistorickaEvidenceChyba(CHYBA_DAVKA)


def _hranice(session) -> date | None:
    row = session.get(UlozenaHraniceEvidence, 1)
    if row is None:
        return None
    return row.hranice_zive_evidence


def _overit_hranici_obdobi(
    session,
    rok: int,
    mesic: int | None,
    datum: date | None,
) -> None:
    hranice = _hranice(session)
    if hranice is None:
        return
    if _konec_obdobi(rok, mesic, datum) >= hranice:
        raise HistorickaEvidenceChyba(CHYBA_HRANICE)


def _konec_obdobi(rok: int, mesic: int | None, datum: date | None) -> date:
    if datum is not None:
        return datum
    if mesic is not None:
        return date(rok, mesic, monthrange(rok, mesic)[1])
    return date(rok, 12, 31)


def _overit_knihu(session, rok: int, mesic: int | None, datum: date | None) -> None:
    from moduly.kniha_urazu.modely.accident import Accident

    rows = session.execute(select(Accident.accident_date, Accident.year)).all()
    for accident_date, year in rows:
        if accident_date is not None:
            if _datum_v_obdobi(accident_date, rok, mesic, datum):
                raise HistorickaEvidenceChyba(CHYBA_KNIHA)
        elif year == rok:
            raise HistorickaEvidenceChyba(CHYBA_KNIHA)


def _datum_v_obdobi(
    den: date,
    rok: int,
    mesic: int | None,
    datum: date | None,
) -> bool:
    if datum is not None:
        return den == datum
    if den.year != rok:
        return False
    if mesic is None:
        return True
    return den.month == mesic


def _overit_souhrn_proti_urazu(session, rok: int, mesic: int | None) -> None:
    for row in session.scalars(select(HistorickySouhrnnyUdaj)).all():
        if _obdobi_se_prekryvaji(rok, mesic, row.rok, row.mesic):
            raise HistorickaEvidenceChyba(CHYBA_PREKRYV_URAZ)


def _overit_uraz_proti_souhrnu(session, rok: int, mesic: int | None) -> None:
    for row in session.scalars(select(HistorickyPracovniUraz)).all():
        if _obdobi_se_prekryvaji(rok, mesic, row.rok_vzniku, row.mesic_vzniku):
            raise HistorickaEvidenceChyba(CHYBA_PREKRYV_URAZ)


def _overit_souhrn_obdobi(
    session,
    rok: int,
    mesic: int | None,
    souhrn_id: int | None,
) -> None:
    for row in session.scalars(select(HistorickySouhrnnyUdaj)).all():
        if souhrn_id is not None and row.id == souhrn_id:
            continue
        if row.rok == rok and row.mesic == mesic:
            raise HistorickaEvidenceChyba(CHYBA_PREKRYV_SOUHRN)
        if row.rok == rok and (row.mesic is None or mesic is None):
            raise HistorickaEvidenceChyba(CHYBA_PREKRYV_SOUHRN)


def _overit_vstup_obdobi(
    session,
    rok: int,
    mesic: int | None,
    vstup_id: int | None,
) -> None:
    for row in session.scalars(select(HistorickyStatistickyVstup)).all():
        if vstup_id is not None and row.id == vstup_id:
            continue
        if row.rok == rok and (row.mesic == mesic or row.mesic is None or mesic is None):
            raise HistorickaEvidenceChyba(CHYBA_PREKRYV_VSTUP)


def _overit_zivy_vstup(session, rok: int, mesic: int | None) -> None:
    rows = session.scalars(select(UlozenyMesicniVstup)).all()
    for row in rows:
        if row.rok != rok:
            continue
        if mesic is None or row.mesic == mesic:
            raise HistorickaEvidenceChyba(CHYBA_PREKRYV_ZIVY)


def _historie_zasahuje_od(session, den: date) -> bool:
    for row in session.scalars(select(HistorickyPracovniUraz)).all():
        if _konec_obdobi(row.rok_vzniku, row.mesic_vzniku, row.datum_vzniku) >= den:
            return True
    for row in session.scalars(select(HistorickySouhrnnyUdaj)).all():
        if _konec_obdobi(row.rok, row.mesic, None) >= den:
            return True
    for row in session.scalars(select(HistorickyStatistickyVstup)).all():
        if _konec_obdobi(row.rok, row.mesic, None) >= den:
            return True
    return False


def _historicky_vstup_pokryva(session, rok: int, mesic: int) -> bool:
    for row in session.scalars(select(HistorickyStatistickyVstup)).all():
        if row.rok == rok and (row.mesic is None or row.mesic == mesic):
            return True
    return False


def _obdobi_se_prekryvaji(
    rok_a: int,
    mesic_a: int | None,
    rok_b: int,
    mesic_b: int | None,
) -> bool:
    if rok_a != rok_b:
        return False
    if mesic_a is None or mesic_b is None:
        return True
    return mesic_a == mesic_b


def _obdobi_dpn(value) -> tuple[ObdobiHistorickeDpn, ...]:
    if type(value) not in (tuple, list):
        raise HistorickaEvidenceChyba(CHYBA_OBDOBI)
    vysledek = []
    for polozka in value:
        if type(polozka) is not ObdobiHistorickeDpn:
            raise HistorickaEvidenceChyba(CHYBA_OBDOBI)
        vysledek.append(_overit_obdobi(polozka.zahajeni, polozka.ukonceni, ObdobiHistorickeDpn))
    return tuple(vysledek)


def _obdobi_hospitalizace(value) -> tuple[ObdobiHistorickeHospitalizace, ...]:
    if type(value) not in (tuple, list):
        raise HistorickaEvidenceChyba(CHYBA_OBDOBI)
    vysledek = []
    for polozka in value:
        if type(polozka) is not ObdobiHistorickeHospitalizace:
            raise HistorickaEvidenceChyba(CHYBA_OBDOBI)
        vysledek.append(
            _overit_obdobi(
                polozka.zahajeni,
                polozka.ukonceni,
                ObdobiHistorickeHospitalizace,
            )
        )
    return tuple(vysledek)


def _overit_obdobi(zahajeni, ukonceni, trida):
    zacatek = _volitelne_datum(zahajeni)
    konec = _volitelne_datum(ukonceni)
    if zacatek is None and konec is None:
        raise HistorickaEvidenceChyba(CHYBA_OBDOBI)
    if zacatek is not None and konec is not None and konec < zacatek:
        raise HistorickaEvidenceChyba(CHYBA_OBDOBI_PORADI)
    return trida(zacatek, konec)


def _rok(value: object) -> None:
    if type(value) is not int or value < 1 or value > 9999:
        raise HistorickaEvidenceChyba(CHYBA_ROK)


def _mesic(value: object) -> None:
    if value is None:
        return
    if type(value) is not int or value < 1 or value > 12:
        raise HistorickaEvidenceChyba(CHYBA_MESIC)


def _overit_dpn_delsi_nez_3(
    *,
    dpn_stav: str,
    nad3: str,
    delka: int | None,
    dpn_od: date | None,
    dpn_do: date | None,
    dalsi: tuple[ObdobiHistorickeDpn, ...],
    druh_urazu: object,
) -> None:
    if nad3 == STAV_NEZJISTENO:
        return
    if nad3 == STAV_ANO and dpn_stav != STAV_ANO:
        raise HistorickaEvidenceChyba(CHYBA_DPN_NAD3_STAV)
    if nad3 == STAV_ANO and dpn_stav == STAV_NE:
        raise HistorickaEvidenceChyba(CHYBA_DPN_NE)
    znama = delka
    if znama is None and dpn_od is not None and dpn_do is not None and not dalsi:
        znama = (dpn_do - dpn_od).days + 1
    if znama is not None and (
        (nad3 == STAV_ANO and znama <= 3) or (nad3 == STAV_NE and znama > 3)
    ):
        raise HistorickaEvidenceChyba(CHYBA_DPN_NAD3_DELKA)
    druh = druh_urazu.strip() if type(druh_urazu) is str else ""
    if druh:
        from moduly.statistiky.jadro.druhy import (
            druh_rika_dpn_delsi_nez_3,
            druh_rika_dpn_nepresahujici_3,
        )

        if nad3 == STAV_ANO and druh_rika_dpn_nepresahujici_3(druh):
            raise HistorickaEvidenceChyba(CHYBA_DPN_NAD3_DRUH)
        if nad3 == STAV_NE and druh_rika_dpn_delsi_nez_3(druh):
            raise HistorickaEvidenceChyba(CHYBA_DPN_NAD3_DRUH)


def _stav(value: object) -> str:
    if type(value) is not str or value not in STAVY_NASLEDKU:
        raise HistorickaEvidenceChyba(CHYBA_STAV)
    return value


def _datum_nasledku(stav: str, datum: object) -> date | None:
    den = _volitelne_datum(datum)
    if den is not None and stav != STAV_ANO:
        raise HistorickaEvidenceChyba(CHYBA_DATUM_STAV)
    return den


def _volitelne_datum(value: object) -> date | None:
    if value is None:
        return None
    if type(value) is not date:
        raise HistorickaEvidenceChyba(CHYBA_DATUM)
    return value


def _volitelny_text(value: object) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise HistorickaEvidenceChyba(CHYBA_TEXT)
    text = value.strip()
    return text or None


def _volitelna_doba_smeny(value: object) -> str | None:
    from moduly.kniha_urazu.sluzby.doba_od_zacatku_smeny import (
        normalizovat_dobu_od_zacatku_smeny,
    )

    try:
        return normalizovat_dobu_od_zacatku_smeny(value)
    except ValueError as exc:
        raise HistorickaEvidenceChyba(str(exc)) from exc


def _volitelny_cas_urazu(value: object) -> str | None:
    """Čas vzniku úrazu. Nesmí se zaměnit s dobou od začátku směny."""
    if value is None:
        return None
    if type(value) is not str:
        raise HistorickaEvidenceChyba(CHYBA_CAS_URAZU)
    text = value.strip()
    if not text:
        return None
    if (
        len(text) != 5
        or text[2] != ":"
        or not text[:2].isdigit()
        or not text[3:].isdigit()
    ):
        raise HistorickaEvidenceChyba(CHYBA_CAS_URAZU)
    hodiny = int(text[:2])
    minuty = int(text[3:])
    if hodiny > 23 or minuty > 59:
        raise HistorickaEvidenceChyba(CHYBA_CAS_URAZU)
    return text


def _povinny_text(value: object, chyba: str) -> str:
    text = _volitelny_text(value)
    if text is None:
        raise HistorickaEvidenceChyba(chyba)
    return text


def _volitelny_pocet(value: object, chyba: str = CHYBA_POCET) -> int | None:
    if value is None:
        return None
    if type(value) is bool or type(value) is not int or value < 0:
        raise HistorickaEvidenceChyba(chyba)
    return value


def _volitelny_prumer(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return _nezaporne_desetinne(value)
    except (TypeError, ValueError) as exc:
        raise HistorickaEvidenceChyba(CHYBA_PRUMER) from exc


def _volitelni_zamestnanci(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return _nezaporne_desetinne(value)
    except (TypeError, ValueError) as exc:
        raise HistorickaEvidenceChyba(CHYBA_ZAMESTNANCI) from exc


def _nezaporne_desetinne(value: object) -> Decimal:
    if type(value) is bool or type(value) is float:
        raise TypeError("Hodnota musí být číslo.")
    if type(value) is int:
        number = Decimal(value)
    elif type(value) is str:
        text = value.strip().replace(",", ".")
        if not text:
            raise ValueError("Hodnota chybí.")
        try:
            number = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError("Hodnota není číslo.") from exc
    elif type(value) is Decimal:
        number = value
    else:
        raise TypeError("Hodnota musí být číslo.")
    if not number.is_finite() or number < 0:
        raise ValueError("Hodnota nesmí být záporná.")
    dvoumistne = number.quantize(Decimal("0.01"))
    if dvoumistne != number:
        raise ValueError("Hodnota má nejvýše dvě desetinná místa.")
    return dvoumistne


def _volitelne_hodiny(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is bool or type(value) is not int or value < 0:
        raise HistorickaEvidenceChyba(CHYBA_HODINY)
    return value


def _kladne_id(value: object, chyba: str) -> None:
    if type(value) is not int or value < 1:
        raise HistorickaEvidenceChyba(chyba)


def _zprava_integrity(exc: IntegrityError) -> str:
    text = str(getattr(exc, "orig", exc))
    if "UNIQUE" in text.upper():
        return CHYBA_PREKRYV_SOUHRN
    return CHYBA_ULOZENI
