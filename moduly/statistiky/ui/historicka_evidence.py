"""Záložka Historická evidence.

Hranice živé evidence, importní balíček, náhled, import a dávky používají
existující služby. Náhled do databáze nezapisuje.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.widgets.editor_dialog_controller import confirm_unsaved_editor_close
from moduly.statistiky.sluzby.historicka_evidence import (
    HistorickaEvidenceChyba,
    nacti_davky,
    odstranit_davku,
)
from moduly.statistiky.sluzby.historicky_import import (
    HistorickyImportChyba,
    VysledekValidaceImportu,
    importovat_historicka_data,
    nahled_importu,
    vytvorit_importni_balicek,
    vytvorit_podklady_pro_externi_ai,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    ZazemiChyba,
    nacti_hranici_zive_evidence,
    ulozit_hranici_zive_evidence,
)

_NEULOZENE = "V historické evidenci jsou neuložené změny hranice. Chcete je uložit?"


def _z_qdate(hodnota: QDate) -> date:
    return date(hodnota.year(), hodnota.month(), hodnota.day())


def _do_qdate(hodnota: date) -> QDate:
    return QDate(hodnota.year, hodnota.month, hodnota.day)


class HistorickaEvidencePanel(QWidget):
    def __init__(
        self,
        dnes: date,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._dnes = dnes
        self._po_ulozeni = po_ulozeni
        self._baseline: tuple[bool, date] = (False, dnes)
        self._soubor: str | None = None
        self._nahled: VysledekValidaceImportu | None = None

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Historická evidence")
        nadpis.setObjectName("SectionTitle")
        layout.addWidget(nadpis)
        info = QLabel(
            "Hranice je první den živé evidence včetně. Dřívější dny patří "
            "k historické evidenci. Import před zápisem ověří celý soubor."
        )
        info.setObjectName("InfoText")
        info.setWordWrap(True)
        layout.addWidget(info)

        hranice = QHBoxLayout()
        self.hranice_stanovena = QCheckBox("Hranice živé evidence je stanovena")
        self.hranice = QDateEdit()
        self.hranice.setCalendarPopup(True)
        self.hranice.setDisplayFormat("d.M.yyyy")
        self.hranice.setDate(_do_qdate(dnes))
        self.ulozit_hranici_btn = QPushButton("Uložit hranici")
        self.ulozit_hranici_btn.setObjectName("PrimaryButton")
        hranice.addWidget(self.hranice_stanovena)
        hranice.addWidget(self.hranice)
        hranice.addWidget(self.ulozit_hranici_btn)
        hranice.addStretch()
        layout.addLayout(hranice)

        import_radek = QHBoxLayout()
        self.balicek_btn = QPushButton("Vytvořit importní balíček (ZIP)")
        self.podklady_btn = QPushButton("Vytvořit importní balíček (JSON)")
        self.vybrat_btn = QPushButton("Vybrat importní soubor")
        self.importovat_btn = QPushButton("Importovat")
        self.importovat_btn.setEnabled(False)
        import_radek.addWidget(self.balicek_btn)
        import_radek.addWidget(self.podklady_btn)
        import_radek.addWidget(self.vybrat_btn)
        import_radek.addWidget(self.importovat_btn)
        import_radek.addStretch()
        layout.addLayout(import_radek)

        self.soubor_label = QLabel("Importní soubor není vybraný.")
        self.soubor_label.setObjectName("MutedText")
        self.soubor_label.setWordWrap(True)
        layout.addWidget(self.soubor_label)
        self.validace = QPlainTextEdit()
        self.validace.setReadOnly(True)
        self.validace.setPlaceholderText("Náhled a výsledky validace se zobrazí po výběru souboru.")
        self.validace.setMaximumHeight(140)
        layout.addWidget(self.validace)

        davky_nadpis = QLabel("Importní dávky")
        davky_nadpis.setObjectName("SectionTitle")
        layout.addWidget(davky_nadpis)
        self.davky = QTableWidget(0, 3)
        self.davky.setHorizontalHeaderLabels(("Označení", "Založeno", "ID"))
        self.davky.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.davky.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.davky.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.davky.verticalHeader().setVisible(False)
        self.davky.setColumnHidden(2, True)
        header = self.davky.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.davky.setMaximumHeight(180)
        layout.addWidget(self.davky)
        self.smazat_davku_btn = QPushButton("Odstranit dávku")
        self.smazat_davku_btn.setEnabled(False)
        layout.addWidget(self.smazat_davku_btn)
        self.stav = QLabel()
        self.stav.setObjectName("MutedText")
        self.stav.setWordWrap(True)
        layout.addWidget(self.stav)
        layout.addStretch()

        self.hranice_stanovena.toggled.connect(self._prepnout_hranici)
        self.ulozit_hranici_btn.clicked.connect(self.ulozit_hranici)
        self.balicek_btn.clicked.connect(self.vytvorit_balicek)
        self.podklady_btn.clicked.connect(self.vytvorit_podklady)
        self.vybrat_btn.clicked.connect(self.vybrat_soubor)
        self.importovat_btn.clicked.connect(self.importovat)
        self.davky.itemSelectionChanged.connect(self._obnovit_tlacitka)
        self.smazat_davku_btn.clicked.connect(self.smazat_davku)
        self.nacist()

    def has_unsaved_changes(self) -> bool:
        return self._aktualni_hranice() != self._baseline

    def confirm_leave(self) -> bool:
        if not self.has_unsaved_changes():
            return True
        decision = confirm_unsaved_editor_close(
            self,
            title="Historická evidence",
            text=_NEULOZENE,
        )
        if decision == "cancel":
            return False
        if decision == "save":
            return self.ulozit_hranici()
        self.nacist()
        return True

    def nacist(self) -> None:
        hranice = nacti_hranici_zive_evidence()
        self.hranice_stanovena.setChecked(hranice is not None)
        self.hranice.setDate(_do_qdate(hranice or self._dnes))
        self.hranice.setEnabled(hranice is not None)
        self._baseline = self._aktualni_hranice()
        self._naplnit_davky()
        self.stav.setText("")

    def ulozit_hranici(self) -> bool:
        den = _z_qdate(self.hranice.date()) if self.hranice_stanovena.isChecked() else None
        try:
            ulozit_hranici_zive_evidence(den)
        except ZazemiChyba as exc:
            QMessageBox.warning(self, "Historická evidence", str(exc))
            return False
        self.nacist()
        self.stav.setText("Hranice živé evidence byla uložena.")
        QMessageBox.information(
            self,
            "Historická evidence",
            "Hranice živé evidence byla úspěšně uložena.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()
        return True

    def vytvorit_balicek(self) -> None:
        cil, _filtr = QFileDialog.getSaveFileName(
            self,
            "Vytvořit importní balíček",
            "importni_balicek_historicke_urazy.zip",
            "ZIP (*.zip)",
        )
        if not cil:
            return
        try:
            cesta = vytvorit_importni_balicek(cil)
        except OSError as exc:
            QMessageBox.warning(self, "Historická evidence", str(exc))
            return
        self.stav.setText(f"Importní balíček byl vytvořen: {cesta}")
        QMessageBox.information(
            self,
            "Historická evidence",
            "Importní balíček byl úspěšně vytvořen.",
        )

    def vytvorit_podklady(self) -> None:
        cil, _filtr = QFileDialog.getSaveFileName(
            self,
            "Vytvořit podklady pro externí AI",
            "podklady_historicke_urazy_externi_ai.json",
            "JSON (*.json)",
        )
        if not cil:
            return
        try:
            cesta = vytvorit_podklady_pro_externi_ai(cil)
        except OSError as exc:
            QMessageBox.warning(self, "Historická evidence", str(exc))
            return
        self.stav.setText(f"Podklady pro externí AI byly vytvořeny: {cesta}")
        QMessageBox.information(
            self,
            "Historická evidence",
            "Podklady pro externí AI byly úspěšně vytvořeny.",
        )

    def vybrat_soubor(self) -> None:
        zdroj, _filtr = QFileDialog.getOpenFileName(
            self,
            "Vybrat importní soubor",
            "",
            "JSON (*.json)",
        )
        if not zdroj:
            return
        self.zobrazit_nahled(zdroj)

    def zobrazit_nahled(self, zdroj: str) -> None:
        self._soubor = zdroj
        self.soubor_label.setText(f"Importní soubor: {zdroj}")
        self._nahled = nahled_importu(zdroj)
        self.validace.setPlainText(self._text_nahledu(self._nahled))
        self.importovat_btn.setEnabled(self._nahled.platny)

    def importovat(self) -> None:
        if self._soubor is None or self._nahled is None or not self._nahled.platny:
            return
        odpoved = QMessageBox.question(
            self,
            "Historická evidence",
            "Importovat ověřená historická data jako novou dávku?",
        )
        if odpoved != QMessageBox.StandardButton.Yes:
            return
        try:
            importovat_historicka_data(self._soubor)
        except (HistorickyImportChyba, HistorickaEvidenceChyba) as exc:
            QMessageBox.warning(self, "Historická evidence", str(exc))
            return
        self._soubor = None
        self._nahled = None
        self.soubor_label.setText("Importní soubor není vybraný.")
        self.validace.clear()
        self.importovat_btn.setEnabled(False)
        self._naplnit_davky()
        self.stav.setText("Historická data byla importována.")
        QMessageBox.information(
            self,
            "Historická evidence",
            "Historická data byla úspěšně importována.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()

    def smazat_davku(self) -> None:
        davka_id = self._vybrana_davka()
        if davka_id is None:
            return
        oznaceni = self.davky.item(self.davky.currentRow(), 0).text()
        odpoved = QMessageBox.question(
            self,
            "Historická evidence",
            f"Odstranit celou importní dávku „{oznaceni}“?",
        )
        if odpoved != QMessageBox.StandardButton.Yes:
            return
        try:
            odstranit_davku(davka_id)
        except HistorickaEvidenceChyba as exc:
            QMessageBox.warning(self, "Historická evidence", str(exc))
            return
        self._naplnit_davky()
        self.stav.setText("Importní dávka byla odstraněna.")
        QMessageBox.information(
            self,
            "Historická evidence",
            "Importní dávka byla úspěšně odstraněna.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()

    def _prepnout_hranici(self, stanovena: bool) -> None:
        self.hranice.setEnabled(stanovena)

    def _aktualni_hranice(self) -> tuple[bool, date]:
        return self.hranice_stanovena.isChecked(), _z_qdate(self.hranice.date())

    def _naplnit_davky(self) -> None:
        davky = nacti_davky()
        self.davky.setRowCount(len(davky))
        for radek, davka in enumerate(davky):
            self.davky.setItem(radek, 0, QTableWidgetItem(davka.oznaceni))
            self.davky.setItem(
                radek,
                1,
                QTableWidgetItem(davka.zalozeno.strftime("%d.%m.%Y %H:%M")),
            )
            polozka = QTableWidgetItem(str(davka.id))
            polozka.setData(Qt.ItemDataRole.UserRole, davka.id)
            self.davky.setItem(radek, 2, polozka)
        self._obnovit_tlacitka()

    def _obnovit_tlacitka(self) -> None:
        self.smazat_davku_btn.setEnabled(self._vybrana_davka() is not None)

    def _vybrana_davka(self) -> int | None:
        radek = self.davky.currentRow()
        if radek < 0:
            return None
        polozka = self.davky.item(radek, 2)
        if polozka is None:
            return None
        return int(polozka.data(Qt.ItemDataRole.UserRole))

    def _text_nahledu(self, vysledek: VysledekValidaceImportu) -> str:
        radky = [
            "Validace je v pořádku." if vysledek.platny else "Validace našla chyby.",
            f"Označení dávky: {vysledek.oznaceni or 'neuvedeno'}",
            f"Počet úrazů: {vysledek.pocet_urazu}",
            f"Počet souhrnů: {vysledek.pocet_souhrnu}",
            f"Počet vstupů: {vysledek.pocet_vstupu}",
        ]
        for polozka in vysledek.chyby:
            radky.append(f"Chyba {polozka.umisteni}: {polozka.zprava}")
        for polozka in vysledek.upozorneni:
            radky.append(f"Upozornění {polozka.umisteni}: {polozka.zprava}")
        return "\n".join(radky)
