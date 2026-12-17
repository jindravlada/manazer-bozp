"""Odvozené stavy aktualizace záznamu. Ostrá databáze se neotevírá."""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    VerzeZaznamuChyba,
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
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


class AccidentRecordVersionStateTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-states-"))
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

    def test_prechod_neodeslana_odeslana_splnena_a_oprava(self) -> None:
        accident_id = self._accident()
        verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
        reference = self._verze_poradi(accident_id, 0)
        lhuta = self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta

        self.assertEqual(self._stav(verze.id), "neodeslana")
        self.assertEqual(self._stav(reference), "neodeslana")
        self._zmena(accident_id, "zmena-2")
        self.assertEqual(self._stav(verze.id), "neodeslana")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta, lhuta)

        portal = self._povinnost(verze.id, "aktualizace_oip_obu_portal")
        self.service.zaznamenat_splneni(portal.id, zpusob="Portál SÚIP")
        self.assertEqual(self._stav(verze.id), "neodeslana")
        self.assertEqual(self._duvody(verze.id), 2)

        self.service.zaznamenat_splneni(portal.id, datum="2026-03-04")
        self.assertEqual(self._stav(verze.id), "odeslana")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta, lhuta)
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oip_obu_portal").zpusob, "Portál SÚIP")
        dalsi = self._zmena(accident_id, "zmena-3")
        self.assertEqual(dalsi.poradi, 2)
        self.assertEqual(self._stav(verze.id), "odeslana")
        self.assertEqual(self._duvody(verze.id), 2)
        self.assertEqual(self._stav(dalsi.id), "neodeslana")

        self._dokoncit_krome(verze.id, preskocit=set())
        self.assertEqual(self._stav(verze.id), "splnena")
        self.assertEqual(self._stav(reference), "neodeslana")
        self.assertEqual(self._stav(dalsi.id), "neodeslana")

        zp = self._povinnost(verze.id, "aktualizace_zp")
        self.service.zaznamenat_splneni(zp.id, predano=False, datum="")
        self.assertEqual(self._stav(verze.id), "odeslana")
        self.assertEqual(zp.lhuta, self._povinnost(verze.id, "aktualizace_zp").lhuta)

        self.service.zaznamenat_splneni(
            portal.id,
            predano=False,
            kompletni=False,
            datum="",
        )
        self.assertEqual(self._stav(verze.id), "neodeslana")
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oip_obu_portal").lhuta, lhuta)
        self.assertEqual(self._povinnost(verze.id, "aktualizace_oip_obu_portal").zpusob, "Portál SÚIP")
        self.assertEqual(self._stav(reference), "neodeslana")

    def test_nerelevantni_povinnost_stav_nemeni(self) -> None:
        accident_id = self._accident(number="2/2026")
        verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
        self._vlozit_povinnost(
            verze.id,
            "aktualizace_policie",
            ovlivnuje=0,
            lhuta="2026-05-01",
            zpusob="osobně",
            upresneni="mimo relevanci",
        )
        self._dokoncit_krome(verze.id, preskocit={"aktualizace_policie"})

        self.assertEqual(self._stav(verze.id), "splnena")
        police = self._radek(verze.id, "aktualizace_policie")
        self.assertEqual(police, (0, "", "2026-05-01", "osobně", "mimo relevanci"))
        self.service.zaznamenat_splneni(
            self._povinnost(verze.id, "aktualizace_policie").id,
            zpusob="osobně",
        )
        self.assertEqual(self._stav(verze.id), "splnena")
        self.assertEqual(self._radek(verze.id, "aktualizace_policie"), police)

    def test_castecne_a_uplne_splneni_spolecne_povinnosti(self) -> None:
        with patch(_REP, return_value=True):
            accident_id = self._accident(number="3/2026")
            verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
            self._dokoncit_krome(verze.id, preskocit={"aktualizace_oo"})
            oo = self._povinnost(verze.id, "aktualizace_oo")
            self.assertEqual(
                [item.prijemce for item in oo.prijemci],
                ["odborova_organizace", "zastupce_zamestnancu_bozp"],
            )
            self.assertEqual(self._stav(verze.id), "odeslana")

            self.service.zaznamenat_predani(
                oo.id,
                "odborova_organizace",
                zpusob="osobně",
            )
            oo = self._povinnost(verze.id, "aktualizace_oo")
            self.assertFalse(oo.splneno)
            self.assertFalse(oo.castecne_splneno)
            self.assertEqual(self._stav(verze.id), "odeslana")

            self.service.zaznamenat_predani(
                oo.id,
                "odborova_organizace",
                datum="2026-03-12",
            )
            oo = self._povinnost(verze.id, "aktualizace_oo")
            self.assertFalse(oo.splneno)
            self.assertTrue(oo.castecne_splneno)
            self.assertEqual(self._stav(verze.id), "odeslana")
            self.assertEqual(oo.lhuta, self._povinnost(verze.id, "aktualizace_zp").lhuta)

            self.service.zaznamenat_predani(
                oo.id,
                "zastupce_zamestnancu_bozp",
                datum="2026-03-12",
            )
            oo = self._povinnost(verze.id, "aktualizace_oo")
            self.assertTrue(oo.splneno)
            self.assertFalse(oo.castecne_splneno)
            self.assertEqual(self._stav(verze.id), "splnena")

            self.service.zaznamenat_predani(
                oo.id,
                "zastupce_zamestnancu_bozp",
                predano=False,
                datum="",
            )
            oo = self._povinnost(verze.id, "aktualizace_oo")
            self.assertFalse(oo.splneno)
            self.assertTrue(oo.castecne_splneno)
            self.assertEqual(self._stav(verze.id), "odeslana")

    def test_zrusena_a_presunuta_se_neprepocitavaji(self) -> None:
        zrusena = self._zmena(self._accident(number="4/2026"), "zrusena", datum=date(2026, 3, 2))
        presunuta = self._zmena(
            self._accident(number="5/2026"),
            "presunuta",
            datum=date(2026, 3, 6),
        )
        self._ulozit_stav(zrusena.id, "zrusena")
        self._ulozit_stav(
            presunuta.id,
            "presunuta",
            cilovy_accident_id=zrusena.accident_id,
            cilove_poradi=1,
        )
        zrusena_zp = self._radek(zrusena.id, "aktualizace_zp")
        presun_lhuta = self._povinnost(presunuta.id, "aktualizace_oip_obu_portal").lhuta

        with self.assertRaises(VerzeZaznamuChyba):
            self.service.zaznamenat_splneni(
                self._povinnost(zrusena.id, "aktualizace_oip_obu_portal").id,
                datum="2026-03-04",
            )
        self.service.zaznamenat_splneni(
            self._povinnost(presunuta.id, "aktualizace_oip_obu_portal").id,
            datum="2026-03-10",
            zpusob="Portál SÚIP",
        )

        self.assertEqual(self._stav(zrusena.id), "zrusena")
        self.assertEqual(self._stav(presunuta.id), "presunuta")
        self.assertEqual(self._radek(zrusena.id, "aktualizace_zp"), zrusena_zp)
        self.assertEqual(
            self._povinnost(presunuta.id, "aktualizace_oip_obu_portal").lhuta,
            presun_lhuta,
        )
        self.assertEqual(
            self._povinnost(zrusena.id, "podepsany_aktualizovany_zaznam").lhuta,
            "",
        )
        nova = self._zmena(zrusena.accident_id, "dalsi")
        self.assertEqual(nova.poradi, 2)
        self.assertEqual(self._stav(zrusena.id), "zrusena")
        self.assertEqual(self._duvody(zrusena.id), 1)
        self.assertEqual(self._stav(self._verze_poradi(zrusena.accident_id, 0)), "neodeslana")

    def test_aktualizace_jsou_nezavisle(self) -> None:
        accident_id = self._accident(number="6/2026")
        prvni = self._zmena(accident_id, "prvni", datum=date(2026, 3, 2))
        portal = self._povinnost(prvni.id, "aktualizace_oip_obu_portal")
        lhuta = portal.lhuta
        self.service.zaznamenat_splneni(portal.id, datum="2026-03-04")
        druha = self._zmena(accident_id, "druha", datum=date(2026, 3, 6))
        self._dokoncit_krome(druha.id, preskocit=set())

        self.assertEqual(self._stav(prvni.id), "odeslana")
        self.assertEqual(self._stav(druha.id), "splnena")
        self.assertEqual(self._povinnost(prvni.id, "aktualizace_oip_obu_portal").lhuta, lhuta)
        self.assertEqual(self._povinnost(prvni.id, "aktualizace_zp").datum, "")
        self.assertNotEqual(
            self._povinnost(prvni.id, "aktualizace_oip_obu_portal").lhuta,
            self._povinnost(druha.id, "aktualizace_oip_obu_portal").lhuta,
        )

    def test_migrovane_udaje_zustavaji(self) -> None:
        accident_id = self._accident(number="7/2026")
        hotova = self._migrovana(accident_id, poradi=1, stav="splnena", predano=1)
        puvodni = self._radek(hotova, "aktualizace_oip_obu_portal")
        self._zmena(accident_id, "nova")
        self.assertEqual(self._stav(hotova), "splnena")
        self.assertEqual(self._radek(hotova, "aktualizace_oip_obu_portal"), puvodni)
        self.assertEqual(self._radek(hotova, "aktualizace_zp")[1], "2026-02-01")

        cekajici_uraz = self._accident(number="8/2026")
        cekajici = self._migrovana(cekajici_uraz, poradi=1, stav="neodeslana", predano=0)
        pred = self._radek(cekajici, "aktualizace_oip_obu_portal")
        self._zmena(cekajici_uraz, "doplneni")
        self.assertEqual(self._stav(cekajici), "neodeslana")
        self.assertEqual(self._radek(cekajici, "aktualizace_oip_obu_portal"), pred)
        self.assertEqual(self._duvody(cekajici), 1)

    def test_opakovany_prepocet_nic_nemeni(self) -> None:
        accident_id = self._accident(number="9/2026")
        verze = self._zmena(accident_id, "zmena-1", datum=date(2026, 3, 2))
        portal = self._povinnost(verze.id, "aktualizace_oip_obu_portal")
        self.service.zaznamenat_splneni(portal.id, datum="2026-03-04")
        poprve = self._stav(verze.id)
        lhuty = self._lhuty(verze.id)
        self.service.zaznamenat_splneni(portal.id, datum="2026-03-04")
        self.service.nacti_verze(accident_id)
        self.service.nacti_povinnosti(verze.id)

        self.assertEqual(poprve, "odeslana")
        self.assertEqual(self._stav(verze.id), "odeslana")
        self.assertEqual(self._lhuty(verze.id), lhuty)
        self.assertEqual(self._pocet_klicu(verze.id, "aktualizace_oip_obu_portal"), 1)

    def _dokoncit_krome(self, version_id: int, *, preskocit: set[str]) -> None:
        for klic in (
            "aktualizace_oip_obu_portal",
            "podepsany_aktualizovany_zaznam",
            "aktualizace_zp",
            "aktualizace_zamestnanec",
            "zakonna_pojistovna_aktualizace_zou",
        ):
            if klic in preskocit:
                continue
            row = self._povinnost(version_id, klic)
            if row.splneno:
                continue
            self.service.zaznamenat_splneni(row.id, datum="2026-03-10")
        if "aktualizace_oo" in preskocit:
            return
        oo = self._povinnost(version_id, "aktualizace_oo")
        if oo.splneno:
            return
        for prijemce in oo.prijemci:
            if prijemce.ovlivnuje_splneni and not prijemce.splneno:
                self.service.zaznamenat_predani(oo.id, prijemce.prijemce, datum="2026-03-12")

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

    def _stav(self, version_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT stav FROM accident_record_versions WHERE id = ?",
                (version_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _ulozit_stav(self, version_id: int, stav: str, **extra) -> None:
        if stav == "zrusena":
            extra.setdefault("datum_zruseni", "2026-04-01")
            extra.setdefault("cas_zruseni", "08:00:00")
            extra.setdefault("duvod_zruseni", "Chybně založená aktualizace")
        assignments = ["stav = ?"]
        values: list = [stav]
        for column, value in extra.items():
            assignments.append(f"{column} = ?")
            values.append(value)
        values.append(version_id)
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                f"UPDATE accident_record_versions SET {', '.join(assignments)} WHERE id = ?",
                values,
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

    def _duvody(self, version_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_record_version_reasons WHERE version_id = ?",
                    (version_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _lhuty(self, version_id: int) -> dict[str, str]:
        return {item.klic: item.lhuta for item in self.service.nacti_povinnosti(version_id)}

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

    def _radek(self, version_id: int, klic: str) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT ovlivnuje_splneni, datum, lhuta, zpusob, upresneni
                FROM accident_record_obligations
                WHERE version_id = ? AND klic = ?
                """,
                (version_id, klic),
            ).fetchone()
        finally:
            connection.close()

    def _vlozit_povinnost(
        self,
        version_id: int,
        klic: str,
        *,
        ovlivnuje: int,
        lhuta: str,
        zpusob: str,
        upresneni: str,
    ) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                INSERT INTO accident_record_obligations(
                    version_id, klic, nazev, sekce, predano, kompletni,
                    lhuta, datum, cas, zpusob, upresneni, ovlivnuje_splneni
                ) VALUES (?, ?, ?, 'aktualizace_po_dpn', 0, 0, ?, '', '', ?, ?, ?)
                """,
                (version_id, klic, klic, lhuta, zpusob, upresneni, ovlivnuje),
            )
            connection.commit()
        finally:
            connection.close()

    def _migrovana(self, accident_id: int, *, poradi: int, stav: str, predano: int) -> int:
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
                ) VALUES (?, ?, 'aktualizace', ?, '', 1)
                """,
                (accident_id, poradi, stav),
            )
            version_id = int(aktualizace.lastrowid)
            radky = (
                (
                    "aktualizace_oip_obu_portal",
                    predano,
                    "2026-02-02",
                    "2026-02-01" if predano else "",
                    "Portál SÚIP",
                    "původní portál",
                ),
                (
                    "aktualizace_zp",
                    1,
                    "2026-02-10",
                    "2026-02-01",
                    "osobně",
                    "původní předání",
                ),
            )
            for klic, hotovo, lhuta, datum, zpusob, upresneni in radky:
                connection.execute(
                    """
                    INSERT INTO accident_record_obligations(
                        version_id, klic, nazev, sekce, predano, kompletni,
                        lhuta, datum, cas, zpusob, upresneni, ovlivnuje_splneni
                    ) VALUES (?, ?, ?, 'aktualizace_po_dpn', ?, 0, ?, ?, '', ?, ?, 1)
                    """,
                    (version_id, klic, klic, hotovo, lhuta, datum, zpusob, upresneni),
                )
            connection.commit()
            return version_id
        finally:
            connection.close()
