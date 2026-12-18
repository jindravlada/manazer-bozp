"""Péče a mimořádná prohlídka po jednotlivých obdobích DPN.

Výpočet nesčítá oddělená období. Bezprostředně navazující období jsou jedno
nepřetržité přerušení a mají jednu povinnost, u období, kterým přerušení
končí. Prohlídka z dřívějšího úseku zůstane uložená a pozdější návrat po
prodloužení téhož přerušení nesplní. Kategorie práce a profesní riziko se
předvyplní ze společných údajů úrazu, návrat je může nastavit jinak.

Migrace přenese jen údaje, které v původním JSON opravdu jsou. JSON nemění.
Příznak dokončení se zapíše v téže transakci. Opakované spuštění už hotový
převod znovu nezapíše. Samotné založení schématu převod nespouští.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from moduly.kniha_urazu.modely.accident import Accident
from moduly.kniha_urazu.modely.accident_dpn_evidence import (
    AccidentDpnCareReturn,
    AccidentDpnCareShared,
)
from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod
from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
from moduly.kniha_urazu.sluzby.accident_dpn_care import (
    CARE_CATEGORY_1_NO_RISK,
    CARE_EXAM_DATE,
    CARE_EXAM_REASON,
    CARE_EXAM_RESULT,
    CARE_FITNESS_CHANGE_PRESUMED,
    CARE_RETURN_DATE,
    CARE_RETURN_MODE,
    CARE_SEVERE_CONSEQUENCES,
    CARE_UNCONSCIOUSNESS_OR_SEVERE_HARM,
    DPN_EXTRAORDINARY_EXAM_AFTER_DAYS,
    EXAM_REQUIRED_NO,
    EXAM_REQUIRED_YES,
    EXAM_RESULTS,
    RETURN_MODES,
    dpn_care_return_from_saved_data,
    dpn_care_return_has_progress,
    exam_deadline_from_return_date,
    return_date_relevant,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    STAV_OBDOBI_UKONCENA,
    ZDROJ_PRVOTNI,
    accident_episode_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import parse_saved_date

MIGRACE_PECE_NAVRATU = "accident_dpn_care_return_history_2026"
ZALOHA_PECE_PREFIX = "pred-migraci-pece-navratu"
PORADI_AKTUALNIHO_NAVRATU = 1
KATEGORIE_PRACE = ("1", "2", "2R", "3", "4")
KATEGORIE_1 = "1"
RIZIKO_JE = EXAM_REQUIRED_YES
RIZIKO_NENI = EXAM_REQUIRED_NO

_CHYBA_ZALOHA = (
    "Migrace péče a návratu se nespustila, protože se nepodařilo vytvořit "
    "nebo ověřit zálohu."
)
_CHYBA_NESHODA = (
    "Migraci péče a návratu nelze provést. Uložená evidence se neshoduje "
    "s původním JSON a chybějící údaje se nedoplňují."
)
_CHYBA_JSON = "Migrace péče a návratu by změnila původní JSON šetření."
_CHYBA_URAZ = "Pracovní úraz nebyl nalezen."
_CHYBA_OBDOBI = "Období DPN nebylo nalezeno."
_CHYBA_DATUM = "Datum péče nebo návratu není platné."
_CHYBA_KATEGORIE = "Kategorie práce není platná."
_CHYBA_RIZIKO = "Profesní riziko není platné."
_CHYBA_VOLBA = "Údaj péče nebo návratu není platný."


class PeceNavratChyba(Exception):
    """Odmítnutý zápis péče. Databáze zůstane beze změny."""


class MigracePeceChyba(Exception):
    """Převod se neprovedl. Databáze zůstává ve stavu před jeho zápisem."""


@dataclass(frozen=True)
class VysledekMigracePece:
    provedeno: bool
    jiz_dokonceno: bool
    zaloha: Path | None
    pocet_navratu: int
    pocet_spolecnych: int


@dataclass(frozen=True)
class PovinnostMimoradneProhlidky:
    """Jedna povinnost za ukončené nepřetržité přerušení."""

    accident_id: int
    period_id: int | None
    zahajeni: date
    ukonceni: date
    delka_dnu: int
    vyzadovana: bool
    duvod_delky: bool
    vyjimka_kategorie_1_bez_rizika: bool
    kategorie_prace: str
    profesni_riziko: str
    kategorie_ze_spolecnych_udaju: bool
    riziko_ze_spolecnych_udaju: bool
    lhuta: date | None
    splnena: bool
    datum_prohlidky: date | None
    historicka_prohlidka: date | None


@dataclass(frozen=True)
class VysledekPovinnostiProhlidek:
    lze_vypocitat: bool
    povinnosti: tuple[PovinnostMimoradneProhlidky, ...]


def migrovat_peci_a_navraty() -> VysledekMigracePece:
    """Přenese vyplněnou péči prvotní DPN. Volá ji standardní aktualizace databáze."""
    if _priznak_existuje():
        return VysledekMigracePece(
            provedeno=False,
            jiz_dokonceno=True,
            zaloha=None,
            pocet_navratu=0,
            pocet_spolecnych=0,
        )
    zaloha = _zaloha_pred_zapisem()
    from core.database.session import transaction

    with transaction() as session:
        navratu, spolecnych = _prevest(session)
        _overit_json_beze_zmeny(session)
        _zapsat_priznak(session)
    return VysledekMigracePece(
        provedeno=True,
        jiz_dokonceno=False,
        zaloha=zaloha,
        pocet_navratu=navratu,
        pocet_spolecnych=spolecnych,
    )


def ulozit_spolecne_udaje(
    accident_id: int,
    *,
    kategorie_prace: str | None,
    profesni_riziko: str | None,
    tezke_nasledky: str | None,
    bezvedomi_nebo_tezka_ujma: str | None,
    predpoklad_zmeny_zpusobilosti: str | None,
) -> None:
    """Zapíše společné údaje úrazu. Prázdná hodnota pole vymaže, nic nedomýšlí."""
    from core.database.session import transaction

    kategorie = _kategorie(kategorie_prace)
    riziko = _riziko(profesni_riziko)
    tezke = _ano_ne(tezke_nasledky)
    bezvedomi = _ano_ne(bezvedomi_nebo_tezka_ujma)
    zpusobilost = _ano_ne(predpoklad_zmeny_zpusobilosti)
    with transaction() as session:
        _vyzadovat_uraz(session, accident_id)
        shared = session.get(AccidentDpnCareShared, accident_id)
        if shared is None:
            shared = AccidentDpnCareShared(accident_id=accident_id)
            session.add(shared)
        shared.work_category = kategorie
        shared.professional_risk = riziko
        shared.severe_consequences = tezke
        shared.unconsciousness_or_severe_harm = bezvedomi
        shared.fitness_change_presumed = zpusobilost


def ulozit_navrat(
    accident_id: int,
    period_id: int | None,
    *,
    datum_navratu: date | None,
    zpusob_navratu: str | None,
    datum_prohlidky: date | None,
    vysledek_prohlidky: str | None,
    duvod_prohlidky: str | None,
    kategorie_prace: str | None,
    profesni_riziko: str | None,
) -> None:
    """Zapíše návrat jednoho období. Prázdná kategorie a riziko dědí společné údaje."""
    from core.database.session import transaction

    navrat = _datum(datum_navratu)
    prohlidka = _datum(datum_prohlidky)
    zpusob = _volba(zpusob_navratu, RETURN_MODES)
    vysledek = _volba(vysledek_prohlidky, EXAM_RESULTS)
    duvod = str(duvod_prohlidky or "").strip() or None
    kategorie = _kategorie(kategorie_prace)
    riziko = _riziko(profesni_riziko)
    with transaction() as session:
        _vyzadovat_uraz(session, accident_id)
        _vyzadovat_obdobi(session, accident_id, period_id)
        row = _radek_navratu(session, accident_id, period_id)
        if row is None:
            row = AccidentDpnCareReturn(
                accident_id=accident_id,
                period_id=period_id,
                poradi=PORADI_AKTUALNIHO_NAVRATU,
            )
            session.add(row)
        row.return_date = navrat
        row.return_mode = zpusob
        row.exam_date = prohlidka
        row.exam_result = vysledek
        row.exam_reason = duvod
        row.work_category = kategorie
        row.professional_risk = riziko


def vypocitat_povinnosti_prohlidek(
    accident_id: int,
    *,
    rozhodny_den: date,
) -> VysledekPovinnostiProhlidek:
    """Spočte nejvýš jednu povinnost za každé ukončené nepřetržité přerušení.

    Rozhodný den předává volající. Probíhající přerušení povinnost nemá.
    """
    if isinstance(rozhodny_den, datetime) or not isinstance(rozhodny_den, date):
        raise PeceNavratChyba(_CHYBA_DATUM)
    prehled = accident_episode_service.nacist_dpn(
        accident_id, rozhodny_den=rozhodny_den
    )
    if prehled.prekryv or prehled.neplatna_obdobi:
        return VysledekPovinnostiProhlidek(lze_vypocitat=False, povinnosti=())
    from core.database.session import transaction

    with transaction() as session:
        shared = session.get(AccidentDpnCareShared, accident_id)
        radky = session.scalars(
            select(AccidentDpnCareReturn).where(
                AccidentDpnCareReturn.accident_id == accident_id,
                AccidentDpnCareReturn.poradi == PORADI_AKTUALNIHO_NAVRATU,
            )
        ).all()
        podle_obdobi = {
            (row.period_id if row.period_id is not None else None): row for row in radky
        }
        povinnosti: list[PovinnostMimoradneProhlidky] = []
        for blok in prehled.souvisla_obdobi:
            if blok.stav != STAV_OBDOBI_UKONCENA or blok.ukonceni is None:
                continue
            if blok.delka is None or not blok.odkazy:
                continue
            posledni_zdroj, posledni_id = blok.odkazy[-1]
            period_id = None if posledni_zdroj == ZDROJ_PRVOTNI else posledni_id
            navrat = podle_obdobi.get(period_id)
            historicka = _historicka_prohlidka(blok.odkazy[:-1], podle_obdobi)
            povinnosti.append(
                _povinnost(
                    accident_id=accident_id,
                    period_id=period_id,
                    zahajeni=blok.zahajeni,
                    ukonceni=blok.ukonceni,
                    delka=blok.delka,
                    navrat=navrat,
                    shared=shared,
                    historicka=historicka,
                )
            )
    return VysledekPovinnostiProhlidek(
        lze_vypocitat=True,
        povinnosti=tuple(povinnosti),
    )


def _povinnost(
    *,
    accident_id: int,
    period_id: int | None,
    zahajeni: date,
    ukonceni: date,
    delka: int,
    navrat: AccidentDpnCareReturn | None,
    shared: AccidentDpnCareShared | None,
    historicka: date | None,
) -> PovinnostMimoradneProhlidky:
    kategorie, kategorie_spolecna = _ucinna_hodnota(
        None if navrat is None else navrat.work_category,
        None if shared is None else shared.work_category,
    )
    riziko, riziko_spolecne = _ucinna_hodnota(
        None if navrat is None else navrat.professional_risk,
        None if shared is None else shared.professional_risk,
    )
    vyjimka = kategorie == KATEGORIE_1 and riziko == RIZIKO_NENI
    duvod_delky = delka > DPN_EXTRAORDINARY_EXAM_AFTER_DAYS and not vyjimka
    vyzadovana = duvod_delky or _spolecny_duvod(shared)
    datum_prohlidky = None if navrat is None else navrat.exam_date
    lhuta = None
    if vyzadovana and _lhuta_je_relevantni(navrat):
        lhuta = parse_saved_date(
            exam_deadline_from_return_date(None if navrat is None else navrat.return_date)
        )
    return PovinnostMimoradneProhlidky(
        accident_id=accident_id,
        period_id=period_id,
        zahajeni=zahajeni,
        ukonceni=ukonceni,
        delka_dnu=delka,
        vyzadovana=vyzadovana,
        duvod_delky=duvod_delky,
        vyjimka_kategorie_1_bez_rizika=vyjimka and delka > DPN_EXTRAORDINARY_EXAM_AFTER_DAYS,
        kategorie_prace=kategorie,
        profesni_riziko=riziko,
        kategorie_ze_spolecnych_udaju=kategorie_spolecna,
        riziko_ze_spolecnych_udaju=riziko_spolecne,
        lhuta=lhuta,
        splnena=datum_prohlidky is not None,
        datum_prohlidky=datum_prohlidky,
        historicka_prohlidka=historicka,
    )


def _historicka_prohlidka(odkazy, podle_obdobi: dict) -> date | None:
    nalezena = None
    for zdroj, period_id in odkazy:
        klic = None if zdroj == ZDROJ_PRVOTNI else period_id
        row = podle_obdobi.get(klic)
        if row is not None and row.exam_date is not None:
            nalezena = row.exam_date
    return nalezena


def _ucinna_hodnota(vlastni: str | None, spolecna: str | None) -> tuple[str, bool]:
    vlastni_text = str(vlastni or "").strip()
    if vlastni_text:
        return vlastni_text, False
    spolecny_text = str(spolecna or "").strip()
    if spolecny_text:
        return spolecny_text, True
    return "", False


def _spolecny_duvod(shared: AccidentDpnCareShared | None) -> bool:
    if shared is None:
        return False
    return any(
        value == EXAM_REQUIRED_YES
        for value in (
            shared.severe_consequences,
            shared.unconsciousness_or_severe_harm,
            shared.fitness_change_presumed,
        )
    )


def _lhuta_je_relevantni(navrat: AccidentDpnCareReturn | None) -> bool:
    if navrat is None or navrat.return_date is None:
        return False
    return return_date_relevant({CARE_RETURN_MODE: navrat.return_mode or ""})


def _priznak_existuje() -> bool:
    from core.database.database_initializer import _data_migration_applied

    return _data_migration_applied(MIGRACE_PECE_NAVRATU)


def _zaloha_pred_zapisem() -> Path | None:
    from core.backup.safety_backup import create_verified_application_safety_backup
    from core.database.release_4_3_1_update_backup import _has_historical_user_data
    from core.services.storage_service import storage_service

    storage_service.ensure_structure()
    if not _has_historical_user_data(
        storage_service.database_path,
        storage_service.attachments_dir,
    ):
        return None
    try:
        path, _manifest = create_verified_application_safety_backup(
            filename_prefix=ZALOHA_PECE_PREFIX,
            blocked_operation="Migrace péče a návratu nebyla spuštěna.",
            backups_dir=storage_service.backups_dir,
        )
    except ValueError as exc:
        raise MigracePeceChyba(f"{_CHYBA_ZALOHA}\n\n{exc}") from exc
    return path


def _prevest(session: Session) -> tuple[int, int]:
    session.info["pece_json_pred"] = _snimek_json(session)
    navratu = 0
    spolecnych = 0
    radky = session.scalars(
        select(AccidentInvestigation).order_by(AccidentInvestigation.accident_id)
    ).all()
    for investigation in radky:
        raw = investigation.zajisteni_dukazu_json or ""
        if not str(raw).strip():
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(parsed, dict):
            continue
        data = dpn_care_return_from_saved_data(parsed)
        if not dpn_care_return_has_progress(data):
            continue
        if _prevest_spolecne(session, investigation.accident_id, data):
            spolecnych += 1
        if _prevest_navrat(session, investigation.accident_id, data):
            navratu += 1
    return navratu, spolecnych


def _prevest_spolecne(session: Session, accident_id: int, data: dict) -> bool:
    hodnoty: dict[str, str] = {}
    if data[CARE_CATEGORY_1_NO_RISK] == EXAM_REQUIRED_YES:
        hodnoty["work_category"] = KATEGORIE_1
        hodnoty["professional_risk"] = RIZIKO_NENI
    for zdroj, cil in (
        (CARE_SEVERE_CONSEQUENCES, "severe_consequences"),
        (CARE_UNCONSCIOUSNESS_OR_SEVERE_HARM, "unconsciousness_or_severe_harm"),
        (CARE_FITNESS_CHANGE_PRESUMED, "fitness_change_presumed"),
    ):
        hodnota = data[zdroj]
        if hodnota in {EXAM_REQUIRED_YES, EXAM_REQUIRED_NO}:
            hodnoty[cil] = hodnota
    if not hodnoty:
        return False
    shared = session.get(AccidentDpnCareShared, accident_id)
    if shared is None:
        shared = AccidentDpnCareShared(accident_id=accident_id)
        session.add(shared)
    for name, value in hodnoty.items():
        current = getattr(shared, name)
        if current in (None, ""):
            setattr(shared, name, value)
        elif current != value:
            raise MigracePeceChyba(_CHYBA_NESHODA)
    return True


def _prevest_navrat(session: Session, accident_id: int, data: dict) -> bool:
    hodnoty = {
        "return_date": parse_saved_date(data[CARE_RETURN_DATE]),
        "return_mode": data[CARE_RETURN_MODE] or None,
        "exam_date": parse_saved_date(data[CARE_EXAM_DATE]),
        "exam_result": data[CARE_EXAM_RESULT] or None,
        "exam_reason": data[CARE_EXAM_REASON] or None,
    }
    if not any(hodnoty.values()):
        return False
    row = _radek_navratu(session, accident_id, None)
    if row is None:
        row = AccidentDpnCareReturn(
            accident_id=accident_id,
            period_id=None,
            poradi=PORADI_AKTUALNIHO_NAVRATU,
        )
        session.add(row)
    for name, value in hodnoty.items():
        current = getattr(row, name)
        if current in (None, ""):
            setattr(row, name, value)
        elif current != value:
            raise MigracePeceChyba(_CHYBA_NESHODA)
    return True


def _overit_json_beze_zmeny(session: Session) -> None:
    session.flush()
    puvodni = session.info.get("pece_json_pred")
    aktualni = _snimek_json(session)
    if puvodni is None or aktualni != puvodni:
        raise MigracePeceChyba(_CHYBA_JSON)


def _snimek_json(session: Session) -> tuple[tuple[int, str], ...]:
    rows = session.execute(
        text(
            """
            SELECT accident_id, COALESCE(zajisteni_dukazu_json, '')
            FROM accident_investigations
            ORDER BY accident_id
            """
        )
    ).fetchall()
    return tuple((int(row[0]), str(row[1])) for row in rows)


def _zapsat_priznak(session: Session) -> None:
    session.execute(
        text(
            """
            INSERT INTO data_migration_flags (name, applied_at)
            VALUES (:name, :applied_at)
            """
        ),
        {"name": MIGRACE_PECE_NAVRATU, "applied_at": datetime.now()},
    )


def _vyzadovat_uraz(session: Session, accident_id: int) -> None:
    if session.get(Accident, accident_id) is None:
        raise PeceNavratChyba(_CHYBA_URAZ)


def _vyzadovat_obdobi(
    session: Session, accident_id: int, period_id: int | None
) -> None:
    if period_id is None:
        return
    period = session.get(AccidentDpnPeriod, period_id)
    if period is None or period.accident_id != accident_id:
        raise PeceNavratChyba(_CHYBA_OBDOBI)


def _radek_navratu(
    session: Session, accident_id: int, period_id: int | None
) -> AccidentDpnCareReturn | None:
    statement = select(AccidentDpnCareReturn).where(
        AccidentDpnCareReturn.accident_id == accident_id,
        AccidentDpnCareReturn.poradi == PORADI_AKTUALNIHO_NAVRATU,
    )
    if period_id is None:
        statement = statement.where(AccidentDpnCareReturn.period_id.is_(None))
    else:
        statement = statement.where(AccidentDpnCareReturn.period_id == period_id)
    return session.scalars(statement).first()


def _kategorie(value: str | None) -> str | None:
    text_value = str(value or "").strip()
    if not text_value:
        return None
    if text_value not in KATEGORIE_PRACE:
        raise PeceNavratChyba(_CHYBA_KATEGORIE)
    return text_value


def _riziko(value: str | None) -> str | None:
    text_value = str(value or "").strip().upper()
    if not text_value:
        return None
    if text_value not in {RIZIKO_JE, RIZIKO_NENI}:
        raise PeceNavratChyba(_CHYBA_RIZIKO)
    return text_value


def _ano_ne(value: str | None) -> str | None:
    text_value = str(value or "").strip().upper()
    if not text_value:
        return None
    if text_value not in {EXAM_REQUIRED_YES, EXAM_REQUIRED_NO}:
        raise PeceNavratChyba(_CHYBA_VOLBA)
    return text_value


def _volba(value: str | None, allowed: tuple[str, ...]) -> str | None:
    text_value = str(value or "").strip()
    if not text_value:
        return None
    if text_value not in allowed:
        raise PeceNavratChyba(_CHYBA_VOLBA)
    return text_value


def _datum(value: date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise PeceNavratChyba(_CHYBA_DATUM)
    return value
