from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base


class ResponsibilityRole(Base):
    """Číselník odpovědných funkcí / rolí pro procesní požadavky."""

    __tablename__ = "responsibility_roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    # Volitelné CZ-ISCO z číselníku Knihy úrazů. Role bez tohoto údaje
    # zůstává plnohodnotně použitelná. Změna se sama nepropíše k zaměstnancům.
    cz_isco_kod: Mapped[str | None] = mapped_column(String(50), nullable=True)
    cz_isco_nazev: Mapped[str | None] = mapped_column(String(250), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    @property
    def cz_isco_display(self) -> str:
        kod = (self.cz_isco_kod or "").strip()
        nazev = (self.cz_isco_nazev or "").strip()
        if kod and nazev:
            return f"{kod} – {nazev}"
        return kod or nazev
