"""Automatické důvody prvotní DPN. Ostrá data ani migrace se nepoužívají."""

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
    kanon_prvotni_dpn,
    otisk_kanonicky,
    rozlozit_klic_zmeny,
    zapsat_prvotni_dpn,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
)
from moduly.kniha_urazu.sluzby.accident_service import accident_service

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_CAS = datetime(2026, 6, 2, 10, 0, 0)
_OD = date(2026, 3, 2)
_DO = date(2026, 3, 20)


class AccidentRecordAutoDpnTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-auto-dpn-"))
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

    def test_samostatne_i_soucasne_zmeny_maji_jeden_duvod(self) -> None:
        pripady = (
            (
                "vznik",
                None,
                None,
                _OD,
                None,
                "Dodatečně vznikla pracovní neschopnost od 2. 3. 2026.",
            ),
            (
                "vznik_s_ukoncenim",
                None,
                None,
                _OD,
                _DO,
                "Dodatečně vznikla pracovní neschopnost od 2. 3. 2026 do 20. 3. 2026.",
            ),
            (
                "ukonceni",
                _OD,
                None,
                _OD,
                _DO,
                "Pracovní neschopnost byla ukončena 20. 3. 2026.",
            ),
            (
                "zmena_zahajeni",
                _OD,
                _DO,
                date(2026, 3, 4),
                _DO,
                "Datum zahájení pracovní neschopnosti se změnilo z 2. 3. 2026 na 4. 3. 2026.",
            ),
            (
                "zmena_ukonceni",
                _OD,
                _DO,
                _OD,
                date(2026, 3, 25),
                "Datum ukončení pracovní neschopnosti se změnilo z 20. 3. 2026 na 25. 3. 2026.",
            ),
            (
                "odstraneni_ukonceni",
                _OD,
                _DO,
                _OD,
                None,
                "Datum ukončení pracovní neschopnosti 20. 3. 2026 bylo odstraněno.",
            ),
            (
                "odstraneni_cele",
                _OD,
                _DO,
                None,
                None,
                "Údaje o pracovní neschopnosti od 2. 3. 2026 do 20. 3. 2026 byly odstraněny.",
            ),
            (
                "obe_soucasne",
                _OD,
                _DO,
                date(2026, 3, 4),
                date(2026, 3, 25),
                "Datum zahájení pracovní neschopnosti se změnilo z 2. 3. 2026 na 4. 3. 2026 "
                "a datum ukončení pracovní neschopnosti se změnilo z 20. 3. 2026 na 25. 3. 2026.",
            ),
        )
        for nazev, pred_od, pred_do, po_od, po_do, text in pripady:
            with self.subTest(nazev):
                accident_id = self._accident(dpn_od=pred_od, dpn_do=pred_do)
                self._zapsat(accident_id, po_od, po_do)
                duvody = self._duvody(self._verze_id(accident_id, 1))
                self.assertEqual(len(duvody), 1)
                self.assertEqual(duvody[0][0], "dpn")
                self.assertEqual(duvody[0][1], text)
                self.assertEqual(duvody[0][3], 1)
                klic = rozlozit_klic_zmeny(duvody[0][2])
                self.assertIsNotNone(klic)
                self.assertEqual(klic.slot, "dpn:prvotni")
                self.assertEqual(
                    klic.otisk_vychozi,
                    otisk_kanonicky(kanon_prvotni_dpn(pred_od, pred_do)),
                )
                self.assertEqual(
                    klic.otisk_stavajici,
                    otisk_kanonicky(kanon_prvotni_dpn(po_od, po_do)),
                )
                self.assertEqual(self._dpn(accident_id), (self._iso(po_od), self._iso(po_do)))
                self.assertEqual(self._druh(accident_id), _DRUH)
                self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_opakovane_ulozeni_beze_zmeny_nic_nezapise(self) -> None:
        accident_id = self._accident()
        self._zapsat(accident_id, _OD, date(2026, 3, 25))
        klic = self._duvody(self._verze_id(accident_id, 1))[0][2]
        self._zapsat(accident_id, _OD, date(2026, 3, 25))
        self.assertEqual(self._duvody(self._verze_id(accident_id, 1))[0][2], klic)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(len(self._kotvy(accident_id)), 1)

    def test_pred_odeslanim_prvotniho_zaznamu_aktualizace_nevznikne(self) -> None:
        accident_id = self._accident(send_date="")
        self._zapsat(accident_id, _OD, date(2026, 4, 1))
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._kotvy(accident_id), [])
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-04-01"))
        self.assertEqual(self._druh(accident_id), _DRUH)

    def test_opravene_rozpracovani_drzi_vychozi_otisk(self) -> None:
        accident_id = self._accident()
        self._zapsat(accident_id, _OD, date(2026, 3, 25))
        prvni = self._kotvy(accident_id)[0]
        self._zapsat(accident_id, date(2026, 3, 4), date(2026, 3, 28))
        kotvy = self._kotvy(accident_id)
        duvod = self._duvody(self._verze_id(accident_id, 1))[0]
        self.assertEqual(len(kotvy), 1)
        self.assertEqual(kotvy[0][1], prvni[1])
        self.assertEqual(kotvy[0][2], otisk_kanonicky(kanon_prvotni_dpn(_OD, _DO)))
        self.assertEqual(
            kotvy[0][3],
            otisk_kanonicky(kanon_prvotni_dpn(date(2026, 3, 4), date(2026, 3, 28))),
        )
        self.assertEqual(kotvy[0][6], "otevrena")
        self.assertEqual(
            duvod[1],
            "Datum zahájení pracovní neschopnosti se změnilo z 2. 3. 2026 na 4. 3. 2026 "
            "a datum ukončení pracovní neschopnosti se změnilo z 20. 3. 2026 na 28. 3. 2026.",
        )
        self.assertNotIn("25. 3. 2026", duvod[1])
        self.assertEqual(self._kanon_vychozi(accident_id), kanon_prvotni_dpn(_OD, _DO))
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_opakovana_oprava_popisuje_rozdil_vuci_vychozi_hodnote(self) -> None:
        accident_id = self._accident()
        self._zapsat(accident_id, _OD, date(2026, 3, 25))
        identita = self._kotvy(accident_id)[0][1]
        klic_vychozi = self._kotvy(accident_id)[0][2]

        self._zapsat(accident_id, date(2026, 3, 4), date(2026, 3, 25))
        po_zahajeni = self._duvody(self._verze_id(accident_id, 1))[0][1]
        self.assertEqual(
            po_zahajeni,
            "Datum zahájení pracovní neschopnosti se změnilo z 2. 3. 2026 na 4. 3. 2026 "
            "a datum ukončení pracovní neschopnosti se změnilo z 20. 3. 2026 na 25. 3. 2026.",
        )

        self._zapsat(accident_id, date(2026, 3, 4), date(2026, 3, 28))
        duvod = self._duvody(self._verze_id(accident_id, 1))[0]
        self.assertEqual(
            duvod[1],
            "Datum zahájení pracovní neschopnosti se změnilo z 2. 3. 2026 na 4. 3. 2026 "
            "a datum ukončení pracovní neschopnosti se změnilo z 20. 3. 2026 na 28. 3. 2026.",
        )
        self.assertNotIn("25. 3. 2026", duvod[1])
        kotva = self._kotvy(accident_id)[0]
        self.assertEqual(kotva[1], identita)
        self.assertEqual(kotva[2], klic_vychozi)
        self.assertEqual(self._kanon_vychozi(accident_id), kanon_prvotni_dpn(_OD, _DO))
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_po_odeslani_aktualizace_vznikne_nova_identita(self) -> None:
        accident_id = self._accident()
        self._zapsat(accident_id, _OD, date(2026, 3, 25))
        verze_id = self._verze_id(accident_id, 1)
        puvodni = self._duvody(verze_id)[0]
        self._nastav_stav(verze_id, "odeslana")
        self._zapsat(accident_id, _OD, date(2026, 4, 2))
        self.assertEqual(self._duvody(verze_id)[0], puvodni)
        nova = self._duvody(self._verze_id(accident_id, 2))[0]
        self.assertNotEqual(rozlozit_klic_zmeny(puvodni[2]).identita, rozlozit_klic_zmeny(nova[2]).identita)
        self.assertEqual(
            rozlozit_klic_zmeny(nova[2]).otisk_vychozi,
            otisk_kanonicky(kanon_prvotni_dpn(_OD, date(2026, 3, 25))),
        )
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1, 2])
        self.assertEqual(self._verze(accident_id)[1][1], "odeslana")
        self._zapsat(accident_id, _OD, date(2026, 4, 2))
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1, 2])

    def test_navrat_k_vychozim_udajum_zrusi_aktualizaci(self) -> None:
        accident_id = self._accident()
        self._zapsat(accident_id, _OD, date(2026, 3, 25))
        text = self._duvody(self._verze_id(accident_id, 1))[0][1]
        klic = self._duvody(self._verze_id(accident_id, 1))[0][2]
        self._zapsat(accident_id, _OD, _DO)
        verze = self._verze(accident_id)
        duvod = self._duvody(self._verze_id(accident_id, 1))[0]
        self.assertEqual([row[0] for row in verze], [0, 1])
        self.assertEqual(verze[1][1], "zrusena")
        self.assertEqual(verze[1][2], DUVOD_NAVRATU)
        self.assertEqual(duvod[1], text)
        self.assertEqual(duvod[2], klic)
        self.assertEqual(duvod[3], 0)
        self.assertEqual(self._kotvy(accident_id)[0][6], "stazena")
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-20"))
        self.assertGreater(self._pocet_povinnosti(self._verze_id(accident_id, 1)), 0)

    def test_navrat_ponecha_rucni_duvod_a_povinnosti(self) -> None:
        accident_id = self._accident()
        accident_record_version_service.zaznamenat_zmenu(
            accident_id,
            puvod="rucni",
            duvod="Ruční doplnění",
            klic_zmeny="rucni:aabbccddeeff00112233445566778899",
        )
        verze_id = self._verze_id(accident_id, 1)
        self._zapsat(accident_id, _OD, date(2026, 3, 25))
        povinnosti = self._otisk_povinnosti(verze_id)
        klic = self._duvody(verze_id)[1][2]
        self._zapsat(accident_id, _OD, _DO)
        duvody = self._duvody(verze_id)
        self.assertEqual(self._verze(accident_id)[1][1], "neodeslana")
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(duvody[0][0], "rucni")
        self.assertEqual(duvody[0][3], 1)
        self.assertEqual(duvody[1][0], "dpn")
        self.assertEqual(duvody[1][3], 0)
        self.assertEqual(duvody[1][2], klic)
        self.assertEqual(rozlozit_klic_zmeny(klic).slot, "dpn:prvotni")
        self.assertEqual(self._otisk_povinnosti(verze_id), povinnosti)
        self.assertEqual(self._druh(accident_id), _DRUH)

    def test_selhani_vrati_data_dpn_i_verze(self) -> None:
        accident_id = self._accident()

        class Selhani(Exception):
            pass

        with self.assertRaises(Selhani):
            with self.session.transaction() as session:
                from moduly.kniha_urazu.modely.accident import Accident

                accident = session.get(Accident, accident_id)
                zapsat_prvotni_dpn(session, accident, _OD, date(2026, 4, 1))
                raise Selhani("selhani")
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-20"))
        self.assertEqual(self._druh(accident_id), _DRUH)
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._kotvy(accident_id), [])

    def test_produkcni_ulozeni_automatiku_nezapne(self) -> None:
        accident_id = self._accident()
        saved = accident_service.update_accident(accident_id, dpn_do=date(2026, 4, 1))
        self.assertEqual(saved.dpn_do, date(2026, 4, 1))
        self.assertEqual(saved.dpn_od, _OD)
        self.assertEqual(saved.druh_urazu, _DRUH)
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._kotvy(accident_id), [])

    def _zapsat(self, accident_id: int, dpn_od, dpn_do) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            zapsat_prvotni_dpn(session, accident, dpn_od, dpn_do)

    def _accident(
        self,
        *,
        dpn_od=_OD,
        dpn_do=_DO,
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
                number="3/2026",
                year=2026,
                jmeno_prijmeni="Jan Novák",
                accident_date=date(2026, 3, 1),
                dpn_od=dpn_od,
                dpn_do=dpn_do,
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

    def _dpn(self, accident_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT dpn_od, dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()

    def _kanon_vychozi(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT kanon_vychozi FROM accident_record_change_identities
                WHERE accident_id = ?
                """,
                (accident_id,),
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

    @staticmethod
    def _iso(value):
        if value is None:
            return None
        return value.isoformat()
