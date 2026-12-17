"""Datum nástupu zaměstnance a jeho jednorázové převzetí do knihy úrazů.

Ostrá databáze se neotevírá. Našeptávač jen kopíruje údaje v okamžiku výběru.
"""

from __future__ import annotations

import importlib
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class EmployeeStartDateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="employee-start-date-"))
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
            _ensure_thp_worker_employment_start,
            initialize_database,
        )
        from moduly.nastaveni.sluzby.settings_service import settings_service

        info = self._column("employment_start_date")
        self.assertIsNotNone(info)
        self.assertEqual(info["notnull"], 0)

        worker = settings_service.save_worker(first_name="Eva", last_name="Stará")
        self.assertIsNone(worker.employment_start_date)
        self.assertIsNone(self._stored_date(worker.id))

        initialize_database()
        self.assertIsNone(self._stored_date(worker.id))

        self._rename_column()
        _ensure_thp_worker_employment_start()
        _ensure_thp_worker_employment_start()
        self.assertIsNone(self._stored_date(worker.id))
        self.assertEqual(self._name(worker.id), ("Eva", "Stará"))

    def test_dialog_umi_zadat_a_vymazat_datum(self) -> None:
        from moduly.nastaveni.sluzby.settings_service import settings_service
        from moduly.nastaveni.ui.thp_worker_dialog import ThpWorkerDialog

        dialog = ThpWorkerDialog()
        self.assertEqual(
            self._row_label(dialog, dialog.employment_start_date),
            "Datum nástupu:",
        )
        self.assertFalse(dialog.employment_start_date.calendar_button.isHidden())
        self.assertFalse(dialog.employment_start_date.clear_button.isHidden())
        dialog.first_name.setText("Eva")
        dialog.last_name.setText("Nováková")
        dialog.employment_start_date.set_date_value(date(2020, 3, 4))
        dialog.accept()

        saved = settings_service.get_worker_by_id(dialog.saved_worker_id)
        self.assertEqual(saved.employment_start_date, date(2020, 3, 4))

        edit = ThpWorkerDialog(worker=saved)
        self.assertEqual(edit.employment_start_date.get_date(), date(2020, 3, 4))
        edit.employment_start_date.clear_date()
        edit.accept()
        self.assertIsNone(
            settings_service.get_worker_by_id(saved.id).employment_start_date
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
            employment_start_date=date(2019, 4, 1),
        )
        entry = codebook_catalog_service.get_by_id("db:thp_workers")
        exported = codebook_export_service.export_codebook(
            entry,
            self.home / "zamestnanci.json",
        )
        payload = json.loads(exported.path.read_text(encoding="utf-8"))
        record = next(item for item in payload["records"] if item["id"] == worker.id)
        self.assertEqual(record["employment_start_date"], "2019-04-01")

        template = codebook_export_service.employee_import_template()
        self.assertIsNone(template["records"][0]["employment_start_date"])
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
        self.assertEqual(kept.employment_start_date, date(2019, 4, 1))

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
        self.assertIsNone(fresh.employment_start_date)

        broken = {
            "codebook_id": "db:thp_workers",
            "name": "Zaměstnanci",
            "records": [
                {
                    "id": worker.id,
                    "first_name": "Eva",
                    "last_name": "Nováková",
                    "employment_start_date": "včera",
                }
            ],
        }
        broken_path = self.home / "neplatne.json"
        broken_path.write_text(json.dumps(broken), encoding="utf-8")
        failed = codebook_import_service.import_codebook(entry, broken_path)
        self.assertTrue(failed.errors)
        self.assertEqual(
            settings_service.get_worker_by_id(worker.id).employment_start_date,
            date(2019, 4, 1),
        )

    def test_vyber_zamestnance_kopiruje_udaje_a_otevreni_je_nemeni(self) -> None:
        from core.widgets.thp_worker_selector import ThpWorkerSelector
        from moduly.kniha_urazu.sluzby.accident_service import accident_service
        from moduly.kniha_urazu.ui.tabs.tab_zamestnanec import TabZamestnanec
        from moduly.nastaveni.sluzby.settings_service import settings_service

        ordinary = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            personal_number="42",
            phone="111",
            email="eva@example.test",
            is_thp=False,
            employment_start_date=date(2019, 4, 1),
        )
        same_name = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            personal_number="43",
            is_thp=False,
            employment_start_date=date(2022, 8, 9),
        )
        inactive = settings_service.save_worker(
            first_name="Petr",
            last_name="Neaktivní",
            active=False,
            employment_start_date=date(2010, 1, 1),
        )
        leading = settings_service.save_worker(
            first_name="Adam",
            last_name="Vedoucí",
            is_thp=True,
        )

        tab = TabZamestnanec()
        offered = {worker.id for worker in tab._zamestnanci_podle_popisku.values()}
        self.assertIn(ordinary.id, offered)
        self.assertIn(same_name.id, offered)
        self.assertNotIn(inactive.id, offered)
        selector = ThpWorkerSelector()
        self.assertEqual(selector.findData(ordinary.id), -1)
        self.assertGreaterEqual(selector.findData(leading.id), 0)

        tab.pohlavi_zena.setChecked(True)
        tab._apply_selected_employee(self._label(tab, same_name.id))
        self.assertEqual(tab.jmeno_prijmeni.text(), "Eva Nováková")
        self.assertEqual(tab.osobni_cislo.text(), "43")
        self.assertEqual(tab.den_vzniku_pravniho_vztahu.get_date(), date(2022, 8, 9))
        self.assertEqual(tab._pohlavi(), "Žena")

        tab._apply_selected_employee(self._label(tab, ordinary.id))
        self.assertEqual(tab.osobni_cislo.text(), "42")
        self.assertEqual(tab.telefon_email.text(), "111 / eva@example.test")
        self.assertEqual(tab.den_vzniku_pravniho_vztahu.get_date(), date(2019, 4, 1))

        tab.osobni_cislo.setText("ručně")
        tab.den_vzniku_pravniho_vztahu.clear_date()
        tab.jmeno_prijmeni.setText("Někdo Jiný")
        self.app.processEvents()
        data = tab.get_data()
        self.assertEqual(data["jmeno_prijmeni"], "Někdo Jiný")
        self.assertEqual(data["osobni_cislo"], "ručně")
        self.assertIsNone(data["den_vzniku_pravniho_vztahu"])

        accident = accident_service.create_accident(
            jmeno_prijmeni="Eva Nováková",
            osobni_cislo="42",
            telefon_email="111 / eva@example.test",
            den_vzniku_pravniho_vztahu=date(2018, 1, 2),
            accident_date=date(2026, 2, 1),
        )
        settings_service.save_worker(
            id=ordinary.id,
            employment_start_date=date(2024, 12, 31),
            personal_number="99",
        )
        stored = accident_service.get_by_id(accident.id)
        self.assertEqual(stored.den_vzniku_pravniho_vztahu, date(2018, 1, 2))
        self.assertEqual(stored.osobni_cislo, "42")

        opened = TabZamestnanec()
        opened.load_data(stored)
        self.app.processEvents()
        self.assertEqual(opened.jmeno_prijmeni.text(), "Eva Nováková")
        self.assertEqual(opened.osobni_cislo.text(), "42")
        self.assertEqual(opened.den_vzniku_pravniho_vztahu.get_date(), date(2018, 1, 2))

        opened._apply_selected_employee(self._label(opened, ordinary.id))
        opened.den_vzniku_pravniho_vztahu.clear_date()
        changed = opened.get_data()
        accident_service.update_accident(accident.id, **changed)
        self.assertIsNone(
            accident_service.get_by_id(accident.id).den_vzniku_pravniho_vztahu
        )
        self.assertEqual(
            settings_service.get_worker_by_id(ordinary.id).employment_start_date,
            date(2024, 12, 31),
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
                "SELECT employment_start_date FROM thp_workers WHERE id = ?",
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
                "ALTER TABLE thp_workers "
                "RENAME COLUMN employment_start_date TO employment_start_date_old"
            )
            connection.commit()
        finally:
            connection.close()
