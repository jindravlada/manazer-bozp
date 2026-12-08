"""Zpráva z vyšetřování MU se sestavuje jen z uložených údajů."""

from __future__ import annotations

import importlib
import json
import os
import re
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

_TMP = Path(tempfile.mkdtemp(prefix="mu-zprava-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.services.attachment_service import attachment_service
    from core.shared.constants import ENTITY_MU_INVESTIGATION
    from core.shared.sluzby.finding_service import finding_service
    from core.shared.sluzby.finding_task_service import finding_task_service
    from moduly.audity.sluzby.audit_service import audit_service
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kontroly.sluzby.control_service import control_service
    from moduly.ukoly.constants import TASK_TYPE_INVESTIGATION_ACTION
    from moduly.ukoly.sluzby.task_service import task_service
    from moduly.vysetrovani_mu.constants import (
        ISHIKAWA_LEVEL_BEZPROSTREDNI,
        ISHIKAWA_LEVEL_SYSTEMOVA,
        ISHIKAWA_LEVEL_ZAKLADNI,
        ISHIKAWA_STATUS_HYPOTEZA,
        ISHIKAWA_STATUS_POTVRZENO,
        ISHIKAWA_STATUS_VYVRACENO,
        MU_STATUS_DOKONCENO,
        MU_STATUS_ODLOZENO,
        MU_STATUS_PROBIHA,
        SOURCE_TYPE_ACCIDENT,
        SOURCE_TYPE_AUDIT,
        SOURCE_TYPE_CONTROL,
        SOURCE_TYPE_MANUAL,
        SOURCE_TYPE_OTHER,
    )
    from moduly.vysetrovani_mu.sluzby.mu_investigation_check import (
        run_investigation_checks,
    )
    from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
        mu_investigation_service,
    )
    from moduly.vysetrovani_mu.ui.mu_investigation_check_dialog import (
        MuInvestigationCheckDialog,
    )
    from moduly.vysetrovani_mu.sluzby.mu_report_service import (
        TITLE_CLOSED,
        TITLE_IN_PROGRESS,
        mu_report_service,
    )
    from moduly.vysetrovani_mu.ui.mu_investigation_dialog import MuInvestigationDialog
    from moduly.vysetrovani_mu.ui.vysetrovani_mu_page import VysetrovaniMuPage

_INFO = "moduly.vysetrovani_mu.ui.mu_investigation_dialog._exec_message_box"
_OPEN = "moduly.vysetrovani_mu.sluzby.mu_report_service.open_export_file"


def _narrative_chapters(content: str) -> dict[str, list[str]]:
    """Texty odstavců čtyř kapitol ze záložky Závěr, včetně řádkování."""
    headings = (
        "Podrobný popis události",
        "Hlavní zjištění",
        "Hlavní příčiny",
        "Závěr vyšetřování",
    )
    chapters: dict[str, list[str]] = {}
    for heading in headings:
        match = re.search(
            rf'<text:p text:style-name="H">{re.escape(heading)}</text:p>(.*?)'
            rf'(?=<text:p text:style-name="H">|$)',
            content,
            flags=re.DOTALL,
        )
        if match is None:
            continue
        blocks = []
        for paragraph in re.findall(
            r'<text:p text:style-name="MUText">(.*?)</text:p>',
            match.group(1),
            flags=re.DOTALL,
        ):
            text = (
                paragraph.replace("<text:line-break/>", "\n")
                .replace("<text:tab/>", "\t")
            )
            text = re.sub(r'<text:s text:c="(\d+)"/>', lambda item: " " * int(item.group(1)), text)
            text = re.sub(r"<[^>]+>", "", text)
            blocks.append(text)
        chapters[heading] = blocks
    return chapters


def _odt_parts(path: Path) -> tuple[str, str, str]:
    with zipfile.ZipFile(path) as archive:
        content = archive.read("content.xml").decode("utf-8")
        styles = archive.read("styles.xml").decode("utf-8")
    visible = content.replace("<text:line-break/>", "\n")
    visible = re.sub(r"<[^>]+>", " ", visible)
    visible = re.sub(r"\s+", " ", visible).strip()
    return visible, content, styles


class MuZaverecnaZprava1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _create(self, **kwargs):
        kwargs.setdefault("started_at", date(2026, 12, 1))
        requested_status = kwargs.get("status")
        if requested_status == MU_STATUS_DOKONCENO:
            kwargs["status"] = MU_STATUS_PROBIHA
        investigation = mu_investigation_service.create_investigation(**kwargs)
        if requested_status != MU_STATUS_DOKONCENO:
            return investigation
        zaver = json.loads(kwargs.get("zaver_json") or "{}")
        zaver.setdefault("uzavreni_datum", "2026-03-20")
        zaver.setdefault("uzavreni_vedouci", "Vedoucí šetření")
        conclusion = (kwargs.get("conclusion") or "").strip() or "Závěrečné shrnutí."
        return mu_investigation_service.close_investigation(
            investigation.id,
            conclusion=conclusion,
            zaver_json=json.dumps(zaver, ensure_ascii=False),
        )

    def _report(self, investigation) -> tuple[str, str, str, Path]:
        path = mu_report_service.generate_for_investigation(investigation.id)
        visible, content, styles = _odt_parts(path)
        return visible, content, styles, path

    def test_title_follows_stored_status(self) -> None:
        open_case = self._create(title="Otevřený spis", status=MU_STATUS_PROBIHA)
        postponed = self._create(title="Odložený spis", status=MU_STATUS_ODLOZENO)
        closed = self._create(
            title="Uzavřený spis",
            status=MU_STATUS_DOKONCENO,
            conclusion="Uložené shrnutí uzavřeného spisu.",
        )
        open_text, _, open_styles, _ = self._report(open_case)
        postponed_text, _, _, _ = self._report(postponed)
        closed_text, _, closed_styles, _ = self._report(closed)

        self.assertIn(TITLE_IN_PROGRESS, open_text)
        self.assertNotIn(TITLE_CLOSED, open_text)
        self.assertIn(TITLE_IN_PROGRESS, postponed_text)
        self.assertIn(TITLE_CLOSED, closed_text)
        self.assertIn("Uložené shrnutí uzavřeného spisu.", closed_text)
        _, _, template_styles = _odt_parts(mu_report_service.template_path())
        self.assertIn("Vyšetřování mimořádné události č. ${cislo_spisu}", template_styles)
        self.assertNotIn("Protokol z interního auditu", template_styles)
        self.assertIn(f"Vyšetřování mimořádné události č. {open_case.number}", open_styles)
        self.assertIn(f"Vyšetřování mimořádné události č. {closed.number}", closed_styles)
        self.assertNotIn("Protokol z interního auditu", open_styles)

    def test_sources_use_only_identifying_stored_fields(self) -> None:
        manual = self._create(
            title="Ruční událost",
            source_type=SOURCE_TYPE_MANUAL,
            source_label="Vlastní podnět",
        )
        other = self._create(
            title="Jiný podnět",
            source_type=SOURCE_TYPE_OTHER,
            source_label="Hlášení směny",
        )
        accident = accident_service.create_accident(
            jmeno_prijmeni="Jana Malá",
            pracoviste="Lisovna",
            misto_urazu="Linka 2",
            popis_urazoveho_deje="Jedinečný popis úrazového děje XYZ",
            accident_date=date(2026, 11, 2),
        )
        from_accident = self._create(
            title="Úrazový spis",
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident.id,
            source_label="Úraz 2026",
        )
        audit = audit_service.create_audit(title="Audit skladu", year=2026)
        from_audit = self._create(
            title="Auditní spis",
            source_type=SOURCE_TYPE_AUDIT,
            source_id=audit.id,
            source_label=f"{audit.number} {audit.title}",
        )
        control = control_service.create_control(
            title="Kontrola jeřábu",
            inspection_date=date(2026, 10, 3),
            note="Tajná poznámka kontroly QQQ",
            result="Vyhovuje",
        )
        from_control = self._create(
            title="Kontrolní spis",
            source_type=SOURCE_TYPE_CONTROL,
            source_id=control.id,
            source_label=control.title,
        )

        manual_text, _, _, _ = self._report(manual)
        other_text, _, _, _ = self._report(other)
        accident_text, _, _, _ = self._report(from_accident)
        audit_text, _, _, _ = self._report(from_audit)
        control_text, _, _, _ = self._report(from_control)

        self.assertIn("Ruční založení: Vlastní podnět", manual_text)
        self.assertIn("Jiný podnět: Hlášení směny", other_text)
        self.assertIn("Jana Malá", accident_text)
        self.assertIn("Lisovna", accident_text)
        self.assertIn("Linka 2", accident_text)
        self.assertNotIn("Jedinečný popis úrazového děje XYZ", accident_text)
        self.assertIn(audit.number, audit_text)
        self.assertIn("Audit skladu", audit_text)
        self.assertIn("Kontrola jeřábu", control_text)
        self.assertNotIn("Tajná poznámka kontroly QQQ", control_text)
        self.assertNotIn("Vyhovuje", control_text)

    def test_cause_states_remain_separated(self) -> None:
        investigation = self._create(
            title="Příčiny",
            ishikawa_json=json.dumps({
                "causes": [
                    {
                        "description": "Uvolněný kryt",
                        "category": "Stroj",
                        "status": ISHIKAWA_STATUS_POTVRZENO,
                        "cause_level": ISHIKAWA_LEVEL_BEZPROSTREDNI,
                    },
                    {
                        "description": "Chybějící kontrola",
                        "status": ISHIKAWA_STATUS_POTVRZENO,
                        "cause_level": ISHIKAWA_LEVEL_ZAKLADNI,
                    },
                    {
                        "description": "Chybí postup údržby",
                        "status": ISHIKAWA_STATUS_POTVRZENO,
                        "cause_level": ISHIKAWA_LEVEL_SYSTEMOVA,
                    },
                    {
                        "description": "Možný únik oleje",
                        "status": ISHIKAWA_STATUS_HYPOTEZA,
                        "cause_level": ISHIKAWA_LEVEL_BEZPROSTREDNI,
                    },
                    {
                        "description": "Neznámý podnět",
                        "status": "neznamy",
                        "cause_level": ISHIKAWA_LEVEL_ZAKLADNI,
                    },
                    {
                        "description": "Únava obsluhy",
                        "status": ISHIKAWA_STATUS_VYVRACENO,
                        "cause_level": ISHIKAWA_LEVEL_BEZPROSTREDNI,
                    },
                ]
            }),
            zaver_json=json.dumps({
                "vysledek_hlavni_priciny": "Ručně zapsané hlavní příčiny.",
            }),
            svedci_json=json.dumps({
                "svedci": ["Petr Svědek"],
                "obsah": "Úplná výpověď svědka ABCDEF",
                "svedci_oddeleni": True,
            }),
            zajisteni_dukazu_json=json.dumps({
                "fotky": {"1": "/tmp/foto-misto-mu.jpg"},
                "nacrt_porizen": True,
                "kamerovy_zaznam": "kamera hala 1",
            }),
        )
        task = task_service.create_task(
            title="Doplnit kryt",
            due_date=date(2026, 12, 20),
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
        )
        finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            description="Kryt nebyl na místě.",
            reference_label="Z-1",
            task_id=task.id,
        )

        text, content, _, _ = self._report(investigation)

        self.assertNotIn("Analýza příčin", text)
        self.assertNotIn("Potvrzené příčiny", text)
        self.assertNotIn("Uvolněný kryt", text)
        self.assertNotIn("Možný únik oleje", text)
        self.assertNotIn("Únava obsluhy", text)
        self.assertIn("Hlavní příčiny", text)
        self.assertIn("Ručně zapsané hlavní příčiny.", text)
        self.assertNotIn("Závěr vyšetřování", text)
        self.assertIn("Petr Svědek", text)
        self.assertNotIn("ABCDEF", text)
        self.assertIn("Oddělit svědky a předat formulář k písemnému vyjádření", text)
        self.assertNotIn("foto-misto-mu.jpg", text)
        self.assertNotIn("draw:image", content)
        self.assertIn("Doplnit kryt", text)
        self.assertIn("termín: 20.12.2026", text)
        self.assertIn("stav: Aktivní", text)
        self.assertNotIn("nesplněno", text)
        self.assertNotIn("Hlavní zjištění", text)
        self.assertNotIn("Kryt nebyl na místě.", text)
        self.assertNotIn("[Z-1]", text)
        findings = finding_service.get_for_entity(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
        )
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].description, "Kryt nebyl na místě.")
        self.assertEqual(findings[0].reference_label, "Z-1")
        self.assertEqual(findings[0].task_id, task.id)
        stored = mu_investigation_service.get_by_id(investigation.id)
        self.assertEqual(stored.ishikawa_json, investigation.ishikawa_json)
        self.assertEqual(
            json.loads(stored.zaver_json)["vysledek_hlavni_priciny"],
            "Ručně zapsané hlavní příčiny.",
        )

    def test_incomplete_case_omits_empty_sections(self) -> None:
        investigation = self._create(
            title="Neúplný spis",
            started_at=None,
            short_description="",
            svedci_json=json.dumps({
                "svedci": [],
                "obsah": "Výpověď bez jména GHJK",
                "svedci_oddeleni": True,
            }),
        )
        text, content, _, _ = self._report(investigation)
        for heading in (
            "Oznámení události",
            "Přijatá okamžitá opatření",
            "Průběh vyšetřování, ohledání a přehled zajištěných důkazů",
            "Podrobný popis události",
            "Přehled vyslechnutých osob",
            "Časová osa",
            "Dodržování předpisů a kontrola souladu",
            "Hlavní zjištění",
            "Analýza příčin",
            "Hlavní příčiny",
            "Navržená opatření a navazující úkoly",
            "Závěr vyšetřování",
        ):
            self.assertNotIn(heading, text)
        self.assertIn("Identifikace mimořádné události", text)
        self.assertNotIn("Identifikace mimořádné události a vyšetřovacího spisu", text)
        self.assertNotIn("Datum zahájení", text)
        self.assertNotIn("Datum uzavření", text)
        self.assertIn("Neúplný spis", text)
        self.assertIn("Datum sestavení zprávy:", text)
        self.assertNotIn("GHJK", text)
        self.assertNotIn("Oddělit svědky", text)
        self.assertNotIn("nebylo zjištěno", text.lower())
        self.assertNotIn("draw:image", content)
        stored = mu_investigation_service.get_by_id(investigation.id)
        self.assertEqual(stored.status, MU_STATUS_PROBIHA)
        self.assertEqual(stored.svedci_json, investigation.svedci_json)

    def test_repeated_generation_adds_a_new_attachment(self) -> None:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Karel Dvořák",
            popis_urazoveho_deje="Původní popis úrazu",
            accident_date=date(2026, 9, 1),
        )
        before_closed = accident.closed
        investigation = self._create(
            title="Opakované sestavení",
            status=MU_STATUS_PROBIHA,
            conclusion="Původní závěr.",
            ishikawa_json=json.dumps({"causes": []}),
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident.id,
            source_label="Úraz Karla",
        )
        before = mu_investigation_service.get_by_id(investigation.id)
        first = mu_report_service.generate_for_investigation(investigation.id)
        first_bytes = first.read_bytes()
        second = mu_report_service.generate_for_investigation(investigation.id)
        attachments = attachment_service.get_for_entity(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
        )
        after = mu_investigation_service.get_by_id(investigation.id)
        accident_after = accident_service.get_by_id(accident.id)

        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), first_bytes)
        self.assertEqual(len(attachments), 2)
        self.assertEqual({item.filename for item in attachments}, {first.name, second.name})
        self.assertEqual(after.conclusion, before.conclusion)
        self.assertEqual(after.status, before.status)
        self.assertEqual(after.ishikawa_json, before.ishikawa_json)
        self.assertEqual(accident_after.popis_urazoveho_deje, "Původní popis úrazu")
        self.assertEqual(accident_after.closed, before_closed)

    def test_list_button_follows_single_selection(self) -> None:
        first = self._create(title="Výběr A")
        second = self._create(title="Výběr B")
        page = VysetrovaniMuPage()
        page.show()
        self.app.processEvents()
        try:
            self.assertFalse(page.report_btn.isEnabled())
            self.assertTrue(page.sedmero_btn.isEnabled())
            page.table.selectRow(0)
            self.app.processEvents()
            self.assertTrue(page.report_btn.isEnabled())
            page.table.selectRow(1)
            page.table.selectionModel().select(
                page.table.model().index(0, 0),
                page.table.selectionModel().SelectionFlag.Select
                | page.table.selectionModel().SelectionFlag.Rows,
            )
            self.app.processEvents()
            self.assertGreaterEqual(page._selected_row_count(), 2)
            self.assertFalse(page.report_btn.isEnabled())
            self.assertEqual({first.id, second.id}, {first.id, second.id})
        finally:
            page.close()
            page.deleteLater()

    def test_open_case_asks_to_save_before_report(self) -> None:
        investigation = self._create(title="Původní název", conclusion="Beze změny.")
        dialog = MuInvestigationDialog(investigation=investigation)
        dialog.show()
        self.app.processEvents()
        try:
            dialog.title_edit.setText("Uložený nový název")
            self.assertTrue(dialog._is_dirty())
            with patch(_INFO, return_value=int(QMessageBox.StandardButton.No)):
                dialog.generate_final_report()
            self.assertEqual(
                attachment_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id),
                [],
            )
            self.assertEqual(
                mu_investigation_service.get_by_id(investigation.id).title,
                "Původní název",
            )

            with (
                patch(_INFO, return_value=int(QMessageBox.StandardButton.Yes)),
                patch(_OPEN) as opened,
            ):
                dialog.generate_final_report()
            self.assertEqual(opened.call_count, 1)
            stored = mu_investigation_service.get_by_id(investigation.id)
            self.assertEqual(stored.title, "Uložený nový název")
            self.assertEqual(stored.conclusion, "Beze změny.")
            self.assertEqual(stored.status, MU_STATUS_PROBIHA)
            attachments = attachment_service.get_for_entity(
                ENTITY_MU_INVESTIGATION,
                investigation.id,
            )
            self.assertEqual(len(attachments), 1)
            text, _, _ = _odt_parts(
                attachment_service.resolve_path(attachments[0])
            )
            self.assertIn("Uložený nový název", text)
            self.assertIn(TITLE_IN_PROGRESS, text)
        finally:
            dialog._closing = True
            dialog.close()
            dialog.deleteLater()

    def test_management_report_keeps_only_conclusion_narrative(self) -> None:
        investigation = self._create(
            title="Zpráva pro vedení",
            status=MU_STATUS_DOKONCENO,
            started_at=date(2026, 3, 4),
            short_description="Stručný popis ve spisu.",
            conclusion="Jediné závěrečné shrnutí KAPPA.",
            oznameni_kdo="Eva Nováková",
            oznameni_popis="Popis z oznámení se do zprávy neopisuje LAMBDA.",
            oznameni_bozp_datum=date(2026, 3, 5),
            oznameni_bozp_cas="08:15",
            zaver_json=json.dumps({
                "vysledek_prubeh": "Podrobný popis ze závěru SIGMA.",
                "vysledek_hlavni_priciny": "Hlavní příčiny ze závěru TAU.",
                "vysledek_hlavni_zjisteni": "",
                "uzavreni_datum": "2026-03-20",
                "uzavreni_vedouci": "Vedoucí který ve zprávě není",
                "uzavreni_poznamka": "Poznámka k uzavření OMEGA.",
            }),
            ohledani_mista_json=json.dumps({
                "ohledani_popis_mista": "Ohledání místa RHO se neopisuje.",
            }),
            casova_osa_json=json.dumps({
                "chronologie": [{
                    "datum": "2026-03-04",
                    "cas": "07:00",
                    "typ": "Událost",
                    "popis": "Záznam časové osy IOTA.",
                }],
            }),
            dodrzovani_predpisu_json=json.dumps({
                "dodrz_poruseni_predpisu": "Porušení předpisů THETA.",
            }),
            ishikawa_json=json.dumps({
                "causes": [{
                    "description": "Příčina z analýzy XI.",
                    "status": ISHIKAWA_STATUS_POTVRZENO,
                    "cause_level": ISHIKAWA_LEVEL_ZAKLADNI,
                }],
            }),
        )
        recommendation = task_service.create_task(
            title="Vytvořit zjištění k příčině Podcenění rizika",
            description="Z potvrzené kořenové příčiny vytvořit zjištění a navrhnout opatření.",
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
            task_type=TASK_TYPE_INVESTIGATION_ACTION,
            source_check_code="ishikawa.root_no_finding_1",
        )
        user_task = task_service.create_task(
            title="Doplnit zábradlí na plošině",
            due_date=date(2026, 4, 1),
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
        )

        text, content, styles, _ = self._report(investigation)
        cause_start = text.index("Hlavní příčiny") + len("Hlavní příčiny")
        cause_end = text.index("Závěr vyšetřování")
        conclusion_start = cause_end + len("Závěr vyšetřování")
        conclusion_end = text.index("Datum sestavení zprávy")

        self.assertIn("Identifikace mimořádné události", text)
        self.assertNotIn("a vyšetřovacího spisu", text)
        self.assertNotIn("Datum zahájení", text)
        self.assertNotIn("Datum uzavření", text)
        self.assertNotIn("04.03.2026", text)
        self.assertNotIn("20.03.2026", text)
        self.assertIn("Eva Nováková", text)
        self.assertNotIn("LAMBDA", text)
        self.assertNotIn("Oznámení BOZP", text)
        self.assertNotIn("08:15", text)
        self.assertIn("Podrobný popis události", text)
        self.assertIn("Podrobný popis ze závěru SIGMA.", text)
        self.assertNotIn("Průběh vyšetřování, ohledání", text)
        self.assertNotIn("RHO", text)
        self.assertNotIn("Časová osa", text)
        self.assertNotIn("IOTA", text)
        self.assertNotIn("Dodržování předpisů", text)
        self.assertNotIn("THETA", text)
        self.assertNotIn("Analýza příčin", text)
        self.assertNotIn("Příčina z analýzy XI.", text)
        self.assertEqual(text[cause_start:cause_end].strip(), "Hlavní příčiny ze závěru TAU.")
        conclusion = text[conclusion_start:conclusion_end]
        self.assertNotIn("Poznámka k uzavření", conclusion)
        self.assertNotIn("OMEGA", conclusion)
        self.assertNotIn("Vedoucí který ve zprávě není", conclusion)
        self.assertEqual(conclusion.strip(), "Jediné závěrečné shrnutí KAPPA.")
        self.assertIn("Doplnit zábradlí na plošině", text)
        self.assertNotIn(recommendation.title, text)
        self.assertNotIn("Vytvořit zjištění k příčině", text)
        self.assertIn('text:style-name="MUText"', content)
        self.assertIn('fo:margin-top="0.7cm"', styles)
        self.assertIn('style:name="MUText"', styles)
        self.assertIn('style:font-name="Liberation Serif"', styles)
        self.assertEqual(user_task.source_record_id, investigation.id)

    def test_conclusion_chapters_contain_only_their_fields(self) -> None:
        findings_text = (
            "První odstavec zjištění\n"
            "    pokračuje odsazeným řádkem.\n"
            "\n"
            "Druhý odstavec zjištění."
        )
        description = (
            "První odstavec popisu\n"
            "druhý řádek popisu.\n"
            "\n"
            "Druhý odstavec popisu."
        )
        causes = "Jediný odstavec příčin."
        conclusion = "První věta závěru.\n\nDruhý odstavec závěru."
        investigation = self._create(
            title="Jen texty ze závěru",
            short_description="Stručný popis ze spisu se do kapitol nedoplňuje.",
            conclusion=conclusion,
            oznameni_kdo="Oznamovatel ze spisu",
            oznameni_popis="Popis oznámení se do závěrečných kapitol nedoplňuje.",
            zaver_json=json.dumps({
                "vysledek_prubeh": description,
                "vysledek_hlavni_zjisteni": findings_text,
                "vysledek_hlavni_priciny": causes,
                "uzavreni_poznamka": "Poznámka k uzavření se do závěru nedoplňuje.",
            }),
            ishikawa_json=json.dumps({
                "causes": [{
                    "description": "Příčina z analýzy se do kapitoly nedoplňuje.",
                    "status": ISHIKAWA_STATUS_POTVRZENO,
                    "cause_level": ISHIKAWA_LEVEL_ZAKLADNI,
                }],
            }),
        )
        finding = finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            description="Zjištění z evidence se do kapitoly nedoplňuje.",
            reference_label="§ 102",
        )
        task = task_service.create_task(
            title="Úkol z evidence se do zjištění nedoplňuje.",
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation.id,
        )
        before_finding = (
            finding.id,
            finding.description,
            finding.reference_label,
            finding.task_id,
        )

        _text, content, _, _ = self._report(investigation)
        chapters = _narrative_chapters(content)

        self.assertEqual(
            chapters["Podrobný popis události"],
            ["První odstavec popisu\ndruhý řádek popisu.", "Druhý odstavec popisu."],
        )
        self.assertEqual(
            chapters["Hlavní zjištění"],
            [
                "První odstavec zjištění\n    pokračuje odsazeným řádkem.",
                "Druhý odstavec zjištění.",
            ],
        )
        self.assertEqual(chapters["Hlavní příčiny"], ["Jediný odstavec příčin."])
        self.assertEqual(
            chapters["Závěr vyšetřování"],
            ["První věta závěru.", "Druhý odstavec závěru."],
        )
        for title, blocks in chapters.items():
            joined = "\n".join(blocks)
            self.assertNotIn("z evidence", joined, title)
            self.assertNotIn("§ 102", joined, title)
            self.assertNotIn("oznámení", joined.lower(), title)
            self.assertNotIn("Stručný popis", joined, title)
            self.assertNotIn("Poznámka k uzavření", joined, title)
            self.assertNotIn("1. ", joined, title)

        stored_finding = finding_service.get_for_entity(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
        )[0]
        self.assertEqual(
            (stored_finding.id, stored_finding.description, stored_finding.reference_label, stored_finding.task_id),
            before_finding,
        )
        self.assertEqual(task_service.get_task_by_id(task.id).title, task.title)
        self.assertEqual(
            json.loads(mu_investigation_service.get_by_id(investigation.id).zaver_json)[
                "vysledek_hlavni_zjisteni"
            ],
            findings_text,
        )

    def test_empty_conclusion_fields_do_not_invent_chapters(self) -> None:
        investigation = self._create(
            title="Bez závěru",
            short_description="Jen stručný popis.",
            conclusion="",
            zaver_json=json.dumps({
                "vysledek_prubeh": "   ",
                "vysledek_hlavni_priciny": "",
            }),
        )
        text, _, _, _ = self._report(investigation)
        self.assertIn("Jen stručný popis.", text)
        self.assertNotIn("Podrobný popis události", text)
        self.assertNotIn("Hlavní příčiny", text)
        self.assertNotIn("Závěr vyšetřování", text)
        self.assertNotIn("nebylo zjištěno", text.lower())

    def test_cause_status_check_and_report_create_nothing(self) -> None:
        before_tasks = {task.id for task in task_service.get_all_tasks()}
        investigation = self._create(
            title="Příčina bez úkolu",
            status=MU_STATUS_PROBIHA,
            ishikawa_json=json.dumps({"causes": []}),
        )
        self.assertEqual(
            finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id),
            [],
        )
        updated = mu_investigation_service.close_investigation(
            investigation.id,
            title=investigation.title,
            ishikawa_json=json.dumps({
                "causes": [{
                    "id": "pricina-1",
                    "factor": "Podcenění rizika",
                    "description": "Obsluha podcenila riziko pádu.",
                    "status": ISHIKAWA_STATUS_POTVRZENO,
                    "cause_level": ISHIKAWA_LEVEL_ZAKLADNI,
                }],
            }),
            zaver_json=json.dumps({
                "vysledek_prubeh": "Pád ze schodů.",
                "vysledek_hlavni_priciny": "Podcenění rizika pádu.",
                "uzavreni_datum": "2026-03-20",
                "uzavreni_vedouci": "Vedoucí šetření",
            }),
            conclusion="Šetření je uzavřeno.",
        )
        self.assertEqual(updated.status, MU_STATUS_DOKONCENO)

        results = run_investigation_checks({
            "investigation_id": investigation.id,
            "status": updated.status,
            "conclusion": updated.conclusion,
            "zaver": json.loads(updated.zaver_json),
            "causes": json.loads(updated.ishikawa_json)["causes"],
            "findings": [],
            "oznameni": {},
            "zajisteni": {},
            "svedci": {},
            "casova_osa": {},
        })
        root = next(
            item for item in results
            if item.suggested_task_title == "Vytvořit zjištění k příčině Podcenění rizika"
        )
        self.assertTrue(root.has_suggested_action())
        self.assertFalse(root.can_create_task)
        self.assertTrue(all(not item.can_create_task for item in results))

        check = MuInvestigationCheckDialog(
            snapshot={
                "investigation_id": investigation.id,
                "status": updated.status,
                "conclusion": updated.conclusion,
                "zaver": json.loads(updated.zaver_json),
                "causes": json.loads(updated.ishikawa_json)["causes"],
                "findings": [],
            },
            investigation_id=investigation.id,
        )
        try:
            labels = [button.text() for button in check.findChildren(QPushButton)]
            self.assertNotIn("Vytvořit vyšetřovací úkon", labels)
            self.assertFalse(hasattr(check, "_create_action_btn"))
        finally:
            check.close()
            check.deleteLater()

        self._report(updated)
        self.assertEqual(
            {task.id for task in task_service.get_all_tasks()},
            before_tasks,
        )
        self.assertEqual(
            finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id),
            [],
        )

        finding = finding_service.create(
            ENTITY_MU_INVESTIGATION,
            investigation.id,
            description="Chybí zábradlí.",
            reference_label="Ruční",
        )
        task = finding_task_service.create_task_from_finding(finding.id)
        self.assertTrue(task.title)
        reloaded = finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation.id)
        self.assertEqual(len(reloaded), 1)
        self.assertEqual(reloaded[0].task_id, task.id)
        text, _, _, _ = self._report(investigation)
        self.assertIn("Chybí zábradlí.", text)
        self.assertIn(task.title, text)
