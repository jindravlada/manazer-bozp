"""Snímek evidence, hromadné načtení a cache statistických vyhodnocení.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Metodiku ukazatelů nemění.
"""

from __future__ import annotations

import importlib
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import event

from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
KIND_NAD_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
ROK_2018 = SledovaneObdobi(date(2018, 1, 1), date(2018, 12, 31))
LEDEN_2018 = SledovaneObdobi(date(2018, 1, 1), date(2018, 1, 31))
ROZHODNY = date(2019, 1, 2)


class SnimekVykonTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-snimek-"))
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
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.kniha_urazu.sluzby.accident_service as accident_module
        import moduly.statistiky.sluzby.casove_analyzy as casove
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.prehled as prehled
        import moduly.statistiky.sluzby.snimek_evidence as snimek
        import moduly.statistiky.sluzby.spolecne_vyhodnoceni as sluzba
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.sluzby.ziva_evidence as ziva

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(ziva)
        importlib.reload(snimek)
        importlib.reload(sluzba)
        importlib.reload(prehled)
        importlib.reload(casove)
        self.accident_module = accident_module
        self.accident_service = accident_module.accident_service
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            NavrhHospitalizace,
            NavrhOpakovaneDpn,
        )

        self.NavrhHospitalizace = NavrhHospitalizace
        self.NavrhOpakovaneDpn = NavrhOpakovaneDpn
        self.historicka = historicka
        self.zazemi = zazemi
        self.ziva = ziva
        self.snimek = snimek
        self.sluzba = sluzba
        self.prehled = prehled
        self.casove = casove
        self.sql = 0

        def _pocitat(conn, cursor, statement, parameters, context, executemany):
            self.sql += 1

        self._sql_listener = _pocitat
        event.listen(session_module.engine, "before_cursor_execute", self._sql_listener)

    def tearDown(self) -> None:
        event.remove(self.session.engine, "before_cursor_execute", self._sql_listener)
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": "12345",
            "telefon_email": "777111222 jan@example.test",
            "adresa_pobytu": "Ulice 1",
            "zdravotni_pojistovna": "Pojišťovna",
            "svedci": "Svědek",
            "accident_date": date(2018, 6, 15),
            "druh_urazu": KIND_NAD_3,
            "dpn_od": date(2018, 6, 16),
            "dpn_do": date(2018, 6, 20),
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=ROZHODNY,
        ):
            return self.accident_service.create_accident(**data)

    def _pripravit(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2019, 1, 1))
        self._create(
            stav_hospitalizace="Ano",
            opakovane_dpn=[
                self.NavrhOpakovaneDpn(None, date(2018, 8, 1), date(2018, 8, 5)),
            ],
            hospitalizace=[
                self.NavrhHospitalizace(None, date(2018, 6, 17), date(2018, 6, 18)),
            ],
        )
        davka = self.historicka.zalozit_davku("snimek")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            mesic_vzniku=3,
            datum_vzniku=date(2018, 3, 4),
            dpn_stav="Ano",
            dpn_od=date(2018, 3, 5),
            dpn_do=date(2018, 3, 12),
            dalsi_obdobi_dpn=(
                self.historicka.ObdobiHistorickeDpn(date(2018, 4, 1), date(2018, 4, 3)),
            ),
            stav_hospitalizace="Ano",
            hospitalizace=(
                self.historicka.ObdobiHistorickeHospitalizace(
                    date(2018, 3, 6), date(2018, 3, 8)
                ),
            ),
        )
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2018,
            mesic_vzniku=7,
            dpn_stav="Ne",
            znama_delka_dpn=0,
        )

    def test_hromadne_nacteni_zachova_podrizene_zaznamy(self) -> None:
        self._pripravit()
        self.sql = 0
        zive = self.ziva.nacti_urazy(ROK_2018, rozhodny_den=ROZHODNY)
        historicke = self.historicka.nacti_historicke_urazy()
        self.assertEqual(len(zive), 1)
        self.assertEqual(
            zive[0].dalsi_dpn,
            (self.ziva.ObdobiEvidence(date(2018, 8, 1), date(2018, 8, 5)),),
        )
        self.assertEqual(len(zive[0].uraz.hospitalizace), 1)
        self.assertEqual(zive[0].uraz.hospitalizace[0].zahajeni, date(2018, 6, 17))
        podle_mesice = {uraz.mesic_vzniku: uraz for uraz in historicke}
        self.assertEqual(
            podle_mesice[3].dalsi_obdobi_dpn,
            (self.historicka.ObdobiHistorickeDpn(date(2018, 4, 1), date(2018, 4, 3)),),
        )
        self.assertEqual(
            podle_mesice[3].hospitalizace,
            (
                self.historicka.ObdobiHistorickeHospitalizace(
                    date(2018, 3, 6), date(2018, 3, 8)
                ),
            ),
        )
        self.assertEqual(podle_mesice[7].dalsi_obdobi_dpn, ())
        self.assertLessEqual(self.sql, 20)

    def test_cache_plati_jen_pro_aktualni_snimek(self) -> None:
        self._pripravit()
        with self.snimek.otevrit_snimek_evidence() as snimek:
            prvni = self.sluzba.spocitat_spolecne_vyhodnoceni(
                ROK_2018,
                rozhodny_den=ROZHODNY,
                rezim=self.sluzba.REZIM_SPOLECNA,
                profil=STANDARDNI_STATISTIKA,
            )
            druhy = self.sluzba.spocitat_spolecne_vyhodnoceni(
                ROK_2018,
                rozhodny_den=ROZHODNY,
                rezim=self.sluzba.REZIM_SPOLECNA,
                profil=STANDARDNI_STATISTIKA,
            )
            self.assertIs(prvni, druhy)
            self.assertEqual(len(snimek.vyhodnoceni), 1)
            jiny = self.sluzba.spocitat_spolecne_vyhodnoceni(
                LEDEN_2018,
                rozhodny_den=ROZHODNY,
                rezim=self.sluzba.REZIM_SPOLECNA,
                profil=STANDARDNI_STATISTIKA,
            )
            self.assertIsNot(prvni, jiny)
            self.assertEqual(len(snimek.vyhodnoceni), 2)
        self.assertIsNone(self.snimek.aktualni_snimek())
        treti = self.sluzba.spocitat_spolecne_vyhodnoceni(
            ROK_2018,
            rozhodny_den=ROZHODNY,
            rezim=self.sluzba.REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertIsNot(prvni, treti)
        self.assertEqual(
            prvni.podle_profilu.zakladni.absolutni.celkem,
            treti.podle_profilu.zakladni.absolutni.celkem,
        )

    def test_po_zmene_dat_cache_nevrati_zastaraly_vysledek(self) -> None:
        self._pripravit()
        prvni = self.sluzba.spocitat_spolecne_vyhodnoceni(
            ROK_2018,
            rozhodny_den=ROZHODNY,
            rezim=self.sluzba.REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self._create(accident_date=date(2018, 9, 1), osobni_cislo="999")
        druhy = self.sluzba.spocitat_spolecne_vyhodnoceni(
            ROK_2018,
            rozhodny_den=ROZHODNY,
            rezim=self.sluzba.REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(
            druhy.podle_profilu.zakladni.absolutni.celkem,
            prvni.podle_profilu.zakladni.absolutni.celkem + 1,
        )

    def test_souhrn_sdili_snimek_a_zachova_metodiku(self) -> None:
        self._pripravit()
        vyhodnoceni = self.sluzba.spocitat_spolecne_vyhodnoceni(
            ROK_2018,
            rozhodny_den=ROZHODNY,
            rezim=self.sluzba.REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.sql = 0
        prehled = self.prehled.sestavit_souhrnny_prehled(
            ROK_2018,
            rozhodny_den=ROZHODNY,
            rezim=self.sluzba.REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        sql_souhrn = self.sql
        analyza = self.casove.sestavit_casovou_analyzu(
            ROK_2018,
            rozhodny_den=ROZHODNY,
            rezim=self.sluzba.REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=self.casove.CLENENI_MESICNI,
            ukazatel=self.casove.UKAZATEL_CELKEM,
            zobrazeni=self.casove.ZOBRAZENI_VYVOJ,
        )
        karty = {karta.nazev: karta for karta in prehled.karty}
        self.assertEqual(
            karty["Pracovní úrazy celkem"].hodnota,
            str(vyhodnoceni.podle_profilu.zakladni.absolutni.celkem),
        )
        self.assertEqual(karty["Pracovní úrazy celkem"].stav, "uplny")
        self.assertEqual(len(prehled.vyvoj_urazu), 12)
        self.assertEqual(len(analyza.rady[0].body), 12)
        self.assertEqual(
            prehled.vyvoj_urazu[2].hodnota,
            analyza.rady[0].body[2].hodnota,
        )
        self.assertLess(sql_souhrn, 80)
        self.assertIsNone(self.snimek.aktualni_snimek())
