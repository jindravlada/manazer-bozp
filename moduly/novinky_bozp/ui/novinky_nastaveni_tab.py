"""Vypínač automatické kontroly v Nastavení."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from moduly.novinky_bozp.constants import SETTINGS_AUTO_LABEL
from moduly.novinky_bozp.sluzby.plan import (
    automaticka_kontrola_povolena,
    nastav_automatickou_kontrolu,
    prestan_sledovat,
    sledovat_automatickou_kontrolu,
)


def _vychozi_uloziste() -> Path:
    from core.services.storage_service import storage_service

    return storage_service.base / "novinky"


class NovinkyNastaveniTab(QWidget):
    def __init__(self, parent=None, *, uloziste: Path | None = None):
        super().__init__(parent)
        self._uloziste = Path(uloziste) if uloziste is not None else _vychozi_uloziste()
        self._obnovuji = False
        layout = QVBoxLayout(self)
        note = QLabel(
            "Kontrola běží potichu na pozadí. Ruční tlačítko v Agendě zůstává."
        )
        note.setWordWrap(True)
        self.auto_check = QCheckBox(SETTINGS_AUTO_LABEL)
        self.auto_check.setObjectName("nastaveni-novinky-automaticka-kontrola")
        self.auto_check.setChecked(automaticka_kontrola_povolena(self._uloziste))
        layout.addWidget(note)
        layout.addWidget(self.auto_check)
        layout.addStretch()
        self.auto_check.toggled.connect(self._zmena)
        sledovat_automatickou_kontrolu(self._z_venku)

    def _zmena(self, povoleno: bool) -> None:
        if self._obnovuji:
            return
        nastav_automatickou_kontrolu(self._uloziste, povoleno)

    def _z_venku(self, povoleno: bool) -> None:
        if self.auto_check.isChecked() == povoleno:
            return
        self._obnovuji = True
        self.auto_check.setChecked(povoleno)
        self._obnovuji = False

    def closeEvent(self, event) -> None:
        prestan_sledovat(self._z_venku)
        super().closeEvent(event)
