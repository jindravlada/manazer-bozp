"""Karta novinek na pracovní ploše. Jen čte místní přehledy."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSizePolicy

from core.dashboard.widget_base import DashboardCard
from moduly.novinky_bozp.constants import FICTIONAL_LABEL
from moduly.novinky_bozp.sluzby.plan import (
    automaticka_kontrola_povolena,
    prestan_sledovat,
    prestan_sledovat_obsah,
    sledovat_automatickou_kontrolu,
    sledovat_obsah,
)
from moduly.novinky_bozp.sluzby.prijem import je_fiktivni_prehled, nacti_prehledy, prectene_tydny

EMPTY_AVAILABLE = "Zatím není dostupný žádný přehled."
EMPTY_DISABLED = "Automatická kontrola je vypnutá."


def _vychozi_uloziste() -> Path:
    from core.services.storage_service import storage_service

    return storage_service.base / "novinky"


class NovinkyDashboardCard(DashboardCard):
    def __init__(self, open_callback=None, *, uloziste: Path | None = None):
        super().__init__("Novinky BOZP", "—", "")
        self.setObjectName("novinky-dashboard-karta")
        self._open_callback = open_callback
        self._uloziste = Path(uloziste) if uloziste is not None else _vychozi_uloziste()
        self.setFixedHeight(100)
        self.setMinimumWidth(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.title_label.setObjectName("NovinkyCardTitle")
        self.title_label.setStyleSheet(
            "font-size: 18px; font-weight: 700; color: #174a8b;"
        )
        self.value_label.setMinimumWidth(0)
        self.value_label.setStyleSheet("font-size: 20px; font-weight: 800; color: #174a8b;")
        for label in (self.title_label, self.value_label, self.subtitle_label):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        sledovat_automatickou_kontrolu(self._po_nastaveni)
        sledovat_obsah(self.refresh)
        self.destroyed.connect(self._odhlasit)
        self.refresh()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and callable(self._open_callback):
            self._open_callback()
        super().mouseReleaseEvent(event)

    def refresh(self) -> None:
        try:
            prehledy = nacti_prehledy(self._uloziste)
            prectene = prectene_tydny(self._uloziste)
            povoleno = automaticka_kontrola_povolena(self._uloziste)
        except Exception:
            self.set_value("—", EMPTY_AVAILABLE)
            return
        if not prehledy:
            self.set_value("—", EMPTY_AVAILABLE if povoleno else EMPTY_DISABLED)
            return
        latest = prehledy[0]
        unread = sum(1 for item in prehledy if item.week_id not in prectene)
        subtitle = _neprectene(unread)
        if je_fiktivni_prehled(latest):
            subtitle = f"{FICTIONAL_LABEL}, {subtitle}"
        issued = date.fromisoformat(latest.issued_at).strftime("%d.%m.%Y")
        self.set_value(issued, subtitle)

    def _po_nastaveni(self, _povoleno: bool) -> None:
        self.refresh()

    def _odhlasit(self, *_args) -> None:
        prestan_sledovat(self._po_nastaveni)
        prestan_sledovat_obsah(self.refresh)


def _neprectene(count: int) -> str:
    if count <= 0:
        return "všechny týdny jsou přečtené"
    if count == 1:
        return "1 nepřečtený týden"
    if count < 5:
        return f"{count} nepřečtené týdny"
    return f"{count} nepřečtených týdnů"
