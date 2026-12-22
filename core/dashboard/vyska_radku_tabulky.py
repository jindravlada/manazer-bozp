"""Výška řádků tabulky podle zalomeného textu a skutečné šířky sloupce."""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QTableWidget


class VyskaRadkuTabulky(QObject):
    """Přepočítá řádky, až má sloupec se zalomeným textem svou šířku.

    ``resizeRowsToContents`` před rozložením použije úzký sizeHint sloupce
    a všem řádkům nastaví zbytečně velkou výšku. Signál změny šířky a
    odložené přizpůsobení po zobrazení to srovnají hned při prvním vykreslení.
    """

    def __init__(self, table: QTableWidget, sloupec: int) -> None:
        super().__init__(table)
        self._table = table
        self._sloupec = sloupec
        self._sirka = -1
        self._bezi = False
        self._odlozeno = False
        table.horizontalHeader().sectionResized.connect(self._po_zmene_sloupce)
        table.installEventFilter(self)

    def po_naplneni(self) -> None:
        self._sirka = -1
        self.prizpusobit()

    def prizpusobit(self) -> None:
        table = self._table
        if not shiboken6.isValid(self) or not shiboken6.isValid(table):
            return
        if table.rowCount() == 0:
            self._sirka = -1
            return
        if not table.isVisible():
            return
        sirka = table.columnWidth(self._sloupec)
        if sirka <= 0 or sirka == self._sirka or self._bezi:
            return
        self._bezi = True
        try:
            self._sirka = sirka
            table.resizeRowsToContents()
        finally:
            self._bezi = False

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._table and event.type() == QEvent.Type.Show:
            QTimer.singleShot(0, self, self.po_naplneni)
        return False

    def _po_zmene_sloupce(self, index: int, stara: int, nova: int) -> None:
        if index != self._sloupec or stara == nova or self._odlozeno:
            return
        # Šířka sloupce je platná až po dokončení změny rozložení.
        self._odlozeno = True
        QTimer.singleShot(0, self, self._po_odlozene_zmene)

    def _po_odlozene_zmene(self) -> None:
        self._odlozeno = False
        self.prizpusobit()
