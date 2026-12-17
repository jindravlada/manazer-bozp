"""Přesun aktualizace v rozbalovacím rozhraní. Produkční obrazovka ho nezapíná."""

from __future__ import annotations

import importlib
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-record-move-ui-"))
_CAS = datetime(2026, 6, 2, 10, 0, 0)

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.modely.accident_record_version import (
        DRUH_AKTUALIZACE,
        STAV_NEODESLANA,
        STAV_ODESLANA,
        STAV_PRESUNUTA,
        STAV_SPLNENA,
    )
    from moduly.kniha_urazu.sluzby.accident_record_version_service import (
        VerzeZaznamuChyba,
        VysledekPresunu,
        accident_record_version_service,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_OIP_OBU_ZASLANI,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import (
        TEXT_PRESUN_BEZ_CILE,
        TEXT_PRESUN_NEULOZENO,
        TEXT_PRESUN_PORTAL,
        SetreniDialog,
    )
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import vytvor_nahled


class RecordMoveUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        session_module.dispose_database_engine()
        databaze = Path(storage_module.storage_service.database_path)
        if databaze.exists():
            databaze.unlink()
        initialize_database()

    def tearDown(self) -> None:
        session_module.dispose_database_engine()

    def test_presun_vyzaduje_ulozeni_a_jen_zpusobily_cil(self) -> None:
        hlaseni: list[str] = []
        with (
            self._nastaveni(),
            self._cas(),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", side_effect=self._warning(hlaseni)),
        ):
            okno = vytvor_nahled()
            self._uloz_aktualizaci(okno, "Doplnění záznamu")
            verze = self._aktualizace(okno)[0]
            tlacitko = self._tlacitko(okno, verze.id)
            self.assertEqual(tlacitko.text(), "Přesunout aktualizaci")
            self.assertEqual(
                tlacitko.sizePolicy().horizontalPolicy(),
                QSizePolicy.Policy.Fixed,
            )
            self.assertEqual(
                self._blok(okno, "Prvotní záznam").findChildren(
                    QPushButton, "MoveRecordUpdateButton"
                ),
                [],
            )
            bez_nahledu = SetreniDialog(accident=okno.accident, nahled_rozlozeni=False)
            self.assertEqual(
                bez_nahledu.findChildren(QPushButton, "MoveRecordUpdateButton"),
                [],
            )
            bez_nahledu.close()

            okno._pozadat_o_presun(verze.id)
            self.assertEqual(hlaseni, [TEXT_PRESUN_BEZ_CILE])
            self.assertEqual(self._stav(verze.id), STAV_NEODESLANA)

            okno._zobraz_navrh_aktualizace()
            okno._navrh_duvod.setText("Rozpracovaná změna")
            hlaseni.clear()
            okno._pozadat_o_presun(verze.id)
            self.assertEqual(hlaseni, [TEXT_PRESUN_NEULOZENO])
            self.assertEqual(self._stav(verze.id), STAV_NEODESLANA)
            okno._storno_navrhu()
            self.assertFalse(okno._editor.is_dirty())

            cil = self._uraz("Petra Malá", date(2026, 4, 1))
            self._uraz("Starší úraz", date(2025, 12, 31))
            obsazeny = self._uraz("Karel Dvořák", date(2026, 5, 1))
            accident_record_version_service.zaznamenat_zmenu(
                obsazeny.id,
                puvod="rucni",
                duvod="Už otevřená aktualizace.",
                klic_zmeny="rucni:obsazeny",
            )
            dialog = okno._dialog_presunu(
                verze,
                accident_record_version_service.cile_presunu(verze.id),
            )
            self.assertEqual(
                dialog.findChild(QLabel, "MoveRecordUpdateWarning").text(),
                TEXT_PRESUN_PORTAL,
            )
            vyber = dialog.findChild(QComboBox, "MoveRecordUpdateTarget")
            self.assertEqual(
                [vyber.itemText(index) for index in range(vyber.count())],
                [
                    "Vyberte cílový pracovní úraz",
                    f"{cil.number} – Petra Malá",
                ],
            )
            potvrdit = next(
                tlacitko
                for tlacitko in dialog.findChildren(QPushButton)
                if tlacitko.text() == "Přesunout aktualizaci"
            )
            self.assertFalse(potvrdit.isEnabled())
            vyber.setCurrentIndex(1)
            souhrn = dialog.findChild(QLabel, "MoveRecordUpdateSummary").text()
            self.assertIn(f"{okno.accident.number} – Jan Novák", souhrn)
            self.assertIn("Aktualizace č. 1, stav Neodesláno", souhrn)
            self.assertIn(f"{cil.number} – Petra Malá", souhrn)
            self.assertIn("Nové pořadové číslo: 1", souhrn)
            self.assertIn(TEXT_PRESUN_PORTAL, souhrn)
            self.assertTrue(potvrdit.isEnabled())

            with (
                patch.object(dialog, "exec", return_value=QDialog.DialogCode.Rejected),
                patch.object(okno, "_dialog_presunu", return_value=dialog),
            ):
                okno._pozadat_o_presun(verze.id)
            self.assertEqual(self._stav(verze.id), STAV_NEODESLANA)

            zdroj_pred = self._druh_a_dpn(okno.accident.id)
            cil_pred = self._druh_a_dpn(cil.id)
            with (
                patch.object(dialog, "exec", return_value=QDialog.DialogCode.Accepted),
                patch.object(okno, "_dialog_presunu", return_value=dialog),
            ):
                okno._pozadat_o_presun(verze.id)

            ulozena = self._aktualizace(okno)[0]
            self.assertEqual(ulozena.stav, STAV_PRESUNUTA)
            self.assertEqual(ulozena.poradi, 1)
            self.assertEqual(ulozena.cilovy_accident_id, cil.id)
            self.assertEqual(ulozena.cilove_poradi, 1)
            self.assertEqual(ulozena.datum_presunu, date(2026, 6, 2))
            self.assertEqual(ulozena.cas_presunu, "10:00:00")
            self.assertEqual(self._druh_a_dpn(okno.accident.id), zdroj_pred)
            self.assertEqual(self._druh_a_dpn(cil.id), cil_pred)
            cilova = [
                row
                for row in accident_record_version_service.nacti_verze(cil.id)
                if row.druh == DRUH_AKTUALIZACE
            ]
            self.assertEqual(cilova[0].poradi, 1)
            self.assertEqual(cilova[0].stav, STAV_NEODESLANA)
            blok = self._blok(okno, "Aktualizace č. 1")
            self.assertTrue(blok.je_rozbaleny())
            self.assertEqual(
                blok.findChild(QLabel, "RecordUpdateMoveTarget").text(),
                f"Cílový pracovní úraz: {cil.number} – Petra Malá",
            )
            self.assertEqual(
                blok.findChild(QLabel, "RecordUpdateMoveSequence").text(),
                "Nové pořadové číslo: 1",
            )
            self.assertEqual(
                blok.findChild(QLabel, "RecordUpdateMoveDate").text(),
                "Datum přesunu: 2. 6. 2026",
            )
            self.assertEqual(
                blok.findChild(QLabel, "RecordUpdateMoveTime").text(),
                "Čas přesunu: 10:00:00",
            )
            self.assertEqual(blok.findChildren(QPushButton, "MoveRecordUpdateButton"), [])
            self.assertFalse(okno._editor.is_dirty())
            okno.close()

    def test_odeslana_splnena_chyba_a_varovani(self) -> None:
        hlaseni: list[str] = []
        with (
            self._nastaveni(),
            self._cas(),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
            patch.object(QMessageBox, "warning", side_effect=self._warning(hlaseni)),
        ):
            okno = vytvor_nahled()
            cil = self._uraz("Petra Malá", date(2026, 4, 1))
            self._uloz_aktualizaci(okno, "Odeslaná aktualizace")
            verze = self._aktualizace(okno)[0]
            self._nastav_stav(verze.id, STAV_ODESLANA)
            okno._obnov_bloky_aktualizaci(rozbalit_id=verze.id)
            self.assertEqual(self._tlacitko(okno, verze.id).text(), "Přesunout aktualizaci")
            self._nastav_stav(verze.id, STAV_SPLNENA)
            okno._obnov_bloky_aktualizaci(rozbalit_id=verze.id)
            self.assertIsNotNone(self._tlacitko(okno, verze.id))

            hlaseni.clear()
            with patch.object(
                accident_record_version_service,
                "presunout_aktualizaci",
                side_effect=VerzeZaznamuChyba(
                    "Cílový pracovní úraz už eviduje stejný klíč změny."
                ),
            ):
                self._potvrdit_presun(okno, verze.id, cil.id)
            self.assertEqual(
                hlaseni,
                ["Cílový pracovní úraz už eviduje stejný klíč změny."],
            )
            self.assertEqual(self._stav(verze.id), STAV_SPLNENA)

            hlaseni.clear()
            puvodni = accident_record_version_service.presunout_aktualizaci

            def _s_varovanim(version_id: int, cilovy_accident_id: int):
                vysledek = puvodni(version_id, cilovy_accident_id)
                return VysledekPresunu(
                    zdroj=vysledek.zdroj,
                    cil=vysledek.cil,
                    varovani_priloh=(
                        "Přesun aktualizace je uložený. "
                        "Původní soubor přílohy se nepodařilo smazat.",
                    ),
                )

            with patch.object(
                accident_record_version_service,
                "presunout_aktualizaci",
                side_effect=_s_varovanim,
            ):
                self._potvrdit_presun(okno, verze.id, cil.id)
            self.assertEqual(
                hlaseni,
                [
                    "Přesun aktualizace je uložený. "
                    "Původní soubor přílohy se nepodařilo smazat."
                ],
            )
            self.assertEqual(self._stav(verze.id), STAV_PRESUNUTA)
            self.assertIn(
                "Petra Malá",
                self._blok(okno, "Aktualizace č. 1").findChild(
                    QLabel, "RecordUpdateMoveTarget"
                ).text(),
            )
            okno.close()

    def _potvrdit_presun(self, okno, version_id: int, cil_id: int) -> None:
        verze = next(
            row
            for row in accident_record_version_service.nacti_verze(okno.accident.id)
            if row.id == version_id
        )
        dialog = okno._dialog_presunu(
            verze,
            accident_record_version_service.cile_presunu(version_id),
        )
        vyber = dialog.findChild(QComboBox, "MoveRecordUpdateTarget")
        for index in range(vyber.count()):
            if vyber.itemData(index) == cil_id:
                vyber.setCurrentIndex(index)
                break
        with (
            patch.object(dialog, "exec", return_value=QDialog.DialogCode.Accepted),
            patch.object(okno, "_dialog_presunu", return_value=dialog),
        ):
            okno._pozadat_o_presun(version_id)

    def _uloz_aktualizaci(self, okno, duvod: str) -> None:
        okno._zobraz_navrh_aktualizace()
        okno._navrh_duvod.setText(duvod)
        okno._potvrdit_navrh()
        self.assertTrue(okno._persist())

    def _uraz(self, jmeno: str, accident_date: date):
        accident = accident_service.create_accident(
            jmeno_prijmeni=jmeno,
            accident_date=accident_date,
            druh_urazu="závažný pracovní úraz",
            dpn_od=date(2026, 3, 2),
            dpn_do=date(2026, 3, 20),
        )
        if accident_date >= date(2026, 1, 1):
            investigation_service.save_zajisteni_dukazu(
                accident.id,
                json.dumps(
                    {
                        "admin_zaslani": [
                            {"key": OBLIGATION_OIP_OBU_ZASLANI, "datum": "2026-03-10"}
                        ]
                    },
                    ensure_ascii=False,
                ),
            )
        return accident_service.get_by_id(accident.id)

    def _tlacitko(self, okno, verze_id: int) -> QPushButton:
        blok = next(blok for blok in okno.nahled_bloky if getattr(blok, "verze_id", None) == verze_id)
        tlacitko = blok.findChild(QPushButton, "MoveRecordUpdateButton")
        self.assertIsNotNone(tlacitko)
        return tlacitko

    def _blok(self, okno, oznaceni: str):
        return next(blok for blok in okno.nahled_bloky if blok.oznaceni() == oznaceni)

    def _aktualizace(self, okno):
        return [
            verze
            for verze in accident_record_version_service.nacti_verze(okno.accident.id)
            if verze.druh == DRUH_AKTUALIZACE
        ]

    def _stav(self, version_id: int) -> str:
        connection = sqlite3.connect(str(storage_module.storage_service.database_path))
        try:
            return connection.execute(
                "SELECT stav FROM accident_record_versions WHERE id = ?",
                (version_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _nastav_stav(self, version_id: int, stav: str) -> None:
        connection = sqlite3.connect(str(storage_module.storage_service.database_path))
        try:
            connection.execute(
                "UPDATE accident_record_versions SET stav = ? WHERE id = ?",
                (stav, version_id),
            )
            connection.commit()
        finally:
            connection.close()

    def _druh_a_dpn(self, accident_id: int) -> tuple:
        connection = sqlite3.connect(str(storage_module.storage_service.database_path))
        try:
            return connection.execute(
                "SELECT druh_urazu, dpn_od, dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()

    def _warning(self, hlaseni: list[str]):
        def warning(_parent, _title, text, *_args, **_kwargs):
            hlaseni.append(str(text))
            return QMessageBox.StandardButton.Ok

        return warning

    def _cas(self):
        return patch(
            "moduly.kniha_urazu.sluzby.accident_record_version_service.technicky_cas",
            return_value=_CAS,
        )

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
