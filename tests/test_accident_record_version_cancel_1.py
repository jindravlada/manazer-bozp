"""Zrušení chybně založené aktualizace. Ostrá databáze se neotevírá."""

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

from sqlalchemy.orm import Session

from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    CHYBA_ZRUSENA,
    CHYBA_ZRUSENI_DELKA,
    CHYBA_ZRUSENI_DUVOD,
    CHYBA_ZRUSENI_ODESLANO,
    CHYBA_ZRUSENI_REFERENCE,
    CHYBA_ZRUSENI_STAV,
    VerzeZaznamuChyba,
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
)

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_CAS = "moduly.kniha_urazu.sluzby.accident_record_version_service.technicky_cas"
_UNION = (
    "moduly.kniha_urazu.sluzby.accident_record_version_service."
    "employer_union_organization_active"
)
_REP = (
    "moduly.kniha_urazu.sluzby.accident_record_version_service."
    "employer_bozp_representative_active"
)


class AccidentRecordVersionCancelTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-cancel-"))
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

    def test_zrusi_neodeslanou_a_ponecha_historii(self) -> None:
        accident_id = self._accident()
        json_pred = self._json(accident_id)
        verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
        portal = self._povinnost(verze.id, "aktualizace_oip_obu_portal")
        self.service.zaznamenat_splneni(portal.id, zpusob="Portál SÚIP")
        zp = self._povinnost(verze.id, "aktualizace_zp")
        self.service.zaznamenat_splneni(zp.id, datum="2026-03-11", upresneni="předáno")
        pred_povinnosti = self._povinnosti(verze.id)
        pred_prijemci = self._prijemci(verze.id)
        pred_duvody = self._duvody(verze.id)
        zjisteni = (verze.datum_zjisteni, verze.poznamka_zjisteni, verze.zalozeno)

        with patch(_CAS, return_value=datetime(2026, 4, 2, 9, 15, 30)):
            zrusena = self.service.zrusit_aktualizaci(
                verze.id,
                "  Chybně založená aktualizace  ",
            )

        self.assertEqual(zrusena.stav, "zrusena")
        self.assertEqual(zrusena.datum_zruseni, date(2026, 4, 2))
        self.assertEqual(zrusena.cas_zruseni, "09:15:30")
        self.assertEqual(zrusena.duvod_zruseni, "Chybně založená aktualizace")
        self.assertEqual(
            (zrusena.datum_zjisteni, zrusena.poznamka_zjisteni, zrusena.zalozeno),
            zjisteni,
        )
        self.assertEqual(self._povinnosti(verze.id), pred_povinnosti)
        pojistovna = [
            row
            for row in self._povinnosti(verze.id)
            if row[0] == "zakonna_pojistovna_aktualizace_zou"
        ]
        self.assertEqual(len(pojistovna), 1)
        self.assertEqual(pojistovna[0][1], 1)
        self.assertEqual(pojistovna[0][4], "")
        self.assertEqual(self._prijemci(verze.id), pred_prijemci)
        self.assertEqual(self._duvody(verze.id), pred_duvody)
        self.assertEqual(self._json(accident_id), json_pred)
        self.assertEqual(self._stav(self._verze_poradi(accident_id, 0)), "neodeslana")

        with self.assertRaises(VerzeZaznamuChyba) as again:
            self.service.zrusit_aktualizaci(verze.id, "Znovu")
        self.assertEqual(str(again.exception), CHYBA_ZRUSENI_STAV)
        self.assertEqual(self._zruseni(verze.id)[2], "Chybně založená aktualizace")

    def test_odmitne_odeslanou_splnenou_referenci_a_dolozene_odeslani(self) -> None:
        accident_id = self._accident()
        neodeslana = self._zmena(accident_id, "neodeslana", datum=date(2026, 3, 2))
        self._datum_portalu(neodeslana.id, "2026-03-04")
        with self.assertRaises(VerzeZaznamuChyba) as odeslani:
            self.service.zrusit_aktualizaci(neodeslana.id, "Nemá se zrušit")
        self.assertEqual(str(odeslani.exception), CHYBA_ZRUSENI_ODESLANO)
        self.assertEqual(self._stav(neodeslana.id), "neodeslana")
        self.assertEqual(self._zruseni(neodeslana.id), (None, "", ""))

        odeslana = self._zmena(self._accident(number="2/2026"), "odeslana")
        self._ulozit_stav(odeslana.id, "odeslana")
        with self.assertRaises(VerzeZaznamuChyba) as odeslana_chyba:
            self.service.zrusit_aktualizaci(odeslana.id, "Nemá se zrušit")
        self.assertEqual(str(odeslana_chyba.exception), CHYBA_ZRUSENI_STAV)
        self.assertEqual(self._stav(odeslana.id), "odeslana")

        splnena = self._zmena(self._accident(number="3/2026"), "splnena")
        self._ulozit_stav(splnena.id, "splnena")
        with self.assertRaises(VerzeZaznamuChyba) as splnena_chyba:
            self.service.zrusit_aktualizaci(splnena.id, "Nemá se zrušit")
        self.assertEqual(str(splnena_chyba.exception), CHYBA_ZRUSENI_STAV)
        self.assertEqual(self._stav(splnena.id), "splnena")

        reference = self._verze_poradi(accident_id, 0)
        with self.assertRaises(VerzeZaznamuChyba) as reference_chyba:
            self.service.zrusit_aktualizaci(reference, "Nemá se zrušit")
        self.assertEqual(str(reference_chyba.exception), CHYBA_ZRUSENI_REFERENCE)
        self.assertEqual(self._stav(reference), "neodeslana")
        self.assertEqual(self._zruseni(reference), (None, "", ""))

    def test_cislo_a_klice_zustanou_obsazene(self) -> None:
        accident_id = self._accident(number="4/2026")
        verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
        self.service.zrusit_aktualizaci(verze.id, "Chybně založená")

        opakovani = self.service.zaznamenat_zmenu(
            accident_id,
            puvod="dpn",
            duvod="Ukončení DPN",
            klic_zmeny="zmena-1",
        )
        self.assertFalse(opakovani.nova_verze)
        self.assertFalse(opakovani.novy_duvod)
        self.assertEqual(opakovani.verze.id, verze.id)
        self.assertEqual(opakovani.verze.stav, "zrusena")

        with self.assertRaises(VerzeZaznamuChyba):
            self.service.zaznamenat_zmenu(
                accident_id,
                puvod="hospitalizace",
                duvod="Jiný text",
                klic_zmeny="zmena-1",
            )
        self.assertEqual(self._duvody(verze.id), [("dpn", "Ukončení DPN", "zmena-1")])

        nova = self._zmena(accident_id, "zmena-2", datum=date(2026, 3, 6))
        self.assertEqual(nova.poradi, 2)
        self.assertEqual(nova.stav, "neodeslana")
        self.assertEqual(nova.duvod_zruseni, "")
        self.assertEqual(self._stav(verze.id), "zrusena")
        self.assertEqual([row[0] for row in self._poradi(accident_id)], [0, 1, 2])

    def test_zrusena_neprijme_dalsi_zmeny_evidence(self) -> None:
        accident_id = self._accident(number="5/2026")
        verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
        self.service.zrusit_aktualizaci(verze.id, "Chybně založená")
        portal = self._povinnost(verze.id, "aktualizace_oip_obu_portal")
        oo = self._povinnost(verze.id, "aktualizace_oo")
        pred = self._povinnosti(verze.id)

        with self.assertRaises(VerzeZaznamuChyba) as splneni:
            self.service.zaznamenat_splneni(portal.id, datum="2026-03-04")
        with self.assertRaises(VerzeZaznamuChyba) as predani:
            self.service.zaznamenat_predani(oo.id, "odborova_organizace", datum="2026-03-12")
        with self.assertRaises(VerzeZaznamuChyba) as zjisteni:
            self.service.doplnit_zjisteni(verze.id, datum_zjisteni=date(2026, 3, 1))
        self.assertEqual(str(splneni.exception), CHYBA_ZRUSENA)
        self.assertEqual(str(predani.exception), CHYBA_ZRUSENA)
        self.assertEqual(str(zjisteni.exception), CHYBA_ZRUSENA)
        self.assertEqual(self._povinnosti(verze.id), pred)
        self.assertEqual(self._nactena(verze.id).datum_zjisteni, date(2026, 3, 2))
        self.assertEqual(self._duvody(verze.id), [("dpn", "Ukončení DPN", "zmena-1")])

    def test_prazdny_a_prilis_dlouhy_duvod_nic_nezapise(self) -> None:
        verze = self._zmena(self._accident(number="6/2026"), "zmena-1")
        for duvod, chyba in (("", CHYBA_ZRUSENI_DUVOD), ("   ", CHYBA_ZRUSENI_DUVOD), ("x" * 201, CHYBA_ZRUSENI_DELKA)):
            with self.subTest(delka=len(duvod)):
                with self.assertRaises(VerzeZaznamuChyba) as caught:
                    self.service.zrusit_aktualizaci(verze.id, duvod)
                self.assertEqual(str(caught.exception), chyba)
        self.assertEqual(self._stav(verze.id), "neodeslana")
        self.assertEqual(self._zruseni(verze.id), (None, "", ""))
        self.service.zrusit_aktualizaci(verze.id, "x" * 200)
        self.assertEqual(self._zruseni(verze.id)[2], "x" * 200)

    def test_chyba_v_transakci_nic_nezapise(self) -> None:
        verze = self._zmena(self._accident(number="7/2026"), "zmena-1")
        with patch.object(Session, "flush", side_effect=RuntimeError("selhání")):
            with self.assertRaises(RuntimeError):
                self.service.zrusit_aktualizaci(verze.id, "Chybně založená")
        self.assertEqual(self._stav(verze.id), "neodeslana")
        self.assertEqual(self._zruseni(verze.id), (None, "", ""))
        self.assertEqual(self._duvody(verze.id), [("dpn", "Ukončení DPN", "zmena-1")])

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

    def _accident(self, *, number: str = "1/2026") -> int:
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
                druh_urazu=_DRUH,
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
                                    "predano": True,
                                    "datum": "2026-03-10",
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

    def _nactena(self, version_id: int):
        for item in self.service.nacti_verze(self._accident_verze(version_id)):
            if item.id == version_id:
                return item
        self.fail(str(version_id))

    def _accident_verze(self, version_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT accident_id FROM accident_record_versions WHERE id = ?",
                    (version_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _stav(self, version_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT stav FROM accident_record_versions WHERE id = ?",
                (version_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _zruseni(self, version_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT datum_zruseni, cas_zruseni, duvod_zruseni
                FROM accident_record_versions WHERE id = ?
                """,
                (version_id,),
            ).fetchone()
        finally:
            connection.close()

    def _ulozit_stav(self, version_id: int, stav: str) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accident_record_versions SET stav = ? WHERE id = ?",
                (stav, version_id),
            )
            connection.commit()
        finally:
            connection.close()

    def _datum_portalu(self, version_id: int, datum: str) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                UPDATE accident_record_obligations
                SET datum = ?, predano = 0, kompletni = 0
                WHERE version_id = ? AND klic = 'aktualizace_oip_obu_portal'
                """,
                (datum, version_id),
            )
            connection.commit()
        finally:
            connection.close()

    def _verze_poradi(self, accident_id: int, poradi: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT id FROM accident_record_versions "
                    "WHERE accident_id = ? AND poradi = ?",
                    (accident_id, poradi),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _poradi(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT poradi FROM accident_record_versions "
                "WHERE accident_id = ? ORDER BY poradi",
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _duvody(self, version_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT puvod, duvod, klic_zmeny
                FROM accident_record_version_reasons
                WHERE version_id = ? ORDER BY id
                """,
                (version_id,),
            ).fetchall()
        finally:
            connection.close()

    def _povinnosti(self, version_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT klic, ovlivnuje_splneni, predano, kompletni, lhuta,
                       datum, cas, zpusob, upresneni
                FROM accident_record_obligations
                WHERE version_id = ? ORDER BY klic
                """,
                (version_id,),
            ).fetchall()
        finally:
            connection.close()

    def _prijemci(self, version_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT prijemce, ovlivnuje_splneni, predano, datum, cas, zpusob, upresneni
                FROM accident_record_obligation_recipients
                WHERE obligation_id IN (
                    SELECT id FROM accident_record_obligations WHERE version_id = ?
                )
                ORDER BY prijemce
                """,
                (version_id,),
            ).fetchall()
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
