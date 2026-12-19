"""Záložka Statistické kategorie.

Věková pásma a pásma délky zaměstnání se ukládají existující službou.
Obnovení doporučených výchozích kategorií používá totéž servisní zázemí.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.widgets.editor_dialog_controller import confirm_unsaved_editor_close
from moduly.statistiky.sluzby.statisticke_zazemi import (
    KategorieRozsahu,
    ZazemiChyba,
    nacti_kategorie_delky_zamestnani,
    nacti_vekove_kategorie,
    obnovit_doporucene_kategorie,
    ulozit_kategorie_delky_zamestnani,
    ulozit_vekove_kategorie,
    zajistit_doporucene_kategorie_pri_prvnim_pouziti,
)

_NEULOZENE = "Ve statistických kategoriích jsou neuložené změny. Chcete je uložit?"


def _text_hranice(hodnota: int | None) -> str:
    return "" if hodnota is None else str(hodnota)


def _parsovat_hranici(text: str, nazev: str, *, povinne: bool) -> int | None:
    hodnota = text.strip()
    if not hodnota:
        if povinne:
            raise ValueError(f"{nazev} musí být celé nezáporné číslo.")
        return None
    if not hodnota.isdigit():
        raise ValueError(f"{nazev} musí být celé nezáporné číslo.")
    return int(hodnota)


class StatistickeKategoriePanel(QWidget):
    def __init__(
        self,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._po_ulozeni = po_ulozeni
        self._baseline: tuple[tuple[tuple[str, str, str], ...], tuple[tuple[str, str, str], ...]] = (
            (),
            (),
        )

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Statistické kategorie")
        nadpis.setObjectName("SectionTitle")
        layout.addWidget(nadpis)
        info = QLabel(
            "Věk je v celých letech a obě hranice jsou včetně. "
            "Délka zaměstnání je v celých měsících: dolní hranice je včetně "
            "a horní hranice už do pásma nepatří. Prázdná horní hranice znamená pásmo bez stropu."
        )
        info.setObjectName("InfoText")
        info.setWordWrap(True)
        layout.addWidget(info)

        tlacitka = QHBoxLayout()
        self.ulozit_btn = QPushButton("Uložit")
        self.ulozit_btn.setObjectName("PrimaryButton")
        self.obnovit_btn = QPushButton("Obnovit doporučené výchozí kategorie")
        tlacitka.addWidget(self.ulozit_btn)
        tlacitka.addWidget(self.obnovit_btn)
        tlacitka.addStretch()
        layout.addLayout(tlacitka)

        self.vek = self._tabulka("Věková pásma")
        self.delka = self._tabulka("Pásma délky zaměstnání")
        layout.addWidget(QLabel("Věková pásma"))
        layout.addWidget(self._ovladani(self.vek))
        layout.addWidget(self.vek)
        layout.addWidget(QLabel("Pásma délky zaměstnání"))
        layout.addWidget(self._ovladani(self.delka))
        layout.addWidget(self.delka)
        layout.addStretch()
        self.stav = QLabel()
        self.stav.setObjectName("MutedText")
        self.stav.setWordWrap(True)
        layout.addWidget(self.stav)

        self.ulozit_btn.clicked.connect(self.ulozit)
        self.obnovit_btn.clicked.connect(self.obnovit)
        self.nacist()

    def has_unsaved_changes(self) -> bool:
        return self._aktualni() != self._baseline

    def confirm_leave(self) -> bool:
        if not self.has_unsaved_changes():
            return True
        decision = confirm_unsaved_editor_close(
            self,
            title="Statistické kategorie",
            text=_NEULOZENE,
        )
        if decision == "cancel":
            return False
        if decision == "save":
            return self.ulozit()
        self.nacist()
        return True

    def nacist(self) -> None:
        prvni = zajistit_doporucene_kategorie_pri_prvnim_pouziti()
        self._naplnit(self.vek, nacti_vekove_kategorie())
        self._naplnit(self.delka, nacti_kategorie_delky_zamestnani())
        self._baseline = self._aktualni()
        self.stav.setText(
            "Při prvním použití byly nabídnuty doporučené výchozí kategorie."
            if prvni
            else ""
        )

    def ulozit(self) -> bool:
        try:
            ulozit_vekove_kategorie(self._sestavit(self.vek, "Věkové pásmo"))
            ulozit_kategorie_delky_zamestnani(
                self._sestavit(self.delka, "Pásmo délky zaměstnání")
            )
        except (ValueError, ZazemiChyba) as exc:
            QMessageBox.warning(self, "Statistické kategorie", str(exc))
            return False
        self.nacist()
        self.stav.setText("Statistické kategorie byly uloženy.")
        QMessageBox.information(
            self,
            "Statistické kategorie",
            "Statistické kategorie byly úspěšně uloženy.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()
        return True

    def obnovit(self) -> None:
        if not self.confirm_leave():
            return
        odpoved = QMessageBox.question(
            self,
            "Statistické kategorie",
            "Obnovit doporučené výchozí kategorie? Aktuální nastavení se nahradí.",
        )
        if odpoved != QMessageBox.StandardButton.Yes:
            return
        try:
            obnovit_doporucene_kategorie()
        except ZazemiChyba as exc:
            QMessageBox.warning(self, "Statistické kategorie", str(exc))
            return
        self.nacist()
        self.stav.setText("Doporučené výchozí kategorie byly obnoveny.")
        QMessageBox.information(
            self,
            "Statistické kategorie",
            "Doporučené výchozí kategorie byly úspěšně obnoveny.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()

    def pridat_radek(self, tabulka: QTableWidget) -> None:
        radek = tabulka.rowCount()
        tabulka.insertRow(radek)
        for sloupec in range(3):
            tabulka.setItem(radek, sloupec, QTableWidgetItem(""))

    def odstranit_radek(self, tabulka: QTableWidget) -> None:
        radek = tabulka.currentRow()
        if radek < 0:
            return
        tabulka.removeRow(radek)

    def _tabulka(self, _nazev: str) -> QTableWidget:
        tabulka = QTableWidget(0, 3)
        tabulka.setHorizontalHeaderLabels(("Název", "Dolní hranice", "Horní hranice"))
        tabulka.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tabulka.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tabulka.verticalHeader().setVisible(False)
        header = tabulka.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        tabulka.setMaximumHeight(280)
        return tabulka

    def _ovladani(self, tabulka: QTableWidget) -> QWidget:
        radek = QWidget()
        layout = QHBoxLayout(radek)
        layout.setContentsMargins(0, 0, 0, 0)
        pridat = QPushButton("Přidat pásmo")
        odstranit = QPushButton("Odstranit pásmo")
        pridat.clicked.connect(lambda: self.pridat_radek(tabulka))
        odstranit.clicked.connect(lambda: self.odstranit_radek(tabulka))
        layout.addWidget(pridat)
        layout.addWidget(odstranit)
        layout.addStretch()
        return radek

    def _naplnit(
        self,
        tabulka: QTableWidget,
        kategorie: tuple[KategorieRozsahu, ...],
    ) -> None:
        tabulka.setRowCount(len(kategorie))
        for radek, polozka in enumerate(kategorie):
            tabulka.setItem(radek, 0, QTableWidgetItem(polozka.nazev))
            tabulka.setItem(radek, 1, QTableWidgetItem(str(polozka.dolni)))
            tabulka.setItem(radek, 2, QTableWidgetItem(_text_hranice(polozka.horni)))

    def _aktualni(self) -> tuple[tuple[tuple[str, str, str], ...], tuple[tuple[str, str, str], ...]]:
        return self._radky(self.vek), self._radky(self.delka)

    def _radky(self, tabulka: QTableWidget) -> tuple[tuple[str, str, str], ...]:
        vysledek = []
        for radek in range(tabulka.rowCount()):
            vysledek.append(
                tuple(
                    "" if tabulka.item(radek, sloupec) is None else tabulka.item(radek, sloupec).text()
                    for sloupec in range(3)
                )
            )
        return tuple(vysledek)

    def _sestavit(self, tabulka: QTableWidget, popisek: str) -> tuple[KategorieRozsahu, ...]:
        kategorie = []
        for radek in range(tabulka.rowCount()):
            nazev = "" if tabulka.item(radek, 0) is None else tabulka.item(radek, 0).text()
            dolni = _parsovat_hranici(
                "" if tabulka.item(radek, 1) is None else tabulka.item(radek, 1).text(),
                f"{popisek} – dolní hranice",
                povinne=True,
            )
            horni = _parsovat_hranici(
                "" if tabulka.item(radek, 2) is None else tabulka.item(radek, 2).text(),
                f"{popisek} – horní hranice",
                povinne=False,
            )
            kategorie.append(KategorieRozsahu(nazev, dolni if dolni is not None else 0, horni))
        return tuple(kategorie)
