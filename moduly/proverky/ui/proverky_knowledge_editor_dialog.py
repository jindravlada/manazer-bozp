"""Editor znalostí prověrek BOZP — strom vlevo, editace vpravo (jako editor auditora)."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.export.methodology_questions_pdf import (
    METHODOLOGY_PDF_DIALOG_TITLE,
    METHODOLOGY_PDF_FAILED,
    METHODOLOGY_PDF_SAVED,
    choose_pdf_save_path,
    default_proverky_pdf_filename,
    write_methodology_questions_pdf,
)
from core.widgets.dialog_utils import configure_resizable_form_dialog
from core.widgets.knowledge_editor_actions import (
    KNOWLEDGE_EDITOR_EXPORT_PDF_BUTTON,
    clear_save_status,
    confirm_close_with_unsaved_changes,
    create_knowledge_editor_footer,
    show_save_status,
    show_unsaved_status,
)
from moduly.proverky.constants import (
    AREA_PANEL_LEFT_WIDTH,
    KNOWLEDGE_EDITOR_SELECT_SECTION_HINT,
    KNOWLEDGE_EDITOR_USER_COPY_HINT,
    KNOWLEDGE_EDITOR_WINDOW_TITLE,
)
from moduly.proverky.sluzby.proverky_knowledge_service import (
    KnowledgeTreeNode,
    proverky_knowledge_service,
)
from moduly.proverky.sluzby.proverky_methodology_questions_export import (
    build_proverky_methodology_questions_document_from_editor,
)
from moduly.proverky.ui.bozp_knowledge_tree_widget import BozpKnowledgeTreeWidget
from moduly.proverky.sluzby.proverky_question_import_service import (
    apply_question_import,
    preview_question_import,
)
from moduly.proverky.ui.proverky_knowledge_area_panel import ProverkyKnowledgeAreaPanel
from moduly.proverky.ui.proverky_question_import_dialog import ProverkyQuestionImportDialog
from moduly.proverky.ui.proverky_knowledge_section_edit_dialog import (
    ProverkyKnowledgeSectionEditDialog,
)

logger = logging.getLogger(__name__)


class ProverkyKnowledgeEditorDialog(QDialog):
    """Editor metodiky prověrek — QSplitter: strom oblastí/sekcí + editační panel."""

    def __init__(
        self,
        parent=None,
        *,
        area_id: str | None = None,
        section_id: str | None = None,
        control_point_id: str | None = None,
    ):
        super().__init__(parent)

        self.setWindowTitle(KNOWLEDGE_EDITOR_WINDOW_TITLE)
        configure_resizable_form_dialog(self, width=1180, height=760, min_width=640, min_height=420)

        self._initial_area_id = (area_id or "").strip()
        self._initial_section_id = (section_id or "").strip()
        self._current_area_id = ""
        self._current_section_id = ""
        self._modified = False
        self._section_editor: ProverkyKnowledgeSectionEditDialog | None = None
        self._drafts: dict[tuple[str, str], dict] = {}
        self._area_drafts: dict[str, dict] = {}
        self._pending_control_point_id: str | None = (
            (control_point_id or "").strip() or None
        )

        proverky_knowledge_service.ensure_catalogs()

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        hint_label = QLabel(KNOWLEDGE_EDITOR_USER_COPY_HINT)
        hint_label.setObjectName("InfoText")
        hint_label.setWordWrap(True)
        root.addWidget(hint_label)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        self._new_area_btn = QPushButton("Nová oblast")
        self._new_section_btn = QPushButton("Nová podoblast")
        self._move_up_btn = QPushButton("Výše")
        self._move_down_btn = QPushButton("Níže")
        self._import_btn = QPushButton("Import otázek")
        self._new_area_btn.clicked.connect(self._create_area)
        self._new_section_btn.clicked.connect(self._create_section)
        self._move_up_btn.clicked.connect(lambda: self._move_current(-1))
        self._move_down_btn.clicked.connect(lambda: self._move_current(1))
        self._import_btn.clicked.connect(self._import_questions)
        for button in (
            self._new_area_btn,
            self._new_section_btn,
            self._move_up_btn,
            self._move_down_btn,
            self._import_btn,
        ):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            toolbar.addWidget(button)
        toolbar.addStretch(1)
        root.addLayout(toolbar)

        main_splitter = QSplitter()
        main_splitter.setObjectName("KnowledgeEditorSplitter")
        main_splitter.setChildrenCollapsible(False)
        main_splitter.setHandleWidth(8)

        self.knowledge_tree = BozpKnowledgeTreeWidget()
        self.knowledge_tree.section_selected.connect(self._on_section_selected)
        self.knowledge_tree.area_selected.connect(self._on_area_selected)

        tree_panel = QWidget()
        tree_layout = QVBoxLayout(tree_panel)
        tree_layout.setContentsMargins(0, 0, 0, 0)
        tree_layout.setSpacing(0)
        tree_layout.addWidget(self.knowledge_tree, 1)
        tree_panel.setMinimumWidth(AREA_PANEL_LEFT_WIDTH)

        self.center_panel = QFrame()
        self.center_panel.setObjectName("ModulePanel")
        center_layout = QVBoxLayout(self.center_panel)
        center_layout.setContentsMargins(12, 12, 12, 12)
        center_layout.setSpacing(8)

        self.center_title_label = QLabel()
        self.center_title_label.setObjectName("SectionTitle")
        self.center_title_label.setWordWrap(True)

        self._empty_state_label = QLabel(KNOWLEDGE_EDITOR_SELECT_SECTION_HINT)
        self._empty_state_label.setObjectName("InfoText")
        self._empty_state_label.setWordWrap(True)
        self._empty_state_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self._empty_state_label.setAlignment(
            self._empty_state_label.alignment() | Qt.AlignmentFlag.AlignTop
        )

        self._editor_host = QWidget()
        self._editor_host_layout = QVBoxLayout(self._editor_host)
        self._editor_host_layout.setContentsMargins(0, 0, 0, 0)
        self._editor_host_layout.setSpacing(0)
        self._editor_host.setVisible(False)
        self._area_panel = ProverkyKnowledgeAreaPanel()
        self._area_panel.content_modified.connect(self._mark_modified)
        self._area_panel.setVisible(False)

        center_layout.addWidget(self.center_title_label)
        center_layout.addWidget(self._empty_state_label, 1)
        center_layout.addWidget(self._area_panel, 1)
        center_layout.addWidget(self._editor_host, 1)

        main_splitter.addWidget(tree_panel)
        main_splitter.addWidget(self.center_panel)
        main_splitter.setStretchFactor(0, 0)
        main_splitter.setStretchFactor(1, 1)
        main_splitter.setSizes([320, 840])
        self._catalog_splitter = main_splitter
        main_splitter.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        root.addWidget(main_splitter, 1)

        footer, self._apply_btn, self._save_close_btn, self._close_btn, self._status_label = (
            create_knowledge_editor_footer(
                on_apply=self._apply_changes,
                on_save_close=self._save_and_close,
                on_close=self._request_close,
                apply_enabled=False,
            )
        )
        self._export_pdf_btn = QPushButton(KNOWLEDGE_EDITOR_EXPORT_PDF_BUTTON)
        self._export_pdf_btn.clicked.connect(self._export_questions_pdf)
        footer.insertWidget(0, self._export_pdf_btn)
        footer_host = QWidget()
        footer_host.setLayout(footer)
        footer_host.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        root.addWidget(footer_host, 0)

        self.knowledge_tree.reload_tree(include_inactive=True)
        if self._initial_area_id:
            self._apply_initial_context(
                self._initial_area_id,
                self._initial_section_id or None,
            )
        else:
            self._show_hint()

    def _export_questions_pdf(self) -> None:
        try:
            document = build_proverky_methodology_questions_document_from_editor(self)
            path = choose_pdf_save_path(
                self,
                default_filename=default_proverky_pdf_filename(document.created_on),
            )
            if not path:
                return
            write_methodology_questions_pdf(document, path)
        except Exception:
            logger.exception("Export přehledu otázek prověrek BOZP do PDF selhal.")
            QMessageBox.warning(
                self,
                METHODOLOGY_PDF_DIALOG_TITLE,
                METHODOLOGY_PDF_FAILED,
            )
            return
        QMessageBox.information(
            self,
            METHODOLOGY_PDF_DIALOG_TITLE,
            METHODOLOGY_PDF_SAVED,
        )

    def navigate_to_control_point(
        self,
        area_id: str,
        section_id: str,
        control_point_id: str,
    ) -> bool:
        """Přepne editor na sekci a otevře zvolený kontrolní bod."""
        area_id = str(area_id or "").strip()
        section_id = str(section_id or "").strip()
        control_point_id = str(control_point_id or "").strip()
        if not area_id or not section_id or not control_point_id:
            return False

        if (
            self._current_area_id == area_id
            and self._current_section_id == section_id
            and self._section_editor is not None
        ):
            return self._section_editor.select_control_point(control_point_id)

        self._pending_control_point_id = control_point_id
        if not self.knowledge_tree.select_node(area_id, section_id):
            self._pending_control_point_id = None
            QMessageBox.information(
                self,
                self.windowTitle(),
                (
                    "Sekci s podobnou kontrolní otázkou se nepodařilo otevřít.\n\n"
                    f"Oblast: {area_id}\nSekce: {section_id}\n"
                    f"Kontrolní bod: {control_point_id}"
                ),
            )
            return False
        return True

    def _apply_pending_control_point(self) -> None:
        pending = self._pending_control_point_id
        self._pending_control_point_id = None
        if not pending or self._section_editor is None:
            return
        self._section_editor.select_control_point(pending)

    def _apply_initial_context(self, area_id: str, section_id: str | None) -> None:
        if section_id and self.knowledge_tree.select_node(area_id, section_id):
            return
        if self.knowledge_tree.select_node(area_id):
            return
        self._show_hint()

    def _can_save_current(self) -> bool:
        if self._section_editor is not None:
            return True
        return not self._area_panel.isHidden() and bool(self._area_panel.area_id)

    def _update_action_buttons(self) -> None:
        enabled = self._can_save_current()
        self._apply_btn.setEnabled(enabled)
        self._save_close_btn.setEnabled(enabled or self._has_unsaved_changes())

    def _mark_modified(self) -> None:
        self._modified = True
        show_unsaved_status(self._status_label)
        self._update_action_buttons()

    def _mark_saved(self) -> None:
        self._modified = False
        if self._section_editor is not None:
            self._section_editor._mark_saved()
        self._area_panel.mark_saved()

    def _has_unsaved_changes(self) -> bool:
        if self._drafts or self._area_drafts:
            return True
        if self._section_editor is not None and self._section_editor.is_modified:
            return True
        if not self._area_panel.isHidden() and self._area_panel.is_modified:
            return True
        return False

    def _refresh_dirty_status(self) -> None:
        if self._has_unsaved_changes():
            self._modified = True
            show_unsaved_status(self._status_label)
        else:
            self._modified = False
        self._update_action_buttons()

    def _stash_current_section_draft(self) -> None:
        if self._section_editor is None or not self._section_editor.is_modified:
            return
        key = (self._section_editor.area_id, self._section_editor.section_id)
        self._drafts[key] = self._section_editor.capture_draft()
        self._modified = True

    def _discard_all_drafts(self) -> None:
        self._drafts.clear()
        self._area_drafts.clear()
        self._mark_saved()
        clear_save_status(self._status_label)
        self._update_action_buttons()

    def _persist_draft(self, area_id: str, section_id: str, payload: dict) -> bool:
        if not str(payload.get("nazev") or "").strip():
            QMessageBox.warning(
                self,
                self.windowTitle(),
                f"Sekce „{section_id}“: název sekce je povinný.",
            )
            return False
        saved, errors = proverky_knowledge_service.save_section(
            area_id,
            section_id,
            payload,
        )
        if errors:
            QMessageBox.warning(self, self.windowTitle(), "\n".join(errors))
            return False
        return bool(saved)

    def _save_all_pending(self) -> bool:
        self._stash_current_section_draft()
        self._stash_current_area_draft()
        if not self._persist_area_drafts():
            return False
        pending = list(self._drafts.items())
        if not pending and self._section_editor is not None:
            if not self._section_editor.persist_changes():
                return False
            self._mark_saved()
            self._reload_current_tree()
            return True

        for (area_id, section_id), payload in pending:
            if not self._persist_draft(area_id, section_id, payload):
                return False

        self._drafts.clear()
        self._reload_current_tree()
        if self._section_editor is not None:
            area_id = self._section_editor.area_id
            section_id = self._section_editor.section_id
            self._reload_section_editor(area_id, section_id, mark_clean=True)
        else:
            self._mark_saved()
        return True

    def _apply_changes(self) -> None:
        if self._save_all_pending():
            if self._has_unsaved_changes():
                show_unsaved_status(self._status_label)
            else:
                show_save_status(self._status_label)

    def _save_and_close(self) -> None:
        if not self._has_unsaved_changes() and not self._can_save_current():
            self._modified = False
            self.accept()
            return
        if self._save_all_pending():
            self._mark_saved()
            self.accept()

    def _request_close(self) -> None:
        if self._confirm_close():
            super().reject()

    def _confirm_close(self) -> bool:
        if not self._has_unsaved_changes():
            return True

        decision = confirm_close_with_unsaved_changes(self, title=self.windowTitle())
        if decision == "cancel":
            return False
        if decision == "save":
            if not self._save_all_pending():
                return False
            self._mark_saved()
        else:
            self._discard_all_drafts()
        return True

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._confirm_close():
            event.accept()
        else:
            event.ignore()

    def reject(self) -> None:
        if self._confirm_close():
            super().reject()

    def _show_hint(self, *, message: str | None = None) -> None:
        self._stash_current_section_draft()
        self._stash_current_area_draft()
        self._current_area_id = ""
        self._current_section_id = ""
        self._clear_section_editor()
        self._area_panel.setVisible(False)
        self.center_title_label.setText(self.windowTitle())
        self._empty_state_label.setText(message or KNOWLEDGE_EDITOR_SELECT_SECTION_HINT)
        self._empty_state_label.setVisible(True)
        self._editor_host.setVisible(False)
        self._refresh_dirty_status()
        if not self._has_unsaved_changes():
            clear_save_status(self._status_label)

    def _stash_current_area_draft(self) -> None:
        if self._area_panel.isHidden() or not self._area_panel.is_modified:
            return
        if not self._area_panel.area_id:
            return
        self._area_drafts[self._area_panel.area_id] = self._area_panel.capture()
        self._modified = True

    def _persist_area_drafts(self) -> bool:
        pending = list(self._area_drafts.items())
        for area_id, payload in pending:
            title = str(payload.get("nazev") or "").strip()
            if not title:
                QMessageBox.warning(self, self.windowTitle(), "Název oblasti je povinný.")
                return False
            saved, errors = proverky_knowledge_service.update_area(
                area_id,
                nazev=title,
                popis=str(payload.get("popis") or ""),
                aktivni=bool(payload.get("aktivni", True)),
            )
            if not saved:
                QMessageBox.warning(
                    self,
                    self.windowTitle(),
                    "\n".join(errors) or "Uložení oblasti se nezdařilo.",
                )
                return False
        self._area_drafts.clear()
        self._area_panel.mark_saved()
        return True

    def _reload_current_tree(self) -> None:
        area_id = self._current_area_id
        section_id = self._current_section_id
        self.knowledge_tree.reload_tree(include_inactive=True)
        if area_id:
            self.knowledge_tree.select_node(area_id, section_id or None)

    def _prepare_structure_change(self) -> bool:
        if not self._has_unsaved_changes():
            return True
        return self._save_all_pending()

    def _import_questions(self) -> None:
        if not self._prepare_structure_change():
            return
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Import otázek",
            "",
            "CSV nebo JSON (*.csv *.json);;CSV (*.csv);;JSON (*.json)",
        )
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except OSError:
            QMessageBox.warning(self, self.windowTitle(), "Soubor s otázkami nejde načíst.")
            return
        preview = preview_question_import(text, Path(path).suffix)
        dialog = ProverkyQuestionImportDialog(preview, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or not preview.can_import:
            return
        imported, errors = apply_question_import(preview, create_missing=True)
        if errors or imported < 1:
            QMessageBox.warning(
                self,
                self.windowTitle(),
                "\n".join(errors) or "Import neproběhl.",
            )
            return
        self._reload_current_tree()
        QMessageBox.information(
            self,
            self.windowTitle(),
            f"Importováno nových otázek: {imported}. Existující otázky zůstaly beze změny.",
        )

    def _create_area(self) -> None:
        if not self._prepare_structure_change():
            return
        values = _ask_catalog_item(self, "Nová oblast", "Název oblasti:")
        if values is None:
            return
        nazev, popis = values
        area_id, errors = proverky_knowledge_service.create_area(nazev, popis)
        if not area_id:
            QMessageBox.warning(self, self.windowTitle(), "\n".join(errors))
            return
        self._current_area_id = area_id
        self._current_section_id = ""
        self._reload_current_tree()

    def _create_section(self) -> None:
        if not self._current_area_id:
            QMessageBox.information(
                self,
                self.windowTitle(),
                "Nejprve vyberte oblast, do které chcete podoblast přidat.",
            )
            return
        if not self._prepare_structure_change():
            return
        values = _ask_catalog_item(self, "Nová podoblast", "Název podoblasti:")
        if values is None:
            return
        nazev, popis = values
        section_id, errors = proverky_knowledge_service.create_section(
            self._current_area_id,
            nazev,
            popis,
        )
        if not section_id:
            QMessageBox.warning(self, self.windowTitle(), "\n".join(errors))
            return
        self._current_section_id = section_id
        self._reload_current_tree()

    def _move_current(self, direction: int) -> None:
        if not self._current_area_id:
            return
        if not self._prepare_structure_change():
            return
        if self._current_section_id:
            saved, errors = proverky_knowledge_service.move_section(
                self._current_area_id,
                self._current_section_id,
                direction,
            )
        else:
            saved, errors = proverky_knowledge_service.move_area(
                self._current_area_id,
                direction,
            )
        if not saved:
            QMessageBox.information(self, self.windowTitle(), "\n".join(errors))
            return
        self._reload_current_tree()

    def _bind_section_editor(self, editor: ProverkyKnowledgeSectionEditDialog) -> None:
        editor.content_modified.connect(self._mark_modified)
        editor.content_saved.connect(self._on_section_content_saved)
        editor.question_transfer_requested.connect(self._transfer_question)

    def _transfer_question(self, mode: str, question_id: str) -> None:
        source_area_id = self._current_area_id
        source_section_id = self._current_section_id
        if not source_area_id or not source_section_id or not question_id:
            return
        if not self._prepare_structure_change():
            return
        target = _ask_question_target(
            self,
            source_area_id=source_area_id,
            source_section_id=source_section_id,
            title="Přesunout otázku" if mode == "move" else "Kopírovat otázku",
            copy=mode == "copy",
        )
        if target is None:
            return
        target_area_id, target_section_id = target
        if mode == "copy":
            new_id, errors = proverky_knowledge_service.copy_question(
                source_area_id,
                source_section_id,
                question_id,
                target_area_id,
                target_section_id,
            )
            if not new_id:
                QMessageBox.warning(self, self.windowTitle(), "\n".join(errors))
                return
        else:
            saved, errors = proverky_knowledge_service.move_question(
                source_area_id,
                source_section_id,
                question_id,
                target_area_id,
                target_section_id,
            )
            if not saved:
                QMessageBox.warning(self, self.windowTitle(), "\n".join(errors))
                return
        self._current_area_id = target_area_id
        self._current_section_id = target_section_id
        self._reload_current_tree()
        show_save_status(self._status_label)

    def _clear_section_editor(self) -> None:
        if self._section_editor is None:
            return
        self._editor_host_layout.removeWidget(self._section_editor)
        self._section_editor.deleteLater()
        self._section_editor = None

    def _on_area_selected(self, node: KnowledgeTreeNode) -> None:
        self._stash_current_section_draft()
        self._stash_current_area_draft()
        self._clear_section_editor()
        area = proverky_knowledge_service.get_area_by_id(node.area_id)
        if area is None:
            self._show_hint()
            return
        draft = self._area_drafts.pop(area.id, None)
        self._area_panel.load(area, draft)
        self._current_area_id = area.id
        self._current_section_id = ""
        self.center_title_label.setText(area.nazev)
        self._empty_state_label.setVisible(False)
        self._editor_host.setVisible(False)
        self._area_panel.setVisible(True)
        self._refresh_dirty_status()
        if not self._has_unsaved_changes():
            clear_save_status(self._status_label)
        self._update_action_buttons()

    def _on_section_selected(self, node: KnowledgeTreeNode | None) -> None:
        if node is None:
            return

        self._stash_current_section_draft()
        self._stash_current_area_draft()
        self._area_panel.setVisible(False)

        section = node.section
        if section is None:
            self._show_hint()
            return

        draft_key = (node.area_id, node.node_id)
        draft = self._drafts.pop(draft_key, None)
        try:
            editor = ProverkyKnowledgeSectionEditDialog(
                self,
                area_id=node.area_id,
                section_id=node.node_id,
                embedded=True,
                section_data=draft,
                initially_modified=draft is not None,
            )
        except ValueError as exc:
            if draft is not None:
                self._drafts[draft_key] = draft
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            self._show_hint()
            return

        self._clear_section_editor()
        self._section_editor = editor
        self._bind_section_editor(editor)
        self._editor_host_layout.addWidget(editor, 1)

        self._current_area_id = node.area_id
        self._current_section_id = node.node_id
        self.center_title_label.setText(f"{node.area_label} → {node.label}")
        self._empty_state_label.setVisible(False)
        self._editor_host.setVisible(True)
        self._refresh_dirty_status()
        if not self._has_unsaved_changes():
            clear_save_status(self._status_label)
        self._update_action_buttons()
        self._apply_pending_control_point()

    def _on_section_content_saved(self) -> None:
        key = None
        if self._section_editor is not None:
            key = (self._section_editor.area_id, self._section_editor.section_id)
        if key is not None:
            self._drafts.pop(key, None)
        self._refresh_dirty_status()
        if not self._has_unsaved_changes():
            show_save_status(self._status_label)

    def _reload_section_editor(
        self,
        area_id: str,
        section_id: str,
        *,
        mark_clean: bool,
    ) -> bool:
        try:
            editor = ProverkyKnowledgeSectionEditDialog(
                self,
                area_id=area_id,
                section_id=section_id,
                embedded=True,
            )
        except ValueError:
            return False

        self._clear_section_editor()
        self._section_editor = editor
        self._bind_section_editor(editor)
        self._editor_host_layout.addWidget(editor, 1)
        self._current_area_id = area_id
        self._current_section_id = section_id
        area = proverky_knowledge_service.get_area_by_id(area_id)
        section = proverky_knowledge_service.get_section(area_id, section_id) or {}
        area_label = area.nazev if area else area_id
        section_label = str(section.get("nazev") or section_id)
        self.center_title_label.setText(f"{area_label} → {section_label}")
        self._empty_state_label.setVisible(False)
        self._editor_host.setVisible(True)
        if mark_clean:
            self._mark_saved()
        self._refresh_dirty_status()
        self._update_action_buttons()
        return True

    def _save_current(self) -> bool:
        if self._section_editor is None:
            return False
        area_id = self._section_editor.area_id
        section_id = self._section_editor.section_id
        if not self._section_editor.persist_changes():
            return False

        self._drafts.pop((area_id, section_id), None)

        self.knowledge_tree.reload_tree(include_inactive=True)
        self.knowledge_tree.blockSignals(True)
        try:
            if not self.knowledge_tree.select_node(area_id, section_id):
                self._show_hint()
                return False
        finally:
            self.knowledge_tree.blockSignals(False)

        if not self._reload_section_editor(area_id, section_id, mark_clean=True):
            return True
        return True


def _ask_question_target(
    parent: QWidget,
    *,
    source_area_id: str,
    source_section_id: str,
    title: str,
    copy: bool,
) -> tuple[str, str] | None:
    areas = proverky_knowledge_service.get_areas(include_inactive=True)
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(460)
    layout = QVBoxLayout(dialog)
    hint = QLabel(
        "Vznikne nezávislá kopie s novým identifikátorem."
        if copy
        else "Otázka si ponechá identifikátor a všechny vlastnosti."
    )
    hint.setWordWrap(True)
    layout.addWidget(hint)
    form = QFormLayout()
    area_combo = QComboBox()
    section_combo = QComboBox()
    for area in areas:
        prefix = "" if area.aktivni else "[neaktivní] "
        area_combo.addItem(f"{prefix}{area.nazev}", area.id)
    form.addRow("Cílová oblast:", area_combo)
    form.addRow("Cílová podoblast:", section_combo)
    layout.addLayout(form)
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    def refill_sections() -> None:
        section_combo.clear()
        area_id = str(area_combo.currentData() or "")
        for section in proverky_knowledge_service.list_sections(
            area_id,
            include_inactive=True,
        ):
            section_id = str(section.get("id") or "").strip()
            if not section_id:
                continue
            if area_id == source_area_id and section_id == source_section_id:
                continue
            prefix = "" if section.get("aktivni", True) else "[neaktivní] "
            section_combo.addItem(f"{prefix}{section.get('nazev') or section_id}", section_id)
        if ok_button is not None:
            ok_button.setEnabled(section_combo.count() > 0)

    area_combo.currentIndexChanged.connect(refill_sections)
    current_index = next(
        (index for index in range(area_combo.count()) if area_combo.itemData(index) != source_area_id),
        0,
    )
    area_combo.setCurrentIndex(current_index)
    refill_sections()
    if dialog.exec() != QDialog.DialogCode.Accepted or section_combo.count() == 0:
        return None
    return str(area_combo.currentData() or ""), str(section_combo.currentData() or "")


def _ask_catalog_item(
    parent: QWidget,
    title: str,
    name_label: str,
) -> tuple[str, str] | None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    name_edit = QLineEdit()
    description_edit = QTextEdit()
    description_edit.setMinimumHeight(90)
    form.addRow(name_label, name_edit)
    form.addRow("Popis:", description_edit)
    layout.addLayout(form)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return name_edit.text().strip(), description_edit.toPlainText().strip()
