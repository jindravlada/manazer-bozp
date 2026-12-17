"""Aktivace evidence aktualizací. Ostrá databáze se neotevírá.

Spuštění jde jen přes standardní aktualizaci databáze. Příznak migrace
je jediný spínač. Selhání převodu ponechá původní evidenci.
"""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from core.dashboard.attention_item import (
    ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
    ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION,
)
from core.dashboard.attention_service import get_attention_items
from moduly.agenda.sluzby.agenda_service import get_agenda_items
from moduly.kniha_urazu.modely.accident import STAV_HOSPITALIZACE_ANO
from moduly.kniha_urazu.sluzby.accident_dpn_care import (
    CARE_RETURN_DATE,
    CARE_RETURN_MODE,
    CARE_SEVERE_CONSEQUENCES,
    EXAM_REQUIRED_YES,
    RETURN_MODE_SAME,
)
from moduly.kniha_urazu.sluzby.accident_record_auto_change import rozlozit_klic_zmeny
from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
    MIGRACE_VERZI_ZAZNAMU,
    ZALOHA_VERZI_PREFIX,
    MigraceVerziChyba,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    OBLIGATION_LABELS,
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_OO_OHLASENI,
    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
    OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI,
)
from moduly.kniha_urazu.sluzby.accident_service import accident_service
from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import (
    NAHLED_BEZPECNOSTNI_VETA,
    UPOZORNENI_STARSI_PRAVNI_REZIM,
)

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_SMRTELNY = "smrtelný pracovní úraz"
_HISTORIE = "historie-aktivace"


class AccidentRecordActivationTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-activation-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.session = session_module
        self.storage = storage_module.storage_service
        self.database = self.storage.database_path
        from core.database.database_initializer import initialize_database

        initialize_database()
        self._vlajky = [
            patch(cesta, return_value=hodnota)
            for cesta, hodnota in (
                (
                    "moduly.kniha_urazu.sluzby.accident_reporting_obligations."
                    "employer_union_organization_active",
                    True,
                ),
                (
                    "moduly.kniha_urazu.sluzby.accident_reporting_obligations."
                    "employer_bozp_representative_active",
                    False,
                ),
                (
                    "moduly.kniha_urazu.sluzby.accident_record_version_service."
                    "employer_union_organization_active",
                    True,
                ),
                (
                    "moduly.kniha_urazu.sluzby.accident_record_version_service."
                    "employer_bozp_representative_active",
                    False,
                ),
                (
                    "moduly.kniha_urazu.sluzby.accident_record_version_migration."
                    "employer_union_organization_active",
                    True,
                ),
            )
        ]
        for vlajka in self._vlajky:
            vlajka.start()

    def tearDown(self) -> None:
        for vlajka in reversed(self._vlajky):
            vlajka.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_start_dokonci_migraci_a_opakovat_nic_neprida(self) -> None:
        accident_id = self._accident()
        puvodni = self._json(accident_id)
        self._start()
        self.assertTrue(self._priznak())
        self.assertEqual(self._poradi(accident_id), [0, 1])
        self.assertEqual(self._json(accident_id), puvodni)
        zalohy = self._zalohy_verzi()
        self.assertEqual(len(zalohy), 1)
        self.assertTrue(zalohy[0].is_file())
        self.assertGreater(zalohy[0].stat().st_size, 0)
        self._start()
        self.assertEqual(self._poradi(accident_id), [0, 1])
        self.assertEqual(self._json(accident_id), puvodni)
        self.assertEqual(self._zalohy_verzi(), zalohy)

    def test_selhani_migrace_neaktivuje_a_zachova_puvodni_evidenci(self) -> None:
        accident_id = self._accident()
        cizy = self._accident(
            number="9/2026",
            dpn_do=None,
            send_date="",
            extra={},
        )
        self._vlozit_cizi_verzi(cizy)
        puvodni = self._json(accident_id)
        self._start()
        self.assertFalse(self._priznak())
        self.assertEqual(self._poradi(accident_id), [])
        self.assertEqual(self._poradi(cizy), [1])
        self.assertEqual(self._json(accident_id), puvodni)
        self.assertFalse(self._identity_povinnosti())
        dialog = self._dialog(accident_id)
        self.assertFalse(self._ma_tlacitko_aktualizace(dialog))
        self.assertTrue(
            any(
                box.title() == "AKTUALIZACE ZÁZNAMU PO UKONČENÍ DPN"
                for box in self._skupiny(dialog)
            )
        )
        dialog.close()
        accident_service.update_accident(accident_id, dpn_do=date(2026, 3, 25))
        self.assertEqual(self._dpn_do(accident_id), "2026-03-25")
        self.assertEqual(self._poradi(accident_id), [])
        self.assertIn(_HISTORIE, self._json(accident_id))

    def test_selhani_zalohy_neaktivuje(self) -> None:
        accident_id = self._accident()
        puvodni = self._json(accident_id)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_record_version_migration."
            "_zaloha_pred_zapisem",
            side_effect=MigraceVerziChyba("Záloha se nepodařila."),
        ):
            self._start()
        self.assertFalse(self._priznak())
        self.assertEqual(self._poradi(accident_id), [])
        self.assertEqual(self._json(accident_id), puvodni)
        self.assertFalse(self._identity_povinnosti())

    def test_automatika_pozornost_a_puvodni_povinnosti(self) -> None:
        accident_id = self._accident()
        stary = self._accident(
            number="2/2025",
            year=2025,
            accident_date=date(2025, 12, 15),
        )
        bez_odeslani = self._accident(
            number="4/2026",
            send_date="",
            s_historii=False,
        )
        self._start()
        self.assertEqual(self._poradi(stary), [])
        self.assertEqual(self._poradi(bez_odeslani), [])

        with patch(
            "moduly.kniha_urazu.sluzby.accident_record_auto_change._provest",
            side_effect=RuntimeError("přerušeno"),
        ):
            with self.assertRaises(RuntimeError):
                accident_service.update_accident(
                    accident_id,
                    dpn_do=date(2026, 3, 28),
                )
        self.assertEqual(self._dpn_do(accident_id), "2026-03-20")
        self.assertEqual(self._sloty(accident_id), [])

        accident_service.update_accident(accident_id, dpn_do=date(2026, 3, 25))
        accident_service.update_accident(accident_id, dpn_do=date(2026, 3, 25))
        self.assertEqual(self._sloty(accident_id), ["dpn:prvotni"])

        accident_service.update_accident(
            accident_id,
            opakovane_dpn=[
                {
                    "period_id": None,
                    "zahajeni": date(2026, 4, 1),
                    "ukonceni": date(2026, 4, 10),
                }
            ],
        )
        obdobi = self._obdobi(accident_id)
        self.assertEqual(len(obdobi), 1)
        accident_service.update_accident(
            accident_id,
            opakovane_dpn=[
                {
                    "period_id": obdobi[0],
                    "zahajeni": date(2026, 4, 1),
                    "ukonceni": date(2026, 4, 10),
                }
            ],
        )
        self.assertEqual(
            self._sloty(accident_id),
            ["dpn:prvotni", f"dpn:obdobi:{obdobi[0]}"],
        )

        accident_service.update_accident(accident_id, druh_urazu=_SMRTELNY)
        accident_service.update_accident(accident_id, druh_urazu=_SMRTELNY)
        accident_service.update_accident(
            accident_id,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=[
                {
                    "period_id": None,
                    "zahajeni": date(2026, 3, 4),
                    "ukonceni": date(2026, 3, 6),
                    "odstranit": False,
                }
            ],
        )
        self.assertEqual(
            self._sloty(accident_id),
            [
                "dpn:prvotni",
                f"dpn:obdobi:{obdobi[0]}",
                "druh",
                "hospitalizace",
            ],
        )
        self.assertEqual(
            [poradi for poradi in self._poradi(accident_id) if poradi > 0],
            [1],
        )

        accident_service.update_accident(stary, dpn_do=date(2026, 3, 25))
        accident_service.update_accident(bez_odeslani, dpn_do=date(2026, 3, 25))
        self.assertEqual(self._poradi(stary), [])
        self.assertEqual(self._poradi(bez_odeslani), [])

        self._nastav_lhutu(accident_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, "2026-03-04")
        identity = (
            f"accident-record-obligation:{accident_id}:1:"
            f"{OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL}"
        )
        pozornost = {item.identity_key for item in get_attention_items()}
        agenda = {item.identity_key for item in get_agenda_items()}
        self.assertIn(identity, pozornost)
        self.assertIn(identity, agenda)
        self.assertFalse(
            any(
                OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU in (klic or "")
                for klic in pozornost
            )
        )
        self.assertNotIn(f"accident-dpn-record-update:{accident_id}", pozornost)
        self.assertEqual(self._lhuta(accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU), "")

        accident_service.update_accident(
            accident_id,
            dpn_care_return={
                CARE_SEVERE_CONSEQUENCES: EXAM_REQUIRED_YES,
                CARE_RETURN_DATE: date(2026, 6, 20),
                CARE_RETURN_MODE: RETURN_MODE_SAME,
            },
        )
        self.assertEqual(self._sloty(accident_id), [
            "dpn:prvotni",
            f"dpn:obdobi:{obdobi[0]}",
            "druh",
            "hospitalizace",
        ])
        self.assertTrue(
            any(
                item.item_type == ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM
                and int(item.source_id) == accident_id
                for item in get_attention_items()
            )
        )
        self.assertIn(_HISTORIE, self._json(accident_id))

    def test_nove_rozhrani_jen_po_migraci_a_jen_pro_novy_rezim(self) -> None:
        accident_id = self._accident()
        stary = self._accident(
            number="2/2025",
            year=2025,
            accident_date=date(2025, 12, 15),
        )
        self._start()
        novy = self._dialog(accident_id)
        pred = self._dialog(stary)
        self.assertTrue(self._ma_tlacitko_aktualizace(novy))
        self.assertFalse(novy._vyvojovy_nahled)
        self.assertNotIn(NAHLED_BEZPECNOSTNI_VETA, self._texty(novy))
        self.assertNotIn(NAHLED_BEZPECNOSTNI_VETA, self._texty(pred))
        self.assertIn("Prvotní záznam", self._oznaceni(novy))
        self.assertIn("Aktualizace č. 1", self._oznaceni(novy))
        self.assertIn("ZÁKONNÁ POJIŠŤOVNA", self._oznaceni(novy))
        self.assertIn("OHLÁŠENÍ", self._oznaceni(novy))
        nazvy = [box.title() for box in self._skupiny(novy)]
        self.assertNotIn("AKTUALIZACE ZÁZNAMU PO UKONČENÍ DPN", nazvy)
        self.assertIn(OBLIGATION_LABELS[OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI], nazvy)
        self.assertEqual(
            nazvy.count(OBLIGATION_LABELS[OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU]),
            1,
        )
        ulozene = novy._administrativa_save_data()
        self.assertTrue(
            any(
                row.get("upresneni") == _HISTORIE and row.get("key") == OBLIGATION_OO_OHLASENI
                for row in ulozene["admin_ohlaseni"]
            )
        )
        self.assertTrue(
            any(
                row.get("upresneni") == _HISTORIE
                and row.get("key") == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL
                for row in ulozene["admin_zaslani"]
            )
        )
        self.assertTrue(
            any(
                row.get("key") == OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI
                for row in ulozene["admin_zaslani"]
            )
        )
        self.assertFalse(self._ma_tlacitko_aktualizace(pred))
        self.assertEqual(pred.starsi_rezim_upozorneni.text(), UPOZORNENI_STARSI_PRAVNI_REZIM)
        self.assertFalse(pred.starsi_rezim_upozorneni.isHidden())
        self.assertTrue(
            any(box.title() == "ZÁZNAM O PRACOVNÍM ÚRAZU" for box in self._skupiny(pred))
        )
        self.assertNotIn("Aktualizace č. 1", self._oznaceni(pred))
        novy.close()
        pred.close()

    def test_otevreni_povinnosti_vede_na_aktualizaci(self) -> None:
        from unittest.mock import MagicMock

        from PySide6.QtWidgets import QApplication

        from core.windows.main_window import MainWindow

        accident_id = self._accident()
        self._start()
        self._nastav_lhutu(accident_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, "2026-03-04")
        polozky = [
            item
            for item in get_attention_items()
            if item.item_type == ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION
            and int(item.source_id) == accident_id
        ]
        self.assertEqual(len(polozky), 1)
        polozka = polozky[0]
        self.assertEqual(polozka.open_metadata.get("poradi"), 1)
        self.assertEqual(
            polozka.open_metadata.get("obligation_key"),
            OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        )

        okno = MagicMock()
        MainWindow._open_attention_item(okno, polozka)
        okno._open_accident_reporting_by_id.assert_called_once_with(
            accident_id,
            focus_obligation_key=OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
            focus_poradi=1,
        )

        agenda = [
            item
            for item in get_agenda_items()
            if item.identity_key == polozka.identity_key
        ]
        self.assertEqual(len(agenda), 1)
        self.assertIs(agenda[0].attention.item_type, polozka.item_type)
        agenda_okno = MagicMock()
        MainWindow._open_attention_item(agenda_okno, agenda[0].attention)
        agenda_okno._open_accident_reporting_by_id.assert_called_once_with(
            accident_id,
            focus_obligation_key=OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
            focus_poradi=1,
        )

        dialog = self._dialog(
            accident_id,
            focus_obligation_key=OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
            focus_poradi=1,
        )
        self.assertFalse(dialog._vyvojovy_nahled)
        self.assertNotIn(NAHLED_BEZPECNOSTNI_VETA, self._texty(dialog))
        blok = next(
            kandidat
            for kandidat in dialog.nahled_bloky
            if getattr(kandidat, "je_aktualizace", False) and kandidat.poradi == 1
        )
        formular = next(
            radek
            for radek in dialog._evidence_formulare
            if radek.get("klic") == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL
            and radek.get("version_id") == blok.verze_id
            and not radek.get("prijemce")
        )
        blok.nastav_rozbaleni(False)
        dialog._zamirit_na_povinnost()
        self.assertTrue(blok.je_rozbaleny())
        dialog.show()
        QApplication.instance().processEvents()
        fokus = dialog.focusWidget()
        self.assertTrue(
            fokus is formular["datum"] or formular["datum"].isAncestorOf(fokus)
        )
        dialog.close()

    def _start(self) -> None:
        from core.database.database_initializer import (
            run_kniha_urazu_release_4_3_1_updates,
        )

        run_kniha_urazu_release_4_3_1_updates()

    def _accident(
        self,
        *,
        number: str = "3/2026",
        year: int = 2026,
        accident_date: date | None = date(2026, 3, 1),
        dpn_do: date | None = date(2026, 3, 20),
        send_date: str = "2026-03-10",
        extra: dict | None = None,
        s_historii: bool = True,
    ) -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        zaslani = []
        ohlaseni = []
        if send_date:
            zaslani.append(self._radek(OBLIGATION_OIP_OBU_ZASLANI, datum=send_date))
        if s_historii:
            ohlaseni.append(
                self._radek(OBLIGATION_OO_OHLASENI, datum="2026-03-02", upresneni=_HISTORIE)
            )
            zaslani.append(
                self._radek(OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, upresneni=_HISTORIE)
            )
            zaslani.append(
                self._radek(OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI, datum="2026-03-11")
            )
            zaslani.append(
                self._radek(
                    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
                    upresneni=_HISTORIE,
                )
            )
        payload = {"admin_ohlaseni": ohlaseni, "admin_zaslani": zaslani}
        if extra is not None:
            payload = extra
        with self.session.transaction() as session:
            accident = Accident(
                number=number,
                year=year,
                jmeno_prijmeni="Jan Novák",
                accident_date=accident_date,
                dpn_od=date(2026, 3, 2) if dpn_do is not None else None,
                dpn_do=dpn_do,
                druh_urazu=_DRUH,
            )
            session.add(accident)
            session.flush()
            session.add(
                AccidentInvestigation(
                    accident_id=accident.id,
                    zajisteni_dukazu_json=json.dumps(payload, ensure_ascii=False),
                )
            )
            session.commit()
            return int(accident.id)

    def _radek(self, key: str, *, datum: str = "", upresneni: str = "") -> dict:
        return {
            "key": key,
            "nazev": OBLIGATION_LABELS.get(key, key),
            "predano": False,
            "kompletni": False,
            "datum": datum,
            "cas": "",
            "zpusob": "",
            "upresneni": upresneni,
            "lhuta": "",
        }

    def _vlozit_cizi_verzi(self, accident_id: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            cursor = connection.execute(
                """
                INSERT INTO accident_record_versions (
                    accident_id, poradi, druh, stav, poznamka_zjisteni, vznik_migraci
                ) VALUES (?, 1, 'aktualizace', 'neodeslana', '', 0)
                """,
                (accident_id,),
            )
            connection.execute(
                """
                INSERT INTO accident_record_obligations (
                    version_id, klic, nazev, sekce, predano, kompletni,
                    lhuta, datum, cas, zpusob, upresneni, ovlivnuje_splneni
                ) VALUES (?, ?, 'Portál', '', 0, 0, '2026-03-04', '', '', '', '', 1)
                """,
                (int(cursor.lastrowid), OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL),
            )
            connection.commit()
        finally:
            connection.close()

    def _dialog(self, accident_id: int, **kwargs):
        from PySide6.QtWidgets import QApplication, QMessageBox

        from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog

        QApplication.instance() or QApplication([])
        accident = accident_service.repository.get_by_id(accident_id)
        with (
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
            patch.object(QMessageBox, "critical", return_value=QMessageBox.StandardButton.Ok),
            patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok),
            patch.object(SetreniDialog, "_show_save_confirmation", return_value=None),
        ):
            return SetreniDialog(accident=accident, **kwargs)

    def _texty(self, dialog) -> list[str]:
        from PySide6.QtWidgets import QLabel

        return [label.text() for label in dialog.findChildren(QLabel)]

    def _skupiny(self, dialog):
        from PySide6.QtWidgets import QGroupBox

        return dialog.findChildren(QGroupBox)

    def _oznaceni(self, dialog) -> list[str]:
        from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import RozbalovaciBlok

        return [blok._oznaceni for blok in dialog.findChildren(RozbalovaciBlok)]

    def _ma_tlacitko_aktualizace(self, dialog) -> bool:
        from PySide6.QtWidgets import QPushButton

        return any(
            tlacitko.text() in ("+ Přidat aktualizaci", "+ Přidat důvod")
            and not tlacitko.isHidden()
            for tlacitko in dialog.findChildren(QPushButton)
        )

    def _priznak(self) -> bool:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT 1 FROM data_migration_flags WHERE name = ?",
                (MIGRACE_VERZI_ZAZNAMU,),
            ).fetchone()
        finally:
            connection.close()
        return row is not None

    def _poradi(self, accident_id: int) -> list[int]:
        connection = sqlite3.connect(str(self.database))
        try:
            rows = connection.execute(
                """
                SELECT poradi FROM accident_record_versions
                WHERE accident_id = ? ORDER BY poradi
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()
        return [int(row[0]) for row in rows]

    def _json(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                """
                SELECT zajisteni_dukazu_json FROM accident_investigations
                WHERE accident_id = ?
                """,
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()
        return row[0]

    def _dpn_do(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()
        return str(row[0])[:10]

    def _obdobi(self, accident_id: int) -> list[int]:
        connection = sqlite3.connect(str(self.database))
        try:
            rows = connection.execute(
                """
                SELECT id FROM accident_dpn_periods
                WHERE accident_id = ? ORDER BY id
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()
        return [int(row[0]) for row in rows]

    def _sloty(self, accident_id: int) -> list[str]:
        connection = sqlite3.connect(str(self.database))
        try:
            rows = connection.execute(
                """
                SELECT r.klic_zmeny
                FROM accident_record_version_reasons r
                JOIN accident_record_versions v ON v.id = r.version_id
                WHERE v.accident_id = ? AND r.aktivni = 1
                ORDER BY r.id
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()
        return [rozlozit_klic_zmeny(row[0]).slot for row in rows]

    def _nastav_lhutu(self, accident_id: int, klic: str, lhuta: str) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                UPDATE accident_record_obligations
                SET lhuta = ?
                WHERE klic = ? AND version_id IN (
                    SELECT id FROM accident_record_versions
                    WHERE accident_id = ? AND druh = 'aktualizace'
                )
                """,
                (lhuta, klic, accident_id),
            )
            connection.commit()
        finally:
            connection.close()

    def _lhuta(self, accident_id: int, klic: str) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                """
                SELECT o.lhuta
                FROM accident_record_obligations o
                JOIN accident_record_versions v ON v.id = o.version_id
                WHERE v.accident_id = ? AND v.druh = 'aktualizace' AND o.klic = ?
                """,
                (accident_id, klic),
            ).fetchone()
        finally:
            connection.close()
        return row[0]

    def _identity_povinnosti(self) -> bool:
        return any(
            (item.identity_key or "").startswith("accident-record-obligation:")
            for item in get_attention_items()
        )

    def _zalohy_verzi(self) -> list[Path]:
        return sorted(self.storage.backups_dir.glob(f"{ZALOHA_VERZI_PREFIX}-*.mbbackup"))
