"""Servisní evidence verzí záznamu o pracovním úrazu.

Platí jen pro úraz vzniklý od 1. 1. 2026 a jen poté, co byl prvotní záznam
odeslán. Odeslání se čte ze stávajícího JSON šetření. Tato vrstva JSON
nezapisuje a migraci nespouští. Interní termín nové aktualizace počítá
v českých pracovních dnech. Migrovaná aktualizace si ponechá uloženou lhůtu.
Stav Neodeslána, Odeslána a Splněna se odvozuje z plnění relevantních
povinností. Zrušená a přesunutá aktualizace se nepřepočítává.
Zrušit lze jen neodeslanou aktualizaci bez doloženého odeslání portálem.

Pořadí 0 je referenční prvotní záznam. Aktualizace začínají od 1. Číslo se
počítá ze všech verzí úrazu, včetně zrušených a přesunutých. Neodeslaná
aktualizace přijme další důvod. Odeslaná nebo splněná aktualizace už další
důvod nepřijme; vznikne další číslo i tehdy, když její navazující povinnosti
ještě nejsou splněné.

Automatická změna se zapisuje ve stejné transakci jako uložení úrazu a jen
když volající předá skutečnou změnu slotu. Prázdný seznam nic nezaloží.
Ruční důvod ani řádek odeslané, splněné, zrušené nebo přesunuté verze se
tímto zápisem nepřepisuje.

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

from core.shared.working_days import add_czech_workdays

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from moduly.kniha_urazu.modely.accident import Accident
from moduly.kniha_urazu.modely.accident_record_version import (
    DRUH_AKTUALIZACE,
    DRUH_PRVOTNI,
    DUVOD_ZRUSENI_MAX_DELKA,
    KLIC_AKTUALIZACE_RODINA,
    KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
    KLIC_ZMENY_MAX_DELKA,
    NAZEV_AKTUALIZACE_RODINA,
    NAZEV_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
    PORADI_PRVOTNIHO_ZAZNAMU,
    POZNAMKA_ZJISTENI_MAX_DELKA,
    PRIJEMCE_ODBOROVA_ORGANIZACE,
    PRIJEMCE_ZASTUPCE_BOZP,
    PRIJEMCI_SPOLECNE_POVINNOSTI,
    PUVODY_DUVODU,
    STAV_IDENTITY_DRZENA,
    STAV_IDENTITY_OTEVRENA,
    STAV_NEODESLANA,
    STAV_ODESLANA,
    STAV_PRESUNUTA,
    STAV_SPLNENA,
    STAV_ZRUSENA,
    AccidentRecordChangeIdentity,
    AccidentRecordObligation,
    AccidentRecordObligationRecipient,
    AccidentRecordVersion,
    AccidentRecordVersionReason,
)
from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_AKTUALIZACE_OO,
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    OBLIGATION_AKTUALIZACE_POLICIE,
    OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
    OBLIGATION_AKTUALIZACE_ZP,
    OBLIGATION_LABELS,
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
    RECORD_DUTY_GENERATION_COMBINED,
    SECTION_AKTUALIZACE_PO_DPN,
    SECTION_ZAKONNA_POJISTOVNA,
    accident_event_date,
    collect_obligation_rows_from_saved_data,
    employer_bozp_representative_active,
    employer_union_organization_active,
    is_cizi_zamestnanec_na_nasem_pracovisti,
    is_fatal_accident,
    je_novy_rezim_druhu_urazu,
    obligation_key_from_row,
    parse_saved_date,
    requires_police_obligation,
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
CHYBA_SPOLECNA_POVINNOST = (
    "Splnění společné povinnosti se eviduje u jednotlivých příjemců."
)
CHYBA_PRIJEMCE = "Předání lze evidovat jen u společné povinnosti a známého příjemce."
CHYBA_POVINNOST = "Povinnost aktualizace nebyla nalezena."
CHYBA_ZRUSENI_REFERENCE = "Referenční prvotní záznam nelze zrušit."
CHYBA_ZRUSENI_ODESLANO = (
    "Aktualizaci s doloženým odesláním portálem nelze zrušit."
)
CHYBA_ZRUSENI_STAV = "Zrušit lze pouze neodeslanou aktualizaci."
CHYBA_ZRUSENI_DUVOD = "Důvod zrušení musí být vyplněný."
CHYBA_ZRUSENI_DELKA = "Důvod zrušení může mít nejvýše 200 znaků."
CHYBA_ZRUSENA = "Zrušenou aktualizaci už nelze měnit."
CHYBA_PRESUN_STAV = (
    "Přesunout lze jen neodeslanou, odeslanou nebo splněnou aktualizaci."
)
CHYBA_PRESUN_CIL = (
    "Cílový pracovní úraz musí být jiný úraz vzniklý od 1. 1. 2026 "
    "s odeslaným prvotním záznamem."
)
CHYBA_PRESUN_OTEVRENA = "Cílový pracovní úraz už má neodeslanou aktualizaci."
CHYBA_PRESUN_KLIC = "Cílový pracovní úraz už eviduje stejný klíč změny."
CHYBA_PRESUN_PRILOHA = (
    "Přílohu aktualizace nelze přesunout, soubor chybí nebo je mimo evidenci příloh."
)
CHYBA_ODESLANI_PRED_ZJISTENIM = (
    "Datum odeslání aktualizace nesmí předcházet datu zjištění změny."
)
CHYBA_PODPIS_PRED_ODESLANIM = (
    "Datum podpisu nesmí předcházet datu odeslání aktualizace."
)
CHYBA_PREDANI_PRED_PODPISEM = (
    "Datum předání podepsaného záznamu nesmí předcházet datu podpisu."
)
CHYBA_DATUM_BUDOUCNOST = "Datum splnění povinnosti nesmí být v budoucnosti."
CHYBA_DATUM_SPLNENI = "Datum splnění povinnosti má neplatný tvar."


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
    datum_zruseni: date | None
    cas_zruseni: str
    duvod_zruseni: str
    datum_presunu: date | None = None
    cas_presunu: str = ""
    cilovy_accident_id: int | None = None
    cilove_poradi: int | None = None


@dataclass(frozen=True)
class VysledekPresunu:
    """Hotový přesun. Varování příloh vzniká až po úspěšném commitu."""

    zdroj: VerzeZaznamu
    cil: VerzeZaznamu
    varovani_priloh: tuple[str, ...] = ()


@dataclass(frozen=True)
class CilPresunu:
    """Pracovní úraz, do kterého lze aktualizaci přesunout, a nové pořadí."""

    accident_id: int
    cislo: str
    jmeno: str
    nove_poradi: int


@dataclass(frozen=True)
class DuvodVerze:
    id: int
    version_id: int
    puvod: str
    duvod: str
    klic_zmeny: str
    aktivni: bool = True


@dataclass(frozen=True)
class PredaniPrijemce:
    id: int
    obligation_id: int
    prijemce: str
    ovlivnuje_splneni: bool
    predano: bool
    kompletni: bool
    datum: str
    cas: str
    zpusob: str
    upresneni: str
    splneno: bool


@dataclass(frozen=True)
class PovinnostVerze:
    id: int
    version_id: int
    klic: str
    nazev: str
    ovlivnuje_splneni: bool
    predano: bool
    kompletni: bool
    lhuta: str
    datum: str
    cas: str
    zpusob: str
    upresneni: str
    splneno: bool
    castecne_splneno: bool
    prijemci: tuple[PredaniPrijemce, ...]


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

    def nacti_povinnosti(self, version_id: int) -> list[PovinnostVerze]:
        from core.database.session import transaction

        with transaction() as session:
            rows = session.scalars(
                select(AccidentRecordObligation)
                .where(AccidentRecordObligation.version_id == int(version_id))
                .order_by(AccidentRecordObligation.id)
            ).all()
            return [_povinnost_z(session, row) for row in rows]

    def nacti_prijemce(self, obligation_id: int) -> list[PredaniPrijemce]:
        from core.database.session import transaction

        with transaction() as session:
            rows = _prijemci(session, int(obligation_id))
            return [_prijemce_z(row) for row in rows]

    def zaznamenat_splneni(
        self,
        obligation_id: int,
        *,
        predano: bool | _Nezadano = NEZADANO,
        kompletni: bool | _Nezadano = NEZADANO,
        lhuta: str | _Nezadano = NEZADANO,
        datum: str | _Nezadano = NEZADANO,
        cas: str | _Nezadano = NEZADANO,
        zpusob: str | _Nezadano = NEZADANO,
        upresneni: str | _Nezadano = NEZADANO,
    ) -> PovinnostVerze:
        """Zapíše splnění jedné povinnosti a odvodí stav její aktualizace."""
        from core.database.session import transaction

        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = session.get(AccidentRecordObligation, int(obligation_id))
            if row is None:
                raise VerzeZaznamuChyba(CHYBA_POVINNOST)
            puvodni = _otisk_datumu(session, int(row.version_id))
            vysledek = _zapsat_splneni(
                session,
                int(obligation_id),
                predano=predano,
                kompletni=kompletni,
                lhuta=lhuta,
                datum=datum,
                cas=cas,
                zpusob=zpusob,
                upresneni=upresneni,
            )
            _overit_chronologii_po_zapisu(session, int(row.version_id), puvodni)
            return vysledek

    def zaznamenat_predani(
        self,
        obligation_id: int,
        prijemce: str,
        *,
        predano: bool | _Nezadano = NEZADANO,
        kompletni: bool | _Nezadano = NEZADANO,
        datum: str | _Nezadano = NEZADANO,
        cas: str | _Nezadano = NEZADANO,
        zpusob: str | _Nezadano = NEZADANO,
        upresneni: str | _Nezadano = NEZADANO,
    ) -> PredaniPrijemce:
        """Zapíše předání jednomu příjemci společné povinnosti."""
        kod = str(prijemce or "").strip()
        if kod not in PRIJEMCI_SPOLECNE_POVINNOSTI:
            raise VerzeZaznamuChyba(CHYBA_PRIJEMCE)
        from core.database.session import transaction

        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            povinnost = session.get(AccidentRecordObligation, int(obligation_id))
            if povinnost is None or povinnost.klic != OBLIGATION_AKTUALIZACE_OO:
                raise VerzeZaznamuChyba(CHYBA_PRIJEMCE)
            puvodni = _otisk_datumu(session, int(povinnost.version_id))
            vysledek = _zapsat_predani(
                session,
                int(obligation_id),
                kod,
                predano=predano,
                kompletni=kompletni,
                datum=datum,
                cas=cas,
                zpusob=zpusob,
                upresneni=upresneni,
            )
            _overit_chronologii_po_zapisu(session, int(povinnost.version_id), puvodni)
            return vysledek

    def ulozit_evidenci_plneni(self, polozky: list[dict]) -> None:
        """Zapíše všechna plnění dialogu v jedné transakci a pak odvodí stavy."""
        if not polozky:
            return
        from core.database.session import transaction

        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            pripravene = []
            for polozka in polozky:
                if not isinstance(polozka, dict) or "obligation_id" not in polozka:
                    raise VerzeZaznamuChyba(CHYBA_POVINNOST)
                row = session.get(
                    AccidentRecordObligation, int(polozka["obligation_id"])
                )
                if row is None:
                    raise VerzeZaznamuChyba(CHYBA_POVINNOST)
                prijemce = str(polozka.get("prijemce") or "").strip()
                pripravene.append((int(row.version_id), row.klic, prijemce, polozka))
            pripravene.sort(
                key=lambda item: (item[0], _poradi_evidence(item[1], item[2]))
            )
            otisky = {
                verze_id: _otisk_datumu(session, verze_id)
                for verze_id in {item[0] for item in pripravene}
            }
            for _verze_id, _klic, prijemce, polozka in pripravene:
                pole = _pole_evidence(polozka)
                if prijemce:
                    _zapsat_predani(
                        session, int(polozka["obligation_id"]), prijemce, **pole
                    )
                else:
                    _zapsat_splneni(session, int(polozka["obligation_id"]), **pole)
            for verze_id, puvodni in otisky.items():
                _overit_chronologii_po_zapisu(session, verze_id, puvodni)

    def lze_evidovat_aktualizaci(self, accident_id: int) -> bool:
        """Úraz od 1. 1. 2026 s doloženým odesláním prvotního záznamu."""
        from core.database.session import transaction

        with transaction() as session:
            uraz = session.execute(
                select(Accident.id, Accident.accident_date).where(
                    Accident.id == int(accident_id)
                )
            ).one_or_none()
            if uraz is None:
                return False
            vznik = accident_event_date(
                SimpleNamespace(accident_date=uraz.accident_date)
            )
            if not je_novy_rezim_druhu_urazu(vznik):
                return False
            return _prvotni_zaznam_odeslan(session, int(accident_id))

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
            self._sladit_povinnosti(session, verze)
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
            _odmitnout_zmenu_zrusene(verze)
            puvodni = _otisk_datumu(session, int(verze.id))
            if not isinstance(datum_zjisteni, _Nezadano):
                verze.datum_zjisteni = _datum(datum_zjisteni)
                _nastav_termin_odeslani(session, verze, zkracovat=True)
            if not isinstance(poznamka_zjisteni, _Nezadano):
                verze.poznamka_zjisteni = _poznamka(poznamka_zjisteni)
            _overit_chronologii_po_zapisu(session, int(verze.id), puvodni)
            session.flush()
            return _verze_z(verze)

    def zrusit_aktualizaci(self, version_id: int, duvod: str) -> VerzeZaznamu:
        """Zruší neodeslanou aktualizaci. Důvody, povinnosti a číslo ponechá."""
        text_duvodu = _duvod_zruseni(duvod)
        from core.database.session import transaction

        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            verze = session.get(AccidentRecordVersion, int(version_id))
            if verze is None:
                raise VerzeZaznamuChyba(CHYBA_VERZE)
            if (
                verze.druh != DRUH_AKTUALIZACE
                or verze.poradi == PORADI_PRVOTNIHO_ZAZNAMU
            ):
                raise VerzeZaznamuChyba(CHYBA_ZRUSENI_REFERENCE)
            if _portal_odeslan(session, int(verze.id)):
                raise VerzeZaznamuChyba(CHYBA_ZRUSENI_ODESLANO)
            if verze.stav != STAV_NEODESLANA:
                raise VerzeZaznamuChyba(CHYBA_ZRUSENI_STAV)
            cas = technicky_cas()
            verze.stav = STAV_ZRUSENA
            verze.datum_zruseni = cas.date()
            verze.cas_zruseni = cas.strftime("%H:%M:%S")
            verze.duvod_zruseni = text_duvodu
            session.flush()
            return _verze_z(verze)

    def presunout_aktualizaci(
        self,
        version_id: int,
        cilovy_accident_id: int,
    ) -> VysledekPresunu:
        """Přesune aktualizaci k jinému úrazu. Údaje úrazů nemění.

        Důvody, povinnosti a jejich plnění zůstávají původními řádky.
        Nové kopie příloh se při chybě zahodí. Původní soubory se mažou
        až po commitu a jejich selhání uložený přesun neruší.
        """
        from core.models.attachment import Attachment
        from core.models.attachment_staging import AttachmentStagingError
        from moduly.kniha_urazu.sluzby.accident_record_attachments import (
            ENTITY_AKTUALIZACE_ZAZNAMU,
            pripravit_kopie_priloh_aktualizace,
            uvolnit_puvodni_prilohy_aktualizace,
            zahodit_kopie_priloh_aktualizace,
        )

        from core.database.session import transaction

        kopie = None
        try:
            with transaction() as session:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                zdroj = session.get(AccidentRecordVersion, int(version_id))
                if zdroj is None:
                    raise VerzeZaznamuChyba(CHYBA_VERZE)
                _overit_presun(session, zdroj, int(cilovy_accident_id))
                poradi = _dalsi_poradi_aktualizace(session, int(cilovy_accident_id))
                cas = technicky_cas()
                cil = _nova_presunuta_aktualizace(
                    session,
                    zdroj,
                    int(cilovy_accident_id),
                    poradi,
                    cas,
                )
                session.flush()
                prilohy = list(
                    session.scalars(
                        select(Attachment).where(
                            Attachment.entity_type == ENTITY_AKTUALIZACE_ZAZNAMU,
                            Attachment.entity_id == int(zdroj.id),
                        )
                    ).all()
                )
                try:
                    kopie = pripravit_kopie_priloh_aktualizace(prilohy, int(cil.id))
                except (AttachmentStagingError, OSError) as exc:
                    raise VerzeZaznamuChyba(CHYBA_PRESUN_PRILOHA) from exc
                for polozka in kopie:
                    row = session.get(Attachment, polozka.attachment_id)
                    if row is None:
                        raise VerzeZaznamuChyba(CHYBA_PRESUN_PRILOHA)
                    row.entity_id = int(cil.id)
                    row.stored_path = polozka.nova_cesta
                _prevest_radky_aktualizace(session, int(zdroj.id), int(cil.id))
                session.flush()
                _uzamknout_opustene_kotvy(session, int(zdroj.accident_id), int(cil.id))
                zdroj.stav = STAV_PRESUNUTA
                zdroj.cilova_verze_id = int(cil.id)
                zdroj.cilovy_accident_id = int(cilovy_accident_id)
                zdroj.cilove_poradi = int(poradi)
                zdroj.datum_presunu = cas.date()
                zdroj.cas_presunu = cas.strftime("%H:%M:%S")
                session.flush()
                vysledek = VysledekPresunu(zdroj=_verze_z(zdroj), cil=_verze_z(cil))
        except Exception:
            if kopie:
                zahodit_kopie_priloh_aktualizace(kopie)
            raise
        varovani = uvolnit_puvodni_prilohy_aktualizace(kopie or ())
        if not varovani:
            return vysledek
        return VysledekPresunu(
            zdroj=vysledek.zdroj,
            cil=vysledek.cil,
            varovani_priloh=varovani,
        )

    def cile_presunu(self, version_id: int) -> tuple[CilPresunu, ...]:
        """Vrátí jen úrazy, do kterých lze tuto aktualizaci přesunout."""
        from core.database.session import transaction

        with transaction() as session:
            zdroj = session.get(AccidentRecordVersion, int(version_id))
            if zdroj is None:
                raise VerzeZaznamuChyba(CHYBA_VERZE)
            if not _lze_presouvat(zdroj):
                raise VerzeZaznamuChyba(CHYBA_PRESUN_STAV)
            nabidka = []
            urazy = session.scalars(select(Accident).order_by(Accident.id)).all()
            for uraz in urazy:
                if not _cil_je_zpusobily(session, zdroj, uraz):
                    continue
                nabidka.append(
                    CilPresunu(
                        accident_id=int(uraz.id),
                        cislo=str(uraz.number or ""),
                        jmeno=str(uraz.jmeno_prijmeni or ""),
                        nove_poradi=_dalsi_poradi_aktualizace(session, int(uraz.id)),
                    )
                )
            return tuple(nabidka)

    def zpracovat_automaticke_zmeny(self, session: Session, accident_id: int, zmeny) -> None:
        """Zapíše automatické důvody do probíhající transakce volajícího.

        Vlastní transakci neotevírá. Prázdný seznam změn nic nezapíše.
        """
        from moduly.kniha_urazu.sluzby.accident_record_auto_change import (
            zpracovat_automaticke_zmeny,
        )

        zpracovat_automaticke_zmeny(session, int(accident_id), zmeny)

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
            aktivni=1,
        )
        session.add(reason)
        session.flush()
        return reason

    def _sladit_povinnosti(
        self,
        session: Session,
        verze: AccidentRecordVersion,
    ) -> None:
        if verze.druh != DRUH_AKTUALIZACE or verze.stav != STAV_NEODESLANA:
            return
        if _portal_odeslan(session, int(verze.id)):
            return
        accident = _udaje_urazu(session, int(verze.accident_id))
        chteji = set(relevantni_klice_aktualizace(accident))
        ulozene = {
            row.klic: row
            for row in session.scalars(
                select(AccidentRecordObligation).where(
                    AccidentRecordObligation.version_id == int(verze.id)
                )
            ).all()
        }
        for klic in _KLICE_AKTUALIZACE:
            row = ulozene.get(klic)
            ma_byt = klic in chteji
            if row is None:
                if ma_byt:
                    self._zalozit_povinnost(session, int(verze.id), klic)
                continue
            row.ovlivnuje_splneni = 1 if ma_byt else 0
            if klic == OBLIGATION_AKTUALIZACE_OO:
                _sladit_prijemce(session, row, ma_byt)
        _nastav_termin_odeslani(session, verze, zkracovat=False)
        _nastav_navazujici_terminy(session, verze)
        _odvodit_stav(session, verze)
        session.flush()

    def _zalozit_povinnost(self, session: Session, version_id: int, klic: str) -> None:
        row = AccidentRecordObligation(
            version_id=version_id,
            klic=klic,
            nazev=_NAZVY_POVINNOSTI[klic],
            sekce=(
                SECTION_ZAKONNA_POJISTOVNA
                if klic == OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU
                else SECTION_AKTUALIZACE_PO_DPN
            ),
            predano=False,
            kompletni=False,
            lhuta="",
            datum="",
            cas="",
            zpusob="",
            upresneni="",
            ovlivnuje_splneni=1,
        )
        session.add(row)
        session.flush()
        if klic == OBLIGATION_AKTUALIZACE_OO:
            _sladit_prijemce(session, row, True)


def nacti_verze(accident_id: int) -> list[VerzeZaznamu]:
    return accident_record_version_service.nacti_verze(accident_id)


def nacti_duvody(version_id: int) -> list[DuvodVerze]:
    return accident_record_version_service.nacti_duvody(version_id)


def lze_evidovat_aktualizaci(accident_id: int) -> bool:
    return accident_record_version_service.lze_evidovat_aktualizaci(accident_id)


def ulozit_evidenci_plneni(polozky: list[dict]) -> None:
    accident_record_version_service.ulozit_evidenci_plneni(polozky)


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


def zrusit_aktualizaci(version_id: int, duvod: str) -> VerzeZaznamu:
    return accident_record_version_service.zrusit_aktualizaci(version_id, duvod)


def presunout_aktualizaci(version_id: int, cilovy_accident_id: int) -> VysledekPresunu:
    return accident_record_version_service.presunout_aktualizaci(
        version_id,
        cilovy_accident_id,
    )


def cile_presunu(version_id: int) -> tuple[CilPresunu, ...]:
    return accident_record_version_service.cile_presunu(version_id)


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


def _duvod_zruseni(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise VerzeZaznamuChyba(CHYBA_ZRUSENI_DUVOD)
    if len(text) > DUVOD_ZRUSENI_MAX_DELKA:
        raise VerzeZaznamuChyba(CHYBA_ZRUSENI_DELKA)
    return text


_STAVY_K_PRESUNU = frozenset({STAV_NEODESLANA, STAV_ODESLANA, STAV_SPLNENA})


def _lze_presouvat(zdroj: AccidentRecordVersion) -> bool:
    return (
        zdroj.druh == DRUH_AKTUALIZACE
        and zdroj.poradi != PORADI_PRVOTNIHO_ZAZNAMU
        and zdroj.stav in _STAVY_K_PRESUNU
    )


def _cil_je_zpusobily(
    session: Session,
    zdroj: AccidentRecordVersion,
    cil: Accident,
) -> bool:
    if int(zdroj.accident_id) == int(cil.id):
        return False
    vznik = accident_event_date(SimpleNamespace(accident_date=cil.accident_date))
    if not je_novy_rezim_druhu_urazu(vznik) or not _prvotni_zaznam_odeslan(
        session,
        int(cil.id),
    ):
        return False
    if zdroj.stav == STAV_NEODESLANA and _ma_neodeslanou_aktualizaci(
        session,
        int(cil.id),
    ):
        return False
    return True


def _overit_presun(
    session: Session,
    zdroj: AccidentRecordVersion,
    cilovy_accident_id: int,
) -> None:
    if not _lze_presouvat(zdroj):
        raise VerzeZaznamuChyba(CHYBA_PRESUN_STAV)
    if int(zdroj.accident_id) == int(cilovy_accident_id):
        raise VerzeZaznamuChyba(CHYBA_PRESUN_CIL)
    cil = session.get(Accident, int(cilovy_accident_id))
    if cil is None or not _cil_je_zpusobily(session, zdroj, cil):
        if (
            cil is not None
            and zdroj.stav == STAV_NEODESLANA
            and _ma_neodeslanou_aktualizaci(session, int(cilovy_accident_id))
            and je_novy_rezim_druhu_urazu(
                accident_event_date(SimpleNamespace(accident_date=cil.accident_date))
            )
            and _prvotni_zaznam_odeslan(session, int(cilovy_accident_id))
        ):
            raise VerzeZaznamuChyba(CHYBA_PRESUN_OTEVRENA)
        raise VerzeZaznamuChyba(CHYBA_PRESUN_CIL)
    klice = [
        row.klic_zmeny
        for row in _duvody_verze(session, int(zdroj.id))
        if str(row.klic_zmeny or "").strip()
    ]
    if not klice:
        return
    kolize = session.scalar(
        select(AccidentRecordVersionReason.id)
        .join(
            AccidentRecordVersion,
            AccidentRecordVersion.id == AccidentRecordVersionReason.version_id,
        )
        .where(
            AccidentRecordVersion.accident_id == int(cilovy_accident_id),
            AccidentRecordVersionReason.klic_zmeny.in_(klice),
        )
    )
    if kolize is not None:
        raise VerzeZaznamuChyba(CHYBA_PRESUN_KLIC)


def _ma_neodeslanou_aktualizaci(session: Session, accident_id: int) -> bool:
    nalezena = session.scalar(
        select(AccidentRecordVersion.id).where(
            AccidentRecordVersion.accident_id == int(accident_id),
            AccidentRecordVersion.druh == DRUH_AKTUALIZACE,
            AccidentRecordVersion.stav == STAV_NEODESLANA,
        )
    )
    return nalezena is not None


def _dalsi_poradi_aktualizace(session: Session, accident_id: int) -> int:
    nejvyssi = session.scalar(
        select(func.max(AccidentRecordVersion.poradi)).where(
            AccidentRecordVersion.accident_id == int(accident_id)
        )
    )
    return int(nejvyssi or 0) + 1


def _nova_presunuta_aktualizace(
    session: Session,
    zdroj: AccidentRecordVersion,
    cilovy_accident_id: int,
    poradi: int,
    cas: datetime,
) -> AccidentRecordVersion:
    cil = AccidentRecordVersion(
        accident_id=int(cilovy_accident_id),
        poradi=int(poradi),
        druh=DRUH_AKTUALIZACE,
        stav=zdroj.stav,
        datum_zjisteni=zdroj.datum_zjisteni,
        poznamka_zjisteni=zdroj.poznamka_zjisteni or "",
        zalozeno=zdroj.zalozeno,
        vznik_migraci=bool(zdroj.vznik_migraci),
        puvodni_verze_id=int(zdroj.id),
        puvodni_accident_id=int(zdroj.accident_id),
        puvodni_poradi=int(zdroj.poradi),
        datum_presunu=cas.date(),
        cas_presunu=cas.strftime("%H:%M:%S"),
    )
    session.add(cil)
    return cil


def _duvody_verze(session: Session, version_id: int) -> list[AccidentRecordVersionReason]:
    return list(
        session.scalars(
            select(AccidentRecordVersionReason)
            .where(AccidentRecordVersionReason.version_id == int(version_id))
            .order_by(AccidentRecordVersionReason.id)
        ).all()
    )


def _prevest_radky_aktualizace(session: Session, zdroj_id: int, cil_id: int) -> None:
    for duvod in _duvody_verze(session, int(zdroj_id)):
        duvod.version_id = int(cil_id)
    povinnosti = session.scalars(
        select(AccidentRecordObligation).where(
            AccidentRecordObligation.version_id == int(zdroj_id)
        )
    ).all()
    for povinnost in povinnosti:
        povinnost.version_id = int(cil_id)


def _uzamknout_opustene_kotvy(session: Session, accident_id: int, cil_verze_id: int) -> None:
    """Otevřená kotva přesunutého důvodu zůstane u zdroje jako držená."""
    from moduly.kniha_urazu.sluzby.accident_record_auto_change import rozlozit_klic_zmeny

    identity = set()
    for duvod in _duvody_verze(session, int(cil_verze_id)):
        klic = rozlozit_klic_zmeny(duvod.klic_zmeny)
        if klic is not None:
            identity.add(klic.identita)
    if not identity:
        return
    kotvy = session.scalars(
        select(AccidentRecordChangeIdentity).where(
            AccidentRecordChangeIdentity.accident_id == int(accident_id),
            AccidentRecordChangeIdentity.stav == STAV_IDENTITY_OTEVRENA,
            AccidentRecordChangeIdentity.identita.in_(identity),
        )
    ).all()
    for kotva in kotvy:
        kotva.stav = STAV_IDENTITY_DRZENA


def _odmitnout_zmenu_zrusene(verze: AccidentRecordVersion | None) -> None:
    if verze is not None and verze.stav == STAV_ZRUSENA:
        raise VerzeZaznamuChyba(CHYBA_ZRUSENA)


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
        datum_zruseni=row.datum_zruseni,
        cas_zruseni=row.cas_zruseni or "",
        duvod_zruseni=row.duvod_zruseni or "",
        datum_presunu=row.datum_presunu,
        cas_presunu=row.cas_presunu or "",
        cilovy_accident_id=row.cilovy_accident_id,
        cilove_poradi=row.cilove_poradi,
    )


def _duvod_z(row: AccidentRecordVersionReason) -> DuvodVerze:
    return DuvodVerze(
        id=int(row.id),
        version_id=int(row.version_id),
        puvod=row.puvod,
        duvod=row.duvod,
        klic_zmeny=row.klic_zmeny,
        aktivni=bool(row.aktivni),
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
    verze = session.scalar(
        select(AccidentRecordVersion)
        .where(
            AccidentRecordVersion.accident_id == accident_id,
            AccidentRecordVersion.druh == DRUH_AKTUALIZACE,
            AccidentRecordVersion.stav == STAV_NEODESLANA,
        )
        .order_by(AccidentRecordVersion.poradi.desc())
    )
    if verze is None or _portal_odeslan(session, int(verze.id)):
        return None
    return verze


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
        datum_zruseni=None,
        cas_zruseni="",
        duvod_zruseni="",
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
        datum_zruseni=None,
        cas_zruseni="",
        duvod_zruseni="",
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


_KLICE_AKTUALIZACE = (
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
    OBLIGATION_AKTUALIZACE_ZP,
    OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
    KLIC_AKTUALIZACE_RODINA,
    OBLIGATION_AKTUALIZACE_OO,
    OBLIGATION_AKTUALIZACE_POLICIE,
    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
)
_KLICE_PREDANI = (
    OBLIGATION_AKTUALIZACE_ZP,
    OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
    KLIC_AKTUALIZACE_RODINA,
    OBLIGATION_AKTUALIZACE_OO,
    OBLIGATION_AKTUALIZACE_POLICIE,
)
_NAZVY_POVINNOSTI = {
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL: OBLIGATION_LABELS[
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL
    ],
    KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM: NAZEV_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
    OBLIGATION_AKTUALIZACE_ZP: OBLIGATION_LABELS[OBLIGATION_AKTUALIZACE_ZP],
    OBLIGATION_AKTUALIZACE_ZAMESTNANEC: OBLIGATION_LABELS[
        OBLIGATION_AKTUALIZACE_ZAMESTNANEC
    ],
    KLIC_AKTUALIZACE_RODINA: NAZEV_AKTUALIZACE_RODINA,
    OBLIGATION_AKTUALIZACE_OO: OBLIGATION_LABELS[OBLIGATION_AKTUALIZACE_OO],
    OBLIGATION_AKTUALIZACE_POLICIE: OBLIGATION_LABELS[OBLIGATION_AKTUALIZACE_POLICIE],
    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU: OBLIGATION_LABELS[
        OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU
    ],
}


def relevantni_klice_aktualizace(accident) -> list[str]:
    """Povinnosti aktualizace již odeslaného záznamu. Délka ani konec DPN nerozhodují."""
    if is_cizi_zamestnanec_na_nasem_pracovisti(accident):
        return []
    klice = [
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
        OBLIGATION_AKTUALIZACE_ZP,
    ]
    if is_fatal_accident(accident):
        klice.append(KLIC_AKTUALIZACE_RODINA)
    else:
        klice.append(OBLIGATION_AKTUALIZACE_ZAMESTNANEC)
    if employer_union_organization_active() or employer_bozp_representative_active():
        klice.append(OBLIGATION_AKTUALIZACE_OO)
    if requires_police_obligation(accident):
        klice.append(OBLIGATION_AKTUALIZACE_POLICIE)
    klice.append(OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU)
    return klice


def _udaje_urazu(session: Session, accident_id: int):
    row = session.execute(
        select(
            Accident.druh_urazu,
            Accident.podezreni_trestny_cin,
            Accident.dalsi_zamestnavatel_typ,
        ).where(Accident.id == accident_id)
    ).one()
    return SimpleNamespace(
        druh_urazu=row.druh_urazu,
        podezreni_trestny_cin=row.podezreni_trestny_cin,
        dalsi_zamestnavatel_typ=row.dalsi_zamestnavatel_typ,
    )


def _je_splneno(row) -> bool:
    return row_is_done(
        {
            "predano": bool(row.predano),
            "kompletni": bool(row.kompletni),
            "datum": row.datum or "",
        }
    )


def _portal_odeslan(session: Session, version_id: int) -> bool:
    row = _povinnost_klice(session, version_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
    return row is not None and _je_splneno(row)


def _povinnost_klice(
    session: Session,
    version_id: int,
    klic: str,
) -> AccidentRecordObligation | None:
    return session.scalar(
        select(AccidentRecordObligation).where(
            AccidentRecordObligation.version_id == int(version_id),
            AccidentRecordObligation.klic == klic,
        )
    )


def _den_zalozeni(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return parse_saved_date(value)


def _zaklad_odeslani(verze: AccidentRecordVersion) -> date | None:
    if verze.datum_zjisteni is not None:
        return verze.datum_zjisteni
    return _den_zalozeni(verze.zalozeno)


def _zapsat_lhutu(row: AccidentRecordObligation, navrh: date, *, zkracovat: bool) -> None:
    ulozena = parse_saved_date(row.lhuta)
    if ulozena is None:
        row.lhuta = navrh.isoformat()
        return
    if zkracovat and navrh < ulozena:
        row.lhuta = navrh.isoformat()


def _termin_lze_stanovit(verze: AccidentRecordVersion) -> bool:
    return (
        not verze.vznik_migraci
        and verze.druh == DRUH_AKTUALIZACE
        and verze.stav not in {STAV_ZRUSENA, STAV_PRESUNUTA}
    )


def _nastav_termin_odeslani(
    session: Session,
    verze: AccidentRecordVersion,
    *,
    zkracovat: bool,
) -> None:
    """Termín portálu. Další důvod ho neprodlouží; doplněné zjištění ho smí zkrátit."""
    if not _termin_lze_stanovit(verze):
        return
    portal = _povinnost_klice(
        session,
        int(verze.id),
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    )
    if portal is None or not portal.ovlivnuje_splneni or _je_splneno(portal):
        return
    zaklad = _zaklad_odeslani(verze)
    if zaklad is None:
        return
    _zapsat_lhutu(portal, add_czech_workdays(zaklad, 1), zkracovat=zkracovat)


def _nastav_navazujici_terminy(session: Session, verze: AccidentRecordVersion) -> None:
    """Podpisy až z data portálu, předání až z data podpisů. Společná povinnost má jeden termín."""
    if not _termin_lze_stanovit(verze):
        return
    portal = _povinnost_klice(
        session,
        int(verze.id),
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    )
    podpis = _povinnost_klice(
        session,
        int(verze.id),
        KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
    )
    portal_den = parse_saved_date(portal.datum) if portal is not None else None
    if (
        podpis is not None
        and podpis.ovlivnuje_splneni
        and not _je_splneno(podpis)
        and portal_den is not None
    ):
        _zapsat_lhutu(
            podpis,
            add_czech_workdays(portal_den, 2),
            zkracovat=False,
        )
    podpis_den = parse_saved_date(podpis.datum) if podpis is not None else None
    if podpis_den is None:
        return
    predani = add_czech_workdays(podpis_den, 2)
    for klic in _KLICE_PREDANI:
        row = _povinnost_klice(session, int(verze.id), klic)
        if row is None or not row.ovlivnuje_splneni or _je_splneno(row):
            continue
        _zapsat_lhutu(row, predani, zkracovat=False)


def _odvodit_stav(session: Session, verze: AccidentRecordVersion) -> None:
    """Neodeslána, Odeslána a Splněna. Zrušenou, přesunutou a referenci nemění."""
    if (
        verze.druh != DRUH_AKTUALIZACE
        or verze.poradi == PORADI_PRVOTNIHO_ZAZNAMU
        or verze.stav in {STAV_ZRUSENA, STAV_PRESUNUTA}
    ):
        return
    rows = list(
        session.scalars(
            select(AccidentRecordObligation).where(
                AccidentRecordObligation.version_id == int(verze.id)
            )
        ).all()
    )
    portal = next(
        (row for row in rows if row.klic == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL),
        None,
    )
    if portal is None or not _je_splneno(portal):
        novy = STAV_NEODESLANA
    else:
        relevantni = [row for row in rows if row.ovlivnuje_splneni]
        novy = (
            STAV_SPLNENA
            if all(_je_povinnost_splnena(session, row) for row in relevantni)
            else STAV_ODESLANA
        )
    if verze.stav != novy:
        verze.stav = novy


def _je_povinnost_splnena(session: Session, row: AccidentRecordObligation) -> bool:
    splneno, _castecne = _vyhodnoceni_splneni(session, row)
    return splneno


def _vyhodnoceni_splneni(
    session: Session,
    row: AccidentRecordObligation,
) -> tuple[bool, bool]:
    if row.klic == OBLIGATION_AKTUALIZACE_OO:
        prijemci = _prijemci(session, int(row.id))
        if prijemci:
            relevantni = [item for item in prijemci if item.ovlivnuje_splneni]
            hotove = [item for item in relevantni if _je_splneno(item)]
            splneno = bool(relevantni) and len(hotove) == len(relevantni)
            castecne = bool(hotove) and len(hotove) < len(relevantni)
            return splneno, castecne
    return _je_splneno(row), False


def _prijemci(session: Session, obligation_id: int) -> list[AccidentRecordObligationRecipient]:
    return list(
        session.scalars(
            select(AccidentRecordObligationRecipient)
            .where(AccidentRecordObligationRecipient.obligation_id == obligation_id)
            .order_by(AccidentRecordObligationRecipient.prijemce)
        ).all()
    )


def _sladit_prijemce(
    session: Session,
    povinnost: AccidentRecordObligation,
    ma_byt: bool,
) -> None:
    aktivni: set[str] = set()
    if ma_byt and employer_union_organization_active():
        aktivni.add(PRIJEMCE_ODBOROVA_ORGANIZACE)
    if ma_byt and employer_bozp_representative_active():
        aktivni.add(PRIJEMCE_ZASTUPCE_BOZP)
    ulozene = {row.prijemce: row for row in _prijemci(session, int(povinnost.id))}
    for kod in PRIJEMCI_SPOLECNE_POVINNOSTI:
        row = ulozene.get(kod)
        if kod in aktivni:
            if row is None:
                session.add(
                    AccidentRecordObligationRecipient(
                        obligation_id=int(povinnost.id),
                        prijemce=kod,
                        ovlivnuje_splneni=1,
                        predano=False,
                        kompletni=False,
                        datum="",
                        cas="",
                        zpusob="",
                        upresneni="",
                    )
                )
            else:
                row.ovlivnuje_splneni = 1
        elif row is not None:
            row.ovlivnuje_splneni = 0
    session.flush()


def _poradi_evidence(klic: str, prijemce: str) -> tuple[int, int, str]:
    """Portál dřív než podpisy, podpisy dřív než předání. Příjemce až po své povinnosti."""
    zaklad = {
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL: 0,
        KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM: 1,
    }.get(klic, 2)
    return (zaklad, 1 if prijemce else 0, prijemce)


def _pole_evidence(polozka: dict) -> dict:
    return {
        name: polozka[name]
        for name in ("predano", "kompletni", "lhuta", "datum", "cas", "zpusob", "upresneni")
        if name in polozka
    }


_NAZVY_PREDANI = {
    OBLIGATION_AKTUALIZACE_ZP: "zdravotní pojišťovně",
    OBLIGATION_AKTUALIZACE_ZAMESTNANEC: "postiženému zaměstnanci",
    KLIC_AKTUALIZACE_RODINA: "rodině",
    OBLIGATION_AKTUALIZACE_POLICIE: "Policii ČR",
    OBLIGATION_AKTUALIZACE_OO: "odborové organizaci",
}
_NAZVY_PRIJEMCU_PREDANI = {
    PRIJEMCE_ODBOROVA_ORGANIZACE: "odborové organizaci",
    PRIJEMCE_ZASTUPCE_BOZP: "zástupci zaměstnanců pro BOZP",
}


def _den_splneni(value) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    den = parse_saved_date(text)
    if den is None:
        raise VerzeZaznamuChyba(CHYBA_DATUM_SPLNENI)
    return den


def _otisk_datumu(session: Session, version_id: int) -> tuple:
    """Surová data před zápisem. Shoda znamená, že se chronologie neměnila."""
    verze = session.get(AccidentRecordVersion, int(version_id))
    zjisteni = ""
    if verze is not None and verze.datum_zjisteni is not None:
        zjisteni = verze.datum_zjisteni.isoformat()
    casti = [("zjisteni", "", zjisteni)]
    rows = session.scalars(
        select(AccidentRecordObligation)
        .where(AccidentRecordObligation.version_id == int(version_id))
        .order_by(AccidentRecordObligation.klic)
    ).all()
    for row in rows:
        casti.append((row.klic, "", row.datum or ""))
        for prijemce in _prijemci(session, int(row.id)):
            casti.append((row.klic, prijemce.prijemce, prijemce.datum or ""))
    return tuple(casti)


def _overit_chronologii_po_zapisu(session: Session, version_id: int, puvodni: tuple) -> None:
    verze = session.get(AccidentRecordVersion, int(version_id))
    if verze is None or verze.druh != DRUH_AKTUALIZACE:
        return
    if verze.vznik_migraci and _otisk_datumu(session, int(version_id)) == puvodni:
        return
    _overit_chronologii_plneni(session, verze)


def _overit_chronologii_plneni(session: Session, verze: AccidentRecordVersion) -> None:
    """Návaznost skutečných úkonů. Technické založení v aplikaci není hranice."""
    rows = list(
        session.scalars(
            select(AccidentRecordObligation).where(
                AccidentRecordObligation.version_id == int(verze.id)
            )
        ).all()
    )
    portal = next(
        (row for row in rows if row.klic == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL),
        None,
    )
    podpis = next(
        (row for row in rows if row.klic == KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM),
        None,
    )
    portal_den = _den_splneni(portal.datum) if portal is not None else None
    podpis_den = _den_splneni(podpis.datum) if podpis is not None else None
    if (
        verze.datum_zjisteni is not None
        and portal_den is not None
        and portal_den < verze.datum_zjisteni
    ):
        raise VerzeZaznamuChyba(CHYBA_ODESLANI_PRED_ZJISTENIM)
    if portal_den is not None and podpis_den is not None and podpis_den < portal_den:
        raise VerzeZaznamuChyba(CHYBA_PODPIS_PRED_ODESLANIM)
    for klic in _KLICE_PREDANI:
        row = next((item for item in rows if item.klic == klic), None)
        if row is None:
            continue
        prijemci = _prijemci(session, int(row.id))
        if klic == OBLIGATION_AKTUALIZACE_OO and prijemci:
            for prijemce in prijemci:
                _overit_predani(
                    _den_splneni(prijemce.datum),
                    podpis_den,
                    _NAZVY_PRIJEMCU_PREDANI.get(prijemce.prijemce, prijemce.prijemce),
                )
            continue
        _overit_predani(
            _den_splneni(row.datum),
            podpis_den,
            _NAZVY_PREDANI.get(klic, "příjemci"),
        )
    dnes = datetime.now().date()
    for den in (portal_den, podpis_den):
        _overit_ze_neni_v_budoucnosti(den, dnes)
    for klic in _KLICE_PREDANI:
        row = next((item for item in rows if item.klic == klic), None)
        if row is None:
            continue
        prijemci = _prijemci(session, int(row.id))
        if klic == OBLIGATION_AKTUALIZACE_OO and prijemci:
            for prijemce in prijemci:
                _overit_ze_neni_v_budoucnosti(_den_splneni(prijemce.datum), dnes)
            continue
        _overit_ze_neni_v_budoucnosti(_den_splneni(row.datum), dnes)
    pojistovna = next(
        (
            item
            for item in rows
            if item.klic == OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU
        ),
        None,
    )
    if pojistovna is not None:
        _overit_ze_neni_v_budoucnosti(_den_splneni(pojistovna.datum), dnes)


def _overit_predani(den: date | None, podpis: date | None, komu: str) -> None:
    if den is None or podpis is None or den >= podpis:
        return
    raise VerzeZaznamuChyba(
        CHYBA_PREDANI_PRED_PODPISEM.replace("záznamu", f"záznamu {komu}", 1)
    )


def _overit_ze_neni_v_budoucnosti(den: date | None, dnes: date) -> None:
    if den is not None and den > dnes:
        raise VerzeZaznamuChyba(CHYBA_DATUM_BUDOUCNOST)


def _zapsat_splneni(session: Session, obligation_id: int, **fields) -> PovinnostVerze:
    row = session.get(AccidentRecordObligation, int(obligation_id))
    if row is None:
        raise VerzeZaznamuChyba(CHYBA_POVINNOST)
    _odmitnout_zmenu_zrusene(session.get(AccidentRecordVersion, int(row.version_id)))
    if row.klic == OBLIGATION_AKTUALIZACE_OO and _prijemci(session, int(row.id)):
        raise VerzeZaznamuChyba(CHYBA_SPOLECNA_POVINNOST)
    _doplnit_udaje(row, **fields)
    verze = session.get(AccidentRecordVersion, int(row.version_id))
    if verze is not None:
        _nastav_navazujici_terminy(session, verze)
        _odvodit_stav(session, verze)
    session.flush()
    return _povinnost_z(session, row)


def _zapsat_predani(
    session: Session,
    obligation_id: int,
    prijemce: str,
    **fields,
) -> PredaniPrijemce:
    povinnost = session.get(AccidentRecordObligation, int(obligation_id))
    if povinnost is None or povinnost.klic != OBLIGATION_AKTUALIZACE_OO:
        raise VerzeZaznamuChyba(CHYBA_PRIJEMCE)
    _odmitnout_zmenu_zrusene(
        session.get(AccidentRecordVersion, int(povinnost.version_id))
    )
    row = session.scalar(
        select(AccidentRecordObligationRecipient).where(
            AccidentRecordObligationRecipient.obligation_id == int(povinnost.id),
            AccidentRecordObligationRecipient.prijemce == prijemce,
        )
    )
    if row is None:
        raise VerzeZaznamuChyba(CHYBA_PRIJEMCE)
    _doplnit_udaje(row, **fields)
    verze = session.get(AccidentRecordVersion, int(povinnost.version_id))
    if verze is not None:
        _odvodit_stav(session, verze)
    session.flush()
    return _prijemce_z(row)


def _doplnit_udaje(row, **fields) -> None:
    if getattr(row, "klic", "") == OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU:
        fields = {name: value for name, value in fields.items() if name != "lhuta"}
        row.lhuta = ""
    for name, value in fields.items():
        if isinstance(value, _Nezadano):
            continue
        if name in {"predano", "kompletni"}:
            setattr(row, name, bool(value))
        else:
            setattr(row, name, str(value or "").strip())


def _prijemce_z(row: AccidentRecordObligationRecipient) -> PredaniPrijemce:
    return PredaniPrijemce(
        id=int(row.id),
        obligation_id=int(row.obligation_id),
        prijemce=row.prijemce,
        ovlivnuje_splneni=bool(row.ovlivnuje_splneni),
        predano=bool(row.predano),
        kompletni=bool(row.kompletni),
        datum=row.datum or "",
        cas=row.cas or "",
        zpusob=row.zpusob or "",
        upresneni=row.upresneni or "",
        splneno=_je_splneno(row),
    )


def _povinnost_z(session: Session, row: AccidentRecordObligation) -> PovinnostVerze:
    prijemci = tuple(_prijemce_z(item) for item in _prijemci(session, int(row.id)))
    splneno, castecne = _vyhodnoceni_splneni(session, row)
    return PovinnostVerze(
        id=int(row.id),
        version_id=int(row.version_id),
        klic=row.klic,
        nazev=row.nazev or "",
        ovlivnuje_splneni=bool(row.ovlivnuje_splneni),
        predano=bool(row.predano),
        kompletni=bool(row.kompletni),
        lhuta=row.lhuta or "",
        datum=row.datum or "",
        cas=row.cas or "",
        zpusob=row.zpusob or "",
        upresneni=row.upresneni or "",
        splneno=splneno,
        castecne_splneno=castecne,
        prijemci=prijemci,
    )


accident_record_version_service = AccidentRecordVersionService()
