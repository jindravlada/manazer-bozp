"""Automatické důvody aktualizace. Ostrá data ani migrace se nepoužívají."""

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

from moduly.kniha_urazu.sluzby.accident_record_auto_change import (
    DUVOD_NAVRATU,
    AutomatickaZmena,
    otisk_kanonicky,
    slozit_klic_zmeny,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    VerzeZaznamuChyba,
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
)
from moduly.kniha_urazu.sluzby.accident_service import accident_service

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_CAS = datetime(2026, 6, 2, 10, 0, 0)


class AccidentRecordAutoChangeTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-auto-change-"))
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
        self._cas = patch(
            "moduly.kniha_urazu.sluzby.accident_record_version_service.technicky_cas",
            return_value=_CAS,
        )
        self._cas.start()

    def tearDown(self) -> None:
        self._cas.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_vychozi_otisk_zustane_po_dalsi_zmene_rozpracovani(self) -> None:
        accident_id = self._accident()
        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B")
        self._zmena(accident_id, vychozi="B", hodnota="C", duvod="Hodnota C")

        kotvy = self._kotvy(accident_id)
        duvody = self._duvody_urazu(accident_id)
        self.assertEqual(len(kotvy), 1)
        self.assertEqual(len(duvody), 1)
        slot, identita, vychozi, stavajici, _klic, poradi, stav = kotvy[0]
        self.assertEqual(slot, "dpn:prvotni")
        self.assertEqual(vychozi, otisk_kanonicky("A"))
        self.assertEqual(stavajici, otisk_kanonicky("C"))
        self.assertEqual(poradi, 1)
        self.assertEqual(stav, "otevrena")
        self.assertEqual(
            duvody[0][2],
            slozit_klic_zmeny("dpn:prvotni", identita, vychozi, stavajici),
        )
        self.assertEqual(duvody[0][1], "Hodnota C")
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_navrat_posledniho_duvodu_rezervuje_cislo(self) -> None:
        accident_id = self._accident()
        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B")
        puvodni = self._duvody_urazu(accident_id)
        povinnosti = self._pocet_povinnosti(self._verze_id(accident_id, 1))

        self._zmena(accident_id, vychozi="B", hodnota="A", duvod="Hodnota A")

        verze = self._verze(accident_id)
        self.assertEqual([row[0] for row in verze], [0, 1])
        self.assertEqual(verze[1][1], "zrusena")
        self.assertEqual(verze[1][2], DUVOD_NAVRATU)
        self.assertEqual(self._duvody_urazu(accident_id), puvodni)
        self.assertEqual(self._duvody(self._verze_id(accident_id, 1))[0][3], 0)
        self.assertGreater(povinnosti, 0)
        self.assertEqual(self._pocet_povinnosti(self._verze_id(accident_id, 1)), povinnosti)
        self.assertEqual(self._aktivni_bez_duvodu(accident_id), [])
        self.assertEqual(self._kotvy(accident_id)[0][6], "stazena")

        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B znovu")
        poradi = [row[0] for row in self._verze(accident_id)]
        self.assertEqual(poradi, [0, 1, 2])
        self.assertEqual(self._verze(accident_id)[1][1], "zrusena")
        self.assertNotEqual(self._kotvy(accident_id)[0][1], self._kotvy(accident_id)[1][1])

    def test_navrat_ponecha_rucni_duvod_na_puvodni_verzi(self) -> None:
        accident_id = self._accident()
        rucni = accident_record_version_service.zaznamenat_zmenu(
            accident_id,
            puvod="rucni",
            duvod="Ruční doplnění",
            klic_zmeny="rucni:aabbccddeeff00112233445566778899",
        )
        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B")
        puvodni_id = int(rucni.verze.id)
        klic = self._klic_duvodu(puvodni_id, "dpn")
        povinnosti = self._otisk_povinnosti(puvodni_id)

        self._zmena(accident_id, vychozi="B", hodnota="A", duvod="Hodnota A")

        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._stav(puvodni_id), "neodeslana")
        self.assertEqual(self._verze(accident_id)[1][2], "")
        self.assertEqual(
            self._duvody(puvodni_id),
            [
                ("rucni", "Ruční doplnění", "rucni:aabbccddeeff00112233445566778899", 1),
                ("dpn", "Hodnota B", klic, 0),
            ],
        )
        self.assertEqual(self._otisk_povinnosti(puvodni_id), povinnosti)
        self.assertGreater(len(povinnosti), 0)
        self.assertEqual(self._kotvy(accident_id)[0][6], "stazena")
        self.assertIn(self._kotvy(accident_id)[0][1], klic)

    def test_stazeni_jednoho_automatickeho_duvodu_nespotrebuje_cislo(self) -> None:
        accident_id = self._accident()
        with self.session.transaction() as session:
            accident_record_version_service.zpracovat_automaticke_zmeny(
                session,
                accident_id,
                [
                    AutomatickaZmena("dpn:prvotni", "dpn", "A", "B", "Hodnota B"),
                    AutomatickaZmena("druh", "druh_urazu", "X", "Y", "Druh Y"),
                ],
            )
        verze_id = self._verze_id(accident_id, 1)
        klic = self._klic_duvodu(verze_id, "dpn")
        povinnosti = self._otisk_povinnosti(verze_id)

        self._zmena(accident_id, vychozi="B", hodnota="A", duvod="Hodnota A")

        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._stav(verze_id), "neodeslana")
        self.assertEqual(
            self._duvody(verze_id),
            [
                ("dpn", "Hodnota B", klic, 0),
                ("druh_urazu", "Druh Y", self._klic_duvodu(verze_id, "druh_urazu"), 1),
            ],
        )
        self.assertEqual(self._otisk_povinnosti(verze_id), povinnosti)

        self._zmena(
            accident_id,
            slot="druh",
            puvod="druh_urazu",
            vychozi="Y",
            hodnota="X",
            duvod="Druh X",
        )
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._stav(verze_id), "zrusena")
        self.assertEqual(self._verze(accident_id)[1][2], DUVOD_NAVRATU)
        self.assertEqual([row[3] for row in self._duvody(verze_id)], [0, 0])
        self.assertEqual(self._duvody(verze_id)[0][2], klic)
        self.assertEqual(self._otisk_povinnosti(verze_id), povinnosti)

    def test_odeslana_zmena_a_b_a_zalozi_novou_identitu(self) -> None:
        accident_id = self._accident()
        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B")
        prvni = self._duvody_urazu(accident_id)[0]
        self._nastav_stav(self._verze_id(accident_id, 1), "odeslana")

        self._zmena(accident_id, vychozi="B", hodnota="A", duvod="Návrat k A")
        self._nastav_stav(self._verze_id(accident_id, 2), "odeslana")
        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B")

        duvody = self._duvody_urazu(accident_id)
        self.assertEqual(duvody[0], prvni)
        self.assertEqual(len(duvody), 3)
        self.assertEqual(self._stav(self._verze_id(accident_id, 1)), "odeslana")
        identity = [row[1] for row in self._kotvy(accident_id)]
        self.assertEqual(len(identity), 3)
        self.assertEqual(len(set(identity)), 3)
        self.assertEqual(self._kotvy(accident_id)[2][6], "otevrena")
        self.assertEqual(self._kotvy(accident_id)[0][6], "drzena")
        self.assertEqual(self._kotvy(accident_id)[2][2], otisk_kanonicky("A"))
        self.assertEqual(self._kotvy(accident_id)[2][3], otisk_kanonicky("B"))

    def test_opakovane_zpracovani_stejne_zmeny_nic_nezapise(self) -> None:
        accident_id = self._accident()
        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B")
        pred = (self._duvody_urazu(accident_id), self._kotvy(accident_id), self._verze(accident_id))
        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B")
        self._zmena(accident_id, vychozi="jiná", hodnota="B", duvod="Jiné znění")
        self.assertEqual(
            (self._duvody_urazu(accident_id), self._kotvy(accident_id), self._verze(accident_id)),
            pred,
        )

    def test_presun_radku_duvodu_se_u_zdroje_nezalozi_znovu(self) -> None:
        accident_id = self._accident(number="3/2026")
        cil_id = self._accident(number="8/2026")
        self._zmena(accident_id, vychozi="A", hodnota="B", duvod="Hodnota B")
        zdroj_verze = self._verze_id(accident_id, 1)
        duvod_id, klic, zneni = self._duvod_id(zdroj_verze)
        cil_verze = self._vloz_verzi(cil_id, 1, "aktualizace", "neodeslana")
        self._presun_duvod(duvod_id, zdroj_verze, cil_verze, cil_id)

        self._zmena(accident_id, vychozi="B", hodnota="B", duvod="Hodnota B")

        self.assertEqual(self._duvod_umisteni(duvod_id), (cil_verze, zneni, klic))
        self.assertEqual(self._duvody(zdroj_verze), [])
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._stav(zdroj_verze), "presunuta")
        self.assertEqual(self._kotvy(accident_id)[0][6], "drzena")
        self.assertEqual(len(self._kotvy(cil_id)), 0)

        self._zmena(accident_id, vychozi="B", hodnota="C", duvod="Hodnota C")
        self.assertEqual(self._duvod_umisteni(duvod_id), (cil_verze, zneni, klic))
        self.assertNotEqual(self._kotvy(accident_id)[1][1], self._kotvy(accident_id)[0][1])
        self.assertEqual(len(self._duvody(zdroj_verze)), 0)

    def test_mimo_rezim_a_beze_zmeny_nic_nezalozi(self) -> None:
        stary = self._accident(accident_date=date(2025, 12, 31), number="1/2025", year=2025)
        neodeslany = self._accident(number="2/2026", send_date="")
        beze_zmeny = self._accident(number="4/2026")
        self._zmena(stary, vychozi="A", hodnota="B", duvod="Hodnota B")
        self._zmena(neodeslany, vychozi="A", hodnota="B", duvod="Hodnota B")
        self._zmena(beze_zmeny, vychozi="A", hodnota="A", duvod="Beze změny")
        for accident_id in (stary, neodeslany, beze_zmeny):
            self.assertEqual(self._verze(accident_id), [])
            self.assertEqual(self._kotvy(accident_id), [])

    def test_selhani_vrati_celou_transakci(self) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        accident_id = self._accident()
        with self.assertRaises(VerzeZaznamuChyba):
            with self.session.transaction() as session:
                accident = session.get(Accident, accident_id)
                accident.druh_urazu = "Jiný druh"
                self._zmena_v_session(session, accident_id)
                raise VerzeZaznamuChyba("Zkušební selhání zápisu")
        self.assertEqual(self._druh(accident_id), _DRUH)
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._kotvy(accident_id), [])

    def test_ulozeni_urazu_je_v_jedne_transakci_a_bez_automatiky(self) -> None:
        accident_id = self._accident()
        accident_service.update_accident(accident_id, druh_urazu="Jiný druh")
        self.assertEqual(self._druh(accident_id), "Jiný druh")
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._kotvy(accident_id), [])

        def selhani(_session, _accident_id, _zmeny):
            raise VerzeZaznamuChyba("Zkušební selhání zápisu")

        with patch.object(
            accident_record_version_service,
            "zpracovat_automaticke_zmeny",
            selhani,
        ):
            with self.assertRaises(VerzeZaznamuChyba):
                accident_service.update_accident(accident_id, druh_urazu="Znovu jiný")
            with self.assertRaises(VerzeZaznamuChyba):
                accident_service.update_accident(
                    accident_id,
                    druh_urazu="Přes období",
                    opakovane_dpn=[],
                    hospitalizace=[],
                )
        self.assertEqual(self._druh(accident_id), "Jiný druh")
        self.assertEqual(self._verze(accident_id), [])

    def _zmena(self, accident_id: int, **kwargs) -> None:
        with self.session.transaction() as session:
            self._zmena_v_session(session, accident_id, **kwargs)

    def _zmena_v_session(self, session, accident_id: int, **kwargs) -> None:
        accident_record_version_service.zpracovat_automaticke_zmeny(
            session,
            accident_id,
            [
                AutomatickaZmena(
                    slot=kwargs.get("slot", "dpn:prvotni"),
                    puvod=kwargs.get("puvod", "dpn"),
                    vychozi=kwargs.get("vychozi", "A"),
                    hodnota=kwargs.get("hodnota", "B"),
                    duvod=kwargs.get("duvod", "Hodnota B"),
                )
            ],
        )

    def _accident(
        self,
        *,
        number: str = "3/2026",
        year: int = 2026,
        accident_date: date | None = date(2026, 3, 1),
        send_date: str = "2026-03-10",
    ) -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        rows = []
        if send_date:
            rows.append(
                {
                    "key": OBLIGATION_OIP_OBU_ZASLANI,
                    "nazev": OBLIGATION_OIP_OBU_ZASLANI,
                    "section": "odeslani",
                    "predano": False,
                    "kompletni": False,
                    "lhuta": "",
                    "datum": send_date,
                    "cas": "",
                    "zpusob": "",
                    "upresneni": "",
                }
            )
        with self.session.transaction() as session:
            accident = Accident(
                number=number,
                year=year,
                jmeno_prijmeni="Jan Novák",
                accident_date=accident_date,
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
                        {"admin_ohlaseni": [], "admin_zaslani": rows},
                        ensure_ascii=False,
                    ),
                )
            )
            accident_id = int(accident.id)
        return accident_id

    def _verze(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT poradi, stav, duvod_zruseni
                FROM accident_record_versions
                WHERE accident_id = ?
                ORDER BY poradi
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _verze_id(self, accident_id: int, poradi: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    """
                    SELECT id FROM accident_record_versions
                    WHERE accident_id = ? AND poradi = ?
                    """,
                    (accident_id, poradi),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _verze_podle_id(self, version_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT poradi, stav, duvod_zruseni
                FROM accident_record_versions WHERE id = ?
                """,
                (version_id,),
            ).fetchone()
        finally:
            connection.close()

    def _duvody(self, version_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT puvod, duvod, klic_zmeny, aktivni
                FROM accident_record_version_reasons
                WHERE version_id = ?
                ORDER BY id
                """,
                (version_id,),
            ).fetchall()
        finally:
            connection.close()

    def _duvody_urazu(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT duvod.puvod, duvod.duvod, duvod.klic_zmeny, duvod.version_id
                FROM accident_record_version_reasons AS duvod
                JOIN accident_record_versions AS verze ON verze.id = duvod.version_id
                WHERE verze.accident_id = ?
                ORDER BY verze.poradi, duvod.id
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _duvod_id(self, version_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT id, klic_zmeny, duvod
                FROM accident_record_version_reasons
                WHERE version_id = ?
                """,
                (version_id,),
            ).fetchone()
        finally:
            connection.close()

    def _duvod_umisteni(self, reason_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT version_id, duvod, klic_zmeny
                FROM accident_record_version_reasons WHERE id = ?
                """,
                (reason_id,),
            ).fetchone()
        finally:
            connection.close()

    def _kotvy(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT slot, identita, otisk_vychozi, otisk_stavajici,
                       klic_zmeny, poradi, stav
                FROM accident_record_change_identities
                WHERE accident_id = ?
                ORDER BY poradi, id
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _klic_duvodu(self, version_id: int, puvod: str) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT klic_zmeny FROM accident_record_version_reasons
                WHERE version_id = ? AND puvod = ?
                """,
                (version_id, puvod),
            ).fetchone()[0]
        finally:
            connection.close()

    def _otisk_povinnosti(self, version_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT klic, ovlivnuje_splneni, predano, kompletni, lhuta, datum,
                       cas, zpusob, upresneni
                FROM accident_record_obligations
                WHERE version_id = ?
                ORDER BY klic
                """,
                (version_id,),
            ).fetchall()
        finally:
            connection.close()

    def _pocet_povinnosti(self, version_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    """
                    SELECT COUNT(*) FROM accident_record_obligations
                    WHERE version_id = ?
                    """,
                    (version_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _aktivni_bez_duvodu(self, accident_id: int) -> list[int]:
        connection = sqlite3.connect(str(self.database))
        try:
            return [
                row[0]
                for row in connection.execute(
                    """
                    SELECT verze.id
                    FROM accident_record_versions AS verze
                    WHERE verze.accident_id = ?
                      AND verze.druh = 'aktualizace'
                      AND verze.stav = 'neodeslana'
                      AND NOT EXISTS (
                          SELECT 1 FROM accident_record_version_reasons AS duvod
                          WHERE duvod.version_id = verze.id
                      )
                    """,
                    (accident_id,),
                )
            ]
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

    def _druh(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT druh_urazu FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _nastav_stav(self, version_id: int, stav: str) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accident_record_versions SET stav = ? WHERE id = ?",
                (stav, version_id),
            )
            connection.commit()
        finally:
            connection.close()

    def _vloz_verzi(self, accident_id: int, poradi: int, druh: str, stav: str) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            cursor = connection.execute(
                """
                INSERT INTO accident_record_versions (
                    accident_id, poradi, druh, stav, poznamka_zjisteni,
                    vznik_migraci, cas_zruseni, duvod_zruseni
                ) VALUES (?, ?, ?, ?, '', 0, '', '')
                """,
                (accident_id, poradi, druh, stav),
            )
            connection.commit()
            return int(cursor.lastrowid)
        finally:
            connection.close()

    def _presun_duvod(
        self,
        reason_id: int,
        zdroj_verze: int,
        cil_verze: int,
        cil_id: int,
    ) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                UPDATE accident_record_versions
                SET stav = 'presunuta', cilova_verze_id = ?, cilovy_accident_id = ?,
                    cilove_poradi = 1
                WHERE id = ?
                """,
                (cil_verze, cil_id, zdroj_verze),
            )
            connection.execute(
                """
                UPDATE accident_record_version_reasons
                SET version_id = ?
                WHERE id = ?
                """,
                (cil_verze, reason_id),
            )
            connection.commit()
        finally:
            connection.close()
