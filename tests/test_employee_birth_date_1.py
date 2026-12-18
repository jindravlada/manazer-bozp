"""Datum narození zaměstnance a jeho jednorázové převzetí do knihy úrazů.

Ostrá databáze se neotevírá. Našeptávač jen kopíruje údaj v okamžiku výběru.
"""

from __future__ import annotations

import importlib
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class EmployeeBirthDateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="employee-birth-date-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.storage = storage_module.storage_service
        from core.database.database_initializer import initialize_database

        initialize_database()
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance() or QApplication([])

    def tearDown(self) -> None:
        self._home_patch.stop()

    def test_sloupec_je_volitelny_a_u_stavajicich_zustava_prazdny(self) -> None:
        from core.database.database_initializer import (
            _ensure_thp_worker_birth_date,
            initialize_database,
        )
        from moduly.nastaveni.sluzby.employee_central_413_schema_migration import (
            needs_employee_central_413_schema,
        )
        from moduly.nastaveni.sluzby.settings_service import settings_service

        info = self._column("birth_date")
        self.assertIsNotNone(info)
        self.assertEqual(info["notnull"], 0)
        self.assertFalse(needs_employee_central_413_schema(self.storage.database_path))

        worker = settings_service.save_worker(first_name="Eva", last_name="Stará")
        self.assertIsNone(worker.birth_date)
        self.assertIsNone(self._stored_date(worker.id))

        initialize_database()
        self.assertIsNone(self._stored_date(worker.id))

        self._rename_column()
        _ensure_thp_worker_birth_date()
        _ensure_thp_worker_birth_date()
        self.assertIsNone(self._stored_date(worker.id))
        self.assertEqual(self._name(worker.id), ("Eva", "Stará"))

    def test_dialog_umi_zadat_vymazat_a_odmitnout_budoucnost(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        from moduly.nastaveni.sluzby.settings_service import (
            SettingsWorkerError,
            settings_service,
        )
        from moduly.nastaveni.ui.thp_worker_dialog import ThpWorkerDialog

        dialog = ThpWorkerDialog()
        self.assertEqual(self._row_label(dialog, dialog.birth_date), "Datum narození:")
        self.assertFalse(dialog.birth_date.calendar_button.isHidden())
        self.assertFalse(dialog.birth_date.clear_button.isHidden())
        dialog.first_name.setText("Eva")
        dialog.last_name.setText("Nováková")
        dialog.birth_date.set_date_value(date(1990, 5, 6))
        dialog.accept()

        saved = settings_service.get_worker_by_id(dialog.saved_worker_id)
        self.assertEqual(saved.birth_date, date(1990, 5, 6))

        edit = ThpWorkerDialog(worker=saved)
        self.assertEqual(edit.birth_date.get_date(), date(1990, 5, 6))
        edit.birth_date.clear_date()
        edit.accept()
        self.assertIsNone(settings_service.get_worker_by_id(saved.id).birth_date)

        today = date.today()
        kept = settings_service.save_worker(id=saved.id, birth_date=today)
        self.assertEqual(kept.birth_date, today)

        with self.assertRaises(SettingsWorkerError) as invalid:
            settings_service.save_worker(id=saved.id, birth_date="včera")
        self.assertIn("není platné", str(invalid.exception))
        with self.assertRaises(SettingsWorkerError) as future:
            settings_service.save_worker(
                id=saved.id,
                birth_date=today + timedelta(days=1),
            )
        self.assertIn("budoucnosti", str(future.exception))
        self.assertEqual(
            settings_service.get_worker_by_id(saved.id).birth_date,
            today,
        )

        rejected = ThpWorkerDialog(worker=settings_service.get_worker_by_id(saved.id))
        rejected.birth_date.set_date_value(today + timedelta(days=1))
        with patch.object(QMessageBox, "warning") as warning:
            rejected.accept()
        self.assertTrue(warning.called)
        self.assertEqual(
            settings_service.get_worker_by_id(saved.id).birth_date,
            today,
        )

    def test_export_sablona_a_starsi_import(self) -> None:
        from moduly.nastaveni.sluzby.settings_service import settings_service
        from moduly.sprava_dat.sluzby.codebook_catalog_service import (
            codebook_catalog_service,
        )
        from moduly.sprava_dat.sluzby.codebook_export_service import (
            codebook_export_service,
        )
        from moduly.sprava_dat.sluzby.codebook_import_service import (
            codebook_import_service,
        )

        worker = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            phone="111",
            birth_date=date(1988, 2, 3),
        )
        entry = codebook_catalog_service.get_by_id("db:thp_workers")
        exported = codebook_export_service.export_codebook(
            entry,
            self.home / "zamestnanci.json",
        )
        payload = json.loads(exported.path.read_text(encoding="utf-8"))
        record = next(item for item in payload["records"] if item["id"] == worker.id)
        self.assertEqual(record["birth_date"], "1988-02-03")

        template = codebook_export_service.employee_import_template()
        self.assertIsNone(template["records"][0]["birth_date"])
        self.assertIn("employment_start_date", template["records"][0])
        self.assertIn("first_name", template["records"][0])

        older = {
            "codebook_id": "db:thp_workers",
            "name": "Zaměstnanci",
            "records": [
                {
                    "id": worker.id,
                    "first_name": "Eva",
                    "last_name": "Nováková",
                    "phone": "777",
                    "active": True,
                }
            ],
        }
        path = self.home / "starsi.json"
        path.write_text(json.dumps(older), encoding="utf-8")
        summary = codebook_import_service.import_codebook(entry, path)
        self.assertEqual(summary.errors, [])
        kept = settings_service.get_worker_by_id(worker.id)
        self.assertEqual(kept.phone, "777")
        self.assertEqual(kept.birth_date, date(1988, 2, 3))

        created = {
            "codebook_id": "db:thp_workers",
            "name": "Zaměstnanci",
            "records": [
                {
                    "first_name": "Petr",
                    "last_name": "Starý",
                    "active": True,
                }
            ],
        }
        created_path = self.home / "bez-data.json"
        created_path.write_text(json.dumps(created), encoding="utf-8")
        codebook_import_service.import_codebook(entry, created_path)
        fresh = next(
            item
            for item in settings_service.get_workers(include_inactive=True)
            if item.last_name == "Starý"
        )
        self.assertIsNone(fresh.birth_date)

        broken = {
            "codebook_id": "db:thp_workers",
            "name": "Zaměstnanci",
            "records": [
                {
                    "id": worker.id,
                    "first_name": "Eva",
                    "last_name": "Nováková",
                    "birth_date": "včera",
                }
            ],
        }
        broken_path = self.home / "neplatne.json"
        broken_path.write_text(json.dumps(broken), encoding="utf-8")
        failed = codebook_import_service.import_codebook(entry, broken_path)
        self.assertTrue(failed.errors)
        self.assertEqual(
            settings_service.get_worker_by_id(worker.id).birth_date,
            date(1988, 2, 3),
        )

        future = {
            "codebook_id": "db:thp_workers",
            "name": "Zaměstnanci",
            "records": [
                {
                    "id": worker.id,
                    "first_name": "Eva",
                    "last_name": "Nováková",
                    "birth_date": "2999-01-01",
                }
            ],
        }
        future_path = self.home / "budoucnost.json"
        future_path.write_text(json.dumps(future), encoding="utf-8")
        rejected = codebook_import_service.import_codebook(entry, future_path)
        self.assertTrue(rejected.errors)
        self.assertEqual(
            settings_service.get_worker_by_id(worker.id).birth_date,
            date(1988, 2, 3),
        )

    def test_vyber_zamestnance_kopiruje_datum_a_ulozeny_uraz_zustava(self) -> None:
        from moduly.kniha_urazu.sluzby.accident_service import accident_service
        from moduly.kniha_urazu.ui.tabs.tab_zamestnanec import TabZamestnanec
        from moduly.nastaveni.sluzby.settings_service import settings_service

        ordinary = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            personal_number="42",
            birth_date=date(1990, 1, 1),
            employment_start_date=date(2019, 4, 1),
        )
        without_date = settings_service.save_worker(
            first_name="Adam",
            last_name="Bezdata",
            personal_number="7",
        )

        tab = TabZamestnanec()
        tab.datum_narozeni.set_date_value(date(1970, 1, 1))
        tab.pohlavi_zena.setChecked(True)
        tab._apply_selected_employee(self._label(tab, ordinary.id))
        self.assertEqual(tab.datum_narozeni.get_date(), date(1990, 1, 1))
        self.assertEqual(tab.den_vzniku_pravniho_vztahu.get_date(), date(2019, 4, 1))
        self.assertEqual(tab._pohlavi(), "Žena")

        tab.datum_narozeni.set_date_value(date(1980, 6, 6))
        tab.datum_narozeni.clear_date()
        self.assertIsNone(tab.get_data()["datum_narozeni"])

        tab._apply_selected_employee(self._label(tab, without_date.id))
        self.assertIsNone(tab.datum_narozeni.get_date())
        self.assertEqual(tab.osobni_cislo.text(), "7")

        accident = accident_service.create_accident(
            jmeno_prijmeni="Eva Nováková",
            osobni_cislo="42",
            datum_narozeni=date(1985, 5, 5),
            den_vzniku_pravniho_vztahu=date(2018, 1, 2),
            accident_date=date(2026, 2, 1),
        )
        settings_service.save_worker(id=ordinary.id, birth_date=date(2001, 2, 2))
        stored = accident_service.get_by_id(accident.id)
        self.assertEqual(stored.datum_narozeni, date(1985, 5, 5))

        opened = TabZamestnanec()
        opened.load_data(stored)
        self.app.processEvents()
        self.assertEqual(opened.datum_narozeni.get_date(), date(1985, 5, 5))
        self.assertEqual(opened.jmeno_prijmeni.text(), "Eva Nováková")

        opened._apply_selected_employee(self._label(opened, ordinary.id))
        self.assertEqual(opened.datum_narozeni.get_date(), date(2001, 2, 2))
        opened.datum_narozeni.set_date_value(date(1977, 7, 7))
        accident_service.update_accident(accident.id, **opened.get_data())
        self.assertEqual(
            accident_service.get_by_id(accident.id).datum_narozeni,
            date(1977, 7, 7),
        )
        self.assertEqual(
            settings_service.get_worker_by_id(ordinary.id).birth_date,
            date(2001, 2, 2),
        )

    def _label(self, tab, worker_id: int) -> str:
        for key, worker in tab._zamestnanci_podle_popisku.items():
            if getattr(worker, "id", None) == worker_id:
                return key
        self.fail(f"zaměstnanec {worker_id} není v našeptávači")

    def _row_label(self, dialog, widget) -> str:
        from PySide6.QtWidgets import QFormLayout, QLabel

        form = dialog.findChild(QFormLayout)
        label = form.labelForField(widget)
        if isinstance(label, QLabel):
            return label.text()
        return ""

    def _connect(self):
        return sqlite3.connect(str(self.storage.database_path))

    def _column(self, name: str) -> dict | None:
        connection = self._connect()
        try:
            rows = connection.execute("PRAGMA table_info(thp_workers)").fetchall()
        finally:
            connection.close()
        for row in rows:
            if row[1] == name:
                return {"name": row[1], "notnull": row[3]}
        return None

    def _stored_date(self, worker_id: int):
        connection = self._connect()
        try:
            return connection.execute(
                "SELECT birth_date FROM thp_workers WHERE id = ?",
                (worker_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _name(self, worker_id: int):
        connection = self._connect()
        try:
            return connection.execute(
                "SELECT first_name, last_name FROM thp_workers WHERE id = ?",
                (worker_id,),
            ).fetchone()
        finally:
            connection.close()

    def _rename_column(self) -> None:
        connection = self._connect()
        try:
            connection.execute(
                "ALTER TABLE thp_workers RENAME COLUMN birth_date TO birth_date_old"
            )
            connection.commit()
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
