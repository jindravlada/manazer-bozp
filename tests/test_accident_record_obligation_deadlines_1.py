"""Interní termíny povinností aktualizace. Ostrá databáze se neotevírá."""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    OBLIGATION_OIP_OBU_ZASLANI,
    SECTION_AKTUALIZACE_PO_DPN,
    SECTION_ODESLANI,
    dpn_distribution_reminder_due,
    dpn_signed_record_reminder_due,
    obligation_default_deadline,
)

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_CAS = (
    "moduly.kniha_urazu.sluzby.accident_record_version_service.technicky_cas"
)
_UNION = (
    "moduly.kniha_urazu.sluzby.accident_record_version_service."
    "employer_union_organization_active"
)
_REP = (
    "moduly.kniha_urazu.sluzby.accident_record_version_service."
    "employer_bozp_representative_active"
)


class AccidentRecordObligationDeadlineTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-deadlines-"))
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
        self._rep = patch(_REP, return_value=False)
        self._union.start()
        self._rep.start()
        from core.database.database_initializer import initialize_database

        initialize_database()

    def tearDown(self) -> None:
        self._rep.stop()
        self._union.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_navazujici_terminy_a_spolecna_povinnost(self) -> None:
        accident_id = self._accident()
        json_pred = self._json(accident_id)
        verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
        portal = self._povinnost(verze.id, "aktualizace_oip_obu_portal")
        podpis = self._povinnost(verze.id, "podepsany_aktualizovany_zaznam")
        zp = self._povinnost(verze.id, "aktualizace_zp")
        oo = self._povinnost(verze.id, "aktualizace_oo")

        self.assertEqual(self._pocet(self._reference(accident_id)), 0)
        self.assertEqual(portal.lhuta, "2026-03-03")
        self.assertEqual(podpis.lhuta, "")
        self.assertEqual(zp.lhuta, "")
        self.assertEqual(oo.lhuta, "")

        self.service.zaznamenat_splneni(portal.id, predano=True)
        self.assertEqual(self._povinnost(verze.id, "podepsany_aktualizovany_zaznam").lhuta, "")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_zp").lhuta, "")

        self.service.zaznamenat_splneni(portal.id, datum="2026-03-04")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta, "2026-03-03")
        self.assertEqual(
            self._povinnost(verze.id, "podepsany_aktualizovany_zaznam").lhuta,
            "2026-03-06",
        )
        self.assertEqual(self._povinnost(verze.id, "aktualizace_zp").lhuta, "")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oo").lhuta, "")

        podpis = self._povinnost(verze.id, "podepsany_aktualizovany_zaznam")
        self.service.zaznamenat_splneni(podpis.id, datum="2026-03-06", zpusob="osobně")
        for klic in ("aktualizace_zp", "aktualizace_zamestnanec", "aktualizace_oo"):
            self.assertEqual(self._povinnost(verze.id, klic).lhuta, "2026-03-10")
        self.assertEqual(
            self._povinnost(verze.id, "zakonna_pojistovna_aktualizace_zou").lhuta,
            "",
        )
        oo = self._povinnost(verze.id, "aktualizace_oo")
        self.assertEqual(len(oo.prijemci), 1)
        self.service.zaznamenat_predani(
            oo.id,
            "odborova_organizace",
            datum="2026-03-12",
        )
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oo").lhuta, "2026-03-10")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_zp").lhuta, "2026-03-10")
        self.assertEqual(
            self._povinnost(verze.id, "podepsany_aktualizovany_zaznam").zpusob,
            "osobně",
        )
        self.assertEqual(self._json(accident_id), json_pred)

    def test_vikend_a_statni_svatky(self) -> None:
        patek = self._zmena(self._accident(number="1/2026"), "vikend", datum=date(2026, 3, 6))
        self.assertEqual(
            self._povinnost(patek.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-09",
        )
        portal = self._povinnost(patek.id, "aktualizace_oip_obu_portal")
        self.service.zaznamenat_splneni(portal.id, datum="2026-03-06")
        self.assertEqual(
            self._povinnost(patek.id, "podepsany_aktualizovany_zaznam").lhuta,
            "2026-03-10",
        )

        velikonoce = self._zmena(
            self._accident(number="2/2026"),
            "svatek",
            datum=date(2026, 4, 2),
        )
        self.assertEqual(
            self._povinnost(velikonoce.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-04-07",
        )
        portal = self._povinnost(velikonoce.id, "aktualizace_oip_obu_portal")
        self.service.zaznamenat_splneni(portal.id, datum="2026-04-02")
        self.assertEqual(
            self._povinnost(velikonoce.id, "podepsany_aktualizovany_zaznam").lhuta,
            "2026-04-08",
        )
        podpis = self._povinnost(velikonoce.id, "podepsany_aktualizovany_zaznam")
        self.service.zaznamenat_splneni(podpis.id, datum="2026-04-07")
        self.assertEqual(
            self._povinnost(velikonoce.id, "aktualizace_zp").lhuta,
            "2026-04-09",
        )
        self.assertEqual(
            self._povinnost(velikonoce.id, "aktualizace_oo").lhuta,
            "2026-04-09",
        )

        vanoce = self._zmena(
            self._accident(number="3/2026"),
            "vanoce",
            datum=date(2026, 12, 23),
        )
        self.assertEqual(
            self._povinnost(vanoce.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-12-28",
        )

    def test_chybejici_zjisteni_pouzije_den_zalozeni(self) -> None:
        accident_id = self._accident(number="4/2026")
        with patch(_CAS, return_value=datetime(2026, 3, 6, 15, 30)):
            verze = self._zmena(accident_id, "bez-data")
        self.assertIsNone(verze.datum_zjisteni)
        self.assertEqual(
            self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-09",
        )
        self.assertEqual(
            self._povinnost(verze.id, "podepsany_aktualizovany_zaznam").lhuta,
            "",
        )
        self.assertEqual(self._povinnost(verze.id, "aktualizace_zp").lhuta, "")

    def test_termin_odeslani_lze_zkratit_a_nelze_prodlouzit(self) -> None:
        accident_id = self._accident(number="5/2026")
        with patch(_CAS, return_value=datetime(2026, 3, 13, 15, 30)):
            verze = self._zmena(accident_id, "zmena-1")
        self.assertEqual(
            self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-16",
        )

        self.service.doplnit_zjisteni(verze.id, poznamka_zjisteni="beze změny data")
        self.assertEqual(
            self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-16",
        )

        self.service.doplnit_zjisteni(verze.id, datum_zjisteni=date(2026, 3, 12))
        self.assertEqual(
            self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-13",
        )

        with patch(_CAS, return_value=datetime(2026, 4, 30, 8, 0)):
            druha = self.service.zaznamenat_zmenu(
                accident_id,
                puvod="dpn",
                duvod="Další DPN",
                klic_zmeny="zmena-2",
                datum_zjisteni=date(2026, 4, 30),
            )
        self.assertFalse(druha.nova_verze)
        self.assertEqual(druha.verze.datum_zjisteni, date(2026, 3, 12))
        self.assertEqual(
            self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-13",
        )
        self.assertEqual(self._pocet_klicu(verze.id, "aktualizace_oip_obu_portal"), 1)

        self.service.doplnit_zjisteni(verze.id, datum_zjisteni=date(2026, 3, 23))
        self.assertEqual(
            self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-13",
        )

        self.service.doplnit_zjisteni(verze.id, datum_zjisteni=date(2026, 3, 12))
        portal = self._povinnost(verze.id, "aktualizace_oip_obu_portal")
        self.service.zaznamenat_splneni(portal.id, datum="2026-03-13", zpusob="Portál SÚIP")
        self.service.doplnit_zjisteni(verze.id, datum_zjisteni=date(2026, 3, 2))
        ulozeny = self._povinnost(verze.id, "aktualizace_oip_obu_portal")
        self.assertEqual(ulozeny.lhuta, "2026-03-13")
        self.assertEqual(ulozeny.datum, "2026-03-13")
        self.assertEqual(ulozeny.zpusob, "Portál SÚIP")

    def test_terminy_aktualizaci_jsou_nezavisle(self) -> None:
        accident_id = self._accident(number="6/2026")
        prvni = self._zmena(accident_id, "prvni", datum=date(2026, 3, 2))
        self._stav(prvni.id, "odeslana")
        druha = self._zmena(accident_id, "druha", datum=date(2026, 3, 6))

        self.assertEqual(druha.poradi, 2)
        self.assertEqual(
            self._povinnost(prvni.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-03",
        )
        self.assertEqual(
            self._povinnost(druha.id, "aktualizace_oip_obu_portal").lhuta,
            "2026-03-09",
        )

        portal = self._povinnost(druha.id, "aktualizace_oip_obu_portal")
        self.service.zaznamenat_splneni(portal.id, datum="2026-03-06")
        podpis = self._povinnost(druha.id, "podepsany_aktualizovany_zaznam")
        self.service.zaznamenat_splneni(podpis.id, datum="2026-03-06")

        self.assertEqual(self._povinnost(prvni.id, "podepsany_aktualizovany_zaznam").lhuta, "")
        self.assertEqual(self._povinnost(prvni.id, "aktualizace_zp").lhuta, "")
        self.assertEqual(self._povinnost(druha.id, "aktualizace_zp").lhuta, "2026-03-10")
        self.assertEqual(self._povinnost(druha.id, "aktualizace_oo").lhuta, "2026-03-10")

    def test_opakovane_vyhodnoceni_nemeni_stanovene_terminy(self) -> None:
        accident_id = self._accident(number="7/2026", podezreni="")
        verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
        podpis = self._povinnost(verze.id, "podepsany_aktualizovany_zaznam")
        self.service.zaznamenat_splneni(podpis.id, datum="2026-03-06")
        pred = self._lhuty(verze.id)

        self._zmena(accident_id, "zmena-2", datum=date(2026, 4, 30))
        self._zmena(accident_id, "zmena-1", datum=date(2026, 1, 1))
        self.assertEqual(self._lhuty(verze.id), pred)
        self.assertEqual(self._pocet_klicu(verze.id, "aktualizace_zp"), 1)
        self.assertEqual(pred["aktualizace_zp"], "2026-03-10")
        self.assertEqual(pred["aktualizace_oo"], "2026-03-10")

        with patch(_UNION, return_value=False):
            self._zmena(accident_id, "zmena-3")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oo").lhuta, "2026-03-10")
        self.assertFalse(self._povinnost(verze.id, "aktualizace_oo").ovlivnuje_splneni)
        self.assertEqual(self._povinnost(verze.id, "aktualizace_zp").lhuta, "2026-03-10")

        self._podezreni(accident_id, "ANO")
        self._zmena(accident_id, "zmena-4")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_policie").lhuta, "2026-03-10")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_zp").lhuta, "2026-03-10")
        self.assertEqual(self._pocet_klicu(verze.id, "aktualizace_policie"), 1)

    def test_smrtelny_uraz_preda_rodine_jednim_terminem(self) -> None:
        accident_id = self._accident(number="8/2026", druh="smrtelný pracovní úraz")
        verze = self._zmena(accident_id, "smrt", datum=date(2026, 3, 2))
        podpis = self._povinnost(verze.id, "podepsany_aktualizovany_zaznam")
        self.service.zaznamenat_splneni(podpis.id, datum="2026-03-06")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_rodina").lhuta, "2026-03-10")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_zp").lhuta, "2026-03-10")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_policie").lhuta, "2026-03-10")
        self.assertNotIn("aktualizace_zamestnanec", self._lhuty(verze.id))

    def test_migrovana_aktualizace_a_prvotni_zaznam_si_ponechaji_dosavadni_terminy(self) -> None:
        accident_id = self._accident(number="9/2026")
        version_id = self._migrovana(accident_id)
        self._zmena(accident_id, "historie-1")
        self.service.doplnit_zjisteni(version_id, datum_zjisteni=date(2026, 1, 2))
        portal = self._povinnost(version_id, "aktualizace_oip_obu_portal")
        self.service.zaznamenat_splneni(portal.id, datum="2026-01-06")

        self.assertEqual(
            self._povinnost(version_id, "aktualizace_oip_obu_portal").lhuta,
            "2026-02-02",
        )
        self.assertEqual(
            self._povinnost(version_id, "aktualizace_oip_obu_portal").zpusob,
            "Portál SÚIP",
        )
        self.assertEqual(
            self._povinnost(version_id, "aktualizace_oip_obu_portal").upresneni,
            "původní portál",
        )
        podpis = self._povinnost(version_id, "podepsany_aktualizovany_zaznam")
        self.assertEqual(podpis.lhuta, "")
        self.assertEqual(podpis.upresneni, "původní podpisy")
        zp = self._povinnost(version_id, "aktualizace_zp")
        self.assertEqual(zp.lhuta, "2026-02-10")
        self.assertEqual(zp.datum, "2026-02-01")
        self.assertEqual(zp.zpusob, "osobně")
        self.assertEqual(self._povinnost(version_id, "aktualizace_oo").lhuta, "2026-02-10")
        self.assertEqual(self._povinnost(version_id, "aktualizace_zamestnanec").lhuta, "")

        accident = SimpleNamespace(
            druh_urazu=_DRUH,
            podezreni_trestny_cin="NE",
            dpn_od=date(2026, 3, 2),
            dpn_do=date(2026, 3, 20),
            accident_date=date(2026, 3, 1),
            dalsi_zamestnavatel_typ="",
        )
        saved = {
            "admin_zaslani": [
                {
                    "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                    "datum": "2026-04-03",
                    "predano": True,
                }
            ]
        }
        signed_due = dpn_signed_record_reminder_due(
            accident,
            saved,
            union_organization_active=False,
        )
        self.assertEqual(signed_due, date(2026, 4, 5))
        self.assertEqual(signed_due, date(2026, 4, 3) + timedelta(days=2))
        saved["dpn_record_update"] = {
            "signed_record_done": True,
            "signed_record_date": "2026-04-03",
        }
        self.assertEqual(
            dpn_distribution_reminder_due(
                accident,
                saved,
                union_organization_active=False,
            ),
            date(2026, 4, 5),
        )
        self.assertEqual(
            obligation_default_deadline(
                date(2026, 4, 2),
                obligation_key=OBLIGATION_OIP_OBU_ZASLANI,
                section=SECTION_ODESLANI,
            ),
            date(2026, 4, 27),
        )
        self.assertIsNone(
            obligation_default_deadline(
                date(2026, 3, 6),
                obligation_key=OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                section=SECTION_AKTUALIZACE_PO_DPN,
            )
        )

    def _zmena(self, accident_id: int, klic: str, *, datum: date | None = None):
        kwargs = {}
        if datum is not None:
            kwargs["datum_zjisteni"] = datum
        return self.service.zaznamenat_zmenu(
            accident_id,
            puvod="dpn",
            duvod="Ukončení DPN",
            klic_zmeny=klic,
            **kwargs,
        ).verze

    def _accident(
        self,
        *,
        number: str = "3/2026",
        druh: str = _DRUH,
        podezreni: str = "",
    ) -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        with self.session.transaction() as session:
            accident = Accident(
                number=number,
                year=2026,
                jmeno_prijmeni="Jan Novák",
                accident_date=date(2026, 3, 1),
                dpn_od=date(2026, 3, 2),
                dpn_do=date(2026, 3, 20),
                druh_urazu=druh,
                podezreni_trestny_cin=podezreni,
            )
            session.add(accident)
            session.flush()
            session.add(
                AccidentInvestigation(
                    accident_id=accident.id,
                    zajisteni_dukazu_json=json.dumps(
                        {
                            "admin_ohlaseni": [],
                            "admin_zaslani": [
                                {
                                    "key": OBLIGATION_OIP_OBU_ZASLANI,
                                    "predano": True,
                                    "datum": "2026-03-10",
                                }
                            ],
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

    def _lhuty(self, version_id: int) -> dict[str, str]:
        return {
            item.klic: item.lhuta
            for item in self.service.nacti_povinnosti(version_id)
        }

    def _reference(self, accident_id: int) -> int | None:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT id FROM accident_record_versions "
                "WHERE accident_id = ? AND poradi = 0",
                (accident_id,),
            ).fetchone()
            return None if row is None else int(row[0])
        finally:
            connection.close()

    def _pocet(self, version_id: int | None) -> int:
        if version_id is None:
            return 0
        return len(self.service.nacti_povinnosti(version_id))

    def _pocet_klicu(self, version_id: int, klic: str) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_record_obligations "
                    "WHERE version_id = ? AND klic = ?",
                    (version_id, klic),
                ).fetchone()[0]
            )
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

    def _stav(self, version_id: int, stav: str) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accident_record_versions SET stav = ? WHERE id = ?",
                (stav, version_id),
            )
            connection.commit()
        finally:
            connection.close()

    def _podezreni(self, accident_id: int, hodnota: str) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accidents SET podezreni_trestny_cin = ? WHERE id = ?",
                (hodnota, accident_id),
            )
            connection.commit()
        finally:
            connection.close()

    def _migrovana(self, accident_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                INSERT INTO accident_record_versions (
                    accident_id, poradi, druh, stav, poznamka_zjisteni, vznik_migraci
                ) VALUES (?, 0, 'prvotni', 'neodeslana', '', 1)
                """,
                (accident_id,),
            )
            aktualizace = connection.execute(
                """
                INSERT INTO accident_record_versions (
                    accident_id, poradi, druh, stav, poznamka_zjisteni, vznik_migraci
                ) VALUES (?, 1, 'aktualizace', 'neodeslana', '', 1)
                """,
                (accident_id,),
            )
            version_id = int(aktualizace.lastrowid)
            radky = (
                (
                    "aktualizace_oip_obu_portal",
                    0,
                    "2026-02-02",
                    "",
                    "Portál SÚIP",
                    "původní portál",
                ),
                (
                    "podepsany_aktualizovany_zaznam",
                    0,
                    "",
                    "",
                    "",
                    "původní podpisy",
                ),
                (
                    "aktualizace_zp",
                    1,
                    "2026-02-10",
                    "2026-02-01",
                    "osobně",
                    "původní předání",
                ),
                (
                    "aktualizace_oo",
                    0,
                    "2026-02-10",
                    "",
                    "",
                    "společné",
                ),
            )
            for klic, predano, lhuta, datum, zpusob, upresneni in radky:
                connection.execute(
                    """
                    INSERT INTO accident_record_obligations(
                        version_id, klic, nazev, sekce, predano, kompletni,
                        lhuta, datum, cas, zpusob, upresneni, ovlivnuje_splneni
                    ) VALUES (?, ?, ?, 'aktualizace_po_dpn', ?, 0, ?, ?, '', ?, ?, 1)
                    """,
                    (version_id, klic, klic, predano, lhuta, datum, zpusob, upresneni),
                )
            connection.commit()
            return version_id
        finally:
            connection.close()
