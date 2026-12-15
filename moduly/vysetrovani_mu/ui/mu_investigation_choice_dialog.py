"""Výběr vyšetřovacího spisu, když má pracovní úraz více vyšetřování."""

from __future__ import annotations

import json
from datetime import date, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from moduly.vysetrovani_mu.constants import (
    MU_STATUS_DOKONCENO,
    MU_STATUS_ODLOZENO,
    MU_STATUS_PROBIHA,
)

CHOICE_HEADERS = (
    "Číslo",
    "Název",
    "Datum zahájení",
    "Datum ukončení",
    "Vedoucí vyšetřování",
    "Stav",
)
_OPEN_STATUSES = (MU_STATUS_PROBIHA, MU_STATUS_ODLOZENO)
_EMPTY = "—"


def sorted_investigations_for_choice(investigations) -> list:
    """Nedokončené spisy nahoře, v obou skupinách od nejnovějšího zahájení."""
    return sorted(investigations, key=_choice_sort_key)


def investigation_end_date(investigation) -> date | None:
    """Datum ukončení jen u dokončeného spisu. U probíhajícího se neukazuje."""
    if (getattr(investigation, "status", "") or "") != MU_STATUS_DOKONCENO:
        return None
    raw = getattr(investigation, "zaver_json", "") or ""
    try:
        payload = json.loads(raw) if isinstance(raw, str) else {}
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    value = payload.get("uzavreni_datum")
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _choice_sort_key(investigation) -> tuple:
    status = getattr(investigation, "status", "") or ""
    unfinished = status in _OPEN_STATUSES
    started = getattr(investigation, "started_at", None)
    ordinal = started.toordinal() if isinstance(started, date) else date.min.toordinal()
    record_id = getattr(investigation, "id", None)
    if isinstance(record_id, bool) or not isinstance(record_id, int):
        record_id = 0
    return (0 if unfinished else 1, -ordinal, -record_id)


def _display_date(value: date | None) -> str:
    if value is None:
        return _EMPTY
    return value.strftime("%d.%m.%Y")


def _display_text(value: str | None) -> str:
    text = str(value or "").strip()
    return text or _EMPTY


class MuInvestigationChoiceDialog(QDialog):
    """Tabulka spisů jednoho úrazu. Otevřít vyžaduje právě jeden vybraný řádek."""

    def __init__(self, parent=None, investigations=()):
        super().__init__(parent)
        self.selected_id: int | None = None
        self._investigations = sorted_investigations_for_choice(investigations)

        self.setWindowTitle("Vyšetřování MU")
        self.resize(920, 420)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "K tomuto pracovnímu úrazu je evidováno více vyšetřování. "
            "Vyberte spis, který chcete otevřít."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.table = QTableWidget()
        self.table.setColumnCount(len(CHOICE_HEADERS))
        self.table.setHorizontalHeaderLabels(list(CHOICE_HEADERS))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.verticalHeader().setMinimumSectionSize(24)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column in (0, 2, 3, 4, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setRowCount(len(self._investigations))
        for row, investigation in enumerate(self._investigations):
            record_id = getattr(investigation, "id", None)
            values = (
                _display_text(getattr(investigation, "number", "")),
                _display_text(getattr(investigation, "title", "")),
                _display_date(getattr(investigation, "started_at", None)),
                _display_date(investigation_end_date(investigation)),
                _display_text(getattr(investigation, "lead_thp_worker_name", "")),
                _display_text(getattr(investigation, "status", "")),
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column == 0 and isinstance(record_id, int) and not isinstance(record_id, bool):
                    item.setData(Qt.ItemDataRole.UserRole, record_id)
                self.table.setItem(row, column, item)
        layout.addWidget(self.table)

        buttons = QDialogButtonBox(self)
        self.open_button = QPushButton("Otevřít")
        self.open_button.setDefault(True)
        self.open_button.setEnabled(False)
        self.close_button = QPushButton("Zavřít")
        buttons.addButton(self.open_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.close_button, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(buttons)

        self.table.selectionModel().selectionChanged.connect(self._update_open_button)
        self.table.itemDoubleClicked.connect(self._choose_clicked)
        self.open_button.clicked.connect(self._choose_selected)
        self.close_button.clicked.connect(self.reject)
        if self._investigations:
            self.table.selectRow(0)
        self._update_open_button()

    def _selected_investigation_id(self) -> int | None:
        selected = self.table.selectionModel().selectedRows()
        if len(selected) != 1:
            return None
        item = self.table.item(selected[0].row(), 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return value

    def _update_open_button(self, *_args) -> None:
        self.open_button.setEnabled(self._selected_investigation_id() is not None)

    def _choose_clicked(self, item: QTableWidgetItem) -> None:
        if item is None:
            return
        self.table.selectRow(item.row())
        self._choose_selected()

    def _choose_selected(self) -> None:
        investigation_id = self._selected_investigation_id()
        if investigation_id is None:
            return
        self.selected_id = investigation_id
        self.accept()
