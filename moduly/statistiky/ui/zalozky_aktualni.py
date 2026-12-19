"""Záložky, jejichž výška sleduje aktuální stránku.

Výchozí QTabWidget drží výšku nejvyšší záložky. U statistik by tím
nastavení dědilo výšku souhrnných grafů a zbytečně nutilo rolovat.
Šířkové sizeHint se nepřepisuje: grafy hlásí šířku podle aktuální
geometrie a přepis minima by v QScrollArea rozkmital šířku stránky.
"""

from __future__ import annotations

from PySide6.QtWidgets import QTabWidget, QWidget

_BEZ_OMEZENI = 16777215


def _vyska_widgetu(widget: QWidget) -> int:
    layout = widget.layout()
    if layout is not None:
        return layout.sizeHint().height()
    return widget.sizeHint().height()


class ZalozkyAktualniStranky(QTabWidget):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        omezovat_vysku: bool = False,
    ) -> None:
        super().__init__(parent)
        self._omezovat_vysku = omezovat_vysku
        self._obnovuji = False
        self.currentChanged.connect(self._obnovit_rozmer)

    def set_omezovat_vysku(self, omezovat: bool) -> None:
        self._omezovat_vysku = omezovat
        self._obnovit_rozmer(self.currentIndex())

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._obnovit_rozmer(self.currentIndex())

    def _cilova_vyska(self) -> int:
        widget = self.currentWidget()
        if widget is None:
            return _BEZ_OMEZENI
        return _vyska_widgetu(widget) + self.tabBar().sizeHint().height() + 8

    def _obnovit_rozmer(self, _index: int) -> None:
        if self._obnovuji:
            return
        self._obnovuji = True
        try:
            cil = self._cilova_vyska() if self._omezovat_vysku else _BEZ_OMEZENI
            if self.maximumHeight() != cil:
                self.setMaximumHeight(cil)
            self.updateGeometry()
            parent = self.parentWidget()
            while parent is not None:
                parent.updateGeometry()
                if isinstance(parent, ZalozkyAktualniStranky):
                    parent._obnovit_rozmer(parent.currentIndex())
                    break
                parent = parent.parentWidget()
        finally:
            self._obnovuji = False
