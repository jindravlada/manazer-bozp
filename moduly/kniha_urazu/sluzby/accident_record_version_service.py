"""Servisní evidence verzí záznamu o pracovním úrazu.

Platí jen pro úraz vzniklý od 1. 1. 2026 a jen poté, co byl prvotní záznam
odeslán. Odeslání se čte ze stávajícího JSON šetření. Tato vrstva JSON
nezapisuje, povinnosti nezakládá a migraci nespouští.

Pořadí 0 je referenční prvotní záznam. Aktualizace začínají od 1. Číslo se
počítá ze všech verzí úrazu, včetně zrušených a přesunutých. Neodeslaná
aktualizace přijme další důvod. Odeslaná nebo splněná aktualizace už další
důvod nepřijme; vznikne další číslo i tehdy, když její navazující povinnosti
ještě nejsou splněné.

Stejná změna se pozná podle klíče změny v rámci úrazu. Shodný klíč, původ
a znění se jen vrátí. Jiný původ nebo jiné znění téhož klíče se odmítne.
Nová změna stejného původu má jiný klíč, i když má stejné znění důvodu.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from moduly.kniha_urazu.modely.accident import Accident
from moduly.kniha_urazu.modely.accident_record_version import (
    DRUH_AKTUALIZACE,
    DRUH_PRVOTNI,
    KLIC_ZMENY_MAX_DELKA,
    PORADI_PRVOTNIHO_ZAZNAMU,
    POZNAMKA_ZJISTENI_MAX_DELKA,
    PUVODY_DUVODU,
    STAV_NEODESLANA,
    AccidentRecordVersion,
    AccidentRecordVersionReason,
)
from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
    RECORD_DUTY_GENERATION_COMBINED,
    accident_event_date,
    collect_obligation_rows_from_saved_data,
    je_novy_rezim_druhu_urazu,
    obligation_key_from_row,
    resolve_record_duty_generation,
    row_is_done,
)

CHYBA_REZIM = (
    "Aktualizaci lze evidovat jen u pracovního úrazu vzniklého od 1. 1. 2026."
)
CHYBA_NEODESLANO = (
    "Aktualizaci nelze založit, protože prvotní záznam dosud nebyl odeslán."
)
CHYBA_URAZ = "Pracovní úraz nebyl nalezen."
CHYBA_DUVOD = "Důvod aktualizace musí být vyplněný."
CHYBA_PUVOD = "Původ důvodu aktualizace není rozpoznán."
CHYBA_KLIC = "Klíč změny musí být vyplněný."
CHYBA_KLIC_DELKA = "Klíč změny může mít nejvýše 200 znaků."
CHYBA_KLIC_KONZISTENCE = (
    "Stejný klíč změny je u tohoto pracovního úrazu evidován "
    "s jiným původem nebo zněním důvodu."
)
CHYBA_POZNAMKA = "Poznámka ke zjištění může mít nejvýše 200 znaků."
CHYBA_VERZE = "Verze záznamu nebyla nalezena."
CHYBA_PRVOTNI_ZJISTENI = (
    "Datum a poznámku ke zjištění lze doplnit jen u aktualizace."
)
CHYBA_DATUM = "Datum zjištění má neplatný tvar."


class _Nezadano:
    """Hodnota, kterou volající nepředal."""


NEZADANO = _Nezadano()


class VerzeZaznamuChyba(Exception):
    """Odmítnutý zápis. Rozpracovaná transakce se celá zruší."""


@dataclass(frozen=True)
class VerzeZaznamu:
    id: int
    accident_id: int
    poradi: int
    druh: str
    stav: str
    datum_zjisteni: date | None
    poznamka_zjisteni: str
    zalozeno: datetime | None
    vznik_migraci: bool


@dataclass(frozen=True)
class DuvodVerze:
    id: int
    version_id: int
    puvod: str
    duvod: str
    klic_zmeny: str


@dataclass(frozen=True)
class VysledekZmeny:
    verze: VerzeZaznamu
    duvod: DuvodVerze
    nova_verze: bool
    novy_duvod: bool
    referencni_id: int | None


def technicky_cas() -> datetime:
    """Čas zápisu nového řádku. Výpočet termínů ho nepoužívá."""
    return datetime.now()


class AccidentRecordVersionService:
    """Čtení a zakládání verzí. Obrazovky ani start aplikace ho nevolají."""

    def nacti_verze(self, accident_id: int) -> list[VerzeZaznamu]:
        from core.database.session import transaction

        with transaction() as session:
            rows = session.scalars(
                select(AccidentRecordVersion)
                .where(AccidentRecordVersion.accident_id == int(accident_id))
                .order_by(AccidentRecordVersion.poradi)
            ).all()
            return [_verze_z(row) for row in rows]

    def nacti_duvody(self, version_id: int) -> list[DuvodVerze]:
        from core.database.session import transaction

        with transaction() as session:
            rows = session.scalars(
                select(AccidentRecordVersionReason)
                .where(AccidentRecordVersionReason.version_id == int(version_id))
                .order_by(AccidentRecordVersionReason.id)
            ).all()
            return [_duvod_z(row) for row in rows]

    def zaznamenat_zmenu(
        self,
        accident_id: int,
        *,
        puvod: str,
        duvod: str,
        klic_zmeny: str,
        datum_zjisteni: date | None = None,
        poznamka_zjisteni: str = "",
    ) -> VysledekZmeny:
        """Přidá důvod k neodeslané aktualizaci, nebo založí další aktualizaci.

        Datum a poznámka se uloží jen při založení nové aktualizace. Opakovaný
        klíč se shodným původem a zněním nic nezapíše a vrátí už uložený důvod.
        Stejný klíč s jiným původem nebo zněním se odmítne.
        """
        puvod_text = _puvod(puvod)
        duvod_text = _duvod(duvod)
        klic = _klic(klic_zmeny)
        datum = _datum(datum_zjisteni)
        poznamka = str(poznamka_zjisteni or "").strip()

        from core.database.session import transaction

        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            ulozeny = _duvod_klice(session, int(accident_id), klic)
            if ulozeny is not None:
                verze, duvod_radku = ulozeny
                if (
                    duvod_radku.puvod != puvod_text
                    or duvod_radku.duvod != duvod_text
                ):
                    raise VerzeZaznamuChyba(CHYBA_KLIC_KONZISTENCE)
                return VysledekZmeny(
                    verze=_verze_z(verze),
                    duvod=_duvod_z(duvod_radku),
                    nova_verze=False,
                    novy_duvod=False,
                    referencni_id=_id_reference(session, int(accident_id)),
                )

            uraz = session.execute(
                select(Accident.id, Accident.accident_date).where(
                    Accident.id == int(accident_id)
                )
            ).one_or_none()
            if uraz is None:
                raise VerzeZaznamuChyba(CHYBA_URAZ)
            vznik = accident_event_date(
                SimpleNamespace(accident_date=uraz.accident_date)
            )
            if not je_novy_rezim_druhu_urazu(vznik):
                raise VerzeZaznamuChyba(CHYBA_REZIM)
            if not _prvotni_zaznam_odeslan(session, int(accident_id)):
                raise VerzeZaznamuChyba(CHYBA_NEODESLANO)
            if poznamka:
                _overit_poznamku(poznamka)

            neodeslana = _neodeslana_aktualizace(session, int(accident_id))
            if neodeslana is None:
                _overit_poznamku(poznamka)
                _zajistit_referenci(session, int(accident_id))
                verze = _nova_aktualizace(
                    session,
                    int(accident_id),
                    datum_zjisteni=datum,
                    poznamka_zjisteni=poznamka,
                )
                nova_verze = True
            else:
                verze = neodeslana
                nova_verze = False
            duvod_radku = self._vlozit_duvod(
                session,
                verze,
                puvod=puvod_text,
                duvod=duvod_text,
                klic_zmeny=klic,
            )
            return VysledekZmeny(
                verze=_verze_z(verze),
                duvod=_duvod_z(duvod_radku),
                nova_verze=nova_verze,
                novy_duvod=True,
                referencni_id=_id_reference(session, int(accident_id)),
            )

    def doplnit_zjisteni(
        self,
        version_id: int,
        *,
        datum_zjisteni: date | None | _Nezadano = NEZADANO,
        poznamka_zjisteni: str | _Nezadano = NEZADANO,
    ) -> VerzeZaznamu:
        """Doplní datum nebo poznámku. Technický čas založení nemění."""
        from core.database.session import transaction

        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            verze = session.get(AccidentRecordVersion, int(version_id))
            if verze is None:
                raise VerzeZaznamuChyba(CHYBA_VERZE)
            if verze.druh != DRUH_AKTUALIZACE:
                raise VerzeZaznamuChyba(CHYBA_PRVOTNI_ZJISTENI)
            if not isinstance(datum_zjisteni, _Nezadano):
                verze.datum_zjisteni = _datum(datum_zjisteni)
            if not isinstance(poznamka_zjisteni, _Nezadano):
                verze.poznamka_zjisteni = _poznamka(poznamka_zjisteni)
            session.flush()
            return _verze_z(verze)

    def _vlozit_duvod(
        self,
        session: Session,
        verze: AccidentRecordVersion,
        *,
        puvod: str,
        duvod: str,
        klic_zmeny: str,
    ) -> AccidentRecordVersionReason:
        reason = AccidentRecordVersionReason(
            version_id=int(verze.id),
            puvod=puvod,
            duvod=duvod,
            klic_zmeny=klic_zmeny,
        )
        session.add(reason)
        session.flush()
        return reason


def nacti_verze(accident_id: int) -> list[VerzeZaznamu]:
    return accident_record_version_service.nacti_verze(accident_id)


def nacti_duvody(version_id: int) -> list[DuvodVerze]:
    return accident_record_version_service.nacti_duvody(version_id)


def zaznamenat_zmenu(
    accident_id: int,
    *,
    puvod: str,
    duvod: str,
    klic_zmeny: str,
    datum_zjisteni: date | None = None,
    poznamka_zjisteni: str = "",
) -> VysledekZmeny:
    return accident_record_version_service.zaznamenat_zmenu(
        accident_id,
        puvod=puvod,
        duvod=duvod,
        klic_zmeny=klic_zmeny,
        datum_zjisteni=datum_zjisteni,
        poznamka_zjisteni=poznamka_zjisteni,
    )


def doplnit_zjisteni(
    version_id: int,
    *,
    datum_zjisteni: date | None | _Nezadano = NEZADANO,
    poznamka_zjisteni: str | _Nezadano = NEZADANO,
) -> VerzeZaznamu:
    return accident_record_version_service.doplnit_zjisteni(
        version_id,
        datum_zjisteni=datum_zjisteni,
        poznamka_zjisteni=poznamka_zjisteni,
    )


def _puvod(value: str) -> str:
    text = str(value or "").strip()
    if text not in PUVODY_DUVODU:
        raise VerzeZaznamuChyba(CHYBA_PUVOD)
    return text


def _duvod(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise VerzeZaznamuChyba(CHYBA_DUVOD)
    return text


def _klic(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise VerzeZaznamuChyba(CHYBA_KLIC)
    if len(text) > KLIC_ZMENY_MAX_DELKA:
        raise VerzeZaznamuChyba(CHYBA_KLIC_DELKA)
    return text


def _datum(value: date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise VerzeZaznamuChyba(CHYBA_DATUM)
    return value


def _poznamka(value: str) -> str:
    text = str(value or "").strip()
    _overit_poznamku(text)
    return text


def _overit_poznamku(value: str) -> None:
    if len(value) > POZNAMKA_ZJISTENI_MAX_DELKA:
        raise VerzeZaznamuChyba(CHYBA_POZNAMKA)


def _verze_z(row: AccidentRecordVersion) -> VerzeZaznamu:
    return VerzeZaznamu(
        id=int(row.id),
        accident_id=int(row.accident_id),
        poradi=int(row.poradi),
        druh=row.druh,
        stav=row.stav,
        datum_zjisteni=row.datum_zjisteni,
        poznamka_zjisteni=row.poznamka_zjisteni or "",
        zalozeno=row.zalozeno,
        vznik_migraci=bool(row.vznik_migraci),
    )


def _duvod_z(row: AccidentRecordVersionReason) -> DuvodVerze:
    return DuvodVerze(
        id=int(row.id),
        version_id=int(row.version_id),
        puvod=row.puvod,
        duvod=row.duvod,
        klic_zmeny=row.klic_zmeny,
    )


def _duvod_klice(
    session: Session,
    accident_id: int,
    klic: str,
) -> tuple[AccidentRecordVersion, AccidentRecordVersionReason] | None:
    row = session.execute(
        select(AccidentRecordVersion, AccidentRecordVersionReason)
        .join(
            AccidentRecordVersionReason,
            AccidentRecordVersionReason.version_id == AccidentRecordVersion.id,
        )
        .where(
            AccidentRecordVersion.accident_id == accident_id,
            AccidentRecordVersionReason.klic_zmeny == klic,
        )
        .order_by(AccidentRecordVersion.poradi, AccidentRecordVersionReason.id)
    ).first()
    if row is None:
        return None
    return row[0], row[1]


def _id_reference(session: Session, accident_id: int) -> int | None:
    reference = _reference(session, accident_id)
    if reference is None or reference.id is None:
        return None
    return int(reference.id)


def _reference(session: Session, accident_id: int) -> AccidentRecordVersion | None:
    return session.scalar(
        select(AccidentRecordVersion).where(
            AccidentRecordVersion.accident_id == accident_id,
            AccidentRecordVersion.poradi == PORADI_PRVOTNIHO_ZAZNAMU,
        )
    )


def _neodeslana_aktualizace(
    session: Session,
    accident_id: int,
) -> AccidentRecordVersion | None:
    return session.scalar(
        select(AccidentRecordVersion)
        .where(
            AccidentRecordVersion.accident_id == accident_id,
            AccidentRecordVersion.druh == DRUH_AKTUALIZACE,
            AccidentRecordVersion.stav == STAV_NEODESLANA,
        )
        .order_by(AccidentRecordVersion.poradi.desc())
    )


def _zajistit_referenci(session: Session, accident_id: int) -> AccidentRecordVersion:
    reference = _reference(session, accident_id)
    if reference is not None:
        return reference
    reference = AccidentRecordVersion(
        accident_id=accident_id,
        poradi=PORADI_PRVOTNIHO_ZAZNAMU,
        druh=DRUH_PRVOTNI,
        stav=STAV_NEODESLANA,
        datum_zjisteni=None,
        poznamka_zjisteni="",
        zalozeno=technicky_cas(),
        vznik_migraci=False,
    )
    session.add(reference)
    session.flush()
    return reference


def _nova_aktualizace(
    session: Session,
    accident_id: int,
    *,
    datum_zjisteni: date | None,
    poznamka_zjisteni: str,
) -> AccidentRecordVersion:
    nejvyssi = session.scalar(
        select(func.max(AccidentRecordVersion.poradi)).where(
            AccidentRecordVersion.accident_id == accident_id
        )
    )
    verze = AccidentRecordVersion(
        accident_id=accident_id,
        poradi=int(nejvyssi or 0) + 1,
        druh=DRUH_AKTUALIZACE,
        stav=STAV_NEODESLANA,
        datum_zjisteni=datum_zjisteni,
        poznamka_zjisteni=poznamka_zjisteni,
        zalozeno=technicky_cas(),
        vznik_migraci=False,
    )
    session.add(verze)
    session.flush()
    return verze


def _prvotni_zaznam_odeslan(session: Session, accident_id: int) -> bool:
    raw = session.scalar(
        select(AccidentInvestigation.zajisteni_dukazu_json).where(
            AccidentInvestigation.accident_id == accident_id
        )
    )
    saved = _json_setreni(raw)
    generation = resolve_record_duty_generation(saved)
    key = (
        OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU
        if generation == RECORD_DUTY_GENERATION_COMBINED
        else OBLIGATION_OIP_OBU_ZASLANI
    )
    for row in collect_obligation_rows_from_saved_data(saved):
        if obligation_key_from_row(row) == key:
            return row_is_done(row)
    return False


def _json_setreni(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if isinstance(loaded, dict):
        return loaded
    return {}


accident_record_version_service = AccidentRecordVersionService()
