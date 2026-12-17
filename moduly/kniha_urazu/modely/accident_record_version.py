"""Verze záznamu o pracovním úrazu a její důvody a povinnosti.

Prvotní záznam má pořadí 0, aktualizace začínají od 1. Pořadí je v rámci
úrazu jedinečné a řádek verze se při existujícím úrazu nesmí smazat, takže
zrušené ani přesunuté číslo nelze použít znovu. Verze není vázaná na období
DPN. Datum zjištění a poznámka jsou nepovinné. Existující ohlašovací
povinnosti dál čte JSON šetření, dokud není přechod na tuto evidenci aktivován.

Přesun je nový řádek u cílového úrazu. U původního úrazu zůstane řádek se
stavem přesunuto a se snímkem cíle. Snímek zůstane i po smazání druhého úrazu.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base

DRUH_PRVOTNI = "prvotni"
DRUH_AKTUALIZACE = "aktualizace"
DRUHY_VERZE = (DRUH_PRVOTNI, DRUH_AKTUALIZACE)

PORADI_PRVOTNIHO_ZAZNAMU = 0

STAV_NEODESLANA = "neodeslana"
STAV_ODESLANA = "odeslana"
STAV_SPLNENA = "splnena"
STAV_ZRUSENA = "zrusena"
STAV_PRESUNUTA = "presunuta"
STAVY_VERZE = (
    STAV_NEODESLANA,
    STAV_ODESLANA,
    STAV_SPLNENA,
    STAV_ZRUSENA,
    STAV_PRESUNUTA,
)

PUVOD_DPN = "dpn"
PUVOD_DRUH_URAZU = "druh_urazu"
PUVOD_HOSPITALIZACE = "hospitalizace"
PUVOD_RUCNI = "rucni"
PUVODY_DUVODU = (
    PUVOD_DPN,
    PUVOD_DRUH_URAZU,
    PUVOD_HOSPITALIZACE,
    PUVOD_RUCNI,
)

# Krátká poznámka ke zjištění. Prázdná hodnota je platný stav.
POZNAMKA_ZJISTENI_MAX_DELKA = 200
DUVOD_ZRUSENI_MAX_DELKA = 200

# Identita jedné změny. Prázdný klíč je historický řádek bez identity.
# Stejný klíč u úrazu je opakované zpracování, jiný klíč je nová změna.
KLIC_ZMENY_MAX_DELKA = 200

# Povinnost zajištění podpisů. Není adresátem portálu ani řádkem příjemce.
KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM = "podepsany_aktualizovany_zaznam"
NAZEV_PODEPSANY_AKTUALIZOVANY_ZAZNAM = "Podepsaný aktualizovaný záznam"

# Předání aktualizovaného záznamu rodině. U smrtelného úrazu nahrazuje zaměstnance.
KLIC_AKTUALIZACE_RODINA = "aktualizace_rodina"
NAZEV_AKTUALIZACE_RODINA = (
    "Rodinní příslušníci – předání aktualizovaného záznamu o pracovním úrazu"
)

PRIJEMCE_ODBOROVA_ORGANIZACE = "odborova_organizace"
PRIJEMCE_ZASTUPCE_BOZP = "zastupce_zamestnancu_bozp"
PRIJEMCI_SPOLECNE_POVINNOSTI = (
    PRIJEMCE_ODBOROVA_ORGANIZACE,
    PRIJEMCE_ZASTUPCE_BOZP,
)


class AccidentRecordVersion(Base):
    """Prvotní záznam nebo jedna aktualizace v číselné řadě úrazu."""

    __tablename__ = "accident_record_versions"
    __table_args__ = (
        Index(
            "uq_accident_record_version_poradi",
            "accident_id",
            "poradi",
            unique=True,
        ),
        CheckConstraint(
            "(druh = 'prvotni' AND poradi = 0) "
            "OR (druh = 'aktualizace' AND poradi >= 1)",
            name="ck_accident_record_version_druh_poradi",
        ),
        CheckConstraint(
            "stav IN ('neodeslana', 'odeslana', 'splnena', 'zrusena', 'presunuta')",
            name="ck_accident_record_version_stav",
        ),
        CheckConstraint(
            "poznamka_zjisteni IS NULL OR length(poznamka_zjisteni) <= 200",
            name="ck_accident_record_version_poznamka",
        ),
        CheckConstraint(
            "vznik_migraci IN (0, 1)",
            name="ck_accident_record_version_migrace",
        ),
        CheckConstraint(
            "stav <> 'presunuta' OR ("
            "cilovy_accident_id IS NOT NULL AND cilove_poradi IS NOT NULL)",
            name="ck_accident_record_version_presun",
        ),
        CheckConstraint(
            "puvodni_poradi IS NULL OR puvodni_poradi >= 0",
            name="ck_accident_record_version_puvodni_poradi",
        ),
        CheckConstraint(
            "cilove_poradi IS NULL OR cilove_poradi >= 0",
            name="ck_accident_record_version_cilove_poradi",
        ),
        CheckConstraint(
            "("
            "stav = 'zrusena' "
            "AND datum_zruseni IS NOT NULL "
            "AND length(trim(cas_zruseni)) > 0 "
            "AND length(trim(duvod_zruseni)) > 0 "
            "AND length(duvod_zruseni) <= 200"
            ") OR ("
            "stav <> 'zrusena' "
            "AND datum_zruseni IS NULL "
            "AND cas_zruseni = '' "
            "AND duvod_zruseni = ''"
            ")",
            name="ck_accident_record_version_zruseni",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    accident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)
    druh: Mapped[str] = mapped_column(String(20), nullable=False)
    stav: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'neodeslana'"),
    )
    datum_zjisteni: Mapped[date | None] = mapped_column(Date, nullable=True)
    poznamka_zjisteni: Mapped[str] = mapped_column(
        String(POZNAMKA_ZJISTENI_MAX_DELKA),
        nullable=False,
        server_default=text("''"),
    )
    # Technický čas založení řádku aplikací. Migrace ho nechává prázdný.
    zalozeno: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    vznik_migraci: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("0"),
    )
    puvodni_verze_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    puvodni_accident_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    puvodni_poradi: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cilova_verze_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cilovy_accident_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cilove_poradi: Mapped[int | None] = mapped_column(Integer, nullable=True)
    datum_presunu: Mapped[date | None] = mapped_column(Date, nullable=True)
    cas_presunu: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="",
        server_default=text("''"),
    )
    datum_zruseni: Mapped[date | None] = mapped_column(Date, nullable=True)
    cas_zruseni: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="",
        server_default=text("''"),
    )
    duvod_zruseni: Mapped[str] = mapped_column(
        String(DUVOD_ZRUSENI_MAX_DELKA),
        nullable=False,
        default="",
        server_default=text("''"),
    )


class AccidentRecordVersionReason(Base):
    """Jeden důvod verze. Neodeslaná verze jich může mít více.

    Klíč změny patří jedné konkrétní změně v rámci úrazu. Stejný text
    důvodu může patřit jiné změně, pokud má jiný klíč.
    """

    __tablename__ = "accident_record_version_reasons"
    __table_args__ = (
        Index(
            "uq_accident_record_reason_klic",
            "version_id",
            "klic_zmeny",
            unique=True,
            sqlite_where=text("klic_zmeny <> ''"),
        ),
        CheckConstraint(
            "puvod IN ('dpn', 'druh_urazu', 'hospitalizace', 'rucni')",
            name="ck_accident_record_reason_puvod",
        ),
        CheckConstraint(
            "length(trim(duvod)) > 0",
            name="ck_accident_record_reason_duvod",
        ),
        CheckConstraint(
            "length(klic_zmeny) <= 200",
            name="ck_accident_record_reason_klic",
        ),
        CheckConstraint(
            "aktivni IN (0, 1)",
            name="ck_accident_record_reason_aktivni",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accident_record_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    puvod: Mapped[str] = mapped_column(String(20), nullable=False)
    duvod: Mapped[str] = mapped_column(Text, nullable=False)
    klic_zmeny: Mapped[str] = mapped_column(
        String(KLIC_ZMENY_MAX_DELKA),
        nullable=False,
        server_default=text("''"),
    )
    # 0 je neaktivní historický důvod. Nezakládá povinnosti a není platným důvodem.
    aktivni: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )


class AccidentRecordObligation(Base):
    """Splnění jedné povinnosti jedné verze. Stejný klíč u jiné verze je jiný řádek."""

    __tablename__ = "accident_record_obligations"
    __table_args__ = (
        Index(
            "uq_accident_record_obligation_klic",
            "version_id",
            "klic",
            unique=True,
        ),
        CheckConstraint(
            "length(trim(klic)) > 0",
            name="ck_accident_record_obligation_klic",
        ),
        CheckConstraint(
            "ovlivnuje_splneni IN (0, 1)",
            name="ck_accident_record_obligation_relevance",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accident_record_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    klic: Mapped[str] = mapped_column(String(80), nullable=False)
    nazev: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("''"),
    )
    sekce: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        server_default=text("''"),
    )
    predano: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("0"),
    )
    kompletni: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("0"),
    )
    lhuta: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        server_default=text("''"),
    )
    datum: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        server_default=text("''"),
    )
    cas: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("''"),
    )
    zpusob: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        server_default=text("''"),
    )
    upresneni: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("''"),
    )
    ovlivnuje_splneni: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )


class AccidentRecordObligationRecipient(Base):
    """Předání jednomu příjemci společné povinnosti aktualizace_oo."""

    __tablename__ = "accident_record_obligation_recipients"
    __table_args__ = (
        Index(
            "uq_accident_record_recipient_prijemce",
            "obligation_id",
            "prijemce",
            unique=True,
        ),
        CheckConstraint(
            "prijemce IN ('odborova_organizace', 'zastupce_zamestnancu_bozp')",
            name="ck_accident_record_recipient_prijemce",
        ),
        CheckConstraint(
            "ovlivnuje_splneni IN (0, 1)",
            name="ck_accident_record_recipient_relevance",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    obligation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accident_record_obligations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    prijemce: Mapped[str] = mapped_column(String(40), nullable=False)
    ovlivnuje_splneni: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    predano: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("0"),
    )
    kompletni: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("0"),
    )
    datum: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        server_default=text("''"),
    )
    cas: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("''"),
    )
    zpusob: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        server_default=text("''"),
    )
    upresneni: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("''"),
    )


# Kotva změny zůstává u zdrojového úrazu i poté, co se řádek důvodu přesune.
# Nenese znění důvodu. Otevřená drží výchozí kanonickou hodnotu a její otisk
# po dobu rozpracování.
STAV_IDENTITY_OTEVRENA = "otevrena"
STAV_IDENTITY_DRZENA = "drzena"
STAV_IDENTITY_STAZENA = "stazena"
STAVY_IDENTITY = (
    STAV_IDENTITY_OTEVRENA,
    STAV_IDENTITY_DRZENA,
    STAV_IDENTITY_STAZENA,
)


class AccidentRecordChangeIdentity(Base):
    """Identita jedné automatické změny. Není kopií řádku důvodu."""

    __tablename__ = "accident_record_change_identities"
    __table_args__ = (
        Index(
            "uq_accident_record_change_identity",
            "accident_id",
            "identita",
            unique=True,
        ),
        CheckConstraint(
            "stav IN ('otevrena', 'drzena', 'stazena')",
            name="ck_accident_record_change_identity_stav",
        ),
        CheckConstraint(
            "length(identita) = 32",
            name="ck_accident_record_change_identity_uuid",
        ),
        CheckConstraint(
            "length(otisk_vychozi) = 64 AND length(otisk_stavajici) = 64",
            name="ck_accident_record_change_identity_otisk",
        ),
        CheckConstraint(
            "length(klic_zmeny) <= 200 AND length(trim(klic_zmeny)) > 0",
            name="ck_accident_record_change_identity_klic",
        ),
        CheckConstraint(
            "poradi >= 1",
            name="ck_accident_record_change_identity_poradi",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    accident_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    slot: Mapped[str] = mapped_column(String(40), nullable=False)
    identita: Mapped[str] = mapped_column(String(32), nullable=False)
    otisk_vychozi: Mapped[str] = mapped_column(String(64), nullable=False)
    otisk_stavajici: Mapped[str] = mapped_column(String(64), nullable=False)
    klic_zmeny: Mapped[str] = mapped_column(String(KLIC_ZMENY_MAX_DELKA), nullable=False)
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)
    stav: Mapped[str] = mapped_column(String(20), nullable=False)
    # Kanonický obsah výchozí hodnoty. Znění důvodu se z něj sestavuje znovu.
    kanon_vychozi: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
        server_default=text("''"),
    )
