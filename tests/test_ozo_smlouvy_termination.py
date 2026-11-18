"""Ukončení smlouvy OZO: model, stav a migrace beze změny starých řádků."""

from __future__ import annotations

import importlib
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp())


def _seed_legacy_contracts(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path)
    try:
        connection.execute(
            """
            CREATE TABLE ozo_contracts (
                id INTEGER PRIMARY KEY,
                employer_name VARCHAR(250) NOT NULL,
                ico VARCHAR(20) DEFAULT '',
                address VARCHAR(300) DEFAULT '',
                contact_person VARCHAR(150) DEFAULT '',
                phone VARCHAR(50) DEFAULT '',
                email VARCHAR(150) DEFAULT '',
                contract_number VARCHAR(100) DEFAULT '',
                signed_on DATE,
                valid_from DATE NOT NULL,
                valid_to DATE,
                indefinite BOOLEAN NOT NULL DEFAULT 0,
                notify_before_value INTEGER NOT NULL DEFAULT 30,
                notify_before_unit VARCHAR(20) NOT NULL DEFAULT 'days',
                services_scope TEXT DEFAULT '',
                note TEXT DEFAULT '',
                active BOOLEAN NOT NULL DEFAULT 1,
                created_at DATETIME,
                updated_at DATETIME
            )
            """
        )
        connection.execute(
            """
            INSERT INTO ozo_contracts (
                employer_name, ico, valid_from, valid_to, indefinite, active
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Stará určitá", "11111111", "2020-01-01", "2024-12-31", 0, 1),
        )
        connection.execute(
            """
            INSERT INTO ozo_contracts (
                employer_name, ico, valid_from, valid_to, indefinite, active
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Stará neurčitá", "22222222", "2018-05-01", None, 1, 1),
        )
        connection.commit()
    finally:
        connection.close()


with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)
    _seed_legacy_contracts(storage_module.storage_service.database_path)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.smlouvy_ozo.constants import (
        STATUS_ACTIVE,
        STATUS_ENDING,
        STATUS_EXPIRED,
        STATUS_INACTIVE,
        STATUS_TERMINATED,
        status_label,
    )
    from moduly.smlouvy_ozo.sluzby.ozo_contract_service import (
        OzoContractValidationError,
        ozo_contract_service,
    )


class OzoContractTerminationTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        with patch.object(Path, "home", return_value=_TMP):
            importlib.reload(storage_module)
            storage_module.storage_service.ensure_structure()
            importlib.reload(session_module)

    def _legacy(self, employer_name: str):
        rows = [
            contract
            for contract in ozo_contract_service.get_all()
            if contract.employer_name == employer_name
        ]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_migration_keeps_old_contracts_unterminated(self) -> None:
        definite = self._legacy("Stará určitá")
        indefinite = self._legacy("Stará neurčitá")

        self.assertEqual(definite.valid_to, date(2024, 12, 31))
        self.assertFalse(definite.indefinite)
        self.assertIsNone(definite.terminated_on)
        self.assertEqual(definite.termination_reason, "")
        self.assertTrue(definite.active)
        self.assertEqual(
            ozo_contract_service.status_for(definite, today=date(2026, 11, 18)),
            STATUS_EXPIRED,
        )

        self.assertIsNone(indefinite.valid_to)
        self.assertTrue(indefinite.indefinite)
        self.assertIsNone(indefinite.terminated_on)
        self.assertEqual(indefinite.termination_reason, "")
        self.assertEqual(
            ozo_contract_service.status_for(indefinite, today=date(2026, 11, 18)),
            STATUS_ACTIVE,
        )

    def test_termination_columns_are_not_added_twice(self) -> None:
        from core.database.database_initializer import (
            _ensure_ozo_contract_termination_columns,
            _table_columns,
        )

        _ensure_ozo_contract_termination_columns()
        columns = _table_columns("ozo_contracts")
        self.assertIn("terminated_on", columns)
        self.assertIn("termination_reason", columns)
        definite = self._legacy("Stará určitá")
        self.assertEqual(definite.valid_to, date(2024, 12, 31))
        self.assertFalse(definite.indefinite)
        self.assertIsNone(definite.terminated_on)

    def test_date_and_reason_are_required_together(self) -> None:
        with self.assertRaises(OzoContractValidationError):
            ozo_contract_service.create(
                employer_name="Jen datum",
                ico="33333333",
                valid_from=date(2026, 1, 1),
                indefinite=True,
                terminated_on=date(2026, 6, 1),
            )
        with self.assertRaises(OzoContractValidationError):
            ozo_contract_service.create(
                employer_name="Jen důvod",
                ico="44444444",
                valid_from=date(2026, 1, 1),
                indefinite=True,
                termination_reason="Dohoda",
            )
        with self.assertRaises(OzoContractValidationError):
            ozo_contract_service.create(
                employer_name="Prázdný důvod",
                ico="45454545",
                valid_from=date(2026, 1, 1),
                indefinite=True,
                terminated_on=date(2026, 6, 1),
                termination_reason="   ",
            )
        self.assertFalse(
            any(
                contract.employer_name in {"Jen datum", "Jen důvod", "Prázdný důvod"}
                for contract in ozo_contract_service.get_all()
            )
        )

    def test_indefinite_contract_can_be_terminated_without_changing_term(self) -> None:
        contract = ozo_contract_service.create(
            employer_name="Neurčitá ukončená",
            ico="55555555",
            valid_from=date(2024, 1, 1),
            indefinite=True,
            valid_to=date(2099, 1, 1),
            terminated_on=date(2026, 3, 1),
            termination_reason="Dohoda",
        )
        self.assertTrue(contract.indefinite)
        self.assertIsNone(contract.valid_to)
        self.assertTrue(contract.active)
        self.assertEqual(contract.terminated_on, date(2026, 3, 1))
        self.assertEqual(contract.termination_reason, "Dohoda")
        self.assertEqual(
            ozo_contract_service.status_for(contract, today=date(2026, 3, 1)),
            STATUS_TERMINATED,
        )
        self.assertEqual(status_label(STATUS_TERMINATED), "Ukončená")
        self.assertEqual(
            ozo_contract_service.status_for(contract, today=date(2026, 2, 28)),
            STATUS_ACTIVE,
        )

    def test_future_termination_keeps_original_status(self) -> None:
        contract = ozo_contract_service.create(
            employer_name="Budoucí konec",
            ico="66666666",
            valid_from=date(2026, 1, 1),
            valid_to=date(2026, 6, 30),
            indefinite=False,
            notify_before_value=30,
            terminated_on=date(2026, 8, 1),
            termination_reason="Výpověď",
        )
        self.assertEqual(contract.valid_to, date(2026, 6, 30))
        self.assertFalse(contract.indefinite)
        self.assertEqual(
            ozo_contract_service.status_for(contract, today=date(2026, 6, 15)),
            STATUS_ENDING,
        )
        self.assertEqual(
            ozo_contract_service.status_for(contract, today=date(2026, 7, 1)),
            STATUS_EXPIRED,
        )
        self.assertEqual(
            ozo_contract_service.status_for(contract, today=date(2026, 8, 1)),
            STATUS_TERMINATED,
        )

    def test_archive_flag_stays_independent(self) -> None:
        contract = ozo_contract_service.create(
            employer_name="Archiv i ukončení",
            ico="77777777",
            valid_from=date(2024, 1, 1),
            indefinite=True,
            terminated_on=date(2025, 1, 1),
            termination_reason="Ukončeno a poté archivováno",
        )
        archived = ozo_contract_service.deactivate(contract.id)
        self.assertFalse(archived.active)
        self.assertTrue(archived.indefinite)
        self.assertIsNone(archived.valid_to)
        self.assertEqual(archived.terminated_on, date(2025, 1, 1))
        self.assertEqual(
            ozo_contract_service.status_for(archived, today=date(2026, 1, 1)),
            STATUS_INACTIVE,
        )
