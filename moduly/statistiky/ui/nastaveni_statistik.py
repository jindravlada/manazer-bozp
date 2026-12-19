"""Záložka Nastavení modulu Statistiky a přehledy."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from moduly.statistiky.ui.historicka_evidence import HistorickaEvidencePanel
from moduly.statistiky.ui.metodicke_profily import MetodickeProfilyPanel
from moduly.statistiky.ui.rocni_cile import RocniCilePanel
from moduly.statistiky.ui.statisticke_kategorie import StatistickeKategoriePanel
from moduly.statistiky.ui.statisticke_vstupy import StatistickeVstupyPanel
from moduly.statistiky.ui.zalozky_aktualni import ZalozkyAktualniStranky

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
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = ZalozkyAktualniStranky(omezovat_vysku=False)
        self.tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.tabs.setUsesScrollButtons(True)
        self.vstupy = StatistickeVstupyPanel(dnes, po_ulozeni=po_ulozeni)
        self.profily = MetodickeProfilyPanel(po_ulozeni=po_ulozeni)
        self.cile = RocniCilePanel(dnes, po_ulozeni=po_ulozeni)
        self.kategorie = StatistickeKategoriePanel(po_ulozeni=po_ulozeni)
        self.historie = HistorickaEvidencePanel(dnes, po_ulozeni=po_ulozeni)
        self._panely = (
            self.vstupy,
            self.profily,
            self.cile,
            self.kategorie,
            self.historie,
        )
        for panel, nazev in zip(self._panely, ZALOZKY_NASTAVENI, strict=True):
            self.tabs.addTab(panel, nazev)
        layout.addWidget(self.tabs, 1)
        self._prijata = self.tabs.currentIndex()
        self.tabs.currentChanged.connect(self._zmena_zalozky)

    def has_unsaved_changes(self) -> bool:
        return any(panel.has_unsaved_changes() for panel in self._panely)

    def confirm_leave(self) -> bool:
        for panel in self._panely:
            if not panel.confirm_leave():
                return False
        return True

    def nacist(self) -> None:
        for panel in self._panely:
            if not panel.has_unsaved_changes():
                panel.nacist()

    def _zmena_zalozky(self, index: int) -> None:
        predchozi = self._panely[self._prijata]
        if index != self._prijata and not predchozi.confirm_leave():
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(self._prijata)
            self.tabs.blockSignals(False)
            return
        self._prijata = index
