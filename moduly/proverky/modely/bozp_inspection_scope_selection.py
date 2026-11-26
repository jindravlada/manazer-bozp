"""Upravitelný výběr oblastí a podoblastí naplánované prověrky."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base


class BozpInspectionScopeSelection(Base):
    """Rozsah kontroly před jeho uzamčením do snímku metodiky."""

    __tablename__ = "bozp_inspection_scope_selections"
    __table_args__ = (
        UniqueConstraint(
            "inspection_id",
            name="uq_bozp_inspection_scope_selection_inspection",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    inspection_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
