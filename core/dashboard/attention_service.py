"""Lehké sestavení položek panelu Nadcházející události a úkoly."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from core.dashboard.attention_item import (
    ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
    ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
    ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
    ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION,
    ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
    NAZEV_NEMOCENSKEHO_POJISTENI,
    ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
    ACCIDENT_ATTENTION_ITEM_TYPES,
    ITEM_TYPE_AUDIT,
    ITEM_TYPE_EXTERNAL_AUDIT,
    ITEM_TYPE_EXTERNAL_AUDIT_NC,
    ITEM_TYPE_EXTERNAL_AUDIT_PKZ,
    ITEM_TYPE_INSPECTION,
    ITEM_TYPE_MEETING,
    ITEM_TYPE_OZO_CONTRACT,
    ITEM_TYPE_OZO_PERSON_CERTIFICATE,
    ITEM_TYPE_QUALIFICATION_CERTIFICATE,
    ITEM_TYPE_TASK,
    ITEM_TYPE_YEARLY_PLAN_MONTH,
    TYPE_LABEL_TASK_CONTROL,
    SOURCE_LABEL_AUDIT,
    SOURCE_LABEL_EXTERNAL_AUDIT,
    SOURCE_LABEL_INSPECTION,
    SOURCE_LABEL_KNIHA_URAZU,
    SOURCE_LABEL_OZO_CONTRACT,
    SOURCE_LABEL_OZO_PERSON,
    SOURCE_LABEL_QUALIFICATION,
    SOURCE_LABEL_YEARLY_PLAN,
    AttentionItem,
    attention_item_identity,
    attention_item_is_overdue,
    default_attention_sort_key,
    meeting_dashboard_source_label,
)
from core.dashboard.state_supervision_attention import (
    attention_item_from_state_supervision_deadline,
    deadline_item_belongs_in_attention,
    deadline_item_belongs_in_reminders,
)
from core.shared.task_source_display import task_source_short_labels
from core.shared.working_days import first_working_day
from moduly.agenda.constants import (
    ITEM_TYPE_AUDIT_PLAN,
    ITEM_TYPE_INSPECTION_PLAN,
    PRIORITY_CRITICAL,
    TYPE_LABEL_PLAN,
)
from moduly.audity.constants import AUDIT_STATUS_PLANOVANO
from moduly.proverky.constants import INSPECTION_STATUS_PLANOVANO
from moduly.audity.sluzby.audit_service import audit_service
from moduly.proverky.sluzby.bozp_inspection_service import bozp_inspection_service
from moduly.rocni_plan.constants import (
    month_planning_attention_title,
    month_planning_source_id,
)
from moduly.rocni_plan.sluzby.yearly_plan_service import yearly_plan_service
from moduly.schuzky.constants import DEFAULT_MEETING_PRIORITY, STATUS_PLANNED
from moduly.schuzky.sluzby.meeting_service import meeting_service
from moduly.smlouvy_ozo.constants import STATUS_EXPIRED, UNIT_DAYS, status_label
from moduly.smlouvy_ozo.sluzby.certificate_attention import (
    is_certificate_due_for_attention,
)
from moduly.smlouvy_ozo.sluzby.ozo_contract_service import ozo_contract_service
from moduly.smlouvy_ozo.sluzby.ozo_contract_validity import (
    is_due_for_attention as is_ozo_contract_due_for_attention,
)
from moduly.smlouvy_ozo.sluzby.ozo_person_service import ozo_person_service
from moduly.smlouvy_ozo.sluzby.qualification_certificate_service import (
    qualification_certificate_service,
)
from moduly.ukoly.constants import TASK_STATUS_CANCELED, TASK_STATUS_CLOSED
from moduly.ukoly.sluzby.task_deadline import (
    is_waiting_effectiveness_check,
    task_urgency_due_date,
)
from moduly.ukoly.sluzby.task_service import task_service
from moduly.externi_audity.constants import (
    EXTERNAL_AUDIT_FINDING_STATUS_LABELS,
    EXTERNAL_AUDIT_FINDING_TYPE_IMPROVEMENT,
    EXTERNAL_AUDIT_STATUS_LABELS,
    format_display_date,
)
from moduly.externi_audity.sluzby.external_audit_reminder_read_service import (
    audit_type_label,
    external_audit_reminder_read_service,
)
from moduly.externi_audity.sluzby.external_audit_text import shorten_finding_title

logger = logging.getLogger(__name__)


def build_sort_key(
    due_date: date | None,
    *,
    item_type: str = "",
    title: str = "",
    source_id: int = 0,
    today: date | None = None,
    due_datetime: datetime | None = None,
) -> tuple:
    """Řazení: datum/čas vzestupně, potom typ, název, source_id."""
    if due_datetime is not None:
        dt_key = due_datetime
    elif due_date is None:
        dt_key = datetime.max
    else:
        dt_key = datetime.combine(due_date, time.min)

    return (
        dt_key,
        (item_type or "").casefold(),
        (title or "").casefold(),
        int(source_id),
    )


def _task_source_label(task, labels: dict[int, str] | None = None) -> str:
    if labels is not None and task.id is not None:
        label = (labels.get(int(task.id)) or "").strip()
    else:
        from core.shared.task_source_display import task_source_short_label

        label = (task_source_short_label(task) or "").strip()
    if not label or label == "—":
        return ""
    return label


def _from_tasks(_today: date) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    tasks = task_service.get_all_tasks()
    source_labels = task_source_short_labels(tasks)
    for task in tasks:
        if task.computed_status in (TASK_STATUS_CLOSED, TASK_STATUS_CANCELED):
            continue
        title = (task.title or "").strip() or f"Úkol #{task.id}"
        priority = task.priority or ""
        decisive = task_urgency_due_date(task)
        waiting_check = is_waiting_effectiveness_check(task)
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_TASK,
                source_type=ITEM_TYPE_TASK,
                source_id=task.id,
                title=title,
                date=decisive,
                subtitle=_task_source_label(task, source_labels),
                status=task.computed_status or "",
                priority=priority,
                open_metadata={"source_type": ITEM_TYPE_TASK, "source_id": task.id},
                sort_key=build_sort_key(
                    decisive,
                    item_type=ITEM_TYPE_TASK,
                    title=title,
                    source_id=task.id,
                ),
                type_label_override=TYPE_LABEL_TASK_CONTROL if waiting_check else None,
            )
        )
    return items


def planned_audit_display_name(audit) -> str:
    """Název plánu z provozu. Číslo spisu je jen náhrada, když provoz chybí."""
    place = (getattr(audit, "workplace_name", None) or "").strip()
    if place:
        return f"Audit {place}"
    number = (getattr(audit, "number", None) or "").strip()
    if not number:
        year = getattr(audit, "year", None) or date.today().year
        number = f"{int(audit.id)}/{int(year)}"
    return f"Audit č. {number}"


def _is_planned_audit_record(audit) -> bool:
    return (
        getattr(audit, "audit_date", None) is not None
        and getattr(audit, "started_at", None) is None
        and getattr(audit, "finished_at", None) is None
    )


def _attention_item_is_planned_audit(item: AttentionItem) -> bool:
    """Nezahájený plán auditu i prověrky. Do souhrnu Po termínu nepatří."""
    return bool((item.open_metadata or {}).get("planned"))


def planned_audit_attention_items() -> list[AttentionItem]:
    """Plánované audity přímo ze spisu. Bez úkolu, události i bez zápisu do databáze.

    Interní typ zůstává audit, aby stávající navigace otevřela spis.
    Viditelný typ je Plán. Příznak planned vynechá položku ze souhrnu Po termínu.
    """
    items: list[AttentionItem] = []
    for audit in audit_service.get_all():
        if not _is_planned_audit_record(audit):
            continue
        due = audit.audit_date
        title = planned_audit_display_name(audit)
        source_id = int(audit.id)
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_AUDIT,
                source_type=ITEM_TYPE_AUDIT,
                source_id=source_id,
                title=title,
                date=due,
                subtitle=SOURCE_LABEL_AUDIT,
                status=AUDIT_STATUS_PLANOVANO,
                priority="",
                open_metadata={
                    "source_type": ITEM_TYPE_AUDIT,
                    "source_id": source_id,
                    "planned": True,
                },
                sort_key=build_sort_key(
                    due,
                    item_type=ITEM_TYPE_AUDIT_PLAN,
                    title=title,
                    source_id=source_id,
                ),
                type_label_override=TYPE_LABEL_PLAN,
            )
        )
    return items


def planned_audit_reminder_items(*, today: date | None = None) -> list[AttentionItem]:
    """Prošlý nezahájený plán. Jen pro Připomínky, ne pro Nadcházející."""
    today = today or date.today()
    reminders: list[AttentionItem] = []
    for item in planned_audit_attention_items():
        due = item.due_date
        if due is None or due >= today:
            continue
        title = f"Nezahájený plánovaný audit – {item.title}"
        reminders.append(
            AttentionItem(
                item_type=ITEM_TYPE_AUDIT,
                source_type=ITEM_TYPE_AUDIT,
                source_id=item.source_id,
                title=title,
                date=due,
                subtitle=SOURCE_LABEL_AUDIT,
                status=item.status,
                priority="",
                open_metadata=dict(item.open_metadata or {}),
                sort_key=build_sort_key(
                    due,
                    item_type=ITEM_TYPE_AUDIT_PLAN,
                    title=title,
                    source_id=item.source_id,
                ),
            )
        )
    return reminders


def planned_inspection_display_name(inspection) -> str:
    """Název plánu z pracoviště. Číslo spisu je jen náhrada, když pracoviště chybí."""
    place = (getattr(inspection, "workplace_name", None) or "").strip()
    if place:
        return f"Prověrka {place}"
    number = (getattr(inspection, "number", None) or "").strip()
    if not number:
        year = getattr(inspection, "year", None) or date.today().year
        number = f"{int(inspection.id)}/{int(year)}"
    return f"Prověrka č. {number}"


def _is_planned_inspection_record(inspection) -> bool:
    return (
        getattr(inspection, "inspection_date", None) is not None
        and getattr(inspection, "started_at", None) is None
        and getattr(inspection, "finished_at", None) is None
    )


def planned_inspection_attention_items() -> list[AttentionItem]:
    """Plánované prověrky přímo ze spisu. Bez úkolu, události i bez zápisu do databáze.

    Interní typ zůstává inspection, aby stávající navigace otevřela spis.
    Viditelný typ je Plán. Příznak planned vynechá položku ze souhrnu Po termínu.
    """
    items: list[AttentionItem] = []
    for inspection in bozp_inspection_service.get_all():
        if not _is_planned_inspection_record(inspection):
            continue
        due = inspection.inspection_date
        title = planned_inspection_display_name(inspection)
        source_id = int(inspection.id)
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_INSPECTION,
                source_type=ITEM_TYPE_INSPECTION,
                source_id=source_id,
                title=title,
                date=due,
                subtitle=SOURCE_LABEL_INSPECTION,
                status=INSPECTION_STATUS_PLANOVANO,
                priority="",
                open_metadata={
                    "source_type": ITEM_TYPE_INSPECTION,
                    "source_id": source_id,
                    "planned": True,
                },
                sort_key=build_sort_key(
                    due,
                    item_type=ITEM_TYPE_INSPECTION_PLAN,
                    title=title,
                    source_id=source_id,
                ),
                type_label_override=TYPE_LABEL_PLAN,
            )
        )
    return items


def planned_inspection_reminder_items(*, today: date | None = None) -> list[AttentionItem]:
    """Prošlá nezahájená plánovaná prověrka. Jen pro Připomínky, ne pro Nadcházející."""
    today = today or date.today()
    reminders: list[AttentionItem] = []
    for item in planned_inspection_attention_items():
        due = item.due_date
        if due is None or due >= today:
            continue
        title = f"Nezahájená plánovaná prověrka – {item.title}"
        reminders.append(
            AttentionItem(
                item_type=ITEM_TYPE_INSPECTION,
                source_type=ITEM_TYPE_INSPECTION,
                source_id=item.source_id,
                title=title,
                date=due,
                subtitle=SOURCE_LABEL_INSPECTION,
                status=item.status,
                priority="",
                open_metadata=dict(item.open_metadata or {}),
                sort_key=build_sort_key(
                    due,
                    item_type=ITEM_TYPE_INSPECTION_PLAN,
                    title=title,
                    source_id=item.source_id,
                ),
            )
        )
    return reminders


def audit_title(audit) -> str:
    place = (audit.workplace_name or "").strip()
    if place:
        return f"Audit – {place}"
    number = (audit.number or "").strip()
    if number:
        return f"Audit – {number}"
    title = (audit.title or "").strip()
    if title:
        return f"Audit – {title}"
    return f"Audit #{audit.id}"


def _from_audits(_today: date) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    for audit in audit_service.get_all():
        if audit.started_at is None:
            continue
        if audit.finished_at is not None:
            continue
        due_date = audit.expected_end_date or audit.started_at
        title = audit_title(audit)
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_AUDIT,
                source_type=ITEM_TYPE_AUDIT,
                source_id=audit.id,
                title=title,
                date=due_date,
                subtitle=SOURCE_LABEL_AUDIT,
                status=audit.status or "",
                priority="",
                open_metadata={"source_type": ITEM_TYPE_AUDIT, "source_id": audit.id},
                sort_key=build_sort_key(
                    due_date,
                    item_type=ITEM_TYPE_AUDIT,
                    title=title,
                    source_id=audit.id,
                ),
            )
        )
    return items


def inspection_title(inspection) -> str:
    place = (inspection.workplace_name or "").strip()
    if place:
        return f"Prověrka BOZP – {place}"
    number = (inspection.number or "").strip()
    if number:
        return f"Prověrka BOZP – {number}"
    title = (inspection.title or "").strip()
    if title:
        return f"Prověrka BOZP – {title}"
    return f"Prověrka BOZP #{inspection.id}"


def _from_inspections(_today: date) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    for inspection in bozp_inspection_service.get_all():
        due_date = inspection.expected_end_date or inspection.started_at
        if due_date is None:
            continue
        if inspection.finished_at is not None:
            continue
        title = inspection_title(inspection)
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_INSPECTION,
                source_type=ITEM_TYPE_INSPECTION,
                source_id=inspection.id,
                title=title,
                date=due_date,
                subtitle=SOURCE_LABEL_INSPECTION,
                status=inspection.status or "",
                priority="",
                open_metadata={
                    "source_type": ITEM_TYPE_INSPECTION,
                    "source_id": inspection.id,
                },
                sort_key=build_sort_key(
                    due_date,
                    item_type=ITEM_TYPE_INSPECTION,
                    title=title,
                    source_id=inspection.id,
                ),
            )
        )
    return items


def _meeting_subtitle(meeting) -> str:
    return meeting_dashboard_source_label(meeting)


def _from_meetings(_today: date) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    for meeting in meeting_service.get_all():
        if (meeting.status or "") != STATUS_PLANNED:
            continue
        starts_at = meeting.starts_at
        if starts_at is None:
            continue
        title = (meeting.title or "").strip() or "Bez názvu"
        event_type = (getattr(meeting, "event_type", None) or "").strip()
        if event_type:
            title = f"{event_type} – {title}"
        ends_at = meeting.ends_at
        meeting_priority = (
            (getattr(meeting, "priority", None) or "").strip() or DEFAULT_MEETING_PRIORITY
        )
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_MEETING,
                source_type=ITEM_TYPE_MEETING,
                source_id=meeting.id,
                title=title,
                date=starts_at.date(),
                subtitle=_meeting_subtitle(meeting),
                status=meeting.status or "",
                priority=meeting_priority,
                event_at=starts_at,
                ends_at=ends_at,
                open_metadata={
                    "source_type": ITEM_TYPE_MEETING,
                    "source_id": meeting.id,
                },
                sort_key=build_sort_key(
                    starts_at.date(),
                    item_type=ITEM_TYPE_MEETING,
                    title=title,
                    source_id=meeting.id,
                    due_datetime=starts_at,
                ),
            )
        )
    return items


def _from_periodics(today: date) -> list[AttentionItem]:
    """Připomínky jednotlivých periodických činností se do Co hoří nepromítají.

    Nezpracovaný měsíc Ročního plánu jde samostatně přes _from_yearly_plan_month.
    """
    del today
    return []


def _from_periodic_horizon(today: date) -> list[AttentionItem]:
    """Automaticky vypočítané periodické termíny se do Nadcházejících nepromítají."""
    del today
    return []


def _unplanned_yearly_plan_count(year: int, month: int, today: date) -> int:
    rows = yearly_plan_service.list_month_rows(year, month, today=today)
    summary = yearly_plan_service.month_summary(rows, today=today)
    return int(summary.get("to_plan", 0))


def _from_yearly_plan_month(today: date) -> list[AttentionItem]:
    if not yearly_plan_service.should_show_month_planning_attention(today=today):
        return []
    year = today.year
    month = today.month
    remaining = _unplanned_yearly_plan_count(year, month, today)
    title = month_planning_attention_title(year, month, remaining)
    source_id = month_planning_source_id(year, month)
    due_date = first_working_day(year, month)
    return [
        AttentionItem(
            item_type=ITEM_TYPE_YEARLY_PLAN_MONTH,
            source_type=ITEM_TYPE_YEARLY_PLAN_MONTH,
            source_id=source_id,
            title=title,
            date=due_date,
            subtitle=SOURCE_LABEL_YEARLY_PLAN,
            status="",
            priority="",
            open_metadata={
                "source_type": ITEM_TYPE_YEARLY_PLAN_MONTH,
                "source_id": source_id,
                "year": year,
                "month": month,
            },
            sort_key=build_sort_key(
                due_date,
                item_type=ITEM_TYPE_YEARLY_PLAN_MONTH,
                title=title,
                source_id=source_id,
            ),
        )
    ]


def _ozo_contract_subtitle(contract, *, expired: bool) -> str:
    """Zdroj = Smlouvy OZO; číslo smlouvy a Po platnosti v subtitulku (sloupec Zdroj / Co hoří)."""
    number = (contract.contract_number or "").strip()
    base = (
        f"{SOURCE_LABEL_OZO_CONTRACT} · {number}"
        if number
        else SOURCE_LABEL_OZO_CONTRACT
    )
    if expired:
        return f"{status_label(STATUS_EXPIRED)} · {base}"
    return base


def _from_ozo_contracts(today: date) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    for contract in ozo_contract_service.get_all(active_only=True):
        if not is_ozo_contract_due_for_attention(
            active=bool(contract.active),
            indefinite=bool(contract.indefinite),
            valid_to=contract.valid_to,
            notify_before_value=int(contract.notify_before_value or 0),
            notify_before_unit=contract.notify_before_unit or "",
            terminated_on=contract.terminated_on,
            today=today,
        ):
            continue
        title = (contract.employer_name or "").strip() or f"Smlouva OZO #{contract.id}"
        due_date = contract.valid_to
        expired = bool(due_date is not None and today > due_date)
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_OZO_CONTRACT,
                source_type=ITEM_TYPE_OZO_CONTRACT,
                source_id=contract.id,
                title=title,
                date=due_date,
                subtitle=_ozo_contract_subtitle(contract, expired=expired),
                status=status_label(STATUS_EXPIRED) if expired else "",
                priority="",
                open_metadata={
                    "source_type": ITEM_TYPE_OZO_CONTRACT,
                    "source_id": contract.id,
                },
                sort_key=build_sort_key(
                    due_date,
                    item_type=ITEM_TYPE_OZO_CONTRACT,
                    title=title,
                    source_id=contract.id,
                ),
            )
        )
    return items


def _certificate_subtitle(source_label: str, number: str, *, expired: bool) -> str:
    number = (number or "").strip()
    base = f"{source_label} · {number}" if number else source_label
    if expired:
        return f"{status_label(STATUS_EXPIRED)} · {base}"
    return base


def _from_ozo_person_certificates(today: date) -> list[AttentionItem]:
    period = ozo_person_service.get_open_period()
    if period is None:
        return []
    if not is_certificate_due_for_attention(
        indefinite=False,
        certificate_valid_to=period.certificate_valid_to,
        notify_before_value=int(getattr(period, "notify_before_value", 0) or 0),
        notify_before_unit=getattr(period, "notify_before_unit", None) or UNIT_DAYS,
        today=today,
    ):
        return []
    due_date = period.certificate_valid_to
    expired = bool(due_date is not None and today > due_date)
    title = ozo_person_service.full_name(period) or "OZO v prevenci rizik"
    number = (period.certificate_number or "").strip()
    person = ozo_person_service.get()
    source_id = person.id if person is not None else period.id
    return [
        AttentionItem(
            item_type=ITEM_TYPE_OZO_PERSON_CERTIFICATE,
            source_type=ITEM_TYPE_OZO_PERSON_CERTIFICATE,
            source_id=source_id,
            title=title,
            date=due_date,
            subtitle=_certificate_subtitle(
                SOURCE_LABEL_OZO_PERSON, number, expired=expired
            ),
            status=status_label(STATUS_EXPIRED) if expired else "",
            priority="",
            open_metadata={
                "source_type": ITEM_TYPE_OZO_PERSON_CERTIFICATE,
                "source_id": source_id,
            },
            sort_key=build_sort_key(
                due_date,
                item_type=ITEM_TYPE_OZO_PERSON_CERTIFICATE,
                title=title,
                source_id=source_id,
            ),
        )
    ]


def _from_qualification_certificates(today: date) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    for certificate in qualification_certificate_service.get_all(active_only=True):
        period = qualification_certificate_service.get_open_period(certificate)
        if period is None:
            continue
        if not is_certificate_due_for_attention(
            indefinite=bool(period.indefinite),
            certificate_valid_to=period.certificate_valid_to,
            notify_before_value=int(period.notify_before_value or 0),
            notify_before_unit=period.notify_before_unit or UNIT_DAYS,
            today=today,
        ):
            continue
        due_date = period.certificate_valid_to
        expired = bool(due_date is not None and today > due_date)
        title = (certificate.name or "").strip() or f"Osvědčení #{certificate.id}"
        number = (period.certificate_number or "").strip()
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_QUALIFICATION_CERTIFICATE,
                source_type=ITEM_TYPE_QUALIFICATION_CERTIFICATE,
                source_id=certificate.id,
                title=title,
                date=due_date,
                subtitle=_certificate_subtitle(
                    SOURCE_LABEL_QUALIFICATION, number, expired=expired
                ),
                status=status_label(STATUS_EXPIRED) if expired else "",
                priority="",
                open_metadata={
                    "source_type": ITEM_TYPE_QUALIFICATION_CERTIFICATE,
                    "source_id": certificate.id,
                },
                sort_key=build_sort_key(
                    due_date,
                    item_type=ITEM_TYPE_QUALIFICATION_CERTIFICATE,
                    title=title,
                    source_id=certificate.id,
                ),
            )
        )
    return items


def _external_audit_status_label(audit) -> str:
    return EXTERNAL_AUDIT_STATUS_LABELS.get(
        str(audit.status), str(audit.status or "")
    )


def _external_finding_item_type(finding_type: str) -> str:
    if finding_type == EXTERNAL_AUDIT_FINDING_TYPE_IMPROVEMENT:
        return ITEM_TYPE_EXTERNAL_AUDIT_PKZ
    return ITEM_TYPE_EXTERNAL_AUDIT_NC


def _external_audit_day_tooltip(item) -> str:
    audit = item.audit
    workplaces = ", ".join(item.workplace_names) if item.workplace_names else "—"
    times = ", ".join(item.time_labels) if item.time_labels else "—"
    return "\n".join(
        [
            audit_type_label(audit),
            f"Organizace: {audit.organization_name or '—'}",
            f"IČ: {audit.organization_ico or '—'}",
            f"Provozy: {workplaces}",
            f"Čas: {times}",
            f"Stav: {_external_audit_status_label(audit)}",
        ]
    )


def _external_audit_reminder_tooltip(item) -> str:
    audit = item.audit
    workplaces = ", ".join(item.workplace_names) if item.workplace_names else "—"
    date_range = (
        f"{format_display_date(item.date_from)} – {format_display_date(item.date_to)}"
        if item.date_from is not None
        else "—"
    )
    return "\n".join(
        [
            audit_type_label(audit),
            f"Organizace: {audit.organization_name or '—'}",
            f"IČ: {audit.organization_ico or '—'}",
            f"Termín: {date_range}",
            f"Provozy: {workplaces}",
            f"Stav: {_external_audit_status_label(audit)}",
        ]
    )


def _external_finding_tooltip(finding, audit) -> str:
    resolution = str(getattr(finding, "resolution_text", None) or "").strip()
    lines = [
        str(finding.description or "").strip() or "—",
        "",
        f"Typ auditu: {audit_type_label(audit)}",
        f"Organizace: {audit.organization_name or '—'}",
        f"Stav zjištění: {EXTERNAL_AUDIT_FINDING_STATUS_LABELS.get(str(finding.status), finding.status)}",
        f"Termín: {format_display_date(finding.due_date)}",
    ]
    if resolution:
        lines.append(f"Způsob vypořádání: {resolution}")
    return "\n".join(lines)


def _from_external_audit_days(today: date) -> list[AttentionItem]:
    items: list[AttentionItem] = []
    for day in external_audit_reminder_read_service.list_upcoming(as_of=today):
        audit_id = int(day.audit.id)
        identity = f"external-audit:{audit_id}:{day.visit_date.isoformat()}"
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_EXTERNAL_AUDIT,
                source_type=ITEM_TYPE_EXTERNAL_AUDIT,
                source_id=audit_id,
                title="Externí audit",
                date=day.visit_date,
                subtitle=SOURCE_LABEL_EXTERNAL_AUDIT,
                status=_external_audit_status_label(day.audit),
                priority="",
                open_metadata={
                    "source_type": ITEM_TYPE_EXTERNAL_AUDIT,
                    "source_id": audit_id,
                    "visit_date": day.visit_date.isoformat(),
                    "focus_tab": "program",
                    "identity": identity,
                },
                sort_key=build_sort_key(
                    day.visit_date,
                    item_type=ITEM_TYPE_EXTERNAL_AUDIT,
                    title="Externí audit",
                    source_id=audit_id,
                ),
                detail_tooltip=_external_audit_day_tooltip(day),
                identity_key=identity,
            )
        )
    return items


def get_external_audit_reminder_items(
    *, today: date | None = None
) -> list[AttentionItem]:
    """Připomínky externích auditů — jeden řádek za audit."""
    today = today or date.today()
    items: list[AttentionItem] = []
    for row in external_audit_reminder_read_service.list_audit_reminders(as_of=today):
        audit_id = int(row.audit.id)
        identity = f"external-audit:{audit_id}"
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_EXTERNAL_AUDIT,
                source_type=ITEM_TYPE_EXTERNAL_AUDIT,
                source_id=audit_id,
                title="Externí audit",
                date=row.date_from,
                subtitle=SOURCE_LABEL_EXTERNAL_AUDIT,
                status=_external_audit_status_label(row.audit),
                priority="",
                open_metadata={
                    "source_type": ITEM_TYPE_EXTERNAL_AUDIT,
                    "source_id": audit_id,
                    "focus_tab": "spis",
                    "identity": identity,
                },
                sort_key=build_sort_key(
                    row.date_from,
                    item_type=ITEM_TYPE_EXTERNAL_AUDIT,
                    title="Externí audit",
                    source_id=audit_id,
                ),
                detail_tooltip=_external_audit_reminder_tooltip(row),
                identity_key=identity,
            )
        )
    return items


def get_external_finding_reminder_items(
    *, today: date | None = None
) -> list[AttentionItem]:
    """Připomínky Neshod/PKZ od termínu do Vypořádáno."""
    today = today or date.today()
    items: list[AttentionItem] = []
    for row in external_audit_reminder_read_service.list_finding_reminders(as_of=today):
        finding = row.finding
        audit = row.audit
        finding_id = int(finding.id)
        item_type = _external_finding_item_type(str(finding.finding_type))
        title = shorten_finding_title(finding.description) or "—"
        identity = f"external-audit-finding:{finding_id}"
        items.append(
            AttentionItem(
                item_type=item_type,
                source_type=item_type,
                source_id=finding_id,
                title=title,
                date=row.due_date,
                subtitle=SOURCE_LABEL_EXTERNAL_AUDIT,
                status=EXTERNAL_AUDIT_FINDING_STATUS_LABELS.get(
                    str(finding.status), str(finding.status or "")
                ),
                priority="",
                open_metadata={
                    "source_type": item_type,
                    "source_id": finding_id,
                    "audit_id": int(audit.id),
                    "finding_type": str(finding.finding_type),
                    "focus_tab": "findings",
                    "identity": identity,
                },
                sort_key=build_sort_key(
                    row.due_date,
                    item_type=item_type,
                    title=title,
                    source_id=finding_id,
                ),
                detail_tooltip=_external_finding_tooltip(finding, audit),
                identity_key=identity,
            )
        )
    return items


def get_periodic_reminder_items(*, today: date | None = None) -> list[AttentionItem]:
    """Jednotlivé periodické činnosti se do Připomínek už nepromítají."""
    today = today or date.today()
    return _from_periodics(today)


def get_yearly_plan_month_reminder_items(
    *,
    today: date | None = None,
) -> list[AttentionItem]:
    """Připomínka zpracování měsíce od prvního pracovního dne — pro Připomínky."""
    today = today or date.today()
    return _from_yearly_plan_month(today)


def _load_state_supervision_deadline_items(today: date) -> list[Any]:
    from moduly.statni_dozor.sluzby.state_supervision_deadline_projection import (
        list_state_supervision_deadline_items,
    )

    return list(list_state_supervision_deadline_items(today=today))


def _accident_dpn_record_update_title(accident) -> str:
    number = (getattr(accident, "number", None) or "").strip() or str(accident.id)
    return f"Aktualizace záznamu o pracovním úrazu č. {number}"


def _load_accident_investigation_saved_data(accident_id: int) -> dict[str, Any]:
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service

    investigation = investigation_service.repository.get_by_accident_id(accident_id)
    if investigation is None:
        return {}
    raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
    if not str(raw).strip():
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


# Krátké názvy povinností aktualizace se stanovenou lhůtou.
# Doplnění zákonné pojišťovně lhůtu nemá, proto z tohoto zdroje nevzniká.
_KRATKE_NAZVY_POVINNOSTI_AKTUALIZACE = {
    "aktualizace_oip_obu_portal": "Zaslat aktualizaci záznamu přes Portál SÚIP",
    "podepsany_aktualizovany_zaznam": "Zajistit podpisy aktualizovaného záznamu",
    "aktualizace_zp": "Zaslat záznam zdravotní pojišťovně",
    "aktualizace_zamestnanec": "Předat záznam postiženému zaměstnanci",
    "aktualizace_rodina": "Předat záznam rodině",
    "aktualizace_policie": "Zaslat záznam Policii ČR",
}
_STAVY_AKTIVNI_AKTUALIZACE = frozenset({"neodeslana", "odeslana"})


def _urazy_s_evidenci_aktualizace() -> set[int]:
    """Úrazy, jejichž aktualizaci už převzala nová evidence.

    Stačí řádek aktualizace. Zrušení, splnění ani přesun převzetí neruší,
    takže stará upozornění po DPN se nevracejí.
    """
    from sqlalchemy import select

    from core.database.session import get_session
    from moduly.kniha_urazu.modely.accident_record_version import (
        DRUH_AKTUALIZACE,
        AccidentRecordVersion,
    )

    with get_session() as session:
        ids = session.scalars(
            select(AccidentRecordVersion.accident_id)
            .where(AccidentRecordVersion.druh == DRUH_AKTUALIZACE)
            .distinct()
        ).all()
    return {int(value) for value in ids}


def _nazev_spolecneho_predani(povinnost) -> str:
    from moduly.kniha_urazu.modely.accident_record_version import (
        PRIJEMCE_ODBOROVA_ORGANIZACE,
        PRIJEMCE_ZASTUPCE_BOZP,
    )

    kody = {
        prijemce.prijemce
        for prijemce in povinnost.prijemci
        if prijemce.ovlivnuje_splneni
    }
    odbory = PRIJEMCE_ODBOROVA_ORGANIZACE in kody
    zastupce = PRIJEMCE_ZASTUPCE_BOZP in kody
    if odbory and zastupce:
        return "Předat záznam odborové organizaci a zástupci zaměstnanců pro BOZP"
    if zastupce:
        return "Předat záznam zástupci zaměstnanců pro BOZP"
    return "Předat záznam odborové organizaci"


def _nazev_povinnosti_aktualizace(povinnost) -> str:
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_AKTUALIZACE_OO,
    )

    if povinnost.klic == OBLIGATION_AKTUALIZACE_OO:
        return _nazev_spolecneho_predani(povinnost)
    return _KRATKE_NAZVY_POVINNOSTI_AKTUALIZACE.get(povinnost.klic, povinnost.nazev)


def accident_record_obligation_attention_items() -> list[AttentionItem]:
    """Upozornění na nesplněné povinnosti aktualizací se stanovenou lhůtou.

    Čte uloženou evidenci a nezakládá úkoly. ``get_attention_items`` ho zařadí
    až po úspěšné migraci. Povinnost bez uložené lhůty, včetně doplnění zákonné
    pojišťovně, se přeskakuje.
    """
    from moduly.kniha_urazu.modely.accident_record_version import DRUH_AKTUALIZACE
    from moduly.kniha_urazu.sluzby.accident_record_version_service import (
        accident_record_version_service,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import parse_saved_date
    from moduly.kniha_urazu.sluzby.accident_service import accident_service

    items: list[AttentionItem] = []
    for accident in accident_service.get_all():
        number = (getattr(accident, "number", None) or "").strip() or str(accident.id)
        for verze in accident_record_version_service.nacti_verze(int(accident.id)):
            if verze.druh != DRUH_AKTUALIZACE or verze.stav not in _STAVY_AKTIVNI_AKTUALIZACE:
                continue
            for povinnost in accident_record_version_service.nacti_povinnosti(int(verze.id)):
                if not povinnost.ovlivnuje_splneni or povinnost.splneno:
                    continue
                due = parse_saved_date(povinnost.lhuta)
                if due is None:
                    continue
                akce = _nazev_povinnosti_aktualizace(povinnost)
                title = f"PÚ {number} – Aktualizace č. {verze.poradi} – {akce}"
                identity = (
                    f"accident-record-obligation:{int(accident.id)}:"
                    f"{int(verze.poradi)}:{povinnost.klic}"
                )
                items.append(
                    AttentionItem(
                        item_type=ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION,
                        source_type=ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION,
                        source_id=int(accident.id),
                        title=title,
                        date=due,
                        subtitle=SOURCE_LABEL_KNIHA_URAZU,
                        status="",
                        priority=PRIORITY_CRITICAL,
                        open_metadata={
                            "source_type": ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION,
                            "source_id": int(accident.id),
                            "obligation_key": povinnost.klic,
                            "poradi": int(verze.poradi),
                            "identity": identity,
                        },
                        sort_key=build_sort_key(
                            due,
                            item_type=ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION,
                            title=title,
                            source_id=int(accident.id),
                        ),
                        identity_key=identity,
                    )
                )
    return items


def _from_accident_dpn_record_updates(_today: date) -> list[AttentionItem]:
    """Aktualizace záznamu po DPN – čte existující data Knihy úrazů, bez nové evidence."""
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        dpn_record_update_belongs_in_upcoming,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service

    prevzate = _urazy_s_evidenci_aktualizace()
    items: list[AttentionItem] = []
    for accident in accident_service.get_all():
        if int(accident.id) in prevzate:
            continue
        saved = _load_accident_investigation_saved_data(accident.id)
        if not dpn_record_update_belongs_in_upcoming(accident, saved):
            continue
        due_date = accident.dpn_do
        title = _accident_dpn_record_update_title(accident)
        identity = f"accident-dpn-record-update:{int(accident.id)}"
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
                source_type=ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
                source_id=accident.id,
                title=title,
                date=due_date,
                subtitle=SOURCE_LABEL_KNIHA_URAZU,
                status="",
                priority=PRIORITY_CRITICAL,
                open_metadata={
                    "source_type": ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
                    "source_id": accident.id,
                    "obligation_key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                    "open_reporting": True,
                    "identity": identity,
                },
                sort_key=build_sort_key(
                    due_date,
                    item_type=ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
                    title=title,
                    source_id=accident.id,
                ),
                identity_key=identity,
            )
        )
    return items


def _accident_extraordinary_exam_title(accident) -> str:
    number = (getattr(accident, "number", None) or "").strip() or str(accident.id)
    return f"Mimořádná pracovnělékařská prohlídka – pracovní úraz č. {number}"


def _accident_extraordinary_exam_period_title(accident, povinnost) -> str:
    zacatek = povinnost.zahajeni.strftime("%d.%m.%Y")
    konec = povinnost.ukonceni.strftime("%d.%m.%Y")
    return (
        f"{_accident_extraordinary_exam_title(accident)}, "
        f"DPN {zacatek}–{konec}"
    )


def _identita_prohlidky_obdobi(accident_id: int, period_id: int | None) -> str:
    obdobi = "prvotni" if period_id is None else f"obdobi:{int(period_id)}"
    return f"accident-extraordinary-exam:{int(accident_id)}:{obdobi}"


def _exam_item_z_povinnosti(accident, povinnost) -> AttentionItem:
    title = _accident_extraordinary_exam_period_title(accident, povinnost)
    identity = _identita_prohlidky_obdobi(accident.id, povinnost.period_id)
    return AttentionItem(
        item_type=ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
        source_type=ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
        source_id=accident.id,
        title=title,
        date=povinnost.lhuta,
        subtitle=SOURCE_LABEL_KNIHA_URAZU,
        status="",
        priority=PRIORITY_CRITICAL,
        open_metadata={
            "source_type": ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
            "source_id": accident.id,
            "focus_tab": "Po ukončení DPN",
            "focus_period_id": povinnost.period_id,
            "identity": identity,
        },
        sort_key=build_sort_key(
            povinnost.lhuta,
            item_type=ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
            title=title,
            source_id=accident.id,
        ),
        identity_key=identity,
    )


def _from_accident_extraordinary_exams(today: date) -> list[AttentionItem]:
    """Mimořádná prohlídka po úrazu.

    Úraz s uloženou evidencí po obdobích čte jen servisní výpočet.
    JSON zůstává zdrojem jen tam, kde nová evidence není.
    """
    from moduly.kniha_urazu.sluzby.accident_dpn_care import (
        extraordinary_exam_upcoming_deadline,
    )
    from moduly.kniha_urazu.sluzby.accident_dpn_care_periods import (
        ma_ulozenou_evidenci_pece,
        vypocitat_povinnosti_prohlidek,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service

    items: list[AttentionItem] = []
    for accident in accident_service.get_all():
        if ma_ulozenou_evidenci_pece(int(accident.id)):
            vysledek = vypocitat_povinnosti_prohlidek(
                int(accident.id),
                rozhodny_den=today,
            )
            if not vysledek.lze_vypocitat:
                continue
            for povinnost in vysledek.povinnosti:
                if (
                    povinnost.vyzadovana
                    and povinnost.lhuta is not None
                    and not povinnost.splnena
                ):
                    items.append(_exam_item_z_povinnosti(accident, povinnost))
            continue
        saved = _load_accident_investigation_saved_data(accident.id)
        due_date = extraordinary_exam_upcoming_deadline(accident, saved)
        if due_date is None:
            continue
        title = _accident_extraordinary_exam_title(accident)
        identity = f"accident-extraordinary-exam:{int(accident.id)}"
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
                source_type=ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
                source_id=accident.id,
                title=title,
                date=due_date,
                subtitle=SOURCE_LABEL_KNIHA_URAZU,
                status="",
                priority=PRIORITY_CRITICAL,
                open_metadata={
                    "source_type": ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
                    "source_id": accident.id,
                    "focus_tab": "Po ukončení DPN",
                    "identity": identity,
                },
                sort_key=build_sort_key(
                    due_date,
                    item_type=ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
                    title=title,
                    source_id=accident.id,
                ),
                identity_key=identity,
            )
        )
    return items


def _accident_signed_record_title(accident) -> str:
    number = (getattr(accident, "number", None) or "").strip() or str(accident.id)
    return (
        "Zajistit podpisy aktualizovaného záznamu o pracovním úrazu č. "
        f"{number}"
    )


def _from_accident_signed_records(_today: date) -> list[AttentionItem]:
    """Interní připomínka podpisů po provedení Aktualizace záznamu."""
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        dpn_signed_record_reminder_due,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service

    prevzate = _urazy_s_evidenci_aktualizace()
    items: list[AttentionItem] = []
    for accident in accident_service.get_all():
        if int(accident.id) in prevzate:
            continue
        saved = _load_accident_investigation_saved_data(accident.id)
        due_date = dpn_signed_record_reminder_due(accident, saved)
        if due_date is None:
            continue
        title = _accident_signed_record_title(accident)
        identity = f"accident-signed-record:{int(accident.id)}"
        items.append(
            AttentionItem(
                item_type=ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
                source_type=ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
                source_id=accident.id,
                title=title,
                date=due_date,
                subtitle=SOURCE_LABEL_KNIHA_URAZU,
                status="",
                priority=PRIORITY_CRITICAL,
                open_metadata={
                    "source_type": ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
                    "source_id": accident.id,
                    "focus_tab": "Po ukončení DPN",
                    "identity": identity,
                },
                sort_key=build_sort_key(
                    due_date,
                    item_type=ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
                    title=title,
                    source_id=accident.id,
                ),
                identity_key=identity,
            )
        )
    return items


def _accident_distribution_title(obligation_key: str) -> str:
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        DPN_DISTRIBUTION_TITLES,
    )

    return DPN_DISTRIBUTION_TITLES.get(obligation_key, obligation_key)


def _from_accident_updated_record_distribution(_today: date) -> list[AttentionItem]:
    """Interní připomínky odeslání/předání aktualizovaného záznamu adresátům."""
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        dpn_distribution_pending_keys,
        dpn_distribution_reminder_due,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service

    prevzate = _urazy_s_evidenci_aktualizace()
    items: list[AttentionItem] = []
    for accident in accident_service.get_all():
        if int(accident.id) in prevzate:
            continue
        saved = _load_accident_investigation_saved_data(accident.id)
        due_date = dpn_distribution_reminder_due(accident, saved)
        if due_date is None:
            continue
        for obligation_key in dpn_distribution_pending_keys(accident, saved):
            title = _accident_distribution_title(obligation_key)
            identity = (
                f"accident-updated-record-distribution:{obligation_key}:"
                f"{int(accident.id)}"
            )
            items.append(
                AttentionItem(
                    item_type=ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
                    source_type=ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
                    source_id=accident.id,
                    title=title,
                    date=due_date,
                    subtitle=SOURCE_LABEL_KNIHA_URAZU,
                    status="",
                    priority=PRIORITY_CRITICAL,
                    open_metadata={
                        "source_type": ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
                        "source_id": accident.id,
                        "obligation_key": obligation_key,
                        "open_reporting": True,
                        "identity": identity,
                    },
                    sort_key=build_sort_key(
                        due_date,
                        item_type=ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
                        title=title,
                        source_id=accident.id,
                    ),
                    identity_key=identity,
                )
            )
    return items


def _from_state_supervision_upcoming(today: date) -> list[AttentionItem]:
    """Upcoming položky plus prošlé doklady/Findings pro kartu Po termínu."""
    try:
        items: list[AttentionItem] = []
        for projected in _load_state_supervision_deadline_items(today):
            if not deadline_item_belongs_in_attention(projected, today):
                continue
            items.append(attention_item_from_state_supervision_deadline(projected))
        return items
    except Exception:
        logger.exception(
            "Selhalo načtení termínů Státního dozoru pro Nadcházející."
        )
        return []


def get_state_supervision_reminder_items(
    *, today: date | None = None
) -> list[AttentionItem]:
    """Připomínky Státního dozoru od due_date včetně dneška. Deduplikace identity_key."""
    today = today or date.today()
    try:
        items: list[AttentionItem] = []
        seen: set[str] = set()
        for projected in _load_state_supervision_deadline_items(today):
            if not deadline_item_belongs_in_reminders(projected, today):
                continue
            item = attention_item_from_state_supervision_deadline(projected)
            key = (item.identity_key or "").strip()
            if key:
                if key in seen:
                    continue
                seen.add(key)
            items.append(item)
        return items
    except Exception:
        logger.exception("Selhalo načtení připomínek Státního dozoru.")
        return []


def _rozsah_useku_nemocenskeho(zahajeni: date, ukonceni: date | None) -> str:
    zacatek = zahajeni.strftime("%d.%m.%Y")
    konec = "dosud" if ukonceni is None else ukonceni.strftime("%d.%m.%Y")
    return f"{zacatek}–{konec}"


def _identita_upozorneni_nemocenskeho(accident_id: int, period_id: int | None) -> str:
    obdobi = "prvotni" if period_id is None else f"opakovane:{int(period_id)}"
    return f"accident-sickness-documents:{int(accident_id)}:{obdobi}"


def _from_accident_sickness_documents(today: date) -> list[AttentionItem]:
    """Jedno upozornění na každý povinný neodeslaný úsek. Bez lhůty a bez úkolu.

    Vzniká výpočtem k rozhodnému dni, takže 15. den DPN ho vytvoří i bez úpravy
    úrazu. Historická evidence úsek nesplňuje. Bez migrace se nic nepřidává.
    """
    from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
        evidence_nemocenskeho_je_aktivni,
        stav_odeslani_useku,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service

    if not evidence_nemocenskeho_je_aktivni():
        return []
    items: list[AttentionItem] = []
    for accident in accident_service.get_all():
        vysledek = stav_odeslani_useku(int(accident.id), rozhodny_den=today)
        if not vysledek.lze_vypocitat:
            continue
        number = (getattr(accident, "number", None) or "").strip() or str(accident.id)
        for usek in vysledek.useky:
            if not usek.vyzadovana or usek.splneno:
                continue
            rozsah = _rozsah_useku_nemocenskeho(usek.zahajeni, usek.ukonceni)
            title = (
                f"{NAZEV_NEMOCENSKEHO_POJISTENI} – pracovní úraz č. {number}, "
                f"DPN {rozsah}"
            )
            identity = _identita_upozorneni_nemocenskeho(
                int(accident.id),
                usek.identita_obdobi,
            )
            items.append(
                AttentionItem(
                    item_type=ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
                    source_type=ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
                    source_id=int(accident.id),
                    title=title,
                    date=None,
                    subtitle=SOURCE_LABEL_KNIHA_URAZU,
                    status="",
                    priority="",
                    open_metadata={
                        "source_type": ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
                        "source_id": int(accident.id),
                        "obligation_key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
                        "open_reporting": True,
                        "identity": identity,
                    },
                    sort_key=build_sort_key(
                        None,
                        item_type=ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
                        title=title,
                        source_id=int(accident.id),
                    ),
                    identity_key=identity,
                )
            )
    return items


def get_attention_items(*, today: date | None = None) -> list[AttentionItem]:
    """Vrátí položky pro Nadcházející včetně upozornění na měsíc Ročního plánu.

    Automaticky vypočítané periodické termíny sem nepatří. Skutečné úkoly
    a události ano. Plánovaný audit a plánovaná prověrka sem patří,
    jejich prošlá připomínka ne.
    Externí Neshody/PKZ sem nepatří — jen dny programu auditu
    a úkoly Agendy. Připomínky findings berou get_external_finding_reminder_items.
    """
    today = today or date.today()
    from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
        evidence_aktualizaci_je_aktivni,
    )

    povinnosti_aktualizaci = (
        accident_record_obligation_attention_items()
        if evidence_aktualizaci_je_aktivni()
        else []
    )
    items = (
        _from_tasks(today)
        + _from_audits(today)
        + _from_external_audit_days(today)
        + _from_inspections(today)
        + _from_meetings(today)
        + _from_periodic_horizon(today)
        + _from_yearly_plan_month(today)
        + _from_ozo_contracts(today)
        + _from_ozo_person_certificates(today)
        + _from_qualification_certificates(today)
        + _from_state_supervision_upcoming(today)
        + _from_accident_dpn_record_updates(today)
        + _from_accident_extraordinary_exams(today)
        + _from_accident_sickness_documents(today)
        + povinnosti_aktualizaci
        + _from_accident_signed_records(today)
        + _from_accident_updated_record_distribution(today)
        + planned_audit_attention_items()
        + planned_inspection_attention_items()
    )
    items.sort(key=default_attention_sort_key)
    return items


def kniha_urazu_reminder_items(
    items: list[AttentionItem] | None = None,
    *,
    today: date | None = None,
) -> list[AttentionItem]:
    """Položky Knihy úrazů pro Připomínky.

    Nadcházející berou celou kolekci bez časového okna. Připomínky:
    - Aktualizace / mimořádná prohlídka od termínu včetně dneška;
    - podpisy a distribuce od data vzniku interního termínu
      (termín minus 2 kalendářní dny).
    """
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        DPN_DISTRIBUTION_REMINDER_CALENDAR_DAYS,
        DPN_SIGNED_RECORD_REMINDER_CALENDAR_DAYS,
    )

    today = today or date.today()
    if items is None:
        items = get_attention_items(today=today)
    result: list[AttentionItem] = []
    for item in items:
        if item.item_type not in ACCIDENT_ATTENTION_ITEM_TYPES:
            continue
        due = item.due_date
        if due is None:
            continue
        if item.item_type == ITEM_TYPE_ACCIDENT_SIGNED_RECORD:
            remind_from = due - timedelta(days=DPN_SIGNED_RECORD_REMINDER_CALENDAR_DAYS)
            if today >= remind_from:
                result.append(item)
            continue
        if item.item_type == ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION:
            remind_from = due - timedelta(
                days=DPN_DISTRIBUTION_REMINDER_CALENDAR_DAYS
            )
            if today >= remind_from:
                result.append(item)
            continue
        if due <= today:
            result.append(item)
    return result


def overdue_attention_items(
    items: list[AttentionItem] | None = None,
    *,
    today: date | None = None,
) -> list[AttentionItem]:
    """Neukončené termínové položky, které Nadcházející označují „Po termínu“.

    Plánovaný audit v Nadcházejících zůstává, do tohoto souhrnu se nepočítá.
    """
    today = today or date.today()
    if items is None:
        items = get_attention_items(today=today)
    seen: set[tuple] = set()
    overdue: list[AttentionItem] = []
    for item in items:
        if _attention_item_is_planned_audit(item):
            continue
        if not attention_item_is_overdue(item, today=today):
            continue
        key = attention_item_identity(item)
        if key in seen:
            continue
        seen.add(key)
        overdue.append(item)
    return overdue


def count_overdue_attention_items(
    items: list[AttentionItem] | None = None,
    *,
    today: date | None = None,
) -> int:
    """Počet unikátních řádků „Po termínu“ ze stejné kolekce jako Nadcházející."""
    return len(overdue_attention_items(items, today=today))
