"""Administrativní uzavření pracovního úrazu už nemá ovládání ani vliv na povinnosti."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-admin-closure-removed-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.search.providers.accident_search_provider import AccidentSearchProvider
    from core.shared.constants import ENTITY_ACCIDENT
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_export_context_service import (
        accident_export_context_service,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        obligation_rows_for_summary,
        obligations_summary_state,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
        is_accident_reporting_task_title,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.sluzby.zaverecna_zprava_service import zaverecna_zprava_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.ukoly.modely.task import Task
    from moduly.ukoly.sluzby.task_service import task_service
    from moduly.vysetrovani_mu.constants import (
        MU_STATUS_DOKONCENO,
        MU_STATUS_ODLOZENO,
        MU_STATUS_PROBIHA,
        SOURCE_TYPE_ACCIDENT,
    )
    from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation
    from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
        mu_investigation_service,
    )


KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_CLOSURE_KEYS = ("admin_pripad_uzavren", "admin_ukonceni")


class AccidentAdminClosureRemovedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        from core.database.session import get_session

        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(MuInvestigation))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()

    def test_dialog_nema_ovladani_uzavreni(self) -> None:
        accident = self._create()
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        try:
            labels = [widget.text() for widget in dialog.findChildren(QLabel)]
            self.assertFalse(any(text.startswith("Datum uzavření") for text in labels))
            self.assertFalse(any(text.startswith("Případ uzavřen") for text in labels))
            self.assertFalse(hasattr(dialog, "admin_pripad_uzavren"))
            self.assertFalse(hasattr(dialog, "admin_ukonceni"))
            dialog._init_kontrola_souladu_widgets()
            self.assertGreaterEqual(
                dialog.soulad_stanovisko_bozp.findText("Nelze zatím uzavřít"),
                0,
            )
        finally:
            dialog.close()

    def test_bezne_ulozeni_urazu_zachova_closed(self) -> None:
        accident = self._create()
        marked = accident_service.update_accident(accident.id, closed=True)
        assert marked is not None
        self.assertTrue(marked.closed)
        saved = accident_service.update_accident(accident.id, poznamka="Doplněná poznámka")
        assert saved is not None
        self.assertTrue(saved.closed)
        self.assertEqual(saved.poznamka, "Doplněná poznámka")

    def test_ulozeni_setreni_zachova_historicke_klice_a_closed(self) -> None:
        accident = self._create()
        accident_service.update_accident(accident.id, closed=True)
        self._store(
            accident.id,
            {
                "admin_pripad_uzavren": "ANO",
                "admin_ukonceni": "2026-03-25",
            },
        )
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        try:
            admin = dialog._administrativa_save_data()
            carried = dialog._historicke_uzavreni()
            self.assertEqual(admin["admin_pripad_uzavren"], "ANO")
            self.assertEqual(admin["admin_ukonceni"], "2026-03-25")
            self.assertEqual(carried["admin_pripad_uzavren"], "ANO")
            self.assertEqual(carried["admin_ukonceni"], "2026-03-25")
            dialog.admin_duvod_pozde.setText("upřesnění zahájení")
            dialog._save_administrativa()
        finally:
            dialog.close()

        stored = self._saved(accident.id)
        self.assertEqual(stored.get("admin_pripad_uzavren"), "ANO")
        self.assertEqual(stored.get("admin_ukonceni"), "2026-03-25")
        self.assertEqual(stored.get("admin_duvod_pozde"), "upřesnění zahájení")
        reloaded = accident_service.get_by_id(accident.id)
        assert reloaded is not None
        self.assertTrue(reloaded.closed)

    def test_novy_uraz_historicke_klice_nezaklada(self) -> None:
        accident = self._create()
        before = self._saved(accident.id)
        self.assertNotIn("admin_pripad_uzavren", before)
        self.assertNotIn("admin_ukonceni", before)
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        try:
            prepared = dialog._administrativa_save_data()
            self.assertNotIn("admin_pripad_uzavren", prepared)
            self.assertNotIn("admin_ukonceni", prepared)
            self.assertEqual(dialog._historicke_uzavreni(), {})
            dialog.admin_duvod_pozde.setText("první uložení")
            dialog._save_administrativa()
        finally:
            dialog.close()
        stored = self._saved(accident.id)
        for key in _CLOSURE_KEYS:
            self.assertNotIn(key, stored)
        reloaded = accident_service.get_by_id(accident.id)
        assert reloaded is not None
        self.assertFalse(reloaded.closed)

    def test_historicky_uzavreny_uraz_dale_sleduje_nesplnene_povinnosti(self) -> None:
        accident = self._create()
        accident_service.update_accident(accident.id, closed=True)
        self._store(
            accident.id,
            {"admin_pripad_uzavren": "ANO", "admin_ukonceni": "2026-04-10"},
        )
        fresh = accident_service.get_by_id(accident.id)
        assert fresh is not None
        saved = self._saved(fresh.id)
        rows = obligation_rows_for_summary(fresh, saved)
        state = obligations_summary_state(
            fresh,
            rows,
            date(2026, 6, 1),
            saved_data=saved,
        )
        self.assertNotEqual(state, "done")
        self.assertIn(state, ("waiting", "overdue"))

        dialog = SetreniDialog(accident=fresh)
        try:
            dialog._save_administrativa()
            first = self._reporting_task_ids(fresh.id)
            self.assertGreaterEqual(len(first), 1)
            self.assertTrue(
                any(not task.completed and not task.canceled for task in self._reporting_tasks(fresh.id))
            )
            dialog.admin_duvod_pozde.setText("další uložení")
            dialog._save_administrativa()
            self.assertEqual(self._reporting_task_ids(fresh.id), first)
        finally:
            dialog.close()
        self.assertTrue(accident_service.get_by_id(fresh.id).closed)

    def test_vyhledavani_nevypisuje_administrativni_stav(self) -> None:
        closed = self._create(jmeno_prijmeni="Klára Horáková")
        accident_service.update_accident(closed.id, closed=True)
        open_case = self._create(jmeno_prijmeni="Petr Svoboda")
        provider = AccidentSearchProvider()

        closed_match = next(
            item for item in provider.search("horáková", limit=10) if item.entity_id == closed.id
        )
        open_match = next(
            item
            for item in provider.search("svoboda", limit=10)
            if item.entity_id == open_case.id
        )
        for match in (closed_match, open_match):
            self.assertNotIn("Uzavřeno", match.subtitle)
            self.assertNotIn("Rozpracováno", match.subtitle)
            self.assertNotIn("status", match.metadata)
        kept = accident_service.get_by_id(closed.id)
        assert kept is not None
        self.assertEqual(kept.status, "Uzavřeno")

    def test_datum_ukonceni_jen_z_dokonceneho_spisu_mu(self) -> None:
        finished = self._create(jmeno_prijmeni="Hotový spis")
        self._store(finished.id, {"admin_ukonceni": "2020-01-01"})
        self._close_mu(finished.id, "2026-04-16")
        self.assertEqual(self._datum_ukonceni(finished.id), "16.04.2026")

        running = self._create(jmeno_prijmeni="Probíhající spis")
        self._store(running.id, {"admin_ukonceni": "2026-05-01"})
        self._mu(running.id, MU_STATUS_PROBIHA)
        self.assertEqual(self._datum_ukonceni(running.id), "")

        postponed = self._create(jmeno_prijmeni="Odložený spis")
        self._store(postponed.id, {"admin_ukonceni": "2026-05-02"})
        self._mu(postponed.id, MU_STATUS_ODLOZENO)
        self.assertEqual(self._datum_ukonceni(postponed.id), "")

        without = self._create(jmeno_prijmeni="Bez spisu")
        self._store(without.id, {"admin_ukonceni": "2026-05-03", "admin_pripad_uzavren": "ANO"})
        self.assertEqual(self._datum_ukonceni(without.id), "")

    def _create(self, **overrides):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "druh_urazu": KIND_OVER_3,
            "accident_date": date(2026, 4, 1),
            "popis_urazoveho_deje": "Pád",
            "dpn_od": date(2026, 4, 1),
        }
        data.update(overrides)
        return accident_service.create_accident(**data)

    def _saved(self, accident_id: int) -> dict:
        investigation = investigation_service.get_or_create(accident_id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        if not str(raw).strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}

    def _store(self, accident_id: int, payload: dict) -> None:
        current = self._saved(accident_id)
        current.update(payload)
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(current, ensure_ascii=False),
        )

    def _reporting_tasks(self, accident_id: int):
        return [
            task
            for task in task_service.list_by_source(ENTITY_ACCIDENT, accident_id)
            if is_accident_reporting_task_title(task.title or "")
        ]

    def _reporting_task_ids(self, accident_id: int) -> list[int]:
        return sorted(task.id for task in self._reporting_tasks(accident_id))

    def _mu(self, accident_id: int, status: str):
        return mu_investigation_service.create_investigation(
            title="Šetření",
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident_id,
            started_at=date(2026, 4, 2),
            status=status,
        )

    def _close_mu(self, accident_id: int, closed_on: str):
        investigation = self._mu(accident_id, MU_STATUS_PROBIHA)
        return mu_investigation_service.close_investigation(
            investigation.id,
            title=investigation.title,
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident_id,
            conclusion="Závěrečné shrnutí šetření.",
            zaver_json=json.dumps(
                {"uzavreni_datum": closed_on, "uzavreni_vedouci": "Eva Nováková"},
                ensure_ascii=False,
            ),
        )

    def _datum_ukonceni(self, accident_id: int) -> str:
        accident = accident_service.get_by_id(accident_id)
        context = accident_export_context_service.build(accident)
        values = zaverecna_zprava_service._placeholder_values(
            accident,
            context,
            context.merged_data(),
        )
        return values["datum_ukonceni"]
