"""Společné maximalizované okno statistického grafu.

Okno znovu vykreslí graf z uložených dat. Nezvětšuje snímek původního
grafu. Stejný mechanismus použijí současné i budoucí statistické grafy.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def _datum(hodnota: date | None) -> str:
    if hodnota is None:
        return "neuvedeno"
    return f"{hodnota.day}.{hodnota.month}.{hodnota.year}"


class OknoStatistickehoGrafu(QDialog):
    def __init__(self, zdroj: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(getattr(zdroj, "_nadpis", "Statistický graf"))
        self.setModal(True)
        self._zdroj = zdroj

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.kontext = QLabel(self._text_kontextu(zdroj))
        self.kontext.setObjectName("InfoText")
        self.kontext.setWordWrap(True)
        self.kontext.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.kontext.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.kontext, 0)

        self.graf = zdroj.vytvorit_kopii(self)
        if hasattr(self.graf, "pripravit_pro_maximalizaci"):
            self.graf.pripravit_pro_maximalizaci()
        else:
            self.graf.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.graf, 1)

        tlacitka = QHBoxLayout()
        self.ulozit_btn = QPushButton("Uložit jako PNG")
        self.ulozit_btn.setObjectName("PrimaryButton")
        self.kopirovat_btn = QPushButton("Kopírovat do schránky")
        self.zavrit_btn = QPushButton("Zavřít")
        tlacitka.addWidget(self.ulozit_btn)
        tlacitka.addWidget(self.kopirovat_btn)
        tlacitka.addStretch()
        tlacitka.addWidget(self.zavrit_btn)
        layout.addLayout(tlacitka, 0)
        layout.setStretch(0, 0)
        layout.setStretch(1, 1)
        layout.setStretch(2, 0)

        self.ulozit_btn.clicked.connect(self.ulozit_png)
        self.kopirovat_btn.clicked.connect(self.kopirovat)
        self.zavrit_btn.clicked.connect(self.close)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.showMaximized()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def pixmap_grafu(self):
        return self.graf.pixmap_bez_ovladani()

    def ulozit_png(self) -> bool:
        cil, _filtr = QFileDialog.getSaveFileName(
            self,
            "Uložit graf jako PNG",
            "statisticky_graf.png",
            "PNG (*.png)",
        )
        if not cil:
            return False
        if not cil.lower().endswith(".png"):
            cil = f"{cil}.png"
        obraz = self.pixmap_grafu()
        if not obraz.save(cil, "PNG"):
            QMessageBox.warning(self, "Statistický graf", "Graf se nepodařilo uložit.")
            return False
        QMessageBox.information(
            self,
            "Statistický graf",
            "Graf byl úspěšně uložen jako PNG.",
        )
        return True

    def kopirovat(self) -> None:
        QApplication.clipboard().setPixmap(self.pixmap_grafu())
        QMessageBox.information(
            self,
            "Statistický graf",
            "Graf byl úspěšně zkopírován do schránky.",
        )

    def _text_kontextu(self, zdroj: QWidget) -> str:
        zacatek = getattr(zdroj, "_zacatek", None)
        konec = getattr(zdroj, "_konec", None)
        rozhodny = getattr(zdroj, "_rozhodny_den", None)
        profil = getattr(zdroj, "_profil", "") or "neuveden"
        return (
            f"Sledované období: {_datum(zacatek)} – {_datum(konec)}. "
            f"Rozhodné datum: {_datum(rozhodny)}. "
            f"Metodický profil: {profil}."
        )


def otevrit_maximalizovany_graf(zdroj: QWidget) -> OknoStatistickehoGrafu:
    okno = OknoStatistickehoGrafu(zdroj, zdroj.window())
    okno.show()
    return okno
