"""Automatické důvody dalších období DPN. Ostrá data ani migrace se nepoužívají."""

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
    otisk_kanonicky,
    rozlozit_klic_zmeny,
    slot_obdobi_dpn,
    zapsat_obdobi_dpn,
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
_A1 = date(2026, 4, 1)
_A2 = date(2026, 4, 10)
_B1 = date(2026, 5, 1)
_B2 = date(2026, 5, 10)


class AccidentRecordAutoFurtherDpnTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-auto-further-dpn-"))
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

    def test_vznik_ukonceni_a_zmeny_dat_jednoho_obdobi(self) -> None:
        vznik = self._accident()
        self._ulozit(vznik, nove=[(_A1, _A2)])
        cislo = self._obdobi(vznik)[0][0]
        self._over_duvod(
            vznik,
            cislo,
            "Vznikla další pracovní neschopnost od 1. 4. 2026 do 10. 4. 2026.",
            "",
        )

        otevrene = self._accident()
        cislo = self._vlozit(otevrene, _A1, None)
        self._ulozit(otevrene, upravy={cislo: (_A1, _A2)})
        self._over_duvod(
            otevrene,
            cislo,
            "Další pracovní neschopnost od 1. 4. 2026 byla ukončena 10. 4. 2026.",
            "od=2026-04-01;do=",
        )

        zahajeni = self._accident()
        cislo = self._vlozit(zahajeni, _A1, _A2)
        self._ulozit(zahajeni, upravy={cislo: (date(2026, 4, 2), _A2)})
        self._over_duvod(
            zahajeni,
            cislo,
            "Datum zahájení další pracovní neschopnosti od 1. 4. 2026 do 10. 4. 2026 "
            "se změnilo z 1. 4. 2026 na 2. 4. 2026.",
            "od=2026-04-01;do=2026-04-10",
        )

        ukonceni = self._accident()
        cislo = self._vlozit(ukonceni, _A1, _A2)
        self._ulozit(ukonceni, upravy={cislo: (_A1, date(2026, 4, 15))})
        self._over_duvod(
            ukonceni,
            cislo,
            "Datum ukončení další pracovní neschopnosti od 1. 4. 2026 "
            "se změnilo z 10. 4. 2026 na 15. 4. 2026.",
            "od=2026-04-01;do=2026-04-10",
        )

        bez_konce = self._accident()
        cislo = self._vlozit(bez_konce, _A1, _A2)
        self._ulozit(bez_konce, upravy={cislo: (_A1, None)})
        self._over_duvod(
            bez_konce,
            cislo,
            "Datum ukončení další pracovní neschopnosti od 1. 4. 2026 do 10. 4. 2026 "
            "bylo odstraněno.",
            "od=2026-04-01;do=2026-04-10",
        )

        smazane = self._accident()
        cislo = self._vlozit(smazane, _A1, _A2)
        self._ulozit(smazane, smazat=[cislo])
        self._over_duvod(
            smazane,
            cislo,
            "Další pracovní neschopnost od 1. 4. 2026 do 10. 4. 2026 byla odstraněna.",
            "od=2026-04-01;do=2026-04-10",
        )
        self.assertEqual(self._obdobi(smazane), [])

        obe = self._accident()
        cislo = self._vlozit(obe, _A1, _A2)
        self._ulozit(obe, upravy={cislo: (date(2026, 4, 2), date(2026, 4, 12))})
        self._over_duvod(
            obe,
            cislo,
            "U další pracovní neschopnosti od 1. 4. 2026 do 10. 4. 2026 se datum "
            "zahájení změnilo z 1. 4. 2026 na 2. 4. 2026 a datum ukončení se změnilo "
            "z 10. 4. 2026 na 12. 4. 2026.",
            "od=2026-04-01;do=2026-04-10",
        )
        self.assertEqual(self._druh(obe), _DRUH)

    def test_vice_obdobi_a_prvotni_dpn_jsou_jedna_aktualizace(self) -> None:
        accident_id = self._accident()
        self._ulozit(
            accident_id,
            dpn_do=date(2026, 3, 25),
            nove=[(_A1, _A2), (_B1, _B2)],
        )
        obdobi = self._obdobi(accident_id)
        self.assertEqual([row[1] for row in obdobi], ["2026-04-01", "2026-05-01"])
        duvody = self._duvody(self._verze_id(accident_id, 1))
        self.assertEqual(len(duvody), 3)
        self.assertEqual(duvody[0][0], "dpn")
        self.assertIn("20. 3. 2026", duvody[0][1])
        self.assertIn("25. 3. 2026", duvody[0][1])
        self.assertEqual(
            [rozlozit_klic_zmeny(row[2]).slot for row in duvody[1:]],
            [slot_obdobi_dpn(obdobi[0][0]), slot_obdobi_dpn(obdobi[1][0])],
        )
        self.assertIn("od 1. 4. 2026 do 10. 4. 2026", duvody[1][1])
        self.assertIn("od 1. 5. 2026 do 10. 5. 2026", duvody[2][1])
        self.assertNotIn(f"č. {obdobi[0][0]}", duvody[1][1])
        self.assertNotIn(f"č. {obdobi[1][0]}", duvody[2][1])
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._druh(accident_id), _DRUH)

    def test_poradi_samo_nezalozi_aktualizaci(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, nove=[(_A1, _A2), (_B1, _B2)])
        prvni, druhy = self._obdobi(accident_id)
        klic = [row[2] for row in self._duvody(self._verze_id(accident_id, 1))]
        self._ulozit(
            accident_id,
            upravy={
                druhy[0]: (_B1, _B2),
                prvni[0]: (_A1, _A2),
            },
        )
        self.assertEqual([row[2] for row in self._duvody(self._verze_id(accident_id, 1))], klic)
        self._prohod_poradi(prvni[0], druhy[0])
        self._ulozit(
            accident_id,
            upravy={
                prvni[0]: (_A1, _A2),
                druhy[0]: (_B1, _B2),
            },
        )
        self.assertEqual([row[2] for row in self._duvody(self._verze_id(accident_id, 1))], klic)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._poradi(accident_id), {prvni[0]: 2, druhy[0]: 1})

    def test_pridani_a_odstraneni_pred_odeslanim_stahne_duvod(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, nove=[(_A1, _A2), (_B1, _B2)])
        prvni, druhy = [row[0] for row in self._obdobi(accident_id)]
        verze_id = self._verze_id(accident_id, 1)
        povinnosti = self._otisk_povinnosti(verze_id)
        klic = self._klic_slotu(verze_id, slot_obdobi_dpn(prvni))
        self._ulozit(accident_id, smazat=[prvni])
        duvody = self._duvody(verze_id)
        self.assertEqual(self._verze(accident_id)[1][1], "neodeslana")
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        stazeny = next(row for row in duvody if slot_obdobi_dpn(prvni) in row[2])
        ponechany = next(row for row in duvody if slot_obdobi_dpn(druhy) in row[2])
        self.assertEqual(stazeny[3], 0)
        self.assertEqual(stazeny[2], klic)
        self.assertEqual(ponechany[3], 1)
        self.assertEqual(self._otisk_povinnosti(verze_id), povinnosti)
        self.assertEqual(self._obdobi(accident_id), [(druhy, "2026-05-01", "2026-05-10")])

        samo = self._accident()
        self._ulozit(samo, nove=[(_A1, _A2)])
        self._ulozit(samo, smazat=[self._obdobi(samo)[0][0]])
        self.assertEqual(self._verze(samo)[1][1], "zrusena")
        self.assertEqual(self._verze(samo)[1][2], DUVOD_NAVRATU)
        self.assertEqual(self._duvody(self._verze_id(samo, 1))[0][3], 0)
        self.assertEqual(self._obdobi(samo), [])

    def test_opakovana_oprava_drzi_vychozi_hodnotu_a_identitu(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, nove=[(_A1, _A2)])
        cislo = self._obdobi(accident_id)[0][0]
        identita = self._kotvy(accident_id)[0][1]
        self._ulozit(accident_id, upravy={cislo: (_A1, date(2026, 4, 15))})
        duvod = self._duvody(self._verze_id(accident_id, 1))[0]
        self.assertEqual(
            duvod[1],
            "Vznikla další pracovní neschopnost od 1. 4. 2026 do 15. 4. 2026.",
        )
        self.assertNotIn("z 10. 4. 2026", duvod[1])
        self.assertEqual(self._kotvy(accident_id)[0][1], identita)
        self.assertEqual(self._kanon(accident_id), "")
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_po_odeslani_vznikne_nova_identita(self) -> None:
        accident_id = self._accident()
        cislo = self._vlozit(accident_id, _A1, _A2)
        self._ulozit(accident_id, upravy={cislo: (_A1, date(2026, 4, 15))})
        verze_id = self._verze_id(accident_id, 1)
        puvodni = self._duvody(verze_id)[0]
        self._nastav_stav(verze_id, "odeslana")
        self._ulozit(accident_id, upravy={cislo: (_A1, date(2026, 4, 20))})
        self.assertEqual(self._duvody(verze_id)[0], puvodni)
        nova = self._duvody(self._verze_id(accident_id, 2))[0]
        self.assertNotEqual(
            rozlozit_klic_zmeny(puvodni[2]).identita,
            rozlozit_klic_zmeny(nova[2]).identita,
        )
        self.assertEqual(
            rozlozit_klic_zmeny(nova[2]).otisk_vychozi,
            otisk_kanonicky("od=2026-04-01;do=2026-04-15"),
        )
        self.assertIn("z 15. 4. 2026 na 20. 4. 2026", nova[1])
        self._ulozit(accident_id, upravy={cislo: (_A1, date(2026, 4, 20))})
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1, 2])

    def test_pred_odeslanim_prvotniho_zaznamu_aktualizace_nevznikne(self) -> None:
        accident_id = self._accident(send_date="")
        self._ulozit(accident_id, nove=[(_A1, _A2)])
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._obdobi(accident_id)[0][1:], ("2026-04-01", "2026-04-10"))
        self.assertEqual(self._druh(accident_id), _DRUH)

    def test_rucni_duvod_zustane_po_stazeni_obdobi(self) -> None:
        accident_id = self._accident()
        accident_record_version_service.zaznamenat_zmenu(
            accident_id,
            puvod="rucni",
            duvod="Ruční doplnění",
            klic_zmeny="rucni:aabbccddeeff00112233445566778899",
        )
        self._ulozit(accident_id, nove=[(_A1, _A2)])
        verze_id = self._verze_id(accident_id, 1)
        povinnosti = self._otisk_povinnosti(verze_id)
        self._ulozit(accident_id, smazat=[self._obdobi(accident_id)[0][0]])
        duvody = self._duvody(verze_id)
        self.assertEqual(self._verze(accident_id)[1][1], "neodeslana")
        self.assertEqual(duvody[0][0], "rucni")
        self.assertEqual(duvody[0][3], 1)
        self.assertEqual(duvody[1][3], 0)
        self.assertEqual(self._otisk_povinnosti(verze_id), povinnosti)

    def test_selhani_vrati_prvotni_dpn_i_obdobi(self) -> None:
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
                )
                raise Selhani("selhani")
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-20"))
        self.assertEqual(self._obdobi(accident_id), [])
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._druh(accident_id), _DRUH)

    def test_opakovane_ulozeni_a_produkcni_vetev_nic_nezalozi(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, nove=[(_A1, _A2)])
        cislo = self._obdobi(accident_id)[0][0]
        klic = self._duvody(self._verze_id(accident_id, 1))[0][2]
        self._ulozit(accident_id, upravy={cislo: (_A1, _A2)})
        self.assertEqual(self._duvody(self._verze_id(accident_id, 1))[0][2], klic)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

        dalsi = self._accident()
        saved = accident_service.update_accident(
            dalsi,
            opakovane_dpn=[
                {
                    "period_id": None,
                    "zahajeni": _A1,
                    "ukonceni": _A2,
                }
            ],
        )
        self.assertEqual(saved.druh_urazu, _DRUH)
        self.assertEqual(saved.dpn_do, _DO)
        self.assertEqual(self._obdobi(dalsi)[0][1:], ("2026-04-01", "2026-04-10"))
        self.assertEqual(self._verze(dalsi), [])

    def _over_duvod(self, accident_id: int, cislo: int, text: str, kanon: str) -> None:
        duvody = self._duvody(self._verze_id(accident_id, 1))
        self.assertEqual(len(duvody), 1)
        self.assertEqual(duvody[0][1], text)
        self.assertNotIn(f"č. {cislo}", duvody[0][1])
        self.assertEqual(duvody[0][3], 1)
        klic = rozlozit_klic_zmeny(duvody[0][2])
        self.assertEqual(klic.slot, slot_obdobi_dpn(cislo))
        self.assertEqual(klic.otisk_vychozi, otisk_kanonicky(kanon))
        self.assertEqual(self._druh(accident_id), _DRUH)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def _ulozit(
        self,
        accident_id: int,
        *,
        dpn_od=_OD,
        dpn_do=_DO,
        nove=(),
        upravy=None,
        smazat=(),
    ) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        navrh = self._navrh(accident_id, nove=nove, upravy=upravy, smazat=smazat)
        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            zapsat_obdobi_dpn(session, accident, dpn_od, dpn_do, navrh)

    def _navrh(self, accident_id: int, *, nove=(), upravy=None, smazat=()):
        upravy = upravy or {}
        vynechat = set(smazat)
        navrh = []
        for period_id, zahajeni, ukonceni in self._obdobi(accident_id):
            if period_id in vynechat:
                continue
            if period_id in upravy:
                zahajeni, ukonceni = upravy[period_id]
            navrh.append(
                NavrhOpakovaneDpn(
                    period_id=period_id,
                    zahajeni=self._datum(zahajeni),
                    ukonceni=self._datum(ukonceni),
                )
            )
        for zahajeni, ukonceni in nove:
            navrh.append(NavrhOpakovaneDpn(None, zahajeni, ukonceni))
        return navrh

    def _vlozit(self, accident_id: int, zahajeni, ukonceni) -> int:
        from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod

        with self.session.transaction() as session:
            poradi = len(self._obdobi(accident_id)) + 1
            radek = AccidentDpnPeriod(
                accident_id=accident_id,
                poradi=poradi,
                zahajeni=zahajeni,
                ukonceni=ukonceni,
            )
            session.add(radek)
            session.flush()
            return int(radek.id)

    @staticmethod
    def _datum(value):
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return date.fromisoformat(value)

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

    def _obdobi(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT id, zahajeni, ukonceni
                FROM accident_dpn_periods
                WHERE accident_id = ?
                ORDER BY poradi, id
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _poradi(self, accident_id: int) -> dict[int, int]:
        connection = sqlite3.connect(str(self.database))
        try:
            return dict(
                connection.execute(
                    """
                    SELECT id, poradi FROM accident_dpn_periods
                    WHERE accident_id = ?
                    """,
                    (accident_id,),
                ).fetchall()
            )
        finally:
            connection.close()

    def _prohod_poradi(self, prvni: int, druhy: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accident_dpn_periods SET poradi = poradi + 100 WHERE id IN (?, ?)",
                (prvni, druhy),
            )
            connection.execute(
                "UPDATE accident_dpn_periods SET poradi = 2 WHERE id = ?",
                (prvni,),
            )
            connection.execute(
                "UPDATE accident_dpn_periods SET poradi = 1 WHERE id = ?",
                (druhy,),
            )
            connection.commit()
        finally:
            connection.close()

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

    def _klic_slotu(self, version_id: int, slot: str) -> str:
        for _puvod, _text, klic, _aktivni in self._duvody(version_id):
            if rozlozit_klic_zmeny(klic).slot == slot:
                return klic
        self.fail(slot)

    def _kotvy(self, accident_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT slot, identita, otisk_vychozi, otisk_stavajici, klic_zmeny, poradi, stav
                FROM accident_record_change_identities
                WHERE accident_id = ?
                ORDER BY poradi, id
                """,
                (accident_id,),
            ).fetchall()
        finally:
            connection.close()

    def _kanon(self, accident_id: int) -> str:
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

    def _dpn(self, accident_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT dpn_od, dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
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
