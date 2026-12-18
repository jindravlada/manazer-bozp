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
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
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
    # Vyplní jen výpočet. Vlastní datum prohlídky se do staršího bloku nekopíruje.
    splnena_naslednou: bool = False
    nasledna_prohlidka: date | None = None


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
        povinnosti=_vyporadat_naslednymi_prohlidky(tuple(povinnosti)),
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


def _vyporadat_naslednymi_prohlidky(
    povinnosti: tuple[PovinnostMimoradneProhlidky, ...],
) -> tuple[PovinnostMimoradneProhlidky, ...]:
    """Pozdější prohlídka uzavře starší nesplněné povinnosti téhož úrazu.

    Vlastní už uložená prohlídka se nemění. Povinnost, která vznikla až po
    datu prohlídky, zůstane otevřená. Do staršího záznamu se datum nekopíruje.
    """
    zdroje = [
        (poradi, polozka.datum_prohlidky)
        for poradi, polozka in enumerate(povinnosti)
        if polozka.datum_prohlidky is not None
    ]
    vysledek: list[PovinnostMimoradneProhlidky] = []
    for poradi, polozka in enumerate(povinnosti):
        if not polozka.vyzadovana or polozka.datum_prohlidky is not None:
            vysledek.append(polozka)
            continue
        kandidati = [
            den
            for zdroj, den in zdroje
            if zdroj != poradi and den >= polozka.ukonceni
        ]
        if not kandidati:
            vysledek.append(polozka)
            continue
        vysledek.append(
            replace(
                polozka,
                splnena=True,
                splnena_naslednou=True,
                nasledna_prohlidka=min(kandidati),
            )
        )
    return tuple(vysledek)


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
    if value is None or value == "":
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise PeceNavratChyba(_CHYBA_DATUM)
    return value


@dataclass(frozen=True)
class SpolecneUdajePece:
    kategorie_prace: str = ""
    profesni_riziko: str = ""
    tezke_nasledky: str = ""
    bezvedomi_nebo_tezka_ujma: str = ""
    predpoklad_zmeny_zpusobilosti: str = ""


@dataclass(frozen=True)
class NavratObdobiPece:
    prvotni: bool
    period_id: int | None
    zahajeni: date | None
    datum_navratu: date | None
    zpusob_navratu: str
    datum_prohlidky: date | None
    vysledek_prohlidky: str
    duvod_prohlidky: str
    kategorie_prace: str
    profesni_riziko: str


@dataclass(frozen=True)
class EvidencePece:
    """Načtená evidence. Prázdné příznaky znamenají, že řádek v databázi není."""

    ma_sdilene: bool
    sdilene: SpolecneUdajePece
    navraty: tuple[NavratObdobiPece, ...]


@dataclass(frozen=True)
class StavRezuPece:
    """Zobrazení jednoho období v editoru. Výpočet nic neukládá."""

    zahajeni: date
    ukonceni: date | None
    delka_rezu: int | None
    pokracovani: bool
    prvni_v_bloku: bool
    posledni_v_bloku: bool
    blok_zahajeni: date
    blok_ukonceni: date | None
    blok_delka: int | None
    probiha: bool
    lze_vypocitat: bool
    povinnost: PovinnostMimoradneProhlidky | None
    historicka_prohlidka_rezu: date | None


def ma_ulozenou_evidenci_pece(accident_id: int) -> bool:
    """True, pokud úraz má společné údaje nebo návrat v nové evidenci."""
    from core.database.session import transaction

    with transaction() as session:
        if session.get(AccidentDpnCareShared, accident_id) is not None:
            return True
        row = session.scalars(
            select(AccidentDpnCareReturn.id)
            .where(AccidentDpnCareReturn.accident_id == accident_id)
            .limit(1)
        ).first()
        return row is not None


def nacist_evidenci_pece(accident_id: int) -> EvidencePece:
    """Vrátí uloženou péči. Do databáze nezapisuje."""
    from core.database.session import transaction

    with transaction() as session:
        shared = session.get(AccidentDpnCareShared, accident_id)
        radky = session.scalars(
            select(AccidentDpnCareReturn).where(
                AccidentDpnCareReturn.accident_id == accident_id,
                AccidentDpnCareReturn.poradi == PORADI_AKTUALNIHO_NAVRATU,
            )
        ).all()
        sdilene = _sdilene_z_radku(shared) if shared is not None else SpolecneUdajePece()
        navraty = tuple(_navrat_z_radku(row) for row in radky)
        return EvidencePece(
            ma_sdilene=shared is not None,
            sdilene=sdilene,
            navraty=navraty,
        )


def ulozit_evidenci_pece(session: Session, accident_id: int, evidence: dict) -> None:
    """Zapíše společné údaje a návraty v transakci volajícího.

    Nové období bez identifikátoru se spáruje podle data zahájení. Neznámé
    nebo nejednoznačné období se nezapíše a celý zápis se vrátí zpět.
    """
    _vyzadovat_uraz(session, accident_id)
    session.flush()
    sdilene = evidence.get("sdilene") or {}
    kategorie = _kategorie(sdilene.get("kategorie_prace"))
    riziko = _riziko(sdilene.get("profesni_riziko"))
    tezke = _ano_ne(sdilene.get("tezke_nasledky"))
    bezvedomi = _ano_ne(sdilene.get("bezvedomi_nebo_tezka_ujma"))
    zpusobilost = _ano_ne(sdilene.get("predpoklad_zmeny_zpusobilosti"))
    navraty = [
        _overit_navrat_evidence(polozka) for polozka in evidence.get("navraty") or []
    ]
    obdobi = session.scalars(
        select(AccidentDpnPeriod).where(AccidentDpnPeriod.accident_id == accident_id)
    ).all()
    podle_id = {row.id: row for row in obdobi}
    podle_zahajeni: dict[date, list[AccidentDpnPeriod]] = {}
    for row in obdobi:
        if row.zahajeni is not None:
            podle_zahajeni.setdefault(row.zahajeni, []).append(row)
    ulozene: list[tuple[int | None, dict]] = []
    for polozka in navraty:
        ulozene.append(
            (_period_id_navratu(polozka, podle_id, podle_zahajeni), polozka)
        )
    shared = session.get(AccidentDpnCareShared, accident_id)
    if shared is None:
        shared = AccidentDpnCareShared(accident_id=accident_id)
        session.add(shared)
    shared.work_category = kategorie
    shared.professional_risk = riziko
    shared.severe_consequences = tezke
    shared.unconsciousness_or_severe_harm = bezvedomi
    shared.fitness_change_presumed = zpusobilost
    ponechat = {period_id for period_id, _polozka in ulozene}
    existujici = session.scalars(
        select(AccidentDpnCareReturn).where(
            AccidentDpnCareReturn.accident_id == accident_id,
            AccidentDpnCareReturn.poradi == PORADI_AKTUALNIHO_NAVRATU,
        )
    ).all()
    for row in existujici:
        if row.period_id not in ponechat:
            session.delete(row)
    for period_id, polozka in ulozene:
        row = _radek_navratu(session, accident_id, period_id)
        if row is None:
            row = AccidentDpnCareReturn(
                accident_id=accident_id,
                period_id=period_id,
                poradi=PORADI_AKTUALNIHO_NAVRATU,
            )
            session.add(row)
        row.return_date = polozka["datum_navratu"]
        row.return_mode = polozka["zpusob_navratu"]
        row.exam_date = polozka["datum_prohlidky"]
        row.exam_result = polozka["vysledek_prohlidky"]
        row.exam_reason = polozka["duvod_prohlidky"]
        row.work_category = polozka["kategorie_prace"]
        row.professional_risk = polozka["profesni_riziko"]


def stavy_rezu_pece(
    prehled,
    *,
    sdilene: SpolecneUdajePece,
    navraty: tuple[NavratObdobiPece, ...],
) -> tuple[StavRezuPece, ...]:
    """Stav každého období v chronologickém pořadí. Oddělené úseky nesčítá."""
    lze = not prehled.prekryv and not prehled.neplatna_obdobi
    shared = _ns_sdilene(sdilene)
    skupiny = _skupiny_rezu(prehled.obdobi)
    stavy: list[StavRezuPece] = []
    for skupina in skupiny:
        posledni = skupina[-1]
        blok_probiha = any(polozka.probihajici for polozka in skupina) or posledni.ukonceni is None
        povinnost = None
        if lze and not blok_probiha and posledni.ukonceni is not None and posledni.delka is not None:
            navraty_bloku = [_ns_navrat(_navrat_rezu(polozka, navraty)) for polozka in skupina]
            historicka = None
            for navrat in navraty_bloku[:-1]:
                if navrat is not None and navrat.exam_date is not None:
                    historicka = navrat.exam_date
            povinnost = _povinnost(
                accident_id=prehled.accident_id,
                period_id=None if posledni.zdroj == ZDROJ_PRVOTNI else posledni.period_id,
                zahajeni=skupina[0].zahajeni,
                ukonceni=posledni.ukonceni,
                delka=posledni.delka if len(skupina) == 1 else _delka_bloku(skupina[0].zahajeni, posledni.ukonceni),
                navrat=navraty_bloku[-1],
                shared=shared,
                historicka=historicka,
            )
        for poradi, polozka in enumerate(skupina):
            navrat = _navrat_rezu(polozka, navraty)
            vlastni_prohlidka = None if navrat is None else navrat.datum_prohlidky
            historicka_rezu = None
            if vlastni_prohlidka is not None and not (poradi == len(skupina) - 1 and not blok_probiha):
                historicka_rezu = vlastni_prohlidka
            stavy.append(
                StavRezuPece(
                    zahajeni=polozka.zahajeni,
                    ukonceni=polozka.ukonceni,
                    delka_rezu=polozka.delka if polozka.ukonceni is not None else polozka.delka_k_rozhodnemu_dni,
                    pokracovani=poradi > 0,
                    prvni_v_bloku=poradi == 0,
                    posledni_v_bloku=poradi == len(skupina) - 1,
                    blok_zahajeni=skupina[0].zahajeni,
                    blok_ukonceni=posledni.ukonceni,
                    blok_delka=None if blok_probiha else _delka_bloku(skupina[0].zahajeni, posledni.ukonceni),
                    probiha=blok_probiha,
                    lze_vypocitat=lze,
                    povinnost=povinnost if poradi == len(skupina) - 1 else None,
                    historicka_prohlidka_rezu=historicka_rezu,
                )
            )
    return _doplnit_nasledne_vyporadani(tuple(stavy))


def _doplnit_nasledne_vyporadani(
    stavy: tuple[StavRezuPece, ...],
) -> tuple[StavRezuPece, ...]:
    povinnosti = tuple(stav.povinnost for stav in stavy if stav.povinnost is not None)
    if not povinnosti:
        return stavy
    nove = _vyporadat_naslednymi_prohlidky(povinnosti)
    poradi = 0
    vysledek: list[StavRezuPece] = []
    for stav in stavy:
        if stav.povinnost is None:
            vysledek.append(stav)
            continue
        vysledek.append(replace(stav, povinnost=nove[poradi]))
        poradi += 1
    return tuple(vysledek)


def texty_duvodu_prohlidky(
    povinnost: PovinnostMimoradneProhlidky,
    sdilene: SpolecneUdajePece,
) -> tuple[str, ...]:
    """Věty do záhlaví. Druh úrazu nemění."""
    texty: list[str] = []
    if povinnost.duvod_delky:
        texty.append(
            f"Nepřetržité přerušení práce trvá {povinnost.delka_dnu} "
            "kalendářních dnů a přesahuje 8 týdnů."
        )
    if povinnost.vyjimka_kategorie_1_bez_rizika:
        texty.append(
            "Práce kategorie 1 bez profesního rizika. "
            "Délka sama o sobě prohlídku nevyžaduje."
        )
    if sdilene.tezke_nasledky == EXAM_REQUIRED_YES:
        texty.append("Úraz měl těžké následky.")
    if sdilene.bezvedomi_nebo_tezka_ujma == EXAM_REQUIRED_YES:
        texty.append(
            "V souvislosti s úrazem došlo k bezvědomí nebo jiné těžké újmě na zdraví."
        )
    if sdilene.predpoklad_zmeny_zpusobilosti == EXAM_REQUIRED_YES:
        texty.append(
            "Existuje důvodný předpoklad změny nebo ztráty zdravotní způsobilosti."
        )
    if not texty and not povinnost.vyzadovana:
        texty.append("Podle zadaných údajů mimořádná prohlídka není povinná.")
    return tuple(texty)


def _delka_bloku(zahajeni: date, ukonceni: date | None) -> int | None:
    if ukonceni is None:
        return None
    return (ukonceni - zahajeni).days + 1


def _skupiny_rezu(obdobi) -> list[list]:
    if not obdobi:
        return []
    skupiny = [[obdobi[0]]]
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
    return skupiny


def _navrat_rezu(obdobi, navraty: tuple[NavratObdobiPece, ...]) -> NavratObdobiPece | None:
    for navrat in navraty:
        if obdobi.zdroj == ZDROJ_PRVOTNI and navrat.prvotni:
            return navrat
        if obdobi.zdroj == ZDROJ_PRVOTNI or navrat.prvotni:
            continue
        if navrat.period_id is not None and navrat.period_id == obdobi.period_id:
            return navrat
        if navrat.period_id is None and navrat.zahajeni == obdobi.zahajeni:
            return navrat
    return None


def _ns_sdilene(sdilene: SpolecneUdajePece):
    from types import SimpleNamespace

    return SimpleNamespace(
        work_category=sdilene.kategorie_prace or None,
        professional_risk=sdilene.profesni_riziko or None,
        severe_consequences=sdilene.tezke_nasledky or None,
        unconsciousness_or_severe_harm=sdilene.bezvedomi_nebo_tezka_ujma or None,
        fitness_change_presumed=sdilene.predpoklad_zmeny_zpusobilosti or None,
    )


def _ns_navrat(navrat: NavratObdobiPece | None):
    from types import SimpleNamespace

    if navrat is None:
        return None
    return SimpleNamespace(
        return_date=navrat.datum_navratu,
        return_mode=navrat.zpusob_navratu or None,
        exam_date=navrat.datum_prohlidky,
        work_category=navrat.kategorie_prace or None,
        professional_risk=navrat.profesni_riziko or None,
    )


def _sdilene_z_radku(shared: AccidentDpnCareShared) -> SpolecneUdajePece:
    return SpolecneUdajePece(
        kategorie_prace=shared.work_category or "",
        profesni_riziko=shared.professional_risk or "",
        tezke_nasledky=shared.severe_consequences or "",
        bezvedomi_nebo_tezka_ujma=shared.unconsciousness_or_severe_harm or "",
        predpoklad_zmeny_zpusobilosti=shared.fitness_change_presumed or "",
    )


def _navrat_z_radku(row: AccidentDpnCareReturn) -> NavratObdobiPece:
    return NavratObdobiPece(
        prvotni=row.period_id is None,
        period_id=row.period_id,
        zahajeni=None,
        datum_navratu=row.return_date,
        zpusob_navratu=row.return_mode or "",
        datum_prohlidky=row.exam_date,
        vysledek_prohlidky=row.exam_result or "",
        duvod_prohlidky=row.exam_reason or "",
        kategorie_prace=row.work_category or "",
        profesni_riziko=row.professional_risk or "",
    )


def _overit_navrat_evidence(polozka: dict) -> dict:
    return {
        "prvotni": bool(polozka.get("prvotni")),
        "period_id": polozka.get("period_id"),
        "zahajeni": _datum(polozka.get("zahajeni")),
        "datum_navratu": _datum(polozka.get("datum_navratu")),
        "zpusob_navratu": _volba(polozka.get("zpusob_navratu"), RETURN_MODES),
        "datum_prohlidky": _datum(polozka.get("datum_prohlidky")),
        "vysledek_prohlidky": _volba(polozka.get("vysledek_prohlidky"), EXAM_RESULTS),
        "duvod_prohlidky": str(polozka.get("duvod_prohlidky") or "").strip() or None,
        "kategorie_prace": _kategorie(polozka.get("kategorie_prace")),
        "profesni_riziko": _riziko(polozka.get("profesni_riziko")),
    }


def _period_id_navratu(polozka: dict, podle_id: dict, podle_zahajeni: dict) -> int | None:
    if polozka["prvotni"]:
        return None
    period_id = polozka.get("period_id")
    if period_id is not None:
        if period_id not in podle_id:
            raise PeceNavratChyba(_CHYBA_OBDOBI)
        return period_id
    zahajeni = polozka.get("zahajeni")
    shody = podle_zahajeni.get(zahajeni) or []
    if len(shody) != 1:
        raise PeceNavratChyba(_CHYBA_OBDOBI)
    return shody[0].id
