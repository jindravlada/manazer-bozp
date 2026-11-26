"""Neměnný snímek metodiky přiřazený jedné prověrce BOZP."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base


class BozpInspectionMethodologySnapshot(Base):
    """Úplný strom oblastí, podoblastí a otázek platný pro jednu prověrku."""

    __tablename__ = "bozp_inspection_methodology_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "inspection_id",
            name="uq_bozp_inspection_methodology_snapshot_inspection",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    inspection_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="", nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
