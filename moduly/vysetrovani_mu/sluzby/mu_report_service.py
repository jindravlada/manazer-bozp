"""Sestavení zprávy z uloženého spisu vyšetřování mimořádné události.

Zpráva je souhrn pro vedení, ne kopie spisu. Prázdné oddíly se vynechají.
Texty se nepřepisují, chybějící závěry se nedoplňují a ze spisu se nic
neukládá zpět.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from core.export import OdtExportEngine, OdtParagraph, OdtRichContent, open_export_file
from core.services.attachment_service import attachment_service
from core.services.storage_service import storage_service
from core.shared.constants import ENTITY_MU_INVESTIGATION
from core.shared.sluzby.finding_service import finding_service
from moduly.ukoly.constants import TASK_TYPE_INVESTIGATION_ACTION
from moduly.ukoly.sluzby.task_service import task_service
from moduly.vysetrovani_mu.constants import (
    MU_STATUS_DOKONCENO,
    SOURCE_TYPE_ACCIDENT,
    SOURCE_TYPE_AUDIT,
    SOURCE_TYPE_CONTROL,
    SOURCE_TYPE_LABELS,
)
from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation
from moduly.vysetrovani_mu.sluzby.mu_investigation_service import mu_investigation_service
from moduly.vysetrovani_mu.sluzby.mu_oznameni_opatreni import format_checked_okamzita_opatreni
from moduly.vysetrovani_mu.sluzby.mu_source_context import resolve_mu_event_origin

TITLE_IN_PROGRESS = "Zpráva o průběhu vyšetřování mimořádné události"
TITLE_CLOSED = "Závěrečná zpráva z vyšetřování mimořádné události"
_BODY_STYLE = "MUText"

_OMIT_WHEN_EMPTY = (
    "nazev",
    "charakter",
    "stav",
    "zdroj",
    "vedouci",
    "datum_zahajeni",
    "datum_vzniku",
    "datum_uzavreni",
    "strucny_popis",
    "dotcena_osoba",
    "pracoviste",
    "misto",
)


BUTTON_REPORT_IN_PROGRESS = "Zpráva o průběhu"
BUTTON_REPORT_CLOSED = "Závěrečná zpráva"


def document_title(status: str) -> str:
    if (status or "").strip() == MU_STATUS_DOKONCENO:
        return TITLE_CLOSED
    return TITLE_IN_PROGRESS


def report_action_label(status: str) -> str:
    if (status or "").strip() == MU_STATUS_DOKONCENO:
        return BUTTON_REPORT_CLOSED
    return BUTTON_REPORT_IN_PROGRESS


class MuReportService:
    """Nová ODT zpráva jako další příloha spisu. Starší soubor se nepřepisuje."""

    TEMPLATE_NAME = "ZpravaVysetrovaniMu.odt"
    TEMPLATE_SUBDIR = "exporty"
    EXPORT_SUBDIR = "zpravy_vysetrovani_mu"

    def __init__(self) -> None:
        self.engine = OdtExportEngine()

    def template_path(self) -> Path:
        return storage_service.resolve_editable_template(
            self.TEMPLATE_SUBDIR,
            self.TEMPLATE_NAME,
        )

    def generate_for_investigation(self, investigation_id: int) -> Path:
        investigation = mu_investigation_service.get_by_id(investigation_id)
        if investigation is None:
            raise ValueError("Vyšetřování nebylo nalezeno.")

        template = self.template_path()
        if not template.is_file():
            raise FileNotFoundError(f"Šablona zprávy nebyla nalezena: {template}")

        values = build_report_values(investigation)
        output = storage_service.export_file(
            self.EXPORT_SUBDIR,
            self._output_filename(investigation),
        )
        rendered = self.engine.render(
            template,
            output,
            values,
            omit_empty_placeholder_rows=_OMIT_WHEN_EMPTY,
        )
        attachment = attachment_service.add_file_as(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            str(rendered),
            rendered.name,
        )
        if attachment is None:
            raise ValueError("Zprávu se nepodařilo uložit k spisu.")
        return attachment_service.resolve_path(attachment).resolve()

    def open_for_investigation(self, investigation_id: int) -> Path:
        investigation = mu_investigation_service.get_by_id(investigation_id)
        path = self.generate_for_investigation(investigation_id)
        status = investigation.status if investigation is not None else ""
        open_export_file(path, title=report_action_label(status))
        return path

    @staticmethod
    def _output_filename(investigation: MuInvestigation) -> str:
        number = str(investigation.number or "bez-cisla")
        safe = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in number)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        return f"ZpravaVysetrovaniMu-{safe}_{stamp}.odt"


def build_report_values(investigation: MuInvestigation) -> dict:
    """Placeholdery šablony. Prázdný oddíl v těle zprávy vůbec nevznikne."""
    zaver = _load_json(investigation.zaver_json)
    paragraphs = _body_paragraphs(investigation, zaver)
    return {
        "nazev_dokumentu": document_title(investigation.status),
        "cislo_spisu": (investigation.number or "").strip(),
        "nazev": (investigation.title or "").strip(),
        "charakter": (investigation.event_character or "").strip(),
        "stav": (investigation.status or "").strip(),
        "zdroj": _source_label(investigation),
        "vedouci": (investigation.lead_thp_worker_name or "").strip(),
        "datum_vzniku": _event_when(investigation),
        "strucny_popis": (investigation.short_description or "").strip(),
        **_source_identity(investigation),
        "obsah": OdtRichContent(paragraphs=paragraphs, omit_when_empty=True),
        "datum_sestaveni": datetime.now().strftime("%d.%m.%Y"),
    }


def _body_paragraphs(investigation: MuInvestigation, zaver: dict) -> list[OdtParagraph]:
    paragraphs: list[OdtParagraph] = []
    paragraphs.extend(_section("Oznámení události", _notice_lines(investigation)))
    paragraphs.extend(_section("Přijatá okamžitá opatření", _measure_lines(investigation)))
    # Záložka Závěr, pole „Průběh události“ (vysledek_prubeh).
    paragraphs.extend(_narrative_section(
        "Podrobný popis události",
        zaver.get("vysledek_prubeh"),
    ))
    paragraphs.extend(_section("Přehled vyslechnutých osob", _witness_lines(investigation)))
    paragraphs.extend(_narrative_section(
        "Hlavní zjištění",
        zaver.get("vysledek_hlavni_zjisteni"),
    ))
    paragraphs.extend(_section("Navržená opatření a navazující úkoly", _task_lines(investigation)))
    paragraphs.extend(_narrative_section(
        "Hlavní příčiny",
        zaver.get("vysledek_hlavni_priciny"),
    ))
    paragraphs.extend(_narrative_section(
        "Závěr vyšetřování",
        investigation.conclusion,
    ))
    return paragraphs


def _section(title: str, lines: list[str]) -> list[OdtParagraph]:
    body = [line.strip() for line in lines if str(line or "").strip()]
    if not body:
        return []
    return [
        OdtParagraph.text(title, style="H"),
        *(OdtParagraph.text(line, style=_BODY_STYLE) for line in body),
    ]


def _notice_lines(investigation: MuInvestigation) -> list[str]:
    lines: list[str] = []
    _add(lines, "Oznámil", investigation.oznameni_kdo)
    _add(lines, "Komu", investigation.oznameni_komu)
    when = _join_when(_fmt_date(investigation.oznameni_datum), investigation.oznameni_cas)
    _add(lines, "Kdy", when)
    _add(lines, "Bezodkladně", investigation.oznameni_bezodkladne)
    _add(lines, "Důvod pozdního oznámení", investigation.oznameni_duvod_pozde)
    return lines


def _measure_lines(investigation: MuInvestigation) -> list[str]:
    data = {
        "opatreni_prvni_pomoc": investigation.opatreni_prvni_pomoc,
        "opatreni_zzs": investigation.opatreni_zzs,
        "opatreni_policie": investigation.opatreni_policie,
        "opatreni_hzs": investigation.opatreni_hzs,
        "opatreni_zastavena_cinnost": investigation.opatreni_zastavena_cinnost,
        "opatreni_zajisteno_misto": investigation.opatreni_zajisteno_misto,
        "opatreni_zabraneno_manipulaci": investigation.opatreni_zabraneno_manipulaci,
        "opatreni_informovan_nadrizeny": investigation.opatreni_informovan_nadrizeny,
        "opatreni_informovan_bozp": investigation.opatreni_informovan_bozp,
        "opatreni_informovany_dalsi": investigation.opatreni_informovany_dalsi,
    }
    lines = [line for line in format_checked_okamzita_opatreni(data).splitlines() if line.strip()]
    _add(lines, "Další postup", investigation.dalsi_postup)
    _add_text(lines, investigation.dalsi_postup_jiny)
    return lines


def _witness_lines(investigation: MuInvestigation) -> list[str]:
    data = _load_json(investigation.svedci_json)
    names = []
    for name in data.get("svedci") or []:
        text = str(name or "").strip()
        if text and text not in names:
            names.append(text)
    if not names:
        return []
    lines = [f"Vyslechnuté osoby: {', '.join(names)}"]
    for key, label in (
        ("svedci_oddeleni", "Oddělit svědky a předat formulář k písemnému vyjádření"),
        ("vyjadreni_obsahuje_udaje", "Vyjádření obsahují datum, čas, jméno a podpis"),
        (
            "vyjadreni_vracena",
            "Vráceny formuláře s vyjádřením od všech svědků (včetně dotčené osoby)",
        ),
        (
            "rozhovor_po_vyjadreni",
            "Doplňující rozhovor byl veden až po prvotním písemném vyjádření",
        ),
    ):
        if data.get(key) is True:
            lines.append(label)
    return lines


def _narrative_section(title: str, value) -> list[OdtParagraph]:
    """Text pole ze záložky Závěr. Prázdné pole kapitolu vůbec nevytvoří."""
    blocks = _narrative_blocks(value)
    if not blocks:
        return []
    return [
        OdtParagraph.text(title, style="H"),
        *(OdtParagraph.text(block, style=_BODY_STYLE) for block in blocks),
    ]


def _narrative_blocks(value) -> list[str]:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    blocks: list[str] = []
    current: list[str] = []
    for line in text.split("\n"):
        if line.strip():
            current.append(line)
            continue
        if current:
            blocks.append("\n".join(current))
            current = []
    if current:
        blocks.append("\n".join(current))
    return blocks


def _is_method_recommendation(task) -> bool:
    """Úkon založený z metodického doporučení kontroly spisu není opatření uživatele."""
    if (getattr(task, "task_type", "") or "") == TASK_TYPE_INVESTIGATION_ACTION:
        return True
    return bool((getattr(task, "source_check_code", "") or "").strip())


def _is_canceled(task) -> bool:
    if bool(getattr(task, "canceled", False)):
        return True
    return str(getattr(task, "status", "") or "").strip() == "Zrušeno"


def _task_lines(investigation: MuInvestigation) -> list[str]:
    tasks = []
    seen: set[int] = set()

    def add(task) -> None:
        if task is None or _is_method_recommendation(task) or _is_canceled(task):
            return
        if getattr(task, "id", None) in seen:
            return
        seen.add(int(task.id))
        tasks.append(task)

    findings = finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id)
    for finding in findings:
        task_id = getattr(finding, "task_id", None)
        if task_id:
            add(task_service.get_task_by_id(int(task_id)))

    for task in task_service.get_all_tasks():
        if (getattr(task, "source_module", "") or "") != ENTITY_MU_INVESTIGATION:
            continue
        if getattr(task, "source_record_id", None) == investigation.id:
            add(task)

    lines = []
    for task in tasks:
        parts = [str(getattr(task, "title", "") or "").strip() or "Opatření"]
        responsible = str(getattr(task, "responsible_person", "") or "").strip()
        if responsible:
            parts.append(f"odpovídá: {responsible}")
        due = _fmt_date(getattr(task, "due_date", None))
        if due:
            parts.append(f"termín: {due}")
        status = str(getattr(task, "status", "") or "").strip()
        if status:
            parts.append(f"stav: {status}")
        completed = _fmt_date(getattr(task, "completed_date", None))
        if completed:
            parts.append(f"splněno: {completed}")
        note = str(getattr(task, "note", "") or "").strip()
        if note:
            parts.append(f"poznámka: {note}")
        lines.append("– " + "; ".join(parts))
    return lines


def _source_label(investigation: MuInvestigation) -> str:
    kind = SOURCE_TYPE_LABELS.get(investigation.source_type or "", "").strip()
    detail = (investigation.source_label or "").strip()
    if kind and detail:
        return f"{kind}: {detail}"
    return kind or detail


def _source_identity(investigation: MuInvestigation) -> dict[str, str]:
    person = workplace = place = ""
    if investigation.source_type == SOURCE_TYPE_ACCIDENT and isinstance(investigation.source_id, int):
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        accident = accident_service.get_by_id(investigation.source_id)
        if accident is not None:
            person = str(getattr(accident, "employee_name", "") or getattr(accident, "jmeno_prijmeni", "") or "").strip()
            workplace = str(getattr(accident, "workplace_name", "") or getattr(accident, "pracoviste", "") or "").strip()
            place = str(getattr(accident, "misto_urazu", "") or "").strip()
    elif investigation.source_type == SOURCE_TYPE_AUDIT and isinstance(investigation.source_id, int):
        from moduly.audity.sluzby.audit_service import audit_service

        audit = audit_service.get_by_id(investigation.source_id)
        if audit is not None:
            workplace = str(getattr(audit, "workplace_name", "") or "").strip()
    elif investigation.source_type == SOURCE_TYPE_CONTROL and isinstance(investigation.source_id, int):
        from moduly.kontroly.sluzby.control_service import control_service

        control = control_service.get_by_id(investigation.source_id)
        if control is not None:
            workplace = str(getattr(control, "workplace_name", "") or "").strip()
    return {
        "dotcena_osoba": person,
        "pracoviste": workplace,
        "misto": place,
    }


def _event_when(investigation: MuInvestigation) -> str:
    event_date, event_time = resolve_mu_event_origin(
        investigation,
        investigation.source_type or "",
        investigation.source_id,
    )
    return _join_when(_fmt_date(event_date), event_time)


def _add(lines: list[str], label: str, value) -> None:
    text = str(value or "").strip()
    if text:
        lines.append(f"{label}: {text}")


def _add_text(lines: list[str], value, *, label: str = "") -> None:
    text = str(value or "").strip()
    if not text:
        return
    if label:
        lines.append(f"{label}: {text}")
        return
    lines.extend(_kept_lines(text))


def _kept_lines(value) -> list[str]:
    return [line.rstrip() for line in str(value or "").splitlines() if line.strip()]


def _join_when(day: str, time_value) -> str:
    time_text = str(time_value or "").strip()
    if day and time_text:
        return f"{day} {time_text}"
    return day or time_text


def _fmt_date(value) -> str:
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    return _fmt_date_text(value)


def _fmt_date_text(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return datetime.fromisoformat(text).strftime("%d.%m.%Y")
    except ValueError:
        return text


def _load_json(raw) -> dict:
    try:
        data = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


mu_report_service = MuReportService()
