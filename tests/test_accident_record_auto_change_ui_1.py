"""Zobrazení neaktivního automatického důvodu v náhledu aktualizace."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-auto-change-ui-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.widgets.nullable_date_edit import NullableDateEdit
    from moduly.kniha_urazu.modely.accident_record_version import DRUH_AKTUALIZACE
    from moduly.kniha_urazu.sluzby.accident_record_auto_change import AutomatickaZmena
    from moduly.kniha_urazu.sluzby.accident_record_version_service import (
        accident_record_version_service,
    )
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import (
        RozbalovaciBlok,
        vytvor_nahled,
    )


class RecordAutoChangeUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_neaktivni_duvod_zustane_v_puvodni_aktualizaci(self) -> None:
        with (
            self._nastaveni(),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            okno = vytvor_nahled()
            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Ruční doplnění")
            okno._potvrdit_navrh()
            self.assertTrue(okno._persist())
            verze = self._aktualizace(okno)[0]
            povinnosti = self._otisk(verze.id)

            with session_module.transaction() as session:
                accident_record_version_service.zpracovat_automaticke_zmeny(
                    session,
                    int(okno.accident.id),
                    [AutomatickaZmena("dpn:prvotni", "dpn", "A", "B", "Hodnota B")],
                )
            with session_module.transaction() as session:
                accident_record_version_service.zpracovat_automaticke_zmeny(
                    session,
                    int(okno.accident.id),
                    [AutomatickaZmena("dpn:prvotni", "dpn", "B", "A", "Hodnota A")],
                )
            okno._obnov_bloky_aktualizaci(rozbalit_id=int(verze.id))
            self._app.processEvents()

            aktualizace = self._aktualizace(okno)
            self.assertEqual([row.poradi for row in aktualizace], [1])
            self.assertEqual(aktualizace[0].stav, "neodeslana")
            blok = next(blok for blok in okno.nahled_bloky if blok.oznaceni() == "Aktualizace č. 1")
            self.assertEqual(
                [label.text() for label in blok.findChildren(QLabel, "RecordUpdateReason")],
                ["Důvod: Ruční doplnění"],
            )
            self.assertEqual(
                [label.text() for label in blok.findChildren(QLabel, "RecordUpdateInactiveReason")],
                ["Důvod: Hodnota B"],
            )
            self.assertEqual(
                blok.findChild(QLabel, "RecordUpdateInactiveReasonNotice").text(),
                "Neaktivní důvod zůstává v historii aktualizace a plnění povinností neovlivňuje.",
            )
            self.assertFalse(
                blok.findChild(RozbalovaciBlok, "RecordUpdateInactiveReasonHistory").je_rozbaleny()
            )
            self.assertEqual(self._otisk(verze.id), povinnosti)
            datum = blok.findChildren(NullableDateEdit, "RecordUpdateFulfillmentDate")[0]
            self.assertTrue(datum.isEnabled())
            okno.close()

    def _aktualizace(self, okno):
        return [
            verze
            for verze in accident_record_version_service.nacti_verze(okno.accident.id)
            if verze.druh == DRUH_AKTUALIZACE
        ]

    def _otisk(self, version_id: int) -> list[tuple]:
        return [
            (
                row.klic,
                row.ovlivnuje_splneni,
                row.predano,
                row.kompletni,
                row.lhuta,
                row.datum,
                row.cas,
                row.zpusob,
                row.upresneni,
            )
            for row in accident_record_version_service.nacti_povinnosti(version_id)
        ]

    def _nastaveni(self):
        stack = ExitStack()
        for modul in (
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
            "moduly.kniha_urazu.sluzby.accident_record_version_service",
        ):
            stack.enter_context(
                patch.multiple(
                    modul,
                    employer_union_organization_active=lambda: True,
                    employer_bozp_representative_active=lambda: False,
                )
            )
        return stack


if __name__ == "__main__":
    unittest.main()
