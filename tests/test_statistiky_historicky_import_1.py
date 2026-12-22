"""Import historické evidence pracovních úrazů.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import inspect
import json
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

_OSOBNI = (
    "jmeno",
    "jmeno_prijmeni",
    "osobni_cislo",
    "datum_narozeni",
    "telefon",
    "email",
)


def _pocet(path: Path, table: str) -> int:
    connection = sqlite3.connect(str(path))
    try:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        connection.close()


class HistorickyImportTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="historicky-import-"))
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
        import moduly.statistiky.sluzby.historicka_evidence as evidence
        import moduly.statistiky.sluzby.historicky_import as sluzba

        importlib.reload(evidence)
        importlib.reload(sluzba)
        self.evidence = evidence
        self.sluzba = sluzba
        self.vzor = (
            Path(__file__).resolve().parents[1]
            / "moduly"
            / "statistiky"
            / "import"
            / "priklad_historicke_urazy_v1.json"
        )

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_schema_vzor_a_balicek_jsou_bez_osobnich_udaju(self) -> None:
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "moduly"
                / "statistiky"
                / "import"
                / "historicke_urazy_v1.schema.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(schema["properties"]["verze"]["const"], "1.0")
        self.assertIn("cas_urazu", schema["$defs"]["uraz"]["properties"])
        self.assertIn("misto_urazu", schema["$defs"]["uraz"]["properties"])
        self.assertNotIn("cas_urazu", schema["$defs"]["uraz"]["required"])
        self.assertNotIn("misto_urazu", schema["$defs"]["uraz"]["required"])
        vzor = json.loads(self.vzor.read_text(encoding="utf-8"))
        self.assertEqual(vzor["format"], "manazer-bozp-historicke-urazy")
        self.assertIsNone(vzor["urazy"][0].get("datum_vzniku"))
        self.assertEqual(vzor["urazy"][0]["cas_urazu"], "08:30")
        self.assertEqual(vzor["urazy"][0]["misto_urazu"], "sklad materiálu")
        self.assertNotEqual(vzor["urazy"][0]["misto_urazu"], vzor["urazy"][0]["pracoviste"])
        self.assertIsNone(vzor["urazy"][1].get("cas_urazu"))
        self.assertIsNone(vzor["urazy"][1].get("misto_urazu"))
        self.assertIsNone(vzor["souhrny"][0]["pocet_s_dpn"])
        self.assertEqual(vzor["souhrny"][0]["pocet_celkem"], 0)
        balik = self.home / "balik.zip"
        self.sluzba.vytvorit_importni_balicek(balik)
        with zipfile.ZipFile(balik) as archive:
            jmena = set(archive.namelist())
            self.assertIn("schema/historicke_urazy_v1.schema.json", jmena)
            self.assertIn("priklady/priklad_historicke_urazy_v1.json", jmena)
            self.assertIn("instrukce/priprava_dat.md", jmena)
            self.assertIn("instrukce/prevod_excel_externi_ai.md", jmena)
            self.assertIn("ciselniky/aktualni_ciselniky.json", jmena)
            self.assertIn("organizace/struktura.json", jmena)
            text = "\n".join(
                archive.read(jmeno).decode("utf-8")
                for jmeno in jmena
                if jmeno.endswith((".json", ".md"))
            )
        for nazev in _OSOBNI:
            self.assertNotIn(f'"{nazev}"', text)
        self.assertIn("externí AI", text)
        self.assertIn("Nepoužívá umělou", text)
        zdroj = inspect.getsource(self.sluzba)
        self.assertNotIn("openai", zdroj.casefold())
        self.assertNotIn("urllib", zdroj)
        self.assertNotIn("requests", zdroj)
        self.assertNotIn("PySide", zdroj)

    def test_nahled_nezapisuje_a_import_je_atomicky(self) -> None:
        nahled = self.sluzba.nahled_importu(self.vzor)
        self.assertTrue(nahled.platny)
        self.assertEqual(nahled.pocet_urazu, 3)
        self.assertEqual(nahled.pocet_souhrnu, 1)
        self.assertEqual(nahled.pocet_vstupu, 1)
        self.assertTrue(nahled.upozorneni)
        self.assertEqual(_pocet(self.database, "historicke_importni_davky"), 0)
        self.assertEqual(_pocet(self.database, "historicke_pracovni_urazy"), 0)

        spatny = json.loads(self.vzor.read_text(encoding="utf-8"))
        spatny["urazy"].append({"rok_vzniku": 2015, "datum_vzniku": "12.4.2015"})
        nahled_spatny = self.sluzba.nahled_importu(spatny)
        self.assertFalse(nahled_spatny.platny)
        self.assertTrue(nahled_spatny.chyby)
        with self.assertRaises(self.sluzba.HistorickyImportChyba):
            self.sluzba.importovat_historicka_data(spatny)
        self.assertEqual(_pocet(self.database, "historicke_importni_davky"), 0)
        self.assertEqual(_pocet(self.database, "historicke_pracovni_urazy"), 0)

        davka = self.sluzba.importovat_historicka_data(self.vzor)
        urazy = self.evidence.nacti_historicke_urazy(davka)
        self.assertEqual(len(urazy), 3)
        jen_rok = [polozka for polozka in urazy if polozka.rok_vzniku == 2018 and polozka.mesic_vzniku is None][0]
        self.assertIsNone(jen_rok.datum_vzniku)
        self.assertIsNone(jen_rok.mesic_vzniku)
        self.assertEqual(jen_rok.zdroj_urazu, "12")
        self.assertEqual(jen_rok.klasifikace_zdroju, "starší číselník zdrojů")
        self.assertEqual(jen_rok.dpn_delsi_nez_3, "Ano")
        self.assertEqual(jen_rok.cas_urazu, "08:30")
        self.assertEqual(jen_rok.misto_urazu, "sklad materiálu")
        self.assertEqual(jen_rok.pracoviste, "Hala A")
        self.assertEqual(jen_rok.charakteristika_pracoviste, "výrobní hala")
        bez_delky = [
            polozka
            for polozka in urazy
            if polozka.rok_vzniku == 2018 and polozka.mesic_vzniku == 6
        ][0]
        self.assertEqual(bez_delky.dpn_stav, "Ano")
        self.assertEqual(bez_delky.dpn_delsi_nez_3, "Ano")
        self.assertIsNone(bez_delky.znama_delka_dpn)
        self.assertIsNone(bez_delky.cas_urazu)
        self.assertIsNone(bez_delky.misto_urazu)
        souhrn = self.evidence.nacti_souhrnne_udaje(davka)[0]
        self.assertEqual(souhrn.pocet_celkem, 0)
        self.assertIsNone(souhrn.pocet_s_dpn)
        vstup = self.evidence.nacti_historicke_vstupy(davka)[0]
        self.assertEqual(vstup.odpracovane_hodiny, 0)
        self.assertEqual(_pocet(self.database, "accidents"), 0)

        opakovany = self.sluzba.nahled_importu(self.vzor)
        self.assertFalse(opakovany.platny)
        self.assertTrue(
            any(polozka.zprava == self.evidence.CHYBA_OPAKOVANY for polozka in opakovany.chyby)
        )
        with self.assertRaises(self.sluzba.HistorickyImportChyba):
            self.sluzba.importovat_historicka_data(self.vzor)
        self.assertEqual(_pocet(self.database, "historicke_importni_davky"), 1)
        self.assertEqual(_pocet(self.database, "historicke_pracovni_urazy"), 3)

    def test_neplatna_data_se_neopravuji_a_osobni_udaj_se_odmitne(self) -> None:
        data = {
            "format": "manazer-bozp-historicke-urazy",
            "verze": "1.0",
            "davka": {"oznaceni": "kontrola"},
            "urazy": [
                {
                    "rok_vzniku": "2018",
                    "znama_delka_dpn": "",
                    "jmeno_prijmeni": "Jan Novák",
                }
            ],
        }
        nahled = self.sluzba.nahled_importu(data)
        self.assertFalse(nahled.platny)
        zpravy = " ".join(polozka.zprava for polozka in nahled.chyby)
        self.assertIn("osobní", zpravy)
        self.assertTrue(any(polozka.umisteni.endswith("rok_vzniku") for polozka in nahled.chyby))
        with self.assertRaises(self.sluzba.HistorickyImportChyba):
            self.sluzba.importovat_historicka_data(data)
        self.assertEqual(_pocet(self.database, "historicke_pracovni_urazy"), 0)

        prekryv = {
            "format": "manazer-bozp-historicke-urazy",
            "verze": "1.0",
            "davka": {"oznaceni": "překryv"},
            "urazy": [{"rok_vzniku": 2014}],
            "souhrny": [{"rok": 2014, "pocet_celkem": 2}],
        }
        nahled_prekryv = self.sluzba.nahled_importu(prekryv)
        self.assertFalse(nahled_prekryv.platny)
        self.assertEqual(_pocet(self.database, "historicke_souhrnne_udaje"), 0)

    def test_starsi_json_bez_priznaku_zustane_nezjisteny_a_rozpor_se_odmitne(self) -> None:
        starsi = {
            "format": "manazer-bozp-historicke-urazy",
            "verze": "1.0",
            "davka": {"oznaceni": "bez příznaku"},
            "urazy": [{"rok_vzniku": 2018, "dpn_stav": "Ano"}],
        }
        nahled = self.sluzba.nahled_importu(starsi)
        self.assertTrue(nahled.platny)
        davka = self.sluzba.importovat_historicka_data(starsi)
        ulozeny = self.evidence.nacti_historicke_urazy(davka)[0]
        self.assertEqual(ulozeny.dpn_stav, "Ano")
        self.assertEqual(ulozeny.dpn_delsi_nez_3, "Nezjištěno")
        self.assertIsNone(ulozeny.znama_delka_dpn)

        rozpor = {
            "format": "manazer-bozp-historicke-urazy",
            "verze": "1.0",
            "davka": {"oznaceni": "rozpor"},
            "urazy": [
                {
                    "rok_vzniku": 2017,
                    "dpn_stav": "Ano",
                    "dpn_delsi_nez_3": "Ano",
                    "znama_delka_dpn": 3,
                }
            ],
        }
        nahled_rozpor = self.sluzba.nahled_importu(rozpor)
        self.assertFalse(nahled_rozpor.platny)
        self.assertTrue(
            any(
                polozka.zprava == self.evidence.CHYBA_DPN_NAD3_DELKA
                for polozka in nahled_rozpor.chyby
            )
        )
        with self.assertRaises(self.sluzba.HistorickyImportChyba):
            self.sluzba.importovat_historicka_data(rozpor)
        self.assertEqual(_pocet(self.database, "historicke_importni_davky"), 1)

    def test_cas_a_misto_zustanou_oddelene_a_starsi_soubor_zustane_platny(self) -> None:
        starsi = {
            "format": "manazer-bozp-historicke-urazy",
            "verze": "1.0",
            "davka": {"oznaceni": "bez času a místa"},
            "urazy": [
                {
                    "rok_vzniku": 2018,
                    "pracoviste": "Hala A",
                    "charakteristika_pracoviste": "výrobní hala",
                    "doba_od_zacatku_smeny": "13:00",
                }
            ],
        }
        nahled = self.sluzba.nahled_importu(starsi)
        self.assertTrue(nahled.platny)
        davka = self.sluzba.importovat_historicka_data(starsi)
        ulozeny = self.evidence.nacti_historicke_urazy(davka)[0]
        self.assertIsNone(ulozeny.cas_urazu)
        self.assertIsNone(ulozeny.misto_urazu)
        self.assertEqual(ulozeny.pracoviste, "Hala A")
        self.assertEqual(ulozeny.charakteristika_pracoviste, "výrobní hala")
        self.assertEqual(ulozeny.doba_od_zacatku_smeny, "13:00")

        platny = {
            "format": "manazer-bozp-historicke-urazy",
            "verze": "1.0",
            "davka": {"oznaceni": "s časem a místem"},
            "urazy": [
                {
                    "rok_vzniku": 2017,
                    "cas_urazu": "23:59",
                    "misto_urazu": "rampa",
                    "pracoviste": "Hala B",
                    "doba_od_zacatku_smeny": "13:00",
                }
            ],
        }
        nahled_platny = self.sluzba.nahled_importu(platny)
        self.assertTrue(nahled_platny.platny)
        davka_platna = self.sluzba.importovat_historicka_data(platny)
        ulozeny_platny = self.evidence.nacti_historicke_urazy(davka_platna)[0]
        self.assertEqual(ulozeny_platny.cas_urazu, "23:59")
        self.assertEqual(ulozeny_platny.misto_urazu, "rampa")
        self.assertEqual(ulozeny_platny.doba_od_zacatku_smeny, "13:00")

        for neplatny_cas in ("8:30", "24:00", "23:60"):
            spatny = {
                "format": "manazer-bozp-historicke-urazy",
                "verze": "1.0",
                "davka": {"oznaceni": f"špatný čas {neplatny_cas}"},
                "urazy": [{"rok_vzniku": 2016, "cas_urazu": neplatny_cas}],
            }
            nahled_spatny = self.sluzba.nahled_importu(spatny)
            self.assertFalse(nahled_spatny.platny)
            self.assertTrue(
                any("Čas vzniku úrazu" in polozka.zprava for polozka in nahled_spatny.chyby)
            )
        self.assertEqual(_pocet(self.database, "historicke_importni_davky"), 2)
        self.assertEqual(_pocet(self.database, "accidents"), 0)
