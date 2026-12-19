"""Připravená záložka pro další etapu modulu Statistiky a přehledy."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class PripravenaZalozka(QWidget):
    def __init__(self, nadpis: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        title = QLabel(nadpis)
        title.setObjectName("SectionTitle")
        info = QLabel("Tato část bude doplněna v další etapě.")
        info.setObjectName("InfoText")
        info.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(info)
        layout.addStretch()
