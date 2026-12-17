"""Uzavření spisu MU nemění historické administrativní uzavření úrazu."""

from __future__ import annotations

import importlib
import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from moduly.vysetrovani_mu.constants import SOURCE_TYPE_ACCIDENT


class AccidentMuClosureSeparationTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-mu-closure-1-"))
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
        from moduly.kniha_urazu.sluzby.accident_service import accident_service
        from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
        from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
            mu_investigation_service,
        )

        self.accidents = accident_service
        self.investigations = investigation_service
        self.mu = mu_investigation_service

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_uzavreni_a_znovuotevreni_spisu_nemeni_uraz(self) -> None:
        from moduly.vysetrovani_mu.constants import (
            MU_STATUS_DOKONCENO,
            MU_STATUS_ODLOZENO,
            MU_STATUS_PROBIHA,
        )

        accident = self.accidents.create_accident(
            jmeno_prijmeni="Jan Novák",
            druh_urazu="závažný pracovní úraz",
            accident_date=date(2026, 4, 1),
            popis_urazoveho_deje="Pád",
        )
        stored = self.accidents.update_accident(accident.id, closed=True)
        assert stored is not None
        self._write_closure(stored.id, "ANO", "2026-04-20")

        investigation = self.mu.create_investigation(
            title="Šetření pádu",
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=stored.id,
            started_at=date(2026, 4, 2),
            status=MU_STATUS_PROBIHA,
        )
        postponed = self.mu.update_investigation(
            investigation.id,
            title="Šetření pádu",
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=stored.id,
            started_at=date(2026, 4, 2),
            status=MU_STATUS_ODLOZENO,
        )
        assert postponed is not None
        self.assertEqual(postponed.status, MU_STATUS_ODLOZENO)
        self._assert_unchanged(stored.id)

        closed = self.mu.close_investigation(
            postponed.id,
            title=postponed.title,
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=stored.id,
            conclusion="Závěrečné shrnutí šetření.",
            zaver_json=json.dumps(
                {
                    "uzavreni_datum": "2026-04-16",
                    "uzavreni_vedouci": "Eva Nováková",
                },
                ensure_ascii=False,
            ),
        )
        self.assertEqual(closed.status, MU_STATUS_DOKONCENO)
        self._assert_unchanged(stored.id)

        reopened = self.mu.reopen_investigation(closed.id)
        self.assertEqual(reopened.status, MU_STATUS_PROBIHA)
        self._assert_unchanged(stored.id)
        again = self.mu.get_by_id(closed.id)
        assert again is not None
        self.assertEqual(again.status, MU_STATUS_PROBIHA)

    def _write_closure(self, accident_id: int, choice: str, closed_on: str) -> None:
        current = self._saved(accident_id)
        current["admin_pripad_uzavren"] = choice
        current["admin_ukonceni"] = closed_on
        self.investigations.save_zajisteni_dukazu(
            accident_id,
            json.dumps(current, ensure_ascii=False),
        )

    def _saved(self, accident_id: int) -> dict:
        investigation = self.investigations.get_or_create(accident_id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        if not str(raw).strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}

    def _assert_unchanged(self, accident_id: int) -> None:
        accident = self.accidents.get_by_id(accident_id)
        assert accident is not None
        self.assertTrue(accident.closed)
        saved = self._saved(accident_id)
        self.assertEqual(saved.get("admin_pripad_uzavren"), "ANO")
        self.assertEqual(saved.get("admin_ukonceni"), "2026-04-20")
