"""Automatické důvody aktualizace. Vlastní transakci neotevírá.

Klíč změny je ``{slot}:{uuid}:{otisk výchozí}:{otisk stavající}``. Uuid patří
jedné změně. Otisk je kanonický obsah slotu, ne její identita. Výchozí otisk
se uloží při vzniku důvodu a po dobu rozpracování se nemění.

Kotva identity zůstává u zdrojového úrazu. Budoucí přesun odnese řádek důvodu
a kotvu nekopíruje. Ruční důvod se nevybírá ani nepřepisuje. Odeslaná, splněná,
zrušená a přesunutá verze se nepřepisuje. Stažený důvod zůstává na své verzi
jako neaktivní. Nová verze vzniká jen při zrušení aktualizace bez platného důvodu.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from moduly.kniha_urazu.modely.accident import Accident
from moduly.kniha_urazu.modely.accident_record_version import (
    DRUH_AKTUALIZACE,
    KLIC_ZMENY_MAX_DELKA,
    PUVOD_RUCNI,
    STAV_NEODESLANA,
    STAV_ODESLANA,
    STAV_PRESUNUTA,
    STAV_SPLNENA,
    STAV_ZRUSENA,
    STAV_IDENTITY_DRZENA,
    STAV_IDENTITY_OTEVRENA,
    STAV_IDENTITY_STAZENA,
    AccidentRecordChangeIdentity,
    AccidentRecordVersion,
    AccidentRecordVersionReason,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    CHYBA_KLIC_KONZISTENCE,
    CHYBA_URAZ,
    VerzeZaznamuChyba,
    _duvod,
    _duvod_klice,
    _klic,
    _neodeslana_aktualizace,
    _nova_aktualizace,
    _prvotni_zaznam_odeslan,
    _puvod,
    _zajistit_referenci,
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    accident_event_date,
    je_novy_rezim_druhu_urazu,
)

DELKA_IDENTITY = 32
DELKA_OTISKU = 64
# slot + tři oddělovače + uuid + dva otisky
MAX_DELKA_SLOTU = KLIC_ZMENY_MAX_DELKA - (3 + DELKA_IDENTITY + 2 * DELKA_OTISKU)
_SLOT = re.compile(r"^[a-z0-9]+(?::[a-z0-9]+)*$")
_HEX = re.compile(r"^[0-9a-f]+$")

CHYBA_SLOT = "Slot automatické změny není platný."
CHYBA_SLOT_OPAKOVANI = "Stejný slot automatické změny je v jednom uložení uveden dvakrát."
CHYBA_RUCNI_PUVOD = "Automatická změna nemůže mít ruční původ."

# Schvaluje se spolu s rezervací čísla. Verze se nesmaže a povinnosti
# neodeslané aktualizace po návratu k výchozí hodnotě už nevyžadují plnění.
DUVOD_NAVRATU = "Údaje se před odesláním vrátily k poslednímu odeslanému stavu."

_ZMRAZENE = {STAV_ODESLANA, STAV_SPLNENA, STAV_PRESUNUTA}


@dataclass(frozen=True)
class AutomatickaZmena:
    """Jedna změna slotu předaná z uložení úrazu."""

    slot: str
    puvod: str
    vychozi: str
    hodnota: str
    duvod: str


@dataclass(frozen=True)
class _KlicZmeny:
    slot: str
    identita: str
    otisk_vychozi: str
    otisk_stavajici: str


def _cas():
    from moduly.kniha_urazu.sluzby import accident_record_version_service as verze

    return verze.technicky_cas()


def otisk_kanonicky(hodnota: object) -> str:
    """Otisk kanonického znění hodnoty. Stejné znění dává stejný otisk."""
    text = "" if hodnota is None else str(hodnota)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def slozit_klic_zmeny(
    slot: str,
    identita: str,
    otisk_vychozi: str,
    otisk_stavajici: str,
) -> str:
    return f"{slot}:{identita}:{otisk_vychozi}:{otisk_stavajici}"


def rozlozit_klic_zmeny(klic: str) -> _KlicZmeny | None:
    casti = str(klic or "").split(":")
    if len(casti) < 4:
        return None
    otisk_stavajici = casti[-1]
    otisk_vychozi = casti[-2]
    identita = casti[-3]
    slot = ":".join(casti[:-3])
    if not _je_otisk(otisk_vychozi) or not _je_otisk(otisk_stavajici):
        return None
    if len(identita) != DELKA_IDENTITY or not _HEX.fullmatch(identita):
        return None
    if not slot or not _SLOT.fullmatch(slot):
        return None
    return _KlicZmeny(slot, identita, otisk_vychozi, otisk_stavajici)


def zpracovat_automaticke_zmeny(session: Session, accident_id: int, zmeny) -> None:
    """Zapíše předané změny do session volajícího. Prázdný seznam nic nedělá."""
    polozky = tuple(zmeny or ())
    if not polozky:
        return
    if not _je_pripustny(session, int(accident_id)):
        return
    overene = _overit_polozky(polozky)
    _povysit_drzene(session, int(accident_id))
    _uzamknout_opustene(session, int(accident_id))
    session.flush()
    _provest(session, int(accident_id), overene)


def _je_otisk(value: str) -> bool:
    return len(value) == DELKA_OTISKU and _HEX.fullmatch(value) is not None


def _je_pripustny(session: Session, accident_id: int) -> bool:
    row = session.execute(
        select(Accident.id, Accident.accident_date).where(Accident.id == accident_id)
    ).one_or_none()
    if row is None:
        raise VerzeZaznamuChyba(CHYBA_URAZ)
    vznik = accident_event_date(SimpleNamespace(accident_date=row.accident_date))
    if not je_novy_rezim_druhu_urazu(vznik):
        return False
    return _prvotni_zaznam_odeslan(session, accident_id)


def _overit_polozky(polozky: tuple[AutomatickaZmena, ...]) -> tuple[AutomatickaZmena, ...]:
    videne: set[str] = set()
    overene: list[AutomatickaZmena] = []
    for polozka in polozky:
        slot = str(polozka.slot or "").strip()
        if slot in videne:
            raise VerzeZaznamuChyba(CHYBA_SLOT_OPAKOVANI)
        if not _SLOT.fullmatch(slot) or len(slot) > MAX_DELKA_SLOTU:
            raise VerzeZaznamuChyba(CHYBA_SLOT)
        puvod = _puvod(polozka.puvod)
        if puvod == PUVOD_RUCNI:
            raise VerzeZaznamuChyba(CHYBA_RUCNI_PUVOD)
        duvod = _duvod(polozka.duvod)
        videne.add(slot)
        overene.append(
            AutomatickaZmena(
                slot=slot,
                puvod=puvod,
                vychozi="" if polozka.vychozi is None else str(polozka.vychozi),
                hodnota="" if polozka.hodnota is None else str(polozka.hodnota),
                duvod=duvod,
            )
        )
    return tuple(overene)


def _povysit_drzene(session: Session, accident_id: int) -> None:
    """Zmrazený klíč povýší kotvu. Řádek důvodu ani verze se nemění."""
    for verze, duvod in _radky(session, accident_id):
        if verze.stav not in _ZMRAZENE or duvod.puvod == PUVOD_RUCNI:
            continue
        klic = rozlozit_klic_zmeny(duvod.klic_zmeny)
        if klic is None:
            continue
        kotva = _kotva_identity(session, accident_id, klic.identita)
        if kotva is None:
            _zalozit_kotvu(
                session,
                accident_id,
                klic,
                STAV_IDENTITY_DRZENA,
            )
            continue
        if kotva.stav == STAV_IDENTITY_STAZENA:
            continue
        kotva.slot = klic.slot
        kotva.otisk_vychozi = klic.otisk_vychozi
        kotva.otisk_stavajici = klic.otisk_stavajici
        kotva.klic_zmeny = duvod.klic_zmeny
        kotva.stav = STAV_IDENTITY_DRZENA


def _uzamknout_opustene(session: Session, accident_id: int) -> None:
    """Důvod, který už u úrazu není, zůstane v kotvě jako zpracovaný."""
    pritomne = {
        klic.identita
        for _verze, duvod in _radky(session, accident_id)
        if (klic := rozlozit_klic_zmeny(duvod.klic_zmeny)) is not None
    }
    kotvy = session.scalars(
        select(AccidentRecordChangeIdentity).where(
            AccidentRecordChangeIdentity.accident_id == accident_id,
            AccidentRecordChangeIdentity.stav == STAV_IDENTITY_OTEVRENA,
        )
    ).all()
    for kotva in kotvy:
        if kotva.identita not in pritomne:
            kotva.stav = STAV_IDENTITY_DRZENA


def _provest(
    session: Session,
    accident_id: int,
    polozky: tuple[AutomatickaZmena, ...],
) -> None:
    verze = _neodeslana_aktualizace(session, accident_id)
    zalozene = False
    doplnene = False
    ke_stazeni: list[tuple[AccidentRecordVersionReason, AccidentRecordChangeIdentity]] = []
    for polozka in polozky:
        cil = otisk_kanonicky(polozka.hodnota)
        otevrena = _otevrena_kotva(session, accident_id, polozka.slot, verze)
        if otevrena is not None:
            kotva, duvod_radku = otevrena
            vychozi = kotva.otisk_vychozi
            if cil == vychozi:
                ke_stazeni.append((duvod_radku, kotva))
                continue
            if cil == kotva.otisk_stavajici:
                continue
            if duvod_radku.puvod != polozka.puvod:
                raise VerzeZaznamuChyba(CHYBA_KLIC_KONZISTENCE)
            klic = slozit_klic_zmeny(polozka.slot, kotva.identita, vychozi, cil)
            _odmitnout_cizi_klic(session, accident_id, klic, duvod_radku)
            duvod_radku.klic_zmeny = klic
            duvod_radku.duvod = polozka.duvod
            kotva.otisk_stavajici = cil
            kotva.klic_zmeny = klic
            continue
        vychozi = _otisk_drzeny(session, accident_id, polozka.slot)
        if vychozi is None:
            vychozi = otisk_kanonicky(polozka.vychozi)
        if cil == vychozi:
            continue
        if verze is None:
            _zajistit_referenci(session, accident_id)
            verze = _nova_aktualizace(
                session,
                accident_id,
                datum_zjisteni=_cas().date(),
                poznamka_zjisteni="",
            )
            zalozene = True
        identita = uuid.uuid4().hex
        klic_text = slozit_klic_zmeny(polozka.slot, identita, vychozi, cil)
        _klic(klic_text)
        _odmitnout_cizi_klic(session, accident_id, klic_text, None)
        duvod_radku = AccidentRecordVersionReason(
            version_id=int(verze.id),
            puvod=polozka.puvod,
            duvod=polozka.duvod,
            klic_zmeny=klic_text,
            aktivni=1,
        )
        session.add(duvod_radku)
        session.flush()
        doplnene = True
        _zalozit_kotvu(
            session,
            accident_id,
            _KlicZmeny(polozka.slot, identita, vychozi, cil),
            STAV_IDENTITY_OTEVRENA,
        )
    if verze is not None and (zalozene or doplnene):
        accident_record_version_service._sladit_povinnosti(session, verze)
    if ke_stazeni and verze is not None:
        _stahnout(session, verze, ke_stazeni)


def _stahnout(
    session: Session,
    verze: AccidentRecordVersion,
    polozky: list[tuple[AccidentRecordVersionReason, AccidentRecordChangeIdentity]],
) -> None:
    """Neaktivní důvod zůstane na verzi. Nové pořadí vznikne jen při zrušení celé aktualizace."""
    if verze.stav != STAV_NEODESLANA or verze.druh != DRUH_AKTUALIZACE:
        return
    for duvod_radku, kotva in polozky:
        if duvod_radku.puvod == PUVOD_RUCNI or not int(duvod_radku.aktivni):
            continue
        duvod_radku.aktivni = 0
        kotva.stav = STAV_IDENTITY_STAZENA
    session.flush()
    if any(int(row.aktivni) for row in _duvody_verze(session, int(verze.id))):
        return
    _zrusit_neodeslanou(verze)
    session.flush()


def _zrusit_neodeslanou(verze: AccidentRecordVersion) -> None:
    cas = _cas()
    verze.stav = STAV_ZRUSENA
    verze.datum_zruseni = cas.date()
    verze.cas_zruseni = cas.strftime("%H:%M:%S")
    verze.duvod_zruseni = DUVOD_NAVRATU


def _otisk_drzeny(session: Session, accident_id: int, slot: str) -> str | None:
    kotva = session.scalar(
        select(AccidentRecordChangeIdentity)
        .where(
            AccidentRecordChangeIdentity.accident_id == accident_id,
            AccidentRecordChangeIdentity.slot == slot,
            AccidentRecordChangeIdentity.stav == STAV_IDENTITY_DRZENA,
        )
        .order_by(AccidentRecordChangeIdentity.poradi.desc())
    )
    if kotva is None:
        return None
    return kotva.otisk_stavajici


def _otevrena_kotva(
    session: Session,
    accident_id: int,
    slot: str,
    verze: AccidentRecordVersion | None,
) -> tuple[AccidentRecordChangeIdentity, AccidentRecordVersionReason] | None:
    if verze is None:
        return None
    kotva = session.scalar(
        select(AccidentRecordChangeIdentity)
        .where(
            AccidentRecordChangeIdentity.accident_id == accident_id,
            AccidentRecordChangeIdentity.slot == slot,
            AccidentRecordChangeIdentity.stav == STAV_IDENTITY_OTEVRENA,
        )
        .order_by(AccidentRecordChangeIdentity.poradi.desc())
    )
    if kotva is None:
        return None
    for row in _duvody_verze(session, int(verze.id)):
        if row.puvod == PUVOD_RUCNI or not int(row.aktivni):
            continue
        klic = rozlozit_klic_zmeny(row.klic_zmeny)
        if klic is not None and klic.identita == kotva.identita:
            return kotva, row
    return None


def _zalozit_kotvu(
    session: Session,
    accident_id: int,
    klic: _KlicZmeny,
    stav: str,
) -> AccidentRecordChangeIdentity:
    nejvyssi = session.scalar(
        select(func.max(AccidentRecordChangeIdentity.poradi)).where(
            AccidentRecordChangeIdentity.accident_id == accident_id,
            AccidentRecordChangeIdentity.slot == klic.slot,
        )
    )
    text = slozit_klic_zmeny(
        klic.slot,
        klic.identita,
        klic.otisk_vychozi,
        klic.otisk_stavajici,
    )
    kotva = AccidentRecordChangeIdentity(
        accident_id=accident_id,
        slot=klic.slot,
        identita=klic.identita,
        otisk_vychozi=klic.otisk_vychozi,
        otisk_stavajici=klic.otisk_stavajici,
        klic_zmeny=text,
        poradi=int(nejvyssi or 0) + 1,
        stav=stav,
    )
    session.add(kotva)
    session.flush()
    return kotva


def _odmitnout_cizi_klic(
    session: Session,
    accident_id: int,
    klic: str,
    vlastni: AccidentRecordVersionReason | None,
) -> None:
    ulozeny = _duvod_klice(session, accident_id, klic)
    if ulozeny is None:
        return
    _verze, duvod_radku = ulozeny
    if vlastni is not None and int(duvod_radku.id) == int(vlastni.id):
        return
    raise VerzeZaznamuChyba(CHYBA_KLIC_KONZISTENCE)


def _kotva_identity(
    session: Session,
    accident_id: int,
    identita: str,
) -> AccidentRecordChangeIdentity | None:
    return session.scalar(
        select(AccidentRecordChangeIdentity).where(
            AccidentRecordChangeIdentity.accident_id == accident_id,
            AccidentRecordChangeIdentity.identita == identita,
        )
    )


def _radky(
    session: Session,
    accident_id: int,
) -> list[tuple[AccidentRecordVersion, AccidentRecordVersionReason]]:
    rows = session.execute(
        select(AccidentRecordVersion, AccidentRecordVersionReason)
        .join(
            AccidentRecordVersionReason,
            AccidentRecordVersionReason.version_id == AccidentRecordVersion.id,
        )
        .where(AccidentRecordVersion.accident_id == accident_id)
        .order_by(AccidentRecordVersion.poradi, AccidentRecordVersionReason.id)
    ).all()
    return [(row[0], row[1]) for row in rows]


def _duvody_verze(session: Session, version_id: int) -> list[AccidentRecordVersionReason]:
    return list(
        session.scalars(
            select(AccidentRecordVersionReason)
            .where(AccidentRecordVersionReason.version_id == version_id)
            .order_by(AccidentRecordVersionReason.id)
        ).all()
    )
