"""Uložení vstupů a nastavení modulu Statistiky a přehledy.

Služba skládá a čte objekty výpočetního jádra. Neukládá vypočtené ukazatele,
nezakládá pracovní úrazy a nečte Knihu úrazů. Měsíční vstupy platí pro celou
organizaci. None je chybějící údaj, nula je známá nula.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from moduly.statistiky.jadro.modely import MesicniStatistickyVstup
from moduly.statistiky.jadro.profil import (
    NEOMEZENA_DELKA_DPN,
    STANDARDNI_STATISTIKA,
    NeomezenaDelkaDpn,
    StatistickyProfil,
)
from moduly.statistiky.modely.statisticke_zazemi import (
    UlozenaHraniceEvidence,
    UlozenaKategorieDelkyZamestnani,
    UlozenaVekovaKategorie,
    UlozenyMesicniVstup,
    UlozenyRocniCil,
    UlozenyStatistickyProfil,
)


CHYBA_NIC_K_ULOZENI = "Není uveden žádný údaj k uložení."
CHYBA_STANDARDNI = "Vestavěný profil Standardní statistika nelze měnit."
CHYBA_PROFIL_NEMENNY = "Uložit lze jen měnitelný metodický profil."
CHYBA_PROFIL_TYP = "Statistický profil musí být StatistickyProfil."
CHYBA_PROFIL_NENALEZEN = "Statistický profil nebyl nalezen."
CHYBA_PROFIL_NECITELNY = "Uložený metodický profil nelze převést na výpočetní jádro."
CHYBA_KATEGORIE_SEZNAM = "Kategorie musí být seznam."
CHYBA_KATEGORIE_TVAR = "Položka kategorie má neznámý tvar."
CHYBA_NAZEV = "Název kategorie musí být neprázdný text."
CHYBA_NAZEV_DUPLICITA = "Názvy kategorií se nesmí opakovat."
CHYBA_HODNOTA_HRANICE = "Hranice kategorie musí být celé číslo."
CHYBA_NEZAPORNA = "Hranice kategorie nesmí být záporná."
CHYBA_MEZ = "Dolní hranice kategorie nesmí být vyšší než horní."
CHYBA_MESICE = "Horní hranice v měsících musí být vyšší než dolní."
CHYBA_PREKRYV = "Kategorie se nesmí překrývat."
CHYBA_CIL_TYP = "Cíl úrazovosti se předává jako Decimal, celé číslo nebo text."
CHYBA_CIL = "Cíl úrazovosti musí být nezáporné číslo."
CHYBA_POCET_TYP = "Cíl počtu úrazů se předává jako celé číslo nebo text."
CHYBA_POCET = "Cíl počtu úrazů musí být nezáporné celé číslo."
CHYBA_HRANICE_DATUM = "Hranice živé evidence musí být datum, nebo None."
CHYBA_ULOZENI = "Údaj nelze uložit."


class _Nezadano:
    def __repr__(self) -> str:
        return "NEZADANO"


_NEZADANO = _Nezadano()


class ZazemiChyba(Exception):
    """Údaj nelze uložit. Databáze zůstává beze změny."""


@dataclass(frozen=True, slots=True)
class KategorieRozsahu:
    """Pásmo s dolní hranicí a volitelnou horní hranicí.

    Věk je v celých letech a obě hranice jsou včetně.
    Délka zaměstnání je v celých měsících: dolní hranice je včetně
    a horní hranice už do pásma nepatří. None znamená pásmo bez horní hranice.
    """

    nazev: str
    dolni: int
    horni: int | None = None


DOPORUCENE_VEKOVE_KATEGORIE = (
    KategorieRozsahu("méně než 20 let", 0, 19),
    KategorieRozsahu("20–24 let", 20, 24),
    KategorieRozsahu("25–29 let", 25, 29),
    KategorieRozsahu("30–34 let", 30, 34),
    KategorieRozsahu("35–39 let", 35, 39),
    KategorieRozsahu("40–44 let", 40, 44),
    KategorieRozsahu("45–49 let", 45, 49),
    KategorieRozsahu("50–54 let", 50, 54),
    KategorieRozsahu("55–59 let", 55, 59),
    KategorieRozsahu("60–64 let", 60, 64),
    KategorieRozsahu("65 let a více", 65, None),
)
DOPORUCENE_KATEGORIE_DELKY_ZAMESTNANI = (
    KategorieRozsahu("méně než 3 měsíce", 0, 3),
    KategorieRozsahu("3 až 6 měsíců", 3, 6),
    KategorieRozsahu("6 až 12 měsíců", 6, 12),
    KategorieRozsahu("1 až 3 roky", 12, 36),
    KategorieRozsahu("3 až 5 let", 36, 60),
    KategorieRozsahu("5 až 10 let", 60, 120),
    KategorieRozsahu("10 let a více", 120, None),
)


@dataclass(frozen=True, slots=True)
class RocniCilUrazovosti:
    """Volitelné cíle jednoho roku. None znamená, že cíl ukazatele není stanoven."""

    rok: int
    cetnost_vsech: Decimal | None = None
    cetnost_s_dpn: Decimal | None = None
    cetnost_dpn_delsi_nez_3: Decimal | None = None
    ltifr: Decimal | None = None
    ltisr: Decimal | None = None
    pocet_celkem: int | None = None
    pocet_bez_dpn: int | None = None
    pocet_s_dpn: int | None = None
    pocet_dpn_delsi_nez_3: int | None = None
    pocet_zavaznych: int | None = None
    pocet_smrtelnych: int | None = None
    prumerna_delka_ukoncene_dpn: Decimal | None = None


_CILOVE_POCTY = frozenset(
    {
        "pocet_celkem",
        "pocet_bez_dpn",
        "pocet_s_dpn",
        "pocet_dpn_delsi_nez_3",
        "pocet_zavaznych",
        "pocet_smrtelnych",
    }
)


def ulozit_mesicni_vstup(
    rok: int,
    mesic: int,
    *,
    prumerny_pocet_zamestnancu: object = _NEZADANO,
    odpracovane_hodiny: object = _NEZADANO,
) -> None:
    """Zapíše měsíční vstup za celou organizaci.

    Vynechaný argument ponechá uloženou hodnotu. None je chybějící údaj a
    nepřepíše známou nulu. Když po zápisu nezbude ani jeden údaj, záznam
    měsíce se odstraní.
    """
    _klic_mesice(rok, mesic)
    if prumerny_pocet_zamestnancu is _NEZADANO and odpracovane_hodiny is _NEZADANO:
        raise ZazemiChyba(CHYBA_NIC_K_ULOZENI)
    from core.database.session import transaction
    from moduly.statistiky.sluzby.historicka_evidence import (
        HistorickaEvidenceChyba,
        overit_zivy_mesicni_vstup,
    )

    try:
        overit_zivy_mesicni_vstup(rok, mesic)
    except HistorickaEvidenceChyba as exc:
        raise ZazemiChyba(str(exc)) from exc

    try:
        with transaction() as session:
            row = session.scalar(
                select(UlozenyMesicniVstup).where(
                    UlozenyMesicniVstup.rok == rok,
                    UlozenyMesicniVstup.mesic == mesic,
                )
            )
            zamestnanci = (
                row.prumerny_pocet_zamestnancu
                if prumerny_pocet_zamestnancu is _NEZADANO and row is not None
                else None
                if prumerny_pocet_zamestnancu is _NEZADANO
                else prumerny_pocet_zamestnancu
            )
            hodiny = (
                row.odpracovane_hodiny
                if odpracovane_hodiny is _NEZADANO and row is not None
                else None
                if odpracovane_hodiny is _NEZADANO
                else odpracovane_hodiny
            )
            if zamestnanci is None and hodiny is None:
                if row is not None:
                    session.delete(row)
                return
            vstup = _overit_vstup(rok, mesic, zamestnanci, hodiny)
            if row is None:
                row = UlozenyMesicniVstup(rok=vstup.rok, mesic=vstup.mesic)
                session.add(row)
            row.prumerny_pocet_zamestnancu = _text_poctu(vstup.prumerny_pocet_zamestnancu)
            row.odpracovane_hodiny = vstup.odpracovane_hodiny
    except IntegrityError as exc:
        raise ZazemiChyba(_zprava_integrity(exc)) from exc


def nacti_mesicni_vstupy(rok: int | None = None) -> tuple[MesicniStatistickyVstup, ...]:
    """Vrátí uložené měsíce jako objekty jádra. Chybějící měsíc nevrací nulu."""
    if rok is not None:
        _klic_mesice(rok, 1)
    from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

    snimek = aktualni_snimek()
    if snimek is not None:
        if rok is None:
            return snimek.mesicni_vstupy
        return tuple(vstup for vstup in snimek.mesicni_vstupy if vstup.rok == rok)
    return nacti_mesicni_vstupy_z_databaze(rok)


def nacti_mesicni_vstupy_z_databaze(
    rok: int | None = None,
) -> tuple[MesicniStatistickyVstup, ...]:
    from core.database.session import get_session

    session = get_session()
    try:
        dotaz = select(UlozenyMesicniVstup).order_by(
            UlozenyMesicniVstup.rok,
            UlozenyMesicniVstup.mesic,
        )
        if rok is not None:
            dotaz = dotaz.where(UlozenyMesicniVstup.rok == rok)
        rows = session.scalars(dotaz).all()
        return tuple(
            MesicniStatistickyVstup(
                row.rok,
                row.mesic,
                row.prumerny_pocet_zamestnancu,
                row.odpracovane_hodiny,
            )
            for row in rows
        )
    finally:
        session.close()


def ulozit_profil(profil: StatistickyProfil) -> str:
    """Uloží měnitelný profil se všemi parametry jádra a vrátí jeho identifikátor."""
    if type(profil) is not StatistickyProfil:
        raise ZazemiChyba(CHYBA_PROFIL_TYP)
    if profil.identifikator == STANDARDNI_STATISTIKA.identifikator:
        raise ZazemiChyba(CHYBA_STANDARDNI)
    if profil.nemenny:
        raise ZazemiChyba(CHYBA_PROFIL_NEMENNY)
    from core.database.session import transaction

    try:
        with transaction() as session:
            row = session.scalar(
                select(UlozenyStatistickyProfil).where(
                    UlozenyStatistickyProfil.identifikator == profil.identifikator
                )
            )
            if row is None:
                row = UlozenyStatistickyProfil(identifikator=profil.identifikator)
                session.add(row)
            _zapsat_profil(row, profil)
            return profil.identifikator
    except IntegrityError as exc:
        raise ZazemiChyba(_zprava_integrity(exc)) from exc


def smazat_profil(identifikator: str) -> None:
    """Odstraní měnitelný profil. Vestavěný profil a ostatní evidence zůstanou."""
    if identifikator == STANDARDNI_STATISTIKA.identifikator:
        raise ZazemiChyba(CHYBA_STANDARDNI)
    from core.database.session import transaction

    try:
        with transaction() as session:
            row = session.scalar(
                select(UlozenyStatistickyProfil).where(
                    UlozenyStatistickyProfil.identifikator == identifikator
                )
            )
            if row is None or row.nemenny:
                raise ZazemiChyba(CHYBA_PROFIL_NENALEZEN)
            session.delete(row)
    except IntegrityError as exc:
        raise ZazemiChyba(_zprava_integrity(exc)) from exc


def nacti_profil(identifikator: str) -> StatistickyProfil:
    """Sestaví uložený profil zpět na objekt výpočetního jádra."""
    from core.database.session import get_session

    session = get_session()
    try:
        row = session.scalar(
            select(UlozenyStatistickyProfil).where(
                UlozenyStatistickyProfil.identifikator == identifikator
            )
        )
        if row is None:
            raise ZazemiChyba(CHYBA_PROFIL_NENALEZEN)
        return _profil_z_radku(row)
    finally:
        session.close()


def nacti_profily() -> tuple[StatistickyProfil, ...]:
    """Vrátí vestavěný i uložené profily. Nic z nich nepočítá."""
    from core.database.session import get_session

    session = get_session()
    try:
        rows = session.scalars(
            select(UlozenyStatistickyProfil).order_by(UlozenyStatistickyProfil.identifikator)
        ).all()
        return tuple(_profil_z_radku(row) for row in rows)
    finally:
        session.close()


def ulozit_rocni_cil(
    rok: int,
    *,
    cetnost_vsech: object = _NEZADANO,
    cetnost_s_dpn: object = _NEZADANO,
    cetnost_dpn_delsi_nez_3: object = _NEZADANO,
    ltifr: object = _NEZADANO,
    ltisr: object = _NEZADANO,
    pocet_celkem: object = _NEZADANO,
    pocet_bez_dpn: object = _NEZADANO,
    pocet_s_dpn: object = _NEZADANO,
    pocet_dpn_delsi_nez_3: object = _NEZADANO,
    pocet_zavaznych: object = _NEZADANO,
    pocet_smrtelnych: object = _NEZADANO,
    prumerna_delka_ukoncene_dpn: object = _NEZADANO,
) -> None:
    """Zapíše volitelné cíle roku. None cíl ruší, nula je platný cíl nula.

    Vynechaný argument ponechá uložený cíl. Když nezůstane žádný cíl, záznam
    roku se odstraní. Skutečné ukazatele se vedle cíle neukládají.
    """
    _rok(rok)
    zadane = {
        "cetnost_vsech": cetnost_vsech,
        "cetnost_s_dpn": cetnost_s_dpn,
        "cetnost_dpn_delsi_nez_3": cetnost_dpn_delsi_nez_3,
        "ltifr": ltifr,
        "ltisr": ltisr,
        "pocet_celkem": pocet_celkem,
        "pocet_bez_dpn": pocet_bez_dpn,
        "pocet_s_dpn": pocet_s_dpn,
        "pocet_dpn_delsi_nez_3": pocet_dpn_delsi_nez_3,
        "pocet_zavaznych": pocet_zavaznych,
        "pocet_smrtelnych": pocet_smrtelnych,
        "prumerna_delka_ukoncene_dpn": prumerna_delka_ukoncene_dpn,
    }
    if all(value is _NEZADANO for value in zadane.values()):
        raise ZazemiChyba(CHYBA_NIC_K_ULOZENI)
    overene = {
        nazev: value if value is _NEZADANO else _overit_cil(nazev, value)
        for nazev, value in zadane.items()
    }
    from core.database.session import transaction

    try:
        with transaction() as session:
            row = session.get(UlozenyRocniCil, rok)
            hodnoty = {
                nazev: (
                    _ulozena_cilova_hodnota(row, nazev)
                    if value is _NEZADANO and row is not None
                    else None
                    if value is _NEZADANO
                    else value
                )
                for nazev, value in overene.items()
            }
            if all(value is None for value in hodnoty.values()):
                if row is not None:
                    session.delete(row)
                return
            if row is None:
                row = UlozenyRocniCil(rok=rok)
                session.add(row)
            for nazev, value in hodnoty.items():
                setattr(row, nazev, _text_cile(nazev, value))
    except IntegrityError as exc:
        raise ZazemiChyba(_zprava_integrity(exc)) from exc


def nacti_rocni_cile(rok: int | None = None) -> tuple[RocniCilUrazovosti, ...]:
    """Vrátí uložené cíle. Rok bez záznamu vrací prázdný seznam, ne nuly."""
    if rok is not None:
        _rok(rok)
    from core.database.session import get_session

    session = get_session()
    try:
        dotaz = select(UlozenyRocniCil).order_by(UlozenyRocniCil.rok)
        if rok is not None:
            dotaz = dotaz.where(UlozenyRocniCil.rok == rok)
        return tuple(_cil_z_radku(row) for row in session.scalars(dotaz).all())
    finally:
        session.close()


def ulozit_vekove_kategorie(
    kategorie: list[KategorieRozsahu] | tuple[KategorieRozsahu, ...],
) -> None:
    """Nahradí věkové kategorie v celých letech. Obě hranice jsou včetně.

    Prázdný seznam nastavení zruší.
    """
    _nahradit_kategorie(UlozenaVekovaKategorie, kategorie, mesice=False)


def nacti_vekove_kategorie() -> tuple[KategorieRozsahu, ...]:
    from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

    snimek = aktualni_snimek()
    if snimek is not None:
        return snimek.vekove_kategorie
    return nacti_vekove_kategorie_z_databaze()


def nacti_vekove_kategorie_z_databaze() -> tuple[KategorieRozsahu, ...]:
    return _nacti_kategorie(UlozenaVekovaKategorie)


def ulozit_kategorie_delky_zamestnani(
    kategorie: list[KategorieRozsahu] | tuple[KategorieRozsahu, ...],
) -> None:
    """Nahradí kategorie délky zaměstnání v celých měsících.

    Dolní hranice je včetně a horní hranice už do pásma nepatří.
    None znamená pásmo bez horní hranice. Prázdný seznam nastavení zruší.
    """
    _nahradit_kategorie(UlozenaKategorieDelkyZamestnani, kategorie, mesice=True)


def nacti_kategorie_delky_zamestnani() -> tuple[KategorieRozsahu, ...]:
    from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

    snimek = aktualni_snimek()
    if snimek is not None:
        return snimek.kategorie_delky_zamestnani
    return nacti_kategorie_delky_zamestnani_z_databaze()


def nacti_kategorie_delky_zamestnani_z_databaze() -> tuple[KategorieRozsahu, ...]:
    return _nacti_kategorie(UlozenaKategorieDelkyZamestnani)


def obnovit_doporucene_kategorie() -> None:
    """Obnoví doporučená věková pásma a pásma délky zaměstnání."""
    ulozit_vekove_kategorie(DOPORUCENE_VEKOVE_KATEGORIE)
    ulozit_kategorie_delky_zamestnani(DOPORUCENE_KATEGORIE_DELKY_ZAMESTNANI)


def zajistit_doporucene_kategorie_pri_prvnim_pouziti() -> bool:
    """Při prvním použití doplní jen chybějící doporučené kategorie.

    Už uložené uživatelské nastavení nepřepisuje.
    """
    zmeneno = False
    if not nacti_vekove_kategorie():
        ulozit_vekove_kategorie(DOPORUCENE_VEKOVE_KATEGORIE)
        zmeneno = True
    if not nacti_kategorie_delky_zamestnani():
        ulozit_kategorie_delky_zamestnani(DOPORUCENE_KATEGORIE_DELKY_ZAMESTNANI)
        zmeneno = True
    return zmeneno


def ulozit_hranici_zive_evidence(den: date | None) -> None:
    """Uloží první den živé evidence včetně. None znamená, že hranice není stanovena.

    Dřívější dny patří k historické evidenci. Služba úrazy nepřepisuje.
    """
    if den is not None and type(den) is not date:
        raise ZazemiChyba(CHYBA_HRANICE_DATUM)
    from core.database.session import transaction
    from moduly.statistiky.sluzby.historicka_evidence import (
        HistorickaEvidenceChyba,
        overit_hranici_proti_historicke_evidenci,
    )

    try:
        overit_hranici_proti_historicke_evidenci(den)
    except HistorickaEvidenceChyba as exc:
        raise ZazemiChyba(str(exc)) from exc

    from moduly.statistiky.sluzby.uplnost_evidence import (
        potvrzeni_dotcena_hranici,
        zrusit_potvrzeni_v_session,
    )

    dotcena = potvrzeni_dotcena_hranici(den)
    with transaction() as session:
        row = session.get(UlozenaHraniceEvidence, 1)
        if den is None:
            if row is not None:
                session.delete(row)
            zrusit_potvrzeni_v_session(session, dotcena)
            return
        if row is None:
            row = UlozenaHraniceEvidence(id=1)
            session.add(row)
        row.hranice_zive_evidence = den
        zrusit_potvrzeni_v_session(session, dotcena)


def nacti_hranici_zive_evidence() -> date | None:
    """Vrátí uloženou hranici. Chybějící záznam je None, ne dnešní den."""
    from moduly.statistiky.sluzby.snimek_evidence import aktualni_snimek

    snimek = aktualni_snimek()
    if snimek is not None:
        return snimek.hranice
    return nacti_hranici_zive_evidence_z_databaze()


def nacti_hranici_zive_evidence_z_databaze() -> date | None:
    from core.database.session import get_session

    session = get_session()
    try:
        row = session.get(UlozenaHraniceEvidence, 1)
        if row is None:
            return None
        return row.hranice_zive_evidence
    finally:
        session.close()


def _klic_mesice(rok: object, mesic: object) -> None:
    try:
        MesicniStatistickyVstup(rok, mesic, None, None)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ZazemiChyba(str(exc)) from exc


def _overit_vstup(
    rok: object,
    mesic: object,
    zamestnanci: object,
    hodiny: object,
) -> MesicniStatistickyVstup:
    try:
        return MesicniStatistickyVstup(
            rok,  # type: ignore[arg-type]
            mesic,  # type: ignore[arg-type]
            zamestnanci,  # type: ignore[arg-type]
            hodiny,  # type: ignore[arg-type]
        )
    except (TypeError, ValueError) as exc:
        raise ZazemiChyba(str(exc)) from exc


def _text_poctu(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")


def _rok(value: object) -> int:
    if type(value) is bool or type(value) is not int:
        raise ZazemiChyba("Rok musí být celé číslo.")
    if value < 1 or value > 9999:
        raise ZazemiChyba("Rok musí být v rozsahu 1 až 9999.")
    return value


def _pocet_cil(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is bool or type(value) is float:
        raise ZazemiChyba(CHYBA_POCET_TYP)
    if type(value) is int:
        number = Decimal(value)
    elif type(value) is Decimal:
        number = value
    elif type(value) is str:
        text = value.strip().replace(",", ".")
        if not text:
            raise ZazemiChyba(CHYBA_POCET)
        try:
            number = Decimal(text)
        except Exception as exc:
            raise ZazemiChyba(CHYBA_POCET) from exc
    else:
        raise ZazemiChyba(CHYBA_POCET_TYP)
    if (
        not number.is_finite()
        or number < 0
        or number != number.to_integral_value()
    ):
        raise ZazemiChyba(CHYBA_POCET)
    return int(number)


def _cil(value: object) -> Decimal | None:
    if value is None:
        return None
    if type(value) is bool or type(value) is float:
        raise ZazemiChyba(CHYBA_CIL_TYP)
    if type(value) is int:
        number = Decimal(value)
    elif type(value) is Decimal:
        number = value
    elif type(value) is str:
        text = value.strip().replace(",", ".")
        if not text:
            raise ZazemiChyba(CHYBA_CIL)
        try:
            number = Decimal(text)
        except Exception as exc:
            raise ZazemiChyba(CHYBA_CIL) from exc
    else:
        raise ZazemiChyba(CHYBA_CIL_TYP)
    if not number.is_finite() or number < 0:
        raise ZazemiChyba(CHYBA_CIL)
    return number


def _decimal_z_textu(value: str | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(value)


def _overit_cil(nazev: str, value: object) -> Decimal | int | None:
    if nazev in _CILOVE_POCTY:
        return _pocet_cil(value)
    return _cil(value)


def _text_cile(nazev: str, value: Decimal | int | None) -> str | int | None:
    if value is None:
        return None
    if nazev in _CILOVE_POCTY:
        return int(value)
    return format(value, "f")


def _ulozena_cilova_hodnota(row: UlozenyRocniCil, nazev: str) -> Decimal | int | None:
    value = getattr(row, nazev)
    if value is None:
        return None
    if nazev in _CILOVE_POCTY:
        return int(value)
    return Decimal(value)


def _cil_z_radku(row: UlozenyRocniCil) -> RocniCilUrazovosti:
    return RocniCilUrazovosti(
        rok=int(row.rok),
        cetnost_vsech=_decimal_z_textu(row.cetnost_vsech),
        cetnost_s_dpn=_decimal_z_textu(row.cetnost_s_dpn),
        cetnost_dpn_delsi_nez_3=_decimal_z_textu(row.cetnost_dpn_delsi_nez_3),
        ltifr=_decimal_z_textu(row.ltifr),
        ltisr=_decimal_z_textu(row.ltisr),
        pocet_celkem=_pocet_z_radku(row.pocet_celkem),
        pocet_bez_dpn=_pocet_z_radku(row.pocet_bez_dpn),
        pocet_s_dpn=_pocet_z_radku(row.pocet_s_dpn),
        pocet_dpn_delsi_nez_3=_pocet_z_radku(row.pocet_dpn_delsi_nez_3),
        pocet_zavaznych=_pocet_z_radku(row.pocet_zavaznych),
        pocet_smrtelnych=_pocet_z_radku(row.pocet_smrtelnych),
        prumerna_delka_ukoncene_dpn=_decimal_z_textu(row.prumerna_delka_ukoncene_dpn),
    )


def _pocet_z_radku(value: int | None) -> int | None:
    if value is None:
        return None
    return int(value)


def _zapsat_profil(row: UlozenyStatistickyProfil, profil: StatistickyProfil) -> None:
    row.identifikator = profil.identifikator
    row.nazev = profil.nazev
    row.popis = profil.popis
    row.koeficient_cetnosti = format(profil.koeficient_cetnosti, "f")
    row.koeficient_ltifr = format(profil.koeficient_ltifr, "f")
    row.koeficient_ltisr = format(profil.koeficient_ltisr, "f")
    row.minimalni_delka_dpn_ltifr = profil.minimalni_delka_dpn_ltifr
    row.zahrnout_smrtelne_do_ltifr = profil.zahrnout_smrtelne_do_ltifr
    row.minimalni_delka_dpn_soucet = profil.minimalni_delka_dpn_soucet
    row.zahrnout_den_vzniku_urazu = profil.zahrnout_den_vzniku_urazu
    if type(profil.maximalni_delka_dpn) is NeomezenaDelkaDpn:
        row.maximalni_delka_dpn = None
        row.maximalni_delka_neomezena = True
    else:
        row.maximalni_delka_dpn = int(profil.maximalni_delka_dpn)
        row.maximalni_delka_neomezena = False
    row.metoda_dnu_dpn = profil.metoda_dnu_dpn
    row.rozsah_dpn = profil.rozsah_dpn
    row.minimalni_delka_hospitalizace = profil.minimalni_delka_hospitalizace
    row.zahrnout_den_vzniku_hospitalizace = profil.zahrnout_den_vzniku_hospitalizace
    row.metoda_dnu_hospitalizace = profil.metoda_dnu_hospitalizace
    row.nemenny = False


def _profil_z_radku(row: UlozenyStatistickyProfil) -> StatistickyProfil:
    try:
        return StatistickyProfil(
            row.identifikator,
            row.nazev,
            popis=row.popis,
            koeficient_cetnosti=Decimal(row.koeficient_cetnosti),
            koeficient_ltifr=Decimal(row.koeficient_ltifr),
            koeficient_ltisr=Decimal(row.koeficient_ltisr),
            minimalni_delka_dpn_ltifr=int(row.minimalni_delka_dpn_ltifr),
            zahrnout_smrtelne_do_ltifr=bool(row.zahrnout_smrtelne_do_ltifr),
            minimalni_delka_dpn_soucet=int(row.minimalni_delka_dpn_soucet),
            zahrnout_den_vzniku_urazu=bool(row.zahrnout_den_vzniku_urazu),
            maximalni_delka_dpn=_maximalni_delka(row),
            metoda_dnu_dpn=row.metoda_dnu_dpn,
            rozsah_dpn=row.rozsah_dpn,
            minimalni_delka_hospitalizace=int(row.minimalni_delka_hospitalizace),
            zahrnout_den_vzniku_hospitalizace=bool(row.zahrnout_den_vzniku_hospitalizace),
            metoda_dnu_hospitalizace=row.metoda_dnu_hospitalizace,
            nemenny=bool(row.nemenny),
        )
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise ZazemiChyba(CHYBA_PROFIL_NECITELNY) from exc


def _maximalni_delka(row: UlozenyStatistickyProfil) -> int | NeomezenaDelkaDpn:
    neomezena = bool(row.maximalni_delka_neomezena)
    hodnota = row.maximalni_delka_dpn
    if neomezena and hodnota is None:
        return NEOMEZENA_DELKA_DPN
    if not neomezena and type(hodnota) is int and not isinstance(hodnota, bool) and hodnota >= 1:
        return hodnota
    raise ZazemiChyba(CHYBA_PROFIL_NECITELNY)


def _nahradit_kategorie(model: type, kategorie: object, *, mesice: bool) -> None:
    overene = _overit_kategorie(kategorie, mesice=mesice)
    from core.database.session import transaction

    try:
        with transaction() as session:
            session.execute(delete(model))
            for poradi, polozka in enumerate(overene, start=1):
                session.add(
                    model(
                        poradi=poradi,
                        nazev=polozka.nazev,
                        dolni_hranice=polozka.dolni,
                        horni_hranice=polozka.horni,
                    )
                )
    except IntegrityError as exc:
        raise ZazemiChyba(_zprava_integrity(exc)) from exc


def _nacti_kategorie(model: type) -> tuple[KategorieRozsahu, ...]:
    from core.database.session import get_session

    session = get_session()
    try:
        rows = session.scalars(select(model).order_by(model.poradi)).all()
        return tuple(
            KategorieRozsahu(row.nazev, int(row.dolni_hranice), _horni(row.horni_hranice))
            for row in rows
        )
    finally:
        session.close()


def _horni(value: int | None) -> int | None:
    if value is None:
        return None
    return int(value)


def _overit_kategorie(kategorie: object, *, mesice: bool) -> tuple[KategorieRozsahu, ...]:
    if type(kategorie) not in (list, tuple):
        raise ZazemiChyba(CHYBA_KATEGORIE_SEZNAM)
    pripravene: list[KategorieRozsahu] = []
    nazvy: set[str] = set()
    for polozka in kategorie:
        if type(polozka) is not KategorieRozsahu:
            raise ZazemiChyba(CHYBA_KATEGORIE_TVAR)
        if type(polozka.nazev) is not str or not polozka.nazev.strip():
            raise ZazemiChyba(CHYBA_NAZEV)
        nazev = polozka.nazev.strip()
        if nazev in nazvy:
            raise ZazemiChyba(CHYBA_NAZEV_DUPLICITA)
        nazvy.add(nazev)
        dolni = _hranice(polozka.dolni)
        horni = None if polozka.horni is None else _hranice(polozka.horni)
        if horni is not None and (horni <= dolni if mesice else horni < dolni):
            raise ZazemiChyba(CHYBA_MESICE if mesice else CHYBA_MEZ)
        pripravene.append(KategorieRozsahu(nazev, dolni, horni))
    serazene = tuple(sorted(pripravene, key=lambda polozka: (polozka.dolni, polozka.nazev)))
    predchozi: KategorieRozsahu | None = None
    for polozka in serazene:
        if predchozi is not None and (
            predchozi.horni is None
            or polozka.dolni < predchozi.horni
            or (not mesice and polozka.dolni == predchozi.horni)
        ):
            raise ZazemiChyba(CHYBA_PREKRYV)
        predchozi = polozka
    return serazene


def _hranice(value: object) -> int:
    if type(value) is bool or type(value) is not int:
        raise ZazemiChyba(CHYBA_HODNOTA_HRANICE)
    if value < 0:
        raise ZazemiChyba(CHYBA_NEZAPORNA)
    return value


def _zprava_integrity(exc: IntegrityError) -> str:
    text = str(getattr(exc, "orig", exc))
    for known in (
        CHYBA_STANDARDNI,
        CHYBA_PREKRYV,
        CHYBA_MEZ,
        CHYBA_MESICE,
        CHYBA_NEZAPORNA,
        "Měsíční vstup musí obsahovat aspoň jeden údaj.",
        "Počet odpracovaných hodin nesmí být záporný.",
        "Měsíc musí být v rozsahu 1 až 12.",
        "Rok musí být v rozsahu 1 až 9999.",
        "Maximální délka DPN je buď kladné číslo, nebo neomezená.",
        "Metoda výpočtu dnů DPN má neznámou hodnotu.",
        "Metoda výpočtu dnů hospitalizace má neznámou hodnotu.",
        "Rozsah započítávaných DPN má neznámou hodnotu.",
        "Roční cíl musí obsahovat aspoň jednu hodnotu.",
        "Nastavení statistik má jediný záznam.",
        "Kategorie musí mít název a dolní hranici.",
    ):
        if known in text:
            return known
    return CHYBA_ULOZENI
