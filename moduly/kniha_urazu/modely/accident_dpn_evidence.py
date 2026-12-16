"""Vazba budoucí evidence aktualizace záznamu a péče na konkrétní DPN.

``period_id`` prázdné znamená prvotní DPN ve sloupcích úrazu. Vyplněné
``period_id`` znamená další období z ``accident_dpn_periods``. Rozsah
odpovědnosti zaměstnavatele sem nepatří, zůstává společný pro celý úraz
v dosavadním JSON šetření. Migrace sem žádná data nepřenáší.
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, text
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


class AccidentDpnCareReturn(Base):
    """Péče, návrat a mimořádná prohlídka jedné DPN."""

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
