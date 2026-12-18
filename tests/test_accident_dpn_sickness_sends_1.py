"""Evidence odeslání podkladů k nemocenskému po souvislých úsecích.

Ostrá databáze se neotevírá. Rozhraní, pracovní plocha a Agenda se nemění.
Původní JSON zůstává a vlastní lhůta odeslání nevzniká.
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

from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
    MIGRACE_NEMOCENSKEHO,
    PRIRAZENI_HISTORICKA,
    PRIRAZENI_USEK,
    MigraceNemocenskehoChyba,
    NemocenskeChyba,
    migrovat_odeslani_nemocenskeho,
    stav_odeslani_useku,
    ulozit_odeslani_useku,
    vymazat_historickou_evidenci,
    vymazat_odeslani_useku,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    ZDROJ_OPAKOVANE,
    ZDROJ_PRVOTNI,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
    cssz_nemocenske_is_required,
)

ROZHODNY = date(2026, 6, 1)


class AccidentDpnSicknessSendTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-sickness-send-"))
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
        self.database = storage_module.storage_service.database_path
        from core.database.database_initializer import initialize_database

        initialize_database()
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            accident_episode_service,
        )

        self.episode = accident_episode_service

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_tabulka_nema_lhutu_a_patri_k_historickym_datum(self) -> None:
        from core.database.release_4_3_1_update_backup import _HISTORICAL_USER_TABLES

        sloupce = self._columns("accident_dpn_sickness_sends")
        self.assertNotIn("lhuta", sloupce)
        self.assertIn("accident_dpn_sickness_sends", _HISTORICAL_USER_TABLES)
        self.assertEqual(sloupce["datum"]["notnull"], 0)
        self.assertEqual(sloupce["predano"]["notnull"], 0)

    def test_migrace_priradi_jen_jediny_usek_a_json_ponecha(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        pokracovani = self._period(accident_id, date(2026, 1, 11), date(2026, 1, 20))
        raw = self._json_cssz(
            accident_id,
            predano=True,
            datum="2026-01-18",
            zpusob="Datová schránka",
            cas="14:35",
            upresneni="podání 12",
            lhuta="2026-02-01",
        )
        result = migrovat_odeslani_nemocenskeho()
        self.assertTrue(result.provedeno)
        self.assertIsNotNone(result.zaloha)
        self.assertEqual(result.pocet_useku, 1)
        self.assertEqual(result.pocet_historickych, 0)
        self.assertEqual(self._json_text(accident_id), raw)
        self.assertTrue(self._priznak())
        stav = stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(len(stav.useky), 1)
        self.assertEqual(stav.useky[0].identita_zdroj, ZDROJ_PRVOTNI)
        self.assertIsNone(stav.useky[0].identita_obdobi)
        self.assertTrue(stav.useky[0].splneno)
        self.assertEqual(stav.useky[0].odeslani.datum, date(2026, 1, 18))
        self.assertEqual(stav.useky[0].odeslani.zpusob, "Datová schránka")
        self.assertIsNone(stav.historicka)
        self.assertEqual(self._pocet(accident_id, pokracovani), 0)
        second = migrovat_odeslani_nemocenskeho()
        self.assertTrue(second.jiz_dokonceno)
        self.assertIsNone(second.zaloha)
        self.assertEqual(self._pocet(accident_id), 1)
        self._smazat_priznak()
        again = migrovat_odeslani_nemocenskeho()
        self.assertTrue(again.provedeno)
        self.assertEqual(self._pocet(accident_id), 1)
        self.assertEqual(self._json_text(accident_id), raw)
        self.assertFalse(
            cssz_nemocenske_is_required(self._radek_urazu(accident_id), today=ROZHODNY)
        )

    def test_nejednoznacne_obdobi_zustane_historii_bez_splneni(self) -> None:
        oddelene = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        self._period(oddelene, date(2026, 3, 1), date(2026, 3, 20))
        raw = self._json_cssz(oddelene, predano=True, datum="2026-01-16")
        bez_dpn = self._accident(None, None)
        self._json_cssz(bez_dpn, zpusob="E-mail", upresneni="jen poznámka")
        neplatny = self._accident(date(2026, 2, 10), date(2026, 2, 1))
        self._json_cssz(neplatny, datum="32.13.2026", predano=True)
        result = migrovat_odeslani_nemocenskeho()
        self.assertEqual(result.pocet_useku, 0)
        self.assertEqual(result.pocet_historickych, 3)
        stav = stav_odeslani_useku(oddelene, rozhodny_den=ROZHODNY)
        self.assertEqual(len(stav.useky), 2)
        self.assertTrue(all(not usek.splneno for usek in stav.useky))
        self.assertIsNone(stav.useky[0].odeslani)
        self.assertEqual(stav.historicka.prirazeni, PRIRAZENI_HISTORICKA)
        self.assertTrue(stav.historicka.predano)
        self.assertFalse(stav.historicka.je_splneno())
        self.assertEqual(self._json_text(oddelene), raw)
        bez = stav_odeslani_useku(bez_dpn, rozhodny_den=ROZHODNY)
        self.assertEqual(bez.useky, ())
        self.assertEqual(bez.historicka.zpusob, "E-mail")
        self.assertFalse(bez.historicka.je_splneno())
        neplatne = stav_odeslani_useku(neplatny, rozhodny_den=ROZHODNY)
        self.assertFalse(neplatne.lze_vypocitat)
        self.assertEqual(neplatne.useky, ())
        self.assertIsNone(neplatne.historicka.datum)
        self.assertEqual(neplatne.historicka.datum_text, "32.13.2026")
        self.assertFalse(neplatne.historicka.je_splneno())

    def test_prazdny_a_necitlivy_json_radek_nevytvori(self) -> None:
        prazdny = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        self._json_cssz(prazdny, lhuta="2026-02-01", predano=False)
        rozbity = self._accident(date(2026, 3, 1), date(2026, 3, 20))
        self._json(rozbity, "{")
        jen_zpusob = self._accident(date(2026, 4, 1), date(2026, 4, 3))
        self._json_cssz(jen_zpusob, zpusob="Listinná podoba")
        result = migrovat_odeslani_nemocenskeho()
        self.assertEqual(result.pocet_useku, 1)
        self.assertEqual(result.pocet_historickych, 0)
        self.assertEqual(self._pocet(prazdny), 0)
        self.assertEqual(self._pocet(rozbity), 0)
        stav = stav_odeslani_useku(jen_zpusob, rozhodny_den=ROZHODNY)
        self.assertFalse(stav.useky[0].splneno)
        self.assertEqual(stav.useky[0].odeslani.zpusob, "Listinná podoba")
        self.assertIsNone(stav.useky[0].odeslani.predano)

    def test_neshoda_a_selhani_zalohy_nic_neprevedou(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        raw = self._json_cssz(accident_id, datum="2026-01-18", predano=True)
        ulozit_odeslani_useku(
            accident_id,
            None,
            predano=True,
            kompletni=None,
            datum=date(2026, 1, 5),
            cas=None,
            zpusob=None,
            upresneni=None,
            rozhodny_den=ROZHODNY,
        )
        with self.assertRaises(MigraceNemocenskehoChyba):
            migrovat_odeslani_nemocenskeho()
        self.assertEqual(
            stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY).useky[0].odeslani.datum,
            date(2026, 1, 5),
        )
        self.assertEqual(self._json_text(accident_id), raw)
        self.assertFalse(self._priznak())

        with patch(
            "core.backup.safety_backup.create_verified_application_safety_backup",
            side_effect=ValueError("zálohu se nepodařilo ověřit"),
        ):
            with self.assertRaises(MigraceNemocenskehoChyba):
                migrovat_odeslani_nemocenskeho()
        self.assertEqual(self._pocet(accident_id), 1)
        self.assertFalse(self._priznak())
        self.assertEqual(self._json_text(accident_id), raw)

    def test_prodlouzeni_zachova_splneni_a_novy_usek_je_prazdny(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        self._odeslat(accident_id, None, date(2026, 1, 16))
        self._period(accident_id, date(2026, 1, 21), date(2026, 1, 25))
        prodlouzeny = stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(len(prodlouzeny.useky), 1)
        self.assertEqual(prodlouzeny.useky[0].identita_zdroj, ZDROJ_PRVOTNI)
        self.assertTrue(prodlouzeny.useky[0].splneno)
        self.assertEqual(prodlouzeny.useky[0].odeslani.datum, date(2026, 1, 16))
        self.assertEqual(prodlouzeny.neprirazena, ())

        oddeleny = self._accident(date(2026, 2, 1), date(2026, 2, 20))
        self._odeslat(oddeleny, None, date(2026, 2, 16))
        druhy = self._period(oddeleny, date(2026, 3, 1), date(2026, 3, 20))
        stav = stav_odeslani_useku(oddeleny, rozhodny_den=ROZHODNY)
        self.assertEqual(
            [(usek.identita_zdroj, usek.splneno) for usek in stav.useky],
            [(ZDROJ_PRVOTNI, True), (ZDROJ_OPAKOVANE, False)],
        )
        self.assertEqual(stav.useky[1].identita_obdobi, druhy)
        self.assertIsNone(stav.useky[1].odeslani)

    def test_rozdeleni_a_spojeni_neprenese_cizi_splneni(self) -> None:
        rozdeleny = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        pokracovani = self._period(rozdeleny, date(2026, 1, 11), date(2026, 1, 20))
        self._odeslat(rozdeleny, None, date(2026, 1, 12))
        self.episode.upravit_opakovane_dpn(
            rozdeleny,
            pokracovani,
            date(2026, 1, 13),
            date(2026, 1, 20),
            rozhodny_den=ROZHODNY,
        )
        po_rozdeleni = stav_odeslani_useku(rozdeleny, rozhodny_den=ROZHODNY)
        self.assertEqual(len(po_rozdeleni.useky), 2)
        self.assertTrue(po_rozdeleni.useky[0].splneno)
        self.assertFalse(po_rozdeleni.useky[1].splneno)
        self.assertIsNone(po_rozdeleni.useky[1].odeslani)

        spojeny = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        druhy = self._period(spojeny, date(2026, 2, 1), date(2026, 2, 10))
        self._odeslat(spojeny, None, date(2026, 1, 8))
        self._odeslat(spojeny, druhy, date(2026, 2, 8))
        self.episode.upravit_opakovane_dpn(
            spojeny,
            druhy,
            date(2026, 1, 11),
            date(2026, 1, 20),
            rozhodny_den=ROZHODNY,
        )
        po_spojeni = stav_odeslani_useku(spojeny, rozhodny_den=ROZHODNY)
        self.assertEqual(len(po_spojeni.useky), 1)
        self.assertTrue(po_spojeni.useky[0].splneno)
        self.assertEqual(po_spojeni.useky[0].odeslani.datum, date(2026, 1, 8))
        self.assertEqual(po_spojeni.useky[0].identita_obdobi, None)
        self.assertEqual(len(po_spojeni.neprirazena), 1)
        self.assertEqual(po_spojeni.neprirazena[0].period_id, druhy)
        self.assertEqual(po_spojeni.neprirazena[0].datum, date(2026, 2, 8))

    def test_usek_zacinajici_opakovane_dpn_drzi_identitu(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 5))
        prvni = self._period(accident_id, date(2026, 2, 1), date(2026, 2, 10))
        self._odeslat(accident_id, prvni, date(2026, 2, 12))
        self._period(accident_id, date(2026, 2, 11), date(2026, 2, 20))
        stav = stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(stav.useky[1].identita_obdobi, prvni)
        self.assertTrue(stav.useky[1].splneno)
        self.assertEqual(stav.useky[1].odeslani.datum, date(2026, 2, 12))
        self.assertEqual(self._pocet(accident_id), 1)

    def test_opravu_a_vymazani_lze_zopakovat(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 20))
        self._odeslat(accident_id, None, date(2026, 1, 16))
        ulozit_odeslani_useku(
            accident_id,
            None,
            predano=None,
            kompletni=None,
            datum=date(2026, 1, 18),
            cas="09:00",
            zpusob="E-mail",
            upresneni=None,
            rozhodny_den=ROZHODNY,
        )
        opraveny = stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY)
        self.assertEqual(opraveny.useky[0].odeslani.datum, date(2026, 1, 18))
        self.assertEqual(opraveny.useky[0].odeslani.zpusob, "E-mail")
        self.assertTrue(opraveny.useky[0].splneno)
        self.assertEqual(self._pocet(accident_id), 1)
        vymazat_odeslani_useku(accident_id, None)
        po_vymazani = stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY)
        self.assertFalse(po_vymazani.useky[0].splneno)
        self.assertIsNone(po_vymazani.useky[0].odeslani)
        self.assertEqual(self._pocet(accident_id), 0)
        with self.assertRaises(NemocenskeChyba):
            ulozit_odeslani_useku(
                accident_id,
                None,
                predano=True,
                kompletni=None,
                datum=None,
                cas=None,
                zpusob="Poštou",
                upresneni=None,
            )
        self.assertEqual(self._pocet(accident_id), 0)
        with self.assertRaises(NemocenskeChyba):
            stav_odeslani_useku(accident_id, rozhodny_den=datetime(2026, 6, 1))

    def test_historie_se_nespoji_s_usekem_a_da_se_smazat(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 10))
        self._period(accident_id, date(2026, 2, 1), date(2026, 2, 5))
        self._json_cssz(accident_id, predano=True, datum="2026-01-08")
        migrovat_odeslani_nemocenskeho()
        self._odeslat(accident_id, None, date(2026, 1, 9))
        stav = stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY)
        self.assertTrue(stav.useky[0].splneno)
        self.assertEqual(stav.useky[0].odeslani.datum, date(2026, 1, 9))
        self.assertFalse(stav.useky[1].splneno)
        self.assertEqual(stav.historicka.datum, date(2026, 1, 8))
        vymazat_historickou_evidenci(accident_id)
        po = stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY)
        self.assertIsNone(po.historicka)
        self.assertTrue(po.useky[0].splneno)

    def test_smazani_identity_nepresune_odeslani(self) -> None:
        accident_id = self._accident(date(2026, 1, 1), date(2026, 1, 5))
        prvni = self._period(accident_id, date(2026, 2, 1), date(2026, 2, 10))
        druhy = self._period(accident_id, date(2026, 2, 11), date(2026, 2, 16))
        self._odeslat(accident_id, prvni, date(2026, 2, 12))
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "DELETE FROM accident_dpn_periods WHERE id = ?",
                (prvni,),
            )
            connection.commit()
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_dpn_sickness_sends"
                ).fetchone()[0],
                0,
            )
        finally:
            connection.close()
        stav = stav_odeslani_useku(accident_id, rozhodny_den=ROZHODNY)
        opakovany = [usek for usek in stav.useky if usek.identita_obdobi == druhy]
        self.assertEqual(len(opakovany), 1)
        self.assertFalse(opakovany[0].splneno)
        self.assertIsNone(opakovany[0].odeslani)

    def _odeslat(self, accident_id: int, period_id: int | None, datum: date) -> None:
        ulozit_odeslani_useku(
            accident_id,
            period_id,
            predano=True,
            kompletni=None,
            datum=datum,
            cas=None,
            zpusob="Datová schránka",
            upresneni=None,
            rozhodny_den=ROZHODNY,
        )

    def _accident(
        self,
        dpn_od: date | None,
        dpn_do: date | None,
    ) -> int:
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = Accident(
                number="1/2026",
                year=2026,
                jmeno_prijmeni="Jan Novák",
                accident_date=dpn_od,
                dpn_od=dpn_od,
                dpn_do=dpn_do,
            )
            session.add(accident)
            session.flush()
            return int(accident.id)

    def _period(self, accident_id: int, zahajeni: date, ukonceni: date) -> int:
        prehled = self.episode.pridat_opakovane_dpn(
            accident_id,
            zahajeni,
            ukonceni,
            rozhodny_den=ROZHODNY,
        )
        return int(prehled.obdobi[-1].period_id)

    def _json_cssz(self, accident_id: int, **fields) -> str:
        row = {"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE}
        row.update(fields)
        raw = json.dumps(
            {
                "admin_zaslani": [row],
                "dpn_employer_responsibility": {"note": "beze změny"},
            },
            ensure_ascii=False,
        )
        self._json(accident_id, raw)
        return raw

    def _json(self, accident_id: int, raw: str) -> None:
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        with self.session.transaction() as session:
            session.add(
                AccidentInvestigation(
                    accident_id=accident_id,
                    zajisteni_dukazu_json=raw,
                )
            )

    def _json_text(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _pocet(self, accident_id: int, period_id: int | None = None) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            if period_id is None:
                return int(
                    connection.execute(
                        "SELECT COUNT(*) FROM accident_dpn_sickness_sends "
                        "WHERE accident_id = ?",
                        (accident_id,),
                    ).fetchone()[0]
                )
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_dpn_sickness_sends "
                    "WHERE accident_id = ? AND period_id = ? AND prirazeni = ?",
                    (accident_id, period_id, PRIRAZENI_USEK),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _priznak(self) -> bool:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT 1 FROM data_migration_flags WHERE name = ?",
                (MIGRACE_NEMOCENSKEHO,),
            ).fetchone()
        finally:
            connection.close()
        return row is not None

    def _smazat_priznak(self) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "DELETE FROM data_migration_flags WHERE name = ?",
                (MIGRACE_NEMOCENSKEHO,),
            )
            connection.commit()
        finally:
            connection.close()

    def _columns(self, table: str) -> dict[str, dict]:
        connection = sqlite3.connect(str(self.database))
        try:
            return {
                str(row[1]): {"notnull": int(row[3])}
                for row in connection.execute(f"PRAGMA table_info({table})")
            }
        finally:
            connection.close()

    def _radek_urazu(self, accident_id: int):
        from types import SimpleNamespace

        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            return SimpleNamespace(
                dpn_od=accident.dpn_od,
                dpn_do=accident.dpn_do,
                dalsi_zamestnavatel_typ=accident.dalsi_zamestnavatel_typ,
            )


if __name__ == "__main__":
    unittest.main()
