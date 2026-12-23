"""Historická evidence pracovních úrazů.

Tabulky jsou oddělené od Knihy úrazů. Nemají jméno, osobní číslo, datum
narození ani kontaktní údaje. Chybějící hodnota zůstává prázdná a nula
se nedoplňuje. Datum úrazu se ukládá jen tehdy, když je skutečně známé.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base
from moduly.statistiky.jadro.nemoci import STAV_NEZJISTENO


class HistorickaImportniDavka(Base):
    __tablename__ = "historicke_importni_davky"
    __table_args__ = (
        CheckConstraint("length(trim(oznaceni)) > 0", name="ck_historicke_davky_oznaceni"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    oznaceni: Mapped[str] = mapped_column(String(200), nullable=False)
    zalozeno: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    otisk: Mapped[str | None] = mapped_column(String(64), nullable=True)
    format_verze: Mapped[str | None] = mapped_column(String(20), nullable=True)


class HistorickyPracovniUraz(Base):
    __tablename__ = "historicke_pracovni_urazy"
    __table_args__ = (
        CheckConstraint("rok_vzniku >= 1 AND rok_vzniku <= 9999", name="ck_historicke_urazy_rok"),
        CheckConstraint(
            "mesic_vzniku IS NULL OR (mesic_vzniku >= 1 AND mesic_vzniku <= 12)",
            name="ck_historicke_urazy_mesic",
        ),
        CheckConstraint(
            "znama_delka_dpn IS NULL OR znama_delka_dpn >= 0",
            name="ck_historicke_urazy_delka_dpn",
        ),
        CheckConstraint(
            "vek_let IS NULL OR vek_let >= 0",
            name="ck_historicke_urazy_vek",
        ),
        CheckConstraint(
            "delka_zamestnani_mesice IS NULL OR delka_zamestnani_mesice >= 0",
            name="ck_historicke_urazy_delka_zamestnani",
        ),
        CheckConstraint(
            "celkovy_pocet_zranenych IS NULL OR celkovy_pocet_zranenych >= 0",
            name="ck_historicke_urazy_zraneni",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    davka_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("historicke_importni_davky.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rok_vzniku: Mapped[int] = mapped_column(Integer, nullable=False)
    mesic_vzniku: Mapped[int | None] = mapped_column(Integer, nullable=True)
    datum_vzniku: Mapped[date | None] = mapped_column(Date, nullable=True)
    druh_urazu: Mapped[str | None] = mapped_column(String(250), nullable=True)
    dpn_stav: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=STAV_NEZJISTENO,
        server_default=STAV_NEZJISTENO,
    )
    dpn_od: Mapped[date | None] = mapped_column(Date, nullable=True)
    dpn_do: Mapped[date | None] = mapped_column(Date, nullable=True)
    znama_delka_dpn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dpn_delsi_nez_3: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=STAV_NEZJISTENO,
        server_default=STAV_NEZJISTENO,
    )
    stav_hospitalizace: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=STAV_NEZJISTENO,
        server_default=STAV_NEZJISTENO,
    )
    zsu_stav: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=STAV_NEZJISTENO,
        server_default=STAV_NEZJISTENO,
    )
    zsu_datum: Mapped[date | None] = mapped_column(Date, nullable=True)
    umrti_stav: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=STAV_NEZJISTENO,
        server_default=STAV_NEZJISTENO,
    )
    umrti_datum: Mapped[date | None] = mapped_column(Date, nullable=True)
    pracoviste: Mapped[str | None] = mapped_column(String(250), nullable=True)
    charakteristika_pracoviste: Mapped[str | None] = mapped_column(Text, nullable=True)
    okres_pracoviste: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ekonomicka_cinnost_pracoviste: Mapped[str | None] = mapped_column(String(250), nullable=True)
    uraz_pracoviste_zamestnavatele: Mapped[str | None] = mapped_column(String(20), nullable=True)
    druh_vykonavane_prace: Mapped[str | None] = mapped_column(String(250), nullable=True)
    cz_isco_kod: Mapped[str | None] = mapped_column(String(50), nullable=True)
    cz_isco_nazev: Mapped[str | None] = mapped_column(String(250), nullable=True)
    pohlavi: Mapped[str | None] = mapped_column(String(20), nullable=True)
    statni_obcanstvi: Mapped[str | None] = mapped_column(String(100), nullable=True)
    vztah_k_zamestnavateli: Mapped[str | None] = mapped_column(String(250), nullable=True)
    druh_zraneni: Mapped[str | None] = mapped_column(Text, nullable=True)
    zranena_cast_tela: Mapped[str | None] = mapped_column(Text, nullable=True)
    cinnost_pri_urazu: Mapped[str | None] = mapped_column(String(250), nullable=True)
    zdroj_urazu: Mapped[str | None] = mapped_column(Text, nullable=True)
    pricina_urazu: Mapped[str | None] = mapped_column(Text, nullable=True)
    klasifikace_zdroju: Mapped[str | None] = mapped_column(String(200), nullable=True)
    klasifikace_pricin: Mapped[str | None] = mapped_column(String(200), nullable=True)
    hromadny_uraz: Mapped[str | None] = mapped_column(String(20), nullable=True)
    celkovy_pocet_zranenych: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vek_let: Mapped[int | None] = mapped_column(Integer, nullable=True)
    delka_zamestnani_mesice: Mapped[int | None] = mapped_column(Integer, nullable=True)
    doba_od_zacatku_smeny: Mapped[str | None] = mapped_column(String(10), nullable=True)
    cas_urazu: Mapped[str | None] = mapped_column(String(10), nullable=True)
    misto_urazu: Mapped[str | None] = mapped_column(Text, nullable=True)


class HistorickeDpnObdobi(Base):
    __tablename__ = "historicke_uraz_dpn_obdobi"
    __table_args__ = (
        CheckConstraint("poradi >= 1", name="ck_historicke_dpn_poradi"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    uraz_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("historicke_pracovni_urazy.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)
    zahajeni: Mapped[date | None] = mapped_column(Date, nullable=True)
    ukonceni: Mapped[date | None] = mapped_column(Date, nullable=True)


class HistorickaHospitalizace(Base):
    __tablename__ = "historicke_uraz_hospitalizace"
    __table_args__ = (
        CheckConstraint("poradi >= 1", name="ck_historicke_hospitalizace_poradi"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    uraz_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("historicke_pracovni_urazy.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)
    zahajeni: Mapped[date | None] = mapped_column(Date, nullable=True)
    ukonceni: Mapped[date | None] = mapped_column(Date, nullable=True)


class HistorickySouhrnnyUdaj(Base):
    __tablename__ = "historicke_souhrnne_udaje"
    __table_args__ = (
        CheckConstraint("rok >= 1 AND rok <= 9999", name="ck_historicke_souhrny_rok"),
        CheckConstraint(
            "mesic IS NULL OR (mesic >= 1 AND mesic <= 12)",
            name="ck_historicke_souhrny_mesic",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    davka_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("historicke_importni_davky.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rok: Mapped[int] = mapped_column(Integer, nullable=False)
    mesic: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_celkem: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_bez_dpn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_s_dpn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_dpn_delsi_nez_3: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_zavaznych: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_smrtelnych: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_zsu: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_umrti: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dny_dpn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dny_hospitalizace: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prumerna_delka_ukoncene_dpn: Mapped[str | None] = mapped_column(String(32), nullable=True)
    klasifikace_zdroju: Mapped[str | None] = mapped_column(String(200), nullable=True)
    klasifikace_pricin: Mapped[str | None] = mapped_column(String(200), nullable=True)


class HistorickaUplnostEvidence(Base):
    """Výslovné potvrzení úplnosti historické evidence za období.

    Potvrzení je nezávislé na importní dávce. Nevytváří nulové souhrny
    a nenahrazuje statistické vstupy.
    """

    __tablename__ = "historicka_uplnost_evidence"
    __table_args__ = (
        CheckConstraint("obdobi_od <= obdobi_do", name="ck_historicka_uplnost_obdobi"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    obdobi_od: Mapped[date] = mapped_column(Date, nullable=False)
    obdobi_do: Mapped[date] = mapped_column(Date, nullable=False)
    potvrzeno_dne: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    poznamka: Mapped[str | None] = mapped_column(Text, nullable=True)


class HistorickyStatistickyVstup(Base):
    __tablename__ = "historicke_statisticke_vstupy"
    __table_args__ = (
        CheckConstraint("rok >= 1 AND rok <= 9999", name="ck_historicke_vstupy_rok"),
        CheckConstraint(
            "mesic IS NULL OR (mesic >= 1 AND mesic <= 12)",
            name="ck_historicke_vstupy_mesic",
        ),
        CheckConstraint(
            "odpracovane_hodiny IS NULL OR odpracovane_hodiny >= 0",
            name="ck_historicke_vstupy_hodiny",
        ),
        CheckConstraint(
            "prumerny_pocet_zamestnancu IS NOT NULL OR odpracovane_hodiny IS NOT NULL",
            name="ck_historicke_vstupy_udaj",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    davka_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("historicke_importni_davky.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rok: Mapped[int] = mapped_column(Integer, nullable=False)
    mesic: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prumerny_pocet_zamestnancu: Mapped[str | None] = mapped_column(String(32), nullable=True)
    odpracovane_hodiny: Mapped[int | None] = mapped_column(Integer, nullable=True)
