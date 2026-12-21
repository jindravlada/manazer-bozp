"""Panel Nadcházející události a úkoly."""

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
    ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
    ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
    ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION,
    ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
    ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
    ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
    ITEM_TYPE_AUDIT,
    ITEM_TYPE_EXTERNAL_AUDIT,
    ITEM_TYPE_EXTERNAL_AUDIT_NC,
    ITEM_TYPE_EXTERNAL_AUDIT_PKZ,
    ITEM_TYPE_INSPECTION,
    ITEM_TYPE_MEETING,
    ITEM_TYPE_OZO_CONTRACT,
    ITEM_TYPE_OZO_PERSON_CERTIFICATE,
    ITEM_TYPE_PERIODIC,
    ITEM_TYPE_QUALIFICATION_CERTIFICATE,
    ITEM_TYPE_STATE_SUPERVISION,
    ITEM_TYPE_TASK,
    ITEM_TYPE_YEARLY_PLAN_MONTH,
    AttentionItem,
    attention_item_identity,
    attention_item_is_overdue,
    due_then_priority_sort_int,
    priority_sort_rank,
)
from core.dashboard.attention_service import get_attention_items
from core.dashboard.widget_accident_duties import (
    polozky_bez_nevyizenych_povinnosti_urazu,
)
from core.dashboard.vyska_radku_tabulky import VyskaRadkuTabulky
from core.dashboard.widget_base import DashboardPanel
from core.widgets.typed_table_sort import (
    create_typed_item,
    enable_typed_sorting,
    sorting_paused,
    typed_int,
    typed_status,
    typed_text,
)

_TYPE_STABLE_PREFIX = {
    ITEM_TYPE_TASK: 1,
    ITEM_TYPE_AUDIT: 2,
    ITEM_TYPE_INSPECTION: 3,
    ITEM_TYPE_MEETING: 4,
    ITEM_TYPE_PERIODIC: 5,
    ITEM_TYPE_YEARLY_PLAN_MONTH: 6,
    ITEM_TYPE_OZO_CONTRACT: 7,
    ITEM_TYPE_OZO_PERSON_CERTIFICATE: 8,
    ITEM_TYPE_QUALIFICATION_CERTIFICATE: 9,
    ITEM_TYPE_EXTERNAL_AUDIT: 10,
    ITEM_TYPE_EXTERNAL_AUDIT_NC: 11,
    ITEM_TYPE_EXTERNAL_AUDIT_PKZ: 12,
    ITEM_TYPE_STATE_SUPERVISION: 13,
    ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE: 14,
    ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM: 15,
    ITEM_TYPE_ACCIDENT_SIGNED_RECORD: 16,
    ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION: 17,
    ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION: 18,
    ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS: 19,
}

_EMPTY_TEXT = "Nejsou evidovány žádné nadcházející události ani úkoly."

COL_TYPE = 0
COL_DUE = 1
COL_TITLE = 2
COL_PRIORITY = 3
COL_SOURCE = 4

_ROLE_ITEM = Qt.ItemDataRole.UserRole

# Kalendář / termíny: po termínu, blížící se, budoucí
_COLOR_OVERDUE = QColor("#d93025")
_COLOR_APPROACHING = QColor("#f0a000")
_COLOR_FUTURE = QColor("#1a73e8")
_APPROACHING_DAYS = 7


class UpcomingTasksWidget(DashboardPanel):
    """Historický název třídy; panel zobrazuje nadcházející události a úkoly."""

    def __init__(
        self,
        open_task_callback=None,
        open_attention_callback=None,
        open_agenda_callback=None,
    ):
        super().__init__("Nadcházející události a úkoly")
        self.open_task_callback = open_task_callback
        self.open_attention_callback = open_attention_callback
        self.open_agenda_callback = open_agenda_callback
        self._vynechat_povinnosti_urazu = False
        self._identity_k_vynechani: set[tuple] = set()

        self.empty_label = QLabel(_EMPTY_TEXT)
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )

        self.table = QTableWidget(0, 5)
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
        self.table.setColumnWidth(COL_TYPE, 130)
        self.table.setColumnWidth(COL_DUE, 150)
        self.table.setColumnWidth(COL_PRIORITY, 80)
        self.table.setColumnWidth(COL_SOURCE, 120)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.doubleClicked.connect(self._open_selected)
        self.table.itemSelectionChanged.connect(self._update_open_button)
        enable_typed_sorting(self.table)
        self._vyska_radku = VyskaRadkuTabulky(self.table, COL_TITLE)
        # Výchozí řazení Termín → Priorita (nejstarší / po termínu nahoře).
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

        self.agenda_button = QPushButton("Agenda")
        self.agenda_button.setToolTip("Společný přehled úkolů a událostí")
        if self.open_agenda_callback:
            self.agenda_button.clicked.connect(self.open_agenda_callback)
        else:
            self.agenda_button.setEnabled(False)

        buttons_layout.addWidget(self.open_button)
        buttons_layout.addWidget(self.agenda_button)
        buttons_layout.addStretch(1)

        self.layout.addWidget(self.empty_label, 1)
        self.layout.addWidget(self.table, 1)
        self.layout.addWidget(buttons)

        self.refresh()

    def nastav_vynechani_povinnosti_urazu(
        self,
        vynechat: bool,
        *,
        identity: set | frozenset | None = None,
        vynutit: bool = False,
    ) -> None:
        """Při viditelném panelu povinností ty položky v tomto přehledu nejsou."""
        vynechat = bool(vynechat)
        nove = set(identity or ())
        if (
            not vynutit
            and self._vynechat_povinnosti_urazu == vynechat
            and self._identity_k_vynechani == nove
        ):
            return
        self._vynechat_povinnosti_urazu = vynechat
        self._identity_k_vynechani = nove
        self.refresh()

    def _is_overdue(self, attention: AttentionItem, now: datetime) -> bool:
        return attention_item_is_overdue(attention, today=now.date())

    def _due_color(self, attention: AttentionItem, now: datetime) -> QColor | None:
        today = now.date()
        if attention_item_is_overdue(attention, today=today):
            return _COLOR_OVERDUE
        if attention.event_at is not None:
            if attention.event_at.date() <= today + timedelta(days=_APPROACHING_DAYS):
                return _COLOR_APPROACHING
            return _COLOR_FUTURE
        due_date = attention.due_date
        if due_date is None:
            return None
        if due_date <= today + timedelta(days=_APPROACHING_DAYS):
            return _COLOR_APPROACHING
        return _COLOR_FUTURE

    def _update_open_button(self) -> None:
        self.open_button.setEnabled(self._selected_item() is not None)

    def _selected_item(self) -> AttentionItem | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.table.item(rows[0].row(), COL_TYPE)
        if item is None:
            return None
        payload = item.data(_ROLE_ITEM)
        return payload if isinstance(payload, AttentionItem) else None

    def _open_selected(self, *_args) -> None:
        item = self._selected_item()
        if item is None:
            return
        if self.open_attention_callback:
            self.open_attention_callback(item)
            return
        if item.item_type == "task" and self.open_task_callback:
            self.open_task_callback(item.entity_id)

    def refresh(self) -> None:
        items = get_attention_items()
        if self._vynechat_povinnosti_urazu:
            items = polozky_bez_nevyizenych_povinnosti_urazu(items)
            if self._identity_k_vynechani:
                items = [
                    item
                    for item in items
                    if attention_item_identity(item) not in self._identity_k_vynechani
                ]
        self.table.setRowCount(0)

        if not items:
            self.empty_label.setText(_EMPTY_TEXT)
            self.empty_label.show()
            self.table.hide()
            self.open_button.setEnabled(False)
            return

        self.empty_label.hide()
        self.table.show()
        now = datetime.now()

        with sorting_paused(self.table):
            self.table.setRowCount(len(items))

            for row, attention in enumerate(items):
                visit_extra = 0
                identity_key = (attention.identity_key or "").strip()
                if identity_key:
                    visit_extra = abs(hash(identity_key)) % 100_000
                else:
                    visit_raw = (attention.open_metadata or {}).get("visit_date")
                    if visit_raw:
                        try:
                            from datetime import date as _date

                            visit_extra = (
                                _date.fromisoformat(str(visit_raw)).toordinal() % 100_000
                            )
                        except ValueError:
                            visit_extra = abs(hash(str(visit_raw))) % 100_000
                stable_id = (
                    _TYPE_STABLE_PREFIX.get(attention.item_type, 9) * 1_000_000_000
                    + int(attention.entity_id) * 100_000
                    + visit_extra
                )
                type_item = create_typed_item(
                    attention.type_label,
                    typed_text(attention.type_label),
                    stable_id=stable_id,
                )
                type_item.setData(_ROLE_ITEM, attention)
                type_item.setToolTip(attention.type_label)

                due_text = self._format_due_text(attention, now)
                due_for_sort = attention.event_at
                if due_for_sort is None and attention.due_date is not None:
                    due_for_sort = datetime.combine(attention.due_date, time.min)
                due_item = create_typed_item(
                    due_text,
                    typed_int(due_then_priority_sort_int(attention.priority, due_for_sort)),
                    stable_id=stable_id,
                )
                due_color = self._due_color(attention, now)
                if due_color is not None:
                    due_item.setForeground(QBrush(due_color))

                title_item = create_typed_item(
                    attention.title,
                    typed_text(attention.title),
                    stable_id=stable_id,
                )
                tooltip = (attention.detail_tooltip or "").strip()
                if tooltip:
                    title_item.setToolTip(tooltip)
                    due_item.setToolTip(tooltip)

                priority_rank = priority_sort_rank(attention.priority)
                priority_item = create_typed_item(
                    attention.priority or "—",
                    typed_status(priority_rank, label=attention.priority or ""),
                    stable_id=stable_id,
                )

                source_item = create_typed_item(
                    attention.source_label or "—",
                    typed_text(attention.source_label),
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

    def _format_due_text(self, attention: AttentionItem, now: datetime) -> str:
        if attention.event_at is not None:
            starts = attention.event_at
            text = (
                f"{starts.day}. {starts.month}. {starts.year} "
                f"{starts.hour}:{starts.minute:02d}"
            )
            if attention.ends_at is not None:
                ends = attention.ends_at
                text += f"–{ends.hour}:{ends.minute:02d}"
            if self._is_overdue(attention, now):
                return f"{text} (Po termínu)"
            return text

        due_date = attention.due_date
        if due_date is None:
            return "bez termínu"
        text = f"{due_date.day}. {due_date.month}. {due_date.year}"
        if self._is_overdue(attention, now):
            return f"{text} (Po termínu)"
        return text
