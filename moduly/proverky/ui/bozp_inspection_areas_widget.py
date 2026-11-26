from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.widgets.dialog_utils import exec_maximized
from moduly.proverky.constants import (
    AREA_NOT_IMPLEMENTED_TEXT,
    KNOWLEDGE_CONTROL_PROCEDURE_BUTTON_LABEL,
    KNOWLEDGE_EDIT_FROM_CARD_LABEL,
    TAB_KONTROLOVANE_OBLASTI,
    TAB_TEREN,
    TERRAIN_CHECKLIST_BUTTON_LABEL,
    TERRAIN_CHECKLIST_DIALOG_TITLE,
    TERRAIN_CHECKLIST_NO_TERRAIN_POINTS_TOOLTIP,
    TERRAIN_CHECKLIST_REQUIRES_SAVED,
    TERRAIN_CHECKLIST_SAVE_FIRST_TOOLTIP,
    TERRAIN_CHECKLIST_TOOLTIP,
    VERIFICATION_TYPE_DOCUMENTATION,
    VERIFICATION_TYPE_TERRAIN,
)
from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
    inspection_methodology_snapshot_service,
)
from moduly.proverky.sluzby.inspection_scope_service import (
    InspectionScopeEditor,
    inspection_scope_service,
)
from moduly.proverky.sluzby.proverky_knowledge_service import (
    KNOWLEDGE_NODE_AREA,
    KNOWLEDGE_NODE_SECTION,
    KnowledgeTreeNode,
    proverky_knowledge_service,
)
from moduly.proverky.sluzby.terrain_checklist_service import terrain_checklist_service
from moduly.proverky.ui.bozp_area_knowledge_widget import BozpAreaKnowledgeWidget
from moduly.proverky.ui.bozp_knowledge_tree_widget import BozpKnowledgeTreeWidget
from moduly.proverky.ui.proverky_control_procedure_dialog import ProverkyControlProcedureDialog
from moduly.proverky.ui.proverky_knowledge_editor_dialog import ProverkyKnowledgeEditorDialog

SCOPE_HINT_TEXT = (
    "Zaškrtněte oblasti a podoblasti zařazené do této prověrky. "
    "Jednotlivé otázky se nevybírají."
)
SCOPE_EXCLUDED_TEXT = (
    "Tato podoblast není zařazena do kontroly. Zaškrtněte ji ve stromu vlevo."
)
_DEFAULT_HINT_TEXT = "Vyberte sekci ve stromu znalostí vlevo."


class BozpInspectionAreasWidget(QWidget):
    """Záložka Kontrolované oblasti / Terén — stejný strom a pracovní karta."""

    _PAGE_HINT = 0
    _PAGE_PLACEHOLDER = 1
    _PAGE_KNOWLEDGE = 2

    def __init__(
        self,
        parent=None,
        *,
        verification_type: str = VERIFICATION_TYPE_DOCUMENTATION,
        show_checklist_button: bool = False,
    ):
        super().__init__(parent)

        self._verification_type = (
            VERIFICATION_TYPE_TERRAIN
            if verification_type == VERIFICATION_TYPE_TERRAIN
            else VERIFICATION_TYPE_DOCUMENTATION
        )
        self._tab_title = (
            TAB_TEREN if self._verification_type == VERIFICATION_TYPE_TERRAIN else TAB_KONTROLOVANE_OBLASTI
        )
        self._inspection_id: int | None = None
        self._scope_editor: InspectionScopeEditor | None = None
        self._scope_refreshing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter()

        self.knowledge_tree = BozpKnowledgeTreeWidget()
        self.knowledge_tree.section_selected.connect(self._on_section_selected)
        self.knowledge_tree.area_selected.connect(self._on_area_selected)

        self.detail_panel = QFrame()
        self.detail_panel.setObjectName("ModulePanel")
        detail_layout = QVBoxLayout(self.detail_panel)
        detail_layout.setContentsMargins(12, 12, 12, 12)
        detail_layout.setSpacing(8)

        self._current_area_id = ""
        self._current_section_id = ""
        self._current_section_label = ""
        self._procedure_dialog: ProverkyControlProcedureDialog | None = None
        self._on_knowledge_changed = None

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)

        self.area_title_label = QLabel()
        self.area_title_label.setObjectName("SectionTitle")
        self.area_title_label.setWordWrap(True)

        self.edit_knowledge_btn = QPushButton(KNOWLEDGE_EDIT_FROM_CARD_LABEL)
        self.edit_knowledge_btn.clicked.connect(self._open_knowledge_editor_from_card)

        self.control_procedure_btn = QPushButton(KNOWLEDGE_CONTROL_PROCEDURE_BUTTON_LABEL)
        self.control_procedure_btn.clicked.connect(self._open_control_procedure_dialog)
        self.control_procedure_btn.setEnabled(False)

        header_row.addWidget(self.area_title_label, 1)
        header_row.addWidget(
            self.control_procedure_btn,
            0,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
        )
        header_row.addWidget(
            self.edit_knowledge_btn,
            0,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
        )

        self.checklist_btn: QPushButton | None = None
        if show_checklist_button:
            self.checklist_btn = QPushButton(TERRAIN_CHECKLIST_BUTTON_LABEL)
            self.checklist_btn.setToolTip(TERRAIN_CHECKLIST_SAVE_FIRST_TOOLTIP)
            self.checklist_btn.setEnabled(False)
            self.checklist_btn.clicked.connect(self._export_terrain_checklist)
            header_row.addWidget(
                self.checklist_btn,
                0,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
            )

        self.area_description_label = QLabel()
        self.area_description_label.setObjectName("InfoText")
        self.area_description_label.setWordWrap(True)

        self.content_stack = QStackedWidget()
        self.content_stack.addWidget(self._build_hint_page())
        self.content_stack.addWidget(self._build_placeholder_page())
        self.knowledge_widget = BozpAreaKnowledgeWidget(
            verification_filter=self._verification_type
        )
        self.knowledge_widget.section_widget.verification_type_changed.connect(
            self.refresh_checklist_button
        )
        self.content_stack.addWidget(self.knowledge_widget)

        detail_layout.addLayout(header_row)
        detail_layout.addWidget(self.area_description_label)
        detail_layout.addSpacing(4)
        detail_layout.addWidget(self.content_stack, 1)

        splitter.addWidget(self.knowledge_tree)
        splitter.addWidget(self.detail_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        self.scope_hint = QLabel(SCOPE_HINT_TEXT)
        self.scope_hint.setObjectName("InfoText")
        self.scope_hint.setWordWrap(True)
        self.scope_hint.hide()

        layout.addWidget(self.scope_hint)
        layout.addWidget(splitter)

        self.knowledge_tree.scope_check_changed.connect(self._on_scope_check_changed)
        self.reload_areas()

    def bind_scope(self, editor: InspectionScopeEditor) -> None:
        if self._scope_editor is not None:
            return
        self._scope_editor = editor
        editor.add_listener(self._on_scope_editor_changed)

    def set_inspection_id(self, inspection_id: int | None) -> None:
        previous_area_id = self._current_area_id
        previous_section_id = self._current_section_id
        self._inspection_id = inspection_id
        self.knowledge_widget.set_inspection_id(inspection_id)
        self._reload_methodology_tree()
        if previous_area_id and previous_section_id:
            self.knowledge_tree.select_node(previous_area_id, previous_section_id)
        elif previous_area_id:
            self.knowledge_tree.select_node(previous_area_id)
        self.refresh_checklist_button()

    def refresh_checklist_button(self) -> None:
        if self.checklist_btn is None:
            return
        if self._inspection_id is None:
            self.checklist_btn.setEnabled(False)
            self.checklist_btn.setToolTip(TERRAIN_CHECKLIST_SAVE_FIRST_TOOLTIP)
            return
        if not terrain_checklist_service.has_terrain_points(self._inspection_id):
            self.checklist_btn.setEnabled(False)
            self.checklist_btn.setToolTip(TERRAIN_CHECKLIST_NO_TERRAIN_POINTS_TOOLTIP)
            return
        self.checklist_btn.setEnabled(True)
        self.checklist_btn.setToolTip(TERRAIN_CHECKLIST_TOOLTIP)

    def set_on_finding_saved(self, callback) -> None:
        self.knowledge_widget.set_on_finding_saved(callback)

    def set_deferred_edits(self, deferred_edits) -> None:
        self.knowledge_widget.set_deferred_edits(deferred_edits)

    def set_notes_mode(self, notes_mode: str | None) -> None:
        self.knowledge_widget.set_notes_mode(notes_mode)

    def capture_section_summary(self) -> None:
        self.knowledge_widget.capture_section_summary()

    def reload_section_summary(self) -> None:
        self.knowledge_widget.reload_section_summary()

    def set_on_deferred_dirty(self, callback) -> None:
        self.knowledge_widget.set_on_deferred_dirty(callback)

    def set_on_verification_type_changed(self, callback) -> None:
        self.knowledge_widget.section_widget.verification_type_changed.connect(callback)

    def set_on_knowledge_changed(self, callback) -> None:
        self._on_knowledge_changed = callback

    def reload_knowledge(self) -> None:
        """Znovu načte strom a aktuální sekci z metodiky (bez cache)."""
        self._refresh_after_knowledge_edit()
        self.refresh_checklist_button()

    def refresh_findings_display(self) -> None:
        self.knowledge_widget.refresh_findings_display()

    def refresh(self) -> None:
        self.refresh_findings_display()

    def reload_areas(self) -> None:
        self._reload_methodology_tree()
        self._show_hint()

    def _scope_is_open(self) -> bool:
        if self._scope_editor is None:
            return False
        if self._inspection_id is None:
            return True
        return not inspection_methodology_snapshot_service.has_snapshot(self._inspection_id)

    def _reload_methodology_tree(self) -> None:
        roots = None
        if self._inspection_id is not None:
            roots = inspection_methodology_snapshot_service.knowledge_tree(self._inspection_id)
        scope_open = roots is None and self._scope_is_open()
        self.knowledge_tree.set_scope_mode(scope_open)
        self.scope_hint.setVisible(scope_open)
        if roots is None:
            self.knowledge_tree.reload_tree()
            if scope_open and self._scope_editor is not None:
                self.knowledge_tree.apply_scope_checks(self._scope_editor.scope)
        else:
            self.knowledge_tree.reload_tree(roots=roots)

    def _section_document(
        self,
        area_id: str,
        section_id: str,
        node: KnowledgeTreeNode | None = None,
    ) -> dict | None:
        if self._inspection_id is not None:
            stored = inspection_methodology_snapshot_service.get_section(
                self._inspection_id,
                area_id,
                section_id,
            )
            if stored is not None:
                return stored
            if inspection_methodology_snapshot_service.has_snapshot(self._inspection_id):
                return node.section if node is not None else None
        section = proverky_knowledge_service.get_section(area_id, section_id)
        if section is None and node is not None:
            return node.section
        return section

    def _export_terrain_checklist(self) -> None:
        if self._inspection_id is None:
            QMessageBox.information(
                self,
                TERRAIN_CHECKLIST_DIALOG_TITLE,
                TERRAIN_CHECKLIST_REQUIRES_SAVED,
            )
            return
        inspection = bozp_inspection_service.get_by_id(self._inspection_id)
        if inspection is None:
            QMessageBox.warning(
                self,
                TERRAIN_CHECKLIST_DIALOG_TITLE,
                "Prověrka nebyla nalezena.",
            )
            return
        try:
            terrain_checklist_service.open_for_inspection(inspection)
        except Exception as exc:
            QMessageBox.warning(
                self,
                TERRAIN_CHECKLIST_DIALOG_TITLE,
                f"Terénní checklist se nepodařilo vygenerovat.\n\n{exc}",
            )

    def _build_hint_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        label = QLabel(_DEFAULT_HINT_TEXT)
        self._hint_label = label
        label.setObjectName("InfoText")
        label.setWordWrap(True)
        layout.addWidget(label)
        layout.addStretch()
        return page

    def _build_placeholder_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        label = QLabel(AREA_NOT_IMPLEMENTED_TEXT)
        label.setObjectName("InfoText")
        label.setWordWrap(True)
        layout.addWidget(label)
        layout.addStretch()
        return page

    def _open_knowledge_editor_from_card(self) -> None:
        if self._current_area_id and self._current_section_id:
            dialog = ProverkyKnowledgeEditorDialog(
                self,
                area_id=self._current_area_id,
                section_id=self._current_section_id,
            )
        else:
            dialog = ProverkyKnowledgeEditorDialog(self)

        if exec_maximized(dialog) == QDialog.DialogCode.Accepted:
            if self._on_knowledge_changed is not None:
                self._on_knowledge_changed()
            else:
                self._refresh_after_knowledge_edit()

    def _open_control_procedure_dialog(self) -> None:
        if not self._current_area_id or not self._current_section_id:
            QMessageBox.information(
                self,
                KNOWLEDGE_CONTROL_PROCEDURE_BUTTON_LABEL,
                "Vyberte sekci ve stromu znalostí vlevo.",
            )
            return

        section = self._section_document(
            self._current_area_id,
            self._current_section_id,
        )
        if section is None:
            QMessageBox.warning(
                self,
                KNOWLEDGE_CONTROL_PROCEDURE_BUTTON_LABEL,
                "Postup kontroly se nepodařilo načíst.",
            )
            return

        if self._procedure_dialog is not None and self._procedure_dialog.isVisible():
            self._procedure_dialog.set_section(
                section,
                section_label=self._current_section_label,
            )
            self._procedure_dialog.raise_()
            self._procedure_dialog.activateWindow()
            return

        dialog = ProverkyControlProcedureDialog(
            section,
            section_label=self._current_section_label,
            parent=self,
        )
        self._procedure_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._procedure_dialog = None
            dialog.deleteLater()

    def _refresh_after_knowledge_edit(self) -> None:
        area_id = self._current_area_id
        section_id = self._current_section_id
        self._reload_methodology_tree()
        if area_id and section_id:
            self.knowledge_tree.select_node(area_id, section_id)

        if (
            self._procedure_dialog is not None
            and self._procedure_dialog.isVisible()
            and area_id
            and section_id
        ):
            section = self._section_document(area_id, section_id)
            if section is not None:
                self._procedure_dialog.set_section(
                    section,
                    section_label=self._current_section_label,
                )

    def _on_scope_check_changed(self, node: KnowledgeTreeNode, checked: bool) -> None:
        if self._scope_editor is None or not self._scope_is_open():
            return
        area_item = self.knowledge_tree.area_item(node.area_id)
        area_section_ids = self.knowledge_tree.section_ids_under(area_item)
        all_area_ids = self.knowledge_tree.area_ids()
        if node.node_type == KNOWLEDGE_NODE_AREA:
            self._scope_editor.set_area(
                node.area_id,
                checked,
                area_section_ids,
                all_area_ids,
            )
            return
        if node.node_type != KNOWLEDGE_NODE_SECTION:
            return
        section_ids = self.knowledge_tree.section_ids_under(
            self.knowledge_tree.item_for_node(node)
        )
        if node.node_id not in section_ids:
            section_ids = [node.node_id]
        self._scope_editor.set_section(
            node.area_id,
            section_ids,
            checked,
            area_section_ids,
            all_area_ids,
        )

    def _on_scope_editor_changed(self) -> None:
        if self._scope_refreshing or not self._scope_is_open() or self._scope_editor is None:
            return
        self._scope_refreshing = True
        try:
            if self._inspection_id is not None:
                inspection_scope_service.save(self._inspection_id, self._scope_editor.scope)
            self.knowledge_tree.apply_scope_checks(self._scope_editor.scope)
            if self._current_area_id and self._current_section_id:
                node = proverky_knowledge_service.find_tree_node(
                    self.knowledge_tree.tree_roots,
                    area_id=self._current_area_id,
                    section_id=self._current_section_id,
                )
                if node is not None:
                    self._on_section_selected(node)
            self.refresh_checklist_button()
        finally:
            self._scope_refreshing = False

    def _section_is_in_scope(self, area_id: str, section_id: str) -> bool:
        if not self._scope_is_open() or self._scope_editor is None:
            return True
        return self._scope_editor.scope.includes_section(area_id, section_id)

    def _show_hint(self) -> None:
        self._current_area_id = ""
        self._current_section_id = ""
        self._current_section_label = ""
        self.control_procedure_btn.setEnabled(False)
        self.area_title_label.setText(self._tab_title)
        self._hint_label.setText(_DEFAULT_HINT_TEXT)
        self.area_description_label.setText(_DEFAULT_HINT_TEXT)
        self.area_description_label.setVisible(True)
        self.knowledge_widget.clear_section()
        self.content_stack.setCurrentIndex(self._PAGE_HINT)

    def _on_area_selected(self, node: KnowledgeTreeNode) -> None:
        self._current_area_id = node.area_id
        self._current_section_id = ""
        self._current_section_label = ""
        self.control_procedure_btn.setEnabled(False)

        if (
            self._inspection_id is not None
            and inspection_methodology_snapshot_service.has_snapshot(self._inspection_id)
        ):
            area_def = inspection_methodology_snapshot_service.get_area(
                self._inspection_id,
                node.area_id,
            )
            has_sections = bool(node.children)
        else:
            area_def = proverky_knowledge_service.get_area_by_id(node.area_id)
            has_sections = bool(
                node.children
                or proverky_knowledge_service.list_sections(
                    node.area_id,
                    include_inactive=False,
                )
            )

        self.area_title_label.setText(node.area_label)
        if area_def and area_def.popis:
            self.area_description_label.setText(area_def.popis)
            self.area_description_label.setVisible(True)
        else:
            self.area_description_label.setText("Vyberte sekci pod touto oblastí.")
            self.area_description_label.setVisible(True)

        self.knowledge_widget.clear_section()
        has_implemented_content = bool(
            area_def and getattr(area_def, "has_knowledge_file", False) and has_sections
        )
        if has_implemented_content:
            self.content_stack.setCurrentIndex(self._PAGE_HINT)
        else:
            self.content_stack.setCurrentIndex(self._PAGE_PLACEHOLDER)

    def _on_section_selected(self, node: KnowledgeTreeNode | None) -> None:
        if node is None:
            return

        if not self._section_is_in_scope(node.area_id, node.node_id):
            self._current_area_id = node.area_id
            self._current_section_id = node.node_id
            self._current_section_label = node.label
            self.control_procedure_btn.setEnabled(False)
            self.area_title_label.setText(node.area_label)
            self.area_description_label.setText(SCOPE_EXCLUDED_TEXT)
            self.area_description_label.setVisible(True)
            self._hint_label.setText(SCOPE_EXCLUDED_TEXT)
            self.knowledge_widget.clear_section()
            self.content_stack.setCurrentIndex(self._PAGE_HINT)
            return

        section = self._section_document(node.area_id, node.node_id, node)
        if section is None:
            self._show_hint()
            return

        self._current_area_id = node.area_id
        self._current_section_id = node.node_id
        self._current_section_label = str(section.get("nazev") or "").strip()
        self.control_procedure_btn.setEnabled(True)

        self.area_title_label.setText(node.area_label)
        section_label = str(section.get("nazev") or "").strip()
        section_popis = str(section.get("popis") or "").strip()
        if section_popis:
            self.area_description_label.setText(section_popis)
            self.area_description_label.setVisible(True)
        else:
            self.area_description_label.setVisible(False)

        self.knowledge_widget.show_section(
            section,
            area_id=node.area_id,
            area_label=node.area_label,
            section_label=section_label,
        )
        self.content_stack.setCurrentIndex(self._PAGE_KNOWLEDGE)
