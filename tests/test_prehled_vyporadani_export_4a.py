"""AUDIT-VYPOŘÁDÁNÍ-4a: stručný manažerský export přehledu vypořádání."""

from __future__ import annotations

import html
import importlib
import os
import re
import shutil
import subprocess
import unittest
import zipfile
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import text

from tests.temp_dir_helpers import create_tracked_temp_dir

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = create_tracked_temp_dir()

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.database import session as session_module
    from core.shared.constants import (
        ENTITY_AUDITY,
        FINDING_STATUS_OTEVRENE,
        FINDING_STATUS_V_PROCESU,
        FINDING_STATUS_VYPORADANO,
        FINDING_TYPE_NESHODA,
        FINDING_TYPE_POZOROVANI,
        SETTLEMENT_SOURCE_AUDITY,
    )
    from core.shared.sluzby.finding_service import finding_service
    from core.shared.sluzby.finding_settlement_overview_service import (
        finding_settlement_overview_service,
    )
    from core.shared.sluzby.finding_task_service import finding_task_service
    from moduly.audity.constants import AUDIT_STATUS_DOKONCENO
    from moduly.audity.modely.audit import Audit
    from moduly.audity.repository.audit_repository import AuditRepository
    from moduly.audity.sluzby.prehled_vyporadani_export_service import (
        COLUMN_COMPLETED_ON,
        COLUMN_SETTLED_ON,
        EMPTY_SECTION,
        SECTION_NEW,
        SECTION_REOPENED,
        SECTION_SETTLED_SINCE,
        SECTION_UNSETTLED,
        count_with_percent,
        format_audit_reference,
        prehled_vyporadani_export_service,
    )
    from moduly.ukoly.sluzby.task_service import task_service


def _wipe() -> None:
    session_module.reconfigure_database_engine()
    with session_module.engine.begin() as connection:
        connection.execute(text("DELETE FROM finding_settlement_overview_items"))
        connection.execute(text("DELETE FROM finding_settlement_overviews"))
        connection.execute(text("DELETE FROM finding_status_events"))
        connection.execute(text("DELETE FROM findings"))
        connection.execute(text("DELETE FROM tasks"))
        connection.execute(text("DELETE FROM audits"))


def _odt_xml(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read("content.xml").decode("utf-8")


def _odt_text(path: Path) -> str:
    xml = _odt_xml(path)
    text_value = re.sub(r"<text:line-break\s*/>", "\n", xml)
    text_value = re.sub(r"<[^>]+>", "", text_value)
    return html.unescape(text_value)


def _pdf_page_count(odt_path: Path) -> int:
    soffice = shutil.which("libreoffice") or shutil.which("soffice")
    if not soffice:
        raise AssertionError("LibreOffice není k dispozici pro ověření počtu stran.")
    # Snap LibreOffice nečte skryté adresáře ani soubory mimo domovský adresář.
    work = Path.home() / "manazer-bozp-export-test"
    work.mkdir(parents=True, exist_ok=True)
    try:
        source = work / odt_path.name
        shutil.copy2(odt_path, source)
        completed = subprocess.run(
            [
                soffice,
                "--headless",
                "--norestore",
                "--convert-to",
                "pdf",
                "--outdir",
                str(work),
                str(source),
            ],
            check=False,
            capture_output=True,
            timeout=120,
        )
        pdf_path = work / f"{source.stem}.pdf"
        if completed.returncode != 0 or not pdf_path.exists():
            detail = (completed.stdout or b"").decode("utf-8", errors="replace")[-500:]
            detail += (completed.stderr or b"").decode("utf-8", errors="replace")[-500:]
            raise AssertionError(f"ODT se nepodařilo otevřít v LibreOffice.\n{detail}")
        pages = len(re.findall(rb"/Type\s*/Page(?!s)", pdf_path.read_bytes()))
        if pages <= 0:
            raise AssertionError("PDF přehledu neobsahuje žádnou stranu.")
        return pages
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _pdf_plain_text(odt_path: Path) -> str:
    soffice = shutil.which("libreoffice") or shutil.which("soffice")
    pdftotext = shutil.which("pdftotext")
    if not soffice or not pdftotext:
        raise AssertionError("LibreOffice nebo pdftotext není k dispozici.")
    work = Path.home() / "manazer-bozp-export-test"
    work.mkdir(parents=True, exist_ok=True)
    try:
        source = work / odt_path.name
        shutil.copy2(odt_path, source)
        completed = subprocess.run(
            [
                soffice,
                "--headless",
                "--norestore",
                "--convert-to",
                "pdf",
                "--outdir",
                str(work),
                str(source),
            ],
            check=False,
            capture_output=True,
            timeout=120,
        )
        pdf_path = work / f"{source.stem}.pdf"
        if completed.returncode != 0 or not pdf_path.exists():
            detail = (completed.stderr or b"").decode("utf-8", errors="replace")[-500:]
            raise AssertionError(f"ODT se nepodařilo převést do PDF.\n{detail}")
        extracted = subprocess.run(
            [pdftotext, "-enc", "UTF-8", "-layout", str(pdf_path), "-"],
            check=False,
            capture_output=True,
            timeout=30,
        )
        if extracted.returncode != 0:
            detail = (extracted.stderr or b"").decode("utf-8", errors="replace")[-500:]
            raise AssertionError(f"Z PDF nešlo přečíst text.\n{detail}")
        return extracted.stdout.decode("utf-8")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _table_xml(xml: str, name: str) -> str:
    marker = f'<table:table table:name="{name}"'
    start = xml.index(marker)
    end = xml.index("</table:table>", start) + len("</table:table>")
    return xml[start:end]


def _rows(table: str) -> list[str]:
    return re.findall(r"<table:table-row\b.*?</table:table-row>", table, flags=re.DOTALL)


def _cells(row: str) -> list[str]:
    return re.findall(
        r"<table:table-cell\b.*?</table:table-cell>",
        row,
        flags=re.DOTALL,
    )


def _row_with(table: str, needle: str) -> str:
    for row in _rows(table):
        if needle in row and "<table:table-header-rows>" not in row:
            return row
    raise AssertionError(needle)


def _record_task_completion(
    task_id: int,
    *,
    completed_on: date,
    checked_on: date | None,
    saved_on: date,
) -> None:
    """Zapíše splnění a volitelnou kontrolu. Den uložení řídí jen datum uzavření zjištění."""
    task = task_service.get_task_by_id(task_id)
    assert task is not None

    class _SavedOn:
        @staticmethod
        def today() -> date:
            return saved_on

    with patch("core.shared.sluzby.finding_service.date", _SavedOn):
        task_service.update_task(
            task.id,
            title=task.title,
            description=task.description,
            priority=task.priority,
            due_date=task.due_date,
            remind_from=task.remind_from,
            responsible_person_id=task.responsible_person_id,
            workplace_id=task.workplace_id,
            completed=True,
            completed_date=completed_on,
            requires_verification=True,
            check_due_date=task.check_due_date,
            checked_date=checked_on,
            checked_by_id=task.checked_by_id,
            canceled=False,
            note=task.note or "",
        )


def _set_task_assignment(task_id: int, *, due: date | None, person: str) -> None:
    session_module.reconfigure_database_engine()
    with session_module.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE tasks SET due_date = :due, responsible_person = :person "
                "WHERE id = :task_id"
            ),
            {
                "due": None if due is None else due.isoformat(),
                "person": person,
                "task_id": task_id,
            },
        )


class PrehledVyporadaniExport4aTestCase(unittest.TestCase):
    def setUp(self) -> None:
        _wipe()
        self.audits = AuditRepository()
        self.service = finding_settlement_overview_service
        self.export = prehled_vyporadani_export_service

    def test_audit_reference_does_not_repeat_year(self) -> None:
        self.assertEqual(format_audit_reference("3/2026", 2026), "3/2026")
        self.assertEqual(format_audit_reference("2026/3", 2026), "2026/3")
        self.assertEqual(format_audit_reference("3", 2026), "3/2026")
        self.assertEqual(format_audit_reference("IA-3", 2025), "IA-3/2025")
        self.assertEqual(count_with_percent(1, 0), "1")
        self.assertEqual(count_with_percent(0, 0), "0")
        self.assertEqual(count_with_percent(1, 3), "1 (33 %)")

    def test_zero_findings_and_long_text_keep_snapshot(self) -> None:
        empty_audit = self.audits.add(
            Audit(
                number="9/2024",
                year=2024,
                status=AUDIT_STATUS_DOKONCENO,
                workplace_name="Prázdný provoz",
                title="Audit bez zjištění",
            )
        )
        overview = self.service.create_overview(
            SETTLEMENT_SOURCE_AUDITY,
            presented_at=date(2026, 10, 8),
        )
        path = self.export.generate(overview.id, output_path=_TMP / "prazdny.odt")
        text_value = _odt_text(path)
        xml = _odt_xml(path)
        self.assertIn("VÝCHOZÍ STAV", text_value)
        self.assertIn("Dosud nevypořádaná zjištění: 0", text_value)
        self.assertIn("- Otevřená: 0", text_value)
        self.assertNotIn("Celkem zjištění", text_value)
        self.assertNotIn("Vypořádáno:", text_value)
        self.assertIn(EMPTY_SECTION, text_value)
        self.assertNotIn(SECTION_NEW, text_value)
        self.assertNotIn(SECTION_REOPENED, text_value)
        self.assertNotIn("<table:table", xml)
        self.assertNotIn("9/2024/2024", text_value)
        self._assert_odt_valid(path)

        long_text = (
            "Na dopravním školení je potřeba znovu projít zajištění vozů "
            "a uložení záznamu & dokladu <1 m od stanoviště. "
            + ("doplnění " * 30)
        ).strip()
        audit = self.audits.add(
            Audit(
                number="3/2026",
                year=2026,
                status=AUDIT_STATUS_DOKONCENO,
                workplace_name="Provoz Trmice",
                title="Audit 3",
            )
        )
        finding = finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_NESHODA,
            description=long_text,
            status=FINDING_STATUS_VYPORADANO,
            resolved_at=date(2026, 3, 1),
            source_area_label="Údržba",
            source_section_label="Zábradlí",
            recommended_action="Doplnit zábradlí",
        )
        filled = self.service.create_overview(
            SETTLEMENT_SOURCE_AUDITY,
            presented_at=date(2026, 10, 9),
        )
        stored = self.service.items_for(filled.id)
        self.assertEqual(len(stored), 1)
        before = (
            stored[0].description,
            stored[0].process_label,
            stored[0].recommended_action,
            stored[0].audit_number,
            stored[0].audit_year,
        )
        exported = self.export.generate(filled.id, output_path=_TMP / "dlouhy.odt")
        after = self.service.items_for(filled.id)[0]
        self.assertEqual(
            (
                after.description,
                after.process_label,
                after.recommended_action,
                after.audit_number,
                after.audit_year,
            ),
            before,
        )
        text_value = _odt_text(exported)
        self.assertIn(long_text, text_value)
        self.assertIn("3/2026", text_value)
        self.assertNotIn("3/2026/2026", text_value)
        self.assertIn("Provoz Trmice", text_value)
        self.assertNotIn("Řídicí proces:", text_value)
        self.assertNotIn("Doporučené opatření:", text_value)
        self.assertIn(SECTION_NEW, text_value)
        self.assertIn(EMPTY_SECTION, text_value)
        finding_service.update(finding.id, description="Živá úprava po exportu")
        repeated = _odt_text(
            self.export.generate(filled.id, output_path=_TMP / "dlouhy-znovu.odt")
        )
        self.assertIn(long_text, repeated)
        self.assertNotIn("Živá úprava po exportu", repeated)
        self.assertEqual(
            self.service.items_for(filled.id)[0].description,
            long_text,
        )
        self._assert_odt_valid(exported)
        self.assertIsNotNone(empty_audit.id)

    def test_eight_findings_fit_one_a4_page(self) -> None:
        samples = (
            (
                "2/2026",
                2026,
                "Provoz Hodonín",
                FINDING_STATUS_V_PROCESU,
                "Záznamy z kontrol BOZP a PO jsou uloženy jen u zaměstnanců provozu a bez nich je nelze zpětně doložit.",
            ),
            (
                "3/2026",
                2026,
                "Provoz Trmice",
                FINDING_STATUS_VYPORADANO,
                "Politika BOZP a QMS není zaměstnancům přímo dostupná.",
            ),
            (
                "3/2026",
                2026,
                "Provoz Trmice",
                FINDING_STATUS_VYPORADANO,
                "Plán svolávání vyvěšený na provoze není aktuální.",
            ),
            (
                "3/2026",
                2026,
                "Provoz Trmice",
                FINDING_STATUS_VYPORADANO,
                "Není možné zpětně doložit provádění kontrol a jejich četnost.",
            ),
            (
                "4/2026",
                2026,
                "Provoz Ledvice",
                FINDING_STATUS_V_PROCESU,
                "Na dopravním školení zdůraznit postup zajištění vozů na důlní vlečce.",
            ),
            (
                "4/2026",
                2026,
                "Provoz Ledvice",
                FINDING_STATUS_VYPORADANO,
                "Nastavený systém hodnocení dodavatelů není vždy využíván.",
            ),
            (
                "4/2026",
                2026,
                "Provoz Ledvice",
                FINDING_STATUS_VYPORADANO,
                "Zavést sledování realizace opatření po pracovním úrazu a mimořádné události.",
            ),
            (
                "5",
                2024,
                "Správa",
                FINDING_STATUS_OTEVRENE,
                "Výsledky ověření účinnosti opatření nejsou dokumentovány.",
            ),
        )
        self.assertEqual(len(samples), 8)
        for number, year, workplace, status, description in samples:
            self.assertGreaterEqual(len(description), 45)
            self.assertLessEqual(len(description), 160)
            audit = self.audits.add(
                Audit(
                    number=number,
                    year=year,
                    status=AUDIT_STATUS_DOKONCENO,
                    workplace_name=workplace,
                    title=f"Audit {number}",
                )
            )
            resolved = date(2026, 4, 2) if status == FINDING_STATUS_VYPORADANO else None
            finding_service.create(
                ENTITY_AUDITY,
                audit.id,
                finding_type=(
                    FINDING_TYPE_POZOROVANI
                    if status == FINDING_STATUS_OTEVRENE
                    else FINDING_TYPE_NESHODA
                ),
                description=description,
                status=status,
                resolved_at=resolved,
                source_area_label="Řízení provozu",
                source_section_label="Dokumentace",
                recommended_action="Doplnit evidenci",
            )
        overview = self.service.create_overview(
            SETTLEMENT_SOURCE_AUDITY,
            presented_at=date(2026, 10, 8),
        )
        self.assertEqual(overview.total_count, 8)
        self.assertEqual(overview.settled_count, 5)
        self.assertEqual(overview.in_process_count, 2)
        self.assertEqual(overview.open_count, 1)
        path = self.export.generate(overview.id, output_path=_TMP / "osmi.odt")
        text_value = _odt_text(path)
        self.assertIn("Stav k: 08.10.2026", text_value)
        self.assertIn("VÝCHOZÍ STAV", text_value)
        self.assertIn("Dosud nevypořádaná zjištění: 3", text_value)
        self.assertIn("- V procesu: 2", text_value)
        self.assertIn("- Otevřená: 1", text_value)
        self.assertNotIn("Celkem zjištění", text_value)
        self.assertNotIn("Typy zjištění", text_value)
        self.assertNotIn("%", text_value)
        self.assertNotIn("Politika BOZP a QMS není zaměstnancům přímo dostupná.", text_value)
        self.assertIn("2/2026", text_value)
        self.assertNotIn("3/2026", text_value)
        self.assertIn("5/2024", text_value)
        self.assertIn("Otevřené", text_value)
        self.assertIn("V procesu", text_value)
        self.assertNotIn(SECTION_NEW, text_value)
        self._assert_odt_valid(path)
        self.assertEqual(_pdf_page_count(path), 1)

    def test_unsettled_task_line_keeps_due_date_and_responsible_person(self) -> None:
        audit = self.audits.add(
            Audit(
                number="7",
                year=2026,
                status=AUDIT_STATUS_DOKONCENO,
                workplace_name="Provoz Most",
                title="Audit 7",
            )
        )
        assigned = finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_NESHODA,
            description="Zábradlí chybí",
            status=FINDING_STATUS_OTEVRENE,
            recommended_action="Doplnit zábradlí",
            due_date=date(2020, 1, 1),
            responsible_person_name="Jiná osoba zjištění",
        )
        assigned_task = finding_task_service.create_task_from_finding(assigned.id)
        _set_task_assignment(
            assigned_task.id,
            due=date(2026, 3, 15),
            person="Jana Malá & syn",
        )
        missing = finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_NESHODA,
            description="Osvětlení chybí",
            status=FINDING_STATUS_OTEVRENE,
            recommended_action="Doplnit osvětlení",
        )
        missing_task = finding_task_service.create_task_from_finding(missing.id)
        _set_task_assignment(missing_task.id, due=None, person="   ")
        finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_POZOROVANI,
            description="Bez úkolu",
            status=FINDING_STATUS_OTEVRENE,
            recommended_action="",
        )
        overview = self.service.create_overview(
            SETTLEMENT_SOURCE_AUDITY,
            presented_at=date(2026, 3, 20),
        )
        self.assertEqual(overview.in_process_count, 2)
        self.assertEqual(overview.open_count, 1)
        stored = {
            item.finding_id: item for item in self.service.items_for(overview.id)
        }
        self.assertEqual(stored[assigned.id].status, FINDING_STATUS_V_PROCESU)
        self.assertEqual(stored[assigned.id].task_due_date, date(2026, 3, 15))
        self.assertEqual(stored[assigned.id].task_responsible_person, "Jana Malá & syn")
        self.assertIsNone(stored[missing.id].task_due_date)
        self.assertEqual(stored[missing.id].task_responsible_person.strip(), "")
        bare_items = [item for item in stored.values() if item.task_id is None]
        self.assertEqual(len(bare_items), 1)
        self.assertEqual(bare_items[0].description, "Bez úkolu")

        path = self.export.generate(overview.id, output_path=_TMP / "ukoly.odt")
        xml = _odt_xml(path)
        table = _table_xml(xml, "TabulkaNevyporadana")
        self.assertEqual(
            re.findall(r'<table:table-column table:style-name="([^"]+)"/>', table),
            ["MgmtColAudit", "MgmtColFinding", "MgmtColStatus", "MgmtColTask"],
        )
        self.assertIn('table:style-name="MgmtTable"', table)
        self.assertIn('style:width="17cm"', xml)
        self.assertIn('style:column-width="3.8cm"', xml)
        self.assertIn('fo:wrap-option="wrap"', xml)
        self.assertIn(
            '<style:style style:name="AuditBold" style:family="text">'
            '<style:text-properties fo:font-weight="bold"/>'
            "</style:style>",
            xml,
        )
        header = _rows(table)[0]
        self.assertEqual(len(_cells(header)), 4)
        self.assertIn("Úkol", header)
        self.assertNotIn("Termín", header)
        self.assertNotIn("Odpovídá", header)

        assigned_cell = _cells(_row_with(table, "Doplnit zábradlí"))[3]
        self.assertIn(
            "Doplnit zábradlí (Aktivní)<text:line-break/>"
            'Termín: <text:span text:style-name="AuditBold">15.03.2026</text:span>'
            ' | Odpovídá: <text:span text:style-name="AuditBold">'
            "Jana Malá &amp; syn</text:span>",
            assigned_cell,
        )
        self.assertEqual(assigned_cell.count("<text:line-break/>"), 1)
        missing_cell = _cells(_row_with(table, "Doplnit osvětlení"))[3]
        self.assertIn(
            "Doplnit osvětlení (Aktivní)<text:line-break/>"
            'Termín: <text:span text:style-name="AuditBold">neuvedeno</text:span>'
            ' | Odpovídá: <text:span text:style-name="AuditBold">neuvedeno</text:span>',
            missing_cell,
        )
        bare_cell = _cells(_row_with(table, "Bez úkolu"))[3]
        self.assertNotIn("Termín:", bare_cell)
        self.assertNotIn("Odpovídá:", bare_cell)
        text_value = _odt_text(path)
        self.assertNotIn("01.01.2020", text_value)
        self.assertNotIn("Jiná osoba zjištění", text_value)
        self.assertNotIn(SECTION_NEW, text_value)

        _set_task_assignment(
            assigned_task.id,
            due=date(2026, 5, 20),
            person="Karel Dvořák",
        )
        repeated = _odt_xml(
            self.export.generate(overview.id, output_path=_TMP / "ukoly-znovu.odt")
        )
        repeated_cell = _cells(
            _row_with(_table_xml(repeated, "TabulkaNevyporadana"), "Doplnit zábradlí")
        )[3]
        self.assertIn("15.03.2026", repeated_cell)
        self.assertIn("Jana Malá &amp; syn", repeated_cell)
        self.assertNotIn("20.05.2026", repeated_cell)
        self.assertNotIn("Karel Dvořák", repeated_cell)
        frozen = {
            item.finding_id: item for item in self.service.items_for(overview.id)
        }
        self.assertEqual(frozen[assigned.id].task_due_date, date(2026, 3, 15))
        self.assertEqual(frozen[assigned.id].task_responsible_person, "Jana Malá & syn")
        self.assertEqual(frozen[assigned.id].status, FINDING_STATUS_V_PROCESU)
        self.assertEqual(frozen[assigned.id].task_status, "Aktivní")

        later = finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_NESHODA,
            description="Nové po přehledu",
            status=FINDING_STATUS_OTEVRENE,
            recommended_action="Nové opatření",
        )
        later_task = finding_task_service.create_task_from_finding(later.id)
        _set_task_assignment(
            later_task.id,
            due=date(2026, 4, 1),
            person="Petr Novák",
        )
        second = self.service.create_overview(
            SETTLEMENT_SOURCE_AUDITY,
            presented_at=date(2026, 4, 2),
        )
        second_xml = _odt_xml(
            self.export.generate(second.id, output_path=_TMP / "ukoly-dalsi.odt")
        )
        new_table = _table_xml(second_xml, "TabulkaNova")
        self.assertIn("Nové opatření (Aktivní)", new_table)
        self.assertNotIn("Termín:", new_table)
        self.assertNotIn("Odpovídá:", new_table)
        second_unsettled = _table_xml(second_xml, "TabulkaNevyporadana")
        later_cell = _cells(_row_with(second_unsettled, "Nové opatření"))[3]
        self.assertIn(
            "Nové opatření (Aktivní)<text:line-break/>"
            'Termín: <text:span text:style-name="AuditBold">01.04.2026</text:span>'
            ' | Odpovídá: <text:span text:style-name="AuditBold">Petr Novák</text:span>',
            later_cell,
        )
        changed_cell = _cells(_row_with(second_unsettled, "Doplnit zábradlí"))[3]
        self.assertIn("20.05.2026", changed_cell)
        self.assertIn("Karel Dvořák", changed_cell)
        self.assertNotIn("15.03.2026", changed_cell)
        still_first = {
            item.finding_id: item for item in self.service.items_for(overview.id)
        }
        self.assertEqual(still_first[assigned.id].task_due_date, date(2026, 3, 15))
        self.assertEqual(
            still_first[assigned.id].task_responsible_person,
            "Jana Malá & syn",
        )

        pdf_text = re.sub(r"\s+", " ", _pdf_plain_text(path))
        assigned_line = "Termín: 15.03.2026 | Odpovídá: Jana Malá & syn"
        self.assertLess(pdf_text.index("Doplnit zábradlí"), pdf_text.index(assigned_line))
        self.assertIn(assigned_line, pdf_text)
        self.assertIn("Termín: neuvedeno | Odpovídá: neuvedeno", pdf_text)
        bare_at = pdf_text.index("Bez úkolu")
        self.assertNotIn("Termín:", pdf_text[bare_at:])
        self.assertNotIn("Karel Dvořák", pdf_text)
        self.assertNotIn("01.01.2020", pdf_text)
        self.assertNotIn("Jiná osoba zjištění", pdf_text)
        self._assert_odt_valid(path)

    def test_completion_date_survives_later_check_across_periods(self) -> None:
        audit = self.audits.add(
            Audit(
                number="12",
                year=2026,
                status=AUDIT_STATUS_DOKONCENO,
                workplace_name="Provoz Most",
                title="Audit 12",
            )
        )
        same_period = finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_NESHODA,
            description="Splnění a kontrola v jednom období",
            status=FINDING_STATUS_OTEVRENE,
            recommended_action="Doplnit značení",
        )
        later_period = finding_service.create(
            ENTITY_AUDITY,
            audit.id,
            finding_type=FINDING_TYPE_NESHODA,
            description="Splnění v dřívějším období",
            status=FINDING_STATUS_OTEVRENE,
            recommended_action="Doplnit zábradlí",
        )
        same_task = finding_task_service.create_task_from_finding(same_period.id)
        later_task = finding_task_service.create_task_from_finding(later_period.id)
        self.service.create_overview(
            SETTLEMENT_SOURCE_AUDITY,
            presented_at=date(2026, 3, 1),
        )

        _record_task_completion(
            later_task.id,
            completed_on=date(2026, 3, 10),
            checked_on=None,
            saved_on=date(2026, 3, 10),
        )
        waiting = finding_service.get_by_id(later_period.id)
        assert waiting is not None
        self.assertEqual(waiting.status, FINDING_STATUS_V_PROCESU)
        self.assertIsNone(waiting.resolved_at)
        period = self.service.create_overview(
            SETTLEMENT_SOURCE_AUDITY,
            presented_at=date(2026, 3, 31),
        )
        period_items = {
            item.finding_id: item for item in self.service.items_for(period.id)
        }
        self.assertFalse(period_items[later_period.id].settled_since_previous)
        self.assertEqual(period_items[later_period.id].status, FINDING_STATUS_V_PROCESU)
        self.assertEqual(
            period_items[later_period.id].task_completed_date,
            date(2026, 3, 10),
        )
        period_xml = _odt_xml(
            self.export.generate(period.id, output_path=_TMP / "obdobi-splneni.odt")
        )
        self.assertNotIn("TabulkaVyporadana", period_xml)
        self.assertIn(EMPTY_SECTION, _odt_text(Path(_TMP / "obdobi-splneni.odt")))
        unsettled = _table_xml(period_xml, "TabulkaNevyporadana")
        self.assertIn("Splnění v dřívějším období", unsettled)
        self.assertIn("Splnění a kontrola v jednom období", unsettled)

        _record_task_completion(
            same_task.id,
            completed_on=date(2026, 4, 2),
            checked_on=None,
            saved_on=date(2026, 4, 2),
        )
        announced = finding_service.get_by_id(same_period.id)
        assert announced is not None
        self.assertEqual(announced.status, FINDING_STATUS_V_PROCESU)
        self.assertIsNone(announced.resolved_at)
        _record_task_completion(
            same_task.id,
            completed_on=date(2026, 4, 2),
            checked_on=date(2026, 4, 9),
            saved_on=date(2026, 4, 9),
        )
        _record_task_completion(
            later_task.id,
            completed_on=date(2026, 3, 10),
            checked_on=date(2026, 4, 20),
            saved_on=date(2026, 4, 20),
        )
        checked_same = finding_service.get_by_id(same_period.id)
        checked_later = finding_service.get_by_id(later_period.id)
        assert checked_same is not None and checked_later is not None
        self.assertEqual(checked_same.status, FINDING_STATUS_VYPORADANO)
        self.assertEqual(checked_same.resolved_at, date(2026, 4, 9))
        self.assertEqual(checked_later.resolved_at, date(2026, 4, 20))
        stored_same = task_service.get_task_by_id(same_task.id)
        stored_later = task_service.get_task_by_id(later_task.id)
        assert stored_same is not None and stored_later is not None
        self.assertEqual(stored_same.completed_date, date(2026, 4, 2))
        self.assertEqual(stored_same.checked_date, date(2026, 4, 9))
        self.assertEqual(stored_later.completed_date, date(2026, 3, 10))
        self.assertEqual(stored_later.checked_date, date(2026, 4, 20))

        following = self.service.create_overview(
            SETTLEMENT_SOURCE_AUDITY,
            presented_at=date(2026, 4, 30),
        )
        following_items = {
            item.finding_id: item for item in self.service.items_for(following.id)
        }
        self.assertTrue(following_items[same_period.id].settled_since_previous)
        self.assertTrue(following_items[later_period.id].settled_since_previous)
        self.assertEqual(
            following_items[same_period.id].task_completed_date,
            date(2026, 4, 2),
        )
        self.assertEqual(
            following_items[later_period.id].task_completed_date,
            date(2026, 3, 10),
        )
        self.assertTrue(following_items[same_period.id].task_completion_captured)
        path = self.export.generate(following.id, output_path=_TMP / "obdobi-kontrola.odt")
        table = _table_xml(_odt_xml(path), "TabulkaVyporadana")
        header = _cells(_rows(table)[0])
        self.assertIn(COLUMN_COMPLETED_ON, header[2])
        self.assertNotIn(COLUMN_SETTLED_ON, table)
        same_cell = _cells(_row_with(table, "Splnění a kontrola v jednom období"))[2]
        later_cell = _cells(_row_with(table, "Splnění v dřívějším období"))[2]
        self.assertIn("02.04.2026", same_cell)
        self.assertNotIn("09.04.2026", same_cell)
        self.assertIn("10.03.2026", later_cell)
        self.assertNotIn("20.04.2026", later_cell)
        self.assertIn(SECTION_SETTLED_SINCE, _odt_text(path))
        self.assertIn(SECTION_UNSETTLED, _odt_text(path))

        _record_task_completion(
            later_task.id,
            completed_on=date(2026, 5, 1),
            checked_on=date(2026, 5, 12),
            saved_on=date(2026, 5, 12),
        )
        unchanged = finding_service.get_by_id(later_period.id)
        assert unchanged is not None
        self.assertEqual(unchanged.status, FINDING_STATUS_VYPORADANO)
        self.assertEqual(unchanged.resolved_at, date(2026, 4, 20))
        repeated = _table_xml(
            _odt_xml(
                self.export.generate(
                    following.id,
                    output_path=_TMP / "obdobi-kontrola-znovu.odt",
                )
            ),
            "TabulkaVyporadana",
        )
        repeated_cell = _cells(_row_with(repeated, "Splnění v dřívějším období"))[2]
        self.assertIn("10.03.2026", repeated_cell)
        self.assertNotIn("01.05.2026", repeated_cell)
        self.assertNotIn("12.05.2026", repeated_cell)
        frozen = {
            item.finding_id: item for item in self.service.items_for(following.id)
        }
        self.assertEqual(frozen[later_period.id].task_completed_date, date(2026, 3, 10))
        period_again = {
            item.finding_id: item for item in self.service.items_for(period.id)
        }
        self.assertEqual(period_again[later_period.id].task_completed_date, date(2026, 3, 10))
        self.assertFalse(period_again[later_period.id].settled_since_previous)

        session_module.reconfigure_database_engine()
        with session_module.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE finding_settlement_overview_items "
                    "SET task_completion_captured = 0, task_completed_date = NULL "
                    "WHERE overview_id = :overview_id"
                ),
                {"overview_id": following.id},
            )
        legacy = _table_xml(
            _odt_xml(
                self.export.generate(following.id, output_path=_TMP / "obdobi-historie.odt")
            ),
            "TabulkaVyporadana",
        )
        self.assertIn(COLUMN_SETTLED_ON, _cells(_rows(legacy)[0])[2])
        self.assertNotIn(COLUMN_COMPLETED_ON, legacy)
        self.assertIn(
            "09.04.2026",
            _cells(_row_with(legacy, "Splnění a kontrola v jednom období"))[2],
        )
        self.assertIn(
            "20.04.2026",
            _cells(_row_with(legacy, "Splnění v dřívějším období"))[2],
        )

    def _assert_odt_valid(self, path: Path) -> None:
        self.assertTrue(zipfile.is_zipfile(path))
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            self.assertIn("content.xml", names)
            self.assertIn("styles.xml", names)
            self.assertIn("META-INF/manifest.xml", names)
            content = archive.read("content.xml")
            styles = archive.read("styles.xml").decode("utf-8")
        ET.fromstring(content)
        ET.fromstring(styles.encode("utf-8"))
        self.assertIn('fo:page-width="21.001cm"', styles)
        self.assertIn('fo:page-height="29.7cm"', styles)
        self.assertIn('style:print-orientation="portrait"', styles)
        self.assertIn("Přehled vypořádání zjištění z interních auditů", styles)
