"""Uložení a načtení anonymní evidence nemocí souvisejících s prací.

Zápis je jeden celek: ověření proběhne před změnou a období DPN se
vymění společně s údaji případu. Neúspěch nic neponechá rozepsané.
Služba nezakládá úkol, termín, povinnost ani dokument a nečte Knihu úrazů.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, select

from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nemoci import (
    STAV_ANO,
    STAV_NE,
    STAV_NEZJISTENO,
    STAVY_NASLEDKU,
    NemocSouvisejiciSPraci as UkazatelNemoc,
    ObdobiDpnNemoci,
    UkazateleNemoci,
    spocitat_nemoci,
)
from moduly.statistiky.modely.nemoc_souvisejici import (
    NemocDpnObdobi,
    NemocSouvisejiciSPraci,
)


CHYBA_ROZHODNY = "Rozhodný den musí být datum."
CHYBA_DATUM_UZNANI = "Datum uznání nemoci chybí nebo není platné."
CHYBA_UZNANI_V_BUDOUCNU = "Datum uznání nemoci nesmí být po rozhodném dni."
CHYBA_STAV_ZSU = "Neplatný stav ztížení společenského uplatnění."
CHYBA_STAV_UMRTI = "Neplatný stav úmrtí v důsledku nemoci."
CHYBA_ZSU_DATUM = "Datum prokázání lze uložit jen při stavu Ano."
CHYBA_UMRTI_DATUM = "Datum úmrtí lze uložit jen při stavu Ano."
CHYBA_ZSU_V_BUDOUCNU = "Datum prokázání nesmí být po rozhodném dni."
CHYBA_UMRTI_V_BUDOUCNU = "Datum úmrtí nesmí být po rozhodném dni."
CHYBA_STAV_DPN = "Neplatný stav pracovní neschopnosti."
CHYBA_DPN_PRI_NE = "Při potvrzené nepřítomnosti DPN nelze uložit období."
CHYBA_DPN_ZAHAJENI = "Období DPN musí mít datum zahájení."
CHYBA_DPN_UKONCENI = "Ukončení DPN nesmí předcházet jeho zahájení."
CHYBA_DPN_PREKRYV = "Období DPN se nesmí překrývat."
CHYBA_DPN_OTEVRENE = "Neukončené období DPN musí být poslední."
CHYBA_NENALEZENA = "Nemoc související s prací nebyla nalezena."


class NemocChyba(Exception):
    """Údaj nelze uložit. Databáze zůstává beze změny."""


@dataclass(frozen=True, slots=True)
class UlozenaNemoc:
    id: int
    nemoc: UkazatelNemoc


def ulozit_nemoc(
    *,
    datum_uznani: date,
    rozhodny_den: date,
    nemoc_id: int | None = None,
    obdobi_dpn: list[ObdobiDpnNemoci] | tuple[ObdobiDpnNemoci, ...] = (),
    dpn_stav: str = STAV_NEZJISTENO,
    zsu_stav: str = STAV_NEZJISTENO,
    zsu_datum: date | None = None,
    umrti_stav: str = STAV_NEZJISTENO,
    umrti_datum: date | None = None,
) -> int:
    """Zapíše celý případ a vrátí jeho interní identifikátor.

    Prázdný seznam období potvrzenou nepřítomnost DPN neznamená.
    Tu ukládá jen ``dpn_stav`` Ne.
    """
    nemoc = overit_nemoc(
        datum_uznani=datum_uznani,
        rozhodny_den=rozhodny_den,
        obdobi_dpn=obdobi_dpn,
        dpn_stav=dpn_stav,
        zsu_stav=zsu_stav,
        zsu_datum=zsu_datum,
        umrti_stav=umrti_stav,
        umrti_datum=umrti_datum,
    )
    if nemoc_id is not None and type(nemoc_id) is not int:
        raise NemocChyba(CHYBA_NENALEZENA)
    from core.database.session import transaction

    with transaction() as session:
        if nemoc_id is None:
            row = NemocSouvisejiciSPraci()
            session.add(row)
        else:
            row = session.get(NemocSouvisejiciSPraci, nemoc_id)
            if row is None:
                raise NemocChyba(CHYBA_NENALEZENA)
        row.datum_uznani = nemoc.datum_uznani
        row.dpn_stav = nemoc.dpn_stav
        row.zsu_stav = nemoc.zsu_stav
        row.zsu_datum = nemoc.zsu_datum
        row.umrti_stav = nemoc.umrti_stav
        row.umrti_datum = nemoc.umrti_datum
        session.flush()
        session.execute(
            delete(NemocDpnObdobi).where(NemocDpnObdobi.nemoc_id == row.id)
        )
        for poradi, obdobi in enumerate(_seradit(nemoc.obdobi_dpn), start=1):
            session.add(
                NemocDpnObdobi(
                    nemoc_id=row.id,
                    poradi=poradi,
                    zahajeni=obdobi.zahajeni,
                    ukonceni=obdobi.ukonceni,
                )
            )
        return int(row.id)


def smazat_nemoc(nemoc_id: int) -> None:
    """Odstraní případ i jeho období DPN. Jiné evidence se nedotkne."""
    if type(nemoc_id) is not int:
        raise NemocChyba(CHYBA_NENALEZENA)
    from core.database.session import transaction

    with transaction() as session:
        row = session.get(NemocSouvisejiciSPraci, nemoc_id)
        if row is None:
            raise NemocChyba(CHYBA_NENALEZENA)
        session.delete(row)


def nacti_nemoci() -> tuple[UlozenaNemoc, ...]:
    """Vrátí uložené případy v pořadí identifikátoru. Nic nedoplňuje."""
    from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

    snimek = aktualni_snimek()
    if snimek is not None:
        return snimek.nemoci
    return nacti_nemoci_z_databaze()


def nacti_nemoci_z_databaze() -> tuple[UlozenaNemoc, ...]:
    from core.database.session import get_session

    session = get_session()
    try:
        rows = session.scalars(
            select(NemocSouvisejiciSPraci).order_by(NemocSouvisejiciSPraci.id)
        ).all()
        vysledek: list[UlozenaNemoc] = []
        for row in rows:
            obdobi = session.scalars(
                select(NemocDpnObdobi)
                .where(NemocDpnObdobi.nemoc_id == row.id)
                .order_by(NemocDpnObdobi.poradi)
            ).all()
            vysledek.append(
                UlozenaNemoc(
                    id=int(row.id),
                    nemoc=UkazatelNemoc(
                        datum_uznani=row.datum_uznani,
                        obdobi_dpn=tuple(
                            ObdobiDpnNemoci(item.zahajeni, item.ukonceni)
                            for item in obdobi
                        ),
                        dpn_stav=row.dpn_stav,
                        zsu_stav=row.zsu_stav,
                        zsu_datum=row.zsu_datum,
                        umrti_stav=row.umrti_stav,
                        umrti_datum=row.umrti_datum,
                    ),
                )
            )
        return tuple(vysledek)
    finally:
        session.close()


def spocitat_evidenci(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> UkazateleNemoci:
    """Spočítá ukazatele z uložené evidence. Chybějící řádky nevytváří."""
    return spocitat_nemoci(
        [polozka.nemoc for polozka in nacti_nemoci()],
        obdobi,
        rozhodny_den=rozhodny_den,
    )


def overit_nemoc(
    *,
    datum_uznani: date,
    rozhodny_den: date,
    obdobi_dpn: list[ObdobiDpnNemoci] | tuple[ObdobiDpnNemoci, ...] = (),
    dpn_stav: str = STAV_NEZJISTENO,
    zsu_stav: str = STAV_NEZJISTENO,
    zsu_datum: date | None = None,
    umrti_stav: str = STAV_NEZJISTENO,
    umrti_datum: date | None = None,
) -> UkazatelNemoc:
    """Ověří celý případ. Do databáze nic nezapisuje."""
    if type(rozhodny_den) is not date:
        raise NemocChyba(CHYBA_ROZHODNY)
    if type(datum_uznani) is not date:
        raise NemocChyba(CHYBA_DATUM_UZNANI)
    if datum_uznani > rozhodny_den:
        raise NemocChyba(CHYBA_UZNANI_V_BUDOUCNU)
    zsu = _stav(zsu_stav, CHYBA_STAV_ZSU)
    umrti = _stav(umrti_stav, CHYBA_STAV_UMRTI)
    zsu_den = _datum_nasledku(
        zsu_datum,
        zsu,
        chyba_stavu=CHYBA_ZSU_DATUM,
        chyba_budoucnosti=CHYBA_ZSU_V_BUDOUCNU,
        rozhodny_den=rozhodny_den,
    )
    umrti_den = _datum_nasledku(
        umrti_datum,
        umrti,
        chyba_stavu=CHYBA_UMRTI_DATUM,
        chyba_budoucnosti=CHYBA_UMRTI_V_BUDOUCNU,
        rozhodny_den=rozhodny_den,
    )
    obdobi = _overit_obdobi(obdobi_dpn)
    dpn = _stav(dpn_stav, CHYBA_STAV_DPN)
    if dpn == STAV_NE and obdobi:
        raise NemocChyba(CHYBA_DPN_PRI_NE)
    return UkazatelNemoc(
        datum_uznani=datum_uznani,
        obdobi_dpn=tuple(obdobi),
        dpn_stav=dpn,
        zsu_stav=zsu,
        zsu_datum=zsu_den,
        umrti_stav=umrti,
        umrti_datum=umrti_den,
    )


def _stav(value: str | None, chyba: str) -> str:
    if value is None:
        return STAV_NEZJISTENO
    if type(value) is not str or value.strip() not in STAVY_NASLEDKU:
        raise NemocChyba(chyba)
    return value.strip()


def _datum_nasledku(
    value: date | None,
    stav: str,
    *,
    chyba_stavu: str,
    chyba_budoucnosti: str,
    rozhodny_den: date,
) -> date | None:
    if value is None:
        return None
    if type(value) is not date:
        raise NemocChyba(chyba_stavu)
    if stav != STAV_ANO:
        raise NemocChyba(chyba_stavu)
    if value > rozhodny_den:
        raise NemocChyba(chyba_budoucnosti)
    return value


def _overit_obdobi(
    obdobi_dpn: list[ObdobiDpnNemoci] | tuple[ObdobiDpnNemoci, ...],
) -> list[ObdobiDpnNemoci]:
    pripravena: list[ObdobiDpnNemoci] = []
    for polozka in obdobi_dpn:
        if type(polozka) is not ObdobiDpnNemoci:
            raise NemocChyba(CHYBA_DPN_ZAHAJENI)
        if type(polozka.zahajeni) is not date:
            raise NemocChyba(CHYBA_DPN_ZAHAJENI)
        if polozka.ukonceni is not None and type(polozka.ukonceni) is not date:
            raise NemocChyba(CHYBA_DPN_UKONCENI)
        if polozka.ukonceni is not None and polozka.ukonceni < polozka.zahajeni:
            raise NemocChyba(CHYBA_DPN_UKONCENI)
        pripravena.append(polozka)
    serazena = _seradit(pripravena)
    if any(obdobi.ukonceni is None for obdobi in serazena[:-1]):
        raise NemocChyba(CHYBA_DPN_OTEVRENE)
    for index in range(len(serazena) - 1):
        levy = serazena[index]
        pravy = serazena[index + 1]
        if levy.ukonceni is None or pravy.zahajeni <= levy.ukonceni:
            raise NemocChyba(CHYBA_DPN_PREKRYV)
    return serazena


def _seradit(
    obdobi: list[ObdobiDpnNemoci] | tuple[ObdobiDpnNemoci, ...],
) -> list[ObdobiDpnNemoci]:
    return sorted(
        obdobi,
        key=lambda polozka: (polozka.zahajeni, polozka.ukonceni or date.max),
    )
