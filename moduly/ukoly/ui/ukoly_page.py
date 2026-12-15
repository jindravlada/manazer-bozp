from PySide6.QtGui import QHideEvent, QShowEvent
from PySide6.QtWidgets import (
    QMessageBox,
    QPushButton,
    QComboBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from core.widgets.filter_bar import FilterBar
from core.widgets.table_utils import configure_table_columns
from moduly.audity.ui.wrapping_toolbar import WrappingToolbar, follow_visible_width
from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
    is_accident_reporting_task_title,
)
from moduly.ukoly.sluzby.task_service import TaskReportingStateLocked, task_service
from moduly.ukoly.ui.task_delete_action import (
    DELETE_OUTCOME_DELETED,
    DELETE_OUTCOME_MISSING,
    confirm_delete_task,
)
from moduly.ukoly.ui.task_dialog import TaskDialog
from moduly.ukoly.ui.task_table import TaskTable


class UkolyPage(QWidget):
    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)

        self._toolbar = WrappingToolbar()
        toolbar = self._toolbar

        self.new_btn = QPushButton("Nové opatření")
        self.edit_btn = QPushButton("Upravit")
        self.completed_btn = QPushButton("Splněno")
        self.reopen_btn = QPushButton("Vrátit do aktivních")
        self.cancel_btn = QPushButton("Zrušit / netrvá")
        self.delete_btn = QPushButton("Smazat")
        self.delete_btn.setEnabled(False)
        self._dashboard_refresh_callback = None

        self.status_filter = QComboBox()
        self.status_filter.addItems(["Aktivní", "Ukončené", "Vše"])
        self.status_filter.currentIndexChanged.connect(self.refresh)

        legend = QLabel("Řádky: červená = po termínu, žlutá = čeká na kontrolu, zelená = ukončeno, šedá = zrušeno")

        toolbar.add_widget(self.new_btn)
        toolbar.add_widget(self.edit_btn)
        toolbar.add_widget(self.completed_btn)
        toolbar.add_widget(self.reopen_btn)
        toolbar.add_widget(self.cancel_btn)
        toolbar.add_widget(self.delete_btn)
        toolbar.add_stretch()
        toolbar.add_widget(QLabel("Zobrazit:"))
        toolbar.add_widget(self.status_filter)

        self.table = TaskTable()
        configure_table_columns(self.table, "tasks")

        self.text_filter = FilterBar(self.table)

        layout.addWidget(toolbar)
        layout.addWidget(self.text_filter)
        layout.addWidget(legend)
        layout.addWidget(self.table)

        self.new_btn.clicked.connect(self.new_task)
        self.edit_btn.clicked.connect(self.edit_selected_task)
        self.completed_btn.clicked.connect(self.mark_completed)
        self.reopen_btn.clicked.connect(self.reopen_selected_task)
        self.cancel_btn.clicked.connect(self.cancel_selected_task)
        self.delete_btn.clicked.connect(self.delete_selected_task)
        self.table.doubleClicked.connect(self.edit_selected_task)
        self.table.selectionModel().selectionChanged.connect(
            lambda *_args: self._sync_action_buttons()
        )

        self.refresh()

    def set_dashboard_refresh_callback(self, callback) -> None:
        self._dashboard_refresh_callback = callback

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        follow_visible_width(self._toolbar, self)
        self.table.clear_selection()

    def hideEvent(self, event: QHideEvent) -> None:
        self.table.clear_selection()
        super().hideEvent(event)

    def refresh(self):
        tasks = task_service.get_all_tasks()
        tasks = self._filter_tasks(tasks)

        self.table.load_tasks(tasks)
        configure_table_columns(self.table, "tasks")
        self.table.clear_selection()
        self._sync_action_buttons()
        self.text_filter.update_count()

    def _filter_tasks(self, tasks):
        mode = self.status_filter.currentText()

        if mode == "Aktivní":
            return [
                task for task in tasks
                if task.computed_status not in ["Ukončeno", "Zrušeno"]
            ]

        if mode == "Ukončené":
            return [
                task for task in tasks
                if task.computed_status in ["Ukončeno", "Zrušeno"]
            ]

        return tasks

    def _selected_task_id(self) -> int | None:
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            return None

        item = self.table.item(selected[0].row(), 0)
        if item is None:
            return None

        return int(item.text())

    def new_task(self):
        dialog = TaskDialog(self)
        dialog.exec()
        self.refresh()

    def edit_selected_task(self):
        task_id = self._selected_task_id()
        if task_id is None:
            QMessageBox.information(self, "Úkoly", "Vyberte opatření.")
            return

        self.open_task(task_id)

    def open_task(self, task_id: int):
        task = task_service.get_task_by_id(task_id)
        if task is None:
            QMessageBox.warning(self, "Úkoly", "Opatření nebylo nalezeno.")
            self.refresh()
            return

        dialog = TaskDialog(self, task=task)
        dialog.exec()
        self.refresh()

    def mark_completed(self):
        task_id = self._selected_task_id()
        if task_id is None:
            QMessageBox.information(self, "Úkoly", "Vyberte opatření.")
            return

        try:
            task_service.mark_completed(task_id)
        except TaskReportingStateLocked as error:
            QMessageBox.information(self, "Úkoly", str(error))
            return
        self.refresh()

    def reopen_selected_task(self):
        task_id = self._selected_task_id()
        if task_id is None:
            QMessageBox.information(self, "Úkoly", "Vyberte opatření.")
            return

        answer = QMessageBox.question(
            self,
            "Vrátit opatření",
            "Vrátit vybrané opatření zpět mezi aktivní?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if answer == QMessageBox.Yes:
            try:
                task_service.reopen_task(task_id)
            except TaskReportingStateLocked as error:
                QMessageBox.information(self, "Úkoly", str(error))
                return
            self.refresh()

    def cancel_selected_task(self):
        task_id = self._selected_task_id()
        if task_id is None:
            QMessageBox.information(self, "Úkoly", "Vyberte opatření.")
            return

        answer = QMessageBox.question(
            self,
            "Zrušit opatření",
            "Opravdu označit vybrané opatření jako zrušené / netrvá?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if answer == QMessageBox.Yes:
            try:
                task_service.cancel_task(task_id)
            except TaskReportingStateLocked as error:
                QMessageBox.information(self, "Úkoly", str(error))
                return
            self.refresh()

    def delete_selected_task(self) -> None:
        task_id = self._selected_task_id()
        if task_id is None:
            return

        outcome = confirm_delete_task(self, task_id)
        if outcome in {DELETE_OUTCOME_DELETED, DELETE_OUTCOME_MISSING}:
            self.refresh()
            self._refresh_related()

    def _sync_action_buttons(self) -> None:
        task_id = self._selected_task_id()
        task = task_service.get_task_by_id(task_id) if task_id is not None else None
        locked = task is not None and is_accident_reporting_task_title(task.title or "")
        self.completed_btn.setEnabled(not locked)
        self.reopen_btn.setEnabled(not locked)
        self.cancel_btn.setEnabled(not locked)
        self.delete_btn.setEnabled(task_id is not None and not locked)

    def _refresh_related(self) -> None:
        if callable(self._dashboard_refresh_callback):
            self._dashboard_refresh_callback()
