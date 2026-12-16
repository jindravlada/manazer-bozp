"""Záložka přehledu a návrhu opakovaných DPN.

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
    CHYBA_EVIDENCE,
    STAV_OBDOBI_NEVZNIKLA,
    STAV_OBDOBI_PROBIHAJICI,
    STAV_OBDOBI_UKONCENA,
    ZDROJ_OPAKOVANE,
    ZDROJ_PRVOTNI,
    NavrhOpakovaneDpn,
    ObdobiChyba,
    accident_episode_service,
)

TAB_OPAKOVANE_DPN = "Opakované DPN"
_PODIL_SLOUPCU = (20, 20, 20, 25, 15)
_STRED_SLOUPCE = {1, 2, 3}

_STAV_TEXT = {
    STAV_OBDOBI_UKONCENA: "Ukončeno",
    STAV_OBDOBI_PROBIHAJICI: "Probíhá",
    STAV_OBDOBI_NEVZNIKLA: "Nevznikla",
}
_POTVRZENI_EVIDENCE = (
    f"{CHYBA_EVIDENCE}\n\n"
    "Odstraněním období se smaže i tato evidence. Chcete období odstranit?"
)


class TabOpakovaneDpn(QWidget):
    zmeneno = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._accident_id: int | None = None
        self._draft: list[NavrhOpakovaneDpn] = []
        self._formular_otevren = False
        self._editovany: int | None = None

        layout = QVBoxLayout(self)
        buttons = QHBoxLayout()
        self.pridat_button = QPushButton("Přidat další DPN")
        self.upravit_button = QPushButton("Upravit")
        self.odstranit_button = QPushButton("Odstranit")
        self.pridat_button.setEnabled(False)
        self.upravit_button.setEnabled(False)
        self.odstranit_button.setEnabled(False)
        buttons.addWidget(self.pridat_button)
        buttons.addWidget(self.upravit_button)
        buttons.addWidget(self.odstranit_button)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Období", "DPN od", "DPN do", "Počet kalendářních dnů", "Stav"]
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
        form_layout.addWidget(QLabel("DPN od:"))
        form_layout.addWidget(self.form_od)
        form_layout.addWidget(QLabel("DPN do:"))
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
        self._formular_otevren = False
        self._editovany = None
        self._formular.hide()
        if accident_id is None:
            return
        prehled = accident_episode_service.nacist_dpn(
            accident_id,
            rozhodny_den=date.today(),
        )
        for obdobi in prehled.obdobi:
            if obdobi.zdroj != ZDROJ_OPAKOVANE or obdobi.period_id is None:
                continue
            self._draft.append(
                NavrhOpakovaneDpn(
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
                "potvrdit_odstraneni_evidence": polozka.potvrdit_odstraneni_evidence,
            }
            for polozka in self._draft
        ]

    def ma_zobrazit_zalozku(self) -> bool:
        return self._formular_otevren or self.ma_opakovane_obdobi()

    def ma_opakovane_obdobi(self) -> bool:
        return any(not polozka.odstranit for polozka in self._draft)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rozloz_sloupce()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self._rozloz_sloupce()

    def lze_pridat(self, dpn_od: date | None, dpn_do: date | None) -> bool:
        if self._formular_otevren or dpn_od is None or dpn_do is None:
            return False
        return all(
            polozka.ukonceni is not None
            for polozka in self._draft
            if not polozka.odstranit
        )

    def stav_formulare(self) -> dict:
        if not self._formular_otevren:
            return {"otevren": False, "zahajeni": None, "ukonceni": None}
        return {
            "otevren": True,
            "zahajeni": self.form_od.get_date(),
            "ukonceni": self.form_do.get_date(),
        }

    def nastav_pridavani(self, povoleno: bool) -> None:
        self.pridat_button.setEnabled(povoleno)

    def zahajit_pridavani(self) -> None:
        self._editovany = None
        self._otevri_formular(None, None, "Přidat")

    def zahajit_upravu(self) -> None:
        index = self._index_vybrane_opakovane()
        if index is None:
            return
        polozka = self._draft[index]
        self._editovany = index
        self._otevri_formular(polozka.zahajeni, polozka.ukonceni, "Uložit úpravu")

    def dokonci_rozpracovane(self) -> bool:
        """Zařadí rozpracované období do návrhu. Při chybě formulář ponechá."""
        if not self._formular_otevren:
            return True
        self._potvrdit_formular()
        return not self._formular_otevren

    def zrusit_formular(self) -> None:
        self._formular_otevren = False
        self._editovany = None
        self._formular.hide()
        self.zmeneno.emit()

    def odstranit_vybrane(self) -> None:
        index = self._index_vybrane_opakovane()
        if index is None:
            return
        polozka = self._draft[index]
        potvrdit = False
        if polozka.period_id is not None and accident_episode_service.ma_evidenci_dpn(
            polozka.period_id
        ):
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Odstranit opakovanou DPN")
            box.setText(_POTVRZENI_EVIDENCE)
            potvrdit_button = box.addButton(
                "Odstranit",
                QMessageBox.ButtonRole.ActionRole,
            )
            zrusit_button = box.addButton(
                "Zrušit",
                QMessageBox.ButtonRole.ActionRole,
            )
            box.setDefaultButton(zrusit_button)
            box.exec()
            if box.clickedButton() is not potvrdit_button:
                return
            potvrdit = True
        kandidat = [
            NavrhOpakovaneDpn(
                period_id=polozka.period_id,
                zahajeni=polozka.zahajeni,
                ukonceni=polozka.ukonceni,
                odstranit=True,
                potvrdit_odstraneni_evidence=potvrdit,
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

    def obnov_prehled(
        self,
        *,
        accident_date: date | None,
        dpn_od: date | None,
        dpn_do: date | None,
        rozhodny_den: date,
    ):
        prehled = accident_episode_service.prehled_navrhu_dpn(
            accident_id=self._accident_id,
            accident_date=accident_date,
            dpn_od=dpn_od,
            dpn_do=dpn_do,
            opakovane=self.export_navrhu(),
            rozhodny_den=rozhodny_den,
        )
        self.table.setRowCount(len(prehled.obdobi))
        pouzite: set[int] = set()
        for row, obdobi in enumerate(prehled.obdobi):
            prvotni = obdobi.zdroj == ZDROJ_PRVOTNI
            nazev = "Prvotní" if prvotni else "Opakovaná"
            if prvotni:
                role = "prvotni"
            else:
                index = self._index_draftu(
                    obdobi.period_id,
                    obdobi.zahajeni,
                    obdobi.ukonceni,
                    pouzite,
                )
                if index is not None:
                    pouzite.add(index)
                role = "prvotni" if index is None else f"opakovane:{index}"
            hodnoty = [
                nazev,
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
                if prvotni:
                    font = QFont(item.font())
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(row, column, item)
        den = rozhodny_den.strftime("%d.%m.%Y")
        celkem = prehled.celkova_delka_k_rozhodnemu_dni
        text_celkem = "—" if celkem is None else str(celkem)
        self.celkem_label.setText(
            f"Celkem kalendářních dnů DPN k {den}: {text_celkem}"
        )
        self._obnov_tlacitka_radku()
        self._rozloz_sloupce()
        return prehled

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

    def _otevri_formular(self, zahajeni: date | None, ukonceni: date | None, titulek: str) -> None:
        self.form_od.set_date_value(zahajeni)
        self.form_do.set_date_value(ukonceni)
        self.potvrdit_button.setText(titulek)
        self._formular_otevren = True
        self._formular.show()
        self.form_od.setFocus()
        self.zmeneno.emit()

    def _potvrdit_formular(self) -> None:
        zahajeni = self.form_od.get_date()
        ukonceni = self.form_do.get_date()
        kandidat = list(self._draft)
        if self._editovany is None:
            kandidat.append(
                NavrhOpakovaneDpn(
                    period_id=None,
                    zahajeni=zahajeni,
                    ukonceni=ukonceni,
                )
            )
        else:
            puvodni = kandidat[self._editovany]
            kandidat[self._editovany] = NavrhOpakovaneDpn(
                period_id=puvodni.period_id,
                zahajeni=zahajeni,
                ukonceni=ukonceni,
                odstranit=puvodni.odstranit,
                potvrdit_odstraneni_evidence=puvodni.potvrdit_odstraneni_evidence,
            )
        if not self._overit(kandidat):
            return
        self._draft = kandidat
        self._formular_otevren = False
        self._editovany = None
        self._formular.hide()
        self.zmeneno.emit()

    def _overit(self, kandidat: list[NavrhOpakovaneDpn]) -> bool:
        try:
            accident_episode_service.overit_navrh_opakovane_dpn(
                accident_id=self._accident_id,
                accident_date=self._accident_date(),
                dpn_od=self._dpn_od(),
                dpn_do=self._dpn_do(),
                opakovane=kandidat,
                hospitalizace=self._navrh_hospitalizace(),
                stav_hospitalizace=self._stav_hospitalizace(),
            )
        except ObdobiChyba as chyba:
            QMessageBox.warning(self, "Opakovaná DPN", str(chyba))
            return False
        return True

    def _navrh_hospitalizace(self):
        tab = getattr(self.window(), "tab_hospitalizace", None)
        if tab is None:
            return None
        return tab.export_navrhu()

    def _stav_hospitalizace(self) -> str | None:
        tab = getattr(self.window(), "tab_uraz_widget", None)
        combo = getattr(tab, "stav_hospitalizace", None)
        if combo is None:
            return None
        return combo.currentText()

    def _accident_date(self) -> date | None:
        dialog = self.window()
        tab = getattr(dialog, "tab_uraz_widget", None)
        if tab is None:
            return None
        return tab.get_accident_date()

    def _dpn_od(self) -> date | None:
        dialog = self.window()
        tab = getattr(dialog, "tab_uraz_widget", None)
        if tab is None:
            return None
        return tab.dpn_od.get_date()

    def _dpn_do(self) -> date | None:
        dialog = self.window()
        tab = getattr(dialog, "tab_uraz_widget", None)
        if tab is None:
            return None
        return tab.dpn_do.get_date()

    def _index_vybrane_opakovane(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        role = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(role, str) or not role.startswith("opakovane:"):
            return None
        return int(role.split(":", 1)[1])

    def _index_draftu(
        self,
        period_id: int | None,
        zahajeni: date,
        ukonceni: date | None,
        pouzite: set[int],
    ) -> int | None:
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
        opakovana = self._index_vybrane_opakovane() is not None
        self.upravit_button.setEnabled(opakovana)
        self.odstranit_button.setEnabled(opakovana)


def _sirky_sloupcu(sirka: int, minima: list[int]) -> list[int]:
    """Rozdělí šířku v poměru sloupců a nenechá záhlaví užší než jeho text."""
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
