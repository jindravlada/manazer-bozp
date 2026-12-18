"""Výběr obsahových panelů pracovní plochy."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from core.dashboard.viditelnost_panelu import (
    PANELY_PRACOVNI_PLOCHY,
    vychozi_viditelnost_panelu,
)


def ikona_ozubeneho_kola(size: int = 18, color: str = "#174a8b") -> QIcon:
    """Malé ozubené kolo v barvě nadpisů pracovní plochy."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    center = size / 2
    outer = size * 0.46
    neck = outer * 0.72
    teeth = 8
    for index in range(teeth):
        painter.save()
        painter.translate(center, center)
        painter.rotate(index * (360 / teeth))
        painter.drawRoundedRect(
            int(-size * 0.07),
            int(-outer),
            int(size * 0.14),
            int(outer - neck + size * 0.08),
            1,
            1,
        )
        painter.restore()
    painter.drawEllipse(
        int(center - neck * 0.55),
        int(center - neck * 0.55),
        int(neck * 1.1),
        int(neck * 1.1),
    )
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    painter.setBrush(QColor(0, 0, 0, 255))
    hole = size * 0.16
    painter.drawEllipse(
        int(center - hole),
        int(center - hole),
        int(hole * 2),
        int(hole * 2),
    )
    painter.end()
    return QIcon(pixmap)


class NastaveniPlochyDialog(QDialog):
    """Zaškrtávací přehled panelů. Samo plochu nemění."""

    def __init__(self, volba: dict[str, bool], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nastavení pracovní plochy")
        self.setObjectName("DialogNastaveniPracovniPlochy")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        uvod = QLabel("Zaškrtněte panely, které chcete na pracovní ploše zobrazovat.")
        uvod.setWordWrap(True)
        layout.addWidget(uvod)
        self.checkboxes: dict[str, QCheckBox] = {}
        for klic, nazev in PANELY_PRACOVNI_PLOCHY:
            box = QCheckBox(nazev)
            box.setObjectName(f"viditelnost-{klic}")
            box.setChecked(bool(volba.get(klic, True)))
            self.checkboxes[klic] = box
            layout.addWidget(box)
        self.restore_button = QPushButton("Obnovit výchozí nastavení")
        self.restore_button.setObjectName("ObnovitVychoziPanely")
        self.restore_button.clicked.connect(self._obnovit_vychozi)
        layout.addWidget(self.restore_button)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        potvrdit = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if potvrdit is not None:
            potvrdit.setText("Použít")
            potvrdit.setObjectName("PouzitViditelnostPanelu")
        zrusit = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if zrusit is not None:
            zrusit.setText("Zrušit")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def volba(self) -> dict[str, bool]:
        return {klic: box.isChecked() for klic, box in self.checkboxes.items()}

    def _obnovit_vychozi(self) -> None:
        for klic, videt in vychozi_viditelnost_panelu().items():
            box = self.checkboxes.get(klic)
            if box is not None:
                box.setChecked(videt)
