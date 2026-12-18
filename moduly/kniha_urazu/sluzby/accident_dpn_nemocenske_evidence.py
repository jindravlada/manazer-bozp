"""Evidence odeslání podkladů k nemocenskému po souvislých úsecích.

Identita úseku je jeho první období. Prodloužení navazující DPN ji nemění,
proto už uložené odeslání zůstane. Nový oddělený úsek evidenci nepřebírá.
Při rozdělení nebo spojení se údaj nepřesouvá na jinou identitu.

Migrace přenese JSON jen tam, kde existuje právě jeden platný souvislý úsek.
Jinak údaj zůstane jako historická evidence a žádný úsek nesplní. JSON se
nemění, chybějící údaje se nedoplňují a vlastní lhůta odeslání nevzniká.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from moduly.kniha_urazu.modely.accident import Accident
from moduly.kniha_urazu.modely.accident_dpn_evidence import AccidentDpnSicknessSend
from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod
from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske import (
    UsekPodkladuNemocenskeho,
    vypocitat_podklady_nemocenskeho,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    NavrhOpakovaneDpn,
    ZDROJ_OPAKOVANE,
    ZDROJ_PRVOTNI,
    accident_episode_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    cssz_row_has_recorded_data,
    cssz_saved_row,
    parse_saved_date,
)

MIGRACE_NEMOCENSKEHO = "accident_dpn_sickness_send_history_2026"
ZALOHA_NEMOCENSKEHO_PREFIX = "pred-migraci-nemocenskeho"
PRIRAZENI_USEK = "usek"
PRIRAZENI_HISTORICKA = "historicka"
ZPUSOBY_ODESLANI = (
    "Datová schránka",
    "E-mail",
    "Listinná podoba",
    "Jiný způsob",
)
# Jen seskupení uložených období. Není to lhůta ani systémové datum.
_DEN_SESTAVENI_USEKU = date.max

_CHYBA_ZALOHA = (
    "Migrace podkladů k nemocenskému se nespustila, protože se nepodařilo "
    "vytvořit nebo ověřit zálohu."
)
_CHYBA_NESHODA = (
    "Migraci podkladů k nemocenskému nelze provést. Uložená evidence se "
    "neshoduje s původním JSON a chybějící údaje se nedoplňují."
)
_CHYBA_JSON = "Migrace podkladů k nemocenskému by změnila původní JSON šetření."
_CHYBA_URAZ = "Pracovní úraz nebyl nalezen."
_CHYBA_OBDOBI = "Období DPN nebylo nalezeno."
_CHYBA_DATUM = "Datum odeslání podkladů není platné."
_CHYBA_UDAJ = "Údaj odeslání podkladů není platný."
_CHYBA_ZPUSOB = "Způsob odeslání podkladů není platný."
_CHYBA_USEK = "K datu odeslání není souvislý úsek DPN."
_CHYBA_VYPOCET = "Úseky DPN nelze spočítat. Datum odeslání nelze ověřit."
TEXT_DATUM_PRED_ZACATKEM = (
    "Datum odeslání předchází začátku tohoto úseku DPN. "
    "Povinnost tím není splněná. Datum upravte nebo vymažte."
)
TEXT_DATUM_V_BUDOUCNOSTI = (
    "Datum odeslání je v budoucnosti. "
    "Povinnost tím není splněná. Datum upravte nebo vymažte."
)


class NemocenskeChyba(Exception):
    """Odmítnutý zápis odeslání. Databáze zůstane beze změny."""


class MigraceNemocenskehoChyba(Exception):
    """Převod se neprovedl. Databáze zůstává ve stavu před jeho zápisem."""


@dataclass(frozen=True)
class VysledekMigraceNemocenskeho:
    provedeno: bool
    jiz_dokonceno: bool
    zaloha: Path | None
    pocet_useku: int
    pocet_historickych: int


@dataclass(frozen=True)
class OdeslaniPodkladuNemocenskeho:
    """Uložené údaje jednoho řádku. Historický řádek úsek nesplňuje."""

    accident_id: int
    period_id: int | None
    prirazeni: str
    predano: bool | None
    kompletni: bool | None
    datum: date | None
    datum_text: str | None
    cas: str | None
    zpusob: str | None
    upresneni: str | None

    def je_splneno(self) -> bool:
        if self.prirazeni != PRIRAZENI_USEK:
            return False
        return bool(
            self.predano
            or self.kompletni
            or self.datum is not None
            or (self.datum_text or "").strip()
        )


@dataclass(frozen=True)
class EvidenceOdeslaniNemocenskeho:
    useky: tuple[OdeslaniPodkladuNemocenskeho, ...]
    historicka: OdeslaniPodkladuNemocenskeho | None


@dataclass(frozen=True)
class StavOdeslaniUseku:
    identita_zdroj: str
    identita_obdobi: int | None
    zahajeni: date
    ukonceni: date | None
    delka_dnu: int
    probiha: bool
    vyzadovana: bool
    odeslani: OdeslaniPodkladuNemocenskeho | None
    splneno: bool


@dataclass(frozen=True)
class VysledekEvidenceOdeslani:
    lze_vypocitat: bool
    vyjimka_cizi_zamestnanec: bool
    useky: tuple[StavOdeslaniUseku, ...]
    neprirazena: tuple[OdeslaniPodkladuNemocenskeho, ...]
    historicka: OdeslaniPodkladuNemocenskeho | None


def duvod_data_odeslani(
    datum: date | None,
    zahajeni: date,
    rozhodny_den: date,
) -> str | None:
    """Prázdný text znamená datum v pořádku. Odeslání před 15. dnem zůstává platné.

    Datum nesmí předcházet začátku úseku ani ležet za rozhodným dnem.
    Konec DPN se nehlídá: podklady lze odeslat i po návratu do práce.
    """
    if datum is None:
        return None
    if isinstance(datum, datetime) or not isinstance(datum, date):
        return _CHYBA_DATUM
    if isinstance(zahajeni, datetime) or not isinstance(zahajeni, date):
        return _CHYBA_DATUM
    if isinstance(rozhodny_den, datetime) or not isinstance(rozhodny_den, date):
        return _CHYBA_DATUM
    if datum > rozhodny_den:
        return TEXT_DATUM_V_BUDOUCNOSTI
    if datum < zahajeni:
        return TEXT_DATUM_PRED_ZACATKEM
    return None


def nektery_usek_vyzaduje_neodeslane(
    accident_id: int,
    *,
    rozhodny_den: date,
) -> bool:
    """True, když aspoň jeden souvislý úsek podklady vyžaduje a nemá je odeslané.

    Historická evidence úsek nesplňuje. Neplatný výpočet povinnost nevytváří.
    """
    vysledek = stav_odeslani_useku(accident_id, rozhodny_den=rozhodny_den)
    if not vysledek.lze_vypocitat:
        return False
    return any(usek.vyzadovana and not usek.splneno for usek in vysledek.useky)


def evidence_nemocenskeho_je_aktivni() -> bool:
    """Nové rozhraní až po úspěšném převodu. Neúspěch příznak nezapíše."""
    from core.database.database_initializer import _data_migration_applied

    return _data_migration_applied(MIGRACE_NEMOCENSKEHO)


def migrovat_odeslani_nemocenskeho() -> VysledekMigraceNemocenskeho:
    """Přenese vyplněné podklady. Volá ji standardní aktualizace databáze."""
    if _priznak_existuje():
        return VysledekMigraceNemocenskeho(
            provedeno=False,
            jiz_dokonceno=True,
            zaloha=None,
            pocet_useku=0,
            pocet_historickych=0,
        )
    zaloha = _zaloha_pred_zapisem()
    from core.database.session import transaction

    with transaction() as session:
        useku, historickych = _prevest(session)
        _overit_json_beze_zmeny(session)
        _zapsat_priznak(session)
    return VysledekMigraceNemocenskeho(
        provedeno=True,
        jiz_dokonceno=False,
        zaloha=zaloha,
        pocet_useku=useku,
        pocet_historickych=historickych,
    )


def ulozit_odeslani_useku(
    accident_id: int,
    period_id: int | None,
    *,
    predano: bool | None,
    kompletni: bool | None,
    datum: date | None,
    cas: str | None,
    zpusob: str | None,
    upresneni: str | None,
    datum_text: str | None = None,
    rozhodny_den: date | None = None,
) -> None:
    """Zapíše odeslání identity úseku. Prázdné údaje řádek smažou.

    ``period_id`` prázdné je úsek začínající prvotní DPN. Historickou
    evidenci tato funkce nemění ani na úsek nepřenáší. Datum před začátkem
    úseku nebo za rozhodným dnem se nezapíše. Už uložené datum se při
    pozdější změně DPN samo nemaže.
    """
    from core.database.session import transaction

    if datum is not None:
        _odmitnout_neplatne_datum(accident_id, period_id, datum, rozhodny_den)
    with transaction() as session:
        _vyzadovat_uraz(session, accident_id)
        _vyzadovat_obdobi(session, accident_id, period_id)
        row = _radek(session, accident_id, PRIRAZENI_USEK, period_id)
        hodnoty = _hodnoty_od_uzivatele(
            predano=predano,
            kompletni=kompletni,
            datum=datum,
            cas=cas,
            zpusob=zpusob,
            upresneni=upresneni,
            datum_text=datum_text,
            zachovany_zpusob=None if row is None else row.zpusob,
        )
        if not _ma_udaje(hodnoty):
            if row is not None:
                session.delete(row)
            return
        if row is None:
            row = AccidentDpnSicknessSend(
                accident_id=accident_id,
                period_id=period_id,
                prirazeni=PRIRAZENI_USEK,
            )
            session.add(row)
        _nastavit(row, hodnoty)


def vymazat_odeslani_useku(accident_id: int, period_id: int | None) -> None:
    """Smaže odeslání jedné identity. Historickou evidenci nechá."""
    from core.database.session import transaction

    with transaction() as session:
        _vyzadovat_uraz(session, accident_id)
        row = _radek(session, accident_id, PRIRAZENI_USEK, period_id)
        if row is not None:
            session.delete(row)


def vymazat_historickou_evidenci(accident_id: int) -> None:
    """Smaže nepřiřazenou historickou evidenci. Úseky nemění."""
    from core.database.session import transaction

    with transaction() as session:
        _vyzadovat_uraz(session, accident_id)
        row = _radek(session, accident_id, PRIRAZENI_HISTORICKA, None)
        if row is not None:
            session.delete(row)


def nacist_evidenci_odeslani(accident_id: int) -> EvidenceOdeslaniNemocenskeho:
    from core.database.session import transaction

    with transaction() as session:
        radky = [
            _zaznam(row)
            for row in session.scalars(
                select(AccidentDpnSicknessSend)
                .where(AccidentDpnSicknessSend.accident_id == accident_id)
                .order_by(AccidentDpnSicknessSend.id)
            ).all()
        ]
    historicka = None
    useky: list[OdeslaniPodkladuNemocenskeho] = []
    for zaznam in radky:
        if zaznam.prirazeni == PRIRAZENI_HISTORICKA:
            historicka = zaznam
        else:
            useky.append(zaznam)
    return EvidenceOdeslaniNemocenskeho(useky=tuple(useky), historicka=historicka)


def stav_odeslani_useku(
    accident_id: int,
    *,
    rozhodny_den: date,
) -> VysledekEvidenceOdeslani:
    """Spojí výpočet úseků s evidencí. Splnění mezi identitami nepřenáší."""
    if isinstance(rozhodny_den, datetime) or not isinstance(rozhodny_den, date):
        raise NemocenskeChyba(_CHYBA_DATUM)
    vypocet = vypocitat_podklady_nemocenskeho(
        accident_id,
        rozhodny_den=rozhodny_den,
    )
    evidence = nacist_evidenci_odeslani(accident_id)
    if not vypocet.lze_vypocitat:
        return VysledekEvidenceOdeslani(
            lze_vypocitat=False,
            vyjimka_cizi_zamestnanec=vypocet.vyjimka_cizi_zamestnanec,
            useky=(),
            neprirazena=evidence.useky,
            historicka=evidence.historicka,
        )
    prirazene: list[StavOdeslaniUseku] = []
    pouzite: set[tuple[str, int | None]] = set()
    for usek in vypocet.useky:
        klic = (usek.identita_zdroj, usek.identita_obdobi)
        odeslani = _pro_identitu(evidence.useky, klic)
        if odeslani is not None:
            pouzite.add(klic)
        prirazene.append(_stav_useku(usek, odeslani, rozhodny_den))
    neprirazena = tuple(
        zaznam
        for zaznam in evidence.useky
        if _klic_zaznamu(zaznam) not in pouzite
    )
    return VysledekEvidenceOdeslani(
        lze_vypocitat=True,
        vyjimka_cizi_zamestnanec=vypocet.vyjimka_cizi_zamestnanec,
        useky=tuple(prirazene),
        neprirazena=neprirazena,
        historicka=evidence.historicka,
    )


def _stav_useku(
    usek: UsekPodkladuNemocenskeho,
    odeslani: OdeslaniPodkladuNemocenskeho | None,
    rozhodny_den: date,
) -> StavOdeslaniUseku:
    return StavOdeslaniUseku(
        identita_zdroj=usek.identita_zdroj,
        identita_obdobi=usek.identita_obdobi,
        zahajeni=usek.zahajeni,
        ukonceni=usek.ukonceni,
        delka_dnu=usek.delka_dnu,
        probiha=usek.probiha,
        vyzadovana=usek.vyzadovana,
        odeslani=odeslani,
        splneno=_odeslani_splnuje_usek(odeslani, usek.zahajeni, rozhodny_den),
    )


def _odeslani_splnuje_usek(
    odeslani: OdeslaniPodkladuNemocenskeho | None,
    zahajeni: date,
    rozhodny_den: date,
) -> bool:
    """Chronologicky neplatné datum úsek nesplní, i když řádek zůstane uložený."""
    if odeslani is None or not odeslani.je_splneno():
        return False
    if odeslani.datum is None:
        return True
    return duvod_data_odeslani(odeslani.datum, zahajeni, rozhodny_den) is None


def _odmitnout_neplatne_datum(
    accident_id: int,
    period_id: int | None,
    datum: date,
    rozhodny_den: date | None,
) -> None:
    if rozhodny_den is None:
        raise NemocenskeChyba(_CHYBA_DATUM)
    vypocet = vypocitat_podklady_nemocenskeho(
        accident_id,
        rozhodny_den=rozhodny_den,
    )
    if not vypocet.lze_vypocitat:
        raise NemocenskeChyba(_CHYBA_VYPOCET)
    zahajeni = None
    for usek in vypocet.useky:
        if period_id is None:
            shoda = (
                usek.identita_zdroj == ZDROJ_PRVOTNI and usek.identita_obdobi is None
            )
        else:
            shoda = (
                usek.identita_zdroj == ZDROJ_OPAKOVANE
                and usek.identita_obdobi == period_id
            )
        if shoda:
            zahajeni = usek.zahajeni
            break
    if zahajeni is None:
        raise NemocenskeChyba(_CHYBA_USEK)
    duvod = duvod_data_odeslani(datum, zahajeni, rozhodny_den)
    if duvod:
        raise NemocenskeChyba(duvod)


def _pro_identitu(
    radky: tuple[OdeslaniPodkladuNemocenskeho, ...],
    klic: tuple[str, int | None],
) -> OdeslaniPodkladuNemocenskeho | None:
    for zaznam in radky:
        if _klic_zaznamu(zaznam) == klic:
            return zaznam
    return None


def _klic_zaznamu(
    zaznam: OdeslaniPodkladuNemocenskeho,
) -> tuple[str, int | None]:
    if zaznam.period_id is None:
        return (ZDROJ_PRVOTNI, None)
    return (ZDROJ_OPAKOVANE, zaznam.period_id)


def _prevest(session: Session) -> tuple[int, int]:
    session.info["nemocenske_json_pred"] = _snimek_json(session)
    useku = 0
    historickych = 0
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
        if session.get(Accident, investigation.accident_id) is None:
            continue
        hodnoty = _hodnoty_z_json(cssz_saved_row(parsed))
        if hodnoty is None:
            continue
        cil = _cil_migrace(session, investigation.accident_id)
        if _doplnit(session, investigation.accident_id, cil[0], cil[1], hodnoty):
            if cil[0] == PRIRAZENI_USEK:
                useku += 1
            else:
                historickych += 1
    return useku, historickych


def _cil_migrace(session: Session, accident_id: int) -> tuple[str, int | None]:
    """Úsek jen při právě jednom platném souvislém období. Jinak historie."""
    accident = session.get(Accident, accident_id)
    if accident is None:
        return PRIRAZENI_HISTORICKA, None
    obdobi = session.scalars(
        select(AccidentDpnPeriod)
        .where(AccidentDpnPeriod.accident_id == accident_id)
        .order_by(AccidentDpnPeriod.poradi, AccidentDpnPeriod.id)
    ).all()
    prehled = accident_episode_service.prehled_navrhu_dpn(
        accident_id=accident.id,
        accident_date=accident.accident_date,
        dpn_od=accident.dpn_od,
        dpn_do=accident.dpn_do,
        opakovane=[
            NavrhOpakovaneDpn(
                period_id=int(row.id),
                zahajeni=row.zahajeni,
                ukonceni=row.ukonceni,
            )
            for row in obdobi
        ],
        rozhodny_den=_DEN_SESTAVENI_USEKU,
    )
    if (
        prehled.prekryv
        or prehled.neplatna_obdobi
        or len(prehled.souvisla_obdobi) != 1
        or not prehled.souvisla_obdobi[0].odkazy
    ):
        return PRIRAZENI_HISTORICKA, None
    _zdroj, period_id = prehled.souvisla_obdobi[0].odkazy[0]
    return PRIRAZENI_USEK, period_id


def _doplnit(
    session: Session,
    accident_id: int,
    prirazeni: str,
    period_id: int | None,
    hodnoty: dict,
) -> bool:
    row = _radek(session, accident_id, prirazeni, period_id)
    if row is None:
        row = AccidentDpnSicknessSend(
            accident_id=accident_id,
            period_id=period_id,
            prirazeni=prirazeni,
        )
        session.add(row)
    for name, value in hodnoty.items():
        current = getattr(row, name)
        if current in (None, ""):
            if value not in (None, ""):
                setattr(row, name, value)
            continue
        if value in (None, ""):
            continue
        if current != value:
            raise MigraceNemocenskehoChyba(_CHYBA_NESHODA)
    return True


def _hodnoty_z_json(row: dict) -> dict | None:
    if not cssz_row_has_recorded_data(row):
        return None
    datum = parse_saved_date(row.get("datum"))
    raw_datum = row.get("datum")
    datum_text = None
    if datum is None and isinstance(raw_datum, str) and raw_datum.strip():
        datum_text = raw_datum.strip()
    return {
        "predano": _vlajka(row, "predano"),
        "kompletni": _vlajka(row, "kompletni"),
        "datum": datum,
        "datum_text": datum_text,
        "cas": _text(row.get("cas")),
        "zpusob": _text(row.get("zpusob")),
        "upresneni": _text(row.get("upresneni")),
    }


def _hodnoty_od_uzivatele(
    *,
    predano: bool | None,
    kompletni: bool | None,
    datum: date | None,
    cas: str | None,
    zpusob: str | None,
    upresneni: str | None,
    datum_text: str | None = None,
    zachovany_zpusob: str | None = None,
) -> dict:
    if predano is not None and not isinstance(predano, bool):
        raise NemocenskeChyba(_CHYBA_UDAJ)
    if kompletni is not None and not isinstance(kompletni, bool):
        raise NemocenskeChyba(_CHYBA_UDAJ)
    if isinstance(datum, datetime) or (datum is not None and not isinstance(datum, date)):
        raise NemocenskeChyba(_CHYBA_DATUM)
    zpusob_text = _text(zpusob)
    if (
        zpusob_text is not None
        and zpusob_text not in ZPUSOBY_ODESLANI
        and zpusob_text != _text(zachovany_zpusob)
    ):
        raise NemocenskeChyba(_CHYBA_ZPUSOB)
    return {
        "predano": predano,
        "kompletni": kompletni,
        "datum": datum,
        "datum_text": _text(datum_text),
        "cas": _text(cas),
        "zpusob": zpusob_text,
        "upresneni": _text(upresneni),
    }


def _ma_udaje(hodnoty: dict) -> bool:
    if (hodnoty.get("datum_text") or "").strip():
        return True
    return cssz_row_has_recorded_data(
        {
            "predano": hodnoty["predano"],
            "kompletni": hodnoty["kompletni"],
            "datum": hodnoty["datum"],
            "cas": hodnoty["cas"],
            "zpusob": hodnoty["zpusob"],
            "upresneni": hodnoty["upresneni"],
        }
    )


def _nastavit(row: AccidentDpnSicknessSend, hodnoty: dict) -> None:
    for name, value in hodnoty.items():
        setattr(row, name, value)


def _vlajka(row: dict, key: str) -> bool | None:
    if key not in row:
        return None
    value = row.get(key)
    if value is True or value == 1:
        return True
    if value is False or value == 0:
        return False
    return None


def _text(value) -> str | None:
    if not isinstance(value, str):
        return None
    text_value = value.strip()
    return text_value or None


def _zaznam(row: AccidentDpnSicknessSend) -> OdeslaniPodkladuNemocenskeho:
    return OdeslaniPodkladuNemocenskeho(
        accident_id=int(row.accident_id),
        period_id=None if row.period_id is None else int(row.period_id),
        prirazeni=row.prirazeni,
        predano=row.predano,
        kompletni=row.kompletni,
        datum=row.datum,
        datum_text=row.datum_text,
        cas=row.cas,
        zpusob=row.zpusob,
        upresneni=row.upresneni,
    )


def _radek(
    session: Session,
    accident_id: int,
    prirazeni: str,
    period_id: int | None,
) -> AccidentDpnSicknessSend | None:
    statement = select(AccidentDpnSicknessSend).where(
        AccidentDpnSicknessSend.accident_id == accident_id,
        AccidentDpnSicknessSend.prirazeni == prirazeni,
    )
    if period_id is None:
        statement = statement.where(AccidentDpnSicknessSend.period_id.is_(None))
    else:
        statement = statement.where(AccidentDpnSicknessSend.period_id == period_id)
    return session.scalars(statement).first()


def _vyzadovat_uraz(session: Session, accident_id: int) -> None:
    if session.get(Accident, accident_id) is None:
        raise NemocenskeChyba(_CHYBA_URAZ)


def _vyzadovat_obdobi(
    session: Session,
    accident_id: int,
    period_id: int | None,
) -> None:
    if period_id is None:
        return
    period = session.get(AccidentDpnPeriod, period_id)
    if period is None or period.accident_id != accident_id:
        raise NemocenskeChyba(_CHYBA_OBDOBI)


def _priznak_existuje() -> bool:
    from core.database.database_initializer import _data_migration_applied

    return _data_migration_applied(MIGRACE_NEMOCENSKEHO)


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
            filename_prefix=ZALOHA_NEMOCENSKEHO_PREFIX,
            blocked_operation="Migrace podkladů k nemocenskému nebyla spuštěna.",
            backups_dir=storage_service.backups_dir,
        )
    except ValueError as exc:
        raise MigraceNemocenskehoChyba(f"{_CHYBA_ZALOHA}\n\n{exc}") from exc
    return path


def _overit_json_beze_zmeny(session: Session) -> None:
    session.flush()
    puvodni = session.info.get("nemocenske_json_pred")
    aktualni = _snimek_json(session)
    if puvodni is None or aktualni != puvodni:
        raise MigraceNemocenskehoChyba(_CHYBA_JSON)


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
        {"name": MIGRACE_NEMOCENSKEHO, "applied_at": datetime.now()},
    )
