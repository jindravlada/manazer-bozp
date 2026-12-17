"""Servisní přesun aktualizace záznamu. Rozhraní, migrace ani automatika se nezapínají."""

from __future__ import annotations

import importlib
import inspect
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from core.services.attachment_service import attachment_service
from moduly.kniha_urazu.sluzby.accident_record_attachments import (
    ENTITY_AKTUALIZACE_ZAZNAMU,
    VAROVANI_PUVODNI_PRILOHA,
    prilohy_aktualizace,
)
from moduly.kniha_urazu.sluzby.accident_record_auto_change import AutomatickaZmena
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    CHYBA_PRESUN_CIL,
    CHYBA_PRESUN_KLIC,
    CHYBA_PRESUN_OTEVRENA,
    CHYBA_PRESUN_PRILOHA,
    CHYBA_PRESUN_STAV,
    VerzeZaznamuChyba,
    accident_record_version_service,
    cile_presunu,
    presunout_aktualizaci,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
)

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_CAS = datetime(2026, 6, 2, 10, 0, 0)


class AccidentRecordMoveTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-move-"))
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
        self.prilohy = storage_module.storage_service.attachments_dir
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

    def test_presun_zachova_radky_terminy_kotvu_a_udaje_urazu(self) -> None:
        zdroj = self._accident(number="3/2026")
        cil = self._accident(number="4/2026")
        self._zmena(zdroj, hodnota="B", duvod="Hodnota B")
        verze_id = self._verze_id(zdroj, 1)
        self._doplnit_plneni(verze_id)
        duvody = self._duvody(verze_id)
        povinnosti = self._povinnosti(verze_id)
        prijemci = self._prijemci(verze_id)
        urazy = (self._uraz(zdroj), self._uraz(cil))
        setreni = (self._setreni(zdroj), self._setreni(cil))

        vysledek = presunout_aktualizaci(verze_id, cil)

        self.assertEqual(vysledek.zdroj.accident_id, zdroj)
        self.assertEqual(vysledek.zdroj.poradi, 1)
        self.assertEqual(vysledek.zdroj.stav, "presunuta")
        self.assertEqual(vysledek.zdroj.datum_presunu, date(2026, 6, 2))
        self.assertEqual(vysledek.zdroj.cas_presunu, "10:00:00")
        self.assertEqual(vysledek.cil.accident_id, cil)
        self.assertEqual(vysledek.cil.poradi, 1)
        self.assertEqual(vysledek.cil.stav, "neodeslana")
        self.assertEqual(vysledek.cil.datum_presunu, date(2026, 6, 2))
        self.assertEqual(vysledek.cil.cas_presunu, "10:00:00")
        self.assertEqual(vysledek.varovani_priloh, ())
        self.assertEqual(self._duvody(vysledek.cil.id), [
            (row[0], vysledek.cil.id, *row[2:]) for row in duvody
        ])
        self.assertEqual(self._duvody(verze_id), [])
        self.assertEqual(self._povinnosti(vysledek.cil.id), [
            (row[0], vysledek.cil.id, *row[2:]) for row in povinnosti
        ])
        self.assertEqual(self._povinnosti(verze_id), [])
        pojistovna = [
            row for row in self._povinnosti(vysledek.cil.id)
            if row[2] == "zakonna_pojistovna_aktualizace_zou"
        ]
        self.assertEqual(len(pojistovna), 1)
        self.assertEqual(pojistovna[0][6], "")
        self.assertEqual(self._prijemci(vysledek.cil.id), prijemci)
        self.assertEqual(self._snimek(verze_id)[3:], (
            None,
            None,
            None,
            vysledek.cil.id,
            cil,
            1,
            "2026-06-02",
            "10:00:00",
        ))
        self.assertEqual(self._snimek(vysledek.cil.id)[3:], (
            verze_id,
            zdroj,
            1,
            None,
            None,
            None,
            "2026-06-02",
            "10:00:00",
        ))
        self.assertEqual((self._uraz(zdroj), self._uraz(cil)), urazy)
        self.assertEqual((self._setreni(zdroj), self._setreni(cil)), setreni)
        kotvy = self._kotvy(zdroj)
        self.assertEqual(len(kotvy), 1)
        self.assertEqual(kotvy[0][6], "drzena")
        self.assertEqual(self._kotvy(cil), [])

        self._zmena(zdroj, vychozi="B", hodnota="B", duvod="Stejná hodnota")
        self.assertEqual([row[0] for row in self._verze(zdroj)], [0, 1])
        self.assertEqual(self._duvody(self._verze_id(zdroj, 1)), [])
        self.assertEqual(self._kotvy(zdroj)[0][1], kotvy[0][1])

        self._zmena(zdroj, vychozi="B", hodnota="C", duvod="Hodnota C")
        self.assertEqual([row[0] for row in self._verze(zdroj)], [0, 1, 2])
        self.assertEqual(self._verze(zdroj)[1][1], "presunuta")
        self.assertNotEqual(self._kotvy(zdroj)[1][1], kotvy[0][1])
        self.assertEqual(self._duvody(vysledek.cil.id)[0][0], duvody[0][0])

    def test_odeslana_a_splnena_jdou_vedle_neodeslane(self) -> None:
        cil = self._accident(number="8/2026")
        zrusena = accident_record_version_service.zaznamenat_zmenu(
            cil,
            puvod="rucni",
            duvod="Zrušený návrh.",
            klic_zmeny="rucni:zruseny-navrh",
        )
        self._zrusit(zrusena.verze.id)
        self._zmena(cil, slot="druh", puvod="druh_urazu", hodnota="další", duvod="Další druh")

        odeslana = self._accident(number="9/2026")
        self._zmena(odeslana, hodnota="odesláno", duvod="Odeslaná změna")
        self._nastav_stav(self._verze_id(odeslana, 1), "odeslana")
        hotovo = presunout_aktualizaci(self._verze_id(odeslana, 1), cil)
        self.assertEqual(hotovo.cil.poradi, 3)
        self.assertEqual(hotovo.cil.stav, "odeslana")
        self.assertEqual(self._verze(cil)[2][1], "neodeslana")

        splnena = self._accident(number="10/2026")
        self._zmena(splnena, hodnota="splněno", duvod="Splněná změna")
        self._doplnit_plneni(self._verze_id(splnena, 1))
        pred = self._povinnosti(self._verze_id(splnena, 1))
        self._nastav_stav(self._verze_id(splnena, 1), "splnena")
        preneseno = presunout_aktualizaci(self._verze_id(splnena, 1), cil)
        self.assertEqual(preneseno.cil.poradi, 4)
        self.assertEqual(preneseno.cil.stav, "splnena")
        self.assertEqual(self._povinnosti(preneseno.cil.id), [
            (row[0], preneseno.cil.id, *row[2:]) for row in pred
        ])
        self.assertEqual(self._verze(cil)[2][1], "neodeslana")

    def test_nepresunutelne_stavy_a_cile_se_odmitnou(self) -> None:
        zdroj = self._accident(number="11/2026")
        cil = self._accident(number="12/2026")
        self._zmena(zdroj, hodnota="B", duvod="Hodnota B")
        verze_id = self._verze_id(zdroj, 1)
        with self.assertRaises(VerzeZaznamuChyba) as prvotni:
            presunout_aktualizaci(self._verze_id(zdroj, 0), cil)
        self.assertEqual(str(prvotni.exception), CHYBA_PRESUN_STAV)

        self._zrusit(verze_id)
        with self.assertRaises(VerzeZaznamuChyba) as zrusena:
            presunout_aktualizaci(verze_id, cil)
        self.assertEqual(str(zrusena.exception), CHYBA_PRESUN_STAV)

        self._zmena(zdroj, hodnota="C", duvod="Hodnota C")
        druha = self._verze_id(zdroj, 2)
        presunout_aktualizaci(druha, cil)
        with self.assertRaises(VerzeZaznamuChyba) as presunuta:
            presunout_aktualizaci(druha, cil)
        self.assertEqual(str(presunuta.exception), CHYBA_PRESUN_STAV)

        dalsi = self._accident(number="13/2026")
        self._zmena(dalsi, hodnota="D", duvod="Hodnota D")
        with self.assertRaises(VerzeZaznamuChyba) as stejny:
            presunout_aktualizaci(self._verze_id(dalsi, 1), dalsi)
        self.assertEqual(str(stejny.exception), CHYBA_PRESUN_CIL)
        stary = self._accident(number="1/2025", accident_date=date(2025, 12, 31))
        with self.assertRaises(VerzeZaznamuChyba) as rezim:
            presunout_aktualizaci(self._verze_id(dalsi, 1), stary)
        self.assertEqual(str(rezim.exception), CHYBA_PRESUN_CIL)
        neodeslany = self._accident(number="14/2026", send_date="")
        with self.assertRaises(VerzeZaznamuChyba) as zapis:
            presunout_aktualizaci(self._verze_id(dalsi, 1), neodeslany)
        self.assertEqual(str(zapis.exception), CHYBA_PRESUN_CIL)

        self._zmena(cil, hodnota="E", duvod="Hodnota E")
        with self.assertRaises(VerzeZaznamuChyba) as otevrena:
            presunout_aktualizaci(self._verze_id(dalsi, 1), cil)
        self.assertEqual(str(otevrena.exception), CHYBA_PRESUN_OTEVRENA)
        self.assertEqual(self._stav(self._verze_id(dalsi, 1)), "neodeslana")

    def test_kolize_klice_kdekoliv_odmitne_cely_presun(self) -> None:
        cil = self._accident(number="15/2026")
        self._zmena(cil, hodnota="cíl", duvod="Cílová změna")
        self._zrusit(self._verze_id(cil, 1))
        zdroj = self._accident(number="16/2026")
        self._zmena(zdroj, hodnota="zdroj", duvod="Zdrojová změna")
        verze_id = self._verze_id(zdroj, 1)
        self._uloz_prilohu(verze_id, "kolize.txt")
        klic = self._duvody(verze_id)[0][4]
        self._nastav_klic(self._duvody(self._verze_id(cil, 1))[0][0], klic, aktivni=0)
        soubory = self._soubory()

        with self.assertRaises(VerzeZaznamuChyba) as kolize:
            presunout_aktualizaci(verze_id, cil)
        self.assertEqual(str(kolize.exception), CHYBA_PRESUN_KLIC)
        self.assertEqual(self._stav(verze_id), "neodeslana")
        self.assertEqual([row[0] for row in self._verze(cil)], [0, 1])
        self.assertEqual(self._duvody(verze_id)[0][1], verze_id)
        self.assertEqual(self._soubory(), soubory)
        self.assertEqual(self._kotvy(zdroj)[0][6], "otevrena")

    def test_prilohy_se_presunou_a_mazani_po_commitu_presun_nerusi(self) -> None:
        zdroj = self._accident(number="17/2026")
        cil = self._accident(number="18/2026")
        self._zmena(zdroj, hodnota="B", duvod="Hodnota B")
        verze_id = self._verze_id(zdroj, 1)
        self._uloz_prilohu(verze_id, "doklad.txt")
        self._uloz_prilohu(verze_id, "druhy.txt")
        attachment_service.add_file("accident", zdroj, str(self._soubor("uraz.txt")))
        puvodni = prilohy_aktualizace(verze_id)
        self.assertEqual(len(puvodni), 2)

        vysledek = presunout_aktualizaci(verze_id, cil)

        prenesene = prilohy_aktualizace(vysledek.cil.id)
        self.assertEqual([row.filename for row in prenesene], ["doklad.txt", "druhy.txt"])
        self.assertEqual(prilohy_aktualizace(verze_id), [])
        self.assertEqual(
            [row.filename for row in attachment_service.get_for_entity("accident", zdroj)],
            ["uraz.txt"],
        )
        for row in prenesene:
            self.assertEqual(row.entity_id, vysledek.cil.id)
            self.assertTrue(attachment_service.resolve_path(row).is_file())
            self.assertEqual(
                attachment_service.resolve_path(row).read_text(encoding="utf-8"),
                row.filename,
            )
        self.assertEqual(vysledek.varovani_priloh, ())

        druhy = self._accident(number="19/2026")
        treti = self._accident(number="20/2026")
        self._zmena(druhy, hodnota="C", duvod="Hodnota C")
        self._uloz_prilohu(self._verze_id(druhy, 1), "zustane.txt")
        with patch(
            "moduly.kniha_urazu.sluzby.accident_record_attachments."
            "attachment_service._release_unreferenced_internal_copy",
            side_effect=OSError("smazání odmítnuto"),
        ):
            s_varovanim = presunout_aktualizaci(self._verze_id(druhy, 1), treti)
        self.assertEqual(s_varovanim.varovani_priloh, (VAROVANI_PUVODNI_PRILOHA,))
        self.assertEqual(s_varovanim.cil.stav, "neodeslana")
        soubor = prilohy_aktualizace(s_varovanim.cil.id)[0]
        self.assertEqual(soubor.entity_id, s_varovanim.cil.id)
        self.assertTrue(attachment_service.resolve_path(soubor).is_file())

    def test_chybejici_priloha_a_chyba_po_kopii_vrati_puvodni_stav(self) -> None:
        zdroj = self._accident(number="21/2026")
        cil = self._accident(number="22/2026")
        self._zmena(zdroj, hodnota="B", duvod="Hodnota B")
        verze_id = self._verze_id(zdroj, 1)
        self._uloz_prilohu(verze_id, "chybi.txt")
        ulozena = prilohy_aktualizace(verze_id)[0]
        attachment_service.resolve_path(ulozena).unlink()
        with self.assertRaises(VerzeZaznamuChyba) as chybi:
            presunout_aktualizaci(verze_id, cil)
        self.assertEqual(str(chybi.exception), CHYBA_PRESUN_PRILOHA)
        self.assertEqual(self._stav(verze_id), "neodeslana")
        self.assertEqual(self._verze(cil), [])

        attachment_service.resolve_path(ulozena).write_text("chybi.txt", encoding="utf-8")
        self._uloz_prilohu(verze_id, "kopie.txt")
        pred = self._soubory()
        with patch("sqlalchemy.orm.Session.commit", side_effect=RuntimeError("commit")):
            with self.assertRaises(RuntimeError):
                presunout_aktualizaci(verze_id, cil)
        self.assertEqual(self._stav(verze_id), "neodeslana")
        self.assertEqual(self._duvody(verze_id)[0][1], verze_id)
        self.assertEqual(self._verze(cil), [])
        self.assertEqual(self._soubory(), pred)
        self.assertEqual(
            [row.filename for row in prilohy_aktualizace(verze_id)],
            ["chybi.txt", "kopie.txt"],
        )

    def test_nabidka_cilu_obsahuje_jen_zpusobile(self) -> None:
        zdroj = self._accident(number="30/2026")
        cil = self._accident(number="31/2026")
        self._accident(number="1/2025", accident_date=date(2025, 12, 31))
        self._accident(number="32/2026", send_date="")
        obsazeny = self._accident(number="33/2026")
        self._zmena(zdroj, hodnota="B", duvod="Hodnota B")
        self._zmena(obsazeny, hodnota="X", duvod="Jiná změna")

        nabidka = cile_presunu(self._verze_id(zdroj, 1))

        self.assertEqual([item.accident_id for item in nabidka], [cil])
        self.assertEqual(nabidka[0].cislo, "31/2026")
        self.assertEqual(nabidka[0].jmeno, "Jan Novák")
        self.assertEqual(nabidka[0].nove_poradi, 1)
        self._nastav_stav(self._verze_id(zdroj, 1), "odeslana")
        po_odeslani = cile_presunu(self._verze_id(zdroj, 1))
        self.assertEqual([item.accident_id for item in po_odeslani], [cil, obsazeny])
        self.assertEqual(po_odeslani[1].nove_poradi, 2)

    def test_aktivace_ceka_na_migraci_a_prilohy_zustavaji_u_verze(self) -> None:
        from core.dashboard.attention_service import get_attention_items
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        seznam = inspect.getsource(get_attention_items)
        self.assertIn("evidence_aktualizaci_je_aktivni()", seznam)
        self.assertIn("accident_record_obligation_attention_items()", seznam)
        automatika = inspect.getsource(accident_service._automaticke_zmeny_pri_ulozeni)
        self.assertIn("return ()", automatika)
        self.assertIn("zmeny_po_ulozeni_urazu", automatika)
        import moduly.kniha_urazu.sluzby.accident_record_version_service as verze

        self.assertNotIn("presunout_prilohy_aktualizace", inspect.getsource(verze))

    def _accident(
        self,
        *,
        number: str,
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
                year=accident_date.year if accident_date is not None else 2026,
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
            return int(accident.id)

    def _zmena(self, accident_id: int, **kwargs) -> None:
        with self.session.transaction() as session:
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

    def _zrusit(self, version_id: int) -> None:
        accident_record_version_service.zrusit_aktualizaci(
            version_id,
            "Zrušeno před testem přesunu.",
        )

    def _doplnit_plneni(self, version_id: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            portal = connection.execute(
                """
                SELECT id FROM accident_record_obligations
                WHERE version_id = ? AND klic = 'aktualizace_oip_obu_portal'
                """,
                (version_id,),
            ).fetchone()[0]
            connection.execute(
                """
                UPDATE accident_record_obligations
                SET lhuta = '2026-03-04', datum = '2026-03-04', cas = '08:30',
                    zpusob = 'Portál', upresneni = 'odesláno', predano = 1, kompletni = 1
                WHERE id = ?
                """,
                (portal,),
            )
            spolecna = connection.execute(
                """
                SELECT id FROM accident_record_obligations
                WHERE version_id = ? AND klic = 'aktualizace_oo'
                """,
                (version_id,),
            ).fetchone()
            if spolecna is not None:
                connection.execute(
                    """
                    UPDATE accident_record_obligation_recipients
                    SET ovlivnuje_splneni = 1, predano = 1, kompletni = 0,
                        datum = '2026-03-06', cas = '09:00', zpusob = 'Osobně',
                        upresneni = 'předáno'
                    WHERE obligation_id = ? AND prijemce = 'odborova_organizace'
                    """,
                    (spolecna[0],),
                )
            connection.execute(
                """
                INSERT INTO accident_record_version_reasons (
                    version_id, puvod, duvod, klic_zmeny, aktivni
                ) VALUES (?, 'rucni', 'Neaktivní poznámka', '', 0)
                """,
                (version_id,),
            )
            connection.commit()
        finally:
            connection.close()

    def _uloz_prilohu(self, version_id: int, nazev: str) -> None:
        attachment_service.add_file(
            ENTITY_AKTUALIZACE_ZAZNAMU,
            version_id,
            str(self._soubor(nazev)),
        )

    def _soubor(self, nazev: str) -> Path:
        cesta = self.home / nazev
        cesta.write_text(nazev, encoding="utf-8")
        return cesta

    def _soubory(self) -> list[str]:
        return sorted(
            path.relative_to(self.prilohy).as_posix()
            for path in self.prilohy.rglob("*")
            if path.is_file()
        )

    def _query(self, sql: str, params: tuple = ()) -> list[tuple]:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def _verze(self, accident_id: int) -> list[tuple]:
        return self._query(
            """
            SELECT poradi, stav FROM accident_record_versions
            WHERE accident_id = ? ORDER BY poradi
            """,
            (accident_id,),
        )

    def _verze_id(self, accident_id: int, poradi: int) -> int:
        return int(
            self._query(
                """
                SELECT id FROM accident_record_versions
                WHERE accident_id = ? AND poradi = ?
                """,
                (accident_id, poradi),
            )[0][0]
        )

    def _stav(self, version_id: int) -> str:
        return self._query(
            "SELECT stav FROM accident_record_versions WHERE id = ?",
            (version_id,),
        )[0][0]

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

    def _nastav_klic(self, reason_id: int, klic: str, *, aktivni: int) -> None:
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                """
                UPDATE accident_record_version_reasons
                SET klic_zmeny = ?, aktivni = ? WHERE id = ?
                """,
                (klic, aktivni, reason_id),
            )
            connection.commit()
        finally:
            connection.close()

    def _snimek(self, version_id: int) -> tuple:
        return self._query(
            """
            SELECT id, accident_id, poradi, puvodni_verze_id, puvodni_accident_id,
                   puvodni_poradi, cilova_verze_id, cilovy_accident_id, cilove_poradi,
                   datum_presunu, cas_presunu
            FROM accident_record_versions WHERE id = ?
            """,
            (version_id,),
        )[0]

    def _duvody(self, version_id: int) -> list[tuple]:
        return self._query(
            """
            SELECT id, version_id, puvod, duvod, klic_zmeny, aktivni
            FROM accident_record_version_reasons
            WHERE version_id = ? ORDER BY id
            """,
            (version_id,),
        )

    def _povinnosti(self, version_id: int) -> list[tuple]:
        return self._query(
            """
            SELECT id, version_id, klic, ovlivnuje_splneni, predano, kompletni,
                   lhuta, datum, cas, zpusob, upresneni
            FROM accident_record_obligations
            WHERE version_id = ? ORDER BY klic
            """,
            (version_id,),
        )

    def _prijemci(self, version_id: int) -> list[tuple]:
        return self._query(
            """
            SELECT prijemce.id, prijemce.obligation_id, prijemce.prijemce,
                   prijemce.predano, prijemce.kompletni, prijemce.datum,
                   prijemce.cas, prijemce.zpusob, prijemce.upresneni
            FROM accident_record_obligation_recipients AS prijemce
            JOIN accident_record_obligations AS povinnost
              ON povinnost.id = prijemce.obligation_id
            WHERE povinnost.version_id = ?
            ORDER BY prijemce.id
            """,
            (version_id,),
        )

    def _kotvy(self, accident_id: int) -> list[tuple]:
        return self._query(
            """
            SELECT slot, identita, otisk_vychozi, otisk_stavajici,
                   klic_zmeny, poradi, stav
            FROM accident_record_change_identities
            WHERE accident_id = ? ORDER BY poradi, id
            """,
            (accident_id,),
        )

    def _uraz(self, accident_id: int) -> tuple:
        return self._query(
            """
            SELECT number, accident_date, dpn_od, dpn_do, druh_urazu
            FROM accidents WHERE id = ?
            """,
            (accident_id,),
        )[0]

    def _setreni(self, accident_id: int) -> str:
        return self._query(
            """
            SELECT zajisteni_dukazu_json FROM accident_investigations
            WHERE accident_id = ?
            """,
            (accident_id,),
        )[0][0]
