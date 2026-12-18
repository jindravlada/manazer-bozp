"""Výběr obsahových panelů pracovní plochy."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.dashboard.viditelnost_panelu import (
    HORNI_PANELY,
    PANELY_PRACOVNI_PLOCHY,
    NastaveniPlochy,
    UsporadaniPanelu,
    vychozi_usporadani_panelu,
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
    """Viditelnost a pořadí panelů. Samo plochu nemění."""

    def __init__(self, volba: NastaveniPlochy | dict[str, bool], parent=None) -> None:
        super().__init__(parent)
        if isinstance(volba, NastaveniPlochy):
            viditelnost = volba.viditelnost
            usporadani = volba.usporadani
        else:
            viditelnost = volba
            usporadani = vychozi_usporadani_panelu()
        nazvy = dict(PANELY_PRACOVNI_PLOCHY)
        self.setWindowTitle("Nastavení pracovní plochy")
        self.setObjectName("DialogNastaveniPracovniPlochy")
        self.setMinimumWidth(720)
        layout = QVBoxLayout(self)
        uvod = QLabel(
            "Zaškrtněte panely, které chcete zobrazovat. "
            "U dolní části zvolte sloupec a pořadí tlačítky Nahoru a Dolů."
        )
        uvod.setWordWrap(True)
        layout.addWidget(uvod)
        self.checkboxes: dict[str, QCheckBox] = {}
        for klic, nazev in PANELY_PRACOVNI_PLOCHY:
            box = QCheckBox(nazev)
            box.setObjectName(f"viditelnost-{klic}")
            box.setChecked(bool(viditelnost.get(klic, True)))
            self.checkboxes[klic] = box
        horni = QLabel("Horní část")
        horni.setObjectName("NadpisHorniCasti")
        layout.addWidget(horni)
        for klic in HORNI_PANELY:
            layout.addWidget(self.checkboxes[klic])
        dolni = QLabel("Dolní část")
        dolni.setObjectName("NadpisDolniCasti")
        layout.addWidget(dolni)
        sloupce = QHBoxLayout()
        levy_sloupec = QVBoxLayout()
        popisek_levy = QLabel("Levý sloupec")
        self.seznam_levy = QListWidget()
        self.seznam_levy.setObjectName("SeznamLevy")
        levy_sloupec.addWidget(popisek_levy)
        levy_sloupec.addWidget(self.seznam_levy)
        pravy_sloupec = QVBoxLayout()
        popisek_pravy = QLabel("Pravý sloupec")
        self.seznam_pravy = QListWidget()
        self.seznam_pravy.setObjectName("SeznamPravy")
        pravy_sloupec.addWidget(popisek_pravy)
        pravy_sloupec.addWidget(self.seznam_pravy)
        sloupce.addLayout(levy_sloupec)
        sloupce.addLayout(pravy_sloupec)
        layout.addLayout(sloupce)
        self._naposledy_seznam = self.seznam_levy
        self._parkoviste = QWidget(self)
        self._parkoviste.setObjectName("ParkovistePaneluDialogu")
        self._parkoviste.hide()
        self.seznam_levy.currentRowChanged.connect(
            lambda _row: self._oznac_seznam(self.seznam_levy)
        )
        self.seznam_pravy.currentRowChanged.connect(
            lambda _row: self._oznac_seznam(self.seznam_pravy)
        )
        self._napln(self.seznam_levy, usporadani.levy)
        self._napln(self.seznam_pravy, usporadani.pravy)
        ovladani = QHBoxLayout()
        self.up_button = QPushButton("Nahoru")
        self.up_button.setObjectName("NahoruPoradi")
        self.up_button.clicked.connect(self._nahoru)
        self.down_button = QPushButton("Dolů")
        self.down_button.setObjectName("DoluPoradi")
        self.down_button.clicked.connect(self._dolu)
        self.left_button = QPushButton("Do levého sloupce")
        self.left_button.setObjectName("DoLevehoSloupce")
        self.left_button.clicked.connect(lambda: self._presun_do(self.seznam_levy))
        self.right_button = QPushButton("Do pravého sloupce")
        self.right_button.setObjectName("DoPravehoSloupce")
        self.right_button.clicked.connect(lambda: self._presun_do(self.seznam_pravy))
        ovladani.addWidget(self.up_button)
        ovladani.addWidget(self.down_button)
        ovladani.addWidget(self.left_button)
        ovladani.addWidget(self.right_button)
        ovladani.addStretch(1)
        layout.addLayout(ovladani)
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
        self._nazvy = nazvy

    def volba(self) -> NastaveniPlochy:
        return NastaveniPlochy(
            viditelnost={
                klic: box.isChecked() for klic, box in self.checkboxes.items()
            },
            usporadani=UsporadaniPanelu(
                levy=self._klice(self.seznam_levy),
                pravy=self._klice(self.seznam_pravy),
            ),
        )

    def _obnovit_vychozi(self) -> None:
        for klic, videt in vychozi_viditelnost_panelu().items():
            box = self.checkboxes.get(klic)
            if box is not None:
                box.setChecked(videt)
        vychozi = vychozi_usporadani_panelu()
        self._napln(self.seznam_levy, vychozi.levy)
        self._napln(self.seznam_pravy, vychozi.pravy)

    def _klice(self, seznam: QListWidget) -> list[str]:
        klice = []
        for index in range(seznam.count()):
            item = seznam.item(index)
            if item is None:
                continue
            klic = item.data(Qt.ItemDataRole.UserRole)
            if klic:
                klice.append(str(klic))
        return klice

    def _napln(self, seznam: QListWidget, klice: list[str]) -> None:
        """Přestaví řádky. Zaškrtávací pole zůstávají, mažou se jen obaly.

        QListWidget při odebrání položky sám smaže widget řádku. Kdyby jím
        bylo přímo zaškrtávací pole, další obnova výchozího nastavení sáhne
        na uvolněnou paměť.
        """
        seznam.blockSignals(True)
        try:
            self._uvolni_radky(seznam)
            for klic in klice:
                box = self.checkboxes.get(klic)
                if box is None:
                    continue
                obal = QWidget()
                radek = QHBoxLayout(obal)
                radek.setContentsMargins(4, 2, 4, 2)
                radek.addWidget(box)
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, klic)
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                )
                seznam.addItem(item)
                seznam.setItemWidget(item, obal)
                item.setSizeHint(QSize(10, max(32, obal.sizeHint().height())))
        finally:
            seznam.blockSignals(False)

    def _uvolni_radky(self, seznam: QListWidget) -> None:
        for index in range(seznam.count()):
            item = seznam.item(index)
            if item is None:
                continue
            obal = seznam.itemWidget(item)
            if obal is not None:
                self._odloz_zaskrtavatka(obal)
                seznam.removeItemWidget(item)
        while seznam.count():
            seznam.takeItem(0)

    def _odloz_zaskrtavatka(self, obal) -> None:
        if obal in self.checkboxes.values():
            obal.setParent(self._parkoviste)
            return
        layout = obal.layout()
        if layout is None:
            return
        while layout.count():
            polozka = layout.takeAt(0)
            widget = None if polozka is None else polozka.widget()
            if widget is not None:
                widget.setParent(self._parkoviste)

    def _oznac_seznam(self, seznam: QListWidget) -> None:
        self._naposledy_seznam = seznam

    def _aktivni_seznam(self) -> QListWidget | None:
        return self._naposledy_seznam

    def _nahoru(self) -> None:
        self._posun(-1)

    def _dolu(self) -> None:
        self._posun(1)

    def _posun(self, smer: int) -> None:
        seznam = self._aktivni_seznam()
        if seznam is None:
            return
        row = seznam.currentRow()
        cil = row + smer
        if row < 0 or cil < 0 or cil >= seznam.count():
            return
        klice = self._klice(seznam)
        klice[row], klice[cil] = klice[cil], klice[row]
        self._napln(seznam, klice)
        seznam.setCurrentRow(cil)

    def _presun_do(self, cil: QListWidget) -> None:
        zdroj = self._aktivni_seznam()
        if zdroj is None or zdroj is cil or zdroj.currentRow() < 0:
            return
        klic = self._klice(zdroj)[zdroj.currentRow()]
        zdroj_klice = [polozka for polozka in self._klice(zdroj) if polozka != klic]
        cil_klice = self._klice(cil)
        if klic not in cil_klice:
            cil_klice.append(klic)
        self._napln(zdroj, zdroj_klice)
        self._napln(cil, cil_klice)
        cil.setCurrentRow(cil.count() - 1)
