"""Propojení výpočetního jádra statistik s živou evidencí.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import inspect
import shutil
import sqlite3
import tempfile
import unittest
from dataclasses import fields
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    STAV_HOSPITALIZACE_NEZJISTENO,
    STAV_NASLEDKU_ANO,
    STAV_NASLEDKU_NE,
    STAV_NASLEDKU_NEZJISTENO,
)
from moduly.statistiky.jadro.druhy import (
    DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
    DRUH_S_DPN_DELSI_NEZ_3,
    DRUH_S_DPN_NEPRESAHUJICI_3,
    DRUH_SMRTELNY,
)
from moduly.statistiky.jadro.hospitalizace import spocitat_hospitalizaci
from moduly.statistiky.jadro.modely import (
    STAV_HOSPITALIZACE_ANO as JADRO_ANO,
    STAV_HOSPITALIZACE_NE as JADRO_NE,
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    Hospitalizace,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.nemoci import ObdobiDpnNemoci, STAV_ANO, STAV_NE
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA, spocitat_podle_profilu
from moduly.statistiky.jadro.vypocet import klasifikovat_pracovni_uraz, spocitat_absolutni_ukazatele

ROK = SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31))
ROZHODNY = date(2024, 12, 31)
_OSOBNI = (
    "Jan Novák",
    "12345",
    "777111222",
    "jan@example.test",
    "Ulice 1",
    "Pojišťovna",
    "Svědek",
)
_TABULKY = (
    "accidents",
    "accident_dpn_periods",
    "accident_hospitalizations",
    "accident_investigations",
    "accident_record_obligations",
    "tasks",
    "nemoci_souvisejici_s_praci",
    "nemoc_dpn_obdobi",
    "statisticke_mesicni_vstupy",
    "statisticke_profily",
    "statisticke_rocni_cile",
    "statisticke_vekove_kategorie",
    "statisticke_kategorie_delky_zamestnani",
    "statisticke_nastaveni",
)
_DELKA = (
    ("méně než 3 měsíce", 0, 3),
    ("3 až 6 měsíců", 3, 6),
    ("6 až 12 měsíců", 6, 12),
    ("1 až 3 roky", 12, 36),
    ("3 až 5 let", 36, 60),
    ("5 až 10 let", 60, 120),
    ("10 let a více", 120, None),
)
_CZ_ISCO_KOD = "7223"
_CZ_ISCO_NAZEV = "Seřizovači a obsluha obráběcích strojů (kromě dřevoobráběcích)"
_CZ_ISCO_DISPLAY = f"{_CZ_ISCO_KOD} – {_CZ_ISCO_NAZEV}"


def _radky(path: Path, table: str) -> list[tuple]:
    connection = sqlite3.connect(str(path))
    try:
        return list(connection.execute(f"SELECT * FROM {table} ORDER BY rowid"))
    finally:
        connection.close()


class ZivaEvidenceTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-ziva-"))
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
        import moduly.kniha_urazu.sluzby.accident_service as accident_module
        import moduly.statistiky.sluzby.nemoci_souvisejici as nemoci_module
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi_module
        import moduly.statistiky.sluzby.ziva_evidence as sluzba

        importlib.reload(accident_module)
        importlib.reload(nemoci_module)
        importlib.reload(zazemi_module)
        importlib.reload(sluzba)
        self.accident_service = accident_module.accident_service
        self.nemoci = nemoci_module
        self.zazemi = zazemi_module
        self.sluzba = sluzba
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            NavrhHospitalizace,
            NavrhOpakovaneDpn,
        )
        from moduly.kniha_urazu.sluzby.accident_nasledky_statistiky import ulozit_nasledky

        self.NavrhHospitalizace = NavrhHospitalizace
        self.NavrhOpakovaneDpn = NavrhOpakovaneDpn
        self.ulozit_nasledky = ulozit_nasledky

    def tearDown(self) -> None:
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
            "accident_date": date(2024, 6, 15),
            "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=ROZHODNY,
        ):
            return self.accident_service.create_accident(**data)

    def _nacti(self, accident_id: int):
        nactene = self.sluzba.nacti_urazy(ROK, rozhodny_den=ROZHODNY)
        for polozka in nactene:
            if polozka.accident_id == accident_id:
                return polozka
        self.fail("Úraz se nenačetl.")

    def test_nacteni_je_anonymni_a_doplni_statisticke_udaje(self) -> None:
        self.zazemi.ulozit_vekove_kategorie(
            (self.zazemi.KategorieRozsahu("30 až 39", 30, 39),)
        )
        self.zazemi.ulozit_kategorie_delky_zamestnani(
            tuple(self.zazemi.KategorieRozsahu(*polozka) for polozka in _DELKA)
        )
        accident = self._create(
            datum_narozeni=date(1990, 6, 16),
            den_vzniku_pravniho_vztahu=date(2023, 12, 16),
            workplace_name="Hala A",
            pracoviste="Záložní název",
            charakteristika_pracoviste="Výroba",
            okres_pracoviste="Brno-město",
            ekonomicka_cinnost_pracoviste="Strojírenství",
            uraz_pracoviste_zamestnavatele="Ano",
            druh_vykonavane_prace=_CZ_ISCO_DISPLAY,
            cz_isco_kod=_CZ_ISCO_KOD,
            cz_isco_nazev=_CZ_ISCO_NAZEV,
            pohlavi="Muž",
            vztah_k_zamestnavateli="Zaměstnanec",
            druh_zraneni="Zlomenina",
            zranena_cast_tela="Ruka",
            cinnost_pri_urazu="Obsluha",
            zdroj_urazu="Stroj",
            pricina_urazu="Uklouznutí",
            hromadny_uraz="Ne",
            dpn_od=date(2024, 6, 16),
            dpn_do=date(2024, 6, 20),
        )
        nacteny = self._nacti(accident.id)
        self.assertEqual(nacteny.uraz.datum_vzniku, date(2024, 6, 15))
        self.assertEqual(nacteny.uraz.zdroj, ZDROJ_KNIHA_URAZU)
        self.assertEqual(nacteny.vek_let, 33)
        self.assertEqual(nacteny.delka_zamestnani_mesice, 5)
        self.assertEqual(nacteny.vekova_kategorie, "30 až 39")
        self.assertEqual(nacteny.kategorie_delky_zamestnani, "3 až 6 měsíců")
        self.assertEqual(nacteny.charakteristika.pracoviste, "Hala A")
        self.assertEqual(nacteny.charakteristika.okres_pracoviste, "Brno-město")
        self.assertEqual(nacteny.charakteristika.cz_isco_kod, _CZ_ISCO_KOD)
        self.assertEqual(nacteny.charakteristika.druh_vykonavane_prace, _CZ_ISCO_DISPLAY)
        self.assertEqual(nacteny.charakteristika.statni_obcanstvi, "Česko")
        text = repr(nacteny)
        for udaj in _OSOBNI:
            self.assertNotIn(udaj, text)
        jmena = {pole.name for pole in fields(AnonymizovanyPracovniUraz)}
        self.assertTrue(
            jmena.isdisjoint(
                {
                    "jmeno_prijmeni",
                    "osobni_cislo",
                    "telefon_email",
                    "adresa_pobytu",
                    "zdravotni_pojistovna",
                    "svedci",
                }
            )
        )
        zdroj = inspect.getsource(self.sluzba)
        self.assertNotIn("date.today", zdroj)
        self.assertNotIn("session.commit", zdroj)
        self.assertNotIn("ulozit_", zdroj)

    def test_opakovana_dpn_zustane_vedle_prvotniho_intervalu(self) -> None:
        accident = self._create(
            dpn_od=date(2024, 6, 16),
            dpn_do=date(2024, 6, 20),
            opakovane_dpn=[
                self.NavrhOpakovaneDpn(None, date(2024, 8, 1), date(2024, 8, 5)),
                self.NavrhOpakovaneDpn(None, date(2024, 9, 1), None),
            ],
        )
        nacteny = self._nacti(accident.id)
        self.assertEqual(nacteny.prvotni_dpn.zahajeni, date(2024, 6, 16))
        self.assertEqual(nacteny.prvotni_dpn.ukonceni, date(2024, 6, 20))
        self.assertEqual(
            nacteny.dalsi_dpn,
            (
                self.sluzba.ObdobiEvidence(date(2024, 8, 1), date(2024, 8, 5)),
                self.sluzba.ObdobiEvidence(date(2024, 9, 1), None),
            ),
        )
        self.assertEqual(nacteny.uraz.dpn_od, date(2024, 6, 16))
        self.assertEqual(nacteny.uraz.dpn_do, date(2024, 6, 20))
        primo = klasifikovat_pracovni_uraz(
            nacteny.uraz,
            ROK,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(nacteny.klasifikace, primo)
        self.assertEqual(nacteny.uraz.dalsi_obdobi_dpn[0].zahajeni, date(2024, 8, 1))
        self.assertEqual(nacteny.klasifikace.delka_dpn_k_rozhodnemu_dni, 132)
        self.assertIsNone(nacteny.klasifikace.celkova_delka_ukoncene_dpn)
        self.assertTrue(nacteny.klasifikace.s_dpn)
        self.assertTrue(nacteny.klasifikace.dpn_delsi_nez_3_kalendarni_dny)

    def test_hospitalizace_a_nasledky_zustanou_podle_evidence(self) -> None:
        accident = self._create(
            dpn_od=date(2024, 6, 16),
            dpn_do=None,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=[
                self.NavrhHospitalizace(None, date(2024, 6, 16), date(2024, 6, 18)),
                self.NavrhHospitalizace(None, date(2024, 6, 20), None),
            ],
        )
        self.ulozit_nasledky(
            accident.id,
            accident_date=date(2024, 6, 15),
            zsu_stav=STAV_NASLEDKU_ANO,
            zsu_datum=date(2024, 10, 1),
            umrti_stav=STAV_NASLEDKU_NE,
            umrti_datum=None,
            rozhodny_den=ROZHODNY,
        )
        nacteny = self._nacti(accident.id)
        self.assertEqual(nacteny.uraz.stav_hospitalizace, JADRO_ANO)
        self.assertEqual(
            nacteny.uraz.hospitalizace,
            (
                Hospitalizace(date(2024, 6, 16), date(2024, 6, 18)),
                Hospitalizace(date(2024, 6, 20), None),
            ),
        )
        self.assertEqual(nacteny.zsu_stav, STAV_NASLEDKU_ANO)
        self.assertEqual(nacteny.zsu_datum, date(2024, 10, 1))
        self.assertEqual(nacteny.umrti_stav, STAV_NASLEDKU_NE)
        self.assertIsNone(nacteny.umrti_datum)
        primo = spocitat_hospitalizaci(
            (nacteny.uraz,),
            ROK,
            rozhodny_den=ROZHODNY,
        )
        vysledek = self.sluzba.spocitat_zivou_evidenci(
            ROK,
            rozhodny_den=ROZHODNY,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(vysledek.podle_profilu.hospitalizace, primo)

        bez = self._create(
            accident_date=date(2024, 7, 1),
            stav_hospitalizace=STAV_HOSPITALIZACE_NE,
        )
        nacteny_bez = self._nacti(bez.id)
        self.assertEqual(nacteny_bez.uraz.stav_hospitalizace, JADRO_NE)
        self.assertEqual(nacteny_bez.uraz.hospitalizace, ())

    def test_neuplne_udaje_zustanou_prazdne(self) -> None:
        accident = self._create(
            druh_urazu=DRUH_S_DPN_NEPRESAHUJICI_3,
            dpn_od=None,
            dpn_do=None,
            stav_hospitalizace=STAV_HOSPITALIZACE_NEZJISTENO,
            workplace_name="   ",
            pracoviste="",
            cz_isco_kod="",
        )
        nacteny = self._nacti(accident.id)
        self.assertIsNone(nacteny.datum_narozeni)
        self.assertIsNone(nacteny.den_vzniku_pravniho_vztahu)
        self.assertIsNone(nacteny.vek_let)
        self.assertIsNone(nacteny.delka_zamestnani_mesice)
        self.assertIsNone(nacteny.vekova_kategorie)
        self.assertIsNone(nacteny.kategorie_delky_zamestnani)
        self.assertIsNone(nacteny.uraz.stav_hospitalizace)
        self.assertIsNone(nacteny.uraz.bez_pracovni_neschopnosti)
        self.assertIsNone(nacteny.charakteristika.pracoviste)
        self.assertIsNone(nacteny.charakteristika.cz_isco_kod)
        self.assertEqual(nacteny.zsu_stav, STAV_NASLEDKU_NEZJISTENO)
        self.assertEqual(nacteny.umrti_stav, STAV_NASLEDKU_NEZJISTENO)
        self.assertTrue(nacteny.klasifikace.bez_dpn)
        self.assertFalse(nacteny.klasifikace.s_dpn)

        bez_pn = self._create(
            accident_date=date(2024, 7, 2),
            druh_urazu=DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
        )
        nacteny_bez = self._nacti(bez_pn.id)
        self.assertIs(nacteny_bez.uraz.bez_pracovni_neschopnosti, True)
        self.assertTrue(nacteny_bez.klasifikace.bez_dpn)

        smrt = self._create(
            accident_date=date(2024, 7, 3),
            druh_urazu=DRUH_SMRTELNY,
        )
        nacteny_smrt = self._nacti(smrt.id)
        self.assertEqual(nacteny_smrt.umrti_stav, STAV_NASLEDKU_ANO)
        self.assertTrue(nacteny_smrt.klasifikace.smrtelny)

    def test_hranice_a_rozhodny_den_ridí_klasifikaci(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2024, 6, 1))
        starsi = self._create(
            accident_date=date(2024, 5, 31),
            druh_urazu=DRUH_S_DPN_NEPRESAHUJICI_3,
        )
        zivy = self._create(
            accident_date=date(2024, 6, 1),
            druh_urazu=DRUH_S_DPN_NEPRESAHUJICI_3,
        )
        probihajici = self._create(
            accident_date=date(2024, 6, 10),
            dpn_od=date(2024, 6, 11),
            dpn_do=None,
        )
        nacteny_starsi = self._nacti(starsi.id)
        nacteny_zivy = self._nacti(zivy.id)
        nacteny_probihajici = self.sluzba.nacti_urazy(
            ROK,
            rozhodny_den=date(2024, 6, 12),
        )
        podle_id = {polozka.accident_id: polozka for polozka in nacteny_probihajici}
        self.assertEqual(nacteny_starsi.uraz.zdroj, ZDROJ_HISTORICKY)
        self.assertFalse(nacteny_starsi.klasifikace.bez_dpn)
        self.assertEqual(nacteny_zivy.uraz.zdroj, ZDROJ_KNIHA_URAZU)
        self.assertTrue(nacteny_zivy.klasifikace.bez_dpn)
        self.assertEqual(
            podle_id[probihajici.id].klasifikace.delka_dpn_k_rozhodnemu_dni,
            2,
        )
        pozdeji = {
            polozka.accident_id: polozka
            for polozka in self.sluzba.nacti_urazy(ROK, rozhodny_den=ROZHODNY)
        }
        self.assertGreater(
            pozdeji[probihajici.id].klasifikace.delka_dpn_k_rozhodnemu_dni,
            2,
        )

    def test_podklady_a_vypocet_pouziji_existujici_sluzby(self) -> None:
        accident = self._create(
            dpn_od=date(2024, 6, 16),
            dpn_do=date(2024, 6, 20),
        )
        self.zazemi.ulozit_mesicni_vstup(
            2024,
            6,
            prumerny_pocet_zamestnancu=Decimal("10"),
            odpracovane_hodiny=1600,
        )
        self.zazemi.ulozit_rocni_cil(2024, pocet_celkem=0, ltifr=Decimal("1.5"))
        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2024, 6, 15),
            rozhodny_den=ROZHODNY,
            dpn_stav=STAV_ANO,
            zsu_stav=STAV_NE,
            umrti_stav=STAV_NE,
            obdobi_dpn=(ObdobiDpnNemoci(date(2024, 6, 10), date(2024, 6, 12)),),
        )
        podklady = self.sluzba.nacti_podklady(ROK, rozhodny_den=ROZHODNY)
        self.assertEqual(len(podklady.mesicni_vstupy), 1)
        self.assertEqual(podklady.mesicni_vstupy[0].mesic, 6)
        self.assertEqual(podklady.mesicni_vstupy[0].odpracovane_hodiny, 1600)
        self.assertEqual(
            tuple(profil.identifikator for profil in podklady.profily),
            (STANDARDNI_STATISTIKA.identifikator,),
        )
        self.assertEqual(len(podklady.rocni_cile), 1)
        self.assertEqual(podklady.rocni_cile[0].pocet_celkem, 0)
        self.assertIsNone(podklady.rocni_cile[0].pocet_s_dpn)
        self.assertEqual(podklady.rocni_cile[0].ltifr, Decimal("1.5"))
        self.assertIsNone(podklady.hranice_zive_evidence)
        self.assertEqual(len(podklady.nemoci), 1)
        self.assertEqual(podklady.nemoci[0].nemoc.dpn_stav, STAV_ANO)

        profil = self.zazemi.nacti_profil(STANDARDNI_STATISTIKA.identifikator)
        vysledek = self.sluzba.spocitat_zivou_evidenci(
            ROK,
            rozhodny_den=ROZHODNY,
            profil=profil,
        )
        urazy = tuple(polozka.uraz for polozka in podklady.urazy)
        primo = spocitat_podle_profilu(
            urazy,
            ROK,
            podklady.mesicni_vstupy,
            rozhodny_den=ROZHODNY,
            profil=profil,
        )
        self.assertEqual(vysledek.podle_profilu, primo)
        self.assertEqual(
            vysledek.podle_profilu.zakladni.absolutni,
            spocitat_absolutni_ukazatele(urazy, ROK, rozhodny_den=ROZHODNY),
        )
        self.assertEqual(
            vysledek.nemoci,
            self.nemoci.spocitat_evidenci(ROK, rozhodny_den=ROZHODNY),
        )
        self.assertEqual(vysledek.podle_profilu.zakladni.absolutni.celkem, 1)
        self.assertEqual(accident.id, podklady.urazy[0].accident_id)

        unor = SledovaneObdobi(date(2024, 2, 1), date(2024, 2, 29))
        chybejici = self.sluzba.spocitat_zivou_evidenci(
            unor,
            rozhodny_den=ROZHODNY,
            profil=profil,
        )
        self.assertIsNone(chybejici.podle_profilu.ltifr.hodnota)
        self.assertFalse(chybejici.podle_profilu.ltifr.dostupny)

    def test_zsu_a_umrti_se_priradi_podle_sveho_data(self) -> None:
        accident = self._create(
            accident_date=date(2023, 11, 1),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            dpn_od=date(2023, 11, 2),
            dpn_do=date(2023, 11, 12),
        )
        self.ulozit_nasledky(
            accident.id,
            accident_date=date(2023, 11, 1),
            zsu_stav=STAV_NASLEDKU_ANO,
            zsu_datum=date(2024, 2, 10),
            umrti_stav=STAV_NASLEDKU_ANO,
            umrti_datum=date(2025, 1, 15),
            rozhodny_den=date(2025, 12, 31),
        )
        rok_urazu = self.sluzba.spocitat_zivou_evidenci(
            SledovaneObdobi(date(2023, 1, 1), date(2023, 12, 31)),
            rozhodny_den=date(2025, 12, 31),
            profil=STANDARDNI_STATISTIKA,
        )
        rok_zsu = self.sluzba.spocitat_zivou_evidenci(
            SledovaneObdobi(date(2024, 1, 1), date(2024, 12, 31)),
            rozhodny_den=date(2025, 12, 31),
            profil=STANDARDNI_STATISTIKA,
        )
        rok_umrti = self.sluzba.spocitat_zivou_evidenci(
            SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31)),
            rozhodny_den=date(2025, 12, 31),
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(rok_urazu.nasledky.pocet_zsu.hodnota, 0)
        self.assertEqual(rok_urazu.nasledky.pocet_umrti.hodnota, 0)
        self.assertEqual(rok_zsu.nasledky.pocet_zsu.hodnota, 1)
        self.assertEqual(rok_zsu.nasledky.pocet_umrti.hodnota, 0)
        self.assertEqual(rok_umrti.nasledky.pocet_umrti.hodnota, 1)
        self.assertEqual(rok_umrti.nasledky.pocet_zsu.hodnota, 0)
        self.assertEqual(rok_urazu.podle_profilu.zakladni.absolutni.celkem, 1)
        self.assertEqual(rok_zsu.podle_profilu.zakladni.absolutni.celkem, 0)

    def test_nacteni_a_vypocet_zdroj_nemeni(self) -> None:
        accident = self._create(
            dpn_od=date(2024, 6, 16),
            dpn_do=date(2024, 6, 20),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[
                self.NavrhOpakovaneDpn(None, date(2024, 8, 1), date(2024, 8, 3)),
            ],
            hospitalizace=[
                self.NavrhHospitalizace(None, date(2024, 6, 17), date(2024, 6, 19)),
            ],
        )
        self.ulozit_nasledky(
            accident.id,
            accident_date=date(2024, 6, 15),
            zsu_stav=STAV_NASLEDKU_NE,
            zsu_datum=None,
            umrti_stav=STAV_NASLEDKU_NEZJISTENO,
            umrti_datum=None,
            rozhodny_den=ROZHODNY,
        )
        pred = {table: _radky(self.database, table) for table in _TABULKY}
        self.sluzba.nacti_podklady(ROK, rozhodny_den=ROZHODNY)
        self.sluzba.spocitat_zivou_evidenci(
            ROK,
            rozhodny_den=ROZHODNY,
            profil=STANDARDNI_STATISTIKA,
        )
        po = {table: _radky(self.database, table) for table in _TABULKY}
        self.assertEqual(pred, po)
        self.assertEqual(pred["accidents"][0][0], accident.id)
