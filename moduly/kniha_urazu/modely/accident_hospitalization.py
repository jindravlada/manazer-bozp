"""Jednotlivá období hospitalizace pracovního úrazu.

Ukládají se jen data zahájení a ukončení. Délka se neukládá a stejný
kalendářní den se při pozdějším výpočtu nesmí započítat dvakrát.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base


class AccidentHospitalization(Base):
    __tablename__ = "accident_hospitalizations"
    __table_args__ = (
        UniqueConstraint(
            "accident_id",
            "poradi",
            name="uq_accident_hospitalization_poradi",
        ),
        CheckConstraint("poradi >= 1", name="ck_accident_hospitalization_poradi"),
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
