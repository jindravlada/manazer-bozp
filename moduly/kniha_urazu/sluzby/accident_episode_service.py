"""Správa opakovaných DPN a hospitalizací.

Prvotní DPN zůstává ve sloupcích ``dpn_od`` a ``dpn_do``. Opakovaná období
a hospitalizace se ukládají zvlášť. Délka se do databáze nezapisuje.
Bezprostředně navazující období se při výpočtu berou jako jedno souvislé
období, uložené záznamy se neslučují ani nepřepisují.

Kalendářní dny zahrnují počátek i konec. Probíhající období se k rozhodnému
dni počítá nejvýše do něj. Ukončení v rozhodný den je ukončené období.
Pozdější známé ukončení je k rozhodnému dni ještě probíhající. Zahájení
až po rozhodném dni k němu nemá žádný den.

Hospitalizace je podmnožinou DPN. Její dny se k délce DPN nepřičítají.
Uložení úrazu před změnou prvotní DPN nebo data úrazu volá
``overit_navrzene_udaje_urazu``. Ta použije stejná pravidla a nic nezapisuje.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select

from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    STAV_HOSPITALIZACE_NEZJISTENO,
    STAVY_HOSPITALIZACE,
    Accident,
)
from moduly.kniha_urazu.modely.accident_dpn_evidence import (
    AccidentDpnCareReturn,
    AccidentDpnRecordUpdate,
)
from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod
from moduly.kniha_urazu.modely.accident_hospitalization import AccidentHospitalization

ZDROJ_PRVOTNI = "prvotni"
ZDROJ_OPAKOVANE = "opakovane"

STAV_OBDOBI_UKONCENA = "ukoncena"
STAV_OBDOBI_PROBIHAJICI = "probihajici"
STAV_OBDOBI_NEVZNIKLA = "nevznikla"

CHYBA_URAZ_NENALEZEN = "Pracovní úraz nebyl nalezen."
CHYBA_DPN_NENALEZENO = "Období DPN nebylo nalezeno."
CHYBA_HOSPITALIZACE_NENALEZENA = "Hospitalizace nebyla nalezena."
CHYBA_BEZ_ZAHAJENI = "Období musí mít datum zahájení."
CHYBA_UKONCENI_BEZ_ZAHAJENI = "Datum ukončení nelze uložit bez data zahájení."
CHYBA_UKONCENI_PRED_ZAHAJENIM = "Datum ukončení nesmí být před datem zahájení."
CHYBA_DPN_BEZ_PRVOTNI = "Opakovanou DPN nelze evidovat bez prvotní DPN."
CHYBA_PRVOTNI_NEPLATNA = "Prvotní DPN má neplatné datum."
CHYBA_DPN_PREDCHOZI_NEUKONCENA = "Další DPN lze přidat až po ukončení předchozí."
CHYBA_DPN_PREKRYV = "Období DPN se nesmějí překrývat."
CHYBA_DPN_POSLEDNI = "Probíhající DPN musí být poslední období."
CHYBA_HOSPITALIZACE_PREKRYV = "Období hospitalizace se nesmějí překrývat."
CHYBA_DPN_PRED_URAZEM = (
    "Zahájení opakované DPN nesmí předcházet datu pracovního úrazu."
)
CHYBA_PRVOTNI_PRED_URAZEM = (
    "Zahájení prvotní DPN nesmí předcházet datu pracovního úrazu."
)
SLOUPCE_VAZBY_OBDOBI = ("dpn_od", "dpn_do", "accident_date")
CHYBA_DPN_PRED_PRVOTNI = "Opakovaná DPN nesmí časově předcházet prvotní DPN."
CHYBA_HOSPITALIZACE_STAV = (
    "Při evidované hospitalizaci nelze stav změnit na Ne nebo Nezjištěno."
)
CHYBA_HOSPITALIZACE_PRED_URAZEM = (
    "Hospitalizace nesmí předcházet datu pracovního úrazu."
)
CHYBA_HOSPITALIZACE_MIMO_DPN = (
    "Hospitalizace musí spadat do souvislé pracovní neschopnosti."
)
CHYBA_HOSPITALIZACE_BEZ_DPN = "Probíhající hospitalizace vyžaduje probíhající DPN."
CHYBA_DPN_HOSPITALIZACE = (
    "Změna DPN by byla v rozporu s evidovanou hospitalizací."
)
CHYBA_EVIDENCE = (
    "Období má navázanou evidenci aktualizace nebo péče. "
    "Odstranění vyžaduje výslovné potvrzení."
)
CHYBA_STAV = "Neplatný stav hospitalizace."
CHYBA_ROZHODNY = "Rozhodný den musí být datum."


class ObdobiChyba(Exception):
    """Odmítnutý zápis období. Databáze zůstane beze změny."""


@dataclass(frozen=True)
class _Interval:
    zdroj: str
    period_id: int | None
    poradi: int | None
    zahajeni: date | None
    ukonceni: date | None

    @property
    def platny(self) -> bool:
        return self.zahajeni is not None and (
            self.ukonceni is None or self.ukonceni >= self.zahajeni
        )


@dataclass(frozen=True)
class NeplatneObdobi:
    zdroj: str
    period_id: int | None
    poradi: int | None
    zahajeni: date | None
    ukonceni: date | None
    duvod: str


@dataclass(frozen=True)
class ObdobiVypoctu:
    zdroj: str
    period_id: int | None
    poradi: int | None
    zahajeni: date
    ukonceni: date | None
    stav: str
    delka: int | None
    delka_k_rozhodnemu_dni: int

    @property
    def ukoncena(self) -> bool:
        return self.stav == STAV_OBDOBI_UKONCENA

    @property
    def probihajici(self) -> bool:
        return self.stav == STAV_OBDOBI_PROBIHAJICI


@dataclass(frozen=True)
class SouvisleObdobi:
    zahajeni: date
    ukonceni: date | None
    odkazy: tuple[tuple[str, int | None], ...]
    stav: str
    delka: int | None
    delka_k_rozhodnemu_dni: int

    @property
    def probihajici(self) -> bool:
        return self.stav == STAV_OBDOBI_PROBIHAJICI


@dataclass(frozen=True)
class PrehledDpn:
    accident_id: int
    rozhodny_den: date
    obdobi: tuple[ObdobiVypoctu, ...]
    souvisla_obdobi: tuple[SouvisleObdobi, ...]
    neplatna_obdobi: tuple[NeplatneObdobi, ...]
    prekryv: bool
    celkova_delka_k_rozhodnemu_dni: int | None

    @property
    def probihajici(self) -> bool:
        return any(obdobi.probihajici for obdobi in self.obdobi)


@dataclass(frozen=True)
class PrehledHospitalizace:
    accident_id: int
    rozhodny_den: date
    stav: str
    obdobi: tuple[ObdobiVypoctu, ...]
    souvisla_obdobi: tuple[SouvisleObdobi, ...]
    neplatna_obdobi: tuple[NeplatneObdobi, ...]
    prekryv: bool
    celkova_delka_k_rozhodnemu_dni: int | None
    nejdelsi_souvisla_delka_k_rozhodnemu_dni: int | None

    @property
    def probihajici(self) -> bool:
        return any(obdobi.probihajici for obdobi in self.obdobi)


def _transaction():
    from core.database.session import transaction

    return transaction()


def _rozhodny_den(value: date) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ObdobiChyba(CHYBA_ROZHODNY)
    return value


def _datum_obdobi(value: date | None, *, zahajeni: bool) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ObdobiChyba(
            CHYBA_BEZ_ZAHAJENI if zahajeni else CHYBA_UKONCENI_PRED_ZAHAJENIM
        )
    return value


def _overit_zadany_interval(zahajeni: date | None, ukonceni: date | None) -> None:
    if zahajeni is None and ukonceni is not None:
        raise ObdobiChyba(CHYBA_UKONCENI_BEZ_ZAHAJENI)
    if zahajeni is None:
        raise ObdobiChyba(CHYBA_BEZ_ZAHAJENI)
    if ukonceni is not None and ukonceni < zahajeni:
        raise ObdobiChyba(CHYBA_UKONCENI_PRED_ZAHAJENIM)


def _duvod_neplatnosti(interval: _Interval) -> str:
    if interval.zahajeni is None and interval.ukonceni is not None:
        return CHYBA_UKONCENI_BEZ_ZAHAJENI
    if interval.zahajeni is None:
        return CHYBA_BEZ_ZAHAJENI
    return CHYBA_UKONCENI_PRED_ZAHAJENIM


def _delka(zacatek: date, konec: date) -> int:
    return (konec - zacatek).days + 1


def _delka_k_dni(zacatek: date, konec: date | None, rozhodny: date) -> int:
    if zacatek > rozhodny:
        return 0
    mez = rozhodny if konec is None or konec > rozhodny else konec
    return _delka(zacatek, mez)


def _stav_obdobi(zacatek: date, konec: date | None, rozhodny: date) -> str:
    if zacatek > rozhodny:
        return STAV_OBDOBI_NEVZNIKLA
    if konec is None or konec > rozhodny:
        return STAV_OBDOBI_PROBIHAJICI
    return STAV_OBDOBI_UKONCENA


def _vypocet(interval: _Interval, rozhodny: date) -> ObdobiVypoctu:
    zahajeni = interval.zahajeni
    ukonceni = interval.ukonceni
    assert zahajeni is not None
    return ObdobiVypoctu(
        zdroj=interval.zdroj,
        period_id=interval.period_id,
        poradi=interval.poradi,
        zahajeni=zahajeni,
        ukonceni=ukonceni,
        stav=_stav_obdobi(zahajeni, ukonceni, rozhodny),
        delka=None if ukonceni is None else _delka(zahajeni, ukonceni),
        delka_k_rozhodnemu_dni=_delka_k_dni(zahajeni, ukonceni, rozhodny),
    )


def _seradit(intervaly: list[_Interval]) -> list[_Interval]:
    return sorted(
        intervaly,
        key=lambda interval: (interval.zahajeni or date.min, interval.period_id or 0),
    )


def _prekryvaji_se(levy: _Interval, pravy: _Interval) -> bool:
    if levy.zahajeni is None or pravy.zahajeni is None:
        return False
    if levy.ukonceni is None:
        return True
    return pravy.zahajeni <= levy.ukonceni


def _ma_prekryv(intervaly: list[_Interval]) -> bool:
    serazene = _seradit(intervaly)
    return any(
        _prekryvaji_se(serazene[index], serazene[index + 1])
        for index in range(len(serazene) - 1)
    )


def _otevrena_neni_posledni(intervaly: list[_Interval]) -> bool:
    serazene = _seradit(intervaly)
    return any(interval.ukonceni is None for interval in serazene[:-1])


def _souvisla(
    obdobi: tuple[ObdobiVypoctu, ...],
    rozhodny: date,
) -> tuple[SouvisleObdobi, ...]:
    if not obdobi:
        return ()
    skupiny: list[list[ObdobiVypoctu]] = [[obdobi[0]]]
    for polozka in obdobi[1:]:
        predchozi = skupiny[-1][-1]
        navazuje = (
            predchozi.ukonceni is not None
            and polozka.zahajeni == predchozi.ukonceni + timedelta(days=1)
        )
        if navazuje:
            skupiny[-1].append(polozka)
        else:
            skupiny.append([polozka])
    vysledek: list[SouvisleObdobi] = []
    for skupina in skupiny:
        zahajeni = skupina[0].zahajeni
        ukonceni = skupina[-1].ukonceni
        vysledek.append(
            SouvisleObdobi(
                zahajeni=zahajeni,
                ukonceni=ukonceni,
                odkazy=tuple((polozka.zdroj, polozka.period_id) for polozka in skupina),
                stav=_stav_obdobi(zahajeni, ukonceni, rozhodny),
                delka=None if ukonceni is None else _delka(zahajeni, ukonceni),
                delka_k_rozhodnemu_dni=_delka_k_dni(zahajeni, ukonceni, rozhodny),
            )
        )
    return tuple(vysledek)


def _rozdelit(
    intervaly: list[_Interval],
) -> tuple[list[_Interval], tuple[NeplatneObdobi, ...]]:
    platne: list[_Interval] = []
    neplatna: list[NeplatneObdobi] = []
    for interval in intervaly:
        if interval.platny:
            platne.append(interval)
            continue
        neplatna.append(
            NeplatneObdobi(
                zdroj=interval.zdroj,
                period_id=interval.period_id,
                poradi=interval.poradi,
                zahajeni=interval.zahajeni,
                ukonceni=interval.ukonceni,
                duvod=_duvod_neplatnosti(interval),
            )
        )
    return platne, tuple(neplatna)


def _sestavit(
    intervaly: list[_Interval],
    rozhodny: date,
) -> tuple[
    tuple[ObdobiVypoctu, ...],
    tuple[SouvisleObdobi, ...],
    tuple[NeplatneObdobi, ...],
    bool,
    int | None,
]:
    platne, neplatna = _rozdelit(intervaly)
    serazene = _seradit(platne)
    prekryv = _ma_prekryv(serazene)
    obdobi = tuple(_vypocet(interval, rozhodny) for interval in serazene)
    if neplatna or prekryv:
        return obdobi, (), neplatna, prekryv, None
    souvisla = _souvisla(obdobi, rozhodny)
    celkem = sum(polozka.delka_k_rozhodnemu_dni for polozka in obdobi)
    return obdobi, souvisla, neplatna, False, celkem


def _prvotni_interval(accident: Accident) -> _Interval | None:
    if accident.dpn_od is None and accident.dpn_do is None:
        return None
    return _Interval(
        ZDROJ_PRVOTNI,
        None,
        None,
        accident.dpn_od,
        accident.dpn_do,
    )


def _interval_dpn(period: AccidentDpnPeriod) -> _Interval:
    return _Interval(
        ZDROJ_OPAKOVANE,
        period.id,
        period.poradi,
        period.zahajeni,
        period.ukonceni,
    )


def _interval_hospitalizace(period: AccidentHospitalization) -> _Interval:
    return _Interval(
        "hospitalizace",
        period.id,
        period.poradi,
        period.zahajeni,
        period.ukonceni,
    )


def _nacti_dpn_intervaly(session, accident: Accident) -> list[_Interval]:
    rows = session.scalars(
        select(AccidentDpnPeriod)
        .where(AccidentDpnPeriod.accident_id == accident.id)
        .order_by(AccidentDpnPeriod.poradi, AccidentDpnPeriod.id)
    ).all()
    intervaly: list[_Interval] = []
    prvotni = _prvotni_interval(accident)
    if prvotni is not None:
        intervaly.append(prvotni)
    intervaly.extend(_interval_dpn(row) for row in rows)
    return intervaly


def _nacti_hospitalizace(session, accident_id: int) -> list[AccidentHospitalization]:
    return list(
        session.scalars(
            select(AccidentHospitalization)
            .where(AccidentHospitalization.accident_id == accident_id)
            .order_by(AccidentHospitalization.poradi, AccidentHospitalization.id)
        ).all()
    )


def _prehled_dpn(session, accident: Accident, rozhodny: date) -> PrehledDpn:
    obdobi, souvisla, neplatna, prekryv, celkem = _sestavit(
        _nacti_dpn_intervaly(session, accident),
        rozhodny,
    )
    return PrehledDpn(
        accident_id=accident.id,
        rozhodny_den=rozhodny,
        obdobi=obdobi,
        souvisla_obdobi=souvisla,
        neplatna_obdobi=neplatna,
        prekryv=prekryv,
        celkova_delka_k_rozhodnemu_dni=celkem,
    )


def _prehled_hospitalizace(
    session,
    accident: Accident,
    rozhodny: date,
) -> PrehledHospitalizace:
    intervaly = [
        _interval_hospitalizace(row)
        for row in _nacti_hospitalizace(session, accident.id)
    ]
    obdobi, souvisla, neplatna, prekryv, celkem = _sestavit(intervaly, rozhodny)
    nejdelsi = None
    if celkem is not None:
        nejdelsi = max(
            (span.delka_k_rozhodnemu_dni for span in souvisla),
            default=0,
        )
    return PrehledHospitalizace(
        accident_id=accident.id,
        rozhodny_den=rozhodny,
        stav=accident.stav_hospitalizace,
        obdobi=obdobi,
        souvisla_obdobi=souvisla,
        neplatna_obdobi=neplatna,
        prekryv=prekryv,
        celkova_delka_k_rozhodnemu_dni=celkem,
        nejdelsi_souvisla_delka_k_rozhodnemu_dni=nejdelsi,
    )


def _uraz(session, accident_id: int) -> Accident:
    accident = session.get(Accident, accident_id)
    if accident is None:
        raise ObdobiChyba(CHYBA_URAZ_NENALEZEN)
    return accident


def _dalsi_poradi(session, model, accident_id: int) -> int:
    current = session.scalar(
        select(func.max(model.poradi)).where(model.accident_id == accident_id)
    )
    return int(current or 0) + 1


def _je_probihajici(zacatek: date, konec: date | None, rozhodny: date) -> bool:
    return zacatek <= rozhodny and (konec is None or konec > rozhodny)


def _souvisle_rozsahy(
    intervaly: list[_Interval],
) -> list[tuple[date, date | None]]:
    """Rozsahy bezprostředně navazujících platných období. Překryv rozsah nedá."""
    platne, _neplatna = _rozdelit(intervaly)
    serazene = _seradit(platne)
    if not serazene or _ma_prekryv(serazene):
        return []
    skupiny: list[list[_Interval]] = [[serazene[0]]]
    for interval in serazene[1:]:
        predchozi = skupiny[-1][-1]
        navazuje = (
            predchozi.ukonceni is not None
            and interval.zahajeni == predchozi.ukonceni + timedelta(days=1)
        )
        if navazuje:
            skupiny[-1].append(interval)
        else:
            skupiny.append([interval])
    rozsahy: list[tuple[date, date | None]] = []
    for skupina in skupiny:
        zahajeni = skupina[0].zahajeni
        assert zahajeni is not None
        rozsahy.append((zahajeni, skupina[-1].ukonceni))
    return rozsahy


def _hospitalizace_je_uvnitr(
    zahajeni: date,
    ukonceni: date | None,
    rozsahy: list[tuple[date, date | None]],
) -> bool:
    for zacatek, konec in rozsahy:
        if zahajeni < zacatek:
            continue
        if ukonceni is None:
            if konec is None:
                return True
            continue
        if konec is None or ukonceni <= konec:
            return True
    return False


def _zahajeni_pred_urazem(zahajeni: date, accident: Accident) -> bool:
    return accident.accident_date is not None and zahajeni < accident.accident_date


def _probiha(
    zahajeni: date,
    ukonceni: date | None,
    rozhodny: date | None,
) -> bool:
    """Bez rozhodného dne je probíhající jen období, které nemá uložené ukončení."""
    if rozhodny is None:
        return ukonceni is None
    return _je_probihajici(zahajeni, ukonceni, rozhodny)


def _overit_chronologii_opakovane(
    accident: Accident,
    intervaly: list[_Interval],
) -> None:
    prvotni = next(
        (
            interval
            for interval in intervaly
            if interval.zdroj == ZDROJ_PRVOTNI and interval.platny
        ),
        None,
    )
    for interval in intervaly:
        if interval.zdroj != ZDROJ_OPAKOVANE or not interval.platny:
            continue
        zahajeni = interval.zahajeni
        assert zahajeni is not None
        if _zahajeni_pred_urazem(zahajeni, accident):
            raise ObdobiChyba(CHYBA_DPN_PRED_URAZEM)
        if (
            prvotni is not None
            and prvotni.zahajeni is not None
            and zahajeni < prvotni.zahajeni
        ):
            raise ObdobiChyba(CHYBA_DPN_PRED_PRVOTNI)


def _overit_jednu_hospitalizaci_vuci_dpn(
    accident: Accident,
    hospitalizace: _Interval,
    dpn_intervaly: list[_Interval],
    rozhodny: date | None,
) -> None:
    zahajeni = hospitalizace.zahajeni
    if zahajeni is None:
        raise ObdobiChyba(CHYBA_BEZ_ZAHAJENI)
    if _zahajeni_pred_urazem(zahajeni, accident):
        raise ObdobiChyba(CHYBA_HOSPITALIZACE_PRED_URAZEM)
    platne, _neplatna = _rozdelit(dpn_intervaly)
    dpn_probiha = any(
        interval.zahajeni is not None
        and _probiha(interval.zahajeni, interval.ukonceni, rozhodny)
        for interval in platne
    )
    if _probiha(zahajeni, hospitalizace.ukonceni, rozhodny) and not dpn_probiha:
        raise ObdobiChyba(CHYBA_HOSPITALIZACE_BEZ_DPN)
    if not _hospitalizace_je_uvnitr(
        zahajeni,
        hospitalizace.ukonceni,
        _souvisle_rozsahy(dpn_intervaly),
    ):
        raise ObdobiChyba(CHYBA_HOSPITALIZACE_MIMO_DPN)


def _overit_hospitalizace_vuci_dpn(
    accident: Accident,
    hospitalizace: list[_Interval],
    dpn_intervaly: list[_Interval],
    rozhodny: date | None,
    *,
    zmena_dpn: bool,
) -> None:
    for interval in hospitalizace:
        if not interval.platny:
            continue
        try:
            _overit_jednu_hospitalizaci_vuci_dpn(
                accident,
                interval,
                dpn_intervaly,
                rozhodny,
            )
        except ObdobiChyba as chyba:
            if zmena_dpn and str(chyba) != CHYBA_HOSPITALIZACE_PRED_URAZEM:
                raise ObdobiChyba(CHYBA_DPN_HOSPITALIZACE) from None
            raise


def _overit_dpn_pred_pridanim(session, accident: Accident, nove: _Interval) -> None:
    _overit_zadany_interval(nove.zahajeni, nove.ukonceni)
    prvotni = _prvotni_interval(accident)
    if prvotni is None:
        raise ObdobiChyba(CHYBA_DPN_BEZ_PRVOTNI)
    if not prvotni.platny:
        raise ObdobiChyba(CHYBA_PRVOTNI_NEPLATNA)
    existujici = _nacti_dpn_intervaly(session, accident)
    if any(interval.platny and interval.ukonceni is None for interval in existujici):
        raise ObdobiChyba(CHYBA_DPN_PREDCHOZI_NEUKONCENA)
    _overit_soubor_dpn([*existujici, nove], accident)


def _overit_dpn_po_uprave(intervaly: list[_Interval], accident: Accident) -> None:
    _overit_soubor_dpn(intervaly, accident)


def _overit_soubor_dpn(intervaly: list[_Interval], accident: Accident) -> None:
    platne, neplatna = _rozdelit(intervaly)
    if any(polozka.zdroj == ZDROJ_PRVOTNI for polozka in neplatna):
        raise ObdobiChyba(CHYBA_PRVOTNI_NEPLATNA)
    if neplatna:
        raise ObdobiChyba(neplatna[0].duvod)
    if _otevrena_neni_posledni(platne):
        raise ObdobiChyba(CHYBA_DPN_POSLEDNI)
    if _ma_prekryv(platne):
        raise ObdobiChyba(CHYBA_DPN_PREKRYV)
    _overit_chronologii_opakovane(accident, platne)


def _overit_hospitalizace(intervaly: list[_Interval]) -> None:
    platne, neplatna = _rozdelit(intervaly)
    if neplatna:
        raise ObdobiChyba(neplatna[0].duvod)
    if _ma_prekryv(platne):
        raise ObdobiChyba(CHYBA_HOSPITALIZACE_PREKRYV)


def _ma_evidenci(session, period_id: int) -> bool:
    updates = session.scalar(
        select(func.count())
        .select_from(AccidentDpnRecordUpdate)
        .where(AccidentDpnRecordUpdate.period_id == period_id)
    )
    care = session.scalar(
        select(func.count())
        .select_from(AccidentDpnCareReturn)
        .where(AccidentDpnCareReturn.period_id == period_id)
    )
    return bool(updates or care)


def _dpn_perioda(session, accident_id: int, period_id: int) -> AccidentDpnPeriod:
    period = session.get(AccidentDpnPeriod, period_id)
    if period is None or period.accident_id != accident_id:
        raise ObdobiChyba(CHYBA_DPN_NENALEZENO)
    return period


def _hospitalizace_perioda(
    session,
    accident_id: int,
    period_id: int,
) -> AccidentHospitalization:
    period = session.get(AccidentHospitalization, period_id)
    if period is None or period.accident_id != accident_id:
        raise ObdobiChyba(CHYBA_HOSPITALIZACE_NENALEZENA)
    return period


def _overit_prvotni_vuci_urazu(
    accident: Accident,
    prvotni: _Interval | None,
) -> None:
    if prvotni is None or not prvotni.platny or prvotni.zahajeni is None:
        return
    if _zahajeni_pred_urazem(prvotni.zahajeni, accident):
        raise ObdobiChyba(CHYBA_PRVOTNI_PRED_URAZEM)


def _overit_navrzene_udaje(session, accident: Accident) -> None:
    """Ověří navržené sloupce proti uloženým obdobím. Do databáze nezapisuje."""
    if accident.id is None:
        return
    opakovane = list(
        session.scalars(
            select(AccidentDpnPeriod)
            .where(AccidentDpnPeriod.accident_id == accident.id)
            .order_by(AccidentDpnPeriod.poradi, AccidentDpnPeriod.id)
        ).all()
    )
    hospitalizace = _nacti_hospitalizace(session, accident.id)
    if not opakovane and not hospitalizace:
        return
    intervaly: list[_Interval] = []
    prvotni = _prvotni_interval(accident)
    if prvotni is not None:
        intervaly.append(prvotni)
    intervaly.extend(_interval_dpn(row) for row in opakovane)
    if opakovane and prvotni is None:
        raise ObdobiChyba(CHYBA_DPN_BEZ_PRVOTNI)
    if intervaly:
        _overit_soubor_dpn(intervaly, accident)
    _overit_prvotni_vuci_urazu(accident, prvotni)
    _overit_hospitalizace_vuci_dpn(
        accident,
        [_interval_hospitalizace(row) for row in hospitalizace],
        intervaly,
        None,
        zmena_dpn=True,
    )


@dataclass(frozen=True)
class NavrhOpakovaneDpn:
    """Jedno opakované období v návrhu editoru.

    ``period_id`` ponechává existující záznam. Nové období má ``None``.
    ``odstranit`` označuje smazání až při uložení, bez nového vytvoření řádku.
    """

    period_id: int | None
    zahajeni: date | None
    ukonceni: date | None
    odstranit: bool = False
    potvrdit_odstraneni_evidence: bool = False


@dataclass(frozen=True)
class NavrhHospitalizace:
    """Jedna hospitalizace v návrhu editoru.

    ``period_id`` ponechává existující záznam. Nové období má ``None``.
    ``odstranit`` označuje smazání až při uložení.
    """

    period_id: int | None
    zahajeni: date | None
    ukonceni: date | None
    odstranit: bool = False


@dataclass(frozen=True)
class ZmenyObdobi:
    """Změny období v jedné transakci uložení úrazu.

    ``None`` znamená, že se příslušná evidence v této transakci nemění.
    Prázdný seznam je návrh bez období a uložené řádky odstraní.
    """

    opakovane_dpn: tuple[NavrhOpakovaneDpn, ...] | None = None
    hospitalizace: tuple[NavrhHospitalizace, ...] | None = None


def _nosic_udaju(
    accident_id: int | None,
    accident_date: date | None,
    dpn_od: date | None,
    dpn_do: date | None,
    stav_hospitalizace: str | None = None,
) -> Accident:
    nosic = Accident(
        id=accident_id,
        year=2000,
        number="",
        accident_date=accident_date,
        dpn_od=dpn_od,
        dpn_do=dpn_do,
    )
    if stav_hospitalizace:
        nosic.stav_hospitalizace = stav_hospitalizace
    return nosic


def _polozka_navrhu(polozka: NavrhOpakovaneDpn | dict) -> NavrhOpakovaneDpn:
    if isinstance(polozka, NavrhOpakovaneDpn):
        return polozka
    if not isinstance(polozka, dict):
        raise ObdobiChyba(CHYBA_DPN_NENALEZENO)
    return NavrhOpakovaneDpn(
        period_id=polozka.get("period_id"),
        zahajeni=polozka.get("zahajeni"),
        ukonceni=polozka.get("ukonceni"),
        odstranit=bool(polozka.get("odstranit")),
        potvrdit_odstraneni_evidence=bool(
            polozka.get("potvrdit_odstraneni_evidence")
        ),
    )


def _normalizuj_navrh(
    opakovane: list[NavrhOpakovaneDpn | dict],
) -> list[NavrhOpakovaneDpn]:
    navrh: list[NavrhOpakovaneDpn] = []
    for polozka in opakovane:
        zaznam = _polozka_navrhu(polozka)
        zahajeni = _datum_obdobi(zaznam.zahajeni, zahajeni=True)
        ukonceni = _datum_obdobi(zaznam.ukonceni, zahajeni=False)
        if not zaznam.odstranit:
            _overit_zadany_interval(zahajeni, ukonceni)
        navrh.append(
            NavrhOpakovaneDpn(
                period_id=zaznam.period_id,
                zahajeni=zahajeni,
                ukonceni=ukonceni,
                odstranit=zaznam.odstranit,
                potvrdit_odstraneni_evidence=zaznam.potvrdit_odstraneni_evidence,
            )
        )
    return navrh


def _ulozene_dpn(session, accident_id: int | None) -> list[AccidentDpnPeriod]:
    if accident_id is None:
        return []
    return list(
        session.scalars(
            select(AccidentDpnPeriod)
            .where(AccidentDpnPeriod.accident_id == accident_id)
            .order_by(AccidentDpnPeriod.poradi, AccidentDpnPeriod.id)
        ).all()
    )


def _intervaly_navrhu(
    accident: Accident,
    navrh: list[NavrhOpakovaneDpn],
) -> list[_Interval]:
    intervaly: list[_Interval] = []
    prvotni = _prvotni_interval(accident)
    if prvotni is not None:
        intervaly.append(prvotni)
    for polozka in navrh:
        if polozka.odstranit:
            continue
        intervaly.append(
            _Interval(
                ZDROJ_OPAKOVANE,
                polozka.period_id,
                None,
                polozka.zahajeni,
                polozka.ukonceni,
            )
        )
    return intervaly


def _polozka_hospitalizace(polozka: NavrhHospitalizace | dict) -> NavrhHospitalizace:
    if isinstance(polozka, NavrhHospitalizace):
        return polozka
    if not isinstance(polozka, dict):
        raise ObdobiChyba(CHYBA_HOSPITALIZACE_NENALEZENA)
    return NavrhHospitalizace(
        period_id=polozka.get("period_id"),
        zahajeni=polozka.get("zahajeni"),
        ukonceni=polozka.get("ukonceni"),
        odstranit=bool(polozka.get("odstranit")),
    )


def _normalizuj_navrh_hospitalizace(
    hospitalizace: list[NavrhHospitalizace | dict],
) -> list[NavrhHospitalizace]:
    navrh: list[NavrhHospitalizace] = []
    for polozka in hospitalizace:
        zaznam = _polozka_hospitalizace(polozka)
        zahajeni = _datum_obdobi(zaznam.zahajeni, zahajeni=True)
        ukonceni = _datum_obdobi(zaznam.ukonceni, zahajeni=False)
        if not zaznam.odstranit:
            _overit_zadany_interval(zahajeni, ukonceni)
        navrh.append(
            NavrhHospitalizace(
                period_id=zaznam.period_id,
                zahajeni=zahajeni,
                ukonceni=ukonceni,
                odstranit=zaznam.odstranit,
            )
        )
    return navrh


def _intervaly_hospitalizace_navrhu(
    navrh: list[NavrhHospitalizace],
) -> list[_Interval]:
    return [
        _Interval(
            "hospitalizace",
            polozka.period_id,
            None,
            polozka.zahajeni,
            polozka.ukonceni,
        )
        for polozka in navrh
        if not polozka.odstranit
    ]


def _overit_stav_hospitalizace(stav: str | None, pocet_obdobi: int) -> None:
    if stav is None:
        return
    if not stav:
        stav = STAV_HOSPITALIZACE_NEZJISTENO
    if stav not in STAVY_HOSPITALIZACE:
        raise ObdobiChyba(CHYBA_STAV)
    if pocet_obdobi and stav in (
        STAV_HOSPITALIZACE_NE,
        STAV_HOSPITALIZACE_NEZJISTENO,
    ):
        raise ObdobiChyba(CHYBA_HOSPITALIZACE_STAV)


def _overit_navrh_v_session(
    session,
    accident: Accident,
    navrh: list[NavrhOpakovaneDpn] | None,
    navrh_hospitalizace: list[NavrhHospitalizace] | None = None,
    *,
    zmena_dpn: bool = True,
) -> None:
    stored = _ulozene_dpn(session, accident.id)
    if navrh is not None:
        stored_ids = {row.id for row in stored}
        kept_ids = {
            polozka.period_id
            for polozka in navrh
            if not polozka.odstranit and polozka.period_id is not None
        }
        for polozka in navrh:
            if polozka.period_id is None:
                continue
            if polozka.period_id not in stored_ids:
                raise ObdobiChyba(CHYBA_DPN_NENALEZENO)
        potvrzene = {
            polozka.period_id
            for polozka in navrh
            if polozka.odstranit
            and polozka.potvrdit_odstraneni_evidence
            and polozka.period_id is not None
        }
        for row in stored:
            if row.id in kept_ids:
                continue
            if _ma_evidenci(session, row.id) and row.id not in potvrzene:
                raise ObdobiChyba(CHYBA_EVIDENCE)
        ponechane = [polozka for polozka in navrh if not polozka.odstranit]
        intervaly = _intervaly_navrhu(accident, navrh)
    else:
        ponechane = stored
        intervaly = _nacti_dpn_intervaly(session, accident) if accident.id else []
        if not accident.id:
            prvotni = _prvotni_interval(accident)
            if prvotni is not None:
                intervaly = [prvotni]
    if navrh_hospitalizace is None:
        ulozena = (
            _nacti_hospitalizace(session, accident.id) if accident.id is not None else []
        )
        hospitalizace = [_interval_hospitalizace(row) for row in ulozena]
        pocet_hospitalizaci = len(ulozena)
    else:
        ulozena = (
            _nacti_hospitalizace(session, accident.id) if accident.id is not None else []
        )
        ulozena_id = {row.id for row in ulozena}
        for polozka in navrh_hospitalizace:
            if polozka.period_id is None:
                continue
            if polozka.period_id not in ulozena_id:
                raise ObdobiChyba(CHYBA_HOSPITALIZACE_NENALEZENA)
        hospitalizace = _intervaly_hospitalizace_navrhu(navrh_hospitalizace)
        pocet_hospitalizaci = len(hospitalizace)
    if navrh_hospitalizace is not None or pocet_hospitalizaci:
        _overit_stav_hospitalizace(accident.stav_hospitalizace, pocet_hospitalizaci)
    if not ponechane and not hospitalizace:
        return
    if ponechane and _prvotni_interval(accident) is None:
        raise ObdobiChyba(CHYBA_DPN_BEZ_PRVOTNI)
    if intervaly:
        _overit_soubor_dpn(intervaly, accident)
    _overit_prvotni_vuci_urazu(accident, _prvotni_interval(accident))
    if hospitalizace:
        _overit_hospitalizace(hospitalizace)
        _overit_hospitalizace_vuci_dpn(
            accident,
            hospitalizace,
            intervaly,
            None,
            zmena_dpn=zmena_dpn,
        )


def _zapsat_navrh_dpn(
    session,
    accident: Accident,
    navrh: list[NavrhOpakovaneDpn],
) -> None:
    """Zapíše rozdíl návrhu. Existující řádky aktualizuje a nemění jejich id."""
    stored = {row.id: row for row in _ulozene_dpn(session, accident.id)}
    kept = [polozka for polozka in navrh if not polozka.odstranit]
    kept_ids = {polozka.period_id for polozka in kept if polozka.period_id is not None}
    for row_id, row in stored.items():
        if row_id not in kept_ids:
            session.delete(row)
    session.flush()
    for polozka in kept:
        if polozka.period_id is None:
            continue
        row = stored[polozka.period_id]
        row.zahajeni = polozka.zahajeni
        row.ukonceni = polozka.ukonceni
    poradi = _dalsi_poradi(session, AccidentDpnPeriod, accident.id)
    for polozka in kept:
        if polozka.period_id is not None:
            continue
        session.add(
            AccidentDpnPeriod(
                accident_id=accident.id,
                poradi=poradi,
                zahajeni=polozka.zahajeni,
                ukonceni=polozka.ukonceni,
            )
        )
        poradi += 1
    session.flush()


def _zapsat_navrh_hospitalizaci(
    session,
    accident: Accident,
    navrh: list[NavrhHospitalizace],
) -> None:
    """Zapíše rozdíl hospitalizací. Existující řádky aktualizuje a nemění jejich id."""
    stored = {row.id: row for row in _nacti_hospitalizace(session, accident.id)}
    kept = [polozka for polozka in navrh if not polozka.odstranit]
    kept_ids = {polozka.period_id for polozka in kept if polozka.period_id is not None}
    for row_id, row in stored.items():
        if row_id not in kept_ids:
            session.delete(row)
    session.flush()
    for polozka in kept:
        if polozka.period_id is None:
            continue
        row = stored[polozka.period_id]
        row.zahajeni = polozka.zahajeni
        row.ukonceni = polozka.ukonceni
    poradi = _dalsi_poradi(session, AccidentHospitalization, accident.id)
    for polozka in kept:
        if polozka.period_id is not None:
            continue
        session.add(
            AccidentHospitalization(
                accident_id=accident.id,
                poradi=poradi,
                zahajeni=polozka.zahajeni,
                ukonceni=polozka.ukonceni,
            )
        )
        poradi += 1
    session.flush()


def _navrh_dpn_odpovida(
    stored: list[AccidentDpnPeriod],
    navrh: list[NavrhOpakovaneDpn],
) -> bool:
    ponechane = [polozka for polozka in navrh if not polozka.odstranit]
    if len(ponechane) != len(stored):
        return False
    ulozena = {row.id: row for row in stored}
    for polozka in ponechane:
        if polozka.period_id is None:
            return False
        row = ulozena.get(polozka.period_id)
        if row is None or row.zahajeni != polozka.zahajeni or row.ukonceni != polozka.ukonceni:
            return False
    return True


def _dpn_se_meni(session, accident: Accident, navrh: list[NavrhOpakovaneDpn] | None) -> bool:
    """Rozliší změnu DPN od samotného zápisu hospitalizace.

    Nový úraz ještě žádnou uloženou DPN nemění. U existujícího úrazu se
    sledují datum úrazu, prvotní DPN a návrh opakovaných období.
    """
    from sqlalchemy import inspect

    stav = inspect(accident)
    if stav.pending or stav.transient:
        return False
    for sloupec in ("dpn_od", "dpn_do", "accident_date"):
        if stav.attrs[sloupec].history.has_changes():
            return True
    if navrh is None:
        return False
    return not _navrh_dpn_odpovida(_ulozene_dpn(session, accident.id), navrh)


def aplikovat_zmeny_obdobi(session, accident: Accident, zmeny: ZmenyObdobi) -> None:
    """Ověří a zapíše období DPN a hospitalizací v transakci volajícího.

    Odstranění poslední hospitalizace nemění stav hospitalizace.
    """
    if not accident.stav_hospitalizace:
        accident.stav_hospitalizace = STAV_HOSPITALIZACE_NEZJISTENO
    navrh = (
        None
        if zmeny.opakovane_dpn is None
        else _normalizuj_navrh(list(zmeny.opakovane_dpn))
    )
    navrh_hospitalizace = (
        None
        if zmeny.hospitalizace is None
        else _normalizuj_navrh_hospitalizace(list(zmeny.hospitalizace))
    )
    _overit_navrh_v_session(
        session,
        accident,
        navrh,
        navrh_hospitalizace,
        zmena_dpn=_dpn_se_meni(session, accident, navrh),
    )
    if navrh is not None:
        _zapsat_navrh_dpn(session, accident, navrh)
    if navrh_hospitalizace is not None:
        _zapsat_navrh_hospitalizaci(session, accident, navrh_hospitalizace)


class AccidentEpisodeService:
    """Čtení a zápis období DPN a hospitalizací jednoho úrazu."""

    def overit_navrzene_udaje_urazu(self, accident: Accident, session=None) -> None:
        """Ověří výsledné sloupce prvotní DPN a data úrazu. Nic neukládá.

        Úraz bez opakované DPN a bez hospitalizace ponechá beze změny pravidel,
        která platila před evidencí období.
        """
        if session is not None:
            _overit_navrzene_udaje(session, accident)
            return
        with _transaction() as owned:
            _overit_navrzene_udaje(owned, accident)

    def prehled_navrhu_dpn(
        self,
        *,
        accident_id: int | None,
        accident_date: date | None,
        dpn_od: date | None,
        dpn_do: date | None,
        opakovane: list[NavrhOpakovaneDpn | dict],
        rozhodny_den: date,
    ) -> PrehledDpn:
        """Přehled návrhu pro tabulku. Do databáze nezapisuje a chybu nehlásí."""
        rozhodny = _rozhodny_den(rozhodny_den)
        nosic = _nosic_udaju(accident_id, accident_date, dpn_od, dpn_do)
        navrh = []
        for polozka in opakovane:
            zaznam = _polozka_navrhu(polozka)
            if zaznam.odstranit:
                continue
            navrh.append(zaznam)
        obdobi, souvisla, neplatna, prekryv, celkem = _sestavit(
            _intervaly_navrhu(nosic, navrh),
            rozhodny,
        )
        return PrehledDpn(
            accident_id=accident_id or 0,
            rozhodny_den=rozhodny,
            obdobi=obdobi,
            souvisla_obdobi=souvisla,
            neplatna_obdobi=neplatna,
            prekryv=prekryv,
            celkova_delka_k_rozhodnemu_dni=celkem,
        )

    def prehled_navrhu_hospitalizace(
        self,
        *,
        accident_id: int | None,
        stav_hospitalizace: str | None,
        hospitalizace: list[NavrhHospitalizace | dict],
        rozhodny_den: date,
    ) -> PrehledHospitalizace:
        """Přehled návrhu hospitalizací. Do databáze nezapisuje a chybu nehlásí."""
        rozhodny = _rozhodny_den(rozhodny_den)
        navrh = [
            _polozka_hospitalizace(polozka)
            for polozka in hospitalizace
            if not _polozka_hospitalizace(polozka).odstranit
        ]
        obdobi, souvisla, neplatna, prekryv, celkem = _sestavit(
            _intervaly_hospitalizace_navrhu(navrh),
            rozhodny,
        )
        nejdelsi = None
        if celkem is not None:
            nejdelsi = max(
                (span.delka_k_rozhodnemu_dni for span in souvisla),
                default=0,
            )
        return PrehledHospitalizace(
            accident_id=accident_id or 0,
            rozhodny_den=rozhodny,
            stav=stav_hospitalizace or STAV_HOSPITALIZACE_NEZJISTENO,
            obdobi=obdobi,
            souvisla_obdobi=souvisla,
            neplatna_obdobi=neplatna,
            prekryv=prekryv,
            celkova_delka_k_rozhodnemu_dni=celkem,
            nejdelsi_souvisla_delka_k_rozhodnemu_dni=nejdelsi,
        )

    def overit_navrh_opakovane_dpn(
        self,
        *,
        accident_id: int | None,
        accident_date: date | None,
        dpn_od: date | None,
        dpn_do: date | None,
        opakovane: list[NavrhOpakovaneDpn | dict],
        hospitalizace: list[NavrhHospitalizace | dict] | None = None,
        stav_hospitalizace: str | None = None,
    ) -> None:
        """Ověří návrh DPN. Předaný seznam hospitalizací má přednost před uloženým."""
        navrh = _normalizuj_navrh(opakovane)
        navrh_hospitalizace = (
            None
            if hospitalizace is None
            else _normalizuj_navrh_hospitalizace(hospitalizace)
        )
        nosic = _nosic_udaju(
            accident_id,
            accident_date,
            dpn_od,
            dpn_do,
            stav_hospitalizace,
        )
        with _transaction() as session:
            _overit_navrh_v_session(
                session,
                nosic,
                navrh,
                navrh_hospitalizace,
                zmena_dpn=True,
            )

    def overit_navrh_hospitalizace(
        self,
        *,
        accident_id: int | None,
        accident_date: date | None,
        dpn_od: date | None,
        dpn_do: date | None,
        stav_hospitalizace: str | None,
        opakovane: list[NavrhOpakovaneDpn | dict],
        hospitalizace: list[NavrhHospitalizace | dict],
    ) -> None:
        """Ověří návrh hospitalizací proti návrhu DPN. Nic nezapisuje."""
        navrh = _normalizuj_navrh(opakovane)
        navrh_hospitalizace = _normalizuj_navrh_hospitalizace(hospitalizace)
        nosic = _nosic_udaju(
            accident_id,
            accident_date,
            dpn_od,
            dpn_do,
            stav_hospitalizace,
        )
        with _transaction() as session:
            _overit_navrh_v_session(
                session,
                nosic,
                navrh,
                navrh_hospitalizace,
                zmena_dpn=False,
            )

    def ma_evidenci_dpn(self, period_id: int) -> bool:
        with _transaction() as session:
            return _ma_evidenci(session, period_id)

    def nacist_dpn(self, accident_id: int, *, rozhodny_den: date) -> PrehledDpn:
        rozhodny = _rozhodny_den(rozhodny_den)
        with _transaction() as session:
            return _prehled_dpn(session, _uraz(session, accident_id), rozhodny)

    def pridat_opakovane_dpn(
        self,
        accident_id: int,
        zahajeni: date,
        ukonceni: date | None,
        *,
        rozhodny_den: date,
    ) -> PrehledDpn:
        rozhodny = _rozhodny_den(rozhodny_den)
        zacatek = _datum_obdobi(zahajeni, zahajeni=True)
        konec = _datum_obdobi(ukonceni, zahajeni=False)
        with _transaction() as session:
            accident = _uraz(session, accident_id)
            _overit_dpn_pred_pridanim(
                session,
                accident,
                _Interval(ZDROJ_OPAKOVANE, None, None, zacatek, konec),
            )
            session.add(
                AccidentDpnPeriod(
                    accident_id=accident.id,
                    poradi=_dalsi_poradi(session, AccidentDpnPeriod, accident.id),
                    zahajeni=zacatek,
                    ukonceni=konec,
                )
            )
            session.flush()
            return _prehled_dpn(session, accident, rozhodny)

    def upravit_opakovane_dpn(
        self,
        accident_id: int,
        period_id: int,
        zahajeni: date,
        ukonceni: date | None,
        *,
        rozhodny_den: date,
    ) -> PrehledDpn:
        rozhodny = _rozhodny_den(rozhodny_den)
        zacatek = _datum_obdobi(zahajeni, zahajeni=True)
        konec = _datum_obdobi(ukonceni, zahajeni=False)
        _overit_zadany_interval(zacatek, konec)
        with _transaction() as session:
            accident = _uraz(session, accident_id)
            period = _dpn_perioda(session, accident_id, period_id)
            kandidati = []
            for interval in _nacti_dpn_intervaly(session, accident):
                if interval.period_id == period.id:
                    kandidati.append(
                        _Interval(
                            ZDROJ_OPAKOVANE,
                            period.id,
                            period.poradi,
                            zacatek,
                            konec,
                        )
                    )
                else:
                    kandidati.append(interval)
            _overit_dpn_po_uprave(kandidati, accident)
            _overit_hospitalizace_vuci_dpn(
                accident,
                [
                    _interval_hospitalizace(row)
                    for row in _nacti_hospitalizace(session, accident.id)
                ],
                kandidati,
                rozhodny,
                zmena_dpn=True,
            )
            period.zahajeni = zacatek
            period.ukonceni = konec
            session.flush()
            return _prehled_dpn(session, accident, rozhodny)

    def odstranit_opakovane_dpn(
        self,
        accident_id: int,
        period_id: int,
        *,
        rozhodny_den: date,
        potvrdit_odstraneni_evidence: bool = False,
    ) -> PrehledDpn:
        rozhodny = _rozhodny_den(rozhodny_den)
        with _transaction() as session:
            accident = _uraz(session, accident_id)
            period = _dpn_perioda(session, accident_id, period_id)
            zbyvajici = [
                interval
                for interval in _nacti_dpn_intervaly(session, accident)
                if interval.period_id != period.id
            ]
            _overit_hospitalizace_vuci_dpn(
                accident,
                [
                    _interval_hospitalizace(row)
                    for row in _nacti_hospitalizace(session, accident.id)
                ],
                zbyvajici,
                rozhodny,
                zmena_dpn=True,
            )
            if _ma_evidenci(session, period.id) and not potvrdit_odstraneni_evidence:
                raise ObdobiChyba(CHYBA_EVIDENCE)
            session.delete(period)
            session.flush()
            return _prehled_dpn(session, accident, rozhodny)

    def nacist_hospitalizaci(
        self,
        accident_id: int,
        *,
        rozhodny_den: date,
    ) -> PrehledHospitalizace:
        rozhodny = _rozhodny_den(rozhodny_den)
        with _transaction() as session:
            return _prehled_hospitalizace(
                session,
                _uraz(session, accident_id),
                rozhodny,
            )

    def pridat_hospitalizaci(
        self,
        accident_id: int,
        zahajeni: date,
        ukonceni: date | None,
        *,
        rozhodny_den: date,
    ) -> PrehledHospitalizace:
        rozhodny = _rozhodny_den(rozhodny_den)
        zacatek = _datum_obdobi(zahajeni, zahajeni=True)
        konec = _datum_obdobi(ukonceni, zahajeni=False)
        _overit_zadany_interval(zacatek, konec)
        with _transaction() as session:
            accident = _uraz(session, accident_id)
            existujici = [
                _interval_hospitalizace(row)
                for row in _nacti_hospitalizace(session, accident.id)
            ]
            nova = _Interval("hospitalizace", None, None, zacatek, konec)
            _overit_hospitalizace([*existujici, nova])
            _overit_jednu_hospitalizaci_vuci_dpn(
                accident,
                nova,
                _nacti_dpn_intervaly(session, accident),
                rozhodny,
            )
            if not existujici:
                accident.stav_hospitalizace = STAV_HOSPITALIZACE_ANO
            session.add(
                AccidentHospitalization(
                    accident_id=accident.id,
                    poradi=_dalsi_poradi(session, AccidentHospitalization, accident.id),
                    zahajeni=zacatek,
                    ukonceni=konec,
                )
            )
            session.flush()
            return _prehled_hospitalizace(session, accident, rozhodny)

    def upravit_hospitalizaci(
        self,
        accident_id: int,
        period_id: int,
        zahajeni: date,
        ukonceni: date | None,
        *,
        rozhodny_den: date,
    ) -> PrehledHospitalizace:
        rozhodny = _rozhodny_den(rozhodny_den)
        zacatek = _datum_obdobi(zahajeni, zahajeni=True)
        konec = _datum_obdobi(ukonceni, zahajeni=False)
        _overit_zadany_interval(zacatek, konec)
        with _transaction() as session:
            accident = _uraz(session, accident_id)
            period = _hospitalizace_perioda(session, accident_id, period_id)
            kandidati = []
            for row in _nacti_hospitalizace(session, accident.id):
                if row.id == period.id:
                    kandidati.append(
                        _Interval("hospitalizace", row.id, row.poradi, zacatek, konec)
                    )
                else:
                    kandidati.append(_interval_hospitalizace(row))
            _overit_hospitalizace(kandidati)
            _overit_jednu_hospitalizaci_vuci_dpn(
                accident,
                _Interval("hospitalizace", period.id, period.poradi, zacatek, konec),
                _nacti_dpn_intervaly(session, accident),
                rozhodny,
            )
            period.zahajeni = zacatek
            period.ukonceni = konec
            session.flush()
            return _prehled_hospitalizace(session, accident, rozhodny)

    def odstranit_hospitalizaci(
        self,
        accident_id: int,
        period_id: int,
        *,
        rozhodny_den: date,
    ) -> PrehledHospitalizace:
        rozhodny = _rozhodny_den(rozhodny_den)
        with _transaction() as session:
            accident = _uraz(session, accident_id)
            period = _hospitalizace_perioda(session, accident_id, period_id)
            session.delete(period)
            session.flush()
            return _prehled_hospitalizace(session, accident, rozhodny)

    def nastavit_stav_hospitalizace(
        self,
        accident_id: int,
        stav: str,
        *,
        rozhodny_den: date,
    ) -> PrehledHospitalizace:
        rozhodny = _rozhodny_den(rozhodny_den)
        if stav not in STAVY_HOSPITALIZACE:
            raise ObdobiChyba(CHYBA_STAV)
        with _transaction() as session:
            accident = _uraz(session, accident_id)
            if stav in (STAV_HOSPITALIZACE_NE, STAV_HOSPITALIZACE_NEZJISTENO) and (
                _nacti_hospitalizace(session, accident.id)
            ):
                raise ObdobiChyba(CHYBA_HOSPITALIZACE_STAV)
            accident.stav_hospitalizace = stav
            session.flush()
            return _prehled_hospitalizace(session, accident, rozhodny)


accident_episode_service = AccidentEpisodeService()
