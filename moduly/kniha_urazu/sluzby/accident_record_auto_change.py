"""Automatické důvody aktualizace. Vlastní transakci neotevírá.

Klíč změny je ``{slot}:{uuid}:{otisk výchozí}:{otisk stavající}``. Uuid patří
jedné změně. Otisk je kanonický obsah slotu, ne její identita. Výchozí otisk
se uloží při vzniku důvodu a po dobu rozpracování se nemění.

Kotva identity zůstává u zdrojového úrazu. Budoucí přesun odnese řádek důvodu
a kotvu nekopíruje. Ruční důvod se nevybírá ani nepřepisuje. Odeslaná, splněná,
zrušená a přesunutá verze se nepřepisuje. Stažený důvod zůstává na své verzi
jako neaktivní. Nová verze vzniká jen při zrušení aktualizace bez platného důvodu.

Prvotní DPN je slot ``dpn:prvotni``. Další období je slot ``dpn:obdobi:{id}``
podle trvalého čísla řádku. Druh úrazu je slot ``druh``. Hospitalizace je
jeden slot ``hospitalizace`` pro stav i seřazená období. Produkční uložení
tyto sloty předá až po úspěšné migraci a druh samo nepřepočítává.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from types import SimpleNamespace
from typing import NamedTuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_NEZJISTENO,
    STAVY_HOSPITALIZACE,
    Accident,
)
from moduly.kniha_urazu.modely.accident_record_version import (
    DRUH_AKTUALIZACE,
    KLIC_ZMENY_MAX_DELKA,
    PUVOD_RUCNI,
    STAV_NEODESLANA,
    STAV_ODESLANA,
    STAV_PRESUNUTA,
    STAV_SPLNENA,
    STAV_ZRUSENA,
    PUVOD_DPN,
    PUVOD_DRUH_URAZU,
    PUVOD_HOSPITALIZACE,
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

SLOT_PRVOTNI_DPN = "dpn:prvotni"
SLOT_DRUH = "druh"
SLOT_HOSPITALIZACE = "hospitalizace"
_BEZ_ZMENY_DRUHU = object()
_BEZ_ZMENY_HOSPITALIZACE = object()
_BEZ_ZMENY_STAVU = object()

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
        kanon = polozka.vychozi if otisk_kanonicky(polozka.vychozi) == vychozi else ""
        _zalozit_kotvu(
            session,
            accident_id,
            _KlicZmeny(polozka.slot, identita, vychozi, cil),
            STAV_IDENTITY_OTEVRENA,
            kanon_vychozi=kanon,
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
    kanon_vychozi: str = "",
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
        kanon_vychozi=kanon_vychozi,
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


def kanon_prvotni_dpn(dpn_od, dpn_do) -> str:
    """Stabilní znění obou dat prvotní DPN. Prázdné datum je prázdný text."""
    od = _datum_dpn(dpn_od)
    konec = _datum_dpn(dpn_do)
    return (
        f"od={od.isoformat() if od else ''};"
        f"do={konec.isoformat() if konec else ''}"
    )


def zmena_prvotni_dpn(pred_od, pred_do, po_od, po_do) -> AutomatickaZmena | None:
    """Jeden důvod slotu dpn:prvotni, nebo nic, když se data nezměnila."""
    pred_od = _datum_dpn(pred_od)
    pred_do = _datum_dpn(pred_do)
    po_od = _datum_dpn(po_od)
    po_do = _datum_dpn(po_do)
    if pred_od == po_od and pred_do == po_do:
        return None
    return AutomatickaZmena(
        slot=SLOT_PRVOTNI_DPN,
        puvod=PUVOD_DPN,
        vychozi=kanon_prvotni_dpn(pred_od, pred_do),
        hodnota=kanon_prvotni_dpn(po_od, po_do),
        duvod=duvod_zmeny_prvotni_dpn(pred_od, pred_do, po_od, po_do),
    )


def zapsat_prvotni_dpn(session: Session, accident, dpn_od, dpn_do) -> None:
    """Zapíše obě data prvotní DPN a případný jeden automatický důvod.

    Transakci neotevírá. Druh pracovního úrazu nemění. Stejná data důvod nezaloží.
    Rozpracovaný důvod popisuje rozdíl vůči uchované výchozí hodnotě.
    """
    zapsat_obdobi_dpn(session, accident, dpn_od, dpn_do, None)


def zapsat_obdobi_dpn(
    session: Session,
    accident,
    dpn_od,
    dpn_do,
    opakovane,
    *,
    druh_urazu=_BEZ_ZMENY_DRUHU,
    hospitalizace=_BEZ_ZMENY_HOSPITALIZACE,
    stav_hospitalizace=_BEZ_ZMENY_STAVU,
) -> None:
    """Zapíše DPN, volitelně druh a volitelně hospitalizaci v jednom volání.

    ``opakovane`` ``None`` znamená, že se další období nemění. Jinak je to
    úplný návrh: chybějící uložené období se odstraní. Pořadí návrhu důvod
    nezakládá. Bez ``druh_urazu`` se druh nemění. Předaná hodnota je volba
    uživatele, ne výsledek kontroly správnosti. Bez ``hospitalizace`` se
    stav ani období hospitalizace nemění. Transakci neotevírá.
    """
    pred_od = _datum_dpn(accident.dpn_od)
    pred_do = _datum_dpn(accident.dpn_do)
    po_od = _datum_dpn(dpn_od)
    po_do = _datum_dpn(dpn_do)
    accident.dpn_od = po_od
    accident.dpn_do = po_do
    polozky: list[AutomatickaZmena] = []
    if (pred_od, pred_do) != (po_od, po_do):
        vychozi_od, vychozi_do = _uchovana_vychozi_prvotni_dpn(
            session,
            int(accident.id),
            pred_od,
            pred_do,
        )
        polozky.append(_zmena_vuci_vychozi(vychozi_od, vychozi_do, po_od, po_do))
    if opakovane is not None:
        polozky.extend(_zapsat_dalsi_obdobi(session, accident, opakovane))
    if druh_urazu is not _BEZ_ZMENY_DRUHU:
        polozky.extend(_polozky_druhu(session, accident, druh_urazu))
    if hospitalizace is not _BEZ_ZMENY_HOSPITALIZACE:
        polozky.extend(
            _zapsat_hospitalizaci(session, accident, stav_hospitalizace, hospitalizace)
        )
    zpracovat_automaticke_zmeny(session, int(accident.id), polozky)


def zapsat_druh_urazu(session: Session, accident, druh_urazu) -> None:
    """Zapíše uživatelem zvolený druh a případný jeden automatický důvod.

    Transakci neotevírá. DPN ani výsledek kontroly správnosti druhu nemění.
    """
    zapsat_obdobi_dpn(
        session,
        accident,
        accident.dpn_od,
        accident.dpn_do,
        None,
        druh_urazu=druh_urazu,
    )


class StavPredUlozenim(NamedTuple):
    """Údaje úrazu těsně před zápisem, ze kterých se pozná automatická změna."""

    dpn_od: date | None
    dpn_do: date | None
    druh: str
    obdobi: dict[int, tuple[date | None, date | None]]
    hospitalizace: tuple


def sejmout_stav_pred_ulozenim(session: Session, accident) -> StavPredUlozenim:
    """Přečte stav, který produkční uložení vzápětí přepíše."""
    return StavPredUlozenim(
        dpn_od=_datum_dpn(accident.dpn_od),
        dpn_do=_datum_dpn(accident.dpn_do),
        druh=kanon_druhu(accident.druh_urazu),
        obdobi=_snimek_obdobi(session, int(accident.id)),
        hospitalizace=_snimek_hospitalizace(session, accident),
    )


def zmeny_po_ulozeni_urazu(
    session: Session,
    accident,
    pred: StavPredUlozenim,
) -> tuple[AutomatickaZmena, ...]:
    """Stejné důvody jako schválení zápisovači. Údaje úrazu znovu nezapisuje."""
    accident_id = int(accident.id)
    polozky: list[AutomatickaZmena] = []
    po_od = _datum_dpn(accident.dpn_od)
    po_do = _datum_dpn(accident.dpn_do)
    if (pred.dpn_od, pred.dpn_do) != (po_od, po_do):
        vychozi_od, vychozi_do = _uchovana_vychozi_prvotni_dpn(
            session,
            accident_id,
            pred.dpn_od,
            pred.dpn_do,
        )
        polozky.append(_zmena_vuci_vychozi(vychozi_od, vychozi_do, po_od, po_do))
    polozky.extend(
        _zmeny_mezi_obdobimi(
            session,
            accident_id,
            pred.obdobi,
            _snimek_obdobi(session, accident_id),
        )
    )
    po_druh = kanon_druhu(accident.druh_urazu)
    if pred.druh != po_druh:
        polozky.append(
            _zmena_druhu(_uchovany_druh(session, accident_id, pred.druh), po_druh)
        )
    po_hospitalizace = _snimek_hospitalizace(session, accident)
    if pred.hospitalizace != po_hospitalizace:
        polozky.append(
            _zmena_hospitalizace(
                _uchovana_hospitalizace(session, accident_id, pred.hospitalizace),
                po_hospitalizace,
            )
        )
    return tuple(polozky)


def zapsat_hospitalizaci(session: Session, accident, stav, obdobi) -> None:
    """Zapíše stav a úplný seznam období hospitalizace.

    Transakci neotevírá. DPN ani druh úrazu nemění. Pořadí období a plynutí
    času důvod nezakládají. Text vychází z uchovaného výchozího stavu.
    """
    zapsat_obdobi_dpn(
        session,
        accident,
        accident.dpn_od,
        accident.dpn_do,
        None,
        hospitalizace=obdobi,
        stav_hospitalizace=stav,
    )


def kanon_hospitalizace(stav, obdobi) -> str:
    """Stav a období seřazená podle dat. Neobsahuje pořadí ani délku k dnešku."""
    casti = [
        f"{od.isoformat() if od else ''}/{konec.isoformat() if konec else ''}"
        for od, konec in _serad_obdobi_hospitalizace(obdobi)
    ]
    return f"stav={_stav_hospitalizace(stav)}|obdobi={','.join(casti)}"


def rozlozit_kanon_hospitalizace(
    text: str,
) -> tuple[str, tuple[tuple[date | None, date | None], ...]] | None:
    """Vrátí stav a období z kanonického znění, nebo nic, když znění nesedí."""
    if not text.startswith("stav=") or "|obdobi=" not in text:
        return None
    leva, prava = text.split("|obdobi=", 1)
    stav = leva[5:]
    if stav not in STAVY_HOSPITALIZACE:
        return None
    obdobi: list[tuple[date | None, date | None]] = []
    if prava:
        for cast in prava.split(","):
            if "/" not in cast:
                return None
            od_text, do_text = cast.split("/", 1)
            try:
                od = date.fromisoformat(od_text) if od_text else None
                konec = date.fromisoformat(do_text) if do_text else None
            except ValueError:
                return None
            obdobi.append((od, konec))
    if kanon_hospitalizace(stav, obdobi) != text:
        return None
    return stav, tuple(obdobi)


def duvod_zmeny_hospitalizace(pred_stav, pred_obdobi, po_stav, po_obdobi) -> str:
    """Rozdíl výchozího a aktuálního stavu. Období popisují data, ne jejich id."""
    vety = []
    pred_stav = _stav_hospitalizace(pred_stav)
    po_stav = _stav_hospitalizace(po_stav)
    if pred_stav != po_stav:
        vety.append(f"Stav hospitalizace se změnil z {pred_stav} na {po_stav}.")
    vety.extend(_vety_obdobi_hospitalizace(pred_obdobi, po_obdobi))
    return " ".join(vety)


def kanon_druhu(druh) -> str:
    """Stabilní znění druhu. Nevyplněný druh je prázdný text."""
    return str(druh or "").strip()


def duvod_zmeny_druhu(pred, po) -> str:
    """Věta uvádí původní i nový druh, ne jen poslední dílčí krok."""
    return (
        f"Druh pracovního úrazu se změnil z {_popis_druhu(pred, pad='z')} "
        f"na {_popis_druhu(po, pad='na')}."
    )


def slot_obdobi_dpn(period_id: int) -> str:
    """Slot jednoho dalšího období. Číslo je trvalé id řádku, ne pořadí zobrazení."""
    return f"dpn:obdobi:{int(period_id)}"


def duvod_zmeny_obdobi_dpn(
    pred_od,
    pred_do,
    po_od,
    po_do,
    *,
    pred_existovalo: bool,
    po_existuje: bool,
) -> str:
    """Popis jednoho období. Období určují data, ne databázové id."""
    pred_od = _datum_dpn(pred_od)
    pred_do = _datum_dpn(pred_do)
    po_od = _datum_dpn(po_od)
    po_do = _datum_dpn(po_do)
    if not pred_existovalo and po_existuje:
        if po_od is not None and po_do is not None:
            return (
                "Vznikla další pracovní neschopnost "
                f"od {_text_data(po_od)} do {_text_data(po_do)}."
            )
        if po_od is not None:
            return f"Vznikla další pracovní neschopnost od {_text_data(po_od)}."
        return (
            "Bylo doplněno datum ukončení další pracovní neschopnosti "
            f"{_text_data(po_do)}."
        )
    if pred_existovalo and not po_existuje:
        return (
            "Další pracovní neschopnost"
            f"{_rozsah_dpn(pred_od, pred_do)} byla odstraněna."
        )
    if pred_od != po_od and pred_do != po_do:
        return _veta_obe_zmeny_obdobi(pred_od, pred_do, po_od, po_do)
    if pred_od != po_od:
        return _vete_s_velkym(_veta_zahajeni_obdobi(pred_od, po_od, pred_do))
    return _vete_s_velkym(_veta_ukonceni_obdobi(pred_od, pred_do, po_do))


def rozlozit_kanon_prvotni_dpn(text: str) -> tuple[date | None, date | None] | None:
    """Vrátí obě data z kanonického znění, nebo nic, když znění nesedí."""
    if not text.startswith("od=") or ";do=" not in text:
        return None
    leva, prava = text.split(";do=", 1)
    try:
        od = date.fromisoformat(leva[3:]) if leva[3:] else None
        konec = date.fromisoformat(prava) if prava else None
    except ValueError:
        return None
    if kanon_prvotni_dpn(od, konec) != text:
        return None
    return od, konec


def _uchovana_vychozi_prvotni_dpn(
    session: Session,
    accident_id: int,
    pred_od: date | None,
    pred_do: date | None,
) -> tuple[date | None, date | None]:
    """Výchozí data otevřeného důvodu. Bez nich platí hodnota před tímto uložením."""
    verze = _neodeslana_aktualizace(session, accident_id)
    otevrena = _otevrena_kotva(session, accident_id, SLOT_PRVOTNI_DPN, verze)
    if otevrena is None:
        return pred_od, pred_do
    kotva, _duvod_radku = otevrena
    kanon = kotva.kanon_vychozi or ""
    if otisk_kanonicky(kanon) != kotva.otisk_vychozi:
        return pred_od, pred_do
    rozlozene = rozlozit_kanon_prvotni_dpn(kanon)
    if rozlozene is None:
        return pred_od, pred_do
    return rozlozene


def _polozky_druhu(session: Session, accident, druh_urazu) -> tuple[AutomatickaZmena, ...]:
    pred = kanon_druhu(accident.druh_urazu)
    po = kanon_druhu(druh_urazu)
    accident.druh_urazu = po
    if pred == po:
        return ()
    vychozi = _uchovany_druh(session, int(accident.id), pred)
    return (_zmena_druhu(vychozi, po),)


def _uchovany_druh(session: Session, accident_id: int, pred: str) -> str:
    """Výchozí druh otevřeného důvodu. Bez něj platí hodnota před tímto uložením."""
    verze = _neodeslana_aktualizace(session, accident_id)
    otevrena = _otevrena_kotva(session, accident_id, SLOT_DRUH, verze)
    if otevrena is None:
        return pred
    kotva, _duvod_radku = otevrena
    kanon = kotva.kanon_vychozi or ""
    if otisk_kanonicky(kanon) != kotva.otisk_vychozi:
        return pred
    return kanon


def _zmena_druhu(vychozi: str, aktualni: str) -> AutomatickaZmena:
    if vychozi == aktualni:
        duvod = "Návrat k výchozímu druhu pracovního úrazu."
    else:
        duvod = duvod_zmeny_druhu(vychozi, aktualni)
    return AutomatickaZmena(
        slot=SLOT_DRUH,
        puvod=PUVOD_DRUH_URAZU,
        vychozi=vychozi,
        hodnota=aktualni,
        duvod=duvod,
    )


def _popis_druhu(value, *, pad: str) -> str:
    text = kanon_druhu(value)
    if text:
        return f"„{text}“"
    if pad == "z":
        return "neuvedeného druhu"
    return "neuvedený druh"


def _zapsat_hospitalizaci(
    session: Session,
    accident,
    stav,
    obdobi,
) -> tuple[AutomatickaZmena, ...]:
    pred = _snimek_hospitalizace(session, accident)
    if stav is not _BEZ_ZMENY_STAVU:
        accident.stav_hospitalizace = _stav_hospitalizace(stav)
    from moduly.kniha_urazu.sluzby.accident_episode_service import (
        ZmenyObdobi,
        _polozka_hospitalizace,
        aplikovat_zmeny_obdobi,
    )

    navrh = tuple(_polozka_hospitalizace(polozka) for polozka in obdobi)
    aplikovat_zmeny_obdobi(
        session,
        accident,
        ZmenyObdobi(opakovane_dpn=None, hospitalizace=navrh),
    )
    po = _snimek_hospitalizace(session, accident)
    if pred == po:
        return ()
    vychozi = _uchovana_hospitalizace(session, int(accident.id), pred)
    return (_zmena_hospitalizace(vychozi, po),)


def _snimek_hospitalizace(session: Session, accident) -> tuple:
    from moduly.kniha_urazu.modely.accident_hospitalization import AccidentHospitalization

    radky = session.scalars(
        select(AccidentHospitalization).where(
            AccidentHospitalization.accident_id == int(accident.id)
        )
    ).all()
    obdobi = tuple(
        (_datum_dpn(radek.zahajeni), _datum_dpn(radek.ukonceni)) for radek in radky
    )
    return _stav_hospitalizace(accident.stav_hospitalizace), _serad_obdobi_hospitalizace(obdobi)


def _uchovana_hospitalizace(session: Session, accident_id: int, pred: tuple) -> tuple:
    """Výchozí hospitalizace otevřeného důvodu. Jinak platí stav před uložením."""
    verze = _neodeslana_aktualizace(session, accident_id)
    otevrena = _otevrena_kotva(session, accident_id, SLOT_HOSPITALIZACE, verze)
    if otevrena is None:
        return pred
    kotva, _duvod_radku = otevrena
    kanon = kotva.kanon_vychozi or ""
    if otisk_kanonicky(kanon) != kotva.otisk_vychozi:
        return pred
    rozlozene = rozlozit_kanon_hospitalizace(kanon)
    if rozlozene is None:
        return pred
    return rozlozene


def _zmena_hospitalizace(vychozi: tuple, aktualni: tuple) -> AutomatickaZmena:
    if vychozi == aktualni:
        duvod = "Návrat k výchozím údajům hospitalizace."
    else:
        duvod = duvod_zmeny_hospitalizace(vychozi[0], vychozi[1], aktualni[0], aktualni[1])
    return AutomatickaZmena(
        slot=SLOT_HOSPITALIZACE,
        puvod=PUVOD_HOSPITALIZACE,
        vychozi=kanon_hospitalizace(vychozi[0], vychozi[1]),
        hodnota=kanon_hospitalizace(aktualni[0], aktualni[1]),
        duvod=duvod,
    )


def _stav_hospitalizace(stav) -> str:
    text = str(stav or "").strip()
    if not text:
        return STAV_HOSPITALIZACE_NEZJISTENO
    return text


def _serad_obdobi_hospitalizace(obdobi) -> tuple[tuple[date | None, date | None], ...]:
    radky = [
        (_datum_dpn(od), _datum_dpn(konec))
        for od, konec in obdobi
    ]
    return tuple(
        sorted(
            radky,
            key=lambda radek: (
                radek[0] or date.min,
                radek[1] or date.max,
            ),
        )
    )


def _vety_obdobi_hospitalizace(pred_obdobi, po_obdobi) -> list[str]:
    pred = list(_serad_obdobi_hospitalizace(pred_obdobi))
    po = list(_serad_obdobi_hospitalizace(po_obdobi))
    puvodni_pocet = len(pred)
    zbyva_po = []
    for aktualni in po:
        if aktualni in pred:
            pred.remove(aktualni)
        else:
            zbyva_po.append(aktualni)
    sparovane = []
    nepar = []
    for aktualni in zbyva_po:
        par = _par_obdobi_hospitalizace(pred, aktualni)
        if par is None:
            nepar.append(aktualni)
        else:
            pred.remove(par)
            sparovane.append((par, aktualni))
    if len(pred) == 1 and len(nepar) == 1:
        sparovane.append((pred[0], nepar[0]))
        pred = []
        nepar = []
    vety = [_veta_opravy_hospitalizace(puvodni, aktualni) for puvodni, aktualni in sparovane]
    vety.extend(_veta_odstraneni_hospitalizace(puvodni) for puvodni in pred)
    vety.extend(_vety_novych_hospitalizaci(nepar, puvodni_pocet))
    return vety


def _par_obdobi_hospitalizace(kandidati, aktualni):
    for polozka in kandidati:
        if polozka[0] == aktualni[0]:
            return polozka
    for polozka in kandidati:
        if polozka[1] is not None and polozka[1] == aktualni[1]:
            return polozka
    return None


def _veta_opravy_hospitalizace(pred, po) -> str:
    pred_od, pred_do = pred
    po_od, po_do = po
    if pred_od == po_od and pred_do is None and po_do is not None:
        return (
            f"Hospitalizace od {_text_data(pred_od)} byla ukončena {_text_data(po_do)}."
        )
    if pred_od != po_od and pred_do != po_do:
        if pred_do is None and po_do is not None:
            return (
                f"U hospitalizace od {_text_data(pred_od)} se datum zahájení změnilo "
                f"z {_text_data(pred_od)} na {_text_data(po_od)} a hospitalizace byla "
                f"ukončena {_text_data(po_do)}."
            )
        if pred_do is not None and po_do is None:
            return (
                f"U hospitalizace{_rozsah_dpn(pred_od, pred_do)} se datum zahájení "
                f"změnilo z {_text_data(pred_od)} na {_text_data(po_od)} "
                "a datum ukončení bylo odstraněno."
            )
        return (
            f"U hospitalizace{_rozsah_dpn(pred_od, pred_do)} se datum zahájení změnilo "
            f"z {_text_data(pred_od)} na {_text_data(po_od)} a datum ukončení "
            f"z {_text_data(pred_do)} na {_text_data(po_do)}."
        )
    if pred_od != po_od:
        return (
            f"Datum zahájení hospitalizace{_rozsah_dpn(pred_od, pred_do)} se změnilo "
            f"z {_text_data(pred_od)} na {_text_data(po_od)}."
        )
    if pred_do is not None and po_do is None:
        return (
            "Datum ukončení hospitalizace"
            f"{_rozsah_dpn(pred_od, pred_do)} bylo odstraněno."
        )
    return (
        f"Datum ukončení hospitalizace od {_text_data(pred_od)} se změnilo "
        f"z {_text_data(pred_do)} na {_text_data(po_do)}."
    )


def _veta_odstraneni_hospitalizace(obdobi) -> str:
    return f"Hospitalizace{_rozsah_dpn(obdobi[0], obdobi[1])} byla odstraněna."


def _vety_novych_hospitalizaci(nova, puvodni_pocet: int) -> list[str]:
    vety = []
    for index, (zahajeni, ukonceni) in enumerate(nova):
        if puvodni_pocet == 0 and index == 0:
            if ukonceni is None:
                vety.append(f"Hospitalizace byla zahájena {_text_data(zahajeni)}.")
            else:
                vety.append(
                    f"Hospitalizace byla zahájena {_text_data(zahajeni)} "
                    f"a ukončena {_text_data(ukonceni)}."
                )
        else:
            vety.append(
                f"Byla přidána další hospitalizace{_rozsah_dpn(zahajeni, ukonceni)}."
            )
    return vety


def _zmena_vuci_vychozi(
    vychozi_od: date | None,
    vychozi_do: date | None,
    po_od: date | None,
    po_do: date | None,
) -> AutomatickaZmena:
    if vychozi_od == po_od and vychozi_do == po_do:
        duvod = "Návrat k výchozím údajům prvotní DPN."
    else:
        duvod = duvod_zmeny_prvotni_dpn(vychozi_od, vychozi_do, po_od, po_do)
    return AutomatickaZmena(
        slot=SLOT_PRVOTNI_DPN,
        puvod=PUVOD_DPN,
        vychozi=kanon_prvotni_dpn(vychozi_od, vychozi_do),
        hodnota=kanon_prvotni_dpn(po_od, po_do),
        duvod=duvod,
    )


def duvod_zmeny_prvotni_dpn(pred_od, pred_do, po_od, po_do) -> str:
    """Srozumitelný popis změny. Oba údaje v jednom uložení jsou jedna věta."""
    pred_od = _datum_dpn(pred_od)
    pred_do = _datum_dpn(pred_do)
    po_od = _datum_dpn(po_od)
    po_do = _datum_dpn(po_do)
    if pred_od is None and pred_do is None:
        if po_od is not None and po_do is not None:
            return (
                "Dodatečně vznikla pracovní neschopnost "
                f"od {_text_data(po_od)} do {_text_data(po_do)}."
            )
        if po_od is not None:
            return f"Dodatečně vznikla pracovní neschopnost od {_text_data(po_od)}."
        return f"Bylo doplněno datum ukončení pracovní neschopnosti {_text_data(po_do)}."
    if po_od is None and po_do is None:
        return (
            "Údaje o pracovní neschopnosti"
            f"{_rozsah_dpn(pred_od, pred_do)} byly odstraněny."
        )
    casti = []
    if pred_od != po_od:
        casti.append(_veta_zahajeni_dpn(pred_od, po_od))
    if pred_do != po_do:
        casti.append(_veta_ukonceni_dpn(pred_do, po_do))
    text = " a ".join(casti)
    return text[:1].upper() + text[1:] + "."


def _datum_dpn(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raise VerzeZaznamuChyba("Datum prvotní DPN není platné.")


def _text_data(value: date) -> str:
    return f"{value.day}. {value.month}. {value.year}"


def _rozsah_dpn(dpn_od: date | None, dpn_do: date | None) -> str:
    if dpn_od is not None and dpn_do is not None:
        return f" od {_text_data(dpn_od)} do {_text_data(dpn_do)}"
    if dpn_od is not None:
        return f" od {_text_data(dpn_od)}"
    if dpn_do is not None:
        return f" s ukončením {_text_data(dpn_do)}"
    return ""


def _veta_zahajeni_dpn(pred: date | None, po: date | None) -> str:
    if pred is None:
        return f"bylo doplněno datum zahájení pracovní neschopnosti {_text_data(po)}"
    if po is None:
        return f"datum zahájení pracovní neschopnosti {_text_data(pred)} bylo odstraněno"
    return (
        "datum zahájení pracovní neschopnosti se změnilo "
        f"z {_text_data(pred)} na {_text_data(po)}"
    )


def _zapsat_dalsi_obdobi(session: Session, accident, opakovane) -> tuple[AutomatickaZmena, ...]:
    pred = _snimek_obdobi(session, int(accident.id))
    from moduly.kniha_urazu.sluzby.accident_episode_service import (
        ZmenyObdobi,
        _polozka_navrhu,
        aplikovat_zmeny_obdobi,
    )

    navrh = tuple(_polozka_navrhu(polozka) for polozka in opakovane)
    aplikovat_zmeny_obdobi(
        session,
        accident,
        ZmenyObdobi(opakovane_dpn=navrh, hospitalizace=None),
    )
    po = _snimek_obdobi(session, int(accident.id))
    return _zmeny_mezi_obdobimi(session, int(accident.id), pred, po)


def _snimek_obdobi(
    session: Session,
    accident_id: int,
) -> dict[int, tuple[date | None, date | None]]:
    from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod

    radky = session.scalars(
        select(AccidentDpnPeriod).where(AccidentDpnPeriod.accident_id == accident_id)
    ).all()
    return {
        int(radek.id): (_datum_dpn(radek.zahajeni), _datum_dpn(radek.ukonceni))
        for radek in radky
    }


def _zmeny_mezi_obdobimi(
    session: Session,
    accident_id: int,
    pred: dict[int, tuple[date | None, date | None]],
    po: dict[int, tuple[date | None, date | None]],
) -> tuple[AutomatickaZmena, ...]:
    zmeny = []
    for period_id in sorted(set(pred) | set(po)):
        pred_stav = pred.get(period_id)
        po_stav = po.get(period_id)
        if pred_stav == po_stav:
            continue
        vychozi = _uchovany_stav_obdobi(session, accident_id, period_id, pred_stav)
        zmeny.append(_zmena_obdobi(period_id, vychozi, po_stav))
    return tuple(zmeny)


def _uchovany_stav_obdobi(
    session: Session,
    accident_id: int,
    period_id: int,
    pred_stav: tuple[date | None, date | None] | None,
) -> tuple[date | None, date | None] | None:
    verze = _neodeslana_aktualizace(session, accident_id)
    otevrena = _otevrena_kotva(session, accident_id, slot_obdobi_dpn(period_id), verze)
    if otevrena is None:
        return pred_stav
    kotva, _duvod_radku = otevrena
    kanon = kotva.kanon_vychozi or ""
    if otisk_kanonicky(kanon) != kotva.otisk_vychozi:
        return pred_stav
    if kanon == "":
        return None
    rozlozene = rozlozit_kanon_prvotni_dpn(kanon)
    if rozlozene is None:
        return pred_stav
    return rozlozene


def _zmena_obdobi(
    period_id: int,
    vychozi: tuple[date | None, date | None] | None,
    aktualni: tuple[date | None, date | None] | None,
) -> AutomatickaZmena:
    if vychozi == aktualni:
        duvod = "Návrat k výchozím údajům další pracovní neschopnosti."
    else:
        pred_od, pred_do = (None, None) if vychozi is None else vychozi
        po_od, po_do = (None, None) if aktualni is None else aktualni
        duvod = duvod_zmeny_obdobi_dpn(
            pred_od,
            pred_do,
            po_od,
            po_do,
            pred_existovalo=vychozi is not None,
            po_existuje=aktualni is not None,
        )
    return AutomatickaZmena(
        slot=slot_obdobi_dpn(period_id),
        puvod=PUVOD_DPN,
        vychozi="" if vychozi is None else kanon_prvotni_dpn(vychozi[0], vychozi[1]),
        hodnota="" if aktualni is None else kanon_prvotni_dpn(aktualni[0], aktualni[1]),
        duvod=duvod,
    )


def _vete_s_velkym(text: str) -> str:
    return text[:1].upper() + text[1:] + "."


def _veta_obe_zmeny_obdobi(pred_od, pred_do, po_od, po_do) -> str:
    """Jedna věta pro současnou změnu zahájení i ukončení."""
    oznaceni = _oznaceni_obdobi(pred_od, pred_do)
    if pred_do is None and po_do is not None:
        ukonceni = f"pracovní neschopnost byla ukončena {_text_data(po_do)}"
    elif pred_do is not None and po_do is None:
        ukonceni = "datum ukončení bylo odstraněno"
    else:
        ukonceni = (
            "datum ukončení se změnilo "
            f"z {_text_data(pred_do)} na {_text_data(po_do)}"
        )
    return (
        f"U další pracovní neschopnosti {oznaceni} se datum zahájení změnilo "
        f"z {_text_data(pred_od)} na {_text_data(po_od)} a {ukonceni}."
    )


def _oznaceni_obdobi(zahajeni: date | None, ukonceni: date | None) -> str:
    if zahajeni is not None and ukonceni is not None:
        return f"od {_text_data(zahajeni)} do {_text_data(ukonceni)}"
    if zahajeni is not None:
        return f"od {_text_data(zahajeni)}"
    if ukonceni is not None:
        return f"ukončené {_text_data(ukonceni)}"
    return "bez uvedených dat"


def _veta_zahajeni_obdobi(
    pred: date | None,
    po: date | None,
    ukonceni: date | None,
) -> str:
    oznaceni = _oznaceni_obdobi(pred, ukonceni)
    if pred is None:
        return (
            "bylo doplněno datum zahájení další pracovní neschopnosti "
            f"{_text_data(po)}"
        )
    if po is None:
        return f"datum zahájení další pracovní neschopnosti {oznaceni} bylo odstraněno"
    return (
        f"datum zahájení další pracovní neschopnosti {oznaceni} se změnilo "
        f"z {_text_data(pred)} na {_text_data(po)}"
    )


def _veta_ukonceni_obdobi(
    zahajeni: date | None,
    pred: date | None,
    po: date | None,
) -> str:
    if pred is None:
        return (
            f"další pracovní neschopnost {_oznaceni_obdobi(zahajeni, None)} "
            f"byla ukončena {_text_data(po)}"
        )
    if po is None:
        return (
            "datum ukončení další pracovní neschopnosti "
            f"{_oznaceni_obdobi(zahajeni, pred)} bylo odstraněno"
        )
    return (
        "datum ukončení další pracovní neschopnosti "
        f"{_oznaceni_obdobi(zahajeni, None)} se změnilo "
        f"z {_text_data(pred)} na {_text_data(po)}"
    )


def _veta_ukonceni_dpn(pred: date | None, po: date | None) -> str:
    if pred is None:
        return f"pracovní neschopnost byla ukončena {_text_data(po)}"
    if po is None:
        return f"datum ukončení pracovní neschopnosti {_text_data(pred)} bylo odstraněno"
    return (
        "datum ukončení pracovní neschopnosti se změnilo "
        f"z {_text_data(pred)} na {_text_data(po)}"
    )
