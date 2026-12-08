"""Levý panel znalostního stromu prověrek BOZP."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

from moduly.proverky.constants import AREA_PANEL_LEFT_WIDTH
from moduly.proverky.sluzby.proverky_knowledge_service import (
    KNOWLEDGE_NODE_AREA,
    KNOWLEDGE_NODE_SECTION,
    KnowledgeTreeNode,
    proverky_knowledge_service,
)


def _editor_areas_active_first(roots: list[KnowledgeTreeNode]) -> list[KnowledgeTreeNode]:
    """V editoru jsou aktivní oblasti nahoře. Uložené pořadí uvnitř skupiny zůstává."""
    inactive_ids = {
        area.id
        for area in proverky_knowledge_service.get_areas(include_inactive=True, ensure=False)
        if not area.aktivni
    }
    return [node for node in roots if node.area_id not in inactive_ids] + [
        node for node in roots if node.area_id in inactive_ids
    ]


class BozpKnowledgeTreeWidget(QTreeWidget):
    section_selected = Signal(object)
    area_selected = Signal(object)
    scope_check_changed = Signal(object, bool)

    _ROLE_NODE_TYPE = Qt.ItemDataRole.UserRole
    _ROLE_NODE_ID = Qt.ItemDataRole.UserRole + 1

    def __init__(self, parent=None):
        super().__init__(parent)

        self._roots: list[KnowledgeTreeNode] = []
        self._nodes_by_item: dict[int, KnowledgeTreeNode] = {}
        self._scope_mode = False
        self._applying_checks = False

        self.setHeaderHidden(True)
        self.setAlternatingRowColors(True)
        self.setMinimumWidth(AREA_PANEL_LEFT_WIDTH)
        self.setIndentation(22)
        self.setExpandsOnDoubleClick(True)
        self.currentItemChanged.connect(self._on_current_item_changed)
        self.itemChanged.connect(self._on_item_changed)

    @property
    def tree_roots(self) -> list[KnowledgeTreeNode]:
        return list(self._roots)

    def reload_tree(
        self,
        *,
        include_inactive: bool = False,
        roots: list[KnowledgeTreeNode] | None = None,
    ) -> None:
        if roots is None:
            self._roots = proverky_knowledge_service.get_knowledge_tree(
                include_inactive=include_inactive,
            )
            if include_inactive:
                self._roots = _editor_areas_active_first(self._roots)
        else:
            self._roots = list(roots)
        self.blockSignals(True)
        self.clear()
        self._nodes_by_item.clear()

        for root in self._roots:
            area_item = self._create_item(root)
            self.addTopLevelItem(area_item)
            self._append_children(area_item, root.children)
            area_item.setExpanded(True)

        self.blockSignals(False)
        self.clearSelection()
        self.setCurrentItem(None)
        self.scrollToTop()
        self.section_selected.emit(None)

    def select_node(self, area_id: str, section_id: str | None = None) -> bool:
        for index in range(self.topLevelItemCount()):
            area_item = self.topLevelItem(index)
            node = self.node_for_item(area_item)
            if node is None or node.area_id != area_id:
                continue

            if not section_id:
                self.setCurrentItem(area_item)
                return True

            section_item = self._find_section_item(area_item, section_id)
            if section_item is not None:
                self.setCurrentItem(section_item)
                return True

        return False

    def _find_section_item(
        self,
        parent_item: QTreeWidgetItem,
        section_id: str,
    ) -> QTreeWidgetItem | None:
        for index in range(parent_item.childCount()):
            child_item = parent_item.child(index)
            node = self.node_for_item(child_item)
            if node is not None and node.node_id == section_id:
                return child_item

            nested = self._find_section_item(child_item, section_id)
            if nested is not None:
                return nested

        return None

    def node_for_item(self, item: QTreeWidgetItem | None) -> KnowledgeTreeNode | None:
        if item is None:
            return None
        return self._nodes_by_item.get(id(item))

    def _append_children(self, parent_item: QTreeWidgetItem, nodes: tuple[KnowledgeTreeNode, ...]) -> None:
        for node in nodes:
            child_item = self._create_item(node)
            parent_item.addChild(child_item)
            if node.children:
                self._append_children(child_item, node.children)

    def _create_item(self, node: KnowledgeTreeNode) -> QTreeWidgetItem:
        item = QTreeWidgetItem([node.label])
        item.setData(0, self._ROLE_NODE_TYPE, node.node_type)
        item.setData(0, self._ROLE_NODE_ID, node.node_id)
        if node.node_type == KNOWLEDGE_NODE_AREA:
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
        self._nodes_by_item[id(item)] = node
        return item

    def _on_current_item_changed(
        self,
        current: QTreeWidgetItem | None,
        _previous: QTreeWidgetItem | None,
    ) -> None:
        node = self.node_for_item(current)
        if node is None:
            self.section_selected.emit(None)
            return

        if node.node_type == KNOWLEDGE_NODE_AREA:
            self.area_selected.emit(node)
            self.section_selected.emit(None)
            return

        if node.node_type == KNOWLEDGE_NODE_SECTION:
            self.section_selected.emit(node)

    def set_scope_mode(self, enabled: bool) -> None:
        self._scope_mode = enabled
        if enabled:
            self.setToolTip(
                "Zaškrtněte celé oblasti nebo jednotlivé podoblasti. "
                "Jednotlivé otázky se nevybírají."
            )
        else:
            self.setToolTip("")

    def apply_scope_checks(self, scope) -> None:
        """Zaškrtne oblasti a podoblasti podle výběru. Otázky ve stromu nejsou."""
        if not self._scope_mode:
            return
        self._applying_checks = True
        self.blockSignals(True)
        try:
            for index in range(self.topLevelItemCount()):
                area_item = self.topLevelItem(index)
                self._apply_check_item(area_item, scope)
        finally:
            self.blockSignals(False)
            self._applying_checks = False

    def area_ids(self) -> list[str]:
        ids: list[str] = []
        for index in range(self.topLevelItemCount()):
            node = self.node_for_item(self.topLevelItem(index))
            if node is not None:
                ids.append(node.area_id)
        return ids

    def section_ids_under(self, item: QTreeWidgetItem | None) -> list[str]:
        if item is None:
            return []
        found: list[str] = []
        node = self.node_for_item(item)
        if node is not None and node.node_type == KNOWLEDGE_NODE_SECTION:
            found.append(node.node_id)
        for index in range(item.childCount()):
            found.extend(self.section_ids_under(item.child(index)))
        return found

    def item_for_node(self, node: KnowledgeTreeNode) -> QTreeWidgetItem | None:
        for index in range(self.topLevelItemCount()):
            found = self._item_for_node(self.topLevelItem(index), node)
            if found is not None:
                return found
        return None

    def _item_for_node(
        self,
        item: QTreeWidgetItem,
        node: KnowledgeTreeNode,
    ) -> QTreeWidgetItem | None:
        if self.node_for_item(item) is node:
            return item
        for index in range(item.childCount()):
            found = self._item_for_node(item.child(index), node)
            if found is not None:
                return found
        return None

    def area_item(self, area_id: str) -> QTreeWidgetItem | None:
        for index in range(self.topLevelItemCount()):
            item = self.topLevelItem(index)
            node = self.node_for_item(item)
            if node is not None and node.area_id == area_id:
                return item
        return None

    def _apply_check_item(self, item: QTreeWidgetItem, scope) -> None:
        node = self.node_for_item(item)
        item.setFlags(
            item.flags()
            | Qt.ItemFlag.ItemIsUserCheckable
            | Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
        )
        if node is not None and node.node_type == KNOWLEDGE_NODE_SECTION:
            state = (
                Qt.CheckState.Checked
                if scope.includes_section(node.area_id, node.node_id)
                else Qt.CheckState.Unchecked
            )
            item.setCheckState(0, state)
        for index in range(item.childCount()):
            self._apply_check_item(item.child(index), scope)
        if node is not None and node.node_type == KNOWLEDGE_NODE_AREA:
            states = [
                item.child(index).checkState(0) for index in range(item.childCount())
            ]
            if not states:
                checked = (not scope.customized) or node.area_id in scope.whole_area_ids
                item.setCheckState(
                    0,
                    Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked,
                )
            elif all(state == Qt.CheckState.Checked for state in states):
                item.setCheckState(0, Qt.CheckState.Checked)
            elif all(state == Qt.CheckState.Unchecked for state in states):
                item.setCheckState(0, Qt.CheckState.Unchecked)
            else:
                item.setCheckState(0, Qt.CheckState.PartiallyChecked)

    def _on_item_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._applying_checks or not self._scope_mode:
            return
        node = self.node_for_item(item)
        if node is None:
            return
        checked = item.checkState(0) == Qt.CheckState.Checked
        self.scope_check_changed.emit(node, checked)
