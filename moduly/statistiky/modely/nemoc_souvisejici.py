"""Anonymní evidence nemocí souvisejících s prací.

Tabulky nemají jméno, osobní číslo, diagnózu, zdravotnickou dokumentaci
ani výši odškodnění a nemají vazbu na Knihu úrazů. Délka DPN se neukládá.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base
from moduly.statistiky.jadro.nemoci import STAV_NEZJISTENO


class NemocSouvisejiciSPraci(Base):
    __tablename__ = "nemoci_souvisejici_s_praci"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    datum_uznani: Mapped[date] = mapped_column(Date, nullable=False)
    dpn_stav: Mapped[str] = mapped_column(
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


class NemocDpnObdobi(Base):
    __tablename__ = "nemoc_dpn_obdobi"
    __table_args__ = (
        UniqueConstraint(
            "nemoc_id",
            "poradi",
            name="uq_nemoc_dpn_obdobi_poradi",
        ),
        CheckConstraint("poradi >= 1", name="ck_nemoc_dpn_obdobi_poradi"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nemoc_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("nemoci_souvisejici_s_praci.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)
    zahajeni: Mapped[date] = mapped_column(Date, nullable=False)
    ukonceni: Mapped[date | None] = mapped_column(Date, nullable=True)
