"""Další období DPN téhož pracovního úrazu.

Prvotní DPN zůstává jen ve sloupcích ``accidents.dpn_od`` a ``accidents.dpn_do``.
Tato tabulka ji nekopíruje. Délka období se neukládá.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base


class AccidentDpnPeriod(Base):
    __tablename__ = "accident_dpn_periods"
    __table_args__ = (
        UniqueConstraint(
            "accident_id",
            "poradi",
            name="uq_accident_dpn_period_poradi",
        ),
        CheckConstraint("poradi >= 1", name="ck_accident_dpn_period_poradi"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    accident_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("accidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)
    zahajeni: Mapped[date | None] = mapped_column(Date, nullable=True)
    ukonceni: Mapped[date | None] = mapped_column(Date, nullable=True)
