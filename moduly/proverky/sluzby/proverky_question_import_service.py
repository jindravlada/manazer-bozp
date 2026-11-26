"""Hromadný import otázek do živého katalogu prověrek."""

from __future__ import annotations

import csv
import io
import json
import unicodedata
from dataclasses import dataclass, field

from moduly.proverky.constants import (
    CONTROL_POINT_SEVERITY_DEFAULT,
    CONTROL_POINT_SEVERITY_KRITICKA,
    CONTROL_POINT_SEVERITY_NIZKA,
    CONTROL_POINT_SEVERITY_STREDNI,
    CONTROL_POINT_SEVERITY_VYSOKA,
    OBJECTIVE_EVIDENCE_FIELD,
)
from moduly.proverky.sluzby.proverky_knowledge_service import (
    proverky_knowledge_service,
)
from core.shared.verification_type import (
    VERIFICATION_TYPE_DEFAULT,
    VERIFICATION_TYPE_DOCUMENTATION,
    VERIFICATION_TYPE_TERRAIN,
)

_SEVERITIES = {
    "kriticka": CONTROL_POINT_SEVERITY_KRITICKA,
    "vysoka": CONTROL_POINT_SEVERITY_VYSOKA,
    "stredni": CONTROL_POINT_SEVERITY_STREDNI,
    "nizka": CONTROL_POINT_SEVERITY_NIZKA,
}
_VERIFICATION = {
    "dokumentace": VERIFICATION_TYPE_DOCUMENTATION,
    "documentation": VERIFICATION_TYPE_DOCUMENTATION,
    "teren": VERIFICATION_TYPE_TERRAIN,
    "terrain": VERIFICATION_TYPE_TERRAIN,
}
_HEADER_FIELDS = {
    "oblast": "oblast",
    "podoblast": "podoblast",
    "nazev": "nazev",
    "popis": "popis",
    "zavaznost": "zavaznost",
    "typ overeni": "typ_overeni",
    "verification type": "typ_overeni",
    "pozadovany objektivni dukaz": "evidence",
}


@dataclass
class QuestionImportRow:
    line: int
    oblast: str = ""
    podoblast: str = ""
    nazev: str = ""
    popis: str = ""
    zavaznost: str = ""
    verification_type: str = ""
    evidence: str = ""
    action: str = "new"
    message: str = ""


@dataclass
class QuestionImportPreview:
    rows: list[QuestionImportRow] = field(default_factory=list)
    file_errors: list[str] = field(default_factory=list)
    areas_to_create: list[str] = field(default_factory=list)
    sections_to_create: list[tuple[str, str]] = field(default_factory=list)

    @property
    def new_count(self) -> int:
        return sum(1 for row in self.rows if row.action == "new")

    @property
    def duplicate_count(self) -> int:
        return sum(1 for row in self.rows if row.action == "duplicate")

    @property
    def error_count(self) -> int:
        return len(self.file_errors) + sum(1 for row in self.rows if row.action == "error")

    @property
    def can_import(self) -> bool:
        return (
            self.new_count > 0
            and not self.file_errors
            and not any(row.action == "error" for row in self.rows)
        )


def preview_question_import(text: str, suffix: str = "") -> QuestionImportPreview:
    """Načte CSV nebo JSON a porovná ho s živým katalogem. Nic nezapisuje."""
    preview = QuestionImportPreview()
    raw_rows, errors = _parse_import_text(text, suffix)
    if errors:
        preview.file_errors.extend(errors)
        return preview
    if not raw_rows:
        preview.file_errors.append("Soubor neobsahuje žádné otázky.")
        return preview
    _classify_rows(preview, raw_rows)
    return preview


def apply_question_import(
    preview: QuestionImportPreview,
    *,
    create_missing: bool,
) -> tuple[int, list[str]]:
    """Zapíše nové otázky. Existující otázky nemění a při chybě katalog nechá beze změny."""
    if not preview.can_import:
        return 0, ["Import obsahuje chyby nebo žádné nové otázky."]
    if (preview.areas_to_create or preview.sections_to_create) and not create_missing:
        return 0, ["Chybějící oblasti nebo podoblasti nebyly potvrzeny."]

    service = proverky_knowledge_service
    service.ensure_catalogs()
    areas = service.get_areas(include_inactive=True, ensure=False)
    drafts: dict[str, _AreaDraft] = {}
    for area in areas:
        knowledge = service.load_area_knowledge(area, ensure=False)
        if knowledge is None:
            return 0, [f"Oblast „{area.nazev}“ nejde načíst. Import neproběhl."]
        drafts[_fold(area.nazev)] = _AreaDraft(area=area, knowledge=knowledge, is_new=False)

    index_entries: list[dict] = []
    reserved_ids = {area.id for area in areas}
    next_area_order = _next_order(area.poradi for area in areas)
    changed_existing: set[str] = set()

    for row in preview.rows:
        if row.action != "new":
            continue
        area_key = _fold(row.oblast)
        draft = drafts.get(area_key)
        if draft is None:
            if not create_missing:
                return 0, ["Chybějící oblasti nebo podoblasti nebyly potvrzeny."]
            area_id = service.generate_item_id(row.oblast, reserved_ids)
            reserved_ids.add(area_id)
            file_name = service._available_knowledge_filename(area_id)
            if file_name is None:
                return 0, ["Soubor nové oblasti se nepodařilo bezpečně pojmenovat."]
            path = service.resolve_knowledge_path(file_name)
            if path is None or path.exists():
                return 0, ["Soubor nové oblasti už existuje. Import neproběhl."]
            knowledge = {
                "verze": 1,
                "id": area_id,
                "nazev": row.oblast,
                "popis": "",
                "poradi": next_area_order,
                "aktivni": True,
                "sekce": [],
            }
            next_area_order += 10
            draft = _AreaDraft(
                area=None,
                knowledge=knowledge,
                is_new=True,
                file_name=file_name,
                path=path,
            )
            drafts[area_key] = draft
            index_entries.append(
                {
                    "id": area_id,
                    "nazev": row.oblast,
                    "popis": "",
                    "poradi": knowledge["poradi"],
                    "aktivni": True,
                    "soubor_znalosti": file_name,
                }
            )

        section = _section_by_name(draft.knowledge.get("sekce") or [], row.podoblast)
        if section is None:
            if not create_missing:
                return 0, ["Chybějící oblasti nebo podoblasti nebyly potvrzeny."]
            sections = draft.knowledge.setdefault("sekce", [])
            if not isinstance(sections, list):
                return 0, ["Katalog podoblastí je poškozený. Import neproběhl."]
            section_ids = _ids_in_tree(sections)
            section = {
                "id": service.generate_item_id(row.podoblast, section_ids),
                "nazev": row.podoblast,
                "popis": "",
                "poradi": _next_order(
                    int(item.get("poradi") or 0)
                    for item in sections
                    if isinstance(item, dict)
                ),
                "aktivni": True,
                "sekce": [],
                "postup_kontroly": [],
                "kontrolni_body": [],
                "typicke_zavady": [],
                "doporucene_postupy": [],
                "legislativa": [],
                "historie": [],
                "referencni_fotografie": [],
            }
            sections.append(section)
        elif isinstance(section, str):
            return 0, [section]

        questions = section.setdefault("kontrolni_body", [])
        if not isinstance(questions, list):
            return 0, ["Seznam otázek je poškozený. Import neproběhl."]
        if _fold(row.nazev) in {_fold(item.get("nazev")) for item in questions if isinstance(item, dict)}:
            return 0, ["Import by přepsal existující otázku, proto neproběhl."]
        question_ids = {
            str(item.get("id") or "").strip()
            for item in questions
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        }
        question = {
            "id": service.generate_item_id(row.nazev, question_ids),
            "nazev": row.nazev,
            "popis": row.popis,
            "poradi": _next_order(
                int(item.get("poradi") or 0)
                for item in questions
                if isinstance(item, dict)
            ),
            "aktivni": True,
            "zavaznost": row.zavaznost,
            "verification_type": row.verification_type,
        }
        if row.evidence:
            question[OBJECTIVE_EVIDENCE_FIELD] = row.evidence
        questions.append(question)
        if not draft.is_new and draft.area is not None:
            changed_existing.add(draft.area.id)

    new_files = [
        (draft.path, draft.knowledge)
        for draft in drafts.values()
        if draft.is_new and draft.path is not None
    ]
    updated = [
        (draft.area, draft.knowledge)
        for draft in drafts.values()
        if draft.area is not None and draft.area.id in changed_existing
    ]
    areas_index = None
    if index_entries:
        areas_index = service._load_json(service._areas_catalog_path())
        current = areas_index.get("oblasti")
        if not isinstance(current, list):
            return 0, ["Katalog oblastí je poškozený. Import neproběhl."]
        areas_index["oblasti"] = list(current) + index_entries

    if not service.commit_catalog_batch(
        updated_documents=updated,
        new_files=new_files,
        areas_index=areas_index,
    ):
        return 0, ["Import se nepodařilo uložit. Katalog zůstal beze změny."]
    return preview.new_count, []


@dataclass
class _AreaDraft:
    area: object
    knowledge: dict
    is_new: bool
    file_name: str = ""
    path: object = None


def _classify_rows(preview: QuestionImportPreview, raw_rows: list[tuple[int, dict]]) -> None:
    service = proverky_knowledge_service
    service.ensure_catalogs()
    areas = {
        _fold(area.nazev): area
        for area in service.get_areas(include_inactive=True, ensure=False)
    }
    knowledge_by_area: dict[str, dict] = {}
    known_names: dict[tuple[str, str], set[str]] = {}
    seen_new_areas: dict[str, str] = {}
    seen_new_sections: set[tuple[str, str]] = set()

    for line, raw in raw_rows:
        row = QuestionImportRow(line=line)
        oblast = str(raw.get("oblast") or "").strip()
        podoblast = str(raw.get("podoblast") or "").strip()
        nazev = str(raw.get("nazev") or "").strip()
        row.oblast = oblast
        row.podoblast = podoblast
        row.nazev = nazev
        row.popis = str(raw.get("popis") or "").strip()
        row.evidence = str(raw.get("evidence") or "").strip()
        if not oblast or not podoblast or not nazev:
            row.action = "error"
            row.message = "Oblast, podoblast i název jsou povinné."
            preview.rows.append(row)
            continue
        severity, severity_error = _parse_severity(raw.get("zavaznost"))
        verification, verification_error = _parse_verification(raw.get("typ_overeni"))
        if severity_error or verification_error:
            row.action = "error"
            row.message = severity_error or verification_error
            preview.rows.append(row)
            continue
        row.zavaznost = severity
        row.verification_type = verification

        area_key = _fold(oblast)
        section_key = _fold(podoblast)
        name_key = (area_key, section_key)
        if name_key not in known_names:
            known_names[name_key] = set()
            area = areas.get(area_key)
            if area is not None:
                knowledge = knowledge_by_area.get(area.id)
                if knowledge is None:
                    knowledge = service.load_area_knowledge(area, ensure=False) or {}
                    knowledge_by_area[area.id] = knowledge
                section = _section_by_name(knowledge.get("sekce") or [], podoblast)
                if isinstance(section, dict):
                    known_names[name_key] = {
                        _fold(item.get("nazev"))
                        for item in section.get("kontrolni_body") or []
                        if isinstance(item, dict)
                    }
                elif isinstance(section, str):
                    row.action = "error"
                    row.message = section
                    preview.rows.append(row)
                    continue
        if _fold(nazev) in known_names[name_key]:
            row.action = "duplicate"
            row.message = "Stejný název už v podoblasti je. Otázka se nepřepíše."
            preview.rows.append(row)
            continue
        known_names[name_key].add(_fold(nazev))
        if area_key not in areas and area_key not in seen_new_areas:
            seen_new_areas[area_key] = oblast
            preview.areas_to_create.append(oblast)
        section_identity = (area_key, section_key)
        area = areas.get(area_key)
        section_exists = False
        if area is not None:
            knowledge = knowledge_by_area.get(area.id) or {}
            section_exists = isinstance(_section_by_name(knowledge.get("sekce") or [], podoblast), dict)
        if not section_exists and section_identity not in seen_new_sections:
            seen_new_sections.add(section_identity)
            area_label = area.nazev if area is not None else seen_new_areas.get(area_key, oblast)
            preview.sections_to_create.append((area_label, podoblast))
        row.action = "new"
        preview.rows.append(row)


def _parse_import_text(text: str, suffix: str) -> tuple[list[tuple[int, dict]], list[str]]:
    stripped = str(text or "").lstrip("\ufeff").strip()
    if not stripped:
        return [], ["Soubor je prázdný."]
    kind = suffix.casefold()
    if kind == ".json" or stripped[0] in "[{":
        return _parse_json(stripped)
    return _parse_csv(stripped)


def _parse_json(text: str) -> tuple[list[tuple[int, dict]], list[str]]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return [], [f"JSON nejde načíst: {exc.msg}."]
    if isinstance(payload, dict):
        payload = payload.get("otazky")
    if not isinstance(payload, list):
        return [], ["JSON musí obsahovat seznam otázek."]
    rows: list[tuple[int, dict]] = []
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            return [], [f"Položka {index} není záznam otázky."]
        rows.append((index, _normalize_record(item)))
    return rows, []


def _parse_csv(text: str) -> tuple[list[tuple[int, dict]], list[str]]:
    first_line = text.splitlines()[0]
    delimiter = ";" if first_line.count(";") >= first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return [], ["CSV nemá hlavičku."]
    mapped = {_plain(name): name for name in reader.fieldnames if name}
    if "oblast" not in {_HEADER_FIELDS.get(_plain(name)) for name in mapped}:
        return [], ["CSV musí mít sloupce oblast, podoblast a název."]
    rows: list[tuple[int, dict]] = []
    for index, raw in enumerate(reader, start=2):
        if raw is None or not any(str(value or "").strip() for value in raw.values()):
            continue
        record = {}
        for header, value in raw.items():
            field_name = _HEADER_FIELDS.get(_plain(header))
            if field_name:
                record[field_name] = value
        rows.append((index, record))
    required = {"oblast", "podoblast", "nazev"}
    available = {_HEADER_FIELDS.get(_plain(name)) for name in mapped}
    if not required <= available:
        return [], ["CSV musí mít sloupce oblast, podoblast a název."]
    return rows, []


def _normalize_record(item: dict) -> dict:
    record = {}
    for key, value in item.items():
        field_name = _HEADER_FIELDS.get(_plain(key))
        if field_name:
            record[field_name] = value
    return record


def _parse_severity(value) -> tuple[str, str]:
    text = str(value or "").strip()
    if not text:
        return CONTROL_POINT_SEVERITY_DEFAULT, ""
    found = _SEVERITIES.get(_plain(text))
    if found is None:
        return "", f"Neznámá závažnost „{text}“."
    return found, ""


def _parse_verification(value) -> tuple[str, str]:
    text = str(value or "").strip()
    if not text:
        return VERIFICATION_TYPE_DEFAULT, ""
    found = _VERIFICATION.get(_plain(text))
    if found is None:
        return "", f"Neznámý typ ověření „{text}“."
    return found, ""


def _section_by_name(sections: list, nazev: str) -> dict | str | None:
    folded = _fold(nazev)
    found: list[dict] = []

    def walk(items: list) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            if _fold(item.get("nazev")) == folded:
                found.append(item)
            walk(item.get("sekce") or [])

    walk(sections)
    if not found:
        return None
    if len(found) > 1:
        return f"Podoblast „{nazev}“ není v oblasti jednoznačná."
    return found[0]


def _ids_in_tree(sections: list) -> set[str]:
    found: set[str] = set()

    def walk(items: list) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            section_id = str(item.get("id") or "").strip()
            if section_id:
                found.add(section_id)
            walk(item.get("sekce") or [])

    walk(sections)
    return found


def _next_order(values) -> int:
    current = [int(value or 0) for value in values]
    if not current:
        return 10
    return max(current) + 10


def _fold(value) -> str:
    return str(value or "").strip().casefold()


def _plain(value) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
    ascii_text = "".join(character for character in normalized if not unicodedata.combining(character))
    return " ".join(ascii_text.replace("_", " ").split())
