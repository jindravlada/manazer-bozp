"""Potvrzení a smazání úkolu. Stejná pravidla pro Agendu i modul Úkoly."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QWidget

from moduly.ukoly.sluzby.task_service import (
    TASK_NOT_FOUND_MESSAGE,
    TaskDeleteBlocked,
    task_service,
)

DELETE_OUTCOME_DELETED = "deleted"
DELETE_OUTCOME_MISSING = "missing"
DELETE_OUTCOME_BLOCKED = "blocked"
DELETE_OUTCOME_DECLINED = "declined"


def confirm_delete_task(parent: QWidget, task_id: int) -> str:
    """Vrátí výsledek dialogu. Smazání provede jen služba, a jen když je přípustné."""
    task = task_service.get_task_by_id(task_id)
    reasons = task_service.deletion_reasons(task_id)
    if reasons:
        QMessageBox.warning(parent, "Smazat úkol", "\n".join(reasons))
        if TASK_NOT_FOUND_MESSAGE in reasons:
            return DELETE_OUTCOME_MISSING
        return DELETE_OUTCOME_BLOCKED

    title = task.title if task is not None else ""
    answer = QMessageBox.question(
        parent,
        "Smazat úkol",
        f"Opravdu trvale smazat úkol „{title}“?\n\nTato operace je nevratná.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return DELETE_OUTCOME_DECLINED

    try:
        task_service.delete_task(task_id)
    except TaskDeleteBlocked as error:
        QMessageBox.warning(parent, "Smazat úkol", str(error))
        return DELETE_OUTCOME_BLOCKED
    return DELETE_OUTCOME_DELETED
