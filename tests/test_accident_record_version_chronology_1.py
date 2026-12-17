"""Chronologie datumů plnění aktualizace. Ostrá databáze se neotevírá."""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    CHYBA_DATUM_BUDOUCNOST,
    CHYBA_DATUM_SPLNENI,
    CHYBA_ODESLANI_PRED_ZJISTENIM,
    CHYBA_PODPIS_PRED_ODESLANIM,
    CHYBA_PREDANI_PRED_PODPISEM,
    VerzeZaznamuChyba,
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    OBLIGATION_AKTUALIZACE_ZP,
    OBLIGATION_OIP_OBU_ZASLANI,
)

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_UNION = (
    "moduly.kniha_urazu.sluzby.accident_record_version_service."
    "employer_union_organization_active"
)
_REP = (
    "moduly.kniha_urazu.sluzby.accident_record_version_service."
    "employer_bozp_representative_active"
)
KLIC_PODPIS = "podepsany_aktualizovany_zaznam"


class RecordVersionChronologyTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-chronology-"))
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
        self.service = accident_record_version_service
        self._union = patch(_UNION, return_value=True)
        self._rep = patch(_REP, return_value=True)
        self._union.start()
        self._rep.start()
        self._poradi_urazu = 0
        from core.database.database_initializer import initialize_database

        initialize_database()

    def tearDown(self) -> None:
        self._rep.stop()
        self._union.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_navaznost_stejny_den_a_zalozeni_neni_hranice(self) -> None:
        verze_id = self._verze()
        self._sql(
            "UPDATE accident_record_versions SET zalozeno = ? WHERE id = ?",
            ("2026-12-01 08:00:00", verze_id),
        )
        self.service.doplnit_zjisteni(verze_id, datum_zjisteni=date(2026, 3, 2))
        portal = self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        self.service.zaznamenat_splneni(portal.id, datum="2026-03-02")
        self.service.zaznamenat_splneni(
            self._povinnost(verze_id, KLIC_PODPIS).id,
            datum="2026-03-02",
        )
        self.service.zaznamenat_splneni(
            self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_ZP).id,
            datum="2026-03-02",
        )
        oo = self._povinnost(verze_id, "aktualizace_oo")
        self.service.zaznamenat_predani(oo.id, "odborova_organizace", datum="2026-03-02")
        self.service.zaznamenat_predani(
            oo.id, "zastupce_zamestnancu_bozp", datum="2026-03-02"
        )
        self.assertEqual(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum, "2026-03-02")
        self.assertEqual(self._povinnost(verze_id, KLIC_PODPIS).datum, "2026-03-02")
        self.assertEqual(self._radek_zalozeno(verze_id), "2026-12-01 08:00:00")

        dnesni = self._verze()
        self.service.zaznamenat_splneni(
            self._povinnost(dnesni, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).id,
            datum=date.today().isoformat(),
        )
        self.assertEqual(
            self._povinnost(dnesni, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum,
            date.today().isoformat(),
        )

    def test_rozpor_a_oprava_se_neulozi(self) -> None:
        verze_id = self._verze(zjisteni=date(2026, 3, 2))
        portal = self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.zaznamenat_splneni(portal.id, datum="2026-03-01")
        self.assertEqual(str(chyba.exception), CHYBA_ODESLANI_PRED_ZJISTENIM)
        self.assertEqual(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum, "")

        self.service.zaznamenat_splneni(portal.id, datum="2026-03-04")
        podpis = self._povinnost(verze_id, KLIC_PODPIS)
        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.zaznamenat_splneni(podpis.id, datum="2026-03-03")
        self.assertEqual(str(chyba.exception), CHYBA_PODPIS_PRED_ODESLANIM)
        self.assertEqual(self._povinnost(verze_id, KLIC_PODPIS).datum, "")

        self.service.zaznamenat_splneni(podpis.id, datum="2026-03-06")
        oo = self._povinnost(verze_id, "aktualizace_oo")
        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.zaznamenat_predani(oo.id, "zastupce_zamestnancu_bozp", datum="2026-03-05")
        self.assertIn("zástupci zaměstnanců pro BOZP", str(chyba.exception))
        self.assertIn("nesmí předcházet datu podpisu", str(chyba.exception))
        self.assertEqual(
            self._prijemce(verze_id, "zastupce_zamestnancu_bozp").datum,
            "",
        )
        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.zaznamenat_splneni(
                self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_ZP).id,
                datum="2026-03-05",
            )
        self.assertIn("zdravotní pojišťovně", str(chyba.exception))
        self.assertEqual(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_ZP).datum, "")

        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.zaznamenat_splneni(
                self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_ZP).id,
                datum=(date.today() + timedelta(days=1)).isoformat(),
            )
        self.assertEqual(str(chyba.exception), CHYBA_DATUM_BUDOUCNOST)
        self.assertEqual(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_ZP).datum, "")

        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.zaznamenat_splneni(portal.id, datum="31.13.2026")
        self.assertEqual(str(chyba.exception), CHYBA_DATUM_SPLNENI)

        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.ulozit_evidenci_plneni(
                [
                    {"obligation_id": portal.id, "datum": "2026-03-20"},
                    {"obligation_id": podpis.id, "datum": "2026-03-18"},
                ]
            )
        self.assertEqual(str(chyba.exception), CHYBA_PODPIS_PRED_ODESLANIM)
        self.assertEqual(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum, "2026-03-04")
        self.assertEqual(self._povinnost(verze_id, KLIC_PODPIS).datum, "2026-03-06")

        self.service.ulozit_evidenci_plneni(
            [
                {"obligation_id": portal.id, "datum": "2026-03-20"},
                {"obligation_id": podpis.id, "datum": "2026-03-20"},
            ]
        )
        self.assertEqual(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum, "2026-03-20")
        self.assertEqual(self._povinnost(verze_id, KLIC_PODPIS).datum, "2026-03-20")

        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.doplnit_zjisteni(verze_id, datum_zjisteni=date(2026, 3, 21))
        self.assertEqual(str(chyba.exception), CHYBA_ODESLANI_PRED_ZJISTENIM)
        self.assertEqual(self._zjisteni(verze_id), "2026-03-02")

    def test_migrovana_data_se_sama_neopravuji(self) -> None:
        verze_id = self._verze()
        portal = self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        podpis = self._povinnost(verze_id, KLIC_PODPIS)
        self._sql(
            "UPDATE accident_record_versions SET vznik_migraci = 1 WHERE id = ?",
            (verze_id,),
        )
        self._sql(
            "UPDATE accident_record_obligations SET datum = ? WHERE id = ?",
            ("2026-03-10", portal.id),
        )
        self._sql(
            "UPDATE accident_record_obligations SET datum = ? WHERE id = ?",
            ("2026-03-01", podpis.id),
        )
        self.assertEqual(self._povinnost(verze_id, KLIC_PODPIS).datum, "2026-03-01")
        self.service.zaznamenat_splneni(portal.id, zpusob="Portál SÚIP")
        self.assertEqual(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).datum, "2026-03-10")
        self.assertEqual(self._povinnost(verze_id, KLIC_PODPIS).datum, "2026-03-01")
        self.assertEqual(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).zpusob, "Portál SÚIP")

        with self.assertRaises(VerzeZaznamuChyba):
            self.service.zaznamenat_splneni(podpis.id, datum="2026-03-09")
        self.assertEqual(self._povinnost(verze_id, KLIC_PODPIS).datum, "2026-03-01")
        self.service.zaznamenat_splneni(podpis.id, datum="2026-03-10")
        self.assertEqual(self._povinnost(verze_id, KLIC_PODPIS).datum, "2026-03-10")

    def _verze(self, zjisteni: date | None = None) -> int:
        accident_id = self._accident()
        verze = self.service.zaznamenat_zmenu(
            accident_id,
            puvod="rucni",
            duvod="Nová hospitalizace",
            klic_zmeny="chronologie",
            datum_zjisteni=zjisteni,
        )
        return int(verze.verze.id)

    def _accident(self) -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        with self.session.transaction() as session:
            self._poradi_urazu += 1
            accident = Accident(
                number=f"{self._poradi_urazu}/2026",
                year=2026,
                jmeno_prijmeni="Jan Novák",
                accident_date=date(2026, 3, 1),
                dpn_od=date(2026, 3, 2),
                dpn_do=date(2026, 3, 20),
                druh_urazu=_DRUH,
                podezreni_trestny_cin="",
            )
            session.add(accident)
            session.flush()
            session.add(
                AccidentInvestigation(
                    accident_id=accident.id,
                    zajisteni_dukazu_json=json.dumps(
                        {
                            "admin_zaslani": [
                                {
                                    "key": OBLIGATION_OIP_OBU_ZASLANI,
                                    "datum": "2026-03-04",
                                    "predano": True,
                                }
                            ]
                        },
                        ensure_ascii=False,
                    ),
                )
            )
            session.commit()
            return int(accident.id)

    def _povinnost(self, version_id: int, klic: str):
        for item in self.service.nacti_povinnosti(version_id):
            if item.klic == klic:
                return item
        self.fail(klic)

    def _prijemce(self, version_id: int, kod: str):
        oo = self._povinnost(version_id, "aktualizace_oo")
        for item in oo.prijemci:
            if item.prijemce == kod:
                return item
        self.fail(kod)

    def _zjisteni(self, version_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            hodnota = connection.execute(
                "SELECT datum_zjisteni FROM accident_record_versions WHERE id = ?",
                (version_id,),
            ).fetchone()[0]
        finally:
            connection.close()
        return str(hodnota or "")

    def _radek_zalozeno(self, version_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return str(
                connection.execute(
                    "SELECT zalozeno FROM accident_record_versions WHERE id = ?",
                    (version_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _sql(self, prikaz: str, hodnoty: tuple) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(prikaz, hodnoty)
            connection.commit()
        finally:
            connection.close()
