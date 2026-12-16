"""Uložení hospitalizací v jedné transakci s úrazem.

Test pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from sqlalchemy.orm import Session

from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    STAV_HOSPITALIZACE_NEZJISTENO,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    CHYBA_DPN_HOSPITALIZACE,
    CHYBA_HOSPITALIZACE_MIMO_DPN,
    CHYBA_HOSPITALIZACE_PREKRYV,
    CHYBA_HOSPITALIZACE_STAV,
    ObdobiChyba,
    accident_episode_service,
)


class HospitalizaceUlozeniTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-hospitalization-save-"))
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
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        self.accidents = accident_service

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_vychozi_stav_je_nezjisteno(self) -> None:
        saved = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 12),
        )
        self.assertEqual(self._stav(saved.id), STAV_HOSPITALIZACE_NEZJISTENO)
        self.assertEqual(self._hospitalizace(saved.id), [])

    def test_hospitalizace_v_prvotni_dpn_se_nepricita_k_dpn(self) -> None:
        saved = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 12),
            dpn_od=date(2026, 1, 12),
            dpn_do=date(2026, 1, 25),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[
                self._nove(date(2026, 1, 18), date(2026, 1, 20)),
                self._nove(date(2026, 1, 22), date(2026, 1, 23)),
            ],
        )
        obdobi = self._hospitalizace(saved.id)
        self.assertEqual([row[1] for row in obdobi], [1, 2])
        self.assertEqual(obdobi[0][2:], ("2026-01-18", "2026-01-20"))
        self.assertEqual(obdobi[1][2:], ("2026-01-22", "2026-01-23"))
        dpn = accident_episode_service.prehled_navrhu_dpn(
            accident_id=saved.id,
            accident_date=date(2026, 1, 12),
            dpn_od=date(2026, 1, 12),
            dpn_do=date(2026, 1, 25),
            opakovane=[],
            rozhodny_den=date(2026, 1, 25),
        )
        hospitalizace = accident_episode_service.prehled_navrhu_hospitalizace(
            accident_id=saved.id,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=[
                self._polozka(obdobi[0][0], date(2026, 1, 18), date(2026, 1, 20)),
                self._polozka(obdobi[1][0], date(2026, 1, 22), date(2026, 1, 23)),
            ],
            rozhodny_den=date(2026, 1, 25),
        )
        self.assertEqual(dpn.celkova_delka_k_rozhodnemu_dni, 14)
        self.assertEqual(
            [polozka.delka_k_rozhodnemu_dni for polozka in hospitalizace.obdobi],
            [3, 2],
        )
        self.assertEqual(hospitalizace.celkova_delka_k_rozhodnemu_dni, 5)

    def test_hospitalizace_v_opakovane_dpn_a_pres_navazujici_obdobi(self) -> None:
        saved = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[self._dpn(date(2026, 1, 11), date(2026, 1, 15))],
            hospitalizace=[
                self._nove(date(2026, 1, 8), date(2026, 1, 12)),
                self._nove(date(2026, 1, 14), date(2026, 1, 15)),
            ],
        )
        self.assertEqual(len(self._hospitalizace(saved.id)), 2)
        self.assertEqual(len(self._dpn_radky(saved.id)), 1)

    def test_mimo_dpn_a_prekryv_se_odmitnou_a_nic_se_nezapise(self) -> None:
        accident_id = self._zaklad().id
        with self.assertRaises(ObdobiChyba) as mimo:
            self.accidents.update_accident(
                accident_id,
                popis_urazoveho_deje="mimo",
                stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                opakovane_dpn=[],
                hospitalizace=[self._nove(date(2026, 1, 26), date(2026, 1, 27))],
            )
        self.assertEqual(str(mimo.exception), CHYBA_HOSPITALIZACE_MIMO_DPN)
        self.assertEqual(self._popis(accident_id), "")
        self.assertEqual(self._hospitalizace(accident_id), [])

        with self.assertRaises(ObdobiChyba) as prekryv:
            self.accidents.update_accident(
                accident_id,
                stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                opakovane_dpn=[],
                hospitalizace=[
                    self._nove(date(2026, 1, 18), date(2026, 1, 20)),
                    self._nove(date(2026, 1, 20), date(2026, 1, 21)),
                ],
            )
        self.assertEqual(str(prekryv.exception), CHYBA_HOSPITALIZACE_PREKRYV)
        self.assertEqual(self._stav(accident_id), STAV_HOSPITALIZACE_NEZJISTENO)

    def test_soucasna_zmena_dpn_a_hospitalizace_zachova_identifikatory(self) -> None:
        saved = self._s_hospitalizaci()
        accident_id = saved.id
        period_id = self._hospitalizace(accident_id)[0][0]
        updated = self.accidents.update_accident(
            accident_id,
            dpn_do=date(2026, 1, 28),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[self._polozka(period_id, date(2026, 1, 20), date(2026, 1, 24))],
        )
        self.assertIsNotNone(updated)
        self.assertEqual(self._dpn_do(accident_id), "2026-01-28")
        obdobi = self._hospitalizace(accident_id)
        self.assertEqual(len(obdobi), 1)
        self.assertEqual(obdobi[0][0], period_id)
        self.assertEqual(obdobi[0][2:], ("2026-01-20", "2026-01-24"))

        with self.assertRaises(ObdobiChyba) as chyba:
            self.accidents.update_accident(
                accident_id,
                dpn_do=date(2026, 1, 19),
                stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                opakovane_dpn=[],
                hospitalizace=[
                    self._polozka(period_id, date(2026, 1, 20), date(2026, 1, 24))
                ],
            )
        self.assertEqual(str(chyba.exception), CHYBA_DPN_HOSPITALIZACE)
        self.assertEqual(self._dpn_do(accident_id), "2026-01-28")
        self.assertEqual(self._hospitalizace(accident_id)[0][2], "2026-01-20")

    def test_stav_ne_pri_obdobi_se_odmitne_a_smazani_posledni_ponecha_ano(self) -> None:
        saved = self._s_hospitalizaci()
        accident_id = saved.id
        period_id = self._hospitalizace(accident_id)[0][0]
        with self.assertRaises(ObdobiChyba) as chyba:
            self.accidents.update_accident(
                accident_id,
                stav_hospitalizace=STAV_HOSPITALIZACE_NE,
                opakovane_dpn=[],
                hospitalizace=[self._polozka(period_id, date(2026, 1, 18), date(2026, 1, 23))],
            )
        self.assertEqual(str(chyba.exception), CHYBA_HOSPITALIZACE_STAV)
        self.assertEqual(self._stav(accident_id), STAV_HOSPITALIZACE_ANO)

        updated = self.accidents.update_accident(
            accident_id,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[
                {
                    "period_id": period_id,
                    "zahajeni": date(2026, 1, 18),
                    "ukonceni": date(2026, 1, 23),
                    "odstranit": True,
                }
            ],
        )
        self.assertIsNotNone(updated)
        self.assertEqual(self._hospitalizace(accident_id), [])
        self.assertEqual(self._stav(accident_id), STAV_HOSPITALIZACE_ANO)

    def test_opakovane_ulozeni_nevytvori_duplicitu(self) -> None:
        saved = self._s_hospitalizaci()
        accident_id = saved.id
        period_id = self._hospitalizace(accident_id)[0][0]
        polozka = self._polozka(period_id, date(2026, 1, 18), date(2026, 1, 23))
        self.accidents.update_accident(
            accident_id,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[polozka],
        )
        self.assertEqual(len(self._hospitalizace(accident_id)), 1)
        self.assertEqual(self._hospitalizace(accident_id)[0][0], period_id)

    def test_zmena_jen_opakovane_dpn_hospitalizace_ponecha(self) -> None:
        saved = self._s_hospitalizaci()
        accident_id = saved.id
        period_id = self._hospitalizace(accident_id)[0][0]
        self.accidents.update_accident(
            accident_id,
            dpn_do=date(2026, 1, 20),
            opakovane_dpn=[self._dpn(date(2026, 1, 21), date(2026, 1, 25))],
        )
        obdobi = self._hospitalizace(accident_id)
        self.assertEqual(len(obdobi), 1)
        self.assertEqual(obdobi[0][0], period_id)
        self.assertEqual(self._stav(accident_id), STAV_HOSPITALIZACE_ANO)

    def test_selhani_zapisu_vrati_puvodni_udaje(self) -> None:
        saved = self._s_hospitalizaci()
        accident_id = saved.id
        period_id = self._hospitalizace(accident_id)[0][0]
        original = Session.flush

        def selhani(session, *args, **kwargs):
            meni_uraz = any(obj.__class__.__name__ == "Accident" for obj in session.dirty)
            original(session, *args, **kwargs)
            if meni_uraz:
                raise RuntimeError("zápis selhal")

        with patch.object(Session, "flush", selhani):
            with self.assertRaises(RuntimeError):
                self.accidents.update_accident(
                    accident_id,
                    dpn_do=date(2026, 1, 26),
                    popis_urazoveho_deje="nový popis",
                    stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                    opakovane_dpn=[],
                    hospitalizace=[
                        self._polozka(period_id, date(2026, 1, 19), date(2026, 1, 21))
                    ],
                )
        self.assertEqual(self._dpn_do(accident_id), "2026-01-25")
        self.assertEqual(self._popis(accident_id), "")
        self.assertEqual(self._hospitalizace(accident_id)[0][2], "2026-01-18")

    def _zaklad(self):
        return self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 12),
            dpn_od=date(2026, 1, 12),
            dpn_do=date(2026, 1, 25),
        )

    def _s_hospitalizaci(self):
        return self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 12),
            dpn_od=date(2026, 1, 12),
            dpn_do=date(2026, 1, 25),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[self._nove(date(2026, 1, 18), date(2026, 1, 23))],
        )

    def _nove(self, zahajeni: date, ukonceni: date | None) -> dict:
        return self._polozka(None, zahajeni, ukonceni)

    def _polozka(self, period_id, zahajeni, ukonceni) -> dict:
        return {
            "period_id": period_id,
            "zahajeni": zahajeni,
            "ukonceni": ukonceni,
            "odstranit": False,
        }

    def _dpn(self, zahajeni: date, ukonceni: date | None) -> dict:
        return {
            "period_id": None,
            "zahajeni": zahajeni,
            "ukonceni": ukonceni,
            "odstranit": False,
            "potvrdit_odstraneni_evidence": False,
        }

    def _hospitalizace(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT id, poradi, zahajeni, ukonceni "
                "FROM accident_hospitalizations WHERE accident_id = ? ORDER BY poradi, id",
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _dpn_radky(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT id FROM accident_dpn_periods WHERE accident_id = ?",
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _stav(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT stav_hospitalizace FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _dpn_do(self, accident_id: int) -> str | None:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _popis(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            popis = connection.execute(
                "SELECT popis_urazoveho_deje FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()
        return popis or ""
