"""Bezpečné odebrání interní kopie přílohy."""

from __future__ import annotations

import importlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

_TMP = Path(tempfile.mkdtemp(prefix="attachment-safe-delete-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    import core.services.attachment_service as attachment_module

    importlib.reload(attachment_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from PySide6.QtWidgets import QApplication, QMessageBox

    from core.models.attachment import Attachment
    from core.models.attachment_staging import AttachmentStagingState
    from core.repositories.attachment_repository import AttachmentRepository
    from core.services.attachment_service import (
        ATTACHMENT_FILE_DELETE_WARNING,
        attachment_service,
    )
    from core.services.storage_service import storage_service
    from core.widgets.attachment_widget import AttachmentWidget
    from sqlalchemy.orm import Session

_APP = QApplication.instance() or QApplication([])


def _db_count() -> int:
    connection = sqlite3.connect(str(storage_service.database_path))
    try:
        return int(connection.execute("SELECT COUNT(*) FROM attachments").fetchone()[0])
    finally:
        connection.close()


class AttachmentSafeDelete1TestCase(unittest.TestCase):
    def setUp(self) -> None:
        connection = sqlite3.connect(str(storage_service.database_path))
        try:
            connection.execute("DELETE FROM attachments")
            connection.commit()
        finally:
            connection.close()
        self.repository = AttachmentRepository()
        self.outside = _TMP / f"outside-{uuid4().hex}"
        self.outside.write_text("puvodni", encoding="utf-8")

    def _internal_file(self, relative: str, text: str = "kopie") -> Path:
        path = storage_service.attachments_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _add_row(
        self,
        *,
        entity_type: str,
        entity_id: int,
        stored_path: str,
        original_path: str,
        filename: str = "priloha.txt",
    ) -> Attachment:
        return self.repository.add(
            Attachment(
                entity_type=entity_type,
                entity_id=entity_id,
                original_path=original_path,
                stored_path=stored_path,
                filename=filename,
            )
        )

    def test_delete_removes_only_internal_copy(self) -> None:
        source = self.outside
        created = attachment_service.add_file("accident", 1, str(source))
        internal = attachment_service.resolve_path(created)
        self.assertNotEqual(internal.resolve(), source.resolve())

        result = attachment_service.delete(created.id)

        self.assertTrue(result.removed)
        self.assertEqual(result.file_warning, "")
        self.assertFalse(internal.exists())
        self.assertTrue(source.is_file())
        self.assertEqual(source.read_text(encoding="utf-8"), "puvodni")
        self.assertEqual(_db_count(), 0)

    def test_shared_file_survives_until_last_link_of_any_entity(self) -> None:
        internal = self._internal_file("accident/3/spolecny.txt")
        first = self._add_row(
            entity_type="accident",
            entity_id=3,
            stored_path="accident/3/spolecny.txt",
            original_path=str(self.outside),
            filename="spolecny.txt",
        )
        second = self._add_row(
            entity_type="audit",
            entity_id=9,
            stored_path="accident/3/./spolecny.txt",
            original_path=str(self.outside),
            filename="spolecny.txt",
        )

        first_result = attachment_service.delete(first.id)
        self.assertTrue(first_result.removed)
        self.assertEqual(first_result.file_warning, "")
        self.assertTrue(internal.is_file())
        self.assertIsNotNone(self.repository.get_by_id(second.id))
        self.assertTrue(self.outside.is_file())

        second_result = attachment_service.delete(second.id)
        self.assertTrue(second_result.removed)
        self.assertFalse(internal.exists())
        self.assertTrue(self.outside.is_file())

    def test_link_created_before_release_keeps_file(self) -> None:
        internal = self._internal_file("accident/4/znovu.txt", "data")
        first = self._add_row(
            entity_type="accident",
            entity_id=4,
            stored_path="accident/4/znovu.txt",
            original_path=str(self.outside),
        )
        self.assertTrue(self.repository.delete(first.id))
        self._add_row(
            entity_type="mu_investigation",
            entity_id=4,
            stored_path="accident/4/znovu.txt",
            original_path=str(self.outside),
        )

        warning = attachment_service._release_unreferenced_internal_copy(
            "accident/4/znovu.txt"
        )

        self.assertIsNone(warning)
        self.assertTrue(internal.is_file())
        self.assertEqual(internal.read_text(encoding="utf-8"), "data")

    def test_invalid_path_and_outside_symlink_do_not_delete_target(self) -> None:
        absolute = self._add_row(
            entity_type="accident",
            entity_id=5,
            stored_path=str(self.outside),
            original_path=str(self.outside),
        )
        escaped = self._add_row(
            entity_type="accident",
            entity_id=5,
            stored_path="../outside/SENTINEL.txt",
            original_path=str(self.outside),
        )
        link = storage_service.attachments_dir / "accident" / "5" / "odkaz.txt"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(self.outside)
        linked = self._add_row(
            entity_type="accident",
            entity_id=5,
            stored_path="accident/5/odkaz.txt",
            original_path=str(self.outside),
            filename="odkaz.txt",
        )

        for row in (absolute, escaped, linked):
            result = attachment_service.delete(row.id)
            self.assertTrue(result.removed)
            self.assertEqual(result.file_warning, "")

        self.assertTrue(self.outside.is_file())
        self.assertTrue(link.is_symlink())
        self.assertEqual(_db_count(), 0)

    def test_internal_symlink_is_removed_without_its_target(self) -> None:
        target = self._internal_file("accident/6/cil.txt", "cil")
        link = storage_service.attachments_dir / "accident" / "6" / "odkaz.txt"
        link.symlink_to(target)
        row = self._add_row(
            entity_type="accident",
            entity_id=6,
            stored_path="accident/6/odkaz.txt",
            original_path=str(self.outside),
            filename="odkaz.txt",
        )

        result = attachment_service.delete(row.id)

        self.assertTrue(result.removed)
        self.assertEqual(result.file_warning, "")
        self.assertFalse(link.exists())
        self.assertTrue(target.is_file())
        self.assertEqual(target.read_text(encoding="utf-8"), "cil")
        self.assertTrue(self.outside.is_file())

    def test_commit_failure_keeps_row_and_file(self) -> None:
        created = attachment_service.add_file("accident", 7, str(self.outside))
        internal = attachment_service.resolve_path(created)
        with patch.object(Session, "commit", side_effect=RuntimeError("commit fail")):
            with self.assertRaisesRegex(RuntimeError, "commit fail"):
                attachment_service.delete(created.id)
        self.assertTrue(internal.is_file())
        self.assertTrue(self.outside.is_file())
        self.assertEqual(_db_count(), 1)
        self.assertIsNotNone(self.repository.get_by_id(created.id))

    def test_unlink_failure_keeps_file_and_returns_warning(self) -> None:
        created = attachment_service.add_file("accident", 8, str(self.outside))
        internal = attachment_service.resolve_path(created)
        with patch.object(Path, "unlink", side_effect=OSError("denied")):
            result = attachment_service.delete(created.id)
        self.assertTrue(result.removed)
        self.assertEqual(result.file_warning, ATTACHMENT_FILE_DELETE_WARNING)
        self.assertTrue(internal.is_file())
        self.assertEqual(_db_count(), 0)

    def test_staged_remove_uses_same_rules(self) -> None:
        internal = self._internal_file("accident/9/sdilene.txt")
        first = self._add_row(
            entity_type="accident",
            entity_id=9,
            stored_path="accident/9/sdilene.txt",
            original_path=str(self.outside),
        )
        self._add_row(
            entity_type="task",
            entity_id=9,
            stored_path="accident/9/sdilene.txt",
            original_path=str(self.outside),
        )
        staging = AttachmentStagingState()
        staging.mark_for_removal(first.id)
        prepared = attachment_service.commit_attachment_staging("accident", 9, staging)
        self.assertEqual(prepared.unlink_warnings, [])
        self.assertTrue(internal.is_file())
        self.assertTrue(self.outside.is_file())

        alone = attachment_service.add_file("accident", 10, str(self.outside))
        alone_path = attachment_service.resolve_path(alone)
        with patch.object(Path, "unlink", side_effect=OSError("denied")):
            failed = attachment_service.commit_attachment_staging(
                "accident",
                10,
                AttachmentStagingState(pending_remove_ids=[alone.id]),
            )
        self.assertEqual(failed.unlink_warnings, [ATTACHMENT_FILE_DELETE_WARNING])
        self.assertTrue(alone_path.is_file())
        self.assertEqual(_db_count(), 1)

    def test_release_checks_every_row_before_unlink(self) -> None:
        import inspect

        source = inspect.getsource(
            attachment_service._release_unreferenced_internal_copy
        )
        begin = source.index("BEGIN IMMEDIATE")
        select = source.index("SELECT stored_path FROM attachments")
        unlink = source.index("_unlink_internal_entry")
        self.assertLess(begin, select)
        self.assertLess(select, unlink)
        self.assertNotIn("entity_type", source[select:unlink])
        self.assertNotIn("original_path", source)

    def test_widget_keeps_no_as_default_and_shows_warning(self) -> None:
        created = attachment_service.add_file("accident", 12, str(self.outside))
        internal = attachment_service.resolve_path(created)
        widget = AttachmentWidget("accident", 12)
        widget.list.setCurrentRow(0)

        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as question:
            widget.remove_selected()
        self.assertEqual(question.call_args.args[2], "Opravdu odebrat vybranou přílohu ze záznamu?")
        self.assertEqual(question.call_args.args[4], QMessageBox.No)
        self.assertTrue(internal.is_file())
        self.assertEqual(_db_count(), 1)

        widget.list.setCurrentRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            with patch.object(Path, "unlink", side_effect=OSError("denied")):
                with patch.object(QMessageBox, "warning") as warning:
                    widget.remove_selected()
        self.assertEqual(warning.call_args.args[1], "Přílohy")
        self.assertEqual(warning.call_args.args[2], ATTACHMENT_FILE_DELETE_WARNING)
        self.assertTrue(internal.is_file())
        self.assertEqual(widget.list.count(), 0)
