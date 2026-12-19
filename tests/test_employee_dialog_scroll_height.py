"""Výška posuvného obsahu dialogu zaměstnance.

Ostrá databáze se neotevírá. Ověřuje Nový i Upravit, zmenšení okna
a zobrazení nabídky více CZ-ISCO.
"""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

CZ_ISCO_A = "7223 – Seřizovači a obsluha obráběcích strojů (kromě dřevoobráběcích)"
CZ_ISCO_B = "3115 – Strojírenští technici"


class EmployeeDialogScrollHeightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="employee-dialog-scroll-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        from core.database.database_initializer import initialize_database

        initialize_database()
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance() or QApplication([])

    def tearDown(self) -> None:
        self._home_patch.stop()

    def test_posuvny_obsah_konci_pod_aktivni_v_novem_i_uprave(self) -> None:
        from PySide6.QtWidgets import QDialogButtonBox

        from moduly.nastaveni.sluzby.settings_service import settings_service
        from moduly.nastaveni.ui.thp_worker_dialog import ROLE_LIST_MAX_HEIGHT, ThpWorkerDialog

        worker = settings_service.save_worker(first_name="Eva", last_name="Nováková")
        for dialog in (ThpWorkerDialog(), ThpWorkerDialog(worker=worker)):
            dialog.show()
            self.app.processEvents()
            self._overit_vysku(dialog)
            self.assertLessEqual(dialog.roles.list_widget.maximumHeight(), ROLE_LIST_MAX_HEIGHT)
            buttons = dialog.findChild(QDialogButtonBox)
            self.assertIsNotNone(buttons)
            self.assertGreaterEqual(buttons.y(), dialog._scroll.y() + dialog._scroll.height() - 2)
            dialog.resize(dialog.minimumWidth(), dialog.minimumHeight())
            self.app.processEvents()
            self._overit_vysku(dialog)
            dialog.close()

    def test_nabidka_vice_cz_isco_nemeni_konec_posuvniku(self) -> None:
        from moduly.nastaveni.ui.thp_worker_dialog import ROLE_LIST_MAX_HEIGHT, ThpWorkerDialog

        dialog = ThpWorkerDialog()
        dialog.show()
        self.app.processEvents()
        dialog._ukaz_navrh(
            [CZ_ISCO_A, CZ_ISCO_B],
            "Přiřazené funkce mají rozdílné CZ-ISCO. Vyberte jedno výsledné CZ-ISCO zaměstnance.",
        )
        self.app.processEvents()
        self.assertTrue(dialog.cz_isco_navrh_host.isVisible())
        self._overit_vysku(dialog)
        self.assertLessEqual(dialog.roles.list_widget.maximumHeight(), ROLE_LIST_MAX_HEIGHT)
        dialog.resize(dialog.minimumWidth(), dialog.minimumHeight())
        self.app.processEvents()
        self._overit_vysku(dialog)
        dialog.close()

    def test_seznam_roli_zustava_nejvyse_120(self) -> None:
        from moduly.nastaveni.sluzby.responsibility_role_service import (
            responsibility_role_service,
        )
        from moduly.nastaveni.ui.thp_worker_dialog import ROLE_LIST_MAX_HEIGHT, ThpWorkerDialog

        dialog = ThpWorkerDialog()
        dialog.show()
        self.app.processEvents()
        role_ids = [
            responsibility_role_service.create_role(name=f"Role výšky {index}").id
            for index in range(12)
        ]
        dialog.roles.set_role_ids(role_ids)
        self.app.processEvents()
        self.assertEqual(dialog.roles.list_widget.height(), ROLE_LIST_MAX_HEIGHT)
        self._overit_vysku(dialog)
        dialog.close()

    def _overit_vysku(self, dialog) -> None:
        host = dialog._form_host
        checkbox = dialog.active_checkbox
        bottom = checkbox.mapTo(host, checkbox.rect().bottomLeft()).y()
        self.assertLess(host.height(), 1200)
        self.assertLessEqual(host.height() - bottom, 24)
        self.assertGreaterEqual(host.height() - bottom, 0)
        for hint in (
            dialog.position_hint,
            dialog.pohlavi_hint,
            dialog.cz_isco_hint,
            dialog.roles_hint,
        ):
            self.assertTrue(hint.hasHeightForWidth())
            needed = hint.heightForWidth(max(hint.width(), 1))
            self.assertLessEqual(abs(hint.height() - needed), 4)
            self.assertLess(hint.height(), 120)
        viewport = dialog._scroll.viewport().height()
        maximum = dialog._scroll.verticalScrollBar().maximum()
        if host.height() > viewport:
            self.assertEqual(maximum, host.height() - viewport)
        else:
            self.assertEqual(maximum, 0)
