"""Neměnný snímek společného katalogu pro konkrétní prověrku.

Dokončená a rozpracovaná prověrka čte tento snímek. Naplánovaná prověrka
bez zahájení snímek nemá a dál používá živý katalog. Existující řádek se
při opakovaném převodu nepřepisuje.
"""

from __future__ import annotations

import hashlib
import json
import logging
from copy import deepcopy
from dataclasses import dataclass

from core.shared.constants import ENTITY_PROVERKY
from core.shared.sluzby.control_result_service import control_result_service
from core.shared.sluzby.finding_service import finding_service
from moduly.proverky.constants import (
    INSPECTION_STATUS_DOKONCENO,
    INSPECTION_STATUS_PROBIHA,
)
from moduly.proverky.modely.bozp_inspection import BozpInspection
from moduly.proverky.repository.bozp_inspection_methodology_snapshot_repository import (
    BozpInspectionMethodologySnapshotRepository,
)
from moduly.proverky.repository.bozp_inspection_verification_override_repository import (
    BozpInspectionVerificationOverrideRepository,
)
from moduly.proverky.repository.inspection_section_summary_repository import (
    InspectionSectionSummaryRepository,
)
from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
from moduly.proverky.sluzby.proverky_knowledge_service import (
    InspectionAreaDefinition,
    KnowledgeTreeNode,
    proverky_knowledge_service,
)

logger = logging.getLogger(__name__)

SNAPSHOT_PAYLOAD_VERSION = 1
SNAPSHOT_SOURCE_EXISTING = "existing-inspection"
SNAPSHOT_SOURCE_SELECTED = "selected-scope"
SNAPSHOT_ORIGIN_PRESERVED_QUESTION = "preserved-question"
SNAPSHOT_ORIGIN_PRESERVED_SECTION = "preserved-section"

_FROZEN_STATUSES = frozenset(
    {
        INSPECTION_STATUS_PROBIHA,
        INSPECTION_STATUS_DOKONCENO,
    }
)


@dataclass(frozen=True)
class _StoredQuestion:
    question_id: str
    question_label: str
    area_id: str
    area_label: str
    section_id: str
    section_label: str


@dataclass(frozen=True)
class _QuestionLocation:
    area_id: str
    area_label: str
    section_id: str
    section_label: str
    question_id: str


class InspectionMethodologySnapshotService:
    def __init__(self) -> None:
        self.repository = BozpInspectionMethodologySnapshotRepository()
        self._overrides = BozpInspectionVerificationOverrideRepository()
        self._summaries = InspectionSectionSummaryRepository()

    def has_snapshot(self, inspection_id: int | None) -> bool:
        if inspection_id is None:
            return False
        return self.repository.get_for_inspection(int(inspection_id)) is not None

    def payload_for_inspection(self, inspection_id: int) -> dict | None:
        row = self.repository.get_for_inspection(int(inspection_id))
        if row is None or not str(row.payload_json or "").strip():
            return None
        payload = json.loads(row.payload_json)
        if not isinstance(payload, dict):
            return None
        return payload

    def knowledge_tree(
        self,
        inspection_id: int | None,
        *,
        include_inactive: bool = False,
    ) -> list[KnowledgeTreeNode] | None:
        """Strom snímku. None znamená, že prověrka snímek nemá a čte živý katalog."""
        if inspection_id is None:
            return None
        payload = self.payload_for_inspection(int(inspection_id))
        if payload is None:
            return None
        areas = payload.get("areas") or []
        if not isinstance(areas, list):
            return []
        return proverky_knowledge_service.build_knowledge_tree_from_documents(
            areas,
            include_inactive=include_inactive,
        )

    def get_area(
        self,
        inspection_id: int,
        area_id: str,
    ) -> InspectionAreaDefinition | None:
        payload = self.payload_for_inspection(inspection_id)
        if payload is None:
            return None
        for raw in payload.get("areas") or []:
            if not isinstance(raw, dict):
                continue
            if str(raw.get("id") or "").strip() != area_id:
                continue
            return proverky_knowledge_service._parse_area_definition(
                {
                    "id": raw.get("id"),
                    "nazev": raw.get("nazev"),
                    "popis": raw.get("popis"),
                    "poradi": raw.get("poradi"),
                    "aktivni": raw.get("aktivni", True),
                    "soubor_znalosti": "snapshot.json",
                }
            )
        return None

    def get_section(
        self,
        inspection_id: int,
        area_id: str,
        section_id: str,
    ) -> dict | None:
        payload = self.payload_for_inspection(inspection_id)
        if payload is None:
            return None
        for raw in payload.get("areas") or []:
            if not isinstance(raw, dict):
                continue
            if str(raw.get("id") or "").strip() != area_id:
                continue
            found = _find_section(raw.get("sekce") or [], section_id)
            if found is None:
                return None
            return deepcopy(found)
        return None

    def backfill_existing(self) -> int:
        """Doplní chybějící snímky. Existující řádek ani výsledky nemění."""
        existing_ids = self.repository.inspection_ids()
        base_areas = self._catalog_areas()
        created = 0
        for inspection in bozp_inspection_service.get_all():
            inspection_id = getattr(inspection, "id", None)
            if inspection_id is None or int(inspection_id) in existing_ids:
                continue
            from moduly.proverky.sluzby.inspection_scope_service import (
                inspection_scope_service,
            )

            scope = inspection_scope_service.load(int(inspection_id))
            has_result = bool(
                control_result_service.get_for_entity(ENTITY_PROVERKY, int(inspection_id))
            )
            if not inspection_requires_methodology_snapshot(inspection) and not has_result:
                continue
            try:
                if scope.customized:
                    payload = self.build_scoped_payload(
                        int(inspection_id),
                        scope,
                        base_areas=base_areas,
                    )
                else:
                    payload = self.build_payload(int(inspection_id), base_areas=base_areas)
                if self._store_payload(int(inspection_id), payload):
                    created += 1
                    existing_ids.add(int(inspection_id))
            except Exception:
                logger.exception(
                    "Snímek metodiky pro prověrku %s se nepodařilo uložit.",
                    inspection_id,
                )
        return created

    def build_payload(
        self,
        inspection_id: int,
        *,
        base_areas: list[dict] | None = None,
    ) -> dict:
        areas = deepcopy(base_areas if base_areas is not None else self._catalog_areas())
        self._preserve_missing_questions(areas, inspection_id)
        self._preserve_missing_sections(areas, inspection_id)
        return {
            "payload_version": SNAPSHOT_PAYLOAD_VERSION,
            "source": SNAPSHOT_SOURCE_EXISTING,
            "areas": areas,
        }

    def build_scoped_payload(
        self,
        inspection_id: int,
        scope,
        *,
        base_areas: list[dict] | None = None,
    ) -> dict:
        """Snímek jen vybraných aktivních podoblastí. Existující snímek se nepřepisuje."""
        from moduly.proverky.sluzby.inspection_scope_service import filter_catalog_areas

        areas = deepcopy(base_areas if base_areas is not None else self._catalog_areas())
        areas = filter_catalog_areas(areas, scope)
        self._preserve_missing_questions(areas, inspection_id)
        return {
            "payload_version": SNAPSHOT_PAYLOAD_VERSION,
            "source": SNAPSHOT_SOURCE_SELECTED,
            "areas": areas,
        }

    def save_if_absent(self, inspection_id: int, payload: dict) -> bool:
        return self._store_payload(int(inspection_id), payload)

    def _store_payload(self, inspection_id: int, payload: dict) -> bool:
        encoded = json.dumps(payload, ensure_ascii=False, indent=2)
        return self.repository.insert_if_absent(
            inspection_id=inspection_id,
            payload_json=encoded,
            content_hash=_content_hash(payload),
        )

    def _catalog_areas(self) -> list[dict]:
        areas: list[dict] = []
        for area in proverky_knowledge_service.get_areas(include_inactive=True):
            sections: list = []
            if area.has_knowledge_file:
                knowledge = proverky_knowledge_service.load_area_knowledge(area)
                if isinstance(knowledge, dict):
                    raw_sections = knowledge.get("sekce") or []
                    if isinstance(raw_sections, list):
                        sections = deepcopy(raw_sections)
            areas.append(
                {
                    "id": area.id,
                    "nazev": area.nazev,
                    "popis": area.popis,
                    "poradi": area.poradi,
                    "aktivni": area.aktivni,
                    "sekce": sections,
                }
            )
        return areas

    def _preserve_missing_questions(self, areas: list[dict], inspection_id: int) -> None:
        locations = _question_locations(areas)
        seen: set[tuple[str, str, str, str, str]] = set()
        for record in self._stored_questions(inspection_id):
            if not record.question_id:
                continue
            if _question_is_represented(record, locations):
                continue
            key = (
                record.area_id,
                record.area_label,
                record.section_id,
                record.section_label,
                record.question_id,
            )
            if key in seen:
                continue
            seen.add(key)
            _place_preserved_question(areas, record)
            locations = _question_locations(areas)

    def _preserve_missing_sections(self, areas: list[dict], inspection_id: int) -> None:
        for summary in self._summaries.get_for_inspection(inspection_id):
            area_id = str(summary.area_id or "").strip()
            section_id = str(summary.section_id or "").strip()
            if not area_id or not section_id:
                continue
            if _section_by_id(areas, area_id, section_id) is not None:
                continue
            _place_preserved_section(areas, area_id=area_id, section_id=section_id)

    def _stored_questions(self, inspection_id: int) -> list[_StoredQuestion]:
        records: list[_StoredQuestion] = []
        for row in control_result_service.get_for_entity(ENTITY_PROVERKY, inspection_id):
            records.append(
                _StoredQuestion(
                    question_id=str(row.source_control_point_id or "").strip(),
                    question_label=str(row.source_control_point_label or "").strip(),
                    area_id=str(row.source_area_id or "").strip(),
                    area_label=str(row.source_area_label or "").strip(),
                    section_id=str(row.source_section_id or "").strip(),
                    section_label=str(row.source_section_label or "").strip(),
                )
            )
        for finding in finding_service.get_for_entity(ENTITY_PROVERKY, inspection_id):
            records.append(
                _StoredQuestion(
                    question_id=str(finding.source_control_point_id or "").strip(),
                    question_label=str(finding.source_control_point_label or "").strip(),
                    area_id="",
                    area_label=str(finding.source_area_label or "").strip(),
                    section_id="",
                    section_label=str(finding.source_section_label or "").strip(),
                )
            )
        for override in self._overrides.list_for_inspection(inspection_id):
            records.append(
                _StoredQuestion(
                    question_id=str(override.source_control_point_id or "").strip(),
                    question_label="",
                    area_id=str(override.source_area_id or "").strip(),
                    area_label="",
                    section_id=str(override.source_section_id or "").strip(),
                    section_label="",
                )
            )
        return records


def inspection_requires_methodology_snapshot(inspection: BozpInspection) -> bool:
    """Dokončená a rozpracovaná prověrka snímek potřebuje. Naplánovaná bez zahájení ne."""
    if getattr(inspection, "finished_at", None) is not None:
        return True
    if getattr(inspection, "started_at", None) is not None:
        return True
    status = str(getattr(inspection, "status", "") or "").strip()
    return status in _FROZEN_STATUSES


def _content_hash(payload: dict) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _question_locations(areas: list[dict]) -> list[_QuestionLocation]:
    locations: list[_QuestionLocation] = []

    def walk(area: dict, sections: list) -> None:
        area_id = str(area.get("id") or "").strip()
        area_label = str(area.get("nazev") or "").strip()
        for section in sections:
            if not isinstance(section, dict):
                continue
            section_id = str(section.get("id") or "").strip()
            section_label = str(section.get("nazev") or "").strip()
            for item in section.get("kontrolni_body") or []:
                if not isinstance(item, dict):
                    continue
                question_id = str(item.get("id") or "").strip()
                if not question_id:
                    continue
                locations.append(
                    _QuestionLocation(
                        area_id=area_id,
                        area_label=area_label,
                        section_id=section_id,
                        section_label=section_label,
                        question_id=question_id,
                    )
                )
            nested = section.get("sekce") or []
            if isinstance(nested, list):
                walk(area, nested)

    for area in areas:
        if isinstance(area, dict):
            walk(area, area.get("sekce") or [])
    return locations


def _question_is_represented(record: _StoredQuestion, locations: list[_QuestionLocation]) -> bool:
    """Otázka už ve snímku je a uložená vazba na ni jednoznačně sedí."""
    same_id = [item for item in locations if item.question_id == record.question_id]
    if record.area_id and record.section_id:
        id_hits = [
            item
            for item in same_id
            if item.area_id == record.area_id and item.section_id == record.section_id
        ]
        if len(id_hits) == 1 and _labels_fit(id_hits[0], record):
            return True
        if id_hits:
            return False

    if record.area_label and record.section_label:
        label_hits = [
            item
            for item in same_id
            if item.area_label == record.area_label and item.section_label == record.section_label
        ]
        if len(label_hits) == 1 and _ids_fit(label_hits[0], record):
            return True
        if len(label_hits) > 1:
            return False

    if len(same_id) == 1 and _ids_fit(same_id[0], record) and _labels_fit(same_id[0], record):
        return True
    return False


def _labels_fit(location: _QuestionLocation, record: _StoredQuestion) -> bool:
    if record.area_label and record.area_label != location.area_label:
        return False
    if record.section_label and record.section_label != location.section_label:
        return False
    return True


def _ids_fit(location: _QuestionLocation, record: _StoredQuestion) -> bool:
    if record.area_id and record.area_id != location.area_id:
        return False
    if record.section_id and record.section_id != location.section_id:
        return False
    return True


def _place_preserved_question(areas: list[dict], record: _StoredQuestion) -> None:
    area = _area_for_preserved_question(areas, record)
    section = _section_for_preserved_question(area, record)
    questions = section.setdefault("kontrolni_body", [])
    if not isinstance(questions, list):
        questions = []
        section["kontrolni_body"] = questions
    if any(str(item.get("id") or "").strip() == record.question_id for item in questions if isinstance(item, dict)):
        return
    questions.append(
        {
            "id": record.question_id,
            "nazev": record.question_label or record.question_id,
            "popis": "",
            "poradi": 100000 + len(questions),
            "aktivni": True,
            "snapshot_origin": SNAPSHOT_ORIGIN_PRESERVED_QUESTION,
        }
    )


def _area_for_preserved_question(areas: list[dict], record: _StoredQuestion) -> dict:
    if record.area_id and record.area_label:
        matches = [
            area
            for area in areas
            if str(area.get("id") or "").strip() == record.area_id
            and str(area.get("nazev") or "").strip() == record.area_label
        ]
        if len(matches) == 1:
            return matches[0]
    elif record.area_label and not record.area_id:
        matches = [
            area for area in areas if str(area.get("nazev") or "").strip() == record.area_label
        ]
        if len(matches) == 1:
            return matches[0]
    elif record.area_id and not record.area_label:
        matches = [area for area in areas if str(area.get("id") or "").strip() == record.area_id]
        if len(matches) == 1:
            return matches[0]

    area_id = record.area_id
    if not area_id or any(str(area.get("id") or "").strip() == area_id for area in areas):
        area_id = _synthetic_id(areas, "snapshot_oblast")
    area = {
        "id": area_id,
        "nazev": record.area_label or area_id,
        "popis": "",
        "poradi": 100000 + len(areas),
        "aktivni": True,
        "sekce": [],
        "snapshot_origin": SNAPSHOT_ORIGIN_PRESERVED_QUESTION,
    }
    areas.append(area)
    return area


def _section_for_preserved_question(area: dict, record: _StoredQuestion) -> dict:
    sections = area.setdefault("sekce", [])
    if not isinstance(sections, list):
        sections = []
        area["sekce"] = sections
    if record.section_id and record.section_label:
        matches = [
            section
            for section in sections
            if isinstance(section, dict)
            and str(section.get("id") or "").strip() == record.section_id
            and str(section.get("nazev") or "").strip() == record.section_label
        ]
        if len(matches) == 1:
            return matches[0]
    elif record.section_label and not record.section_id:
        matches = [
            section
            for section in sections
            if isinstance(section, dict) and str(section.get("nazev") or "").strip() == record.section_label
        ]
        if len(matches) == 1:
            return matches[0]
    elif record.section_id and not record.section_label:
        matches = [
            section
            for section in sections
            if isinstance(section, dict) and str(section.get("id") or "").strip() == record.section_id
        ]
        if len(matches) == 1 and not _section_has_other_question(matches[0], record.question_id):
            return matches[0]

    section_id = record.section_id
    used = {
        str(section.get("id") or "").strip()
        for section in sections
        if isinstance(section, dict)
    }
    if not section_id or section_id in used:
        section_id = _synthetic_id(sections, "snapshot_podoblast")
    section = _empty_section(
        section_id,
        record.section_label or section_id,
        poradi=100000 + len(sections),
        origin=SNAPSHOT_ORIGIN_PRESERVED_QUESTION,
    )
    sections.append(section)
    return section


def _section_has_other_question(section: dict, question_id: str) -> bool:
    for item in section.get("kontrolni_body") or []:
        if isinstance(item, dict) and str(item.get("id") or "").strip() not in {"", question_id}:
            return True
    return False


def _place_preserved_section(areas: list[dict], *, area_id: str, section_id: str) -> None:
    matches = [area for area in areas if str(area.get("id") or "").strip() == area_id]
    if len(matches) == 1:
        area = matches[0]
    else:
        area = {
            "id": area_id,
            "nazev": area_id,
            "popis": "",
            "poradi": 100000 + len(areas),
            "aktivni": True,
            "sekce": [],
            "snapshot_origin": SNAPSHOT_ORIGIN_PRESERVED_SECTION,
        }
        areas.append(area)
    sections = area.setdefault("sekce", [])
    if not isinstance(sections, list):
        sections = []
        area["sekce"] = sections
    sections.append(
        _empty_section(
            section_id,
            section_id,
            poradi=100000 + len(sections),
            origin=SNAPSHOT_ORIGIN_PRESERVED_SECTION,
        )
    )


def _empty_section(section_id: str, nazev: str, *, poradi: int, origin: str) -> dict:
    return {
        "id": section_id,
        "nazev": nazev,
        "popis": "",
        "poradi": poradi,
        "aktivni": True,
        "sekce": [],
        "postup_kontroly": [],
        "kontrolni_body": [],
        "typicke_zavady": [],
        "doporucene_postupy": [],
        "legislativa": [],
        "historie": [],
        "snapshot_origin": origin,
    }


def _section_by_id(areas: list[dict], area_id: str, section_id: str) -> dict | None:
    for area in areas:
        if str(area.get("id") or "").strip() != area_id:
            continue
        found = _find_section(area.get("sekce") or [], section_id)
        if found is not None:
            return found
    return None


def _find_section(sections: list, section_id: str) -> dict | None:
    for section in sections:
        if not isinstance(section, dict):
            continue
        if str(section.get("id") or "").strip() == section_id:
            return section
        nested = section.get("sekce") or []
        if isinstance(nested, list):
            found = _find_section(nested, section_id)
            if found is not None:
                return found
    return None


def _synthetic_id(items: list, prefix: str) -> str:
    used = set()
    for item in items:
        if isinstance(item, dict):
            used.add(str(item.get("id") or "").strip())
    number = 1
    while f"{prefix}_{number}" in used:
        number += 1
    return f"{prefix}_{number}"


inspection_methodology_snapshot_service = InspectionMethodologySnapshotService()
