"""Uložení opakovaných DPN v jedné transakci s úrazem.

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

from moduly.kniha_urazu.sluzby.accident_episode_service import (
    CHYBA_DPN_PREKRYV,
    CHYBA_EVIDENCE,
    ObdobiChyba,
)


class OpakovaneDpnUlozeniTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-repeated-dpn-save-"))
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

    def test_prvni_ulozeni_noveho_urazu_s_opakovanou_dpn(self) -> None:
        saved = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
            opakovane_dpn=[self._nove(date(2026, 1, 20), date(2026, 1, 25))],
        )

        self.assertEqual(self._pocet("accidents"), 1)
        self.assertEqual(self._udaje(saved.id), ("2026-01-01", "2026-01-01", "2026-01-10"))
        obdobi = self._obdobi(saved.id)
        self.assertEqual(len(obdobi), 1)
        self.assertEqual(obdobi[0][1], 1)
        self.assertEqual(obdobi[0][2], "2026-01-20")
        self.assertEqual(obdobi[0][3], "2026-01-25")

    def test_soucasna_zmena_prvotni_a_opakovane_dpn(self) -> None:
        accident_id, period_id = self._ulozeny_par()
        saved = self.accidents.update_accident(
            accident_id,
            accident_date=date(2026, 1, 2),
            dpn_od=date(2026, 1, 2),
            dpn_do=date(2026, 1, 12),
            opakovane_dpn=[
                self._polozka(period_id, date(2026, 1, 20), date(2026, 1, 28))
            ],
        )

        self.assertIsNotNone(saved)
        self.assertEqual(self._udaje(accident_id), ("2026-01-02", "2026-01-02", "2026-01-12"))
        obdobi = self._obdobi(accident_id)
        self.assertEqual(len(obdobi), 1)
        self.assertEqual(obdobi[0][0], period_id)
        self.assertEqual(obdobi[0][2], "2026-01-20")
        self.assertEqual(obdobi[0][3], "2026-01-28")

        with self.assertRaises(ObdobiChyba) as chyba:
            self.accidents.update_accident(
                accident_id,
                dpn_do=date(2026, 1, 22),
                opakovane_dpn=[
                    self._polozka(period_id, date(2026, 1, 20), date(2026, 1, 28))
                ],
            )
        self.assertEqual(str(chyba.exception), CHYBA_DPN_PREKRYV)
        self.assertEqual(self._udaje(accident_id), ("2026-01-02", "2026-01-02", "2026-01-12"))
        self.assertEqual(self._obdobi(accident_id)[0][3], "2026-01-28")

    def test_selhani_zapisu_vrati_puvodni_udaje(self) -> None:
        accident_id, period_id = self._ulozeny_par()
        self._evidence(accident_id, period_id)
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
                    dpn_do=date(2026, 1, 12),
                    popis_urazoveho_deje="nemá se uložit",
                    opakovane_dpn=[
                        self._polozka(period_id, date(2026, 1, 20), date(2026, 1, 28))
                    ],
                )

        self.assertEqual(self._udaje(accident_id), ("2026-01-01", "2026-01-01", "2026-01-10"))
        obdobi = self._obdobi(accident_id)
        self.assertEqual(obdobi[0][0], period_id)
        self.assertEqual(obdobi[0][3], "2026-01-25")
        self.assertEqual(self._popis(accident_id), "")
        self.assertEqual(self._evidence_period_ids(accident_id), [period_id, period_id])

    def test_uprava_zachova_identifikator_a_evidenci(self) -> None:
        accident_id, period_id = self._ulozeny_par()
        self._evidence(accident_id, period_id)
        poradi = self._obdobi(accident_id)[0][1]

        self.accidents.update_accident(
            accident_id,
            opakovane_dpn=[
                self._polozka(period_id, date(2026, 2, 1), date(2026, 2, 4))
            ],
        )

        obdobi = self._obdobi(accident_id)
        self.assertEqual(len(obdobi), 1)
        self.assertEqual(obdobi[0][0], period_id)
        self.assertEqual(obdobi[0][1], poradi)
        self.assertEqual(obdobi[0][2], "2026-02-01")
        self.assertEqual(self._evidence_period_ids(accident_id), [period_id, period_id])

        with self.assertRaises(ObdobiChyba) as chyba:
            self.accidents.update_accident(
                accident_id,
                dpn_do=date(2026, 1, 11),
                opakovane_dpn=[
                    {
                        "period_id": period_id,
                        "zahajeni": date(2026, 2, 1),
                        "ukonceni": date(2026, 2, 4),
                        "odstranit": True,
                    }
                ],
            )
        self.assertEqual(str(chyba.exception), CHYBA_EVIDENCE)
        self.assertEqual(self._dpn_do(accident_id), "2026-01-10")
        self.assertEqual(self._obdobi(accident_id)[0][0], period_id)
        self.assertEqual(self._evidence_period_ids(accident_id), [period_id, period_id])

    def test_opakovane_ulozeni_nezaklada_duplicitu(self) -> None:
        accident_id, period_id = self._ulozeny_par()
        navrh = [self._polozka(period_id, date(2026, 1, 20), date(2026, 1, 25))]
        prvni = self.accidents.update_accident(
            accident_id,
            popis_urazoveho_deje="první uložení",
            opakovane_dpn=navrh,
        )
        druhe = self.accidents.update_accident(
            accident_id,
            popis_urazoveho_deje="druhé uložení",
            opakovane_dpn=navrh,
        )

        self.assertIsNotNone(prvni)
        self.assertIsNotNone(druhe)
        obdobi = self._obdobi(accident_id)
        self.assertEqual(len(obdobi), 1)
        self.assertEqual(obdobi[0][0], period_id)
        self.assertEqual(self._popis(accident_id), "druhé uložení")

    def test_neplatny_navrh_pri_zakladani_nezanecha_zaznam(self) -> None:
        with self.assertRaises(ObdobiChyba):
            self.accidents.create_accident(
                year=2026,
                jmeno_prijmeni="Jan Novák",
                accident_date=date(2026, 1, 1),
                dpn_od=date(2026, 1, 1),
                dpn_do=date(2026, 1, 10),
                opakovane_dpn=[self._nove(date(2026, 1, 5), date(2026, 1, 8))],
            )

        self.assertEqual(self._pocet("accidents"), 0)
        self.assertEqual(self._pocet("accident_dpn_periods"), 0)

    def _ulozeny_par(self) -> tuple[int, int]:
        saved = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
            opakovane_dpn=[self._nove(date(2026, 1, 20), date(2026, 1, 25))],
        )
        return int(saved.id), int(self._obdobi(saved.id)[0][0])

    def _nove(self, zahajeni: date, ukonceni: date | None) -> dict:
        return self._polozka(None, zahajeni, ukonceni)

    def _polozka(
        self,
        period_id: int | None,
        zahajeni: date,
        ukonceni: date | None,
    ) -> dict:
        return {
            "period_id": period_id,
            "zahajeni": zahajeni,
            "ukonceni": ukonceni,
            "odstranit": False,
            "potvrdit_odstraneni_evidence": False,
        }

    def _evidence(self, accident_id: int, period_id: int) -> None:
        from moduly.kniha_urazu.modely.accident_dpn_evidence import (
            AccidentDpnCareReturn,
            AccidentDpnRecordUpdate,
        )

        with self.session.transaction() as session:
            session.add(
                AccidentDpnRecordUpdate(
                    accident_id=accident_id,
                    period_id=period_id,
                    poradi=1,
                )
            )
            session.add(
                AccidentDpnCareReturn(
                    accident_id=accident_id,
                    period_id=period_id,
                    poradi=1,
                )
            )

    def _obdobi(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT id, poradi, zahajeni, ukonceni "
                "FROM accident_dpn_periods WHERE accident_id = ? ORDER BY poradi, id",
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _udaje(self, accident_id: int) -> tuple[str | None, str | None, str | None]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT accident_date, dpn_od, dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()

    def _dpn_do(self, accident_id: int) -> str | None:
        return self._udaje(accident_id)[2]

    def _popis(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT popis_urazoveho_deje FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _evidence_period_ids(self, accident_id: int) -> list[int]:
        connection = sqlite3.connect(str(self.database))
        try:
            updates = connection.execute(
                "SELECT period_id FROM accident_dpn_record_updates WHERE accident_id = ?",
                (accident_id,),
            ).fetchall()
            care = connection.execute(
                "SELECT period_id FROM accident_dpn_care_returns WHERE accident_id = ?",
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()
        return [row[0] for row in updates] + [row[0] for row in care]

    def _pocet(self, table: str) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            )
        finally:
            connection.close()
