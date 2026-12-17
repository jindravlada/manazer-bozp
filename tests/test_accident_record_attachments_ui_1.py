"""Uložení a zahození příloh v rozbalovacím rozhraní aktualizací."""

from __future__ import annotations

import importlib
import inspect
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-record-attachments-ui-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.services.attachment_service import attachment_service
    from moduly.kniha_urazu.modely.accident_record_version import DRUH_AKTUALIZACE
    from moduly.kniha_urazu.sluzby.accident_record_attachments import prilohy_aktualizace
    from moduly.kniha_urazu.sluzby.accident_record_version_service import (
        accident_record_version_service,
        zrusit_aktualizaci,
    )
    from moduly.kniha_urazu.ui.aktualizace_prilohy_widget import AktualizacePrilohyWidget
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import vytvor_nahled


class RecordAttachmentUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_ulozene_prilohy_a_zahozeni_a_historie_zrusene(self) -> None:
        with (
            self._nastaveni(),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            okno = vytvor_nahled()
            self._potvrdit(okno, "Ruční doplnění")
            navrh = okno.findChild(AktualizacePrilohyWidget, "RecordUpdateAttachments")
            self.assertIsNotNone(navrh)
            self.assertIn(
                navrh,
                next(
                    blok
                    for blok in okno.nahled_bloky
                    if getattr(blok, "je_navrh", False)
                ).findChildren(AktualizacePrilohyWidget),
            )
            self._zaradit(navrh, _TMP / "navrh.txt")
            self.assertEqual(attachment_service.get_for_entity("accident", okno.accident.id), [])
            self.assertTrue(okno._editor.is_dirty())
            self.assertTrue(okno._persist())

            verze = self._aktualizace(okno)[0]
            self.assertEqual([row.filename for row in prilohy_aktualizace(verze.id)], ["navrh.txt"])
            self.assertEqual(
                attachment_service.get_for_entity("accident", okno.accident.id),
                [],
            )
            otisk = self._otisk(verze.id)
            widget = self._widget_verze(okno, verze.id)
            self._zaradit(widget, _TMP / "jeste.txt")
            self.assertEqual([row.filename for row in prilohy_aktualizace(verze.id)], ["navrh.txt"])
            self.assertTrue(okno._editor.is_dirty())
            self.assertTrue(okno._persist())
            self.assertEqual(
                sorted(row.filename for row in prilohy_aktualizace(verze.id)),
                ["jeste.txt", "navrh.txt"],
            )
            self.assertEqual(self._otisk(verze.id), otisk)
            self.assertFalse(okno._editor.is_dirty())

            zrusit_aktualizaci(verze.id, "Zrušeno po uložení příloh.")
            okno._obnov_bloky_aktualizaci(rozbalit_id=int(verze.id))
            historie = self._widget_verze(okno, verze.id)
            self.assertFalse(historie.btn_add.isEnabled())
            self.assertFalse(historie.btn_remove.isEnabled())
            self.assertEqual(
                sorted(historie.list.item(index).text() for index in range(historie.list.count())),
                ["jeste.txt", "navrh.txt"],
            )
            self.assertEqual(self._otisk(verze.id), otisk)

            bez_nahledu = SetreniDialog(accident=okno.accident, nahled_rozlozeni=False)
            self.assertIsNone(bez_nahledu.findChild(QWidget, "RecordUpdateAttachments"))
            self.assertNotIn(
                "presunout_prilohy_aktualizace",
                inspect.getsource(SetreniDialog._persist),
            )
            okno.close()
            bez_nahledu.close()

    def test_zahozeni_neulozi_rozpracovanou_prilohu(self) -> None:
        with (
            self._nastaveni(),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            okno = vytvor_nahled()
            self._potvrdit(okno, "Rozpracovaný doklad")
            widget = okno.findChild(AktualizacePrilohyWidget, "RecordUpdateAttachments")
            pred = self._pocet_priloh_aktualizaci()
            self._zaradit(widget, _TMP / "neulozit.txt")
            self.assertEqual(self._pocet_priloh_aktualizaci(), pred)
            with patch(
                "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close",
                return_value="discard",
            ):
                self.assertTrue(okno._editor.request_close())
            self.assertEqual(self._pocet_priloh_aktualizaci(), pred)
            self.assertEqual(
                attachment_service.get_for_entity("accident", okno.accident.id),
                [],
            )
            okno.close()

    def _potvrdit(self, okno, duvod: str) -> None:
        okno._zobraz_navrh_aktualizace()
        okno._navrh_duvod.setText(duvod)
        okno._potvrdit_navrh()

    def _zaradit(self, widget: AktualizacePrilohyWidget, cesta: Path) -> None:
        cesta.write_text("priloha", encoding="utf-8")
        with patch(
            "moduly.kniha_urazu.ui.aktualizace_prilohy_widget.QFileDialog.getOpenFileNames",
            return_value=([str(cesta)], ""),
        ):
            widget.add_attachment()

    def _widget_verze(self, okno, verze_id: int) -> AktualizacePrilohyWidget:
        blok = next(blok for blok in okno.nahled_bloky if getattr(blok, "verze_id", None) == verze_id)
        widget = blok.findChild(AktualizacePrilohyWidget, "RecordUpdateAttachments")
        self.assertIsNotNone(widget)
        return widget

    def _aktualizace(self, okno):
        return [
            verze
            for verze in accident_record_version_service.nacti_verze(okno.accident.id)
            if verze.druh == DRUH_AKTUALIZACE
        ]

    def _pocet_priloh_aktualizaci(self) -> int:
        from sqlalchemy import func, select

        from core.models.attachment import Attachment

        with session_module.transaction() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(Attachment)
                    .where(Attachment.entity_type == "accident_record_version")
                )
                or 0
            )

    def _otisk(self, version_id: int) -> list[tuple]:
        return [
            (row.klic, row.ovlivnuje_splneni, row.splneno, row.lhuta, row.datum)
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
