"""Nový pracovní úraz má jako vrchní dozor předvolené OIP."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="ku-vrchni-dozor-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
    from moduly.kniha_urazu.ui.tabs.tab_zapisovatel_zamestnavatel import (
        TabZapisovatelZamestnavatel,
    )


def _accident(vrchni_dozor: str):
    return SimpleNamespace(
        datum_zapisu=date(2024, 5, 17),
        podatel_jmeno="",
        podatel_email="",
        podatel_telefon="",
        podatel_pracovni_zarazeni="",
        vrchni_dozor=vrchni_dozor,
        dalsi_zamestnavatel_typ="",
        dalsi_zamestnavatel_nazev="",
        dalsi_zamestnavatel_ico="",
        dalsi_zamestnavatel_adresa="",
        dalsi_zamestnavatel_cinnost="",
        dalsi_zamestnavatel_poznamka="",
    )


class AccidentVrchniDozorDefault1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_new_accident_defaults_to_oip_and_allows_obu(self) -> None:
        dialog = AccidentDialog()
        tab = dialog.tab_podatel_widget
        self.assertTrue(tab.vrchni_dozor_oip.isChecked())
        self.assertFalse(tab.vrchni_dozor_obu.isChecked())
        self.assertEqual(tab.get_vrchni_dozor(), "OIP")

        tab.vrchni_dozor_obu.setChecked(True)
        self.assertTrue(tab.vrchni_dozor_obu.isChecked())
        self.assertFalse(tab.vrchni_dozor_oip.isChecked())
        self.assertEqual(tab.get_vrchni_dozor(), "OBÚ")
        dialog.deleteLater()

    def test_existing_accident_keeps_stored_supervision(self) -> None:
        for stored, oip, obu in (
            ("OIP", True, False),
            ("OBÚ", False, True),
            ("", False, False),
            ("   ", False, False),
        ):
            tab = TabZapisovatelZamestnavatel()
            self.assertEqual(tab.get_vrchni_dozor(), "OIP")
            tab.load_data(_accident(stored))
            self.assertEqual(tab.vrchni_dozor_oip.isChecked(), oip)
            self.assertEqual(tab.vrchni_dozor_obu.isChecked(), obu)
            self.assertEqual(tab.get_vrchni_dozor(), "" if not stored.strip() else stored)
            tab.deleteLater()
