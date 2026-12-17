"""Povinnosti aktualizace záznamu. Ostrá databáze se neotevírá."""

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

from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
    migrovat_historii_verzi_zaznamu,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    CHYBA_DATUM_BUDOUCNOST,
    CHYBA_SPOLECNA_POVINNOST,
    VerzeZaznamuChyba,
    accident_record_version_service,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    OBLIGATION_AKTUALIZACE_POLICIE,
    OBLIGATION_OIP_OBU_ZASLANI,
    SITUACE_CIZI_ZAMESTNANEC_NA_NASEM,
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


class AccidentRecordObligationServiceTestCase(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-obligations-"))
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

    def test_prvni_aktualizace_zalozi_relevantni_povinnosti(self) -> None:
        accident_id = self._accident(dpn_do=None)
        vysledek = self._zmena(accident_id, "zmena-1")
        klice = self._klice(vysledek.verze.id)

        self.assertEqual(self._pocet(vysledek.referencni_id), 0)
        self.assertEqual(
            klice,
            [
                "aktualizace_oip_obu_portal",
                "aktualizace_oo",
                "aktualizace_zamestnanec",
                "aktualizace_zp",
                "podepsany_aktualizovany_zaznam",
                "zakonna_pojistovna_aktualizace_zou",
            ],
        )
        portal = self.service.nacti_povinnosti(vysledek.verze.id)
        pojistovna = next(
            item for item in portal if item.klic == "zakonna_pojistovna_aktualizace_zou"
        )
        self.assertEqual(pojistovna.lhuta, "")
        self.assertEqual(pojistovna.prijemci, ())
        self.assertEqual(
            pojistovna.nazev,
            "Zákonná pojišťovna – doplnění aktualizovaného záznamu o pracovním úrazu",
        )
        self.assertNotIn("zakonna_pojistovna_hlaseni", klice)
        self.assertTrue(all(item.ovlivnuje_splneni for item in portal))
        self.assertTrue(all(item.zpusob == "" and not item.splneno for item in portal))
        oo = next(item for item in portal if item.klic == "aktualizace_oo")
        self.assertEqual([item.prijemce for item in oo.prijemci], ["odborova_organizace"])

    def test_delka_dpn_relevanci_nemění(self) -> None:
        accident_id = self._accident(dpn_od=date(2026, 3, 2), dpn_do=date(2026, 3, 2))
        vysledek = self._zmena(accident_id, "zmena-1")
        self.assertIn("aktualizace_zp", self._klice(vysledek.verze.id))
        self.assertIn("aktualizace_oip_obu_portal", self._klice(vysledek.verze.id))
        self.assertIn("zakonna_pojistovna_aktualizace_zou", self._klice(vysledek.verze.id))

    def test_doplneni_pojistovne_rozhoduje_o_splneni_bez_lhuty(self) -> None:
        accident_id = self._accident(dpn_do=None)
        verze_id = self._zmena(accident_id, "zmena-1").verze.id
        pojistovna = self._povinnost(verze_id, "zakonna_pojistovna_aktualizace_zou")
        self.service.zaznamenat_splneni(
            pojistovna.id,
            lhuta="2026-04-01",
            datum="2026-04-02",
            zpusob="Datová schránka",
            upresneni="číslo 15",
        )
        ulozena = self._povinnost(verze_id, "zakonna_pojistovna_aktualizace_zou")
        self.assertEqual(ulozena.lhuta, "")
        self.assertEqual(ulozena.datum, "2026-04-02")
        self.assertEqual(ulozena.zpusob, "Datová schránka")
        self.assertEqual(ulozena.upresneni, "číslo 15")
        self._dokoncit_ostatni(verze_id)
        self.assertEqual(self._stav_verze(verze_id), "splnena")

        druha = self._zmena(accident_id, "zmena-2").verze.id
        self._dokoncit_ostatni(druha, datum="2026-04-08")
        self.assertEqual(self._stav_verze(druha), "odeslana")
        self.assertEqual(
            self._povinnost(druha, "zakonna_pojistovna_aktualizace_zou").lhuta,
            "",
        )
        with self.assertRaises(VerzeZaznamuChyba) as chyba:
            self.service.zaznamenat_splneni(
                self._povinnost(druha, "zakonna_pojistovna_aktualizace_zou").id,
                datum="2099-01-01",
            )
        self.assertEqual(str(chyba.exception), CHYBA_DATUM_BUDOUCNOST)
        self.assertEqual(
            self._povinnost(druha, "zakonna_pojistovna_aktualizace_zou").datum,
            "",
        )

    def test_smrtelny_uraz_ma_rodinu_a_policii(self) -> None:
        accident_id = self._accident(druh="smrtelný pracovní úraz")
        vysledek = self._zmena(accident_id, "zmena-1")
        klice = self._klice(vysledek.verze.id)
        self.assertIn("aktualizace_rodina", klice)
        self.assertIn("aktualizace_policie", klice)
        self.assertNotIn("aktualizace_zamestnanec", klice)

    def test_policie_jen_pri_podezreni(self) -> None:
        bez = self._zmena(self._accident(number="1/2026"), "bez")
        s_podezrenim = self._zmena(
            self._accident(number="2/2026", podezreni="ANO"),
            "s",
        )
        self.assertNotIn("aktualizace_policie", self._klice(bez.verze.id))
        self.assertIn("aktualizace_policie", self._klice(s_podezrenim.verze.id))

    def test_cizi_zamestnanec_nedostane_povinnosti_zamestnavatele(self) -> None:
        accident_id = self._accident(cizi=True)
        vysledek = self._zmena(accident_id, "zmena-1")
        self.assertEqual(self._klice(vysledek.verze.id), [])

    def test_spolecna_povinnost_podle_pusobeni_subjektu(self) -> None:
        with patch(_UNION, return_value=False), patch(_REP, return_value=False):
            bez = self._zmena(self._accident(number="1/2026"), "bez")
        self.assertNotIn("aktualizace_oo", self._klice(bez.verze.id))

        with patch(_UNION, return_value=False), patch(_REP, return_value=True):
            jen_zastupce = self._zmena(self._accident(number="2/2026"), "zastupce")
        oo = self._oo(jen_zastupce.verze.id)
        self.assertEqual([item.prijemce for item in oo.prijemci], ["zastupce_zamestnancu_bozp"])

        with patch(_UNION, return_value=True), patch(_REP, return_value=True):
            oba = self._zmena(self._accident(number="3/2026"), "oba")
        oo = self._oo(oba.verze.id)
        self.assertEqual(
            [item.prijemce for item in oo.prijemci],
            ["odborova_organizace", "zastupce_zamestnancu_bozp"],
        )
        self.service.zaznamenat_predani(
            oo.id,
            "odborova_organizace",
            datum="2026-04-02",
        )
        po_jednom = self._oo(oba.verze.id)
        self.assertTrue(po_jednom.castecne_splneno)
        self.assertFalse(po_jednom.splneno)
        self.assertEqual(self._stav_verze(oba.verze.id), "neodeslana")
        self.service.zaznamenat_predani(
            oo.id,
            "zastupce_zamestnancu_bozp",
            predano=True,
        )
        self.assertTrue(self._oo(oba.verze.id).splneno)

    def test_zpusob_predani_samo_neni_splneni_a_portal_neplni_podpisy(self) -> None:
        accident_id = self._accident()
        verze_id = self._zmena(accident_id, "zmena-1").verze.id
        portal = self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        self.service.zaznamenat_splneni(portal.id, zpusob="Portál SÚIP")
        self.assertFalse(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).splneno)
        self.service.zaznamenat_splneni(portal.id, datum="2026-04-03")
        self.assertTrue(self._povinnost(verze_id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).splneno)
        self.assertFalse(self._povinnost(verze_id, "podepsany_aktualizovany_zaznam").splneno)

    def test_povinnosti_aktualizaci_jsou_nezavisle(self) -> None:
        accident_id = self._accident()
        prvni = self._zmena(accident_id, "zmena-1")
        self._stav(prvni.verze.id, "odeslana")
        druha = self._zmena(accident_id, "zmena-2")
        zp = self._povinnost(prvni.verze.id, "aktualizace_zp")
        self.service.zaznamenat_splneni(zp.id, datum="2026-04-04", upresneni="První")
        self.assertEqual(self._povinnost(druha.verze.id, "aktualizace_zp").datum, "")
        self.assertEqual(self._povinnost(prvni.verze.id, "aktualizace_zp").upresneni, "První")

    def test_opakovane_vyhodnoceni_nema_duplicitu_a_meni_relevanci(self) -> None:
        accident_id = self._accident(podezreni="ANO")
        prvni = self._zmena(accident_id, "zmena-1")
        policie = self._povinnost(prvni.verze.id, OBLIGATION_AKTUALIZACE_POLICIE)
        self.service.zaznamenat_splneni(
            policie.id,
            datum="2026-04-05",
            cas="08:30",
            zpusob="datová schránka",
            upresneni="Spis 12",
        )
        self._zmena(accident_id, "zmena-2")
        self.assertEqual(self._klice(prvni.verze.id).count(OBLIGATION_AKTUALIZACE_POLICIE), 1)
        self._podezreni(accident_id, "")
        self._zmena(accident_id, "zmena-3")
        po_ztrate = self._povinnost(prvni.verze.id, OBLIGATION_AKTUALIZACE_POLICIE)
        self.assertFalse(po_ztrate.ovlivnuje_splneni)
        self.assertEqual(po_ztrate.datum, "2026-04-05")
        self.assertEqual(po_ztrate.cas, "08:30")
        self.assertEqual(po_ztrate.zpusob, "datová schránka")
        self.assertEqual(po_ztrate.upresneni, "Spis 12")
        self._podezreni(accident_id, "ANO")
        self._zmena(accident_id, "zmena-4")
        po_navratu = self._povinnost(prvni.verze.id, OBLIGATION_AKTUALIZACE_POLICIE)
        self.assertTrue(po_navratu.ovlivnuje_splneni)
        self.assertEqual(po_navratu.datum, "2026-04-05")

    def test_odeslana_aktualizace_nemeni_relevanci_ani_duvody(self) -> None:
        accident_id = self._accident()
        prvni = self._zmena(accident_id, "zmena-1")
        self._stav(prvni.verze.id, "odeslana")
        pred = self._radky_povinnosti(prvni.verze.id)
        with patch(_UNION, return_value=False):
            druha = self._zmena(accident_id, "zmena-2")
        self.assertEqual(druha.verze.poradi, 2)
        self.assertEqual(self._radky_povinnosti(prvni.verze.id), pred)
        self.assertEqual(self._duvody(prvni.verze.id), [("dpn", "Ukončení DPN", "zmena-1")])
        self.assertNotIn("aktualizace_oo", self._klice(druha.verze.id))

    def test_zaevidovane_odeslani_portalu_nepripoji_dalsi_duvod(self) -> None:
        accident_id = self._accident()
        prvni = self._zmena(accident_id, "zmena-1")
        portal = self._povinnost(prvni.verze.id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        self.service.zaznamenat_splneni(portal.id, datum="2026-04-06")
        druha = self._zmena(accident_id, "zmena-2", duvod="Další DPN")
        self.assertEqual(druha.verze.poradi, 2)
        self.assertEqual(self._duvody(prvni.verze.id), [("dpn", "Ukončení DPN", "zmena-1")])
        self.assertEqual(self._stav_verze(prvni.verze.id), "odeslana")

    def test_historicke_predani_se_nepriradi_prijemcum(self) -> None:
        accident_id = self._accident()
        verze_id = self._vlozit_aktualizaci(accident_id)
        self._vlozit_oo(verze_id, datum="2026-01-15", predano=1)
        self._zmena(accident_id, "zmena-1")
        oo = self._oo(verze_id)
        self.assertEqual(oo.datum, "2026-01-15")
        self.assertEqual(oo.prijemci[0].datum, "")
        self.assertFalse(oo.prijemci[0].predano)
        self.assertFalse(oo.splneno)

    def test_chyba_pri_povinnosti_zrusi_celou_aktualizaci(self) -> None:
        accident_id = self._accident()
        with patch.object(self.service, "_zalozit_povinnost", side_effect=RuntimeError("selhání")):
            with self.assertRaises(RuntimeError):
                self._zmena(accident_id, "zmena-1")
        self.assertEqual(self._pocet_verzi(accident_id), 0)
        self.assertEqual(self._pocet_tabulky("accident_record_obligations"), 0)
        self.assertEqual(self._pocet_tabulky("accident_record_obligation_recipients"), 0)

    def test_prijemce_jen_u_spolecne_povinnosti_a_smazani_urazu_je_smaze(self) -> None:
        accident_id = self._accident()
        verze_id = self._zmena(accident_id, "zmena-1").verze.id
        zp = self._povinnost(verze_id, "aktualizace_zp")
        with self.assertRaises(sqlite3.IntegrityError):
            self._vlozit_prijemce(zp.id)
        oo = self._oo(verze_id)
        with self.assertRaises(VerzeZaznamuChyba) as caught:
            self.service.zaznamenat_splneni(oo.id, datum="2026-04-07")
        self.assertEqual(str(caught.exception), CHYBA_SPOLECNA_POVINNOST)
        self._smazat_uraz(accident_id)
        self.assertEqual(self._pocet_verzi(accident_id), 0)
        self.assertEqual(self._pocet_tabulky("accident_record_obligation_recipients"), 0)

    def test_migrace_zapise_relevanci_a_nezalozi_prijemce(self) -> None:
        accident_id = self._accident(
            rows=[
                {
                    "key": "aktualizace_policie",
                    "nazev": "Policie",
                    "section": "aktualizace_po_dpn",
                    "predano": True,
                    "kompletni": False,
                    "lhuta": "",
                    "datum": "2026-04-08",
                    "cas": "09:00",
                    "zpusob": "datová schránka",
                    "upresneni": "Historie",
                }
            ]
        )
        migrovat_historii_verzi_zaznamu()
        self.assertEqual(self._relevance(accident_id, "aktualizace_oip_obu_portal"), 1)
        self.assertEqual(self._relevance(accident_id, "aktualizace_policie"), 0)
        self.assertEqual(self._pocet_tabulky("accident_record_obligation_recipients"), 0)
        self.assertEqual(self._historicke_predani(accident_id), ("2026-04-08", "Historie"))

    def test_start_aplikace_dokonci_migraci_jednou(self) -> None:
        from core.database.database_initializer import (
            run_kniha_urazu_release_4_3_1_updates,
        )

        accident_id = self._accident()
        run_kniha_urazu_release_4_3_1_updates()
        self.assertEqual(self._pocet_verzi(accident_id), 2)
        run_kniha_urazu_release_4_3_1_updates()
        self.assertEqual(self._pocet_verzi(accident_id), 2)

    def _dokoncit_ostatni(self, version_id: int, datum: str = "2026-04-04") -> None:
        for klic in (
            "aktualizace_oip_obu_portal",
            "podepsany_aktualizovany_zaznam",
            "aktualizace_zp",
            "aktualizace_zamestnanec",
        ):
            row = self._povinnost(version_id, klic)
            if not row.splneno:
                self.service.zaznamenat_splneni(row.id, datum=datum)
        oo = self._oo(version_id)
        for prijemce in oo.prijemci:
            if prijemce.ovlivnuje_splneni and not prijemce.splneno:
                self.service.zaznamenat_predani(oo.id, prijemce.prijemce, datum=datum)

    def _zmena(self, accident_id: int, klic: str, **kwargs):
        return self.service.zaznamenat_zmenu(
            accident_id,
            puvod="dpn",
            duvod=kwargs.get("duvod", "Ukončení DPN"),
            klic_zmeny=klic,
        )

    def _accident(
        self,
        *,
        number: str = "3/2026",
        druh: str = _DRUH,
        dpn_od: date | None = date(2026, 3, 2),
        dpn_do: date | None = date(2026, 3, 20),
        podezreni: str = "",
        cizi: bool = False,
        rows: list | None = None,
    ) -> int:
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        zaslani = list(rows or [])
        zaslani.append(
            {
                "key": OBLIGATION_OIP_OBU_ZASLANI,
                "nazev": OBLIGATION_OIP_OBU_ZASLANI,
                "predano": True,
                "kompletni": False,
                "datum": "2026-03-10",
                "cas": "",
                "zpusob": "",
                "upresneni": "",
            }
        )
        with self.session.transaction() as session:
            accident = Accident(
                number=number,
                year=2026,
                jmeno_prijmeni="Jan Novák",
                accident_date=date(2026, 3, 1),
                dpn_od=dpn_od,
                dpn_do=dpn_do,
                druh_urazu=druh,
                podezreni_trestny_cin=podezreni,
                dalsi_zamestnavatel_typ=(
                    SITUACE_CIZI_ZAMESTNANEC_NA_NASEM if cizi else ""
                ),
            )
            session.add(accident)
            session.flush()
            session.add(
                AccidentInvestigation(
                    accident_id=accident.id,
                    zajisteni_dukazu_json=json.dumps(
                        {"admin_ohlaseni": [], "admin_zaslani": zaslani},
                        ensure_ascii=False,
                    ),
                )
            )
            session.commit()
            return int(accident.id)

    def _klice(self, version_id: int) -> list[str]:
        connection = sqlite3.connect(str(self.database))
        try:
            return [
                row[0]
                for row in connection.execute(
                    "SELECT klic FROM accident_record_obligations "
                    "WHERE version_id = ? ORDER BY klic",
                    (version_id,),
                )
            ]
        finally:
            connection.close()

    def _pocet(self, version_id: int | None) -> int:
        if version_id is None:
            return 0
        return len(self._klice(version_id))

    def _povinnost(self, version_id: int, klic: str):
        for item in self.service.nacti_povinnosti(version_id):
            if item.klic == klic:
                return item
        self.fail(klic)

    def _oo(self, version_id: int):
        return self._povinnost(version_id, "aktualizace_oo")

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

    def _stav_verze(self, version_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT stav FROM accident_record_versions WHERE id = ?",
                (version_id,),
            ).fetchone()[0]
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

    def _radky_povinnosti(self, version_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT klic, ovlivnuje_splneni, datum, zpusob, upresneni
                FROM accident_record_obligations
                WHERE version_id = ?
                ORDER BY klic
                """,
                (version_id,),
            ).fetchall()
        finally:
            connection.close()

    def _duvody(self, version_id: int) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT puvod, duvod, klic_zmeny FROM accident_record_version_reasons "
                "WHERE version_id = ? ORDER BY id",
                (version_id,),
            ).fetchall()
        finally:
            connection.close()

    def _vlozit_aktualizaci(self, accident_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            reference = connection.execute(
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
            connection.commit()
            self.assertGreater(reference.lastrowid or 0, 0)
            return int(aktualizace.lastrowid)
        finally:
            connection.close()

    def _vlozit_oo(self, version_id: int, *, datum: str, predano: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                INSERT INTO accident_record_obligations(
                    version_id, klic, nazev, sekce, predano, kompletni,
                    lhuta, datum, cas, zpusob, upresneni, ovlivnuje_splneni
                ) VALUES (?, 'aktualizace_oo', 'Odbory', 'aktualizace_po_dpn',
                          ?, 0, '', ?, '10:00', 'osobně', 'Společné', 1)
                """,
                (version_id, predano, datum),
            )
            connection.commit()
        finally:
            connection.close()

    def _vlozit_prijemce(self, obligation_id: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                INSERT INTO accident_record_obligation_recipients(
                    obligation_id, prijemce, ovlivnuje_splneni
                ) VALUES (?, 'odborova_organizace', 1)
                """,
                (obligation_id,),
            )
            connection.commit()
        finally:
            connection.close()

    def _smazat_uraz(self, accident_id: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute("DELETE FROM accidents WHERE id = ?", (accident_id,))
            connection.commit()
        finally:
            connection.close()

    def _pocet_verzi(self, accident_id: int) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM accident_record_versions WHERE accident_id = ?",
                    (accident_id,),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _pocet_tabulky(self, table: str) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
        finally:
            connection.close()

    def _relevance(self, accident_id: int, klic: str) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    """
                    SELECT ovlivnuje_splneni FROM accident_record_obligations
                    WHERE klic = ? AND version_id IN (
                        SELECT id FROM accident_record_versions
                        WHERE accident_id = ? AND poradi = 1
                    )
                    """,
                    (klic, accident_id),
                ).fetchone()[0]
            )
        finally:
            connection.close()

    def _historicke_predani(self, accident_id: int) -> tuple:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                """
                SELECT datum, upresneni FROM accident_record_obligations
                WHERE klic = 'aktualizace_policie' AND version_id IN (
                    SELECT id FROM accident_record_versions WHERE accident_id = ?
                )
                """,
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()
