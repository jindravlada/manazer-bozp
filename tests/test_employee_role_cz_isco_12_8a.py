"""CZ-ISCO funkcí / rolí, předvyplnění zaměstnance a vzhled dialogu.

Ostrá databáze se neotevírá. Změna číselníku funkcí nepřepisuje zaměstnance
ani už uložené úrazy.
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


class EmployeeRoleCzIscoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="employee-role-cz-isco-"))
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

    def test_dialog_drzi_napovedy_a_sirku_nabidek(self) -> None:
        from PySide6.QtWidgets import QComboBox

        from moduly.nastaveni.ui.responsibility_role_dialog import ResponsibilityRoleDialog
        from moduly.nastaveni.ui.thp_worker_dialog import (
            CZ_ISCO_HINT,
            POHLAVI_HINT,
            POSITION_HINT,
            ROLES_HINT,
            ThpWorkerDialog,
        )

        dialog = ThpWorkerDialog()
        dialog.resize(dialog.minimumWidth(), 640)
        dialog.show()
        self.app.processEvents()

        self.assertGreaterEqual(dialog.width(), dialog.minimumWidth())
        self.assertEqual(dialog.minimumWidth(), 480)
        for hint, text in (
            (dialog.position_hint, POSITION_HINT),
            (dialog.pohlavi_hint, POHLAVI_HINT),
            (dialog.cz_isco_hint, CZ_ISCO_HINT),
            (dialog.roles_hint, ROLES_HINT),
        ):
            self.assertEqual(hint.text(), text)
            self.assertTrue(hint.wordWrap())
            self.assertGreater(hint.width(), 200)
            needed = hint.heightForWidth(hint.width())
            self.assertGreaterEqual(hint.height() + 2, needed)

        for combo in (dialog.pohlavi, dialog.cz_isco, dialog.workplace):
            self.assertEqual(
                combo.sizeAdjustPolicy(),
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon,
            )
            self.assertLessEqual(combo.width(), dialog.width())

        role_dialog = ResponsibilityRoleDialog()
        role_dialog.resize(role_dialog.minimumWidth(), 360)
        role_dialog.show()
        self.app.processEvents()
        self.assertTrue(role_dialog.cz_isco_hint.wordWrap())
        needed = role_dialog.cz_isco_hint.heightForWidth(role_dialog.cz_isco_hint.width())
        self.assertGreaterEqual(role_dialog.cz_isco_hint.height() + 2, needed)
        self.assertEqual(
            role_dialog.cz_isco.sizeAdjustPolicy(),
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon,
        )

    def test_seznam_roli_ma_vysku_nejvyse_120_a_vlastni_posuvnik(self) -> None:
        from PySide6.QtCore import Qt

        from moduly.nastaveni.sluzby.responsibility_role_service import (
            responsibility_role_service,
        )
        from moduly.nastaveni.sluzby.settings_service import settings_service
        from moduly.nastaveni.ui.thp_worker_dialog import (
            ROLE_LIST_MAX_HEIGHT,
            ThpWorkerDialog,
        )

        dialog = ThpWorkerDialog()
        dialog.show()
        self.app.processEvents()
        seznam = dialog.roles.list_widget
        self.assertLessEqual(seznam.maximumHeight(), ROLE_LIST_MAX_HEIGHT)
        self.assertEqual(
            seznam.verticalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.assertEqual(seznam.count(), 0)
        self.assertLess(seznam.height(), ROLE_LIST_MAX_HEIGHT)

        role_ids = [
            responsibility_role_service.create_role(name=f"Role seznamu {index}").id
            for index in range(12)
        ]
        dialog.roles.set_role_ids(role_ids)
        self.app.processEvents()
        self.assertEqual(seznam.count(), 12)
        self.assertEqual(seznam.height(), ROLE_LIST_MAX_HEIGHT)
        self.assertGreater(seznam.verticalScrollBar().maximum(), 0)

        worker = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            responsibility_role_ids=role_ids,
        )
        edit = ThpWorkerDialog(worker=worker)
        edit.show()
        self.app.processEvents()
        self.assertLessEqual(edit.roles.list_widget.maximumHeight(), ROLE_LIST_MAX_HEIGHT)
        self.assertEqual(edit.roles.list_widget.count(), 12)
        self.assertEqual(edit.roles.list_widget.height(), ROLE_LIST_MAX_HEIGHT)
        self.assertGreater(edit.roles.list_widget.verticalScrollBar().maximum(), 0)

    def test_role_bez_cz_isco_zustava_pouzitelna_a_migrace_nedoplnuje(self) -> None:
        from core.database.database_initializer import (
            _ensure_responsibility_role_cz_isco,
            initialize_database,
        )
        from moduly.nastaveni.sluzby.responsibility_role_service import (
            responsibility_role_service,
        )
        from moduly.nastaveni.sluzby.settings_service import settings_service
        from moduly.nastaveni.ui.responsibility_role_dialog import ResponsibilityRoleDialog

        for name in ("cz_isco_kod", "cz_isco_nazev"):
            info = self._column("responsibility_roles", name)
            self.assertIsNotNone(info)
            self.assertEqual(info["notnull"], 0)

        role = responsibility_role_service.create_role(name="Mistr bez CZ-ISCO")
        self.assertIsNone(role.cz_isco_kod)
        worker = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            responsibility_role_ids=[role.id],
        )
        self.assertEqual(settings_service.list_worker_role_ids(worker.id), [role.id])
        self.assertIsNone(settings_service.get_worker_by_id(worker.id).cz_isco_kod)

        dialog = ResponsibilityRoleDialog()
        dialog.name.setText("Svářeč")
        dialog.cz_isco.set_value(CZ_ISCO_DISPLAY)
        dialog.accept()
        saved = responsibility_role_service.create_role(**dialog.get_data())
        self.assertEqual(saved.cz_isco_kod, CZ_ISCO_KOD)
        self.assertEqual(saved.cz_isco_nazev, CZ_ISCO_NAZEV)

        self._rename_role_columns()
        _ensure_responsibility_role_cz_isco()
        _ensure_responsibility_role_cz_isco()
        initialize_database()
        self.assertEqual(self._stored_role(role.id), (None, None))
        self.assertEqual(responsibility_role_service.get_by_id(role.id).name, "Mistr bez CZ-ISCO")

    def test_predvyplneni_respektuje_shodu_rozdil_a_rucni_volbu(self) -> None:
        from moduly.nastaveni.sluzby.responsibility_role_service import (
            responsibility_role_service,
        )
        from moduly.nastaveni.sluzby.settings_service import settings_service
        from moduly.nastaveni.ui.thp_worker_dialog import ThpWorkerDialog

        bez = responsibility_role_service.create_role(name="Role bez ISCO")
        prvni = responsibility_role_service.create_role(
            name="Seřizovač",
            cz_isco=CZ_ISCO_DISPLAY,
        )
        stejna = responsibility_role_service.create_role(
            name="Obsluha",
            cz_isco_kod=CZ_ISCO_KOD,
        )
        jina = responsibility_role_service.create_role(
            name="Technik",
            cz_isco=CZ_ISCO_JINY_DISPLAY,
        )

        rucni = ThpWorkerDialog()
        rucni.roles.set_role_ids([bez.id])
        self.app.processEvents()
        self.assertEqual(rucni.cz_isco.value(), "")
        self.assertTrue(rucni.cz_isco_navrh_host.isHidden())
        rucni.cz_isco.set_value(CZ_ISCO_JINY_DISPLAY)
        self.assertEqual(rucni.cz_isco.value(), CZ_ISCO_JINY_DISPLAY)
        rucni.cz_isco.set_value("")
        self.assertEqual(rucni.cz_isco.value(), "")

        dialog = ThpWorkerDialog()
        dialog.first_name.setText("Eva")
        dialog.last_name.setText("Nováková")
        dialog.roles.set_role_ids([prvni.id])
        self.app.processEvents()
        self.assertEqual(dialog.cz_isco.value(), CZ_ISCO_DISPLAY)

        dialog.roles.set_role_ids([prvni.id, stejna.id])
        self.app.processEvents()
        self.assertEqual(dialog.cz_isco.value(), CZ_ISCO_DISPLAY)
        self.assertTrue(dialog.cz_isco_navrh_host.isHidden())

        dialog.cz_isco.set_value(CZ_ISCO_JINY_DISPLAY)
        dialog.roles.set_role_ids([prvni.id, stejna.id, bez.id])
        self.app.processEvents()
        self.assertEqual(dialog.cz_isco.value(), CZ_ISCO_JINY_DISPLAY)
        self.assertFalse(dialog.cz_isco_navrh_host.isHidden())

        dialog.roles.set_role_ids([prvni.id, jina.id])
        self.app.processEvents()
        self.assertEqual(dialog.cz_isco.value(), CZ_ISCO_JINY_DISPLAY)
        self.assertFalse(dialog.cz_isco_navrh_host.isHidden())
        nabidka = [
            dialog.cz_isco_navrh.itemText(index)
            for index in range(dialog.cz_isco_navrh.count())
        ]
        self.assertEqual(nabidka, [CZ_ISCO_DISPLAY, CZ_ISCO_JINY_DISPLAY])
        dialog.cz_isco_navrh.setCurrentIndex(0)
        dialog._pouzit_navrzene_cz_isco()
        self.assertEqual(dialog.cz_isco.value(), CZ_ISCO_DISPLAY)
        dialog.accept()

        saved = settings_service.get_worker_by_id(dialog.saved_worker_id)
        self.assertEqual(saved.cz_isco_kod, CZ_ISCO_KOD)
        self.assertEqual(saved.cz_isco_nazev, CZ_ISCO_NAZEV)

        opened = ThpWorkerDialog(worker=saved)
        self.assertEqual(opened.cz_isco.value(), CZ_ISCO_DISPLAY)
        opened.roles.set_role_ids([jina.id])
        self.app.processEvents()
        self.assertEqual(opened.cz_isco.value(), CZ_ISCO_DISPLAY)
        self.assertFalse(opened.cz_isco_navrh_host.isHidden())

        responsibility_role_service.update_role(
            prvni.id,
            name="Seřizovač",
            cz_isco=CZ_ISCO_JINY_DISPLAY,
        )
        unchanged = settings_service.get_worker_by_id(saved.id)
        self.assertEqual(unchanged.cz_isco_kod, CZ_ISCO_KOD)
        self.assertEqual(unchanged.cz_isco_nazev, CZ_ISCO_NAZEV)

    def test_import_export_roli_a_starsi_soubor(self) -> None:
        from moduly.nastaveni.sluzby.responsibility_role_service import (
            responsibility_role_service,
        )
        from moduly.sprava_dat.sluzby.codebook_catalog_service import (
            codebook_catalog_service,
        )
        from moduly.sprava_dat.sluzby.codebook_export_service import (
            codebook_export_service,
        )
        from moduly.sprava_dat.sluzby.codebook_import_service import (
            codebook_import_service,
        )

        role = responsibility_role_service.create_role(
            name="Seřizovač export",
            description="Popis",
            cz_isco=CZ_ISCO_DISPLAY,
        )
        entry = codebook_catalog_service.get_by_id("db:responsibility_roles")
        exported = codebook_export_service.export_codebook(
            entry,
            self.home / "role.json",
        )
        payload = json.loads(exported.path.read_text(encoding="utf-8"))
        record = next(item for item in payload["records"] if item["id"] == role.id)
        self.assertEqual(record["cz_isco_kod"], CZ_ISCO_KOD)
        self.assertEqual(record["cz_isco_nazev"], CZ_ISCO_NAZEV)

        older = {
            "codebook_id": "db:responsibility_roles",
            "name": "Funkce / role",
            "records": [
                {
                    "id": role.id,
                    "name": "Seřizovač export",
                    "description": "Nový popis",
                    "active": True,
                }
            ],
        }
        path = self.home / "starsi-role.json"
        path.write_text(json.dumps(older), encoding="utf-8")
        summary = codebook_import_service.import_codebook(entry, path)
        self.assertEqual(summary.errors, [])
        kept = responsibility_role_service.get_by_id(role.id)
        self.assertEqual(kept.description, "Nový popis")
        self.assertEqual(kept.cz_isco_kod, CZ_ISCO_KOD)

        created = {
            "codebook_id": "db:responsibility_roles",
            "name": "Funkce / role",
            "records": [{"name": "Role ze staršího souboru", "active": True}],
        }
        created_path = self.home / "nova-role.json"
        created_path.write_text(json.dumps(created), encoding="utf-8")
        codebook_import_service.import_codebook(entry, created_path)
        fresh = next(
            item
            for item in responsibility_role_service.get_all(include_inactive=True)
            if item.name == "Role ze staršího souboru"
        )
        self.assertIsNone(fresh.cz_isco_kod)
        self.assertIsNone(fresh.cz_isco_nazev)

    def test_kniha_urazu_prevezme_vysledne_udaje_a_ulozeny_uraz_zustane(self) -> None:
        from moduly.kniha_urazu.sluzby.accident_service import accident_service
        from moduly.kniha_urazu.ui.tabs.tab_zamestnanec import TabZamestnanec
        from moduly.nastaveni.sluzby.responsibility_role_service import (
            responsibility_role_service,
        )
        from moduly.nastaveni.sluzby.settings_service import settings_service

        role = responsibility_role_service.create_role(
            name="Seřizovač úraz",
            cz_isco=CZ_ISCO_DISPLAY,
        )
        worker = settings_service.save_worker(
            first_name="Eva",
            last_name="Nováková",
            personal_number="42",
            pohlavi="Žena",
            birth_date=date(1990, 1, 1),
            employment_start_date=date(2019, 4, 1),
            responsibility_role_ids=[role.id],
            cz_isco=CZ_ISCO_DISPLAY,
        )

        tab = TabZamestnanec()
        tab._apply_selected_employee(self._label(tab, worker.id))
        self.assertEqual(tab._pohlavi(), "Žena")
        self.assertEqual(tab.datum_narozeni.get_date(), date(1990, 1, 1))
        self.assertEqual(tab.den_vzniku_pravniho_vztahu.get_date(), date(2019, 4, 1))
        self.assertEqual(tab.druh_vykonavane_prace.value(), CZ_ISCO_DISPLAY)

        tab.pohlavi_muz.setChecked(True)
        tab.datum_narozeni.set_date_value(date(1988, 2, 2))
        tab.den_vzniku_pravniho_vztahu.set_date_value(date(2018, 3, 3))
        tab.druh_vykonavane_prace.set_value(CZ_ISCO_JINY_DISPLAY)
        self.assertEqual(tab.get_data()["pohlavi"], "Muž")
        self.assertEqual(tab.get_data()["druh_vykonavane_prace"], CZ_ISCO_JINY_DISPLAY)

        accident = accident_service.create_accident(
            jmeno_prijmeni="Eva Nováková",
            osobni_cislo="42",
            pohlavi="Žena",
            datum_narozeni=date(1990, 1, 1),
            den_vzniku_pravniho_vztahu=date(2019, 4, 1),
            druh_vykonavane_prace=CZ_ISCO_DISPLAY,
            accident_date=date(2026, 2, 1),
        )
        settings_service.save_worker(
            id=worker.id,
            pohlavi="Muž",
            birth_date=date(1991, 5, 5),
            employment_start_date=date(2020, 6, 6),
            cz_isco=CZ_ISCO_JINY_DISPLAY,
        )
        responsibility_role_service.update_role(
            role.id,
            name="Seřizovač úraz",
            cz_isco=CZ_ISCO_JINY_DISPLAY,
        )
        stored = accident_service.get_by_id(accident.id)
        self.assertEqual(stored.pohlavi, "Žena")
        self.assertEqual(stored.datum_narozeni, date(1990, 1, 1))
        self.assertEqual(stored.den_vzniku_pravniho_vztahu, date(2019, 4, 1))
        self.assertEqual(stored.druh_vykonavane_prace, CZ_ISCO_DISPLAY)

        opened = TabZamestnanec()
        opened.load_data(stored)
        self.app.processEvents()
        self.assertEqual(opened._pohlavi(), "Žena")
        self.assertEqual(opened.datum_narozeni.get_date(), date(1990, 1, 1))
        self.assertEqual(opened.den_vzniku_pravniho_vztahu.get_date(), date(2019, 4, 1))
        self.assertEqual(opened.druh_vykonavane_prace.value(), CZ_ISCO_DISPLAY)

    def _label(self, tab, worker_id: int) -> str:
        for key, worker in tab._zamestnanci_podle_popisku.items():
            if getattr(worker, "id", None) == worker_id:
                return key
        self.fail(f"zaměstnanec {worker_id} není v našeptávači")

    def _connect(self):
        return sqlite3.connect(str(self.storage.database_path))

    def _column(self, table: str, name: str) -> dict | None:
        connection = self._connect()
        try:
            rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
        finally:
            connection.close()
        for row in rows:
            if row[1] == name:
                return {"name": row[1], "notnull": row[3]}
        return None

    def _stored_role(self, role_id: int):
        connection = self._connect()
        try:
            return connection.execute(
                "SELECT cz_isco_kod, cz_isco_nazev FROM responsibility_roles WHERE id = ?",
                (role_id,),
            ).fetchone()
        finally:
            connection.close()

    def _rename_role_columns(self) -> None:
        connection = self._connect()
        try:
            connection.execute(
                "ALTER TABLE responsibility_roles RENAME COLUMN cz_isco_kod TO cz_isco_kod_old"
            )
            connection.execute(
                "ALTER TABLE responsibility_roles RENAME COLUMN cz_isco_nazev TO cz_isco_nazev_old"
            )
            connection.commit()
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
