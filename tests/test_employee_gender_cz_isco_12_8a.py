"""Volitelné pohlaví a CZ-ISCO v evidenci zaměstnanců.

Ostrá databáze se neotevírá. Migrace existující záznamy nedoplňuje.
Výběr v knize úrazů kopíruje údaje jen v okamžiku výběru.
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

CZ_ISCO_KOD = "7223"
CZ_ISCO_NAZEV = "Seřizovači a obsluha obráběcích strojů (kromě dřevoobráběcích)"
CZ_ISCO_DISPLAY = f"{CZ_ISCO_KOD} – {CZ_ISCO_NAZEV}"
CZ_ISCO_JINY_KOD = "3115"
CZ_ISCO_JINY_NAZEV = "Strojírenští technici"
CZ_ISCO_JINY_DISPLAY = f"{CZ_ISCO_JINY_KOD} – {CZ_ISCO_JINY_NAZEV}"


class EmployeeGenderCzIscoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="employee-gender-cz-isco-"))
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

    def test_sloupce_jsou_volitelne_a_u_stavajicich_zustavaji_prazdne(self) -> None:
        from core.database.database_initializer import (
            _ensure_thp_worker_pohlavi_a_cz_isco,
            initialize_database,
        )
        from moduly.nastaveni.sluzby.settings_service import settings_service

        for name in ("pohlavi", "cz_isco_kod", "cz_isco_nazev"):
            info = self._column(name)
            self.assertIsNotNone(info)
            self.assertEqual(info["notnull"], 0)

        worker = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            position="Svářečka",
        )
        self.assertIsNone(worker.pohlavi)
        self.assertIsNone(worker.cz_isco_kod)
        self.assertIsNone(worker.cz_isco_nazev)
        self.assertEqual(self._stored(worker.id), (None, None, None))

        initialize_database()
        self.assertEqual(self._stored(worker.id), (None, None, None))

        self._rename_columns()
        _ensure_thp_worker_pohlavi_a_cz_isco()
        _ensure_thp_worker_pohlavi_a_cz_isco()
        self.assertEqual(self._stored(worker.id), (None, None, None))
        self.assertEqual(self._name(worker.id), ("Eva", "Nováková"))

    def test_dialog_umi_zadat_vymazat_a_neodvozuje_ze_jmena(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        from moduly.nastaveni.sluzby.settings_service import (
            SettingsWorkerError,
            settings_service,
        )
        from moduly.nastaveni.ui.thp_worker_dialog import ThpWorkerDialog

        dialog = ThpWorkerDialog()
        self.assertEqual(self._row_label(dialog, dialog.pohlavi), "Pohlaví:")
        self.assertEqual(self._row_label(dialog, dialog.cz_isco), "CZ-ISCO:")
        self.assertEqual(dialog.pohlavi.currentData(), "")
        self.assertEqual(dialog.cz_isco.value(), "")
        dialog.first_name.setText("Eva")
        dialog.last_name.setText("Nováková")
        dialog.accept()

        saved = settings_service.get_worker_by_id(dialog.saved_worker_id)
        self.assertIsNone(saved.pohlavi)
        self.assertIsNone(saved.cz_isco_kod)
        self.assertIsNone(saved.cz_isco_nazev)

        edit = ThpWorkerDialog(worker=saved)
        edit.pohlavi.setCurrentIndex(edit.pohlavi.findData("Žena"))
        edit.cz_isco.set_value(CZ_ISCO_DISPLAY)
        edit.accept()
        stored = settings_service.get_worker_by_id(saved.id)
        self.assertEqual(stored.pohlavi, "Žena")
        self.assertEqual(stored.cz_isco_kod, CZ_ISCO_KOD)
        self.assertEqual(stored.cz_isco_nazev, CZ_ISCO_NAZEV)

        cleared = ThpWorkerDialog(worker=stored)
        self.assertEqual(cleared.pohlavi.currentData(), "Žena")
        self.assertEqual(cleared.cz_isco.value(), CZ_ISCO_DISPLAY)
        cleared.pohlavi.setCurrentIndex(0)
        cleared.cz_isco.set_value("")
        cleared.accept()
        empty = settings_service.get_worker_by_id(saved.id)
        self.assertIsNone(empty.pohlavi)
        self.assertIsNone(empty.cz_isco_kod)
        self.assertIsNone(empty.cz_isco_nazev)

        kept = settings_service.save_worker(
            id=saved.id,
            pohlavi="Muž",
            cz_isco_kod=CZ_ISCO_KOD,
        )
        self.assertEqual(kept.pohlavi, "Muž")
        self.assertEqual(kept.cz_isco_kod, CZ_ISCO_KOD)
        self.assertEqual(kept.cz_isco_nazev, CZ_ISCO_NAZEV)

        with self.assertRaises(SettingsWorkerError) as invalid_gender:
            settings_service.save_worker(id=saved.id, pohlavi="neuvedeno")
        self.assertIn("Pohlaví", str(invalid_gender.exception))
        with self.assertRaises(SettingsWorkerError) as invalid_isco:
            settings_service.save_worker(id=saved.id, cz_isco="neexistující práce")
        self.assertIn("CZ-ISCO", str(invalid_isco.exception))
        unchanged = settings_service.get_worker_by_id(saved.id)
        self.assertEqual(unchanged.pohlavi, "Muž")
        self.assertEqual(unchanged.cz_isco_kod, CZ_ISCO_KOD)

        rejected = ThpWorkerDialog(worker=unchanged)
        rejected.cz_isco.set_value("neexistující práce")
        with patch.object(QMessageBox, "warning") as warning:
            rejected.accept()
        self.assertTrue(warning.called)
        self.assertEqual(
            settings_service.get_worker_by_id(saved.id).cz_isco_kod,
            CZ_ISCO_KOD,
        )

        phone_only = settings_service.save_worker(id=saved.id, phone="111")
        self.assertEqual(phone_only.pohlavi, "Muž")
        self.assertEqual(phone_only.cz_isco_kod, CZ_ISCO_KOD)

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
            pohlavi="Žena",
            cz_isco=CZ_ISCO_DISPLAY,
        )
        entry = codebook_catalog_service.get_by_id("db:thp_workers")
        exported = codebook_export_service.export_codebook(
            entry,
            self.home / "zamestnanci.json",
        )
        payload = json.loads(exported.path.read_text(encoding="utf-8"))
        record = next(item for item in payload["records"] if item["id"] == worker.id)
        self.assertEqual(record["pohlavi"], "Žena")
        self.assertEqual(record["cz_isco_kod"], CZ_ISCO_KOD)
        self.assertEqual(record["cz_isco_nazev"], CZ_ISCO_NAZEV)

        template = codebook_export_service.employee_import_template()
        self.assertIsNone(template["records"][0]["pohlavi"])
        self.assertIsNone(template["records"][0]["cz_isco_kod"])
        self.assertIsNone(template["records"][0]["cz_isco_nazev"])
        self.assertIn("birth_date", template["records"][0])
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
        self.assertEqual(kept.pohlavi, "Žena")
        self.assertEqual(kept.cz_isco_kod, CZ_ISCO_KOD)
        self.assertEqual(kept.cz_isco_nazev, CZ_ISCO_NAZEV)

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
        created_path = self.home / "bez-udaju.json"
        created_path.write_text(json.dumps(created), encoding="utf-8")
        codebook_import_service.import_codebook(entry, created_path)
        fresh = next(
            item
            for item in settings_service.get_workers(include_inactive=True)
            if item.last_name == "Starý"
        )
        self.assertIsNone(fresh.pohlavi)
        self.assertIsNone(fresh.cz_isco_kod)
        self.assertIsNone(fresh.cz_isco_nazev)

        imported = {
            "codebook_id": "db:thp_workers",
            "name": "Zaměstnanci",
            "records": [
                {
                    "id": worker.id,
                    "first_name": "Eva",
                    "last_name": "Nováková",
                    "pohlavi": "Muž",
                    "cz_isco_kod": CZ_ISCO_JINY_KOD,
                }
            ],
        }
        imported_path = self.home / "nove-udaje.json"
        imported_path.write_text(json.dumps(imported), encoding="utf-8")
        imported_summary = codebook_import_service.import_codebook(entry, imported_path)
        self.assertEqual(imported_summary.errors, [])
        updated = settings_service.get_worker_by_id(worker.id)
        self.assertEqual(updated.pohlavi, "Muž")
        self.assertEqual(updated.cz_isco_kod, CZ_ISCO_JINY_KOD)
        self.assertEqual(updated.cz_isco_nazev, CZ_ISCO_JINY_NAZEV)

        broken = {
            "codebook_id": "db:thp_workers",
            "name": "Zaměstnanci",
            "records": [
                {
                    "id": worker.id,
                    "first_name": "Eva",
                    "last_name": "Nováková",
                    "pohlavi": "neuvedeno",
                    "cz_isco_kod": "99999",
                }
            ],
        }
        broken_path = self.home / "neplatne.json"
        broken_path.write_text(json.dumps(broken), encoding="utf-8")
        failed = codebook_import_service.import_codebook(entry, broken_path)
        self.assertTrue(failed.errors)
        still = settings_service.get_worker_by_id(worker.id)
        self.assertEqual(still.pohlavi, "Muž")
        self.assertEqual(still.cz_isco_kod, CZ_ISCO_JINY_KOD)

    def test_vyber_zamestnance_kopiruje_udaje_a_ulozeny_uraz_zustava(self) -> None:
        from moduly.kniha_urazu.sluzby.accident_service import accident_service
        from moduly.kniha_urazu.ui.tabs.tab_zamestnanec import TabZamestnanec
        from moduly.nastaveni.sluzby.settings_service import settings_service

        ordinary = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            personal_number="42",
            pohlavi="Žena",
            cz_isco=CZ_ISCO_DISPLAY,
            birth_date=date(1990, 1, 1),
            employment_start_date=date(2019, 4, 1),
        )
        without_values = settings_service.save_worker(
            first_name="Adam",
            last_name="Bezudaju",
            personal_number="7",
        )

        tab = TabZamestnanec()
        tab.pohlavi_muz.setChecked(True)
        tab.druh_vykonavane_prace.set_value(CZ_ISCO_JINY_DISPLAY)
        tab._apply_selected_employee(self._label(tab, ordinary.id))
        self.assertEqual(tab._pohlavi(), "Žena")
        self.assertEqual(tab.druh_vykonavane_prace.value(), CZ_ISCO_DISPLAY)
        self.assertEqual(tab.datum_narozeni.get_date(), date(1990, 1, 1))
        self.assertEqual(tab.den_vzniku_pravniho_vztahu.get_date(), date(2019, 4, 1))

        tab.pohlavi_muz.setChecked(True)
        tab.druh_vykonavane_prace.set_value(CZ_ISCO_JINY_DISPLAY)
        self.assertEqual(tab.get_data()["pohlavi"], "Muž")
        self.assertEqual(tab.get_data()["druh_vykonavane_prace"], CZ_ISCO_JINY_DISPLAY)

        tab._apply_selected_employee(self._label(tab, without_values.id))
        self.assertEqual(tab._pohlavi(), "")
        self.assertEqual(tab.druh_vykonavane_prace.value(), "")
        self.assertEqual(tab.osobni_cislo.text(), "7")

        accident = accident_service.create_accident(
            jmeno_prijmeni="Eva Nováková",
            osobni_cislo="42",
            pohlavi="Žena",
            druh_vykonavane_prace=CZ_ISCO_DISPLAY,
            accident_date=date(2026, 2, 1),
        )
        settings_service.save_worker(
            id=ordinary.id,
            pohlavi="Muž",
            cz_isco=CZ_ISCO_JINY_DISPLAY,
        )
        stored = accident_service.get_by_id(accident.id)
        self.assertEqual(stored.pohlavi, "Žena")
        self.assertEqual(stored.druh_vykonavane_prace, CZ_ISCO_DISPLAY)

        opened = TabZamestnanec()
        opened.load_data(stored)
        self.app.processEvents()
        self.assertEqual(opened._pohlavi(), "Žena")
        self.assertEqual(opened.druh_vykonavane_prace.value(), CZ_ISCO_DISPLAY)
        self.assertEqual(opened.jmeno_prijmeni.text(), "Eva Nováková")

        opened._apply_selected_employee(self._label(opened, ordinary.id))
        self.assertEqual(opened._pohlavi(), "Muž")
        self.assertEqual(opened.druh_vykonavane_prace.value(), CZ_ISCO_JINY_DISPLAY)
        opened.pohlavi_zena.setChecked(True)
        opened.druh_vykonavane_prace.set_value(CZ_ISCO_DISPLAY)
        accident_service.update_accident(accident.id, **opened.get_data())
        saved_again = accident_service.get_by_id(accident.id)
        self.assertEqual(saved_again.pohlavi, "Žena")
        self.assertEqual(saved_again.druh_vykonavane_prace, CZ_ISCO_DISPLAY)
        worker = settings_service.get_worker_by_id(ordinary.id)
        self.assertEqual(worker.pohlavi, "Muž")
        self.assertEqual(worker.cz_isco_kod, CZ_ISCO_JINY_KOD)

    def test_statisticka_zalozka_zustava_bez_nove_implementace(self) -> None:
        from moduly.statistiky.ui.statistiky_page import ZALOZKY

        self.assertIn("Struktura zaměstnanců", ZALOZKY)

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

    def _stored(self, worker_id: int):
        connection = self._connect()
        try:
            return connection.execute(
                "SELECT pohlavi, cz_isco_kod, cz_isco_nazev FROM thp_workers WHERE id = ?",
                (worker_id,),
            ).fetchone()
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

    def _rename_columns(self) -> None:
        connection = self._connect()
        try:
            connection.execute(
                "ALTER TABLE thp_workers RENAME COLUMN pohlavi TO pohlavi_old"
            )
            connection.execute(
                "ALTER TABLE thp_workers RENAME COLUMN cz_isco_kod TO cz_isco_kod_old"
            )
            connection.execute(
                "ALTER TABLE thp_workers RENAME COLUMN cz_isco_nazev TO cz_isco_nazev_old"
            )
            connection.commit()
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
