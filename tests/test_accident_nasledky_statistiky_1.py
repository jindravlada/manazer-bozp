"""Statistické následky v Administraci úrazu.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QLabel

_TMP = Path(tempfile.mkdtemp(prefix="accident-nasledky-statistiky-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.modely.accident import (
        STAV_NASLEDKU_ANO,
        STAV_NASLEDKU_NE,
        STAV_NASLEDKU_NEZJISTENO,
    )
    from moduly.kniha_urazu.sluzby.accident_nasledky_statistiky import (
        CHYBA_UMRTI_PRED_URAZEM,
        CHYBA_UMRTI_V_BUDOUCNU,
        CHYBA_ZSU_PRED_URAZEM,
        CHYBA_ZSU_V_BUDOUCNU,
        NasledkyChyba,
        ulozit_nasledky,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.ui.setreni.sekce_nasledky_statistiky import (
        NADPIS_NASLEDKY,
        TEXT_NASLEDKY,
    )
    from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog

ROZHODNY = date(2026, 12, 18)
VZNIK = date(2020, 1, 15)
KIND_FATAL = "smrtelný pracovní úraz"
KIND_OTHER = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_NASLEDKY = (
    "zsu_stav",
    "zsu_datum",
    "umrti_dusledek_stav",
    "umrti_dusledek_datum",
)


def _db_path() -> Path:
    return storage_module.storage_service.database_path


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(str(_db_path()))
    connection.row_factory = sqlite3.Row
    return connection


def _radek(accident_id: int) -> dict:
    connection = _connect()
    try:
        row = connection.execute(
            "SELECT druh_urazu, accident_date, dpn_od, dpn_do, stav_hospitalizace, "
            "zsu_stav, zsu_datum, umrti_dusledek_stav, umrti_dusledek_datum "
            "FROM accidents WHERE id = ?",
            (accident_id,),
        ).fetchone()
    finally:
        connection.close()
    assert row is not None
    return dict(row)


def _setreni(accident_id: int) -> str:
    connection = _connect()
    try:
        row = connection.execute(
            "SELECT zajisteni_dukazu_json FROM accident_investigations "
            "WHERE accident_id = ?",
            (accident_id,),
        ).fetchone()
    finally:
        connection.close()
    if row is None or row[0] is None:
        return ""
    return str(row[0])


def _ukoly(accident_id: int) -> list[tuple]:
    connection = _connect()
    try:
        rows = connection.execute(
            "SELECT title, status, due_date FROM tasks "
            "WHERE source_record_id = ? ORDER BY title, due_date",
            (accident_id,),
        ).fetchall()
    finally:
        connection.close()
    return [tuple(row) for row in rows]


def _verze(accident_id: int) -> int:
    connection = _connect()
    try:
        row = connection.execute(
            "SELECT COUNT(*) FROM accident_record_versions WHERE accident_id = ?",
            (accident_id,),
        ).fetchone()
    finally:
        connection.close()
    return int(row[0])


class NasledkyMigraceTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def test_stare_zaznamy_dostanou_nezjisteno_bez_odvozeni(self) -> None:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Starý záznam",
            accident_date=VZNIK,
            druh_urazu=KIND_FATAL,
            dpn_od=date(2020, 1, 16),
            dpn_do=date(2020, 2, 1),
        )
        accident_id = int(accident.id)
        jiny = accident_service.create_accident(
            jmeno_prijmeni="Jiný druh",
            accident_date=VZNIK,
            druh_urazu=KIND_OTHER,
        )
        jiny_id = int(jiny.id)
        connection = _connect()
        try:
            names = [
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                    "AND (name LIKE 'accidents_zsu%' OR name LIKE 'accidents_umrti%')"
                )
            ]
            for name in names:
                connection.execute(f'DROP TRIGGER IF EXISTS "{name}"')
            for column in _NASLEDKY:
                connection.execute(f"ALTER TABLE accidents DROP COLUMN {column}")
            connection.commit()
        finally:
            connection.close()

        try:
            initialize_database()
        finally:
            initialize_database()
        row = _radek(accident_id)
        self.assertEqual(row["druh_urazu"], KIND_FATAL)
        self.assertEqual(row["accident_date"], "2020-01-15")
        self.assertEqual(row["dpn_od"], "2020-01-16")
        self.assertEqual(row["dpn_do"], "2020-02-01")
        self.assertEqual(row["stav_hospitalizace"], STAV_NASLEDKU_NEZJISTENO)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_NEZJISTENO)
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_ANO)
        self.assertIsNone(row["zsu_datum"])
        self.assertIsNone(row["umrti_dusledek_datum"])
        jiny_row = _radek(jiny_id)
        self.assertEqual(jiny_row["druh_urazu"], KIND_OTHER)
        self.assertEqual(jiny_row["umrti_dusledek_stav"], STAV_NASLEDKU_NEZJISTENO)
        self.assertIsNone(jiny_row["umrti_dusledek_datum"])

        connection = _connect()
        try:
            triggers = {
                str(item[0])
                for item in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger'"
                )
            }
        finally:
            connection.close()
        self.assertIn("accidents_zsu_stav_insert", triggers)
        self.assertIn("accidents_umrti_dusledek_stav_update", triggers)
        self.assertIn("accidents_zsu_datum_pred_urazem_update", triggers)
        self.assertIn("accidents_umrti_dusledek_datum_bez_ano_insert", triggers)

    def test_neplatny_stav_odmitne_databaze(self) -> None:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Spoušť",
            accident_date=VZNIK,
            druh_urazu=KIND_FATAL,
        )
        connection = _connect()
        try:
            with self.assertRaises(sqlite3.IntegrityError) as chyba:
                connection.execute(
                    "UPDATE accidents SET zsu_stav = ? WHERE id = ?",
                    ("Možná", accident.id),
                )
            self.assertIn("Neplatný stav ztížení", str(chyba.exception))
            connection.rollback()
            with self.assertRaises(sqlite3.IntegrityError) as umrti:
                connection.execute(
                    "UPDATE accidents SET umrti_dusledek_stav = ?, umrti_dusledek_datum = ? "
                    "WHERE id = ?",
                    (STAV_NASLEDKU_NE, "2024-01-01", accident.id),
                )
            self.assertIn("Datum úmrtí lze uložit jen při stavu Ano", str(umrti.exception))
            connection.rollback()
        finally:
            connection.close()
        row = _radek(accident.id)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_NEZJISTENO)
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_ANO)
        self.assertIsNone(row["umrti_dusledek_datum"])
        self.assertEqual(row["druh_urazu"], KIND_FATAL)


class NasledkySluzbaTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def _uloz(self, accident_id: int, **kwargs) -> None:
        vychozi = {
            "accident_date": VZNIK,
            "zsu_stav": STAV_NASLEDKU_NEZJISTENO,
            "zsu_datum": None,
            "umrti_stav": STAV_NASLEDKU_NEZJISTENO,
            "umrti_datum": None,
            "rozhodny_den": ROZHODNY,
        }
        vychozi.update(kwargs)
        ulozit_nasledky(accident_id, **vychozi)

    def test_vychozi_hodnota_a_kruhovy_zapis(self) -> None:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Výchozí",
            accident_date=VZNIK,
            druh_urazu=KIND_OTHER,
        )
        row = _radek(accident.id)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_NEZJISTENO)
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_NEZJISTENO)
        self.assertIsNone(row["zsu_datum"])
        self.assertIsNone(row["umrti_dusledek_datum"])

        self._uloz(
            accident.id,
            zsu_stav=STAV_NASLEDKU_ANO,
            zsu_datum=date(2026, 6, 1),
            umrti_stav=STAV_NASLEDKU_NE,
            umrti_datum=date(2024, 1, 1),
        )
        row = _radek(accident.id)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_ANO)
        self.assertEqual(row["zsu_datum"], "2026-06-01")
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_NE)
        self.assertIsNone(row["umrti_dusledek_datum"])
        self.assertEqual(row["druh_urazu"], KIND_OTHER)

        self._uloz(
            accident.id,
            zsu_stav=STAV_NASLEDKU_ANO,
            zsu_datum=date(2026, 6, 1),
            umrti_stav=STAV_NASLEDKU_ANO,
            umrti_datum=date(2024, 6, 1),
        )
        row = _radek(accident.id)
        self.assertEqual(row["zsu_datum"], "2026-06-01")
        self.assertEqual(row["umrti_dusledek_datum"], "2024-06-01")
        self.assertGreater(date(2024, 6, 1), VZNIK + timedelta(days=365))

    def test_datum_pred_urazem_a_v_budoucnosti_se_neulozi(self) -> None:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Validace",
            accident_date=VZNIK,
            druh_urazu=KIND_FATAL,
        )
        with self.assertRaises(NasledkyChyba) as pred:
            self._uloz(
                accident.id,
                zsu_stav=STAV_NASLEDKU_ANO,
                zsu_datum=date(2020, 1, 14),
            )
        self.assertEqual(str(pred.exception), CHYBA_ZSU_PRED_URAZEM)
        with self.assertRaises(NasledkyChyba) as budouci:
            self._uloz(
                accident.id,
                umrti_stav=STAV_NASLEDKU_ANO,
                umrti_datum=ROZHODNY + timedelta(days=1),
            )
        self.assertEqual(str(budouci.exception), CHYBA_UMRTI_V_BUDOUCNU)
        with self.assertRaises(NasledkyChyba) as umrti_pred:
            self._uloz(
                accident.id,
                umrti_stav=STAV_NASLEDKU_ANO,
                umrti_datum=VZNIK - timedelta(days=1),
            )
        self.assertEqual(str(umrti_pred.exception), CHYBA_UMRTI_PRED_URAZEM)
        with self.assertRaises(NasledkyChyba) as zsu_budouci:
            self._uloz(
                accident.id,
                zsu_stav=STAV_NASLEDKU_ANO,
                zsu_datum=ROZHODNY + timedelta(days=1),
            )
        self.assertEqual(str(zsu_budouci.exception), CHYBA_ZSU_V_BUDOUCNU)
        row = _radek(accident.id)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_NEZJISTENO)
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_ANO)
        self.assertIsNone(row["zsu_datum"])
        self.assertIsNone(row["umrti_dusledek_datum"])
        self.assertEqual(row["druh_urazu"], KIND_FATAL)

    def test_chyba_druheho_udaje_neprepise_prvni(self) -> None:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Nezávislé",
            accident_date=VZNIK,
            druh_urazu=KIND_OTHER,
        )
        self._uloz(
            accident.id,
            zsu_stav=STAV_NASLEDKU_ANO,
            zsu_datum=date(2021, 2, 2),
        )
        with self.assertRaises(NasledkyChyba):
            self._uloz(
                accident.id,
                zsu_stav=STAV_NASLEDKU_ANO,
                zsu_datum=date(2021, 2, 2),
                umrti_stav=STAV_NASLEDKU_ANO,
                umrti_datum=date(2019, 1, 1),
            )
        row = _radek(accident.id)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_ANO)
        self.assertEqual(row["zsu_datum"], "2021-02-02")
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_NEZJISTENO)
        self.assertIsNone(row["umrti_dusledek_datum"])

    def test_ano_bez_data_je_povolene(self) -> None:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Bez data",
            accident_date=VZNIK,
            druh_urazu=KIND_OTHER,
        )
        self._uloz(accident.id, umrti_stav=STAV_NASLEDKU_ANO, umrti_datum=None)
        row = _radek(accident.id)
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_ANO)
        self.assertIsNone(row["umrti_dusledek_datum"])
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_NEZJISTENO)


class NasledkyDialogTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._union = patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=False,
        )
        self._den = patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=ROZHODNY,
        )
        self._union.start()
        self._den.start()

    def tearDown(self) -> None:
        self._den.stop()
        self._union.stop()

    def _create(self, *, druh: str = KIND_OTHER, vznik: date = date(2026, 3, 1)) -> int:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Administrace",
            accident_date=vznik,
            druh_urazu=druh,
            dpn_od=vznik,
            dpn_do=vznik + timedelta(days=10),
        )
        return int(accident.id)

    def _otevri(self, accident_id: int) -> SetreniDialog:
        accident = accident_service.get_by_id(accident_id)
        return SetreniDialog(accident=accident)

    def _sekce(self, dialog: SetreniDialog):
        self.assertIsNotNone(dialog.sekce_nasledky)
        return dialog.sekce_nasledky

    def test_oddil_ma_text_a_datum_jen_pri_ano(self) -> None:
        dialog = self._otevri(self._create())
        sekce = self._sekce(dialog)
        self.assertEqual(sekce.title(), NADPIS_NASLEDKY)
        self.assertEqual(sekce.objectName(), "NasledkyStatistiky")
        info = sekce.findChild(QLabel, "InfoText")
        self.assertIsNotNone(info)
        self.assertEqual(info.text(), TEXT_NASLEDKY)
        self.assertEqual(sekce.zsu_stav.objectName(), "ZsuStav")
        self.assertEqual(sekce.zsu_datum.objectName(), "ZsuDatum")
        self.assertEqual(sekce.umrti_stav.objectName(), "UmrtiStav")
        self.assertEqual(sekce.umrti_datum.objectName(), "UmrtiDatum")
        self.assertEqual(sekce.zsu_stav.currentText(), STAV_NASLEDKU_NEZJISTENO)
        self.assertEqual(sekce.umrti_stav.currentText(), STAV_NASLEDKU_NEZJISTENO)
        self.assertTrue(sekce.zsu_datum_radek.isHidden())
        self.assertTrue(sekce.umrti_datum_radek.isHidden())

        sekce.zsu_stav.setCurrentText(STAV_NASLEDKU_ANO)
        self.assertFalse(sekce.zsu_datum_radek.isHidden())
        self.assertTrue(sekce.umrti_datum_radek.isHidden())
        sekce.zsu_datum.set_date_value(date(2026, 4, 1))
        sekce.zsu_stav.setCurrentText(STAV_NASLEDKU_NE)
        self.assertTrue(sekce.zsu_datum_radek.isHidden())
        self.assertIsNone(sekce.zsu_datum.get_date())
        dialog.reject()

    def test_otevreni_nic_nezapise_a_zruseni_zahodi_zmeny(self) -> None:
        accident_id = self._create(druh=KIND_FATAL)
        pred = _radek(accident_id)
        setreni = _setreni(accident_id)
        ukoly = _ukoly(accident_id)
        verze = _verze(accident_id)
        dialog = self._otevri(accident_id)
        self.assertFalse(dialog._nasledky_maji_zmeny())
        self.assertEqual(_radek(accident_id), pred)
        self.assertEqual(_setreni(accident_id), setreni)
        self.assertEqual(_ukoly(accident_id), ukoly)

        sekce = self._sekce(dialog)
        sekce.umrti_stav.setCurrentText(STAV_NASLEDKU_ANO)
        sekce.umrti_datum.set_date_value(date(2026, 5, 1))
        sekce.zsu_stav.setCurrentText(STAV_NASLEDKU_ANO)
        sekce.zsu_datum.set_date_value(date(2026, 4, 2))
        self.assertTrue(dialog._editor.is_dirty())
        self.assertTrue(dialog._nasledky_maji_zmeny())
        self.assertTrue(dialog._admin_beze_zmeny())
        dialog.reject()

        self.assertEqual(_radek(accident_id), pred)
        self.assertEqual(_setreni(accident_id), setreni)
        self.assertEqual(_ukoly(accident_id), ukoly)
        self.assertEqual(_verze(accident_id), verze)

        znovu = self._otevri(accident_id)
        self.assertEqual(znovu.sekce_nasledky.umrti_stav.currentText(), STAV_NASLEDKU_ANO)
        self.assertFalse(znovu.sekce_nasledky.umrti_stav.isEnabled())
        self.assertEqual(znovu.sekce_nasledky.zsu_stav.currentText(), STAV_NASLEDKU_NEZJISTENO)
        self.assertFalse(znovu.sekce_nasledky.umrti_datum_radek.isHidden())
        self.assertIsNone(znovu.sekce_nasledky.umrti_datum.get_date())
        znovu.reject()

    def test_ulozeni_a_editace_nemeni_druh_ani_povinnosti(self) -> None:
        accident_id = self._create(druh=KIND_FATAL, vznik=VZNIK)
        pred_setreni = _setreni(accident_id)
        pred_ukoly = _ukoly(accident_id)
        pred_verze = _verze(accident_id)

        dialog = self._otevri(accident_id)
        sekce = self._sekce(dialog)
        sekce.zsu_stav.setCurrentText(STAV_NASLEDKU_ANO)
        sekce.zsu_datum.set_date_value(date(2021, 3, 3))
        dialog.accept()

        row = _radek(accident_id)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_ANO)
        self.assertEqual(row["zsu_datum"], "2021-03-03")
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_ANO)
        self.assertIsNone(row["umrti_dusledek_datum"])
        self.assertEqual(row["druh_urazu"], KIND_FATAL)
        self.assertEqual(row["dpn_od"], "2020-01-15")
        self.assertEqual(_setreni(accident_id), pred_setreni)
        self.assertEqual(_ukoly(accident_id), pred_ukoly)
        self.assertEqual(_verze(accident_id), pred_verze)
        self.assertNotIn("zsu_stav", pred_setreni)
        self.assertNotIn("bodov", pred_setreni.lower())

        dialog = self._otevri(accident_id)
        sekce = self._sekce(dialog)
        self.assertEqual(sekce.zsu_datum.get_date(), date(2021, 3, 3))
        self.assertFalse(sekce.zsu_datum_radek.isHidden())
        sekce.umrti_stav.setCurrentText(STAV_NASLEDKU_ANO)
        sekce.umrti_datum.set_date_value(date(2024, 8, 1))
        dialog.accept()

        row = _radek(accident_id)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_ANO)
        self.assertEqual(row["zsu_datum"], "2021-03-03")
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_ANO)
        self.assertEqual(row["umrti_dusledek_datum"], "2024-08-01")
        self.assertGreater(date(2024, 8, 1), VZNIK + timedelta(days=365))
        self.assertEqual(row["druh_urazu"], KIND_FATAL)
        self.assertEqual(_setreni(accident_id), pred_setreni)
        self.assertEqual(_ukoly(accident_id), pred_ukoly)

        dialog = self._otevri(accident_id)
        sekce = self._sekce(dialog)
        sekce.zsu_stav.setCurrentText(STAV_NASLEDKU_NE)
        dialog.accept()
        row = _radek(accident_id)
        self.assertEqual(row["zsu_stav"], STAV_NASLEDKU_NE)
        self.assertIsNone(row["zsu_datum"])
        self.assertEqual(row["umrti_dusledek_datum"], "2024-08-01")
        self.assertEqual(_ukoly(accident_id), pred_ukoly)
        self.assertEqual(_verze(accident_id), pred_verze)

    def test_dialog_odmitne_datum_pred_urazem_a_v_budoucnosti(self) -> None:
        accident_id = self._create(druh=KIND_OTHER, vznik=date(2026, 3, 1))
        pred = _radek(accident_id)
        dialog = self._otevri(accident_id)
        sekce = self._sekce(dialog)
        sekce.zsu_stav.setCurrentText(STAV_NASLEDKU_ANO)
        sekce.zsu_datum.set_date_value(date(2026, 2, 28))
        with patch(
            "moduly.kniha_urazu.ui.setreni.setreni_dialog.QMessageBox.warning"
        ) as warning:
            self.assertFalse(dialog._persist())
        self.assertEqual(warning.call_args.args[2], CHYBA_ZSU_PRED_URAZEM)
        self.assertEqual(_radek(accident_id), pred)

        sekce.zsu_stav.setCurrentText(STAV_NASLEDKU_NEZJISTENO)
        sekce.umrti_stav.setCurrentText(STAV_NASLEDKU_ANO)
        sekce.umrti_datum.set_date_value(ROZHODNY + timedelta(days=1))
        with patch(
            "moduly.kniha_urazu.ui.setreni.setreni_dialog.QMessageBox.warning"
        ) as warning:
            self.assertFalse(dialog._persist())
        self.assertEqual(warning.call_args.args[2], CHYBA_UMRTI_V_BUDOUCNU)
        self.assertEqual(_radek(accident_id), pred)
        dialog.reject()

    def test_vypis_a_povinnosti_nove_sloupce_nectou(self) -> None:
        root = Path(__file__).resolve().parents[1]
        zakazane = (
            root / "moduly/kniha_urazu/sluzby/vypis_urazu_service.py",
            root / "moduly/kniha_urazu/sluzby/zaverecna_zprava_service.py",
            root / "moduly/kniha_urazu/sluzby/union_notice_service.py",
            root / "moduly/kniha_urazu/sluzby/accident_reporting_obligations.py",
            root / "moduly/kniha_urazu/sluzby/accident_reporting_task_service.py",
            root / "moduly/kniha_urazu/sluzby/accident_record_auto_change.py",
            root / "core/dashboard/widget_accident_duties.py",
            root / "moduly/dashboard/ui/dashboard_page.py",
        )
        for path in zakazane:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("zsu_stav", text, path.name)
            self.assertNotIn("umrti_dusledek", text, path.name)

    def _editor(self, accident_id: int) -> AccidentDialog:
        accident = accident_service.get_by_id(accident_id)

        def persist(data: dict, aid: int = accident_id) -> bool:
            return accident_service.update_accident(aid, **data) is not None

        return AccidentDialog(accident=accident, on_persist=persist)

    def _bez_dotazu(self, karta: AccidentDialog) -> None:
        karta._validate_tabs = lambda: True
        karta._potvrdit_rozpracovana_obdobi = lambda: True
        karta._confirm_extreme_breath_alcohol = lambda: True
        karta._confirm_injury_date_change = lambda: True
        karta._confirm_kind_mismatch = lambda: True

    def test_smrtelny_druh_zamkne_umrti_a_ukaze_datum(self) -> None:
        accident_id = self._create(druh=KIND_OTHER, vznik=date(2026, 3, 1))
        pred = _radek(accident_id)
        karta = self._editor(accident_id)
        admin = self._otevri(accident_id)
        tab = karta.tab_uraz_widget
        sekce = self._sekce(admin)
        self.assertTrue(tab.datum_umrti_radek.isHidden())
        self.assertTrue(sekce.umrti_stav.isEnabled())
        self.assertEqual(sekce.umrti_stav.currentText(), STAV_NASLEDKU_NEZJISTENO)

        tab.druh_urazu.setCurrentText("smrtelný")
        self.assertFalse(tab.datum_umrti_radek.isHidden())
        self.assertEqual(tab.datum_umrti.objectName(), "DatumUmrti")
        self.assertEqual(sekce.umrti_stav.currentText(), STAV_NASLEDKU_ANO)
        self.assertFalse(sekce.umrti_stav.isEnabled())
        self.assertFalse(sekce.umrti_datum_radek.isHidden())
        sekce.umrti_stav.setCurrentText(STAV_NASLEDKU_NE)
        self.assertEqual(sekce.umrti_stav.currentText(), STAV_NASLEDKU_ANO)
        self.assertEqual(_radek(accident_id), pred)
        self.assertIn("Smrtelný pracovní úraz nastaví", sekce.findChild(QLabel, "InfoText").text())
        self.assertIn("druh pracovního úrazu nemění", sekce.findChild(QLabel, "InfoText").text())
        karta.reject()
        admin.reject()

    def test_datum_umrti_se_synchronizuje_pred_ulozenim_a_zruseni_ho_zahodi(self) -> None:
        accident_id = self._create(druh="smrtelný", vznik=date(2026, 3, 1))
        pred = _radek(accident_id)
        karta = self._editor(accident_id)
        admin = self._otevri(accident_id)
        tab = karta.tab_uraz_widget
        sekce = self._sekce(admin)
        tab.datum_umrti.set_date_value(date(2026, 4, 2))
        self.assertEqual(sekce.umrti_datum.get_date(), date(2026, 4, 2))
        sekce.umrti_datum.set_date_value(date(2026, 5, 3))
        self.assertEqual(tab.datum_umrti.get_date(), date(2026, 5, 3))
        self.assertEqual(_radek(accident_id)["umrti_dusledek_datum"], pred["umrti_dusledek_datum"])
        self.assertTrue(karta._editor.is_dirty())
        self.assertTrue(admin._nasledky_maji_zmeny())
        karta.reject()
        admin.reject()
        self.assertEqual(_radek(accident_id), pred)
        znovu = self._editor(accident_id)
        self.assertIsNone(znovu.tab_uraz_widget.datum_umrti.get_date())
        znovu.reject()

    def test_zmena_ze_smrtelneho_zachova_umrti_a_povoli_rucni_upravu(self) -> None:
        accident_id = self._create(druh="smrtelný", vznik=VZNIK)
        karta = self._editor(accident_id)
        admin = self._otevri(accident_id)
        tab = karta.tab_uraz_widget
        tab.datum_umrti.set_date_value(date(2024, 8, 1))
        tab.druh_urazu.setCurrentText(KIND_OTHER)
        sekce = self._sekce(admin)
        self.assertTrue(tab.datum_umrti_radek.isHidden())
        self.assertTrue(sekce.umrti_stav.isEnabled())
        self.assertEqual(sekce.umrti_stav.currentText(), STAV_NASLEDKU_ANO)
        self.assertEqual(sekce.umrti_datum.get_date(), date(2024, 8, 1))
        self.assertEqual(tab.druh_urazu.value(), KIND_OTHER)
        self._bez_dotazu(karta)
        karta.accept()
        row = _radek(accident_id)
        self.assertEqual(row["druh_urazu"], KIND_OTHER)
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_ANO)
        self.assertEqual(row["umrti_dusledek_datum"], "2024-08-01")
        sekce.umrti_stav.setCurrentText(STAV_NASLEDKU_NE)
        admin.accept()
        row = _radek(accident_id)
        self.assertEqual(row["druh_urazu"], KIND_OTHER)
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_NE)
        self.assertIsNone(row["umrti_dusledek_datum"])

    def test_chybejici_datum_u_smrtelneho_neblokuje_ulozeni(self) -> None:
        accident_id = self._create(druh="smrtelný", vznik=VZNIK)
        karta = self._editor(accident_id)
        self._bez_dotazu(karta)
        self.assertFalse(karta.tab_uraz_widget.datum_umrti_radek.isHidden())
        self.assertIsNone(karta.tab_uraz_widget.datum_umrti.get_date())
        karta.accept()
        row = _radek(accident_id)
        self.assertEqual(row["umrti_dusledek_stav"], STAV_NASLEDKU_ANO)
        self.assertIsNone(row["umrti_dusledek_datum"])
        self.assertEqual(row["druh_urazu"], "smrtelný")

    def test_neplatne_datum_na_karte_zastavi_cele_ulozeni(self) -> None:
        accident_id = self._create(druh="smrtelný", vznik=date(2026, 3, 1))
        pred = _radek(accident_id)
        karta = self._editor(accident_id)
        self._bez_dotazu(karta)
        karta.tab_uraz_widget.datum_umrti.set_date_value(date(2026, 2, 1))
        with patch(
            "moduly.kniha_urazu.ui.accident_dialog.QMessageBox.warning",
            return_value=None,
        ):
            self.assertFalse(karta._persist())
        self.assertEqual(_radek(accident_id), pred)
        karta.tab_uraz_widget.datum_umrti.set_date_value(ROZHODNY + timedelta(days=1))
        with patch(
            "moduly.kniha_urazu.ui.accident_dialog.QMessageBox.warning"
        ) as warning:
            self.assertFalse(karta._persist())
        self.assertEqual(warning.call_args.args[2], CHYBA_UMRTI_V_BUDOUCNU)
        self.assertEqual(_radek(accident_id), pred)
        karta.reject()
