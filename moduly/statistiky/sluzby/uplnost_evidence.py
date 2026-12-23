"""Úplnost historické evidence za období.

Úplnost jednotlivých záznamů a úplnost evidence za období jsou různé údaje.
Potvrzení vzniká jen výslovným rozhodnutím uživatele. Import ani kontrola
kvality záznamů ho nevytvářejí. Měsíc bez úrazu je nula jen při pokrytí
celého měsíce. Částečné potvrzení nulu nevytvoří.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import delete, select

from moduly.statistiky.jadro.modely import SledovaneObdobi, SouhrnnyStatistickyUdaj
from moduly.statistiky.jadro.souhrny import souhrn_muze_patrit_do_obdobi, souhrn_patri_do_obdobi
from moduly.statistiky.jadro.vypocet import uraz_patri_do_obdobi
from moduly.statistiky.modely.historicka_evidence import HistorickaUplnostEvidence
from moduly.statistiky.sluzby.historicka_evidence import HistorickaEvidenceChyba
from moduly.statistiky.sluzby.statisticke_zazemi import nacti_hranici_zive_evidence

CHYBA_OBDOBI = "Období potvrzení musí mít začátek i konec a začátek nesmí být po konci."
CHYBA_HRANICE = "Potvrzení úplnosti smí sahat jen do dne před hranicí živé evidence."
CHYBA_HRANICE_CHYBI = "Před potvrzením úplnosti je nutné stanovit hranici živé evidence."
CHYBA_POTVRZENI = "Potvrzení úplnosti evidence nebylo nalezeno."
CHYBA_POZNAMKA = "Poznámka musí být text, nebo chybět."
DUVOD_NEPOTVRZENE_OBDOBI = "Úplnost historické evidence za toto období není potvrzena."
DUVOD_CASTECNE_OBDOBI = "Měsíc je potvrzen jen zčásti, proto se nepovažuje za úplný."
TEXT_POTVRZENI_UPLNOSTI = (
    "Potvrzením prohlašujete, že historická evidence obsahuje všechny pracovní "
    "úrazy vzniklé ve zvoleném období. Období bez evidovaného pracovního úrazu "
    "bude při statistickém vyhodnocení považováno za období s nulovým počtem "
    "pracovních úrazů. Potvrzení nenahrazuje chybějící statistické vstupy ani "
    "neúplné údaje jednotlivých úrazů."
)


@dataclass(frozen=True, slots=True)
class UlozenePotvrzeniUplnosti:
    id: int
    obdobi_od: date
    obdobi_do: date
    potvrzeno_dne: datetime
    poznamka: str | None


def nacti_potvrzeni_uplnosti() -> tuple[UlozenePotvrzeniUplnosti, ...]:
    from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

    snimek = aktualni_snimek()
    if snimek is not None:
        return snimek.potvrzeni_uplnosti
    return nacti_potvrzeni_uplnosti_z_databaze()


def nacti_potvrzeni_uplnosti_z_databaze() -> tuple[UlozenePotvrzeniUplnosti, ...]:
    from core.database.session import get_session

    session = get_session()
    try:
        rows = session.scalars(
            select(HistorickaUplnostEvidence).order_by(
                HistorickaUplnostEvidence.obdobi_od,
                HistorickaUplnostEvidence.id,
            )
        ).all()
        return tuple(_nactene(row) for row in rows)
    finally:
        session.close()


def ulozit_potvrzeni_uplnosti(
    *,
    obdobi_od: date,
    obdobi_do: date,
    poznamka: str | None = None,
    potvrzeni_id: int | None = None,
) -> int:
    """Uloží výslovné potvrzení. Překryv s jiným potvrzením je dovolen."""
    _overit_obdobi(obdobi_od, obdobi_do)
    text = _volitelna_poznamka(poznamka)
    from core.database.session import transaction

    with transaction() as session:
        if potvrzeni_id is None:
            row = HistorickaUplnostEvidence(
                obdobi_od=obdobi_od,
                obdobi_do=obdobi_do,
                potvrzeno_dne=datetime.now(),
                poznamka=text,
            )
            session.add(row)
            session.flush()
            return int(row.id)
        row = session.get(HistorickaUplnostEvidence, potvrzeni_id)
        if row is None:
            raise HistorickaEvidenceChyba(CHYBA_POTVRZENI)
        row.obdobi_od = obdobi_od
        row.obdobi_do = obdobi_do
        row.potvrzeno_dne = datetime.now()
        row.poznamka = text
        return int(row.id)


def zrusit_potvrzeni_uplnosti(potvrzeni_id: int) -> None:
    from core.database.session import transaction

    with transaction() as session:
        row = session.get(HistorickaUplnostEvidence, potvrzeni_id)
        if row is None:
            raise HistorickaEvidenceChyba(CHYBA_POTVRZENI)
        session.delete(row)


def obdobi_je_pokryto_potvrzenim(zacatek: date, konec: date) -> bool:
    """True jen tehdy, když sjednocení potvrzení pokryje každý den období."""
    if zacatek > konec:
        return False
    pokryti = _sjednocena_pokryti(nacti_potvrzeni_uplnosti())
    return any(od <= zacatek and konec <= do for od, do in pokryti)


def mesic_je_cely_potvrzen(rok: int, mesic: int) -> bool:
    prvni = date(rok, mesic, 1)
    posledni = date(rok, mesic, monthrange(rok, mesic)[1])
    return obdobi_je_pokryto_potvrzenim(prvni, posledni)


def mesic_je_castecne_potvrzen(rok: int, mesic: int) -> bool:
    if mesic_je_cely_potvrzen(rok, mesic):
        return False
    prvni = date(rok, mesic, 1)
    posledni = date(rok, mesic, monthrange(rok, mesic)[1])
    for od, do in _sjednocena_pokryti(nacti_potvrzeni_uplnosti()):
        if od <= posledni and prvni <= do:
            return True
    return False


def historicky_mesic_bez_dolozene_uplnosti(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
) -> bool:
    """True, když prázdný historický měsíc nelze považovat za nulu."""
    from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_ZIVA

    if rezim == REZIM_ZIVA:
        return False
    hranice = nacti_hranici_zive_evidence()
    if hranice is None or obdobi.konec >= hranice:
        return False
    if _mesic_ma_uraz_nebo_souhrn(obdobi, rozhodny_den):
        return False
    if _mesic_ma_neurceny_udaj(obdobi, rozhodny_den):
        return True
    return not obdobi_je_pokryto_potvrzenim(obdobi.zacatek, obdobi.konec)


def historicky_mesic_dolozen(rok: int, mesic: int) -> bool:
    """R12: měsíc je doložený úrazem, souhrnem, nebo potvrzenou nulou."""
    from moduly.statistiky.sluzby.historicka_evidence import (
        nacti_historicke_urazy,
        nacti_souhrnne_udaje,
    )

    for souhrn in nacti_souhrnne_udaje():
        if souhrn.rok == rok and souhrn.mesic == mesic and souhrn.pocet_celkem is not None:
            return True
    for uraz in nacti_historicke_urazy():
        if (
            uraz.datum_vzniku is not None
            and uraz.datum_vzniku.year == rok
            and uraz.datum_vzniku.month == mesic
        ):
            return True
        if (
            uraz.rok_vzniku == rok
            and uraz.mesic_vzniku == mesic
            and uraz.datum_vzniku is None
        ):
            return True
    prvni = date(rok, mesic, 1)
    posledni = date(rok, mesic, monthrange(rok, mesic)[1])
    obdobi = SledovaneObdobi(prvni, posledni)
    if _mesic_ma_neurceny_udaj(obdobi, posledni):
        return False
    hranice = nacti_hranici_zive_evidence()
    if hranice is None or posledni >= hranice:
        return False
    return mesic_je_cely_potvrzen(rok, mesic)


def potvrzeni_dotcena_obdobim(
    zacatek: date | None,
    konec: date | None,
) -> tuple[UlozenePotvrzeniUplnosti, ...]:
    """Vrátí potvrzení, jejichž platnost může změna období ovlivnit.

    Když období nelze určit, vrátí všechna potvrzení.
    """
    vsechna = nacti_potvrzeni_uplnosti_z_databaze()
    if zacatek is None or konec is None:
        return vsechna
    return tuple(
        polozka
        for polozka in vsechna
        if polozka.obdobi_od <= konec and zacatek <= polozka.obdobi_do
    )


def potvrzeni_dotcena_obdobimi(
    useky: tuple[tuple[date | None, date | None], ...],
) -> tuple[UlozenePotvrzeniUplnosti, ...]:
    if not useky:
        return ()
    if any(zacatek is None or konec is None for zacatek, konec in useky):
        return nacti_potvrzeni_uplnosti_z_databaze()
    nalezena: dict[int, UlozenePotvrzeniUplnosti] = {}
    for zacatek, konec in useky:
        for polozka in potvrzeni_dotcena_obdobim(zacatek, konec):
            nalezena[polozka.id] = polozka
    return tuple(nalezena[klic] for klic in sorted(nalezena))


def potvrzeni_dotcena_davkou(davka_id: int) -> tuple[UlozenePotvrzeniUplnosti, ...]:
    from moduly.statistiky.sluzby.historicka_evidence import (
        nacti_historicke_urazy_z_databaze,
        nacti_souhrnne_udaje_z_databaze,
    )

    urazy = nacti_historicke_urazy_z_databaze(davka_id)
    souhrny = nacti_souhrnne_udaje_z_databaze(davka_id)
    if not urazy and not souhrny:
        return ()
    return potvrzeni_dotcena_obdobim(*_obdobi_zaznamu(urazy, souhrny))


def potvrzeni_dotcena_importem(
    urazy: list[dict] | tuple[dict, ...],
    souhrny: list[dict] | tuple[dict, ...],
) -> tuple[UlozenePotvrzeniUplnosti, ...]:
    if not urazy and not souhrny:
        return ()
    return potvrzeni_dotcena_obdobim(*_obdobi_importu(urazy, souhrny))


def potvrzeni_dotcena_zmenou_urazu(
    *,
    puvodni_rok: int | None = None,
    puvodni_mesic: int | None = None,
    puvodni_datum: date | None = None,
    novy_rok: int | None = None,
    novy_mesic: int | None = None,
    nove_datum: date | None = None,
) -> tuple[UlozenePotvrzeniUplnosti, ...]:
    useky: list[tuple[date | None, date | None]] = []
    if puvodni_rok is not None or puvodni_datum is not None:
        useky.append(_usek_urazu(puvodni_rok, puvodni_mesic, puvodni_datum) or (None, None))
    useky.append(_usek_urazu(novy_rok, novy_mesic, nove_datum) or (None, None))
    return potvrzeni_dotcena_obdobimi(tuple(useky))


def potvrzeni_dotcena_zmenou_souhrnu(
    *,
    puvodni_rok: int | None = None,
    puvodni_mesic: int | None = None,
    novy_rok: int | None = None,
    novy_mesic: int | None = None,
) -> tuple[UlozenePotvrzeniUplnosti, ...]:
    useky: list[tuple[date | None, date | None]] = []
    if puvodni_rok is not None:
        useky.append(_usek_roku_mesice(puvodni_rok, puvodni_mesic))
    if novy_rok is None:
        useky.append((None, None))
    else:
        useky.append(_usek_roku_mesice(novy_rok, novy_mesic))
    return potvrzeni_dotcena_obdobimi(tuple(useky))


def potvrzeni_dotcena_hranici(
    nova_hranice: date | None,
) -> tuple[UlozenePotvrzeniUplnosti, ...]:
    vsechna = nacti_potvrzeni_uplnosti_z_databaze()
    if nova_hranice is None:
        return vsechna
    return tuple(polozka for polozka in vsechna if polozka.obdobi_do >= nova_hranice)


def zrusit_potvrzeni_v_session(
    session,
    potvrzeni: tuple[UlozenePotvrzeniUplnosti, ...],
) -> None:
    ids = [polozka.id for polozka in potvrzeni]
    if not ids:
        return
    session.execute(
        delete(HistorickaUplnostEvidence).where(HistorickaUplnostEvidence.id.in_(ids))
    )


def text_dotcenych_potvrzeni(potvrzeni: tuple[UlozenePotvrzeniUplnosti, ...]) -> str:
    if not potvrzeni:
        return ""
    radky = [
        "Tato operace může ovlivnit platnost potvrzené úplnosti evidence.",
        "Budou zrušena tato potvrzení:",
    ]
    for polozka in potvrzeni:
        radky.append(f"• {_datum(polozka.obdobi_od)}–{_datum(polozka.obdobi_do)}")
    radky.append("Operaci lze odmítnout bez jakékoliv změny dat.")
    return "\n".join(radky)


def pocet_historickych_urazu_v_obdobi(zacatek: date, konec: date) -> int:
    from moduly.statistiky.sluzby.historicka_evidence import nacti_historicke_urazy

    pocet = 0
    for uraz in nacti_historicke_urazy():
        if uraz.datum_vzniku is not None and zacatek <= uraz.datum_vzniku <= konec:
            pocet += 1
            continue
        if uraz.datum_vzniku is None and uraz.rok_vzniku is not None:
            usek = _usek_urazu(uraz.rok_vzniku, uraz.mesic_vzniku, None)
            if usek is None:
                continue
            if usek[0] <= konec and zacatek <= usek[1]:
                pocet += 1
    return pocet


def _mesic_ma_uraz_nebo_souhrn(obdobi: SledovaneObdobi, rozhodny_den: date) -> bool:
    from moduly.statistiky.sluzby.historicka_evidence import (
        nacti_historicke_urazy,
        nacti_souhrnne_udaje,
    )
    from moduly.statistiky.sluzby.spolecne_vyhodnoceni import _historicky_uraz

    for ulozeny in nacti_historicke_urazy():
        uraz = _historicky_uraz(ulozeny, rozhodny_den)
        if uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den):
            return True
    for souhrn in nacti_souhrnne_udaje():
        if souhrn_patri_do_obdobi(_souhrn_jadra(souhrn), obdobi, rozhodny_den):
            return True
    return False


def _mesic_ma_neurceny_udaj(obdobi: SledovaneObdobi, rozhodny_den: date) -> bool:
    from moduly.statistiky.sluzby.historicka_evidence import (
        nacti_historicke_urazy,
        nacti_souhrnne_udaje,
    )

    for ulozeny in nacti_historicke_urazy():
        if ulozeny.datum_vzniku is not None:
            continue
        if ulozeny.rok_vzniku != obdobi.zacatek.year:
            continue
        if ulozeny.mesic_vzniku in {None, obdobi.zacatek.month}:
            return True
    for souhrn in nacti_souhrnne_udaje():
        jadro = _souhrn_jadra(souhrn)
        if souhrn_muze_patrit_do_obdobi(jadro, obdobi, rozhodny_den) and not souhrn_patri_do_obdobi(
            jadro, obdobi, rozhodny_den
        ):
            return True
        if souhrn_patri_do_obdobi(jadro, obdobi, rozhodny_den) and souhrn.pocet_celkem is None:
            return True
    return False


def _souhrn_jadra(souhrn) -> SouhrnnyStatistickyUdaj:
    return SouhrnnyStatistickyUdaj(
        rok=souhrn.rok,
        mesic=souhrn.mesic,
        pocet_celkem=souhrn.pocet_celkem,
    )


def _sjednocena_pokryti(
    potvrzeni: tuple[UlozenePotvrzeniUplnosti, ...],
) -> tuple[tuple[date, date], ...]:
    if not potvrzeni:
        return ()
    serazena = sorted((polozka.obdobi_od, polozka.obdobi_do) for polozka in potvrzeni)
    spojena: list[list[date]] = [[serazena[0][0], serazena[0][1]]]
    for zacatek, konec in serazena[1:]:
        posledni = spojena[-1]
        if zacatek <= posledni[1] + timedelta(days=1):
            if konec > posledni[1]:
                posledni[1] = konec
            continue
        spojena.append([zacatek, konec])
    return tuple((od, do) for od, do in spojena)


def _obdobi_zaznamu(urazy, souhrny) -> tuple[date | None, date | None]:
    zacatek: date | None = None
    konec: date | None = None
    neurcene = False
    for uraz in urazy:
        usek = _usek_urazu(uraz.rok_vzniku, uraz.mesic_vzniku, uraz.datum_vzniku)
        if usek is None:
            neurcene = True
            continue
        zacatek = usek[0] if zacatek is None else min(zacatek, usek[0])
        konec = usek[1] if konec is None else max(konec, usek[1])
    for souhrn in souhrny:
        usek = _usek_roku_mesice(souhrn.rok, souhrn.mesic)
        zacatek = usek[0] if zacatek is None else min(zacatek, usek[0])
        konec = usek[1] if konec is None else max(konec, usek[1])
    if neurcene:
        return None, None
    return zacatek, konec


def _obdobi_importu(urazy, souhrny) -> tuple[date | None, date | None]:
    zacatek: date | None = None
    konec: date | None = None
    neurcene = False
    for uraz in urazy:
        usek = _usek_urazu(
            uraz.get("rok_vzniku"),
            uraz.get("mesic_vzniku"),
            uraz.get("datum_vzniku"),
        )
        if usek is None:
            neurcene = True
            continue
        zacatek = usek[0] if zacatek is None else min(zacatek, usek[0])
        konec = usek[1] if konec is None else max(konec, usek[1])
    for souhrn in souhrny:
        rok = souhrn.get("rok")
        if type(rok) is not int:
            neurcene = True
            continue
        usek = _usek_roku_mesice(rok, souhrn.get("mesic"))
        zacatek = usek[0] if zacatek is None else min(zacatek, usek[0])
        konec = usek[1] if konec is None else max(konec, usek[1])
    if neurcene:
        return None, None
    return zacatek, konec


def _usek_urazu(rok, mesic, datum) -> tuple[date, date] | None:
    if isinstance(datum, str) and datum:
        try:
            datum = date.fromisoformat(datum)
        except ValueError:
            datum = None
    if type(datum) is date:
        return datum, datum
    if type(rok) is not int:
        return None
    if mesic is None:
        return date(rok, 1, 1), date(rok, 12, 31)
    if type(mesic) is not int:
        return None
    return _usek_roku_mesice(rok, mesic)


def _usek_roku_mesice(rok: int, mesic: int | None) -> tuple[date, date]:
    if mesic is None:
        return date(rok, 1, 1), date(rok, 12, 31)
    return date(rok, mesic, 1), date(rok, mesic, monthrange(rok, mesic)[1])


def _overit_obdobi(obdobi_od: date, obdobi_do: date) -> None:
    if type(obdobi_od) is not date or type(obdobi_do) is not date or obdobi_od > obdobi_do:
        raise HistorickaEvidenceChyba(CHYBA_OBDOBI)
    hranice = nacti_hranici_zive_evidence()
    if hranice is None:
        raise HistorickaEvidenceChyba(CHYBA_HRANICE_CHYBI)
    if obdobi_do >= hranice:
        raise HistorickaEvidenceChyba(CHYBA_HRANICE)


def _volitelna_poznamka(value: str | None) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise HistorickaEvidenceChyba(CHYBA_POZNAMKA)
    text = value.strip()
    return text or None


def _nactene(row: HistorickaUplnostEvidence) -> UlozenePotvrzeniUplnosti:
    return UlozenePotvrzeniUplnosti(
        int(row.id),
        row.obdobi_od,
        row.obdobi_do,
        row.potvrzeno_dne,
        row.poznamka,
    )


def _datum(den: date) -> str:
    return f"{den.day}.{den.month}.{den.year}"
