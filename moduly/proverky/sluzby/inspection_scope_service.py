"""Výběr oblastí a podoblastí prověrky před uzamčením snímku.

Bez uloženého výběru jsou zařazené všechny aktivní oblasti. Příprava prověrky
uloží výběr jako neměnný snímek. Stejná pojistka platí po zahájení kontroly
nebo po prvním uloženém výsledku. Existující snímek se nepřepisuje.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field, replace

from core.shared.constants import ENTITY_PROVERKY
from core.shared.sluzby.control_result_service import control_result_service
from moduly.proverky.repository.bozp_inspection_scope_selection_repository import (
    BozpInspectionScopeSelectionRepository,
)
from moduly.proverky.sluzby.proverky_knowledge_service import KnowledgeTreeNode


@dataclass
class InspectionScope:
    """`customized` False znamená celý aktivní katalog. Otázky se neukládají."""

    customized: bool = False
    whole_area_ids: set[str] = field(default_factory=set)
    section_keys: set[tuple[str, str]] = field(default_factory=set)

    def includes_section(self, area_id: str, section_id: str) -> bool:
        if not self.customized:
            return True
        if area_id in self.whole_area_ids:
            return True
        return (area_id, section_id) in self.section_keys

    def signature(self) -> tuple:
        return (
            self.customized,
            tuple(sorted(self.whole_area_ids)),
            tuple(sorted(self.section_keys)),
        )


@dataclass(frozen=True)
class ScopeSelectionCounts:
    areas: int = 0
    sections: int = 0
    questions: int = 0


class InspectionScopeError(ValueError):
    """Výběr nelze uložit jako snímek prověrky."""


class InspectionScopeEditor:
    """Sdílený výběr karty oblastí a terénu, včetně ještě neuložené prověrky."""

    def __init__(self) -> None:
        self.scope = InspectionScope()
        self._listeners: list = []

    def add_listener(self, callback) -> None:
        self._listeners.append(callback)

    def load(self, inspection_id: int | None) -> None:
        self.scope = inspection_scope_service.load(inspection_id)

    def set_area(
        self,
        area_id: str,
        checked: bool,
        section_ids: list[str],
        all_area_ids: list[str],
    ) -> None:
        self._materialize(all_area_ids)
        if checked:
            self.scope.whole_area_ids.add(area_id)
            self.scope.section_keys = {
                key for key in self.scope.section_keys if key[0] != area_id
            }
        else:
            self.scope.whole_area_ids.discard(area_id)
            self.scope.section_keys = {
                key for key in self.scope.section_keys if key[0] != area_id
            }
        self._collapse_if_complete(all_area_ids)
        self._emit()

    def set_section(
        self,
        area_id: str,
        section_ids: list[str],
        checked: bool,
        area_section_ids: list[str],
        all_area_ids: list[str],
    ) -> None:
        self._materialize(all_area_ids)
        if area_id in self.scope.whole_area_ids:
            self.scope.whole_area_ids.discard(area_id)
            for section_id in area_section_ids:
                self.scope.section_keys.add((area_id, section_id))
        for section_id in section_ids:
            key = (area_id, section_id)
            if checked:
                self.scope.section_keys.add(key)
            else:
                self.scope.section_keys.discard(key)
        if area_section_ids and all(
            (area_id, section_id) in self.scope.section_keys for section_id in area_section_ids
        ):
            self.scope.whole_area_ids.add(area_id)
            self.scope.section_keys = {
                key for key in self.scope.section_keys if key[0] != area_id
            }
        self._collapse_if_complete(all_area_ids)
        self._emit()

    def _materialize(self, all_area_ids: list[str]) -> None:
        if self.scope.customized:
            return
        self.scope.customized = True
        self.scope.whole_area_ids = set(all_area_ids)
        self.scope.section_keys = set()

    def _collapse_if_complete(self, all_area_ids: list[str]) -> None:
        if set(all_area_ids) and self.scope.whole_area_ids == set(all_area_ids) and not self.scope.section_keys:
            self.scope.customized = False
            self.scope.whole_area_ids = set()

    def _emit(self) -> None:
        for callback in list(self._listeners):
            callback()


class InspectionScopeService:
    def __init__(self) -> None:
        self.repository = BozpInspectionScopeSelectionRepository()

    def load(self, inspection_id: int | None) -> InspectionScope:
        if inspection_id is None:
            return InspectionScope()
        payload = self.repository.get_payload(int(inspection_id))
        if not payload or not payload.get("customized"):
            return InspectionScope()
        return InspectionScope(
            customized=True,
            whole_area_ids={
                str(area_id) for area_id in (payload.get("whole_area_ids") or []) if str(area_id)
            },
            section_keys={
                (str(item.get("area_id") or ""), str(item.get("section_id") or ""))
                for item in (payload.get("sections") or [])
                if isinstance(item, dict)
                and str(item.get("area_id") or "")
                and str(item.get("section_id") or "")
            },
        )

    def save(self, inspection_id: int, scope: InspectionScope) -> bool:
        from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
            inspection_methodology_snapshot_service,
        )

        if inspection_methodology_snapshot_service.has_snapshot(int(inspection_id)):
            return False
        if not scope.customized:
            self.repository.delete_for_inspection(int(inspection_id))
            return True
        self.repository.upsert(
            int(inspection_id),
            {
                "customized": True,
                "whole_area_ids": sorted(scope.whole_area_ids),
                "sections": [
                    {"area_id": area_id, "section_id": section_id}
                    for area_id, section_id in sorted(scope.section_keys)
                ],
            },
        )
        return True

    def lock_if_needed(self, inspection_id: int) -> bool:
        """Uzamkne rozsah, když kontrola začala nebo už existuje uložený výsledek."""
        from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
        from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
            inspection_methodology_snapshot_service,
            inspection_requires_methodology_snapshot,
        )

        inspection_id = int(inspection_id)
        if inspection_methodology_snapshot_service.has_snapshot(inspection_id):
            return False
        inspection = bozp_inspection_service.get_by_id(inspection_id)
        if inspection is None:
            return False
        has_result = bool(
            control_result_service.get_for_entity(ENTITY_PROVERKY, inspection_id)
        )
        if not inspection_requires_methodology_snapshot(inspection) and not has_result:
            return False
        scope = self.load(inspection_id)
        if scope.customized:
            payload = inspection_methodology_snapshot_service.build_scoped_payload(
                inspection_id,
                scope,
            )
        else:
            payload = inspection_methodology_snapshot_service.build_payload(inspection_id)
        return inspection_methodology_snapshot_service.save_if_absent(inspection_id, payload)

    def prepare(self, inspection_id: int) -> bool:
        """Uloží vybraný rozsah jako snímek. Hotový snímek nechá beze změny."""
        from moduly.proverky.constants import INSPECTION_SCOPE_REQUIRED_MESSAGE
        from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
            inspection_methodology_snapshot_service,
        )

        inspection_id = int(inspection_id)
        if inspection_methodology_snapshot_service.has_snapshot(inspection_id):
            return False
        scope = self.load(inspection_id)
        if count_scope(scope).questions < 1:
            raise InspectionScopeError(INSPECTION_SCOPE_REQUIRED_MESSAGE)
        if scope.customized:
            payload = inspection_methodology_snapshot_service.build_scoped_payload(
                inspection_id,
                scope,
            )
        else:
            payload = inspection_methodology_snapshot_service.build_payload(inspection_id)
        return inspection_methodology_snapshot_service.save_if_absent(inspection_id, payload)

    def filter_tree(
        self,
        roots: list[KnowledgeTreeNode],
        scope: InspectionScope,
    ) -> list[KnowledgeTreeNode]:
        if not scope.customized:
            return list(roots)
        filtered: list[KnowledgeTreeNode] = []
        for area in roots:
            children = tuple(self._filter_sections(area.children, area.area_id, scope))
            if children or area.area_id in scope.whole_area_ids:
                filtered.append(replace(area, children=children))
        return filtered


    def _filter_sections(
        self,
        nodes: tuple[KnowledgeTreeNode, ...] | list[KnowledgeTreeNode],
        area_id: str,
        scope: InspectionScope,
    ) -> list[KnowledgeTreeNode]:
        kept: list[KnowledgeTreeNode] = []
        for node in nodes:
            if scope.includes_section(area_id, node.node_id):
                kept.append(node)
                continue
            children = self._filter_sections(node.children, area_id, scope)
            if children:
                kept.append(replace(node, children=tuple(children)))
        return kept


def filter_catalog_areas(areas: list[dict], scope: InspectionScope) -> list[dict]:
    """Vrátí kopii katalogu omezenou na vybrané aktivní podoblasti a otázky."""
    if not scope.customized:
        return deepcopy(areas)
    selected: list[dict] = []
    for area in areas:
        if not isinstance(area, dict) or not area.get("aktivni", True):
            continue
        area_id = str(area.get("id") or "").strip()
        if not area_id:
            continue
        if area_id in scope.whole_area_ids:
            copied = deepcopy(area)
            copied["sekce"] = _active_sections(copied.get("sekce") or [], include_all=True)
            selected.append(copied)
            continue
        sections = _active_sections(
            area.get("sekce") or [],
            include_all=False,
            area_id=area_id,
            scope=scope,
        )
        if not sections:
            continue
        copied = deepcopy(area)
        copied["sekce"] = sections
        selected.append(copied)
    return selected


def _active_sections(
    sections: list,
    *,
    include_all: bool,
    area_id: str = "",
    scope: InspectionScope | None = None,
) -> list[dict]:
    chosen: list[dict] = []
    for section in sections:
        if not isinstance(section, dict) or not section.get("aktivni", True):
            continue
        section_id = str(section.get("id") or "").strip()
        nested_source = section.get("sekce") or []
        directly = include_all or (
            scope is not None and scope.includes_section(area_id, section_id)
        )
        nested = _active_sections(
            nested_source,
            include_all=directly or include_all,
            area_id=area_id,
            scope=scope,
        )
        if not directly and not nested:
            continue
        copied = deepcopy(section)
        copied["kontrolni_body"] = _active_questions(copied) if directly else []
        copied["sekce"] = nested
        chosen.append(copied)
    return chosen


def count_scope(scope: InspectionScope) -> ScopeSelectionCounts:
    """Počty aktivních oblastí, podoblastí a otázek v aktuálním výběru."""
    from moduly.proverky.sluzby.proverky_knowledge_service import proverky_knowledge_service

    return count_knowledge_tree(proverky_knowledge_service.get_knowledge_tree(), scope)


def count_knowledge_tree(roots, scope: InspectionScope | None = None) -> ScopeSelectionCounts:
    """Sečte otázky ve stromu. Bez výběru počítá celý předaný strom."""
    selected = scope if scope is not None else InspectionScope()
    areas = 0
    sections = 0
    questions = 0
    for area in roots:
        section_count, question_count = _count_section_nodes(
            getattr(area, "children", ()),
            getattr(area, "area_id", ""),
            selected,
        )
        if question_count:
            areas += 1
            sections += section_count
            questions += question_count
    return ScopeSelectionCounts(areas, sections, questions)


def format_scope_counts(counts: ScopeSelectionCounts) -> str:
    return (
        "Vybráno: "
        f"{_czech_count(counts.areas, 'oblast', 'oblasti', 'oblastí')}, "
        f"{_czech_count(counts.sections, 'podoblast', 'podoblasti', 'podoblastí')}, "
        f"{_czech_count(counts.questions, 'kontrolní otázka', 'kontrolní otázky', 'kontrolních otázek')}"
    )


def _czech_count(count: int, one: str, few: str, many: str) -> str:
    if count == 1:
        word = one
    elif 2 <= count <= 4:
        word = few
    else:
        word = many
    return f"{count} {word}"


def _count_section_nodes(nodes, area_id: str, scope: InspectionScope) -> tuple[int, int]:
    sections = 0
    questions = 0
    for node in nodes:
        if scope.includes_section(area_id, node.node_id):
            active = [
                item
                for item in (getattr(node, "section", None) or {}).get("kontrolni_body") or []
                if isinstance(item, dict) and item.get("aktivni", True)
            ]
            if active:
                sections += 1
                questions += len(active)
        child_sections, child_questions = _count_section_nodes(node.children, area_id, scope)
        sections += child_sections
        questions += child_questions
    return sections, questions


def _active_questions(section: dict) -> list[dict]:
    questions = []
    for item in section.get("kontrolni_body") or []:
        if isinstance(item, dict) and item.get("aktivni", True):
            questions.append(deepcopy(item))
    return questions


def lock_proverky_scope_after_control_data(entity_type: str, entity_id: int | None) -> None:
    if entity_type != ENTITY_PROVERKY or entity_id is None:
        return
    inspection_scope_service.lock_if_needed(int(entity_id))


inspection_scope_service = InspectionScopeService()
