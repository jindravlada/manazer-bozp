"""Vazba evidence aktualizace záznamu a péče na konkrétní DPN.

``period_id`` prázdné znamená prvotní DPN ve sloupcích úrazu. Vyplněné
``period_id`` znamená další období z ``accident_dpn_periods``. Rozsah
odpovědnosti zaměstnavatele sem nepatří, zůstává společný pro celý úraz
v dosavadním JSON šetření. Migrace péče přenese jen údaje, které v JSON
opravdu jsou, a původní JSON nemění.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base


class AccidentDpnRecordUpdate(Base):
    """Jedno kolo aktualizace záznamu po ukončení konkrétní DPN."""

    __tablename__ = "accident_dpn_record_updates"
    __table_args__ = (
        CheckConstraint("poradi >= 1", name="ck_accident_dpn_record_update_poradi"),
        Index(
            "uq_accident_dpn_record_update_primary",
            "accident_id",
            "poradi",
            unique=True,
            sqlite_where=text("period_id IS NULL"),
        ),
        Index(
            "uq_accident_dpn_record_update_period",
            "period_id",
            "poradi",
            unique=True,
            sqlite_where=text("period_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    accident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accident_dpn_periods.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)


class AccidentDpnCareShared(Base):
    """Společné údaje úrazu pro předvyplnění jednotlivých návratů.

    Prázdné pole se nepovažuje za zjištěnou kategorii ani riziko.
    Individuální hodnota na návratu má přednost.
    """

    __tablename__ = "accident_dpn_care_shared"

    accident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accidents.id", ondelete="CASCADE"),
        primary_key=True,
    )
    work_category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    professional_risk: Mapped[str | None] = mapped_column(String(10), nullable=True)
    severe_consequences: Mapped[str | None] = mapped_column(String(10), nullable=True)
    unconsciousness_or_severe_harm: Mapped[str | None] = mapped_column(
        String(10), nullable=True
    )
    fitness_change_presumed: Mapped[str | None] = mapped_column(
        String(10), nullable=True
    )


class AccidentDpnCareReturn(Base):
    """Péče, návrat a mimořádná prohlídka jednoho období DPN.

    ``poradi`` 1 je aktuální návrat tohoto období. Vyplněná kategorie práce
    a profesní riziko platí jen pro tento návrat. Prázdné se předvyplní ze
    společných údajů úrazu. Prohlídka uložená u dřívějšího úseku téhož
    přerušení zůstává v historii a pozdější návrat sama nesplní.
    """

    __tablename__ = "accident_dpn_care_returns"
    __table_args__ = (
        CheckConstraint("poradi >= 1", name="ck_accident_dpn_care_return_poradi"),
        Index(
            "uq_accident_dpn_care_return_primary",
            "accident_id",
            "poradi",
            unique=True,
            sqlite_where=text("period_id IS NULL"),
        ),
        Index(
            "uq_accident_dpn_care_return_period",
            "period_id",
            "poradi",
            unique=True,
            sqlite_where=text("period_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    accident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accident_dpn_periods.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)
    return_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    return_mode: Mapped[str | None] = mapped_column(String(120), nullable=True)
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    exam_result: Mapped[str | None] = mapped_column(String(80), nullable=True)
    exam_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    professional_risk: Mapped[str | None] = mapped_column(String(10), nullable=True)


class AccidentDpnSicknessSend(Base):
    """Odeslání podkladů k nemocenskému pro jeden souvislý úsek.

    ``period_id`` prázdné u přiřazení k úseku znamená úsek začínající
    prvotní DPN. Vyplněné ``period_id`` je první období úseku, který
    prvotní DPN nezačíná. Historická evidence z původního JSON nemá
    období a sama žádný úsek nesplní. Vlastní lhůta odeslání se neukládá.
    """

    __tablename__ = "accident_dpn_sickness_sends"
    __table_args__ = (
        CheckConstraint(
            "prirazeni IN ('usek', 'historicka')",
            name="ck_accident_dpn_sickness_send_prirazeni",
        ),
        CheckConstraint(
            "prirazeni <> 'historicka' OR period_id IS NULL",
            name="ck_accident_dpn_sickness_send_historicka",
        ),
        Index(
            "uq_accident_dpn_sickness_send_primary",
            "accident_id",
            unique=True,
            sqlite_where=text("prirazeni = 'usek' AND period_id IS NULL"),
        ),
        Index(
            "uq_accident_dpn_sickness_send_period",
            "period_id",
            unique=True,
            sqlite_where=text("prirazeni = 'usek' AND period_id IS NOT NULL"),
        ),
        Index(
            "uq_accident_dpn_sickness_send_historical",
            "accident_id",
            unique=True,
            sqlite_where=text("prirazeni = 'historicka'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    accident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("accident_dpn_periods.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    prirazeni: Mapped[str] = mapped_column(String(20), nullable=False)
    predano: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    kompletni: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    datum: Mapped[date | None] = mapped_column(Date, nullable=True)
    datum_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    cas: Mapped[str | None] = mapped_column(String(80), nullable=True)
    zpusob: Mapped[str | None] = mapped_column(String(80), nullable=True)
    upresneni: Mapped[str | None] = mapped_column(Text, nullable=True)
