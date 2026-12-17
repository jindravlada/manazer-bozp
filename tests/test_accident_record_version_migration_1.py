"""Převod historické aktualizace záznamu. Ostrá databáze se neotevírá.

Standardní aktualizace databáze převod spustí jednou. Samotné založení
schématu ho nespouští. JSON zůstává uložený.
"""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from core.backup.package_create import DATABASE_ARCHIVE_NAME
from core.backup.package_restore import restore_instance_backup
from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
    KOD_DALSI_VYSKYT,
    KOD_NEROZPOZNANY,
    KOD_SOUHRNNY,
    MIGRACE_VERZI_ZAZNAMU,
    PROTOKOL_NAZEV,
    MigraceVerziChyba,
    migrovat_historii_verzi_zaznamu,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    DPN_RECORD_UPDATE_KEY,
    METHOD_PORTAL_SUIP,
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    OBLIGATION_AKTUALIZACE_POLICIE,
    OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
    OBLIGATION_AKTUALIZACE_ZP,
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
    OBLIGATION_LABELS,
    OBLIGATION_VYHOTOVENI_ZAZNAMU,
    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
    OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI,
    RECORD_DUTY_GENERATION_COMBINED,
    RECORD_DUTY_GENERATION_KEY,
    SECTION_ZAKONNA_POJISTOVNA,
    SITUACE_CIZI_ZAMESTNANEC_NA_NASEM,
)

_DRUH_NAD_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_KLIC_PODPISU = "podepsany_aktualizovany_zaznam"


class AccidentRecordVersionMigrationTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-migration-"))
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
        self.settings = self.home / "settings.json"
        self.settings.write_text("{}\n", encoding="utf-8")
        from core.database.database_initializer import initialize_database

        initialize_database()

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_prazdna_priprava_nevytvori_aktualizaci(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 10),
            rows=[
                self._row(
                    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                    zpusob=METHOD_PORTAL_SUIP,
                )
            ],
        )
        result = migrovat_historii_verzi_zaznamu()
        self.assertTrue(result.provedeno)
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(result.pocet_aktualizaci, 0)

    def test_vznikla_povinnost_po_odeslani_zaznamu(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 20),
            send_date="2026-03-10",
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._verze(accident_id)[1][1], "neodeslana")
        self.assertIsNone(self._verze(accident_id)[1][2])
        self.assertEqual(self._verze(accident_id)[1][3], "")
        self.assertIsNone(self._verze(accident_id)[1][4])
        self.assertEqual(self._verze(accident_id)[1][5], 1)
        self.assertEqual(self._povinnosti_prvotniho(accident_id), [])
        portal = self._povinnost(accident_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        self.assertEqual(portal["datum"], "")
        self.assertEqual(portal["zpusob"], "")
        self.assertEqual(portal["predano"], 0)
        self.assertIn(_KLIC_PODPISU, self._klice(accident_id))
        self.assertNotIn(OBLIGATION_AKTUALIZACE_POLICIE, self._klice(accident_id))
        pojistovna = self._povinnost(accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU)
        self.assertEqual(pojistovna["lhuta"], "")
        self.assertEqual(pojistovna["datum"], "")
        self.assertEqual(pojistovna["predano"], 0)
        self.assertNotIn(OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI, self._klice(accident_id))
        self.assertEqual(self._duvody(accident_id), 0)

    def test_ukonceni_dpn_pred_odeslanim_nevytvori_prazdnou_aktualizaci(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 5),
            send_date="2026-03-10",
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(accident_id), [])

    def test_shodne_datum_zachova_dosavadni_povinnost(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 10),
            send_date="2026-03-10",
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(accident_id)[1][0], 1)

    def test_chybejici_datum_odeslani_pri_splneni(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 10),
            rows=[self._row(OBLIGATION_OIP_OBU_ZASLANI, predano=True)],
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(accident_id)[1][1], "neodeslana")

    def test_historie_bez_odeslani_prvotniho_zaznamu(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 10),
            rows=[
                self._row(
                    OBLIGATION_AKTUALIZACE_ZP,
                    datum="2026-03-12",
                    cas="09:15",
                    zpusob="Datová schránka",
                    upresneni="číslo podání 45",
                    lhuta="2026-03-18",
                    predano=True,
                )
            ],
        )
        original = self._json(accident_id)
        migrovat_historii_verzi_zaznamu()
        duty = self._povinnost(accident_id, OBLIGATION_AKTUALIZACE_ZP)
        self.assertEqual(duty["datum"], "2026-03-12")
        self.assertEqual(duty["cas"], "09:15")
        self.assertEqual(duty["zpusob"], "Datová schránka")
        self.assertEqual(duty["upresneni"], "číslo podání 45")
        self.assertEqual(duty["lhuta"], "2026-03-18")
        self.assertEqual(duty["predano"], 1)
        self.assertEqual(self._json(accident_id), original)
        self.assertNotIn(OBLIGATION_OIP_OBU_ZASLANI, self._klice(accident_id))

    def test_kompletni_a_castecne_splneni_a_podpisy(self) -> None:
        complete_id = self._accident(
            number="3/2026",
            dpn_do=date(2026, 4, 10),
            send_date="2026-04-01",
            rows=self._done_updates(),
            signed=True,
            signed_date="2026-04-03",
        )
        partial_id = self._accident(
            number="4/2026",
            dpn_do=date(2026, 5, 10),
            send_date="2026-05-01",
            rows=[
                self._row(
                    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                    datum="2026-05-02",
                    upresneni="podání 9",
                )
            ],
            extra={
                DPN_RECORD_UPDATE_KEY: {
                    "portal_suip_done": True,
                    "portal_suip_date": "1999-01-01",
                    "signed_record_done": True,
                    "signed_record_date": "2026-05-04",
                }
            },
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(complete_id)[1][1], "splnena")
        self.assertEqual(self._povinnost(complete_id, _KLIC_PODPISU)["datum"], "2026-04-03")
        self.assertEqual(self._povinnost(complete_id, _KLIC_PODPISU)["predano"], 1)
        self.assertEqual(self._verze(partial_id)[1][1], "odeslana")
        self.assertEqual(
            self._povinnost(partial_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)["datum"],
            "2026-05-02",
        )
        self.assertEqual(
            self._povinnost(partial_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)["upresneni"],
            "podání 9",
        )
        self.assertEqual(self._povinnost(partial_id, _KLIC_PODPISU)["datum"], "2026-05-04")
        self.assertNotEqual(
            self._povinnost(partial_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)["datum"],
            "1999-01-01",
        )

    def test_nerelevantni_vyplnena_povinnost_zustane(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 20),
            send_date="2026-03-01",
            rows=self._done_updates()
            + [
                self._row(
                    OBLIGATION_AKTUALIZACE_POLICIE,
                    upresneni="poznámka k policii",
                )
            ],
            signed=True,
            signed_date="2026-03-05",
        )
        migrovat_historii_verzi_zaznamu()
        police = self._povinnost(accident_id, OBLIGATION_AKTUALIZACE_POLICIE)
        self.assertEqual(police["upresneni"], "poznámka k policii")
        self.assertEqual(police["predano"], 0)
        self.assertEqual(self._verze(accident_id)[1][1], "splnena")

    def test_duplicitni_a_nerozpoznane_radky_migraci_nezastavi(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 20),
            send_date="2026-03-01",
            ohlaseni=[
                self._row(OBLIGATION_AKTUALIZACE_ZP, datum="2026-03-11"),
                {
                    "nazev": "Aktualizace záznamu po ukončení DPN",
                    "datum": "2026-01-01",
                    "predano": True,
                },
            ],
            rows=[
                self._row(OBLIGATION_AKTUALIZACE_ZP, datum="2019-11-11"),
                {"section": "aktualizace_po_dpn", "datum": "2026-02-02", "predano": True},
            ],
        )
        original = self._json(accident_id)
        result = migrovat_historii_verzi_zaznamu()
        self.assertEqual(
            self._povinnost(accident_id, OBLIGATION_AKTUALIZACE_ZP)["datum"],
            "2026-03-11",
        )
        self.assertNotIn("aktualizace_zaznamu_po_dpn", self._klice(accident_id))
        kody = {item.kod for item in result.ignorovane}
        self.assertEqual(
            kody,
            {KOD_DALSI_VYSKYT, KOD_SOUHRNNY, KOD_NEROZPOZNANY},
        )
        protocol = (self.storage.logs_dir / PROTOKOL_NAZEV).read_text(encoding="utf-8")
        self.assertNotIn("2019-11-11", protocol)
        self.assertNotIn("Jan Novák", protocol)
        self.assertEqual(self._json(accident_id), original)

    def test_starsi_uraz_a_chybejici_datum_zustanou(self) -> None:
        old_id = self._accident(
            number="1/2025",
            year=2025,
            accident_date=date(2025, 12, 1),
            dpn_do=date(2025, 12, 20),
            send_date="2025-12-05",
            rows=[self._row(OBLIGATION_AKTUALIZACE_ZP, datum="2025-12-21", predano=True)],
        )
        unknown_id = self._accident(
            number="2/2026",
            accident_date=None,
            dpn_do=date(2026, 2, 10),
            send_date="2026-02-01",
            rows=[self._row(OBLIGATION_AKTUALIZACE_ZP, datum="2026-02-11", predano=True)],
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(old_id), [])
        self.assertEqual(self._verze(unknown_id), [])

    def test_uzavreny_uraz_se_neotevira_a_json_zustane(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 3, 20),
            send_date="2026-03-01",
            closed=True,
            rows=[self._row(OBLIGATION_AKTUALIZACE_ZP, datum="2026-03-15", predano=True)],
            extra={
                "admin_pripad_uzavren": "ANO",
                "admin_ukonceni": "2026-03-25",
                "dpn_care_return": {"return_mode": "beze změny"},
            },
        )
        self._insert_period(accident_id)
        original = self._json(accident_id)
        migrovat_historii_verzi_zaznamu()
        connection = sqlite3.connect(str(self.database))
        try:
            closed = connection.execute(
                "SELECT closed, druh_urazu FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
            tasks = connection.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            periods = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_periods"
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(closed[0], 1)
        self.assertEqual(closed[1], _DRUH_NAD_3)
        self.assertEqual(tasks, 0)
        self.assertEqual(periods, 1)
        self.assertEqual(self._json(accident_id), original)
        self.assertIn('"admin_ukonceni": "2026-03-25"', original)
        self.assertEqual(len(self._verze(accident_id)), 2)

    def test_tabulka_obdobi_neni_zdroj(self) -> None:
        accident_id = self._accident(dpn_do=date(2026, 3, 20))
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_dpn_record_updates(accident_id, period_id, poradi) "
                "VALUES (?, NULL, 1)",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(accident_id), [])
        connection = sqlite3.connect(str(self.database))
        try:
            left = connection.execute(
                "SELECT COUNT(*) FROM accident_dpn_record_updates"
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(left, 1)

    def test_opakovani_nevytvori_duplicitu(self) -> None:
        accident_id = self._accident(dpn_do=date(2026, 3, 20), send_date="2026-03-01")
        first = migrovat_historii_verzi_zaznamu()
        second = migrovat_historii_verzi_zaznamu()
        self.assertTrue(first.provedeno)
        self.assertTrue(second.jiz_dokonceno)
        self.assertEqual(len(self._verze(accident_id)), 2)

    def test_chyba_uprostred_a_pri_overeni_vrati_transakci(self) -> None:
        accident_id = self._accident(dpn_do=date(2026, 3, 20), send_date="2026-03-01")
        with patch(
            "moduly.kniha_urazu.sluzby.accident_record_version_migration._vlozit_uraz",
            side_effect=RuntimeError("uprostred"),
        ):
            with self.assertRaises(RuntimeError):
                migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(accident_id), [])
        self.assertFalse(self._priznak())

        with patch(
            "moduly.kniha_urazu.sluzby.accident_record_version_migration._overit_prevod",
            side_effect=RuntimeError("overeni"),
        ):
            with self.assertRaises(RuntimeError):
                migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(accident_id), [])
        self.assertFalse(self._priznak())

        migrovat_historii_verzi_zaznamu()
        self.assertEqual(len(self._verze(accident_id)), 2)
        self.assertTrue(self._priznak())

    def test_existujici_verze_bez_priznaku_se_neprepisuji(self) -> None:
        accident_id = self._accident(
            number="8/2025",
            year=2025,
            accident_date=date(2025, 6, 1),
            dpn_do=date(2025, 6, 20),
            send_date="2025-06-02",
        )
        new_id = self._accident(
            number="9/2026",
            dpn_do=date(2026, 7, 20),
            send_date="2026-07-01",
        )
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_record_versions(accident_id, poradi, druh) "
                "VALUES (?, 0, 'prvotni')",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(MigraceVerziChyba):
            migrovat_historii_verzi_zaznamu()
        self.assertEqual(len(self._verze(accident_id)), 1)
        self.assertEqual(self._verze(new_id), [])
        self.assertFalse(self._priznak())

    def test_shodne_existujici_verze_se_nezdvoji(self) -> None:
        accident_id = self._accident(dpn_do=date(2026, 3, 20), send_date="2026-03-01")
        migrovat_historii_verzi_zaznamu()
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "DELETE FROM data_migration_flags WHERE name = ?",
                (MIGRACE_VERZI_ZAZNAMU,),
            )
            connection.commit()
        finally:
            connection.close()
        again = migrovat_historii_verzi_zaznamu()
        self.assertTrue(again.provedeno)
        self.assertEqual(len(self._verze(accident_id)), 2)
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "DELETE FROM data_migration_flags WHERE name = ?",
                (MIGRACE_VERZI_ZAZNAMU,),
            )
            connection.execute(
                """
                UPDATE accident_record_obligations
                SET datum = '2026-08-08'
                WHERE klic = ?
                """,
                (OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,),
            )
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(MigraceVerziChyba):
            migrovat_historii_verzi_zaznamu()
        self.assertEqual(
            self._povinnost(accident_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)["datum"],
            "2026-08-08",
        )
        self.assertFalse(self._priznak())

    def test_zaloha_a_obnova(self) -> None:
        accident_id = self._accident(dpn_do=date(2026, 3, 20), send_date="2026-03-01")
        original = self._json(accident_id)
        result = migrovat_historii_verzi_zaznamu()
        self.assertIsNotNone(result.zaloha)
        self.assertTrue(result.zaloha.is_file())
        self.session.dispose_database_engine()
        with zipfile.ZipFile(result.zaloha) as archive:
            archived = self.home / "snapshot.db"
            archived.write_bytes(archive.read(DATABASE_ARCHIVE_NAME))
        check = sqlite3.connect(str(archived))
        try:
            before = check.execute(
                "SELECT COUNT(*) FROM accident_record_versions"
            ).fetchone()[0]
        finally:
            check.close()
        self.assertEqual(before, 0)
        restore_instance_backup(
            result.zaloha,
            workspace_root=self.storage.base,
            settings_path=self.settings,
        )
        connection = sqlite3.connect(str(self.database))
        try:
            restored_json = connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
            restored_versions = connection.execute(
                "SELECT COUNT(*) FROM accident_record_versions"
            ).fetchone()[0]
            flag = connection.execute(
                "SELECT COUNT(*) FROM data_migration_flags WHERE name = ?",
                (MIGRACE_VERZI_ZAZNAMU,),
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(restored_json, original)
        self.assertEqual(restored_versions, 0)
        self.assertEqual(flag, 0)

    def test_start_aplikace_dokonci_migraci_jednou(self) -> None:
        accident_id = self._accident(dpn_do=date(2026, 3, 20), send_date="2026-03-01")
        from core.database.database_initializer import (
            initialize_database,
            run_kniha_urazu_release_4_3_1_updates,
        )

        puvodni = self._json(accident_id)
        initialize_database()
        self.assertEqual(self._verze(accident_id), [])
        self.assertFalse(self._priznak())
        run_kniha_urazu_release_4_3_1_updates()
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertTrue(self._priznak())
        self.assertEqual(self._json(accident_id), puvodni)
        run_kniha_urazu_release_4_3_1_updates()
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._json(accident_id), puvodni)

    def test_kombinovana_generace_bere_spolecne_odeslani(self) -> None:
        accident_id = self._accident(
            dpn_do=date(2026, 6, 20),
            rows=[
                self._row(OBLIGATION_VYHOTOVENI_ZAZNAMU, datum="2026-06-01"),
                self._row(OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU, datum="2026-06-02"),
            ],
            extra={RECORD_DUTY_GENERATION_KEY: RECORD_DUTY_GENERATION_COMBINED},
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(len(self._verze(accident_id)), 2)

    def test_historicke_doplneni_pojistovny_se_prenese_a_json_zustane(self) -> None:
        accident_id = self._accident(
            number="11/2026",
            dpn_do=date(2026, 3, 20),
            send_date="2026-03-01",
            rows=[
                self._row(
                    OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI,
                    datum="2026-03-05",
                    zpusob="Datová schránka",
                    upresneni="PU 77",
                    predano=True,
                ),
                self._row(
                    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
                    datum="2026-03-18",
                    cas="11:20",
                    zpusob="Listinná podoba",
                    upresneni="předáno na pobočce",
                    lhuta="2026-04-01",
                    predano=True,
                ),
                self._row(
                    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
                    datum="2026-09-09",
                    predano=True,
                ),
            ],
        )
        original = self._json(accident_id)
        result = migrovat_historii_verzi_zaznamu()
        duty = self._povinnost(accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU)
        self.assertEqual(duty["datum"], "2026-03-18")
        self.assertEqual(duty["cas"], "11:20")
        self.assertEqual(duty["zpusob"], "Listinná podoba")
        self.assertEqual(duty["upresneni"], "předáno na pobočce")
        self.assertEqual(duty["lhuta"], "")
        self.assertEqual(duty["predano"], 1)
        self.assertEqual(
            self._povinnost_meta(accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU),
            (
                OBLIGATION_LABELS[OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU],
                SECTION_ZAKONNA_POJISTOVNA,
                1,
            ),
        )
        self.assertEqual(
            self._pocet_klice(accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU),
            1,
        )
        self.assertNotIn(OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI, self._klice(accident_id))
        self.assertEqual(self._json(accident_id), original)
        self.assertIn(
            (accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU, KOD_DALSI_VYSKYT),
            [(item.accident_id, item.klic, item.kod) for item in result.ignorovane],
        )

    def test_nesplnene_doplneni_brani_stavu_splnena(self) -> None:
        accident_id = self._accident(
            number="12/2026",
            dpn_do=date(2026, 4, 10),
            send_date="2026-04-01",
            rows=[
                row
                for row in self._done_updates()
                if row["key"] != OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU
            ],
            signed=True,
            signed_date="2026-04-03",
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(accident_id)[1][1], "odeslana")
        duty = self._povinnost(accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU)
        self.assertEqual(duty["datum"], "")
        self.assertEqual(duty["lhuta"], "")
        self.assertEqual(duty["predano"], 0)

    def test_samotne_doplneni_pojistovny_nezalozi_aktualizaci(self) -> None:
        accident_id = self._accident(
            number="13/2026",
            dpn_do=date(2026, 3, 10),
            rows=[
                self._row(
                    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
                    datum="2026-03-12",
                    predano=True,
                )
            ],
        )
        original = self._json(accident_id)
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._json(accident_id), original)

    def test_cizi_zamestnanec_si_ponecha_doplneni_bez_vlivu_na_splneni(self) -> None:
        accident_id = self._accident(
            number="14/2026",
            dpn_do=date(2026, 3, 20),
            rows=[
                self._row(OBLIGATION_AKTUALIZACE_ZP, datum="2026-03-12", predano=True),
                self._row(
                    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
                    datum="2026-03-15",
                    zpusob="E-mail",
                    predano=True,
                ),
            ],
            cizi=True,
        )
        original = self._json(accident_id)
        migrovat_historii_verzi_zaznamu()
        duty = self._povinnost(accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU)
        self.assertEqual(duty["datum"], "2026-03-15")
        self.assertEqual(duty["zpusob"], "E-mail")
        self.assertEqual(duty["lhuta"], "")
        self.assertEqual(
            self._povinnost_meta(accident_id, OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU)[2],
            0,
        )
        self.assertNotIn(OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI, self._klice(accident_id))
        self.assertEqual(self._json(accident_id), original)

    def test_existujici_verze_neprevezme_doplneni_pojistovny(self) -> None:
        accident_id = self._accident(
            number="15/2026",
            dpn_do=date(2026, 3, 20),
            send_date="2026-03-01",
            rows=[
                self._row(
                    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
                    datum="2026-03-18",
                    predano=True,
                )
            ],
        )
        original = self._json(accident_id)
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_record_versions(accident_id, poradi, druh) "
                "VALUES (?, 0, 'prvotni')",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(MigraceVerziChyba):
            migrovat_historii_verzi_zaznamu()
        self.assertEqual(len(self._verze(accident_id)), 1)
        self.assertEqual(self._json(accident_id), original)
        self.assertFalse(self._priznak())

    def _accident(
        self,
        *,
        number: str = "3/2026",
        year: int = 2026,
        accident_date: date | None = date(2026, 3, 1),
        dpn_do: date | None = None,
        send_date: str = "",
        rows: list | None = None,
        ohlaseni: list | None = None,
        signed: bool = False,
        signed_date: str = "",
        closed: bool = False,
        cizi: bool = False,
        extra: dict | None = None,
    ) -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        zaslani = list(rows or [])
        if send_date:
            zaslani.append(self._row(OBLIGATION_OIP_OBU_ZASLANI, datum=send_date))
        payload = {
            "admin_ohlaseni": list(ohlaseni or []),
            "admin_zaslani": zaslani,
        }
        if signed or signed_date:
            payload[DPN_RECORD_UPDATE_KEY] = {
                "signed_record_done": signed,
                "signed_record_date": signed_date or None,
            }
        if extra:
            payload.update(extra)
        with self.session.get_session() as session:
            accident = Accident(
                number=number,
                year=year,
                jmeno_prijmeni="Jan Novák",
                accident_date=accident_date,
                dpn_od=date(2026, 3, 2) if accident_date else None,
                dpn_do=dpn_do,
                druh_urazu=_DRUH_NAD_3,
                dalsi_zamestnavatel_typ=(
                    SITUACE_CIZI_ZAMESTNANEC_NA_NASEM if cizi else ""
                ),
                closed=closed,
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

    def _row(self, key: str, **fields) -> dict:
        row = {
            "key": key,
            "nazev": fields.pop("nazev", key),
            "section": "aktualizace_po_dpn"
            if key.startswith("aktualizace_")
            else "odeslani",
            "predano": False,
            "kompletni": False,
            "lhuta": "",
            "datum": "",
            "cas": "",
            "zpusob": "",
            "upresneni": "",
        }
        row.update(fields)
        return row

    def _done_updates(self) -> list[dict]:
        return [
            self._row(OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, datum="2026-04-02", predano=True),
            self._row(OBLIGATION_AKTUALIZACE_ZP, datum="2026-04-04", predano=True),
            self._row(
                OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
                datum="2026-04-04",
                predano=True,
            ),
            self._row("aktualizace_oo", datum="2026-04-04", predano=True),
            self._row(
                OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
                datum="2026-04-04",
                predano=True,
                nazev=OBLIGATION_LABELS[OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU],
                section=SECTION_ZAKONNA_POJISTOVNA,
            ),
        ]

    def _insert_period(self, accident_id: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_dpn_periods(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2026-04-01', '2026-04-03')",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()

    def _json(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _verze(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT poradi, stav, datum_zjisteni, poznamka_zjisteni, zalozeno,
                       vznik_migraci
                FROM accident_record_versions
                WHERE accident_id = ?
                ORDER BY poradi
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _povinnost(self, accident_id: int, key: str) -> dict:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                """
                SELECT predano, kompletni, lhuta, datum, cas, zpusob, upresneni
                FROM accident_record_obligations
                WHERE klic = ?
                  AND version_id IN (
                      SELECT id FROM accident_record_versions
                      WHERE accident_id = ? AND poradi = 1
                  )
                """,
                (key, accident_id),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return {
            "predano": row[0],
            "kompletni": row[1],
            "lhuta": row[2],
            "datum": row[3],
            "cas": row[4],
            "zpusob": row[5],
            "upresneni": row[6],
        }

    def _povinnost_meta(self, accident_id: int, key: str) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                """
                SELECT nazev, sekce, ovlivnuje_splneni
                FROM accident_record_obligations
                WHERE klic = ?
                  AND version_id IN (
                      SELECT id FROM accident_record_versions
                      WHERE accident_id = ? AND poradi = 1
                  )
                """,
                (key, accident_id),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return (row[0], row[1], row[2])

    def _pocet_klice(self, accident_id: int, key: str) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT COUNT(*) FROM accident_record_obligations
                WHERE klic = ?
                  AND version_id IN (
                      SELECT id FROM accident_record_versions WHERE accident_id = ?
                  )
                """,
                (key, accident_id),
            ).fetchone()[0]
        finally:
            connection.close()

    def _klice(self, accident_id: int) -> set[str]:
        connection = sqlite3.connect(str(self.database))
        try:
            rows = connection.execute(
                """
                SELECT klic FROM accident_record_obligations
                WHERE version_id IN (
                    SELECT id FROM accident_record_versions WHERE accident_id = ?
                )
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()
        return {row[0] for row in rows}

    def _povinnosti_prvotniho(self, accident_id: int) -> list:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT id FROM accident_record_obligations
                WHERE version_id IN (
                    SELECT id FROM accident_record_versions
                    WHERE accident_id = ? AND poradi = 0
                )
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _duvody(self, accident_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT COUNT(*) FROM accident_record_version_reasons
                WHERE version_id IN (
                    SELECT id FROM accident_record_versions WHERE accident_id = ?
                )
                """,
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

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
