"""Panel nevyřízených povinností Knihy úrazů.

Čte hotovou kolekci upozornění. Povinnost znovu nepočítá a novou evidenci
nezakládá. Ručně založený úkol, i když míří na úraz, sem nepatří.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QWidget,
)

from core.dashboard.attention_item import (
    ACCIDENT_ATTENTION_ITEM_TYPES,
    ITEM_TYPE_TASK,
    AttentionItem,
    attention_item_identity,
    attention_item_is_overdue,
    due_then_priority_sort_int,
    priority_sort_rank,
)
from core.dashboard.attention_service import get_attention_items
from core.dashboard.vyska_radku_tabulky import VyskaRadkuTabulky
from core.dashboard.widget_base import DashboardPanel
from core.theme.status_colors import STATUS_DONE_TEXT
from core.widgets.typed_table_sort import (
    create_typed_item,
    enable_typed_sorting,
    sorting_paused,
    typed_int,
    typed_status,
    typed_text,
)
from moduly.ukoly.sluzby.task_service import task_service

NAZEV_PANELU = "Pracovní úrazy – nevyřízené povinnosti"
TEXT_PRAZDNY = "Žádné nevyřízené povinnosti"
TEXT_BEZ_TERMINU = "bez termínu"

# Stejné barvy termínu jako panel Nadcházející.
_COLOR_OVERDUE = QColor("#d93025")
_COLOR_APPROACHING = QColor("#f0a000")
_COLOR_FUTURE = QColor("#1a73e8")
_APPROACHING_DAYS = 7

COL_TYPE = 0
COL_DUE = 1
COL_TITLE = 2
COL_PRIORITY = 3
COL_SOURCE = 4
_ROLE_ITEM = Qt.ItemDataRole.UserRole


def _je_automaticky_ukol_knihy_urazu(item: AttentionItem, task) -> bool:
    """Souhrnné hlášení, odeslání záznamu a ověření druhu. Ruční úkol ne."""
    if item.item_type != ITEM_TYPE_TASK or task is None:
        return False
    if getattr(task, "completed", False) or getattr(task, "canceled", False):
        return False
    from core.shared.constants import ENTITY_ACCIDENT
    from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
        is_accident_reporting_task_title,
    )
    from moduly.kniha_urazu.sluzby.accident_service import (
        is_verify_accident_kind_task_title,
    )

    if (getattr(task, "source_module", None) or "") != ENTITY_ACCIDENT:
        return False
    if getattr(task, "source_record_id", None) is None:
        return False
    title = item.title or ""
    return is_accident_reporting_task_title(title) or is_verify_accident_kind_task_title(
        title
    )


def polozky_nevyizenych_povinnosti_urazu(
    items: list[AttentionItem],
    *,
    ukoly: dict | None = None,
) -> list[AttentionItem]:
    """Automatická upozornění a automatické úkoly Knihy úrazů z dané kolekce."""
    if ukoly is None:
        task_ids = [
            int(item.source_id)
            for item in items
            if item.item_type == ITEM_TYPE_TASK and item.source_id is not None
        ]
        ukoly = {}
        if task_ids:
            for task in task_service.get_tasks_by_ids(task_ids):
                if task.id is not None:
                    ukoly[int(task.id)] = task
    vybrane: list[AttentionItem] = []
    for item in items:
        if item.item_type in ACCIDENT_ATTENTION_ITEM_TYPES:
            vybrane.append(item)
            continue
        task = None
        if item.item_type == ITEM_TYPE_TASK and item.source_id is not None:
            task = ukoly.get(int(item.source_id))
        if _je_automaticky_ukol_knihy_urazu(item, task):
            vybrane.append(item)
    return vybrane


def polozky_bez_nevyizenych_povinnosti_urazu(
    items: list[AttentionItem],
    *,
    ukoly: dict | None = None,
) -> list[AttentionItem]:
    """Stejná kolekce bez položek samostatného panelu povinností.

    Výběr je `polozky_nevyizenych_povinnosti_urazu`, identita
    `attention_item_identity`. Ruční úkol úrazu v kolekci zůstává.
    """
    vynechat = {
        attention_item_identity(item)
        for item in polozky_nevyizenych_povinnosti_urazu(items, ukoly=ukoly)
    }
    return [item for item in items if attention_item_identity(item) not in vynechat]


def uraz_id_automatickeho_ukolu(item: AttentionItem, task) -> int | None:
    """Úraz automatického úkolu. Upozornění úrazu sem nepatří, mají vlastní otevření."""
    if not _je_automaticky_ukol_knihy_urazu(item, task):
        return None
    return int(task.source_record_id)


def _ma_termin(item: AttentionItem) -> bool:
    return item.event_at is not None or item.due_date is not None


def barva_terminu_povinnosti(item: AttentionItem, today) -> QColor:
    """Termín jako v Nadcházejících. Bez data oranžově, nikdy jako po termínu."""
    if not _ma_termin(item):
        return _COLOR_APPROACHING
    if attention_item_is_overdue(item, today=today):
        return _COLOR_OVERDUE
    if item.event_at is not None:
        rozhodny = item.event_at.date()
    else:
        rozhodny = item.due_date
    if rozhodny is not None and rozhodny <= today + timedelta(days=_APPROACHING_DAYS):
        return _COLOR_APPROACHING
    return _COLOR_FUTURE


def text_terminu_povinnosti(item: AttentionItem, today) -> str:
    """Bez data jen „bez termínu“. Označení po termínu vzniká jen u skutečného data."""
    if item.event_at is not None:
        starts = item.event_at
        text = (
            f"{starts.day}. {starts.month}. {starts.year} "
            f"{starts.hour}:{starts.minute:02d}"
        )
        if item.ends_at is not None:
            ends = item.ends_at
            text += f"–{ends.hour}:{ends.minute:02d}"
        if attention_item_is_overdue(item, today=today):
            return f"{text} (Po termínu)"
        return text
    if item.due_date is None:
        return TEXT_BEZ_TERMINU
    text = f"{item.due_date.day}. {item.due_date.month}. {item.due_date.year}"
    if attention_item_is_overdue(item, today=today):
        return f"{text} (Po termínu)"
    return text


class AccidentDutiesWidget(DashboardPanel):
    """Nevyřízené automatické povinnosti Knihy úrazů."""

    def __init__(
        self,
        open_attention_callback=None,
        open_accident_callback=None,
    ) -> None:
        super().__init__(NAZEV_PANELU)
        self.open_attention_callback = open_attention_callback
        self.open_accident_callback = open_accident_callback

        self.empty_label = QLabel(TEXT_PRAZDNY)
        self.empty_label.setObjectName("PrazdnyStavPovinnostiUrazu")
        self.empty_label.setWordWrap(True)
        self.empty_label.setStyleSheet(
            f"color: {STATUS_DONE_TEXT}; font-weight: 600;"
        )
        self.empty_label.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )

        self.table = QTableWidget(0, 5)
        self.table.setObjectName("TabulkaPovinnostiUrazu")
        self.table.setHorizontalHeaderLabels(
            ["Typ", "Termín", "Název", "Priorita", "Zdroj"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COL_TITLE, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(COL_TYPE, 160)
        self.table.setColumnWidth(COL_DUE, 150)
        self.table.setColumnWidth(COL_PRIORITY, 80)
        self.table.setColumnWidth(COL_SOURCE, 120)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.doubleClicked.connect(self._open_selected)
        self.table.itemSelectionChanged.connect(self._update_open_button)
        enable_typed_sorting(self.table)
        self._vyska_radku = VyskaRadkuTabulky(self.table, COL_TITLE)
        self.table.horizontalHeader().setSortIndicator(
            COL_DUE,
            Qt.SortOrder.AscendingOrder,
        )

        buttons = QWidget()
        buttons_layout = QHBoxLayout(buttons)
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout.setSpacing(8)
        self.open_button = QPushButton("Otevřít")
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self._open_selected)
        buttons_layout.addWidget(self.open_button)
        buttons_layout.addStretch(1)

        self.layout.addWidget(self.empty_label, 1)
        self.layout.addWidget(self.table, 1)
        self.layout.addWidget(buttons)
        self.setMinimumHeight(280)
        self.refresh()

    def _selected_item(self) -> AttentionItem | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        cell = self.table.item(rows[0].row(), COL_TYPE)
        if cell is None:
            return None
        payload = cell.data(_ROLE_ITEM)
        return payload if isinstance(payload, AttentionItem) else None

    def _update_open_button(self) -> None:
        self.open_button.setEnabled(self._selected_item() is not None)

    def _open_selected(self, *_args) -> None:
        item = self._selected_item()
        if item is None:
            return
        if item.item_type == ITEM_TYPE_TASK:
            task = task_service.get_task_by_id(int(item.source_id))
            accident_id = uraz_id_automatickeho_ukolu(item, task)
            if accident_id is not None and self.open_accident_callback:
                self.open_accident_callback(accident_id)
            return
        if self.open_attention_callback:
            self.open_attention_callback(item)

    def refresh(self) -> None:
        items = polozky_nevyizenych_povinnosti_urazu(get_attention_items())
        self.identity_zobrazenych = {
            attention_item_identity(item) for item in items
        }
        self.title_label.setText(f"{NAZEV_PANELU} ({len(items)})")
        self.table.setRowCount(0)
        if not items:
            self.empty_label.setText(TEXT_PRAZDNY)
            self.empty_label.show()
            self.table.hide()
            self.open_button.setEnabled(False)
            return

        self.empty_label.hide()
        self.table.show()
        today = datetime.now().date()
        with sorting_paused(self.table):
            self.table.setRowCount(len(items))
            for row, item in enumerate(items):
                stable_id = int(item.source_id or 0) * 100 + row
                type_item = create_typed_item(
                    item.type_label,
                    typed_text(item.type_label),
                    stable_id=stable_id,
                )
                type_item.setData(_ROLE_ITEM, item)
                type_item.setToolTip(item.type_label)

                due_for_sort = item.event_at
                if due_for_sort is None and item.due_date is not None:
                    due_for_sort = datetime.combine(item.due_date, time.min)
                due_text = text_terminu_povinnosti(item, today)
                due_item = create_typed_item(
                    due_text,
                    typed_int(due_then_priority_sort_int(item.priority, due_for_sort)),
                    stable_id=stable_id,
                )
                due_item.setForeground(QBrush(barva_terminu_povinnosti(item, today)))

                title_item = create_typed_item(
                    item.title,
                    typed_text(item.title),
                    stable_id=stable_id,
                )
                priority_rank = priority_sort_rank(item.priority)
                priority_item = create_typed_item(
                    item.priority or "—",
                    typed_status(priority_rank, label=item.priority or ""),
                    stable_id=stable_id,
                )
                source_item = create_typed_item(
                    item.source_label or "—",
                    typed_text(item.source_label),
                    stable_id=stable_id,
                )
                self.table.setItem(row, COL_TYPE, type_item)
                self.table.setItem(row, COL_DUE, due_item)
                self.table.setItem(row, COL_TITLE, title_item)
                self.table.setItem(row, COL_PRIORITY, priority_item)
                self.table.setItem(row, COL_SOURCE, source_item)
        if items:
            self.table.sortItems(COL_DUE, Qt.SortOrder.AscendingOrder)
        self._vyska_radku.po_naplneni()
        self._update_open_button()
