"""Záložka Nastavení modulu Statistiky a přehledy."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtWidgets import QTabWidget, QVBoxLayout, QWidget

from moduly.statistiky.ui.pripravena_zalozka import PripravenaZalozka
from moduly.statistiky.ui.statisticke_vstupy import StatistickeVstupyPanel

ZALOZKY_NASTAVENI = (
    "Statistické vstupy",
    "Metodické profily",
    "Roční cíle",
    "Statistické kategorie",
    "Historická evidence",
)


class NastaveniStatistikPanel(QWidget):
    def __init__(
        self,
        dnes: date,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        self.vstupy = StatistickeVstupyPanel(dnes, po_ulozeni=po_ulozeni)
        self.tabs.addTab(self.vstupy, ZALOZKY_NASTAVENI[0])
        for nazev in ZALOZKY_NASTAVENI[1:]:
            self.tabs.addTab(PripravenaZalozka(nazev), nazev)
        layout.addWidget(self.tabs)
        self._prijata = self.tabs.currentIndex()
        self.tabs.currentChanged.connect(self._zmena_zalozky)

    def has_unsaved_changes(self) -> bool:
        return self.vstupy.has_unsaved_changes()

    def confirm_leave(self) -> bool:
        return self.vstupy.confirm_leave()

    def nacist(self) -> None:
        if not self.vstupy.has_unsaved_changes():
            self.vstupy.nacist()

    def _zmena_zalozky(self, index: int) -> None:
        if self._prijata == 0 and index != 0 and not self.vstupy.confirm_leave():
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(0)
            self.tabs.blockSignals(False)
            return
        self._prijata = index
