"""Servis verzí záznamu. Ostrá databáze se neotevírá.

Samočinné založení schématu migraci nespouští.
"""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
    MIGRACE_VERZI_ZAZNAMU,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    CHYBA_KLIC_KONZISTENCE,
    CHYBA_NEODESLANO,
    CHYBA_POZNAMKA,
    CHYBA_REZIM,
    VerzeZaznamuChyba,
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
    OBLIGATION_VYHOTOVENI_ZAZNAMU,
    RECORD_DUTY_GENERATION_COMBINED,
    RECORD_DUTY_GENERATION_KEY,
)

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_CAS = datetime(2026, 4, 1, 8, 30, 0)
_CAS_POZDEJI = datetime(2026, 5, 1, 9, 0, 0)


class AccidentRecordVersionServiceTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-service-"))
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
        self.service = accident_record_version_service
        from core.database.database_initializer import initialize_database

        initialize_database()

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_prvni_aktualizace_zalozi_referencni_zaznam(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        with patch(self._cas, return_value=_CAS):
            vysledek = self._zmena(accident_id, "zmena-1", duvod="Ukončení DPN")

        self.assertTrue(vysledek.nova_verze)
        self.assertTrue(vysledek.novy_duvod)
        self.assertEqual(vysledek.verze.poradi, 1)
        self.assertEqual(vysledek.verze.druh, "aktualizace")
        self.assertEqual(vysledek.verze.stav, "neodeslana")
        self.assertIsNone(vysledek.verze.datum_zjisteni)
        self.assertEqual(vysledek.verze.poznamka_zjisteni, "")
        self.assertEqual(vysledek.verze.zalozeno, _CAS)
        self.assertFalse(vysledek.verze.vznik_migraci)
        self.assertEqual(self._radky(accident_id), [
            (0, "prvotni", "neodeslana", None, "", _CAS, 0),
            (1, "aktualizace", "neodeslana", None, "", _CAS, 0),
        ])
        self.assertEqual(self._duvody(vysledek.referencni_id), [])
        self.assertEqual(self._povinnosti(vysledek.referencni_id), 0)
        self.assertIn("aktualizace_oip_obu_portal", self._klice_povinnosti(vysledek.verze.id))
        self.assertEqual(self._duvody(vysledek.verze.id), [("dpn", "Ukončení DPN", "zmena-1")])

    def test_dalsi_zmena_pouzije_existujici_referenci(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        prvni = self._zmena(accident_id, "zmena-1")
        druha = self._zmena(accident_id, "zmena-2", duvod="Další DPN")

        self.assertEqual(prvni.referencni_id, druha.referencni_id)
        self.assertFalse(druha.nova_verze)
        self.assertEqual(druha.verze.id, prvni.verze.id)
        self.assertEqual([row[0] for row in self._radky(accident_id)], [0, 1])
        self.assertEqual(
            self._duvody(prvni.verze.id),
            [("dpn", "Ukončení DPN", "zmena-1"), ("dpn", "Další DPN", "zmena-2")],
        )

    def test_urazy_maji_samostatne_cislovani(self) -> None:
        prvni = self._accident(number="1/2026", send_date="2026-03-10")
        druhy = self._accident(number="2/2026", send_date="2026-03-11")
        self._zmena(prvni, "spolecny")
        self._zmena(druhy, "spolecny")
        self._stav(self._aktualizace(prvni), "odeslana")
        dalsi = self._zmena(prvni, "dalsi")

        self.assertEqual([row[0] for row in self._radky(prvni)], [0, 1, 2])
        self.assertEqual([row[0] for row in self._radky(druhy)], [0, 1])
        self.assertEqual(dalsi.verze.poradi, 2)
        self.assertEqual(self._duvody(self._aktualizace(druhy)), [("dpn", "Ukončení DPN", "spolecny")])

    def test_neodeslana_aktualizace_prijme_dalsi_duvod_stejneho_typu(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        with patch(self._cas, return_value=_CAS):
            prvni = self._zmena(
                accident_id,
                "zmena-1",
                datum_zjisteni=date(2026, 4, 2),
                poznamka_zjisteni="První zjištění",
            )
        with patch(self._cas, return_value=_CAS_POZDEJI):
            druha = self._zmena(
                accident_id,
                "zmena-2",
                duvod="Ukončení DPN",
                datum_zjisteni=date(2026, 5, 2),
                poznamka_zjisteni="Nemá se přepsat",
            )

        self.assertFalse(druha.nova_verze)
        self.assertTrue(druha.novy_duvod)
        self.assertEqual(druha.verze.zalozeno, _CAS)
        self.assertEqual(druha.verze.datum_zjisteni, date(2026, 4, 2))
        self.assertEqual(druha.verze.poznamka_zjisteni, "První zjištění")
        self.assertEqual(len(self._duvody(prvni.verze.id)), 2)

    def test_stejny_klic_nezalozi_duvod_znovu(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        prvni = self._zmena(accident_id, "zmena-1", duvod="Ukončení DPN")
        self._stav(prvni.verze.id, "odeslana")
        opakovani = self._zmena(accident_id, "zmena-1", duvod="Ukončení DPN")

        self.assertFalse(opakovani.nova_verze)
        self.assertFalse(opakovani.novy_duvod)
        self.assertEqual(opakovani.duvod.id, prvni.duvod.id)
        self.assertEqual(opakovani.duvod.duvod, "Ukončení DPN")
        self.assertEqual([row[0] for row in self._radky(accident_id)], [0, 1])

    def test_stejny_klic_se_shodnym_puvodem_a_textem_nic_nezalozi(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        prvni = self._zmena(accident_id, "zmena-1", puvod="dpn", duvod="Ukončení DPN")
        opakovani = self._zmena(accident_id, "zmena-1", puvod="dpn", duvod="Ukončení DPN")

        self.assertFalse(opakovani.nova_verze)
        self.assertFalse(opakovani.novy_duvod)
        self.assertEqual(opakovani.duvod.id, prvni.duvod.id)
        self.assertEqual(self._duvody(prvni.verze.id), [("dpn", "Ukončení DPN", "zmena-1")])

    def test_stejny_klic_s_odlisnym_puvodem_nebo_textem_se_odmitne(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        self._zmena(accident_id, "zmena-1", puvod="dpn", duvod="Ukončení DPN")
        pred = (self._radky(accident_id), self._duvody(self._aktualizace(accident_id)), self._otisk(accident_id))
        for kwargs in (
            {"puvod": "hospitalizace", "duvod": "Ukončení DPN"},
            {"puvod": "dpn", "duvod": "Jiné znění"},
            {"puvod": "druh_urazu", "duvod": "Změna druhu"},
        ):
            with self.assertRaises(VerzeZaznamuChyba) as caught:
                self._zmena(accident_id, "zmena-1", **kwargs)
            self.assertEqual(str(caught.exception), CHYBA_KLIC_KONZISTENCE)
            self.assertEqual(
                (self._radky(accident_id), self._duvody(self._aktualizace(accident_id)), self._otisk(accident_id)),
                pred,
            )

    def test_novy_klic_se_stejnym_puvodem_a_textem_je_nova_zmena(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        prvni = self._zmena(accident_id, "zmena-1", puvod="dpn", duvod="Ukončení DPN")
        druha = self._zmena(accident_id, "zmena-2", puvod="dpn", duvod="Ukončení DPN")

        self.assertFalse(druha.nova_verze)
        self.assertTrue(druha.novy_duvod)
        self.assertEqual(druha.verze.id, prvni.verze.id)
        self.assertEqual(
            self._duvody(prvni.verze.id),
            [
                ("dpn", "Ukončení DPN", "zmena-1"),
                ("dpn", "Ukončení DPN", "zmena-2"),
            ],
        )

    def test_klic_zrusene_a_odeslane_aktualizace_zůstava_obsazený(self) -> None:
        zruseny = self._accident(number="1/2026", send_date="2026-03-10")
        prvni = self._zmena(zruseny, "zmena-1", puvod="dpn", duvod="Ukončení DPN")
        self._stav(prvni.verze.id, "zrusena")
        opakovani = self._zmena(zruseny, "zmena-1", puvod="dpn", duvod="Ukončení DPN")
        self.assertEqual(opakovani.duvod.id, prvni.duvod.id)
        self.assertEqual([row[0] for row in self._radky(zruseny)], [0, 1])
        self.assertEqual(self._radky(zruseny)[1][2], "zrusena")

        odeslany = self._accident(number="2/2026", send_date="2026-03-11")
        druhy = self._zmena(odeslany, "zmena-1", puvod="dpn", duvod="Ukončení DPN")
        self._stav(druhy.verze.id, "odeslana")
        znovu = self._zmena(odeslany, "zmena-1", puvod="dpn", duvod="Ukončení DPN")
        self.assertEqual(znovu.duvod.id, druhy.duvod.id)
        self.assertFalse(znovu.nova_verze)
        self.assertEqual([row[0] for row in self._radky(odeslany)], [0, 1])
        self.assertEqual(self._radky(odeslany)[1][2], "odeslana")

    def test_stejny_klic_u_dvou_urazu_je_nezavisly(self) -> None:
        prvni = self._accident(number="1/2026", send_date="2026-03-10")
        druhy = self._accident(number="2/2026", send_date="2026-03-11")
        self._zmena(prvni, "spolecny", puvod="dpn", duvod="Ukončení DPN")
        self._zmena(druhy, "spolecny", puvod="hospitalizace", duvod="Jiné znění")

        self.assertEqual(self._duvody(self._aktualizace(prvni)), [("dpn", "Ukončení DPN", "spolecny")])
        self.assertEqual(
            self._duvody(self._aktualizace(druhy)),
            [("hospitalizace", "Jiné znění", "spolecny")],
        )

    def test_odeslana_aktualizace_otevre_dalsi_cislo(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        prvni = self._zmena(accident_id, "zmena-1", duvod="Ukončení DPN")
        self._stav(prvni.verze.id, "odeslana")
        druha = self._zmena(accident_id, "zmena-2", duvod="Nová DPN")

        self.assertTrue(druha.nova_verze)
        self.assertEqual(druha.verze.poradi, 2)
        self.assertEqual(druha.verze.stav, "neodeslana")
        self.assertEqual(self._duvody(prvni.verze.id), [("dpn", "Ukončení DPN", "zmena-1")])
        self.assertGreater(self._povinnosti(prvni.verze.id), 0)
        self.assertEqual(self._povinnosti(self._reference(accident_id)), 0)
        self.assertEqual(self._duvody(self._reference(accident_id)), [])

    def test_splnena_aktualizace_s_nedokoncenou_povinnosti_otevre_dalsi_cislo(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        prvni = self._zmena(accident_id, "zmena-1")
        self._stav(prvni.verze.id, "splnena")
        druha = self._zmena(accident_id, "zmena-2")

        self.assertEqual(druha.verze.poradi, 2)
        self.assertGreater(self._povinnosti(prvni.verze.id), 0)
        self.assertEqual(self._povinnosti(self._reference(accident_id)), 0)

    def test_zrusene_a_presunute_cislo_se_nepouzije_znovu(self) -> None:
        accident_id = self._accident(number="1/2026", send_date="2026-03-10")
        jiny = self._accident(number="2/2026", send_date="2026-03-11")
        prvni = self._zmena(accident_id, "zmena-1", duvod="První důvod")
        self._stav(prvni.verze.id, "odeslana")
        druha = self._zmena(accident_id, "zmena-2", duvod="Druhý důvod")
        self._stav(prvni.verze.id, "zrusena")
        self._stav(
            druha.verze.id,
            "presunuta",
            cilovy_accident_id=jiny,
            cilove_poradi=1,
        )
        treti = self._zmena(accident_id, "zmena-3", duvod="Třetí důvod")

        self.assertEqual(treti.verze.poradi, 3)
        self.assertEqual(self._duvody(prvni.verze.id), [("dpn", "První důvod", "zmena-1")])
        self.assertEqual(self._duvody(druha.verze.id), [("dpn", "Druhý důvod", "zmena-2")])
        self.assertEqual([row[0] for row in self._radky(accident_id)], [0, 1, 2, 3])

    def test_pred_odeslanim_prvotniho_zaznamu_aktualizace_nevznikne(self) -> None:
        accident_id = self._accident(
            rows=[self._row(OBLIGATION_VYHOTOVENI_ZAZNAMU, datum="2026-03-10")]
        )
        puvodni = self._json(accident_id)
        with self.assertRaises(VerzeZaznamuChyba) as caught:
            self._zmena(accident_id, "zmena-1")
        self.assertEqual(str(caught.exception), CHYBA_NEODESLANO)
        self.assertEqual(self._radky(accident_id), [])
        self.assertEqual(self._json(accident_id), puvodni)

    def test_kombinovane_odeslani_povoli_aktualizaci(self) -> None:
        accident_id = self._accident(
            rows=[
                self._row(OBLIGATION_VYHOTOVENI_ZAZNAMU, datum="2026-03-10"),
                self._row(OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU, datum="2026-03-11"),
            ],
            extra={RECORD_DUTY_GENERATION_KEY: RECORD_DUTY_GENERATION_COMBINED},
        )
        vysledek = self._zmena(accident_id, "zmena-1")
        self.assertEqual(vysledek.verze.poradi, 1)

        bez_odeslani = self._accident(
            number="9/2026",
            rows=[self._row(OBLIGATION_VYHOTOVENI_ZAZNAMU, datum="2026-03-10")],
            extra={RECORD_DUTY_GENERATION_KEY: RECORD_DUTY_GENERATION_COMBINED},
        )
        with self.assertRaises(VerzeZaznamuChyba) as caught:
            self._zmena(bez_odeslani, "zmena-2")
        self.assertEqual(str(caught.exception), CHYBA_NEODESLANO)
        self.assertEqual(self._radky(bez_odeslani), [])

    def test_starsi_uraz_a_uraz_bez_data_aktualizaci_nedostanou(self) -> None:
        starsi = self._accident(accident_date=date(2025, 12, 31), send_date="2026-03-10")
        bez_data = self._accident(
            number="8/2026",
            accident_date=None,
            send_date="2026-03-10",
        )
        puvodni_starsi = self._json(starsi)
        puvodni_bez_data = self._json(bez_data)
        for accident_id in (starsi, bez_data):
            with self.assertRaises(VerzeZaznamuChyba) as caught:
                self._zmena(accident_id, "zmena-1")
            self.assertEqual(str(caught.exception), CHYBA_REZIM)
            self.assertEqual(self._radky(accident_id), [])
        self.assertEqual(self._json(starsi), puvodni_starsi)
        self.assertEqual(self._json(bez_data), puvodni_bez_data)

    def test_datum_a_poznamka_jsou_nepovinne_a_jdou_doplnit(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        with self.assertRaises(VerzeZaznamuChyba) as caught:
            self._zmena(accident_id, "prilis-dlouha", poznamka_zjisteni="y" * 201)
        self.assertEqual(str(caught.exception), CHYBA_POZNAMKA)
        self.assertEqual(self._radky(accident_id), [])

        with patch(self._cas, return_value=_CAS):
            vysledek = self._zmena(accident_id, "zmena-1")
        self.assertIsNone(vysledek.verze.datum_zjisteni)
        self.assertEqual(vysledek.verze.poznamka_zjisteni, "")

        with patch(self._cas, return_value=_CAS):
            s_poznamekou = self._zmena(
                self._accident(number="4/2026", send_date="2026-03-12"),
                "zmena-poznamka",
                poznamka_zjisteni="x" * 200,
            )
        self.assertEqual(len(s_poznamekou.verze.poznamka_zjisteni), 200)

        with self.assertRaises(VerzeZaznamuChyba):
            self._zmena(accident_id, "dalsi-dlouha", poznamka_zjisteni="y" * 201)
        self.assertEqual(self._duvody(vysledek.verze.id), [("dpn", "Ukončení DPN", "zmena-1")])

        with patch(self._cas, return_value=_CAS_POZDEJI):
            with self.assertRaises(VerzeZaznamuChyba):
                self.service.doplnit_zjisteni(
                    vysledek.verze.id,
                    poznamka_zjisteni="y" * 201,
                )
            doplneno = self.service.doplnit_zjisteni(
                vysledek.verze.id,
                datum_zjisteni=date(2026, 4, 4),
                poznamka_zjisteni="Doplněno později",
            )
        self.assertEqual(doplneno.datum_zjisteni, date(2026, 4, 4))
        self.assertEqual(doplneno.poznamka_zjisteni, "Doplněno později")
        self.assertEqual(doplneno.zalozeno, _CAS)

    def test_doplneni_nemeni_cas_zalozeni_ani_migrovany_radek(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        verze_id = self._vlozit_verzi(accident_id, 1, "aktualizace", "neodeslana")
        self._vlozit_verzi(accident_id, 0, "prvotni", "neodeslana")
        with patch(self._cas, return_value=_CAS_POZDEJI):
            self._zmena(accident_id, "zmena-1", datum_zjisteni=date(2026, 4, 8))
            with self.assertRaises(VerzeZaznamuChyba):
                self.service.doplnit_zjisteni(
                    self._reference(accident_id),
                    poznamka_zjisteni="Na referenci ne",
                )
            doplneno = self.service.doplnit_zjisteni(
                verze_id,
                poznamka_zjisteni="Známá poznámka",
            )
        self.assertEqual(doplneno.poznamka_zjisteni, "Známá poznámka")
        self.assertIsNone(doplneno.datum_zjisteni)
        self.assertIsNone(doplneno.zalozeno)
        self.assertTrue(doplneno.vznik_migraci)
        self.assertIsNone(self._radky(accident_id)[0][5])

    def test_migrovana_odeslana_aktualizace_se_nedoplnuje_smyšlenym_casem(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        self._vlozit_verzi(accident_id, 0, "prvotni", "neodeslana")
        self._vlozit_verzi(accident_id, 1, "aktualizace", "odeslana")
        with patch(self._cas, return_value=_CAS):
            vysledek = self._zmena(accident_id, "zmena-1")
        self.assertEqual(vysledek.verze.poradi, 2)
        self.assertEqual(vysledek.verze.zalozeno, _CAS)
        self.assertFalse(vysledek.verze.vznik_migraci)
        historicke = [row for row in self._radky(accident_id) if row[0] < 2]
        self.assertEqual([row[5] for row in historicke], [None, None])
        self.assertEqual([row[6] for row in historicke], [1, 1])
        self.assertEqual([row[3] for row in historicke], [None, None])

    def test_chyba_pri_zapisu_duvodu_zrusi_i_novou_verzi(self) -> None:
        accident_id = self._accident(send_date="2026-03-10")
        with patch.object(self.service, "_vlozit_duvod", side_effect=RuntimeError("selhání")):
            with self.assertRaises(RuntimeError):
                self._zmena(accident_id, "zmena-1")
        self.assertEqual(self._radky(accident_id), [])

        prvni = self._zmena(accident_id, "zmena-1")
        self._stav(prvni.verze.id, "odeslana")
        with patch.object(self.service, "_vlozit_duvod", side_effect=RuntimeError("selhání")):
            with self.assertRaises(RuntimeError):
                self._zmena(accident_id, "zmena-2")
        self.assertEqual([row[0] for row in self._radky(accident_id)], [0, 1])
        self.assertEqual(self._duvody(prvni.verze.id), [("dpn", "Ukončení DPN", "zmena-1")])

    def test_historicke_udaje_a_ostatni_evidence_zustanou(self) -> None:
        accident_id = self._accident(
            send_date="2026-03-10",
            closed=True,
            extra={"admin_pripad_uzavren": "ANO", "admin_ukonceni": "2026-03-25"},
        )
        self._dalsi_evidence(accident_id)
        pred = self._otisk(accident_id)
        self._zmena(accident_id, "zmena-1")
        self.assertEqual(self._otisk(accident_id), pred)
        self.assertEqual([row[0] for row in self._radky(accident_id)], [0, 1])

    def test_start_aplikace_dokonci_migraci_jednou(self) -> None:
        from core.database.database_initializer import (
            initialize_database,
            run_kniha_urazu_release_4_3_1_updates,
        )

        accident_id = self._accident(send_date="2026-03-01")
        initialize_database()
        self.assertEqual(self._radky(accident_id), [])
        self.assertEqual(self._pocet_priznaku(), 0)
        run_kniha_urazu_release_4_3_1_updates()
        self.assertEqual([row[0] for row in self._radky(accident_id)], [0, 1])
        self.assertEqual(self._pocet_priznaku(), 1)
        self.assertEqual(
            [verze.poradi for verze in self.service.nacti_verze(accident_id)],
            [0, 1],
        )
        run_kniha_urazu_release_4_3_1_updates()
        self.assertEqual([row[0] for row in self._radky(accident_id)], [0, 1])
        self.assertEqual(self._pocet_priznaku(), 1)

    def test_stara_tabulka_duvodu_doplni_klic_zmeny(self) -> None:
        from core.database.database_initializer import (
            _ensure_accident_record_reason_shape,
        )

        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute("DROP TABLE accident_record_version_reasons")
            connection.execute(
                """
                CREATE TABLE accident_record_version_reasons (
                    id INTEGER PRIMARY KEY,
                    version_id INTEGER NOT NULL,
                    puvod VARCHAR(20) NOT NULL,
                    duvod TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "INSERT INTO accident_record_version_reasons(version_id, puvod, duvod) "
                "VALUES (1, 'dpn', 'Starší důvod')"
            )
            connection.commit()
        finally:
            connection.close()

        _ensure_accident_record_reason_shape()
        _ensure_accident_record_reason_shape()
        connection = sqlite3.connect(str(self.database))
        try:
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(accident_record_version_reasons)"
                )
            }
            stored = connection.execute(
                "SELECT duvod, klic_zmeny, aktivni FROM accident_record_version_reasons"
            ).fetchone()
            index = connection.execute(
                "SELECT sql FROM sqlite_master WHERE name = 'uq_accident_record_reason_klic'"
            ).fetchone()
        finally:
            connection.close()
        self.assertIn("klic_zmeny", columns)
        self.assertIn("aktivni", columns)
        self.assertEqual(stored, ("Starší důvod", "", 1))
        self.assertIn("klic_zmeny <> ''", index[0])

    def _zmena(self, accident_id: int, klic: str, **kwargs):
        return self.service.zaznamenat_zmenu(
            accident_id,
            puvod=kwargs.get("puvod", "dpn"),
            duvod=kwargs.get("duvod", "Ukončení DPN"),
            klic_zmeny=klic,
            datum_zjisteni=kwargs.get("datum_zjisteni"),
            poznamka_zjisteni=kwargs.get("poznamka_zjisteni", ""),
        )

    def _accident(
        self,
        *,
        number: str = "3/2026",
        year: int = 2026,
        accident_date: date | None = date(2026, 3, 1),
        send_date: str = "",
        rows: list | None = None,
        closed: bool = False,
        extra: dict | None = None,
    ) -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        zaslani = list(rows or [])
        if send_date:
            zaslani.append(self._row(OBLIGATION_OIP_OBU_ZASLANI, datum=send_date))
        payload = {"admin_ohlaseni": [], "admin_zaslani": zaslani}
        if extra:
            payload.update(extra)
        with self.session.transaction() as session:
            accident = Accident(
                number=number,
                year=year,
                jmeno_prijmeni="Jan Novák",
                accident_date=accident_date,
                dpn_od=date(2026, 3, 2) if accident_date else None,
                dpn_do=date(2026, 3, 20) if accident_date else None,
                druh_urazu=_DRUH,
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
            "nazev": key,
            "section": "odeslani",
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

    def _radky(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            rows = connection.execute(
                """
                SELECT poradi, druh, stav, datum_zjisteni, poznamka_zjisteni,
                       zalozeno, vznik_migraci
                FROM accident_record_versions
                WHERE accident_id = ?
                ORDER BY poradi
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()
        result = []
        for row in rows:
            zalozeno = datetime.fromisoformat(row[5]) if row[5] else None
            result.append((row[0], row[1], row[2], row[3], row[4], zalozeno, row[6]))
        return result

    def _duvody(self, version_id: int | None) -> list[tuple]:
        if version_id is None:
            return []
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT puvod, duvod, klic_zmeny
                FROM accident_record_version_reasons
                WHERE version_id = ?
                ORDER BY id
                """,
                (version_id,),
            ).fetchall()
        finally:
            connection.close()

    def _klice_povinnosti(self, version_id: int) -> list[str]:
        connection = sqlite3.connect(str(self.database))
        try:
            return [
                row[0]
                for row in connection.execute(
                    "SELECT klic FROM accident_record_obligations WHERE version_id = ? ORDER BY klic",
                    (version_id,),
                )
            ]
        finally:
            connection.close()

    def _povinnosti(self, version_id: int | None) -> int:
        if version_id is None:
            return 0
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_record_obligations WHERE version_id = ?",
                    (version_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _reference(self, accident_id: int) -> int:
        return next(row_id for poradi, row_id in self._identity(accident_id) if poradi == 0)

    def _aktualizace(self, accident_id: int) -> int:
        return next(row_id for poradi, row_id in self._identity(accident_id) if poradi == 1)

    def _identity(self, accident_id: int) -> list[tuple[int, int]]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT poradi, id FROM accident_record_versions WHERE accident_id = ?",
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _stav(self, version_id: int, stav: str, **extra) -> None:
        if stav == "zrusena":
            extra.setdefault("datum_zruseni", "2026-04-01")
            extra.setdefault("cas_zruseni", "08:00:00")
            extra.setdefault("duvod_zruseni", "Chybně založená aktualizace")
        assignments = ["stav = ?"]
        values: list = [stav]
        for column, value in extra.items():
            assignments.append(f"{column} = ?")
            values.append(value)
        values.append(version_id)
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                f"UPDATE accident_record_versions SET {', '.join(assignments)} WHERE id = ?",
                values,
            )
            connection.commit()
        finally:
            connection.close()

    def _povinnost(self, version_id: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                INSERT INTO accident_record_obligations(
                    version_id, klic, nazev, sekce, predano, kompletni,
                    lhuta, datum, cas, zpusob, upresneni
                ) VALUES (?, 'aktualizace_zp', '', '', 0, 0, '', '', '', '', '')
                """,
                (version_id,),
            )
            connection.commit()
        finally:
            connection.close()

    def _vlozit_verzi(self, accident_id: int, poradi: int, druh: str, stav: str) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            cursor = connection.execute(
                """
                INSERT INTO accident_record_versions (
                    accident_id, poradi, druh, stav, datum_zjisteni,
                    poznamka_zjisteni, zalozeno, vznik_migraci
                ) VALUES (?, ?, ?, ?, NULL, '', NULL, 1)
                """,
                (accident_id, poradi, druh, stav),
            )
            connection.commit()
            return int(cursor.lastrowid)
        finally:
            connection.close()

    def _json(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _dalsi_evidence(self, accident_id: int) -> None:
        from core.models.attachment import Attachment
        from moduly.ukoly.modely.task import Task
        from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation

        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "INSERT INTO accident_dpn_periods(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2026-04-01', '2026-04-03')",
                (accident_id,),
            )
            connection.execute(
                "INSERT INTO accident_hospitalizations(accident_id, poradi, zahajeni, ukonceni) "
                "VALUES (?, 1, '2026-04-01', '2026-04-02')",
                (accident_id,),
            )
            connection.commit()
        finally:
            connection.close()
        with self.session.transaction() as session:
            session.add(
                Task(
                    title="Původní úkol",
                    description="Beze změny",
                    due_date=date(2026, 4, 10),
                    source_module="kniha_urazu",
                    source_record_id=accident_id,
                    created_at=datetime(2026, 3, 3, 8, 0),
                    updated_at=datetime(2026, 3, 3, 8, 0),
                )
            )
            session.add(
                Attachment(
                    entity_type="accident",
                    entity_id=accident_id,
                    filename="sken.pdf",
                )
            )
            session.add(
                MuInvestigation(
                    title="Spis úrazu",
                    source_type="accident",
                    source_id=accident_id,
                    status="Probíhá",
                    zaver_json='{"uzavreni_datum": "2020-01-01"}',
                )
            )
            session.commit()

    def _otisk(self, accident_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            accident = connection.execute(
                """
                SELECT closed, druh_urazu, accident_date, dpn_od, dpn_do
                FROM accidents WHERE id = ?
                """,
                (accident_id,),
            ).fetchone()
            investigation = connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()
            periods = connection.execute(
                "SELECT poradi, zahajeni, ukonceni FROM accident_dpn_periods WHERE accident_id = ?",
                (accident_id,),
            ).fetchall()
            hospitalizations = connection.execute(
                "SELECT poradi, zahajeni, ukonceni FROM accident_hospitalizations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchall()
            tasks = connection.execute(
                "SELECT title, description, due_date, completed FROM tasks "
                "WHERE source_record_id = ?",
                (accident_id,),
            ).fetchall()
            attachments = connection.execute(
                "SELECT entity_type, filename FROM attachments WHERE entity_id = ?",
                (accident_id,),
            ).fetchall()
            investigations = connection.execute(
                "SELECT title, status, zaver_json FROM mu_investigations WHERE source_id = ?",
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()
        return (
            accident,
            investigation,
            periods,
            hospitalizations,
            tasks,
            attachments,
            investigations,
        )

    def _pocet_priznaku(self) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM data_migration_flags WHERE name = ?",
                    (MIGRACE_VERZI_ZAZNAMU,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    @property
    def _cas(self) -> str:
        return "moduly.kniha_urazu.sluzby.accident_record_version_service.technicky_cas"
