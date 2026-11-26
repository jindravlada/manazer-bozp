"""Záložka Plán prověrky — výběr oblastí a podoblastí před přípravou."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from moduly.proverky.constants import INSPECTION_PLAN_HINT, INSPECTION_PLAN_LOCKED_HINT
from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
    inspection_methodology_snapshot_service,
)
from moduly.proverky.sluzby.inspection_scope_service import (
    InspectionScope,
    InspectionScopeEditor,
    count_knowledge_tree,
    count_scope,
    format_scope_counts,
    inspection_scope_service,
)
from moduly.proverky.sluzby.proverky_knowledge_service import (
    KNOWLEDGE_NODE_AREA,
    KNOWLEDGE_NODE_SECTION,
    KnowledgeTreeNode,
)
from moduly.proverky.ui.bozp_knowledge_tree_widget import BozpKnowledgeTreeWidget


class BozpInspectionPlanWidget(QWidget):
    """Celá plocha záložky patří stromu výběru a souhrnu rozsahu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._inspection_id: int | None = None
        self._scope_editor: InspectionScopeEditor | None = None
        self._refreshing = False
        self.counts = count_scope(InspectionScope())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.summary_label = QLabel(format_scope_counts(self.counts))
        self.summary_label.setObjectName("SectionTitle")
        self.summary_label.setWordWrap(True)

        self.hint_label = QLabel(INSPECTION_PLAN_HINT)
        self.hint_label.setObjectName("InfoText")
        self.hint_label.setWordWrap(True)

        self.knowledge_tree = BozpKnowledgeTreeWidget()
        self.knowledge_tree.setMinimumWidth(640)
        self.knowledge_tree.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.knowledge_tree.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.knowledge_tree.scope_check_changed.connect(self._on_scope_check_changed)

        layout.addWidget(self.summary_label)
        layout.addWidget(self.hint_label)
        layout.addWidget(self.knowledge_tree, 1)

    def bind_scope(self, editor: InspectionScopeEditor) -> None:
        if self._scope_editor is not None:
            return
        self._scope_editor = editor
        editor.add_listener(self._on_scope_editor_changed)

    def set_inspection_id(self, inspection_id: int | None) -> None:
        self._inspection_id = inspection_id
        self.reload()

    def reload(self) -> None:
        if self._inspection_id is not None and inspection_methodology_snapshot_service.has_snapshot(
            self._inspection_id
        ):
            self._show_locked_plan()
            return
        self._show_editable_plan()

    def _show_locked_plan(self) -> None:
        roots = inspection_methodology_snapshot_service.knowledge_tree(self._inspection_id) or []
        self.knowledge_tree.set_scope_mode(False)
        self.knowledge_tree.reload_tree(roots=roots)
        self.knowledge_tree.expandAll()
        self.counts = count_knowledge_tree(roots)
        self.summary_label.setText(format_scope_counts(self.counts))
        self.hint_label.setText(INSPECTION_PLAN_LOCKED_HINT)

    def _show_editable_plan(self) -> None:
        self.knowledge_tree.set_scope_mode(True)
        self.knowledge_tree.reload_tree()
        if self._scope_editor is not None:
            self.knowledge_tree.apply_scope_checks(self._scope_editor.scope)
            self.counts = count_scope(self._scope_editor.scope)
        else:
            self.counts = count_scope(InspectionScope())
        self.knowledge_tree.expandAll()
        self.summary_label.setText(format_scope_counts(self.counts))
        self.hint_label.setText(INSPECTION_PLAN_HINT)

    def _on_scope_check_changed(self, node: KnowledgeTreeNode, checked: bool) -> None:
        if self._scope_editor is None or self._plan_is_locked():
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
        section_ids = self.knowledge_tree.section_ids_under(self.knowledge_tree.item_for_node(node))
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
        if self._refreshing or self._scope_editor is None or self._plan_is_locked():
            return
        self._refreshing = True
        try:
            if self._inspection_id is not None:
                inspection_scope_service.save(self._inspection_id, self._scope_editor.scope)
            self.knowledge_tree.apply_scope_checks(self._scope_editor.scope)
            self.counts = count_scope(self._scope_editor.scope)
            self.summary_label.setText(format_scope_counts(self.counts))
        finally:
            self._refreshing = False

    def _plan_is_locked(self) -> bool:
        return (
            self._inspection_id is not None
            and inspection_methodology_snapshot_service.has_snapshot(self._inspection_id)
        )
