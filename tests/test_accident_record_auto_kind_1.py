"""Automatické důvody změny druhu úrazu. Ostrá data ani migrace se nepoužívají."""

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

from moduly.kniha_urazu.sluzby.accident_episode_service import NavrhOpakovaneDpn
from moduly.kniha_urazu.sluzby.accident_record_auto_change import (
    DUVOD_NAVRATU,
    SLOT_DRUH,
    duvod_zmeny_druhu,
    kanon_druhu,
    otisk_kanonicky,
    rozlozit_klic_zmeny,
    zapsat_druh_urazu,
    zapsat_obdobi_dpn,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
    is_dpn_kind_mismatch,
    text_nesouladu_dpn,
)
from moduly.kniha_urazu.sluzby.accident_service import accident_service

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_ZAVAZNY = "závažný pracovní úraz"
_SMRTELNY = "smrtelný pracovní úraz"
_KRATKY = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
_CAS = datetime(2026, 6, 2, 10, 0, 0)
_OD = date(2026, 3, 2)
_DO = date(2026, 3, 20)
_A1 = date(2026, 4, 1)
_A2 = date(2026, 4, 10)
_BEZ = object()


class AccidentRecordAutoKindTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-auto-kind-"))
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

    def test_zmena_uvadi_puvodni_a_novy_druh(self) -> None:
        accident_id = self._accident()
        self._ulozit_druh(accident_id, _ZAVAZNY)
        text = duvod_zmeny_druhu(_DRUH, _ZAVAZNY)
        duvod = self._duvody(self._verze_id(accident_id, 1))[0]
        klic = rozlozit_klic_zmeny(duvod[2])
        self.assertEqual(duvod[0], "druh_urazu")
        self.assertEqual(duvod[1], text)
        self.assertIn(_DRUH, text)
        self.assertIn(_ZAVAZNY, text)
        self.assertEqual(duvod[3], 1)
        self.assertEqual(klic.slot, SLOT_DRUH)
        self.assertEqual(klic.otisk_vychozi, otisk_kanonicky(kanon_druhu(_DRUH)))
        self.assertEqual(klic.otisk_stavajici, otisk_kanonicky(kanon_druhu(_ZAVAZNY)))
        self.assertEqual(self._kanon(accident_id), _DRUH)
        self.assertEqual(self._druh(accident_id), _ZAVAZNY)
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-20"))
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_opakovana_oprava_drzi_vychozi_druh_a_identitu(self) -> None:
        accident_id = self._accident()
        self._ulozit_druh(accident_id, _ZAVAZNY)
        identita = rozlozit_klic_zmeny(self._duvody(self._verze_id(accident_id, 1))[0][2]).identita
        self._ulozit_druh(accident_id, _SMRTELNY)
        duvod = self._duvody(self._verze_id(accident_id, 1))[0]
        self.assertEqual(duvod[1], duvod_zmeny_druhu(_DRUH, _SMRTELNY))
        self.assertNotIn(_ZAVAZNY, duvod[1])
        self.assertEqual(rozlozit_klic_zmeny(duvod[2]).identita, identita)
        self.assertEqual(self._kanon(accident_id), _DRUH)
        self.assertEqual(self._druh(accident_id), _SMRTELNY)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_navrat_k_vychozimu_druhu_zrusi_aktualizaci(self) -> None:
        accident_id = self._accident()
        self._ulozit_druh(accident_id, _ZAVAZNY)
        verze_id = self._verze_id(accident_id, 1)
        klic = self._duvody(verze_id)[0][2]
        text = self._duvody(verze_id)[0][1]
        self._ulozit_druh(accident_id, _DRUH)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._verze(accident_id)[1][1], "zrusena")
        self.assertEqual(self._verze(accident_id)[1][2], DUVOD_NAVRATU)
        duvod = self._duvody(verze_id)[0]
        self.assertEqual(duvod[1], text)
        self.assertEqual(duvod[2], klic)
        self.assertEqual(duvod[3], 0)
        self.assertEqual(self._druh(accident_id), _DRUH)

    def test_dpn_a_druh_jsou_jedna_aktualizace(self) -> None:
        accident_id = self._accident()
        self._ulozit(
            accident_id,
            dpn_do=date(2026, 3, 25),
            nove=[(_A1, _A2)],
            druh=_ZAVAZNY,
        )
        verze_id = self._verze_id(accident_id, 1)
        duvody = self._duvody(verze_id)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual([row[0] for row in duvody], ["dpn", "dpn", "druh_urazu"])
        self.assertIn("20. 3. 2026", duvody[0][1])
        self.assertIn("25. 3. 2026", duvody[0][1])
        self.assertIn("od 1. 4. 2026 do 10. 4. 2026", duvody[1][1])
        self.assertEqual(duvody[2][1], duvod_zmeny_druhu(_DRUH, _ZAVAZNY))
        self.assertEqual(rozlozit_klic_zmeny(duvody[2][2]).slot, SLOT_DRUH)
        self.assertEqual(self._druh(accident_id), _ZAVAZNY)
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-25"))
        self.assertEqual(self._obdobi(accident_id)[0][1:], ("2026-04-01", "2026-04-10"))

    def test_selhani_vrati_dpn_i_druh(self) -> None:
        accident_id = self._accident()

        class Selhani(Exception):
            pass

        with self.assertRaises(Selhani):
            with self.session.transaction() as session:
                from moduly.kniha_urazu.modely.accident import Accident

                accident = session.get(Accident, accident_id)
                zapsat_obdobi_dpn(
                    session,
                    accident,
                    _OD,
                    date(2026, 3, 25),
                    [NavrhOpakovaneDpn(None, _A1, _A2)],
                    druh_urazu=_ZAVAZNY,
                )
                raise Selhani("selhani")
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-20"))
        self.assertEqual(self._obdobi(accident_id), [])
        self.assertEqual(self._druh(accident_id), _DRUH)
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._kotvy(accident_id), [])

    def test_po_odeslani_vznikne_nova_identita(self) -> None:
        accident_id = self._accident()
        self._ulozit_druh(accident_id, _ZAVAZNY)
        verze_id = self._verze_id(accident_id, 1)
        puvodni = self._duvody(verze_id)[0]
        self._nastav_stav(verze_id, "odeslana")
        self._ulozit_druh(accident_id, _SMRTELNY)
        self.assertEqual(self._duvody(verze_id)[0], puvodni)
        nova = self._duvody(self._verze_id(accident_id, 2))[0]
        self.assertNotEqual(
            rozlozit_klic_zmeny(puvodni[2]).identita,
            rozlozit_klic_zmeny(nova[2]).identita,
        )
        self.assertEqual(
            rozlozit_klic_zmeny(nova[2]).otisk_vychozi,
            otisk_kanonicky(_ZAVAZNY),
        )
        self.assertEqual(nova[1], duvod_zmeny_druhu(_ZAVAZNY, _SMRTELNY))
        self._ulozit_druh(accident_id, _SMRTELNY)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1, 2])

    def test_pred_odeslanim_prvotniho_zaznamu_aktualizace_nevznikne(self) -> None:
        accident_id = self._accident(send_date="")
        self._ulozit_druh(accident_id, _ZAVAZNY)
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._druh(accident_id), _ZAVAZNY)
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-20"))

    def test_rucni_duvod_zustane_po_navratu_druhu(self) -> None:
        accident_id = self._accident()
        accident_record_version_service.zaznamenat_zmenu(
            accident_id,
            puvod="rucni",
            duvod="Ruční doplnění",
            klic_zmeny="rucni:aabbccddeeff00112233445566778899",
        )
        self._ulozit_druh(accident_id, _ZAVAZNY)
        verze_id = self._verze_id(accident_id, 1)
        povinnosti = self._otisk_povinnosti(verze_id)
        self._ulozit_druh(accident_id, _DRUH)
        duvody = self._duvody(verze_id)
        self.assertEqual(self._verze(accident_id)[1][1], "neodeslana")
        self.assertEqual(duvody[0][0], "rucni")
        self.assertEqual(duvody[0][3], 1)
        self.assertEqual(duvody[1][0], "druh_urazu")
        self.assertEqual(duvody[1][3], 0)
        self.assertEqual(self._otisk_povinnosti(verze_id), povinnosti)
        self.assertEqual(self._druh(accident_id), _DRUH)

    def test_nesoulad_druhu_se_neprepise(self) -> None:
        accident_id = self._accident()
        self._ulozit_druh(accident_id, _KRATKY)
        self.assertEqual(self._druh(accident_id), _KRATKY)
        self.assertTrue(is_dpn_kind_mismatch(_KRATKY, 19))
        self.assertIn("přesahuje hranici 3", text_nesouladu_dpn(_KRATKY, 19))
        self._ulozit(accident_id, dpn_do=date(2026, 3, 25))
        self.assertEqual(self._druh(accident_id), _KRATKY)
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-25"))

    def test_opakovane_ulozeni_a_produkcni_vetev_nic_nezalozi(self) -> None:
        accident_id = self._accident()
        self._ulozit_druh(accident_id, _ZAVAZNY)
        klic = self._duvody(self._verze_id(accident_id, 1))[0][2]
        self._ulozit_druh(accident_id, _ZAVAZNY)
        self.assertEqual(self._duvody(self._verze_id(accident_id, 1))[0][2], klic)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

        dalsi = self._accident()
        saved = accident_service.update_accident(dalsi, druh_urazu=_ZAVAZNY)
        self.assertEqual(saved.druh_urazu, _ZAVAZNY)
        self.assertEqual(saved.dpn_do, _DO)
        self.assertTrue(accident_service.should_resolve_verify_kind_task(saved))
        self.assertFalse(accident_service.should_create_verify_kind_task(saved))
        self.assertEqual(self._verze(dalsi), [])

    def _ulozit_druh(self, accident_id: int, druh: str) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            zapsat_druh_urazu(session, accident, druh)

    def _ulozit(self, accident_id: int, *, dpn_do=_DO, nove=(), druh=_BEZ) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        navrh = [NavrhOpakovaneDpn(None, zahajeni, ukonceni) for zahajeni, ukonceni in nove]
        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            kwargs = {}
            if druh is not _BEZ:
                kwargs["druh_urazu"] = druh
            zapsat_obdobi_dpn(
                session,
                accident,
                _OD,
                dpn_do,
                navrh or None,
                **kwargs,
            )

    def _accident(self, *, send_date: str = "2026-03-10") -> int:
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
                dpn_od=_OD,
                dpn_do=_DO,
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
            return int(accident.id)

    def _verze(self, accident_id: int) -> list[tuple]:
        return self._radky(
            """
            SELECT poradi, stav, duvod_zruseni
            FROM accident_record_versions
            WHERE accident_id = ?
            ORDER BY poradi
            """,
            (accident_id,),
        )

    def _verze_id(self, accident_id: int, poradi: int) -> int:
        return int(
            self._radky(
                """
                SELECT id FROM accident_record_versions
                WHERE accident_id = ? AND poradi = ?
                """,
                (accident_id, poradi),
            )[0][0]
        )

    def _duvody(self, version_id: int) -> list[tuple]:
        return self._radky(
            """
            SELECT puvod, duvod, klic_zmeny, aktivni
            FROM accident_record_version_reasons
            WHERE version_id = ?
            ORDER BY id
            """,
            (version_id,),
        )

    def _kanon(self, accident_id: int) -> str:
        return self._radky(
            """
            SELECT kanon_vychozi FROM accident_record_change_identities
            WHERE accident_id = ? AND slot = ?
            """,
            (accident_id, SLOT_DRUH),
        )[0][0]

    def _kotvy(self, accident_id: int) -> list[tuple]:
        return self._radky(
            """
            SELECT slot, stav FROM accident_record_change_identities
            WHERE accident_id = ?
            """,
            (accident_id,),
        )

    def _dpn(self, accident_id: int) -> tuple:
        return self._radky(
            "SELECT dpn_od, dpn_do FROM accidents WHERE id = ?",
            (accident_id,),
        )[0]

    def _druh(self, accident_id: int) -> str:
        return self._radky(
            "SELECT druh_urazu FROM accidents WHERE id = ?",
            (accident_id,),
        )[0][0]

    def _obdobi(self, accident_id: int) -> list[tuple]:
        return self._radky(
            """
            SELECT id, zahajeni, ukonceni
            FROM accident_dpn_periods
            WHERE accident_id = ?
            ORDER BY poradi, id
            """,
            (accident_id,),
        )

    def _otisk_povinnosti(self, version_id: int) -> list[tuple]:
        return self._radky(
            """
            SELECT klic, ovlivnuje_splneni, predano, kompletni, lhuta, datum,
                   cas, zpusob, upresneni
            FROM accident_record_obligations
            WHERE version_id = ?
            ORDER BY klic
            """,
            (version_id,),
        )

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

    def _radky(self, sql: str, params: tuple) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()
