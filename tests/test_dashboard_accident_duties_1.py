"""Panel nevyřízených povinností Knihy úrazů na pracovní ploše.

Bere hotová upozornění. Ruční úkol vynechá. Termín barví jako Nadcházející,
položku bez data oranžově a bez označení po termínu.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.dashboard.attention_item import (
    ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
    ITEM_TYPE_MEETING,
    ITEM_TYPE_TASK,
    AttentionItem,
)
from core.dashboard.widget_accident_duties import (
    NAZEV_PANELU,
    TEXT_BEZ_TERMINU,
    TEXT_PRAZDNY,
    AccidentDutiesWidget,
    barva_terminu_povinnosti,
    polozky_bez_nevyizenych_povinnosti_urazu,
    polozky_nevyizenych_povinnosti_urazu,
    text_terminu_povinnosti,
)
from core.shared.constants import ENTITY_ACCIDENT
from core.theme.status_colors import STATUS_DONE_TEXT
from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
    ohlaseni_task_title,
)
from moduly.kniha_urazu.sluzby.accident_service import verify_accident_kind_task_title

KIND = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
DNES = date(2026, 6, 15)


def _polozka(**kwargs) -> AttentionItem:
    data = {
        "item_type": ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
        "source_id": 1,
        "title": "ČSSZ / ÚSSZ – nemocenské pojištění",
        "date": None,
        "subtitle": "Kniha úrazů",
        "status": "",
    }
    data.update(kwargs)
    return AttentionItem(**data)


def _ukol(task_id: int, title: str, accident_id: int, *, source: str = ENTITY_ACCIDENT):
    return SimpleNamespace(
        id=task_id,
        title=title,
        source_module=source,
        source_record_id=accident_id,
        completed=False,
        canceled=False,
    )


class FiltrPovinnostiUrazuTests(unittest.TestCase):
    def test_automaticka_upozorneni_a_ukoly_rucni_ne(self) -> None:
        nemocenske = _polozka(source_id=7)
        schuzka = _polozka(
            item_type=ITEM_TYPE_MEETING,
            source_id=3,
            title="Porada",
            date=DNES,
            subtitle="Porada",
        )
        hlaseni = _polozka(
            item_type=ITEM_TYPE_TASK,
            source_id=11,
            title=ohlaseni_task_title("1/2026"),
            date=date(2026, 1, 10),
            subtitle="Úraz",
        )
        druh = _polozka(
            item_type=ITEM_TYPE_TASK,
            source_id=12,
            title=verify_accident_kind_task_title("1/2026"),
            date=date(2026, 1, 6),
            subtitle="Úraz",
        )
        rucni = _polozka(
            item_type=ITEM_TYPE_TASK,
            source_id=13,
            title="Ruční kontrola zábradlí",
            date=DNES,
            subtitle="Úraz",
        )
        cizi_nazev = _polozka(
            item_type=ITEM_TYPE_TASK,
            source_id=14,
            title=ohlaseni_task_title("1/2026"),
            date=DNES,
            subtitle="Ruční",
        )
        ukoly = {
            11: _ukol(11, hlaseni.title, 7),
            12: _ukol(12, druh.title, 7),
            13: _ukol(13, rucni.title, 7),
            14: _ukol(14, cizi_nazev.title, 7, source="manual"),
        }
        polozky = [nemocenske, schuzka, hlaseni, druh, rucni, cizi_nazev]
        vybrane = polozky_nevyizenych_povinnosti_urazu(
            polozky,
            ukoly=ukoly,
        )
        self.assertEqual(vybrane, [nemocenske, hlaseni, druh])
        self.assertEqual(
            polozky_bez_nevyizenych_povinnosti_urazu(polozky, ukoly=ukoly),
            [schuzka, rucni, cizi_nazev],
        )

    def test_bez_terminu_je_oranzove_a_neni_po_terminu(self) -> None:
        bez = _polozka()
        prosly = _polozka(
            item_type=ITEM_TYPE_TASK,
            source_id=11,
            title=ohlaseni_task_title("1/2026"),
            date=date(2026, 1, 2),
            subtitle="Úraz",
        )
        self.assertEqual(text_terminu_povinnosti(bez, DNES), TEXT_BEZ_TERMINU)
        self.assertNotIn("Po termínu", text_terminu_povinnosti(bez, DNES))
        self.assertEqual(
            barva_terminu_povinnosti(bez, DNES),
            QColor("#f0a000"),
        )
        self.assertIn("Po termínu", text_terminu_povinnosti(prosly, DNES))
        self.assertEqual(barva_terminu_povinnosti(prosly, DNES), QColor("#d93025"))
        budouci = _polozka(date=DNES + timedelta(days=30), source_id=8, title="Později")
        self.assertEqual(barva_terminu_povinnosti(budouci, DNES), QColor("#1a73e8"))
        self.assertNotIn("Po termínu", text_terminu_povinnosti(budouci, DNES))


class PanelPovinnostiUrazuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_prazdny_stav_je_zeleny_a_pocet_je_nula(self) -> None:
        with patch(
            "core.dashboard.widget_accident_duties.get_attention_items",
            return_value=[],
        ):
            panel = AccidentDutiesWidget()
        self.assertEqual(panel.title_label.text(), f"{NAZEV_PANELU} (0)")
        self.assertEqual(panel.empty_label.text(), TEXT_PRAZDNY)
        self.assertIn(STATUS_DONE_TEXT, panel.empty_label.styleSheet())
        self.assertFalse(panel.empty_label.isHidden())
        self.assertTrue(panel.table.isHidden())
        self.assertFalse(panel.open_button.isEnabled())

    def test_otevreni_upozorneni_a_ukolu_vede_do_urazu(self) -> None:
        nemocenske = _polozka(source_id=7, title="Podklady k úrazu 7")
        hlaseni = _polozka(
            item_type=ITEM_TYPE_TASK,
            source_id=11,
            title=ohlaseni_task_title("1/2026"),
            date=date(2026, 1, 2),
            subtitle="Úraz",
        )
        ukol = _ukol(11, hlaseni.title, 7)
        opened_attention = []
        opened_accidents = []
        with patch(
            "core.dashboard.widget_accident_duties.get_attention_items",
            return_value=[nemocenske, hlaseni],
        ), patch(
            "core.dashboard.widget_accident_duties.task_service.get_tasks_by_ids",
            return_value=[ukol],
        ), patch(
            "core.dashboard.widget_accident_duties.task_service.get_task_by_id",
            return_value=ukol,
        ):
            panel = AccidentDutiesWidget(
                open_attention_callback=opened_attention.append,
                open_accident_callback=opened_accidents.append,
            )
            self.assertEqual(panel.title_label.text(), f"{NAZEV_PANELU} (2)")
            self.assertTrue(panel.empty_label.isHidden())
            self._open_title(panel, "Podklady k úrazu 7")
            self.assertEqual(opened_attention, [nemocenske])
            self.assertEqual(opened_accidents, [])
            self._open_title(panel, hlaseni.title)
            self.assertEqual(opened_accidents, [7])
            self.assertEqual(opened_attention, [nemocenske])
            due = self._due_text(panel, "Podklady k úrazu 7")
            self.assertEqual(due.text(), TEXT_BEZ_TERMINU)
            self.assertNotIn("Po termínu", due.text())
            self.assertEqual(due.foreground().color(), QColor("#f0a000"))
            prosly = self._due_text(panel, hlaseni.title)
            self.assertIn("Po termínu", prosly.text())
            self.assertEqual(prosly.foreground().color(), QColor("#d93025"))

    def _open_title(self, panel: AccidentDutiesWidget, title: str) -> None:
        for row in range(panel.table.rowCount()):
            cell = panel.table.item(row, 2)
            if cell is not None and cell.text() == title:
                panel.table.selectRow(row)
                panel.open_button.click()
                return
        self.fail(title)

    def _due_text(self, panel: AccidentDutiesWidget, title: str):
        for row in range(panel.table.rowCount()):
            cell = panel.table.item(row, 2)
            if cell is not None and cell.text() == title:
                return panel.table.item(row, 1)
        self.fail(title)
        return None


class PanelPovinnostiUrazuDatabazeTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="dashboard-accident-duties-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.session = session_module
        from core.database.database_initializer import initialize_database

        initialize_database()
        from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
            migrovat_odeslani_nemocenskeho,
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service
        from moduly.ukoly.sluzby.task_service import task_service

        self.accidents = accident_service
        self.tasks = task_service
        self.migruj = migrovat_odeslani_nemocenskeho

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_kolekce_plochy_zachova_nadchazejici_a_vynecha_rucni_ukol(self) -> None:
        from core.dashboard.widget_upcoming_tasks import UpcomingTasksWidget
        from moduly.agenda.sluzby.agenda_service import get_agenda_items

        accident = self.accidents.create_accident(
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 1),
            druh_urazu=KIND,
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 20),
        )
        self.migruj()
        rucni = "Ruční kontrola zábradlí po úrazu"
        self.tasks.create_task(
            title=rucni,
            due_date=date(2026, 6, 20),
            source_module=ENTITY_ACCIDENT,
            source_record_id=accident.id,
            requires_verification=False,
        )
        opened = []
        panel = AccidentDutiesWidget(open_attention_callback=opened.append)
        nazvy = self._nazvy(panel)
        self.assertTrue(any("nemocenské pojištění" in nazev for nazev in nazvy))
        self.assertNotIn(rucni, nazvy)
        self.assertEqual(
            panel.title_label.text(),
            f"{NAZEV_PANELU} ({panel.table.rowCount()})",
        )
        bez = self._due(panel, "nemocenské pojištění")
        self.assertEqual(bez.text(), TEXT_BEZ_TERMINU)
        self.assertNotIn("Po termínu", bez.text())
        self.assertEqual(bez.foreground().color(), QColor("#f0a000"))

        upcoming = UpcomingTasksWidget()
        self.assertIn(rucni, self._nazvy(upcoming))
        agenda = [item.title for item in get_agenda_items(today=date(2026, 6, 20))]
        self.assertIn(rucni, agenda)

        self._open_containing(panel, "nemocenské pojištění")
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0].source_id, accident.id)

    def test_prepinani_panelu_presune_polozky_a_agenda_zustane(self) -> None:
        from core.dashboard.viditelnost_panelu import vychozi_viditelnost_panelu
        from moduly.agenda.sluzby.agenda_service import get_agenda_items
        from moduly.dashboard.ui.dashboard_page import DashboardPage

        accident = self.accidents.create_accident(
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 1),
            druh_urazu=KIND,
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 20),
        )
        self.migruj()
        rucni = "Ruční kontrola zábradlí po úrazu"
        self.tasks.create_task(
            title=rucni,
            due_date=date(2026, 6, 20),
            source_module=ENTITY_ACCIDENT,
            source_record_id=accident.id,
            requires_verification=False,
        )
        page = DashboardPage()
        page.resize(1280, 800)
        page.show()
        self.app.processEvents()
        page.refresh()
        self.app.processEvents()
        page.refresh()
        self.app.processEvents()
        self.assertFalse(page.accident_duties.isHidden())
        self.assertTrue(page.upcoming._vynechat_povinnosti_urazu)
        povinnosti = self._identity_tabulky(page.accident_duties.table)
        self.assertTrue(povinnosti)
        self.assertFalse(
            set(povinnosti) & set(self._identity_tabulky(page.upcoming.table))
        )
        self.assertFalse(
            set(self._nazvy(page.accident_duties)) & set(self._nazvy(page.upcoming))
        )
        self.assertIn(rucni, self._nazvy(page.upcoming))
        self.assertNotIn(rucni, self._nazvy(page.accident_duties))

        def agenda():
            return [
                (item.item_type, item.source_id, item.title)
                for item in get_agenda_items()
            ]

        agenda_pred = agenda()
        self.assertIn(rucni, [title for _typ, _zdroj, title in agenda_pred])
        pripominky = page.today.content.text()
        volba = vychozi_viditelnost_panelu()
        for _ in range(2):
            volba["povinnosti_urazu"] = False
            page._pouzit_viditelnost_panelu(volba)
            self.assertTrue(page.accident_duties.isHidden())
            self.assertTrue(
                set(povinnosti) <= set(self._identity_tabulky(page.upcoming.table))
            )
            self.assertIn(rucni, self._nazvy(page.upcoming))
            self.assertEqual(agenda(), agenda_pred)
            self.assertEqual(page.today.content.text(), pripominky)

            volba["povinnosti_urazu"] = True
            page._pouzit_viditelnost_panelu(volba)
            self.assertFalse(page.accident_duties.isHidden())
            self.assertFalse(
                set(povinnosti) & set(self._identity_tabulky(page.upcoming.table))
            )
            self.assertIn(rucni, self._nazvy(page.upcoming))
            self.assertEqual(agenda(), agenda_pred)
            self.assertEqual(page.today.content.text(), pripominky)
        page.deleteLater()
        self.app.processEvents()

    def _identity_tabulky(self, table) -> list[tuple]:
        from PySide6.QtCore import Qt

        from core.dashboard.attention_item import AttentionItem, attention_item_identity

        nalezene = []
        for row in range(table.rowCount()):
            cell = table.item(row, 0)
            if cell is None:
                continue
            payload = cell.data(Qt.ItemDataRole.UserRole)
            if isinstance(payload, AttentionItem):
                nalezene.append(attention_item_identity(payload))
        return nalezene

    def _nazvy(self, panel) -> list[str]:
        return [
            panel.table.item(row, 2).text()
            for row in range(panel.table.rowCount())
            if panel.table.item(row, 2) is not None
        ]

    def _due(self, panel, fragment: str):
        for row in range(panel.table.rowCount()):
            title = panel.table.item(row, 2)
            if title is not None and fragment in title.text():
                return panel.table.item(row, 1)
        self.fail(fragment)
        return None

    def _open_containing(self, panel, fragment: str) -> None:
        for row in range(panel.table.rowCount()):
            title = panel.table.item(row, 2)
            if title is not None and fragment in title.text():
                panel.table.selectRow(row)
                panel.open_button.click()
                return
        self.fail(fragment)


if __name__ == "__main__":
    unittest.main()
