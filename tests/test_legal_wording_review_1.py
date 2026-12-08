"""Prohlédnutí změny je podmínkou převzetí znění ze seznamu a přežije restart."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="legal-wording-review-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.pravni_pozadavky.constants import (
        CHANGE_NOVELIZATION,
        DOCUMENT_TYPE_ZAKON,
        SECTION_PARAGRAPH,
    )
    from moduly.pravni_pozadavky.sluzby.legal_change_service import legal_change_service
    from moduly.pravni_pozadavky.sluzby.legal_document_service import legal_document_service
    from moduly.pravni_pozadavky.sluzby.legal_document_version_service import (
        legal_document_version_service,
    )
    from moduly.pravni_pozadavky.sluzby.legal_section_service import legal_section_service
    from moduly.pravni_pozadavky.ui.legal_change_detail_dialog import (
        LegalChangeDetailDialog,
    )
    from moduly.pravni_pozadavky.ui.zmeny_legislativy_tab import ZmenyLegislativyTab

_QUESTION = "moduly.pravni_pozadavky.ui.legal_change_detail_dialog.QMessageBox.question"
_EXEC = "moduly.pravni_pozadavky.ui.zmeny_legislativy_tab.exec_maximized"


class LegalWordingReview1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _create_change(self, *, text: str = "Nový text § 1"):
        document = legal_document_service.create(
            document_type=DOCUMENT_TYPE_ZAKON,
            title="Zákoník práce",
            number="262",
            year=2006,
        )
        old_version = legal_document_version_service.create(
            legal_document_id=document.id,
            version_name="Aktuální znění",
            checksum="old-checksum",
            effective_from=date(2007, 1, 1),
        )
        new_version = legal_document_version_service.create(
            legal_document_id=document.id,
            version_name="Nově zjištěné znění",
            checksum="new-checksum",
            pending_adoption=True,
        )
        legal_section_service.create(
            legal_document_id=document.id,
            legal_document_version_id=old_version.id,
            section_type=SECTION_PARAGRAPH,
            paragraph="1",
            title="§ 1",
            text="Původní text § 1",
            sort_order=1,
        )
        new_section = legal_section_service.create(
            legal_document_id=document.id,
            legal_document_version_id=new_version.id,
            section_type=SECTION_PARAGRAPH,
            paragraph="1",
            title="§ 1",
            text=text,
            sort_order=1,
        )
        change = legal_change_service.create(
            legal_document_id=document.id,
            legal_document_version_id=old_version.id,
            new_legal_document_version_id=new_version.id,
            change_type=CHANGE_NOVELIZATION,
            title="Předpis byl novelizován.",
            note="beze změny",
        )
        return document, old_version, new_version, new_section, change

    def _tab_for(self, change_id: int) -> ZmenyLegislativyTab:
        tab = ZmenyLegislativyTab()
        for row in range(tab.table.rowCount()):
            if tab.table.item(row, 0) is not None and int(tab.table.item(row, 0).text()) == change_id:
                tab.table.selectRow(row)
                break
        tab._refresh_action_buttons()
        return tab

    def _open(self, tab: ZmenyLegislativyTab) -> None:
        seen = {}

        def _exec(dialog) -> int:
            seen["dialog"] = dialog
            return 0

        with patch(_EXEC, side_effect=_exec):
            tab.open_selected_change()
        self.assertIsInstance(seen["dialog"], LegalChangeDetailDialog)
        self.assertEqual(seen["dialog"].adopt_btn.text(), "Převzít nové znění")

    def test_unreviewed_change_cannot_be_adopted_from_list(self) -> None:
        _document, _old, new_version, _section, change = self._create_change()
        self.assertFalse(legal_change_service.wording_was_reviewed(change))
        self.assertEqual(change.wording_reviewed_fingerprint or "", "")
        tab = self._tab_for(change.id)
        try:
            self.assertFalse(tab.adopt_btn.isEnabled())
            with (
                patch(_QUESTION) as question,
                patch(
                    "moduly.pravni_pozadavky.ui.legal_change_detail_dialog."
                    "legal_version_adoption_service.adopt_detected_version"
                ) as adopt,
            ):
                tab.adopt_selected_wording()
            question.assert_not_called()
            adopt.assert_not_called()
            stored = legal_change_service.get_by_id(change.id)
            detected = legal_document_version_service.get_by_id(new_version.id)
            self.assertFalse(stored.evaluated)
            self.assertTrue(detected.pending_adoption)
        finally:
            tab.close()
            tab.deleteLater()

    def test_opening_detail_records_review_without_adoption(self) -> None:
        _document, old_version, new_version, section, change = self._create_change()
        before_sections = [
            (item.id, item.text)
            for item in legal_section_service.list_by_version(new_version.id)
        ]
        tab = self._tab_for(change.id)
        try:
            self._open(tab)
            tab = self._tab_for(change.id)
            self.assertTrue(tab.adopt_btn.isEnabled())
            stored = legal_change_service.get_by_id(change.id)
            self.assertTrue(legal_change_service.wording_was_reviewed(stored))
            self.assertFalse(stored.evaluated)
            self.assertEqual(stored.note, "beze změny")
            self.assertEqual(stored.legal_document_version_id, old_version.id)
            self.assertEqual(stored.new_legal_document_version_id, new_version.id)
            detected = legal_document_version_service.get_by_id(new_version.id)
            self.assertTrue(detected.pending_adoption)
            self.assertEqual(
                [(item.id, item.text) for item in legal_section_service.list_by_version(new_version.id)],
                before_sections,
            )
            self.assertEqual(section.text, before_sections[0][1])

            from core.database.session import reconfigure_database_engine

            reconfigure_database_engine(force=True)
            reloaded = legal_change_service.get_by_id(change.id)
            self.assertTrue(legal_change_service.wording_was_reviewed(reloaded))
            self.assertEqual(
                reloaded.wording_reviewed_fingerprint,
                stored.wording_reviewed_fingerprint,
            )
        finally:
            tab.close()
            tab.deleteLater()

    def test_changed_wording_must_be_reviewed_again(self) -> None:
        document, _old, new_version, section, change = self._create_change()
        tab = self._tab_for(change.id)
        try:
            self._open(tab)
            legal_section_service.update(
                section.id,
                legal_document_id=document.id,
                legal_document_version_id=new_version.id,
                section_type=SECTION_PARAGRAPH,
                paragraph="1",
                title="§ 1",
                text="Jiný text § 1",
                sort_order=1,
            )
            reviewed = legal_change_service.get_by_id(change.id)
            self.assertFalse(legal_change_service.wording_was_reviewed(reviewed))
            tab = self._tab_for(change.id)
            self.assertFalse(tab.adopt_btn.isEnabled())
            with patch(_QUESTION) as question:
                tab.adopt_selected_wording()
            question.assert_not_called()

            self._open(tab)
            tab = self._tab_for(change.id)
            self.assertTrue(tab.adopt_btn.isEnabled())
            prompts = []

            def _question(*args, **_kwargs):
                prompts.append(args)
                return QMessageBox.No

            with patch(_QUESTION, side_effect=_question):
                tab.adopt_selected_wording()
            self.assertEqual(prompts[0][1], "Převzít nové znění")
            self.assertIn("Opravdu převzít nové znění jako používané?", prompts[0][2])
            self.assertTrue(
                legal_document_version_service.get_by_id(new_version.id).pending_adoption
            )

            with patch(_QUESTION, return_value=QMessageBox.Yes):
                tab.adopt_selected_wording()
            self.assertFalse(
                legal_document_version_service.get_by_id(new_version.id).pending_adoption
            )
            tab = self._tab_for(change.id)
            self.assertFalse(tab.adopt_btn.isEnabled())
            stored = legal_change_service.get_by_id(change.id)
            self.assertFalse(stored.evaluated)
            self.assertEqual(stored.title, "Předpis byl novelizován.")
        finally:
            tab.close()
            tab.deleteLater()

    def test_detail_adoption_uses_the_same_confirmation(self) -> None:
        _document, _old, new_version, _section, change = self._create_change()
        dialog = LegalChangeDetailDialog(change=change)
        try:
            self.assertTrue(dialog.adopt_btn.isEnabled())
            with patch(_QUESTION, return_value=QMessageBox.No):
                dialog._adopt_new_wording()
            self.assertTrue(
                legal_document_version_service.get_by_id(new_version.id).pending_adoption
            )
            with patch(_QUESTION, return_value=QMessageBox.Yes):
                dialog._adopt_new_wording()
            self.assertFalse(
                legal_document_version_service.get_by_id(new_version.id).pending_adoption
            )
            self.assertFalse(legal_change_service.get_by_id(change.id).evaluated)
            self.assertFalse(legal_change_service.wording_was_reviewed(change))
        finally:
            dialog.close()
            dialog.deleteLater()

    def test_missing_review_stays_unreviewed_and_selection_gates_the_button(self) -> None:
        from sqlalchemy import text

        from core.database.database_initializer import _ensure_legal_change_columns
        from core.database.session import get_session

        _document, _old, _new, _section, first = self._create_change(text="První znění")
        _document, _old, _new, _section, second = self._create_change(text="Druhé znění")
        tab = ZmenyLegislativyTab()
        try:
            self.assertFalse(tab.adopt_btn.isEnabled())
            tab.table.selectRow(0)
            tab.table.selectionModel().select(
                tab.table.model().index(1, 0),
                tab.table.selectionModel().SelectionFlag.Select
                | tab.table.selectionModel().SelectionFlag.Rows,
            )
            tab._refresh_action_buttons()
            self.assertGreaterEqual(tab._selected_row_count(), 2)
            self.assertFalse(tab.adopt_btn.isEnabled())
        finally:
            tab.close()
            tab.deleteLater()

        with get_session() as session:
            session.execute(
                text(
                    "UPDATE legal_changes "
                    "SET wording_reviewed_fingerprint = NULL "
                    "WHERE id = :change_id"
                ),
                {"change_id": first.id},
            )
            session.commit()
        _ensure_legal_change_columns()
        untouched = legal_change_service.get_by_id(first.id)
        other = legal_change_service.get_by_id(second.id)
        self.assertFalse(legal_change_service.wording_was_reviewed(untouched))
        self.assertEqual(untouched.title, "Předpis byl novelizován.")
        self.assertEqual(untouched.new_legal_document_version_id, first.new_legal_document_version_id)
        self.assertEqual(other.title, "Předpis byl novelizován.")
        self.assertNotEqual(other.new_legal_document_version_id, first.new_legal_document_version_id)
