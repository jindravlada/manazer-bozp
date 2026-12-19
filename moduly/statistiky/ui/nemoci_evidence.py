"""Správa anonymní evidence nemocí souvisejících s prací.

Formulář ukládá jen údaje, které služba evidence přijímá.
Osobní údaje, diagnózy ani zdravotnická dokumentace se nezadávají.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFormLayout,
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

from core.widgets.editor_dialog_controller import confirm_unsaved_editor_close
from moduly.statistiky.jadro.nemoci import (
    STAV_ANO,
    STAV_NE,
    STAV_NEZJISTENO,
    STAVY_NASLEDKU,
    ObdobiDpnNemoci,
)
from moduly.statistiky.sluzby.nemoci_souvisejici import (
    NemocChyba,
    UlozenaNemoc,
    nacti_nemoci,
    smazat_nemoc,
    ulozit_nemoc,
)

_NEULOZENE = "V evidenci nemocí souvisejících s prací jsou neuložené změny. Chcete je uložit?"
_VYSKA_TABULKY = 250


def _z_qdate(hodnota: QDate) -> date:
    return date(hodnota.year(), hodnota.month(), hodnota.day())


def _do_qdate(hodnota: date) -> QDate:
    return QDate(hodnota.year, hodnota.month, hodnota.day)


def _datum_text(hodnota: date | None) -> str:
    if hodnota is None:
        return ""
    return f"{hodnota.day}.{hodnota.month}.{hodnota.year}"


class NemociEvidencePanel(QWidget):
    def __init__(
        self,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._po_ulozeni = po_ulozeni
        self._rozhodny = date.today()
        self._nemoc_id: int | None = None
        self._baseline: tuple[object, ...] = ()
        self._blokovat = False

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Evidence případů")
        nadpis.setObjectName("SectionTitle")
        layout.addWidget(nadpis)
        info = QLabel(
            "Evidence je anonymní. Neobsahuje jméno, osobní číslo, diagnózu "
            "ani zdravotnickou dokumentaci."
        )
        info.setObjectName("InfoText")
        info.setWordWrap(True)
        layout.addWidget(info)

        tlacitka = QHBoxLayout()
        self.novy_btn = QPushButton("Nový")
        self.upravit_btn = QPushButton("Upravit")
        self.odstranit_btn = QPushButton("Odstranit")
        tlacitka.addWidget(self.novy_btn)
        tlacitka.addWidget(self.upravit_btn)
        tlacitka.addWidget(self.odstranit_btn)
        tlacitka.addStretch()
        layout.addLayout(tlacitka)

        self.tabulka = QTableWidget(0, 6)
        self.tabulka.setHorizontalHeaderLabels(
            [
                "Datum uznání",
                "DPN",
                "Období DPN",
                "Ztížení společenského uplatnění",
                "Úmrtí",
                "Identifikátor",
            ]
        )
        self.tabulka.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabulka.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabulka.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabulka.verticalHeader().setVisible(False)
        self.tabulka.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tabulka.setMaximumHeight(_VYSKA_TABULKY)
        self.tabulka.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.tabulka.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tabulka.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        layout.addWidget(self.tabulka)

        self.formular = QWidget()
        form = QFormLayout(self.formular)
        self.datum_uznani = QDateEdit()
        self.datum_uznani.setCalendarPopup(True)
        self.datum_uznani.setDisplayFormat("dd.MM.yyyy")
        self.dpn_stav = QComboBox()
        self.zsu_stav = QComboBox()
        self.umrti_stav = QComboBox()
        for pole in (self.dpn_stav, self.zsu_stav, self.umrti_stav):
            for stav in STAVY_NASLEDKU:
                pole.addItem(stav, stav)
        self.zsu_datum_zadat = QCheckBox("Uvést datum prokázání")
        self.zsu_datum = QDateEdit()
        self.zsu_datum.setCalendarPopup(True)
        self.zsu_datum.setDisplayFormat("dd.MM.yyyy")
        self.umrti_datum_zadat = QCheckBox("Uvést datum úmrtí")
        self.umrti_datum = QDateEdit()
        self.umrti_datum.setCalendarPopup(True)
        self.umrti_datum.setDisplayFormat("dd.MM.yyyy")
        form.addRow("Datum uznání", self.datum_uznani)
        form.addRow("Pracovní neschopnost", self.dpn_stav)
        form.addRow("Ztížení společenského uplatnění", self.zsu_stav)
        form.addRow(self.zsu_datum_zadat, self.zsu_datum)
        form.addRow("Úmrtí v důsledku nemoci", self.umrti_stav)
        form.addRow(self.umrti_datum_zadat, self.umrti_datum)
        layout.addWidget(self.formular)

        obdobi_tlacitka = QHBoxLayout()
        self.pridat_obdobi_btn = QPushButton("Přidat období DPN")
        self.odebrat_obdobi_btn = QPushButton("Odebrat období DPN")
        obdobi_tlacitka.addWidget(self.pridat_obdobi_btn)
        obdobi_tlacitka.addWidget(self.odebrat_obdobi_btn)
        obdobi_tlacitka.addStretch()
        layout.addLayout(obdobi_tlacitka)
        self.obdobi = QTableWidget(0, 3)
        self.obdobi.setHorizontalHeaderLabels(["Zahájení", "Ukončení", "Probíhá"])
        self.obdobi.verticalHeader().setVisible(False)
        self.obdobi.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.obdobi, 1)

        ulozit_radek = QHBoxLayout()
        self.ulozit_btn = QPushButton("Uložit")
        self.ulozit_btn.setObjectName("PrimaryButton")
        self.zrusit_btn = QPushButton("Zrušit úpravy")
        ulozit_radek.addWidget(self.ulozit_btn)
        ulozit_radek.addWidget(self.zrusit_btn)
        ulozit_radek.addStretch()
        layout.addLayout(ulozit_radek)

        self.novy_btn.clicked.connect(self.novy)
        self.upravit_btn.clicked.connect(self.upravit)
        self.odstranit_btn.clicked.connect(self.odstranit)
        self.ulozit_btn.clicked.connect(self.ulozit)
        self.zrusit_btn.clicked.connect(self._zrusit)
        self.pridat_obdobi_btn.clicked.connect(self._pridat_obdobi)
        self.odebrat_obdobi_btn.clicked.connect(self._odebrat_obdobi)
        self.tabulka.itemSelectionChanged.connect(self._aktualizovat_tlacitka)
        self.tabulka.itemDoubleClicked.connect(lambda _item: self.upravit())
        self.dpn_stav.currentIndexChanged.connect(self._prepnout_pole)
        self.zsu_stav.currentIndexChanged.connect(self._prepnout_pole)
        self.umrti_stav.currentIndexChanged.connect(self._prepnout_pole)
        self.zsu_datum_zadat.toggled.connect(self._prepnout_pole)
        self.umrti_datum_zadat.toggled.connect(self._prepnout_pole)
        self._vychozi_formular()
        self.nacist()

    def nastavit_rozhodny_den(self, rozhodny_den: date) -> None:
        self._rozhodny = rozhodny_den

    def nacist(self) -> None:
        vybrany = self._vybrany_id()
        self.tabulka.setRowCount(0)
        for polozka in nacti_nemoci():
            self._pridat_radek(polozka)
        if vybrany is not None:
            self._vybrat(vybrany)
        self._aktualizovat_tlacitka()

    def has_unsaved_changes(self) -> bool:
        return self.formular.isEnabled() and self._snimek() != self._baseline

    def confirm_leave(self) -> bool:
        if not self.has_unsaved_changes():
            return True
        decision = confirm_unsaved_editor_close(
            self,
            title="Nemoci související s prací",
            text=_NEULOZENE,
        )
        if decision == "cancel":
            return False
        if decision == "save":
            return self.ulozit()
        self._zrusit()
        return True

    def novy(self) -> None:
        if not self.confirm_leave():
            return
        self._nemoc_id = None
        self._vychozi_formular()
        self.formular.setEnabled(True)
        self.obdobi.setEnabled(True)
        self._prepnout_pole()
        self._baseline = self._snimek()
        self._aktualizovat_tlacitka()

    def upravit(self) -> None:
        if len(self.tabulka.selectionModel().selectedRows()) != 1:
            return
        if not self.confirm_leave():
            return
        nemoc_id = self._vybrany_id()
        if nemoc_id is None:
            return
        polozka = next((item for item in nacti_nemoci() if item.id == nemoc_id), None)
        if polozka is None:
            return
        self._nacist_formular(polozka)
        self.formular.setEnabled(True)
        self.obdobi.setEnabled(True)
        self._prepnout_pole()
        self._baseline = self._snimek()
        self._aktualizovat_tlacitka()

    def ulozit(self) -> bool:
        try:
            nemoc_id = ulozit_nemoc(
                datum_uznani=_z_qdate(self.datum_uznani.date()),
                rozhodny_den=self._rozhodny,
                nemoc_id=self._nemoc_id,
                obdobi_dpn=self._obdobi_z_formuláře(),
                dpn_stav=self.dpn_stav.currentData() or STAV_NEZJISTENO,
                zsu_stav=self.zsu_stav.currentData() or STAV_NEZJISTENO,
                zsu_datum=self._volitelne_datum(self.zsu_datum_zadat, self.zsu_datum),
                umrti_stav=self.umrti_stav.currentData() or STAV_NEZJISTENO,
                umrti_datum=self._volitelne_datum(self.umrti_datum_zadat, self.umrti_datum),
            )
        except (NemocChyba, ValueError) as chyba:
            QMessageBox.warning(self, "Nemoci související s prací", str(chyba))
            return False
        self._nemoc_id = nemoc_id
        self.nacist()
        self._vybrat(nemoc_id)
        self.formular.setEnabled(False)
        self.obdobi.setEnabled(False)
        self._prepnout_pole()
        self._baseline = self._snimek()
        if self._po_ulozeni is not None:
            self._po_ulozeni()
        return True

    def odstranit(self) -> None:
        if len(self.tabulka.selectionModel().selectedRows()) != 1:
            return
        if not self.confirm_leave():
            return
        nemoc_id = self._vybrany_id()
        if nemoc_id is None:
            return
        odpoved = QMessageBox.question(
            self,
            "Nemoci související s prací",
            "Odstranit vybraný anonymní případ?",
        )
        if odpoved != QMessageBox.StandardButton.Yes:
            return
        try:
            smazat_nemoc(nemoc_id)
        except NemocChyba as chyba:
            QMessageBox.warning(self, "Nemoci související s prací", str(chyba))
            return
        self._vychozi_formular()
        self.nacist()
        if self._po_ulozeni is not None:
            self._po_ulozeni()

    def _zrusit(self) -> None:
        self._vychozi_formular()
        self._aktualizovat_tlacitka()

    def _vychozi_formular(self) -> None:
        self._blokovat = True
        self._nemoc_id = None
        self.datum_uznani.setDate(_do_qdate(self._rozhodny))
        self.dpn_stav.setCurrentIndex(self.dpn_stav.findData(STAV_NEZJISTENO))
        self.zsu_stav.setCurrentIndex(self.zsu_stav.findData(STAV_NEZJISTENO))
        self.umrti_stav.setCurrentIndex(self.umrti_stav.findData(STAV_NEZJISTENO))
        self.zsu_datum_zadat.setChecked(False)
        self.umrti_datum_zadat.setChecked(False)
        self.zsu_datum.setDate(_do_qdate(self._rozhodny))
        self.umrti_datum.setDate(_do_qdate(self._rozhodny))
        self.obdobi.setRowCount(0)
        self.formular.setEnabled(False)
        self.obdobi.setEnabled(False)
        self._blokovat = False
        self._prepnout_pole()
        self._baseline = self._snimek()

    def _nacist_formular(self, polozka: UlozenaNemoc) -> None:
        self._blokovat = True
        self._nemoc_id = polozka.id
        nemoc = polozka.nemoc
        self.datum_uznani.setDate(_do_qdate(nemoc.datum_uznani))
        self.dpn_stav.setCurrentIndex(self.dpn_stav.findData(nemoc.dpn_stav))
        self.zsu_stav.setCurrentIndex(self.zsu_stav.findData(nemoc.zsu_stav))
        self.umrti_stav.setCurrentIndex(self.umrti_stav.findData(nemoc.umrti_stav))
        self.zsu_datum_zadat.setChecked(nemoc.zsu_datum is not None)
        self.umrti_datum_zadat.setChecked(nemoc.umrti_datum is not None)
        self.zsu_datum.setDate(_do_qdate(nemoc.zsu_datum or self._rozhodny))
        self.umrti_datum.setDate(_do_qdate(nemoc.umrti_datum or self._rozhodny))
        self.obdobi.setRowCount(0)
        for obdobi in nemoc.obdobi_dpn:
            self._pridat_obdobi(obdobi.zahajeni, obdobi.ukonceni)
        self._blokovat = False
        self._prepnout_pole()

    def _pridat_radek(self, polozka: UlozenaNemoc) -> None:
        radek = self.tabulka.rowCount()
        self.tabulka.insertRow(radek)
        nemoc = polozka.nemoc
        obdobi = ", ".join(
            (
                f"{_datum_text(item.zahajeni)}–{_datum_text(item.ukonceni)}"
                if item.ukonceni is not None
                else f"{_datum_text(item.zahajeni)}–probíhá"
            )
            for item in nemoc.obdobi_dpn
        )
        hodnoty = (
            _datum_text(nemoc.datum_uznani),
            nemoc.dpn_stav,
            obdobi,
            nemoc.zsu_stav,
            nemoc.umrti_stav,
            str(polozka.id),
        )
        for sloupec, hodnota in enumerate(hodnoty):
            bunka = QTableWidgetItem(hodnota)
            if sloupec == 0:
                bunka.setData(Qt.ItemDataRole.UserRole, polozka.id)
            self.tabulka.setItem(radek, sloupec, bunka)

    def _pridat_obdobi(
        self,
        zahajeni: date | None = None,
        ukonceni: date | None = None,
    ) -> None:
        if not isinstance(zahajeni, date):
            zahajeni = None
        if not isinstance(ukonceni, date):
            ukonceni = None
        if not self.formular.isEnabled() and zahajeni is None:
            return
        radek = self.obdobi.rowCount()
        self.obdobi.insertRow(radek)
        start = QDateEdit()
        start.setCalendarPopup(True)
        start.setDisplayFormat("dd.MM.yyyy")
        start.setDate(_do_qdate(zahajeni or self._rozhodny))
        konec = QDateEdit()
        konec.setCalendarPopup(True)
        konec.setDisplayFormat("dd.MM.yyyy")
        konec.setDate(_do_qdate(ukonceni or self._rozhodny))
        probiha = QCheckBox()
        probiha.setChecked(ukonceni is None and zahajeni is not None)
        if zahajeni is None:
            probiha.setChecked(False)
        konec.setEnabled(not probiha.isChecked())
        probiha.toggled.connect(lambda checked, pole=konec: pole.setEnabled(not checked))
        self.obdobi.setCellWidget(radek, 0, start)
        self.obdobi.setCellWidget(radek, 1, konec)
        self.obdobi.setCellWidget(radek, 2, probiha)

    def _odebrat_obdobi(self) -> None:
        radek = self.obdobi.currentRow()
        if radek < 0:
            radek = self.obdobi.rowCount() - 1
        if radek >= 0:
            self.obdobi.removeRow(radek)

    def _obdobi_z_formuláře(self) -> tuple[ObdobiDpnNemoci, ...]:
        if (self.dpn_stav.currentData() or STAV_NEZJISTENO) == STAV_NE:
            return ()
        vysledek = []
        for radek in range(self.obdobi.rowCount()):
            start = self.obdobi.cellWidget(radek, 0)
            konec = self.obdobi.cellWidget(radek, 1)
            probiha = self.obdobi.cellWidget(radek, 2)
            if not isinstance(start, QDateEdit) or not isinstance(konec, QDateEdit):
                continue
            ukonceni = None
            if not (isinstance(probiha, QCheckBox) and probiha.isChecked()):
                ukonceni = _z_qdate(konec.date())
            vysledek.append(ObdobiDpnNemoci(_z_qdate(start.date()), ukonceni))
        return tuple(vysledek)

    def _volitelne_datum(self, prepinac: QCheckBox, pole: QDateEdit) -> date | None:
        if not prepinac.isChecked():
            return None
        return _z_qdate(pole.date())

    def _prepnout_pole(self) -> None:
        if self._blokovat:
            return
        dpn_ne = (self.dpn_stav.currentData() or STAV_NEZJISTENO) == STAV_NE
        self.pridat_obdobi_btn.setEnabled(self.formular.isEnabled() and not dpn_ne)
        self.odebrat_obdobi_btn.setEnabled(self.formular.isEnabled() and not dpn_ne)
        self.obdobi.setEnabled(self.formular.isEnabled() and not dpn_ne)
        zsu_ano = (self.zsu_stav.currentData() or STAV_NEZJISTENO) == STAV_ANO
        umrti_ano = (self.umrti_stav.currentData() or STAV_NEZJISTENO) == STAV_ANO
        self.zsu_datum_zadat.setEnabled(zsu_ano)
        self.umrti_datum_zadat.setEnabled(umrti_ano)
        if not zsu_ano:
            self.zsu_datum_zadat.setChecked(False)
        if not umrti_ano:
            self.umrti_datum_zadat.setChecked(False)
        self.zsu_datum.setEnabled(zsu_ano and self.zsu_datum_zadat.isChecked())
        self.umrti_datum.setEnabled(umrti_ano and self.umrti_datum_zadat.isChecked())

    def _aktualizovat_tlacitka(self) -> None:
        jeden = len(self.tabulka.selectionModel().selectedRows()) == 1
        self.novy_btn.setEnabled(True)
        self.upravit_btn.setEnabled(jeden)
        self.odstranit_btn.setEnabled(jeden)
        self.ulozit_btn.setEnabled(self.formular.isEnabled())
        self.zrusit_btn.setEnabled(self.formular.isEnabled())

    def _vybrany_id(self) -> int | None:
        radky = self.tabulka.selectionModel().selectedRows()
        if len(radky) != 1:
            return None
        bunka = self.tabulka.item(radky[0].row(), 0)
        if bunka is None:
            return None
        hodnota = bunka.data(Qt.ItemDataRole.UserRole)
        return int(hodnota) if isinstance(hodnota, int) else None

    def _vybrat(self, nemoc_id: int) -> None:
        for radek in range(self.tabulka.rowCount()):
            bunka = self.tabulka.item(radek, 0)
            if bunka is not None and bunka.data(Qt.ItemDataRole.UserRole) == nemoc_id:
                self.tabulka.selectRow(radek)
                return

    def _snimek(self) -> tuple[object, ...]:
        obdobi = []
        for radek in range(self.obdobi.rowCount()):
            start = self.obdobi.cellWidget(radek, 0)
            konec = self.obdobi.cellWidget(radek, 1)
            probiha = self.obdobi.cellWidget(radek, 2)
            obdobi.append(
                (
                    start.date().toString("yyyy-MM-dd") if isinstance(start, QDateEdit) else "",
                    konec.date().toString("yyyy-MM-dd") if isinstance(konec, QDateEdit) else "",
                    bool(isinstance(probiha, QCheckBox) and probiha.isChecked()),
                )
            )
        return (
            self._nemoc_id,
            self.datum_uznani.date().toString("yyyy-MM-dd"),
            self.dpn_stav.currentData(),
            self.zsu_stav.currentData(),
            self.zsu_datum_zadat.isChecked(),
            self.zsu_datum.date().toString("yyyy-MM-dd"),
            self.umrti_stav.currentData(),
            self.umrti_datum_zadat.isChecked(),
            self.umrti_datum.date().toString("yyyy-MM-dd"),
            tuple(obdobi),
            self.formular.isEnabled(),
        )
