"""Statistické následky úrazu.

Ukládá jen stav a případné datum. Druh úrazu, povinnosti ani délky
DPN a hospitalizace se tu nečtou a nemění.
"""

from __future__ import annotations

from datetime import date, datetime

from moduly.kniha_urazu.modely.accident import (
    STAV_NASLEDKU_ANO,
    STAV_NASLEDKU_NEZJISTENO,
    STAVY_NASLEDKU,
    Accident,
)

CHYBA_URAZ_NENALEZEN = "Pracovní úraz nebyl nalezen."
CHYBA_STAV_ZSU = "Neplatný stav ztížení společenského uplatnění."
CHYBA_STAV_UMRTI = "Neplatný stav úmrtí v důsledku pracovního úrazu."
CHYBA_ZSU_PRED_URAZEM = (
    "Datum prokázání nesmí předcházet datu vzniku pracovního úrazu."
)
CHYBA_ZSU_V_BUDOUCNU = "Datum prokázání nesmí být v budoucnosti."
CHYBA_UMRTI_PRED_URAZEM = (
    "Datum úmrtí nesmí předcházet datu vzniku pracovního úrazu."
)
CHYBA_UMRTI_V_BUDOUCNU = "Datum úmrtí nesmí být v budoucnosti."


class NasledkyChyba(Exception):
    """Údaj nelze uložit. Databáze zůstává beze změny."""


def _stav(value: str | None, chyba: str) -> str:
    text = str(value or "").strip() or STAV_NASLEDKU_NEZJISTENO
    if text not in STAVY_NASLEDKU:
        raise NasledkyChyba(chyba)
    return text


def _datum_nebo_nic(value: date | None, stav: str, chyba: str) -> date | None:
    if stav != STAV_NASLEDKU_ANO or value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise NasledkyChyba(chyba)
    return value


def overit_nasledky(
    *,
    accident_date: date | None,
    zsu_stav: str | None,
    zsu_datum: date | None,
    umrti_stav: str | None,
    umrti_datum: date | None,
    rozhodny_den: date,
) -> tuple[str, date | None, str, date | None]:
    """Ověří oba údaje. Nic nezapisuje a druh úrazu nepoužije."""
    if isinstance(rozhodny_den, datetime) or not isinstance(rozhodny_den, date):
        raise NasledkyChyba(CHYBA_ZSU_V_BUDOUCNU)
    zsu = _stav(zsu_stav, CHYBA_STAV_ZSU)
    umrti = _stav(umrti_stav, CHYBA_STAV_UMRTI)
    zsu_den = _datum_nebo_nic(zsu_datum, zsu, CHYBA_ZSU_PRED_URAZEM)
    umrti_den = _datum_nebo_nic(umrti_datum, umrti, CHYBA_UMRTI_PRED_URAZEM)
    _overit_datum(
        zsu_den,
        accident_date,
        rozhodny_den,
        pred=CHYBA_ZSU_PRED_URAZEM,
        budouci=CHYBA_ZSU_V_BUDOUCNU,
    )
    _overit_datum(
        umrti_den,
        accident_date,
        rozhodny_den,
        pred=CHYBA_UMRTI_PRED_URAZEM,
        budouci=CHYBA_UMRTI_V_BUDOUCNU,
    )
    return zsu, zsu_den, umrti, umrti_den


def _overit_datum(
    hodnota: date | None,
    accident_date: date | None,
    rozhodny_den: date,
    *,
    pred: str,
    budouci: str,
) -> None:
    if hodnota is None:
        return
    if accident_date is not None and hodnota < accident_date:
        raise NasledkyChyba(pred)
    if hodnota > rozhodny_den:
        raise NasledkyChyba(budouci)


def ulozit_nasledky(
    accident_id: int,
    *,
    accident_date: date | None,
    zsu_stav: str | None,
    zsu_datum: date | None,
    umrti_stav: str | None,
    umrti_datum: date | None,
    rozhodny_den: date | None = None,
    smrtelny_druh: bool | None = None,
) -> None:
    """Zapíše jen čtyři sloupce následků. Povinnosti ani druh úrazu nespouští.

    ``smrtelny_druh=True`` vynutí stav Ano. ``False`` ponechá ruční volbu
    i tehdy, když uložený druh je ještě smrtelný. ``None`` se řídí uloženým druhem.
    """
    from moduly.kniha_urazu.sluzby.accident_service import aktualni_den

    den = rozhodny_den or aktualni_den()
    if smrtelny_druh is None:
        smrtelny_druh = _ulozeny_druh_je_smrtelny(accident_id)
    if smrtelny_druh:
        umrti_stav = STAV_NASLEDKU_ANO
    zsu, zsu_den, umrti, umrti_den = overit_nasledky(
        accident_date=accident_date,
        zsu_stav=zsu_stav,
        zsu_datum=zsu_datum,
        umrti_stav=umrti_stav,
        umrti_datum=umrti_datum,
        rozhodny_den=den,
    )
    from core.database.session import transaction

    with transaction() as session:
        accident = session.get(Accident, int(accident_id))
        if accident is None:
            raise NasledkyChyba(CHYBA_URAZ_NENALEZEN)
        accident.zsu_stav = zsu
        accident.zsu_datum = zsu_den
        accident.umrti_dusledek_stav = umrti
        accident.umrti_dusledek_datum = umrti_den


def _ulozeny_druh_je_smrtelny(accident_id: int) -> bool:
    from moduly.kniha_urazu.sluzby.accident_umrti_vazba import je_smrtelny_druh
    from core.database.session import get_session

    session = get_session()
    try:
        accident = session.get(Accident, int(accident_id))
        return je_smrtelny_druh(getattr(accident, "druh_urazu", "") if accident else "")
    finally:
        session.close()
