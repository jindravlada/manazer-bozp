"""Export uloženého přehledu vypořádání zjištění z interních auditů.

Text dokumentu se skládá jen z historického snímku. Šablonu vykreslí
společný ODT engine Manažera BOZP.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

from core.export import (
    OdtExportEngine,
    OdtExportError,
    OdtParagraph,
    OdtRichContent,
    OdtXmlFragment,
)
from core.services.storage_service import storage_service
from core.shared.constants import (
    FINDING_STATUS_OTEVRENE,
    FINDING_STATUS_V_PROCESU,
    FINDING_STATUS_VYPORADANO,
    SETTLEMENT_SOURCE_AUDITY,
)
from core.shared.finding_display import finding_status_label, finding_type_label
from core.shared.modely.finding_settlement_overview import (
    FindingSettlementOverview,
    FindingSettlementOverviewItem,
)
from core.shared.sluzby.finding_settlement_overview_service import (
    finding_settlement_overview_service,
)

SECTION_SETTLED_BASELINE = "Vypořádaná zjištění"
SECTION_SETTLED_SINCE = "Vypořádaná od posledního přehledu"
COLUMN_SETTLED_ON = "Datum vypořádání"
COLUMN_COMPLETED_ON = "Datum splnění"
SECTION_UNSETTLED = "Dosud nevypořádaná zjištění"
SECTION_NEW = "Nová zjištění"
SECTION_REOPENED = "Znovuotevřená zjištění"
EMPTY_SECTION = "Žádná zjištění."
BASELINE_STATE_HEADING = "VÝCHOZÍ STAV"
CURRENT_STATE_HEADING = "AKTUÁLNÍ STAV"
CHANGES_HEADING = "ZMĚNY OD PŘEDCHOZÍHO PŘEHLEDU"

_OPEN_STATUSES = frozenset({FINDING_STATUS_OTEVRENE, FINDING_STATUS_V_PROCESU})
_TASK_VALUE_MISSING = "neuvedeno"
# Stejný textový styl doplňuje OdtExportEngine, protože sestava má i bohatý text.
_TASK_VALUE_STYLE = "AuditBold"


class PrehledVyporadaniExportError(Exception):
    """Uložený přehled nelze zobrazit ani exportovat."""


@dataclass(frozen=True)
class PrehledVyporadaniItemView:
    audit_label: str
    workplace_name: str
    finding_type_label: str
    process_label: str
    verification_area_label: str
    description: str
    recommended_action: str
    status_label: str
    resolved_at_label: str
    task_label: str
    has_task: bool
    task_due_on: date | None
    task_responsible_person: str
    task_completed_on: date | None
    task_completion_captured: bool
    task_assignment_captured: bool
    categories: str
    description_snapshot: str
    source_number: str
    source_year: int | None


@dataclass(frozen=True)
class PrehledVyporadaniView:
    overview_id: int
    sequence_number: int
    presented_label: str
    period_label: str
    note: str
    total_count: int
    settled_count: int
    in_process_count: int
    open_count: int
    type_counts: tuple[tuple[str, int], ...]
    settled_since_count: int
    unsettled_count: int
    new_count: int
    reopened_count: int
    settled_items: tuple[PrehledVyporadaniItemView, ...]
    unsettled_items: tuple[PrehledVyporadaniItemView, ...]
    new_items: tuple[PrehledVyporadaniItemView, ...]
    reopened_items: tuple[PrehledVyporadaniItemView, ...]
    items: tuple[PrehledVyporadaniItemView, ...]

    @property
    def shows_changes(self) -> bool:
        return self.sequence_number > 0


def format_audit_reference(number: str, year: int | None) -> str:
    """Číslo auditu pro dokument. Rok přidá jen tehdy, když v čísle ještě není."""
    text = str(number or "").strip()
    if year is None:
        return text or "—"
    year_text = str(int(year))
    if not text:
        return year_text
    if re.search(rf"(^|[^\d]){re.escape(year_text)}([^\d]|$)", text):
        return text
    return f"{text}/{year_text}"


def count_with_percent(count: int, total: int) -> str:
    """Podíl z uloženého počtu. Při nule nepočítá procenta."""
    value = int(count)
    whole = int(total)
    if whole <= 0:
        return str(value)
    share = (100 * value + whole // 2) // whole
    return f"{value} ({share} %)"


def format_overview_date(value: date | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d.%m.%Y")


def period_label_for(overview: FindingSettlementOverview) -> str:
    if int(overview.sequence_number) == 0 or overview.period_from is None:
        return f"výchozí stav k {format_overview_date(overview.period_to)}"
    return (
        f"{format_overview_date(overview.period_from)} – "
        f"{format_overview_date(overview.period_to)}"
    )


def presented_date_problem(value: date | None, previous: date | None) -> str | None:
    if value is None:
        return "Datum předložení není platné."
    if previous is not None and value < previous:
        return "Datum předložení nesmí být starší než datum předchozího přehledu."
    return None


def scope_warning(completed_record_count: int, finding_count: int) -> str:
    if completed_record_count <= 0:
        return "Neexistuje žádný dokončený interní audit. Přehled bude prázdný."
    if finding_count <= 0:
        return "Dokončené audity neobsahují žádná zjištění. Přehled bude prázdný."
    return ""


class PrehledVyporadaniExportService:
    TEMPLATE_NAME = "PrehledVyporadaniZjisteni.odt"
    TEMPLATE_SUBDIR = "exporty"
    EXPORT_SUBDIR = "prehledy_vyporadani"

    def __init__(self) -> None:
        self.engine = OdtExportEngine()

    def template_path(self) -> Path:
        return storage_service.resolve_editable_template(
            self.TEMPLATE_SUBDIR,
            self.TEMPLATE_NAME,
        )

    def load_view(self, overview_id: int) -> PrehledVyporadaniView:
        overview = finding_settlement_overview_service.get_overview(int(overview_id))
        if overview is None or overview.source_type != SETTLEMENT_SOURCE_AUDITY:
            raise PrehledVyporadaniExportError(
                "Historický přehled nebyl nalezen."
            )
        if overview.presented_at is None or overview.period_to is None:
            raise PrehledVyporadaniExportError(
                "Historický přehled je poškozený a nelze ho použít."
            )
        items = finding_settlement_overview_service.items_for(int(overview.id))
        return build_view(overview, items)

    def generate(
        self,
        overview_id: int,
        *,
        output_path: Path | None = None,
    ) -> Path:
        view = self.load_view(overview_id)
        template = self.template_path()
        if not template.exists():
            raise PrehledVyporadaniExportError(
                f"Šablona přehledu vypořádání nebyla nalezena: {template}"
            )
        target = output_path or storage_service.export_file(
            self.EXPORT_SUBDIR,
            self._output_filename(view.sequence_number),
        )
        values = placeholder_values(view, show_unsettled_task_assignment=True)
        try:
            return self.engine.render(template, target, values)
        except (OdtExportError, OSError, FileNotFoundError) as exc:
            raise PrehledVyporadaniExportError(
                f"Přehled se nepodařilo exportovat.\n\n{exc}"
            ) from exc

    @staticmethod
    def _output_filename(sequence_number: int) -> str:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"PrehledVyporadani-{int(sequence_number)}_{stamp}.odt"


def build_view(
    overview: FindingSettlementOverview,
    items: list[FindingSettlementOverviewItem],
) -> PrehledVyporadaniView:
    type_counts = _type_counts(overview)
    if int(overview.total_count) != len(items):
        raise PrehledVyporadaniExportError(
            "Historický přehled je poškozený a nelze ho použít."
        )
    if sum(count for _label, count in type_counts) != int(overview.total_count):
        raise PrehledVyporadaniExportError(
            "Historický přehled je poškozený a nelze ho použít."
        )

    sequence = int(overview.sequence_number)
    views = tuple(_item_view(item, sequence) for item in items)
    by_identity = {id(item): view for item, view in zip(items, views, strict=True)}
    settled_source = _settled_source(items, sequence)
    unsettled_source = [item for item in items if item.status in _OPEN_STATUSES]
    new_source = [item for item in items if sequence > 0 and item.is_new]
    reopened_source = [item for item in items if sequence > 0 and item.reopened]
    return PrehledVyporadaniView(
        overview_id=int(overview.id),
        sequence_number=sequence,
        presented_label=format_overview_date(overview.presented_at),
        period_label=period_label_for(overview),
        note=str(overview.note or "").strip(),
        total_count=int(overview.total_count),
        settled_count=int(overview.settled_count),
        in_process_count=int(overview.in_process_count),
        open_count=int(overview.open_count),
        type_counts=type_counts,
        settled_since_count=sum(1 for item in items if item.settled_since_previous),
        unsettled_count=len(unsettled_source),
        new_count=len(new_source),
        reopened_count=len(reopened_source),
        settled_items=tuple(by_identity[id(item)] for item in settled_source),
        unsettled_items=tuple(by_identity[id(item)] for item in unsettled_source),
        new_items=tuple(by_identity[id(item)] for item in new_source),
        reopened_items=tuple(by_identity[id(item)] for item in reopened_source),
        items=views,
    )


def placeholder_values(
    view: PrehledVyporadaniView,
    *,
    record_heading: str = "Audit / provoz",
    include_presented_date: bool = False,
    show_unsettled_task_assignment: bool = False,
) -> dict[str, object]:
    if include_presented_date:
        if view.sequence_number == 0:
            title = "Přehled č. 0 – výchozí stav"
        else:
            title = f"Přehled č. {view.sequence_number}"
        header = [
            OdtParagraph.text(title, style="MgmtMeta"),
            OdtParagraph.text(
                f"Datum předložení: {view.presented_label}",
                style="MgmtMeta",
            ),
            OdtParagraph.text(f"Období: {view.period_label}", style="MgmtMeta"),
        ]
    elif view.sequence_number == 0:
        header = [
            OdtParagraph.text("Přehled č. 0 – výchozí stav", style="MgmtMeta"),
            OdtParagraph.text(f"Stav k: {view.presented_label}", style="MgmtMeta"),
        ]
    else:
        header = [
            OdtParagraph.text(
                f"Přehled č. {view.sequence_number}",
                style="MgmtMeta",
            ),
            OdtParagraph.text(f"Období: {view.period_label}", style="MgmtMeta"),
        ]
    if view.sequence_number <= 0:
        settled_section: OdtXmlFragment | OdtRichContent = OdtRichContent(
            paragraphs=[],
            omit_when_empty=True,
        )
    else:
        settled_section = _settled_section(
            SECTION_SETTLED_SINCE,
            view.settled_items,
            record_heading=record_heading,
        )
    return {
        "hlavicka": OdtRichContent(paragraphs=header),
        "souhrn": _summary(view),
        "sekce_vyporadana": settled_section,
        "sekce_nevyporadana": _status_section(
            SECTION_UNSETTLED,
            view.unsettled_items,
            record_heading=record_heading,
            show_task_assignment=show_unsettled_task_assignment,
        ),
        "sekce_nova": _optional_status_section(
            view.shows_changes,
            SECTION_NEW,
            view.new_items,
            record_heading=record_heading,
        ),
        "sekce_znovuotevrena": OdtRichContent(paragraphs=[], omit_when_empty=True),
    }


def _summary(view: PrehledVyporadaniView) -> OdtRichContent:
    if view.sequence_number <= 0:
        paragraphs = [OdtParagraph.text(BASELINE_STATE_HEADING, style="H")]
        paragraphs.extend(_unsettled_state_lines(view))
        return OdtRichContent(paragraphs=paragraphs)
    paragraphs = [
        OdtParagraph.text(CHANGES_HEADING, style="H"),
        OdtParagraph.text(f"Nová zjištění: {view.new_count}", style="MgmtMeta"),
        OdtParagraph.text(
            f"Vypořádaná od posledního přehledu: {view.settled_since_count}",
            style="MgmtMeta",
        ),
        OdtParagraph.text(
            f"Znovuotevřená zjištění: {view.reopened_count}",
            style="MgmtMeta",
        ),
        OdtParagraph.text(CURRENT_STATE_HEADING, style="H"),
    ]
    paragraphs.extend(_unsettled_state_lines(view))
    return OdtRichContent(paragraphs=paragraphs)


def _unsettled_state_lines(view: PrehledVyporadaniView) -> list:
    unsettled = int(view.in_process_count) + int(view.open_count)
    return [
        OdtParagraph.text(
            f"Dosud nevypořádaná zjištění: {unsettled}",
            style="MgmtMeta",
        ),
        OdtParagraph.text("Z toho:", style="MgmtMeta"),
        OdtParagraph.text(
            f"- V procesu: {view.in_process_count}",
            style="MgmtMeta",
        ),
        OdtParagraph.text(
            f"- Otevřená: {view.open_count}",
            style="MgmtMeta",
        ),
    ]


def _optional_status_section(
    enabled: bool,
    title: str,
    items: tuple[PrehledVyporadaniItemView, ...],
    *,
    record_heading: str,
) -> OdtXmlFragment | OdtRichContent:
    if not enabled:
        return OdtRichContent(paragraphs=[], omit_when_empty=True)
    return _status_section(title, items, record_heading=record_heading)


def _settled_section(
    title: str,
    items: tuple[PrehledVyporadaniItemView, ...],
    *,
    record_heading: str,
) -> OdtXmlFragment:
    if not items:
        return _empty_section(title)
    use_completion_date = all(item.task_completion_captured for item in items)
    date_heading = COLUMN_COMPLETED_ON if use_completion_date else COLUMN_SETTLED_ON
    rows = tuple(
        (
            _audit_workplace(item),
            _finding_text(item),
            _settled_date_label(item),
        )
        for item in items
    )
    return _section_with_table(
        title,
        table_name="TabulkaVyporadana",
        column_styles=("MgmtColAudit", "MgmtColFindingWide", "MgmtColDate"),
        headers=(record_heading, "Zjištění", date_heading),
        rows=rows,
    )


def _status_section(
    title: str,
    items: tuple[PrehledVyporadaniItemView, ...],
    *,
    record_heading: str,
    show_task_assignment: bool = False,
) -> OdtXmlFragment:
    if not items:
        return _empty_section(title)
    rows = tuple(
        (
            _audit_workplace(item),
            _finding_text(item),
            item.status_label or "—",
            _task_column_text(item, show_assignment=show_task_assignment),
        )
        for item in items
    )
    return _section_with_table(
        title,
        table_name=_table_name(title),
        column_styles=(
            "MgmtColAudit",
            "MgmtColFinding",
            "MgmtColStatus",
            "MgmtColTask",
        ),
        headers=(record_heading, "Zjištění", "Stav", "Úkol"),
        rows=rows,
        formatted_columns=frozenset({3}) if show_task_assignment else frozenset(),
    )


def _empty_section(title: str) -> OdtXmlFragment:
    return OdtXmlFragment(
        xml=(
            _heading(title)
            + f'<text:p text:style-name="MgmtMeta">{escape(EMPTY_SECTION)}</text:p>'
        )
    )


def _section_with_table(
    title: str,
    *,
    table_name: str,
    column_styles: tuple[str, ...],
    headers: tuple[str, ...],
    rows: tuple[tuple[str, ...], ...],
    formatted_columns: frozenset[int] = frozenset(),
) -> OdtXmlFragment:
    columns = "".join(
        f'<table:table-column table:style-name="{style}"/>'
        for style in column_styles
    )
    header = (
        "<table:table-header-rows>"
        '<table:table-row table:style-name="MgmtRow">'
        + "".join(_cell(value, header=True) for value in headers)
        + "</table:table-row></table:table-header-rows>"
    )
    body = "".join(
        '<table:table-row table:style-name="MgmtRow">'
        + "".join(
            _cell(value, formatted=index in formatted_columns)
            for index, value in enumerate(row)
        )
        + "</table:table-row>"
        for row in rows
    )
    table = (
        f'<table:table table:name="{escape(table_name)}" table:style-name="MgmtTable">'
        f"{columns}{header}{body}</table:table>"
    )
    return OdtXmlFragment(xml=_heading(title) + table)


def _heading(title: str) -> str:
    return f'<text:p text:style-name="H">{escape(title)}</text:p>'


def _cell(value: str, *, header: bool = False, formatted: bool = False) -> str:
    style = "MgmtHeaderCell" if header else "MgmtCell"
    paragraph = "MgmtHeader" if header else "MgmtText"
    content = value if formatted else _odt_text(value)
    return (
        f'<table:table-cell table:style-name="{style}" office:value-type="string">'
        f'<text:p text:style-name="{paragraph}">{content}</text:p>'
        "</table:table-cell>"
    )


def _settled_date_label(item: PrehledVyporadaniItemView) -> str:
    """Nový snímek ukáže Splněno dne. Starší přehled ponechá původní datum vypořádání."""
    if item.task_completion_captured:
        return format_overview_date(item.task_completed_on)
    return item.resolved_at_label


def _audit_workplace(item: PrehledVyporadaniItemView) -> str:
    reference = format_audit_reference(item.source_number, item.source_year)
    workplace = str(item.workplace_name or "").strip() or "—"
    return f"{reference}\n{workplace}"


def _task_column_text(
    item: PrehledVyporadaniItemView,
    *,
    show_assignment: bool,
) -> str:
    label = item.task_label or "—"
    if not show_assignment:
        return label
    text = _odt_text(label)
    if not item.has_task or not item.task_assignment_captured:
        return text
    return f"{text}<text:line-break/>{_task_assignment_line(item)}"


def _task_assignment_line(item: PrehledVyporadaniItemView) -> str:
    due = _task_due_label(item.task_due_on)
    person = _task_responsible_label(item.task_responsible_person)
    return f"Termín: {_bold_text(due)} | Odpovídá: {_bold_text(person)}"


def _task_due_label(value: date | None) -> str:
    if value is None:
        return _TASK_VALUE_MISSING
    return value.strftime("%d.%m.%Y")


def _task_responsible_label(value: str) -> str:
    text = str(value or "").strip()
    return text or _TASK_VALUE_MISSING


def _bold_text(value: str) -> str:
    return (
        f'<text:span text:style-name="{_TASK_VALUE_STYLE}">'
        f"{_odt_text(value)}</text:span>"
    )


def _finding_text(item: PrehledVyporadaniItemView) -> str:
    text = str(item.description_snapshot or "")
    if text.strip():
        return text
    return "—"


def _table_name(title: str) -> str:
    if title == SECTION_NEW:
        return "TabulkaNova"
    if title == SECTION_REOPENED:
        return "TabulkaZnovu"
    return "TabulkaNevyporadana"


def _odt_text(value: str) -> str:
    text = "" if value is None else str(value)
    escaped = escape(text)
    return (
        escaped.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "<text:line-break/>")
    )


def _item_view(
    item: FindingSettlementOverviewItem,
    sequence: int,
) -> PrehledVyporadaniItemView:
    year = "" if item.audit_year is None else str(item.audit_year)
    number = str(item.audit_number or "").strip()
    if number and year:
        audit_label = f"{number}/{year}"
    else:
        audit_label = number or year or "—"
    task_label = "—"
    if item.task_id:
        title = str(item.task_title or "").strip() or "—"
        status = str(item.task_status or "").strip() or "—"
        task_label = f"{title} ({status})"
    return PrehledVyporadaniItemView(
        audit_label=audit_label,
        workplace_name=str(item.workplace_name or ""),
        finding_type_label=finding_type_label(str(item.finding_type or "")),
        process_label=str(item.process_label or ""),
        verification_area_label=str(item.verification_area_label or ""),
        description=str(item.description or ""),
        recommended_action=str(item.recommended_action or ""),
        status_label=finding_status_label(str(item.status or "")),
        resolved_at_label=format_overview_date(item.resolved_at),
        task_label=task_label,
        has_task=item.task_id is not None,
        task_due_on=item.task_due_date,
        task_responsible_person=str(item.task_responsible_person or ""),
        task_completed_on=item.task_completed_date,
        task_completion_captured=bool(item.task_completion_captured),
        task_assignment_captured=bool(item.task_assignment_captured),
        categories=_categories(item, sequence),
        description_snapshot=str(item.description or ""),
        source_number=str(item.audit_number or ""),
        source_year=None if item.audit_year is None else int(item.audit_year),
    )


def _categories(item: FindingSettlementOverviewItem, sequence: int) -> str:
    if sequence <= 0:
        return "výchozí stav"
    names: list[str] = []
    if item.settled_since_previous:
        names.append("vypořádané od posledního přehledu")
    if item.still_unsettled or item.status in _OPEN_STATUSES:
        names.append("dosud nevypořádané")
    if item.is_new:
        names.append("nové zjištění")
    if item.reopened:
        names.append("znovuotevřené")
    if item.resettled:
        names.append("opakovaně vypořádané")
    return ", ".join(names) if names else "—"


def _settled_source(
    items: list[FindingSettlementOverviewItem],
    sequence: int,
) -> list[FindingSettlementOverviewItem]:
    if sequence == 0:
        return [item for item in items if item.status == FINDING_STATUS_VYPORADANO]
    return [item for item in items if item.settled_since_previous]


def _type_counts(
    overview: FindingSettlementOverview,
) -> tuple[tuple[str, int], ...]:
    raw_text = overview.type_counts_json if overview.type_counts_json else "{}"
    try:
        raw = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise PrehledVyporadaniExportError(
            "Historický přehled je poškozený a nelze ho použít."
        ) from exc
    if not isinstance(raw, dict):
        raise PrehledVyporadaniExportError(
            "Historický přehled je poškozený a nelze ho použít."
        )
    counts: list[tuple[str, int]] = []
    for key, value in raw.items():
        try:
            count = int(value)
        except (TypeError, ValueError) as exc:
            raise PrehledVyporadaniExportError(
                "Historický přehled je poškozený a nelze ho použít."
            ) from exc
        counts.append((finding_type_label(str(key)), count))
    counts.sort(key=lambda row: row[0])
    return tuple(counts)


prehled_vyporadani_export_service = PrehledVyporadaniExportService()
