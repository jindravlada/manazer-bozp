"""Záložka návrhu hospitalizací.

Návrh se zapisuje až s uložením úrazu. Délky a kontroly počítá servisní vrstva.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.widgets.nullable_date_edit import NullableDateEdit
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    STAV_OBDOBI_NEVZNIKLA,
    STAV_OBDOBI_PROBIHAJICI,
    STAV_OBDOBI_UKONCENA,
    NavrhHospitalizace,
    ObdobiChyba,
    accident_episode_service,
)

TAB_HOSPITALIZACE = "Hospitalizace"
_PODIL_SLOUPCU = (25, 25, 30, 20)
_STRED_SLOUPCE = {0, 1, 2}
_STAV_TEXT = {
    STAV_OBDOBI_UKONCENA: "Ukončeno",
    STAV_OBDOBI_PROBIHAJICI: "Probíhá",
    STAV_OBDOBI_NEVZNIKLA: "Nevznikla",
}


class TabHospitalizace(QWidget):
    zmeneno = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._accident_id: int | None = None
        self._draft: list[NavrhHospitalizace] = []
        self._formular_otevren = False
        self._editovany: int | None = None

        layout = QVBoxLayout(self)
        buttons = QHBoxLayout()
        self.pridat_button = QPushButton("Přidat hospitalizaci")
        self.upravit_button = QPushButton("Upravit")
        self.odstranit_button = QPushButton("Odstranit")
        self.upravit_button.setEnabled(False)
        self.odstranit_button.setEnabled(False)
        buttons.addWidget(self.pridat_button)
        buttons.addWidget(self.upravit_button)
        buttons.addWidget(self.odstranit_button)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            [
                "Hospitalizace od",
                "Hospitalizace do",
                "Počet kalendářních dnů",
                "Stav",
            ]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(48)
        for column in range(self.table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            polozka = self.table.horizontalHeaderItem(column)
            if column in _STRED_SLOUPCE:
                polozka.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            else:
                polozka.setTextAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
        self.table.itemSelectionChanged.connect(self._obnov_tlacitka_radku)
        layout.addWidget(self.table)

        self.celkem_label = QLabel()
        self.celkem_label.setObjectName("InfoText")
        self.celkem_label.setWordWrap(True)
        celkem_font = QFont(self.celkem_label.font())
        celkem_font.setBold(True)
        self.celkem_label.setFont(celkem_font)
        layout.addWidget(self.celkem_label)

        self._formular = QWidget()
        form_layout = QHBoxLayout(self._formular)
        form_layout.setContentsMargins(0, 0, 0, 0)
        self.form_od = NullableDateEdit()
        self.form_do = NullableDateEdit()
        self.potvrdit_button = QPushButton("Přidat")
        self.zrusit_button = QPushButton("Zrušit")
        form_layout.addWidget(QLabel("Hospitalizace od:"))
        form_layout.addWidget(self.form_od)
        form_layout.addWidget(QLabel("Hospitalizace do:"))
        form_layout.addWidget(self.form_do)
        form_layout.addWidget(self.potvrdit_button)
        form_layout.addWidget(self.zrusit_button)
        form_layout.addStretch()
        self._formular.hide()
        layout.addWidget(self._formular)
        layout.addStretch()

        self.pridat_button.clicked.connect(self.zahajit_pridavani)
        self.upravit_button.clicked.connect(self.zahajit_upravu)
        self.odstranit_button.clicked.connect(self.odstranit_vybrane)
        self.potvrdit_button.clicked.connect(self._potvrdit_formular)
        self.zrusit_button.clicked.connect(self.zrusit_formular)

    def nacti_ulozena(self, accident_id: int | None) -> None:
        self._accident_id = accident_id
        self._draft = []
        self.zrusit_formular(hlasit=False)
        if accident_id is None:
            return
        prehled = accident_episode_service.nacist_hospitalizaci(
            accident_id,
            rozhodny_den=date.today(),
        )
        for obdobi in prehled.obdobi:
            if obdobi.period_id is None:
                continue
            self._draft.append(
                NavrhHospitalizace(
                    period_id=obdobi.period_id,
                    zahajeni=obdobi.zahajeni,
                    ukonceni=obdobi.ukonceni,
                )
            )

    def export_navrhu(self) -> list[dict]:
        return [
            {
                "period_id": polozka.period_id,
                "zahajeni": polozka.zahajeni,
                "ukonceni": polozka.ukonceni,
                "odstranit": polozka.odstranit,
            }
            for polozka in self._draft
        ]

    def stav_formulare(self) -> dict:
        if not self._formular_otevren:
            return {"otevren": False, "zahajeni": None, "ukonceni": None}
        return {
            "otevren": True,
            "zahajeni": self.form_od.get_date(),
            "ukonceni": self.form_do.get_date(),
        }

    def ma_obdobi(self) -> bool:
        return any(not polozka.odstranit for polozka in self._draft)

    def ma_zobrazit_zalozku(self) -> bool:
        return self._formular_otevren or self.ma_obdobi()

    def dokonci_rozpracovane(self) -> bool:
        if not self._formular_otevren:
            return True
        self._potvrdit_formular()
        return not self._formular_otevren

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rozloz_sloupce()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self._rozloz_sloupce()

    def zahajit_pridavani(self) -> None:
        self._editovany = None
        self._otevri_formular(None, None, "Přidat")

    def zahajit_upravu(self) -> None:
        index = self._index_vybrane()
        if index is None:
            return
        polozka = self._draft[index]
        self._editovany = index
        self._otevri_formular(polozka.zahajeni, polozka.ukonceni, "Uložit úpravu")

    def zrusit_formular(self, *, hlasit: bool = True) -> None:
        bylo = self._formular_otevren
        self._formular_otevren = False
        self._editovany = None
        self._formular.hide()
        if hlasit and bylo:
            self.zmeneno.emit()

    def odstranit_vybrane(self) -> None:
        index = self._index_vybrane()
        if index is None:
            return
        polozka = self._draft[index]
        kandidat = [
            NavrhHospitalizace(
                period_id=polozka.period_id,
                zahajeni=polozka.zahajeni,
                ukonceni=polozka.ukonceni,
                odstranit=True,
            )
            if poradi == index
            else zaznam
            for poradi, zaznam in enumerate(self._draft)
        ]
        if not self._overit(kandidat):
            return
        if polozka.period_id is None:
            self._draft = [
                zaznam for poradi, zaznam in enumerate(self._draft) if poradi != index
            ]
        else:
            self._draft = kandidat
        self.zmeneno.emit()

    def obnov_prehled(self, *, rozhodny_den: date):
        prehled = accident_episode_service.prehled_navrhu_hospitalizace(
            accident_id=self._accident_id,
            stav_hospitalizace=self._stav(),
            hospitalizace=self.export_navrhu(),
            rozhodny_den=rozhodny_den,
        )
        self.table.setRowCount(len(prehled.obdobi))
        pouzite: set[int] = set()
        for row, obdobi in enumerate(prehled.obdobi):
            index = self._index_draftu(
                obdobi.period_id,
                obdobi.zahajeni,
                obdobi.ukonceni,
                pouzite,
            )
            if index is not None:
                pouzite.add(index)
            role = "" if index is None else f"hospitalizace:{index}"
            hodnoty = [
                _datum_text(obdobi.zahajeni),
                _datum_text(obdobi.ukonceni),
                str(obdobi.delka_k_rozhodnemu_dni),
                _STAV_TEXT.get(obdobi.stav, obdobi.stav),
            ]
            for column, text in enumerate(hodnoty):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, role)
                if column in _STRED_SLOUPCE:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, column, item)
        den = rozhodny_den.strftime("%d.%m.%Y")
        celkem = prehled.celkova_delka_k_rozhodnemu_dni
        text_celkem = "—" if celkem is None else str(celkem)
        self.celkem_label.setText(
            f"Celkem kalendářních dnů hospitalizace k {den}: {text_celkem}"
        )
        self._obnov_tlacitka_radku()
        self._rozloz_sloupce()
        return prehled

    def _otevri_formular(self, zahajeni, ukonceni, titulek: str) -> None:
        self.form_od.set_date_value(zahajeni)
        self.form_do.set_date_value(ukonceni)
        self.potvrdit_button.setText(titulek)
        self._formular_otevren = True
        self._formular.show()
        self.form_od.setFocus()
        self.zmeneno.emit()

    def _potvrdit_formular(self) -> None:
        kandidat = list(self._draft)
        zahajeni = self.form_od.get_date()
        ukonceni = self.form_do.get_date()
        if self._editovany is None:
            kandidat.append(
                NavrhHospitalizace(
                    period_id=None,
                    zahajeni=zahajeni,
                    ukonceni=ukonceni,
                )
            )
        else:
            puvodni = kandidat[self._editovany]
            kandidat[self._editovany] = NavrhHospitalizace(
                period_id=puvodni.period_id,
                zahajeni=zahajeni,
                ukonceni=ukonceni,
                odstranit=puvodni.odstranit,
            )
        if not self._overit(kandidat):
            return
        self._draft = kandidat
        self._formular_otevren = False
        self._editovany = None
        self._formular.hide()
        self.zmeneno.emit()

    def _overit(self, kandidat: list[NavrhHospitalizace]) -> bool:
        try:
            accident_episode_service.overit_navrh_hospitalizace(
                accident_id=self._accident_id,
                accident_date=self._accident_date(),
                dpn_od=self._dpn_od(),
                dpn_do=self._dpn_do(),
                stav_hospitalizace=self._stav(),
                opakovane=self._opakovane_dpn(),
                hospitalizace=kandidat,
            )
        except ObdobiChyba as chyba:
            QMessageBox.warning(self, "Hospitalizace", str(chyba))
            return False
        return True

    def _dialog(self):
        return self.window()

    def _accident_date(self):
        tab = getattr(self._dialog(), "tab_uraz_widget", None)
        if tab is None:
            return None
        return tab.get_accident_date()

    def _dpn_od(self):
        tab = getattr(self._dialog(), "tab_uraz_widget", None)
        if tab is None:
            return None
        return tab.dpn_od.get_date()

    def _dpn_do(self):
        tab = getattr(self._dialog(), "tab_uraz_widget", None)
        if tab is None:
            return None
        return tab.dpn_do.get_date()

    def _stav(self) -> str | None:
        tab = getattr(self._dialog(), "tab_uraz_widget", None)
        combo = getattr(tab, "stav_hospitalizace", None)
        if combo is None:
            return None
        return combo.currentText()

    def _opakovane_dpn(self) -> list[dict]:
        tab = getattr(self._dialog(), "tab_opakovane_dpn", None)
        if tab is None:
            return []
        return tab.export_navrhu()

    def _index_vybrane(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        role = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(role, str) or not role.startswith("hospitalizace:"):
            return None
        return int(role.split(":", 1)[1])

    def _index_draftu(self, period_id, zahajeni, ukonceni, pouzite: set[int]):
        for index, polozka in enumerate(self._draft):
            if polozka.odstranit or index in pouzite:
                continue
            if period_id is not None and polozka.period_id == period_id:
                return index
            if (
                period_id is None
                and polozka.period_id is None
                and polozka.zahajeni == zahajeni
                and polozka.ukonceni == ukonceni
            ):
                return index
        return None

    def _obnov_tlacitka_radku(self) -> None:
        vybrana = self._index_vybrane() is not None
        self.upravit_button.setEnabled(vybrana)
        self.odstranit_button.setEnabled(vybrana)
        self.pridat_button.setEnabled(not self._formular_otevren)

    def _rozloz_sloupce(self) -> None:
        sirka = self.table.viewport().width()
        if sirka <= 0:
            return
        hlavicka = self.table.horizontalHeader()
        metrika = QFontMetrics(hlavicka.font())
        minima = []
        for column in range(self.table.columnCount()):
            text = self.table.horizontalHeaderItem(column).text()
            minima.append(
                max(
                    metrika.horizontalAdvance(text) + 28,
                    hlavicka.minimumSectionSize(),
                )
            )
        for column, sloupec in enumerate(_sirky_sloupcu(sirka, minima)):
            self.table.setColumnWidth(column, sloupec)


def _sirky_sloupcu(sirka: int, minima: list[int]) -> list[int]:
    cile = [sirka * podil // 100 for podil in _PODIL_SLOUPCU]
    cile[-1] += sirka - sum(cile)
    if all(cil >= minimum for cil, minimum in zip(cile, minima, strict=True)):
        return cile
    if sum(minima) >= sirka:
        return minima
    extra = sirka - sum(minima)
    pridavek = [extra * podil // 100 for podil in _PODIL_SLOUPCU]
    pridavek[-1] += extra - sum(pridavek)
    return [minimum + cast for minimum, cast in zip(minima, pridavek, strict=True)]


def _datum_text(value: date | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d.%m.%Y")
