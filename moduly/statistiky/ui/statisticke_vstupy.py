"""Záložka Statistické vstupy.

Měsíční průměr zaměstnanců a odpracované hodiny se ukládají existující
službou. Prázdná buňka je chybějící údaj, nula je známá nula.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.widgets.editor_dialog_controller import confirm_unsaved_editor_close
from core.widgets.table_utils import configure_table_columns
from moduly.statistiky.sluzby.historicka_evidence import (
    HistorickaEvidenceChyba,
    overit_zivy_mesicni_vstup,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    ZazemiChyba,
    nacti_mesicni_vstupy,
    ulozit_mesicni_vstup,
)

_MESICE = (
    "Leden",
    "Únor",
    "Březen",
    "Duben",
    "Květen",
    "Červen",
    "Červenec",
    "Srpen",
    "Září",
    "Říjen",
    "Listopad",
    "Prosinec",
)
_NEULOZENE = "Ve statistických vstupech jsou neuložené změny. Chcete je uložit?"


def _text_poctu(hodnota: Decimal | None) -> str:
    if hodnota is None:
        return ""
    text = format(hodnota, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _text_hodin(hodnota: int | None) -> str:
    if hodnota is None:
        return ""
    return str(hodnota)


def _parsovat_pocet(text: str) -> Decimal | None:
    hodnota = text.strip().replace(" ", "").replace(",", ".")
    if not hodnota:
        return None
    try:
        cislo = Decimal(hodnota)
    except InvalidOperation as exc:
        raise ValueError("Průměrný počet zaměstnanců musí být číslo, nebo prázdný.") from exc
    if cislo < 0:
        raise ValueError("Průměrný počet zaměstnanců nesmí být záporný.")
    if cislo != cislo.quantize(Decimal("0.01")):
        raise ValueError("Průměrný počet zaměstnanců má nejvýše dvě desetinná místa.")
    return cislo


def _parsovat_hodiny(text: str) -> int | None:
    hodnota = text.strip().replace(" ", "")
    if not hodnota:
        return None
    if not hodnota.isdigit():
        raise ValueError("Odpracované hodiny musí být celé nezáporné číslo, nebo prázdné.")
    return int(hodnota)


class StatistickeVstupyPanel(QWidget):
    def __init__(
        self,
        dnes: date,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._dnes = dnes
        self._po_ulozeni = po_ulozeni
        self._nacteny_rok = dnes.year
        self._baseline: tuple[tuple[str, str], ...] = ()
        self._blokovat_rok = False

        layout = QVBoxLayout(self)
        nadpis = QLabel("Statistické vstupy")
        nadpis.setObjectName("SectionTitle")
        layout.addWidget(nadpis)
        info = QLabel(
            "Měsíční vstupy platí pro celou organizaci. Prázdná hodnota zůstane "
            "nezadaná. Nula je známá nula."
        )
        info.setObjectName("InfoText")
        info.setWordWrap(True)
        layout.addWidget(info)

        radek = QHBoxLayout()
        radek.addWidget(QLabel("Rok"))
        self.rok = QSpinBox()
        self.rok.setRange(1, 9999)
        self.rok.setValue(dnes.year)
        radek.addWidget(self.rok)
        radek.addStretch()
        self.ulozit_btn = QPushButton("Uložit")
        self.ulozit_btn.setObjectName("PrimaryButton")
        radek.addWidget(self.ulozit_btn)
        layout.addLayout(radek)

        self.tabulka = QTableWidget(12, 3)
        self.tabulka.setHorizontalHeaderLabels(
            ["Měsíc", "Průměrný počet zaměstnanců", "Odpracované hodiny"]
        )
        self.tabulka.verticalHeader().setVisible(False)
        self.tabulka.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.tabulka.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        for index, nazev in enumerate(_MESICE):
            mesic = QTableWidgetItem(nazev)
            mesic.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.tabulka.setItem(index, 0, mesic)
            self.tabulka.setItem(index, 1, QTableWidgetItem(""))
            self.tabulka.setItem(index, 2, QTableWidgetItem(""))
        self.tabulka.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        configure_table_columns(self.tabulka, "statistiky_vstupy")
        self.tabulka.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        layout.addWidget(self.tabulka, 1)

        self.stav = QLabel()
        self.stav.setObjectName("MutedText")
        self.stav.setWordWrap(True)
        layout.addWidget(self.stav)

        self.rok.valueChanged.connect(self._zmenit_rok)
        self.ulozit_btn.clicked.connect(self.ulozit)
        self.nacist()

    def has_unsaved_changes(self) -> bool:
        return self._aktualni_hodnoty() != self._baseline

    def confirm_leave(self) -> bool:
        if not self.has_unsaved_changes():
            return True
        decision = confirm_unsaved_editor_close(
            self,
            title="Statistické vstupy",
            text=_NEULOZENE,
        )
        if decision == "cancel":
            return False
        if decision == "save":
            return self.ulozit()
        self.nacist()
        return True

    def nacist(self) -> None:
        rok = self._nacteny_rok
        podle_mesice = {
            vstup.mesic: vstup for vstup in nacti_mesicni_vstupy(rok)
        }
        self.tabulka.blockSignals(True)
        for mesic in range(1, 13):
            vstup = podle_mesice.get(mesic)
            zamestnanci = None if vstup is None else vstup.prumerny_pocet_zamestnancu
            hodiny = None if vstup is None else vstup.odpracovane_hodiny
            self.tabulka.item(mesic - 1, 1).setText(_text_poctu(zamestnanci))
            self.tabulka.item(mesic - 1, 2).setText(_text_hodin(hodiny))
        self.tabulka.blockSignals(False)
        self._nacteny_rok = rok
        self._baseline = self._aktualni_hodnoty()
        self.stav.setText("")

    def ulozit(self) -> bool:
        try:
            radky = self._parsovane_radky()
        except ValueError as exc:
            QMessageBox.warning(self, "Statistické vstupy", str(exc))
            return False
        rok = self._nacteny_rok
        ulozene = {vstup.mesic: vstup for vstup in nacti_mesicni_vstupy(rok)}
        zmeny = []
        for mesic, zamestnanci, hodiny in radky:
            stavajici = ulozene.get(mesic)
            stare_zamestnanci = (
                None if stavajici is None else stavajici.prumerny_pocet_zamestnancu
            )
            stare_hodiny = None if stavajici is None else stavajici.odpracovane_hodiny
            if zamestnanci == stare_zamestnanci and hodiny == stare_hodiny:
                continue
            zmeny.append((mesic, zamestnanci, hodiny))
        try:
            for mesic, _zamestnanci, _hodiny in zmeny:
                overit_zivy_mesicni_vstup(rok, mesic)
            for mesic, zamestnanci, hodiny in zmeny:
                ulozit_mesicni_vstup(
                    rok,
                    mesic,
                    prumerny_pocet_zamestnancu=zamestnanci,
                    odpracovane_hodiny=hodiny,
                )
        except (HistorickaEvidenceChyba, ZazemiChyba) as exc:
            QMessageBox.warning(self, "Statistické vstupy", str(exc))
            return False
        self.nacist()
        self.stav.setText("Statistické vstupy byly uloženy.")
        QMessageBox.information(
            self,
            "Statistické vstupy",
            "Statistické vstupy byly úspěšně uloženy.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()
        return True

    def _aktualni_hodnoty(self) -> tuple[tuple[str, str], ...]:
        hodnoty = []
        for radek in range(12):
            zamestnanci = self.tabulka.item(radek, 1)
            hodiny = self.tabulka.item(radek, 2)
            hodnoty.append(
                (
                    "" if zamestnanci is None else zamestnanci.text(),
                    "" if hodiny is None else hodiny.text(),
                )
            )
        return tuple(hodnoty)

    def _parsovane_radky(self) -> tuple[tuple[int, Decimal | None, int | None], ...]:
        radky = []
        for radek in range(12):
            try:
                zamestnanci = _parsovat_pocet(self.tabulka.item(radek, 1).text())
                hodiny = _parsovat_hodiny(self.tabulka.item(radek, 2).text())
            except ValueError as exc:
                raise ValueError(f"{_MESICE[radek]}: {exc}") from exc
            radky.append((radek + 1, zamestnanci, hodiny))
        return tuple(radky)

    def _zmenit_rok(self, novy: int) -> None:
        if self._blokovat_rok:
            return
        if novy == self._nacteny_rok:
            return
        if not self.confirm_leave():
            self._blokovat_rok = True
            self.rok.setValue(self._nacteny_rok)
            self._blokovat_rok = False
            return
        self._nacteny_rok = novy
        self.nacist()
