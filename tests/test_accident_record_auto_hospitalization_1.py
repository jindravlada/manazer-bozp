"""Automatické důvody hospitalizace. Ostrá data ani migrace se nepoužívají."""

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

from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    STAV_HOSPITALIZACE_NEZJISTENO,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import NavrhHospitalizace
from moduly.kniha_urazu.sluzby.accident_record_auto_change import (
    DUVOD_NAVRATU,
    SLOT_HOSPITALIZACE,
    duvod_zmeny_hospitalizace,
    kanon_hospitalizace,
    otisk_kanonicky,
    rozlozit_klic_zmeny,
    zapsat_hospitalizaci,
    zapsat_obdobi_dpn,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
    is_dpn_kind_mismatch,
)
from moduly.kniha_urazu.sluzby.accident_service import accident_service

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_ZAVAZNY = "závažný pracovní úraz"
_KRATKY = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
_CAS = datetime(2026, 6, 2, 10, 0, 0)
_OD = date(2026, 3, 2)
_DO = date(2026, 3, 20)
_H1 = date(2026, 3, 5)
_H2 = date(2026, 3, 10)
_H3 = date(2026, 3, 12)
_H4 = date(2026, 3, 15)


class AccidentRecordAutoHospitalizationTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-auto-hospitalization-"))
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

    def test_stav_zahajeni_ukonceni_pridani_oprava_a_odstraneni(self) -> None:
        stav = self._accident()
        self._ulozit(stav, STAV_HOSPITALIZACE_NE, ())
        self._over_duvod(
            stav,
            "Stav hospitalizace se změnil z Nezjištěno na Ne.",
            kanon_hospitalizace(STAV_HOSPITALIZACE_NEZJISTENO, ()),
        )

        vznik = self._accident()
        self._ulozit(vznik, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2)])
        self._over_duvod(
            vznik,
            duvod_zmeny_hospitalizace(
                STAV_HOSPITALIZACE_NEZJISTENO,
                (),
                STAV_HOSPITALIZACE_ANO,
                [(_H1, _H2)],
            ),
            kanon_hospitalizace(STAV_HOSPITALIZACE_NEZJISTENO, ()),
        )
        self.assertIn("byla zahájena 5. 3. 2026 a ukončena 10. 3. 2026", self._text(vznik))

        otevrene = self._accident(dpn_do=None)
        self._vlozit(otevrene, _H1, None)
        self._ulozit(otevrene, STAV_HOSPITALIZACE_ANO, upravy={self._obdobi(otevrene)[0][0]: (_H1, _H2)})
        self._over_duvod(
            otevrene,
            "Hospitalizace od 5. 3. 2026 byla ukončena 10. 3. 2026.",
            kanon_hospitalizace(STAV_HOSPITALIZACE_ANO, [(_H1, None)]),
        )

        dalsi = self._accident()
        self._vlozit(dalsi, _H1, _H2)
        self._ulozit(dalsi, STAV_HOSPITALIZACE_ANO, navic=[(_H3, _H4)])
        self._over_duvod(
            dalsi,
            "Byla přidána další hospitalizace od 12. 3. 2026 do 15. 3. 2026.",
            kanon_hospitalizace(STAV_HOSPITALIZACE_ANO, [(_H1, _H2)]),
        )

        oprava = self._accident()
        self._vlozit(oprava, _H1, _H2)
        self._ulozit(
            oprava,
            STAV_HOSPITALIZACE_ANO,
            upravy={self._obdobi(oprava)[0][0]: (date(2026, 3, 6), _H3)},
        )
        self._over_duvod(
            oprava,
            "U hospitalizace od 5. 3. 2026 do 10. 3. 2026 se datum zahájení změnilo "
            "z 5. 3. 2026 na 6. 3. 2026 a datum ukončení z 10. 3. 2026 na 12. 3. 2026.",
            kanon_hospitalizace(STAV_HOSPITALIZACE_ANO, [(_H1, _H2)]),
        )

        mazani = self._accident()
        prvni = self._vlozit(mazani, _H1, _H2)
        self._vlozit(mazani, _H3, _H4)
        self._ulozit(mazani, STAV_HOSPITALIZACE_ANO, smazat=(prvni,))
        self._over_duvod(
            mazani,
            "Hospitalizace od 5. 3. 2026 do 10. 3. 2026 byla odstraněna.",
            kanon_hospitalizace(STAV_HOSPITALIZACE_ANO, [(_H1, _H2), (_H3, _H4)]),
        )
        self.assertNotIn(str(prvni), self._text(mazani).replace("5. 3. 2026", "").replace("10. 3. 2026", ""))

    def test_opakovana_oprava_drzi_vychozi_stav_a_identitu(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2)])
        identita = rozlozit_klic_zmeny(self._duvod(accident_id)[2]).identita
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, upravy={self._obdobi(accident_id)[0][0]: (_H1, _H3)})
        duvod = self._duvod(accident_id)
        self.assertEqual(
            duvod[1],
            "Stav hospitalizace se změnil z Nezjištěno na Ano. "
            "Hospitalizace byla zahájena 5. 3. 2026 a ukončena 12. 3. 2026.",
        )
        self.assertNotIn("z 10. 3. 2026", duvod[1])
        self.assertEqual(rozlozit_klic_zmeny(duvod[2]).identita, identita)
        self.assertEqual(self._kanon(accident_id), "stav=Nezjištěno|obdobi=")
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_poradi_a_plynuti_casu_nezalozi_aktualizaci(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2), (None, _H3, _H4)])
        klic = self._duvod(accident_id)[2]
        obdobi = self._obdobi(accident_id)
        self._ulozit_navrh(
            accident_id,
            STAV_HOSPITALIZACE_ANO,
            [
                NavrhHospitalizace(obdobi[1][0], _H3, _H4),
                NavrhHospitalizace(obdobi[0][0], _H1, _H2),
            ],
        )
        self._prohod_poradi(obdobi[0][0], obdobi[1][0])
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO)
        self.assertEqual(self._duvod(accident_id)[2], klic)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual(self._poradi(accident_id), {obdobi[0][0]: 2, obdobi[1][0]: 1})

        otevrene = self._accident(dpn_do=None)
        self._ulozit(otevrene, STAV_HOSPITALIZACE_ANO, [(None, _H1, None)])
        self._ulozit(otevrene, STAV_HOSPITALIZACE_ANO)
        kanon = kanon_hospitalizace(STAV_HOSPITALIZACE_ANO, [(_H1, None)])
        self.assertEqual(kanon, "stav=Ano|obdobi=2026-03-05/")
        self.assertNotIn(date.today().isoformat(), kanon)
        self.assertNotIn("dnů", self._text(otevrene))
        self.assertEqual([row[0] for row in self._verze(otevrene)], [0, 1])

    def test_navrat_a_castecne_odstraneni_pred_odeslanim(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2)])
        verze_id = self._verze_id(accident_id, 1)
        puvodni = self._duvod(accident_id)
        self._ulozit(accident_id, STAV_HOSPITALIZACE_NEZJISTENO, smazat=(self._obdobi(accident_id)[0][0],))
        self.assertEqual(self._verze(accident_id)[1][1], "zrusena")
        self.assertEqual(self._verze(accident_id)[1][2], DUVOD_NAVRATU)
        self.assertEqual(self._duvody(verze_id)[0][2], puvodni[2])
        self.assertEqual(self._duvody(verze_id)[0][3], 0)
        self.assertEqual(self._stav(accident_id), STAV_HOSPITALIZACE_NEZJISTENO)
        self.assertEqual(self._obdobi(accident_id), [])

        castecn = self._accident()
        self._ulozit(castecn, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2), (None, _H3, _H4)])
        identita = rozlozit_klic_zmeny(self._duvod(castecn)[2]).identita
        prvni = self._obdobi(castecn)[0][0]
        self._ulozit(castecn, STAV_HOSPITALIZACE_ANO, smazat=(prvni,))
        duvod = self._duvod(castecn)
        self.assertEqual(self._verze(castecn)[1][1], "neodeslana")
        self.assertEqual(rozlozit_klic_zmeny(duvod[2]).identita, identita)
        self.assertIn("zahájena 12. 3. 2026 a ukončena 15. 3. 2026", duvod[1])
        self.assertNotIn("od 5. 3. 2026", duvod[1])
        self.assertEqual(duvod[3], 1)

    def test_dpn_druh_a_hospitalizace_jsou_jedna_aktualizace(self) -> None:
        accident_id = self._accident()
        with self.session.transaction() as session:
            from moduly.kniha_urazu.modely.accident import Accident

            accident = session.get(Accident, accident_id)
            zapsat_obdobi_dpn(
                session,
                accident,
                _OD,
                date(2026, 3, 25),
                None,
                druh_urazu=_ZAVAZNY,
                hospitalizace=[NavrhHospitalizace(None, _H1, _H2)],
                stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            )
        duvody = self._duvody(self._verze_id(accident_id, 1))
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])
        self.assertEqual([row[0] for row in duvody], ["dpn", "druh_urazu", "hospitalizace"])
        self.assertIn("25. 3. 2026", duvody[0][1])
        self.assertIn(_ZAVAZNY, duvody[1][1])
        self.assertIn("byla zahájena 5. 3. 2026", duvody[2][1])
        self.assertEqual(rozlozit_klic_zmeny(duvody[2][2]).slot, SLOT_HOSPITALIZACE)
        self.assertEqual(self._druh(accident_id), _ZAVAZNY)
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-25"))
        self.assertEqual(self._obdobi(accident_id)[0][1:3], ("2026-03-05", "2026-03-10"))

    def test_selhani_vrati_dpn_druh_i_hospitalizaci(self) -> None:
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
                    None,
                    druh_urazu=_ZAVAZNY,
                    hospitalizace=[NavrhHospitalizace(None, _H1, _H2)],
                    stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                )
                raise Selhani("selhani")
        self.assertEqual(self._dpn(accident_id), ("2026-03-02", "2026-03-20"))
        self.assertEqual(self._druh(accident_id), _DRUH)
        self.assertEqual(self._stav(accident_id), STAV_HOSPITALIZACE_NEZJISTENO)
        self.assertEqual(self._obdobi(accident_id), [])
        self.assertEqual(self._verze(accident_id), [])

    def test_po_odeslani_vznikne_nova_identita(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2)])
        verze_id = self._verze_id(accident_id, 1)
        puvodni = self._duvod(accident_id)
        self._nastav_stav_verze(verze_id, "odeslana")
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, upravy={self._obdobi(accident_id)[0][0]: (_H1, _H3)})
        self.assertEqual(self._duvody(verze_id)[0], puvodni)
        nova = self._duvody(self._verze_id(accident_id, 2))[0]
        self.assertNotEqual(
            rozlozit_klic_zmeny(puvodni[2]).identita,
            rozlozit_klic_zmeny(nova[2]).identita,
        )
        self.assertEqual(
            rozlozit_klic_zmeny(nova[2]).otisk_vychozi,
            otisk_kanonicky(kanon_hospitalizace(STAV_HOSPITALIZACE_ANO, [(_H1, _H2)])),
        )
        self.assertIn("z 10. 3. 2026 na 12. 3. 2026", nova[1])
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1, 2])

    def test_pred_odeslanim_prvotniho_zaznamu_aktualizace_nevznikne(self) -> None:
        accident_id = self._accident(send_date="")
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2)])
        self.assertEqual(self._verze(accident_id), [])
        self.assertEqual(self._stav(accident_id), STAV_HOSPITALIZACE_ANO)
        self.assertEqual(self._obdobi(accident_id)[0][1:3], ("2026-03-05", "2026-03-10"))
        self.assertEqual(self._druh(accident_id), _DRUH)

    def test_rucni_duvod_zustane_po_navratu(self) -> None:
        accident_id = self._accident()
        accident_record_version_service.zaznamenat_zmenu(
            accident_id,
            puvod="rucni",
            duvod="Ruční doplnění",
            klic_zmeny="rucni:aabbccddeeff00112233445566778899",
        )
        self._ulozit(accident_id, STAV_HOSPITALIZACE_NE, ())
        verze_id = self._verze_id(accident_id, 1)
        povinnosti = self._otisk_povinnosti(verze_id)
        self._ulozit(accident_id, STAV_HOSPITALIZACE_NEZJISTENO, ())
        duvody = self._duvody(verze_id)
        self.assertEqual(self._verze(accident_id)[1][1], "neodeslana")
        self.assertEqual(duvody[0][0], "rucni")
        self.assertEqual(duvody[0][3], 1)
        self.assertEqual(duvody[1][3], 0)
        self.assertEqual(self._otisk_povinnosti(verze_id), povinnosti)

    def test_druh_se_pri_hospitalizaci_nemeni(self) -> None:
        accident_id = self._accident()
        with self.session.transaction() as session:
            from moduly.kniha_urazu.modely.accident import Accident

            accident = session.get(Accident, accident_id)
            zapsat_obdobi_dpn(session, accident, _OD, _DO, None, druh_urazu=_KRATKY)
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2)])
        self.assertEqual(self._druh(accident_id), _KRATKY)
        self.assertTrue(is_dpn_kind_mismatch(_KRATKY, 19))
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def test_opakovane_ulozeni_a_produkcni_vetev_nic_nezalozi(self) -> None:
        accident_id = self._accident()
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO, [(None, _H1, _H2)])
        klic = self._duvod(accident_id)[2]
        self._ulozit(accident_id, STAV_HOSPITALIZACE_ANO)
        self.assertEqual(self._duvod(accident_id)[2], klic)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

        dalsi = self._accident()
        saved = accident_service.update_accident(
            dalsi,
            stav_hospitalizace=STAV_HOSPITALIZACE_NE,
            hospitalizace=[],
        )
        self.assertEqual(saved.druh_urazu, _DRUH)
        self.assertEqual(saved.stav_hospitalizace, STAV_HOSPITALIZACE_NE)
        self.assertEqual(saved.dpn_do, _DO)
        self.assertEqual(self._verze(dalsi), [])
        self.assertFalse(is_dpn_kind_mismatch(_DRUH, 19))

    def _over_duvod(self, accident_id: int, text: str, kanon: str) -> None:
        duvod = self._duvod(accident_id)
        self.assertEqual(duvod[0], "hospitalizace")
        self.assertEqual(duvod[1], text)
        self.assertEqual(duvod[3], 1)
        klic = rozlozit_klic_zmeny(duvod[2])
        self.assertEqual(klic.slot, SLOT_HOSPITALIZACE)
        self.assertEqual(klic.otisk_vychozi, otisk_kanonicky(kanon))
        self.assertNotIn("č.", text)
        self.assertEqual(self._druh(accident_id), _DRUH)
        self.assertEqual([row[0] for row in self._verze(accident_id)], [0, 1])

    def _text(self, accident_id: int) -> str:
        return self._duvod(accident_id)[1]

    def _duvod(self, accident_id: int) -> tuple:
        return self._duvody(self._verze_id(accident_id, 1))[0]

    def _ulozit(
        self,
        accident_id: int,
        stav: str,
        nove=(),
        *,
        navic=(),
        upravy=None,
        smazat=(),
    ) -> None:
        self._ulozit_navrh(
            accident_id,
            stav,
            self._navrh(accident_id, nove=(*nove, *navic), upravy=upravy, smazat=smazat),
        )

    def _ulozit_navrh(self, accident_id: int, stav: str, navrh) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            zapsat_hospitalizaci(session, accident, stav, navrh)

    def _navrh(self, accident_id: int, *, nove=(), upravy=None, smazat=()):
        upravy = upravy or {}
        vynechat = set(smazat)
        navrh = []
        for period_id, zahajeni, ukonceni, _poradi in self._obdobi(accident_id):
            if period_id in vynechat:
                continue
            if period_id in upravy:
                zahajeni, ukonceni = upravy[period_id]
            navrh.append(
                NavrhHospitalizace(period_id, self._datum(zahajeni), self._datum(ukonceni))
            )
        for polozka in nove:
            if len(polozka) == 3:
                navrh.append(NavrhHospitalizace(None, polozka[1], polozka[2]))
            else:
                navrh.append(NavrhHospitalizace(None, polozka[0], polozka[1]))
        return navrh

    def _vlozit(self, accident_id: int, zahajeni, ukonceni) -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.accident_hospitalization import AccidentHospitalization

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            accident.stav_hospitalizace = STAV_HOSPITALIZACE_ANO
            poradi = len(self._obdobi(accident_id)) + 1
            radek = AccidentHospitalization(
                accident_id=accident_id,
                poradi=poradi,
                zahajeni=zahajeni,
                ukonceni=ukonceni,
            )
            session.add(radek)
            session.flush()
            return int(radek.id)

    def _accident(self, *, send_date: str = "2026-03-10", dpn_do=_DO) -> int:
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
            return int(accident.id)

    @staticmethod
    def _datum(value):
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return date.fromisoformat(value)

    def _obdobi(self, accident_id: int) -> list[tuple]:
        return self._radky(
            """
            SELECT id, zahajeni, ukonceni, poradi
            FROM accident_hospitalizations
            WHERE accident_id = ?
            ORDER BY poradi, id
            """,
            (accident_id,),
        )

    def _poradi(self, accident_id: int) -> dict[int, int]:
        return {row[0]: row[3] for row in self._obdobi(accident_id)}

    def _prohod_poradi(self, prvni: int, druhy: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accident_hospitalizations SET poradi = poradi + 100 WHERE id IN (?, ?)",
                (prvni, druhy),
            )
            connection.execute(
                "UPDATE accident_hospitalizations SET poradi = 2 WHERE id = ?",
                (prvni,),
            )
            connection.execute(
                "UPDATE accident_hospitalizations SET poradi = 1 WHERE id = ?",
                (druhy,),
            )
            connection.commit()
        finally:
            connection.close()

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
            (accident_id, SLOT_HOSPITALIZACE),
        )[0][0]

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

    def _stav(self, accident_id: int) -> str:
        return self._radky(
            "SELECT stav_hospitalizace FROM accidents WHERE id = ?",
            (accident_id,),
        )[0][0]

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

    def _nastav_stav_verze(self, version_id: int, stav: str) -> None:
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
