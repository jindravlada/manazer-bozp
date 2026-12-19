"""Etapa 13.7 – doba od začátku směny a časová členění.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCharts import QBarSeries, QHorizontalBarSeries
from PySide6.QtWidgets import QApplication

from core.database.upgrade_guard import (
    RELEASE_440_TRANSITION_ID,
    needs_release_440_schema,
    prepare_database_for_startup,
)
from core.version import APP_VERSION
from moduly.kniha_urazu.sluzby.doba_od_zacatku_smeny import (
    doba_od_zacatku_smeny_nebo_prazdna,
    normalizovat_dobu_od_zacatku_smeny,
)
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.export_model import (
    PREHLED_ANALYZY,
    TYP_GRAFU_SLOUPCE_SVISLE,
    MistniVolbyExportu,
    VyberPrehleduExportu,
)
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.analyzy_urazovosti import (
    CLENENI_DEN,
    CLENENI_DOBA_SMENY,
    CLENENI_HODINA,
    CLENENI_MESIC,
    CLENENI_MESIC_V_ROCE,
    CLENENI_POHLAVI,
    NEZJISTENO,
    UKAZATEL_CELKEM,
    ZOBRAZENI_KOLAC,
    ZOBRAZENI_KOMBINACE,
    ZOBRAZENI_PARETO,
    ZOBRAZENI_SLOUPCE,
    ZOBRAZENI_SLOUPCE_SVISLE,
    povolena_zobrazeni,
    sestavit_analyzu_urazovosti,
    vychozi_zobrazeni,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_HISTORICKA, REZIM_SPOLECNA

_SCHEMA_DUMP = Path(__file__).resolve().parent / "data" / "schema_verejna_4_3_1.sql"


class StatistikyAnalyzy137Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-analyzy-137-"))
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
        self.workspace = storage_module.storage_service.base
        self.database = storage_module.storage_service.database_path
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.kniha_urazu.sluzby.accident_service as accident_module
        import moduly.statistiky.sluzby.export_csv as csv_module
        import moduly.statistiky.sluzby.export_odt as odt_module
        import moduly.statistiky.sluzby.export_png as png_module
        import moduly.statistiky.sluzby.export_statistik as export
        import moduly.statistiky.sluzby.export_xlsx as xlsx_module
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.historicky_import as historicky_import
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.ui.analyzy_urazovosti as analyzy_ui

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(historicky_import)
        importlib.reload(zazemi)
        importlib.reload(export)
        importlib.reload(csv_module)
        importlib.reload(xlsx_module)
        importlib.reload(png_module)
        importlib.reload(odt_module)
        importlib.reload(analyzy_ui)
        self.accident_service = accident_module.accident_service
        self.historicka = historicka
        self.historicky_import = historicky_import
        self.zazemi = zazemi
        self.export = export
        self.csv = csv_module
        self.xlsx = xlsx_module
        self.png = png_module
        self.odt = odt_module
        self.analyzy_ui = analyzy_ui
        self.dnes = date(2026, 12, 19)
        self.zazemi.zajistit_doporucene_kategorie_pri_prvnim_pouziti()

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": kwargs.get("osobni_cislo", "12345"),
            "accident_date": date(2026, 6, 15),
            "accident_time": "08:30",
            "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
            "dpn_od": date(2026, 6, 16),
            "dpn_do": date(2026, 6, 20),
            "workplace_name": "Hala A",
            "pohlavi": "Muž",
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=self.dnes,
        ):
            return self.accident_service.create_accident(**data)

    def _analyza(self, **kwargs):
        parametry = dict(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_DOBA_SMENY,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE_SVISLE,
        )
        parametry.update(kwargs)
        return sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            **parametry,
        )

    def _radek(self, analyza, kategorie, sloupec=0):
        return next(radek for radek in analyza.radky if radek[sloupec] == kategorie)

    def test_verze_zustava(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")

    def test_nula_se_lisi_od_nezjisteneho_udaje(self) -> None:
        self.assertIsNone(normalizovat_dobu_od_zacatku_smeny(""))
        self.assertIsNone(normalizovat_dobu_od_zacatku_smeny(None))
        self.assertEqual(normalizovat_dobu_od_zacatku_smeny("00:00"), "00:00")
        self.assertEqual(doba_od_zacatku_smeny_nebo_prazdna(""), "")
        self.assertEqual(doba_od_zacatku_smeny_nebo_prazdna("00:00"), "00:00")
        with self.assertRaises(ValueError):
            normalizovat_dobu_od_zacatku_smeny("8:99")

        prazdny = self._create()
        nula = self._create(osobni_cislo="2", doba_od_zacatku_smeny="00:00")
        self.assertEqual(prazdny.doba_od_zacatku_smeny, "")
        self.assertEqual(nula.doba_od_zacatku_smeny, "00:00")
        analyza = self._analyza()
        self.assertEqual(self._radek(analyza, "1. hodina")[1], "1")
        self.assertEqual(self._radek(analyza, NEZJISTENO)[1], "1")
        self.assertEqual(self._radek(analyza, "2. hodina")[1], "0")

    def test_hranicni_hodnoty_intervalu(self) -> None:
        hodnoty = (
            ("00:00", "1. hodina"),
            ("00:59", "1. hodina"),
            ("01:00", "2. hodina"),
            ("11:59", "12. hodina"),
            ("12:00", "12 hodin a více"),
        )
        for index, (hodnota, _kategorie) in enumerate(hodnoty, start=1):
            self._create(osobni_cislo=str(index), doba_od_zacatku_smeny=hodnota)
        analyza = self._analyza()
        self.assertEqual(
            [radek[0] for radek in analyza.radky],
            [
                "1. hodina",
                "2. hodina",
                "3. hodina",
                "4. hodina",
                "5. hodina",
                "6. hodina",
                "7. hodina",
                "8. hodina",
                "9. hodina",
                "10. hodina",
                "11. hodina",
                "12. hodina",
                "12 hodin a více",
            ],
        )
        self.assertEqual(self._radek(analyza, "1. hodina")[1], "2")
        self.assertEqual(self._radek(analyza, "2. hodina")[1], "1")
        self.assertEqual(self._radek(analyza, "12. hodina")[1], "1")
        self.assertEqual(self._radek(analyza, "12 hodin a více")[1], "1")
        self.assertNotIn("Nad 12 hodin", [radek[0] for radek in analyza.radky])

    def test_casova_cleneni_jsou_chronologicka_a_maji_nuly(self) -> None:
        self._create(accident_date=date(2026, 6, 15), accident_time="08:30")
        self._create(
            osobni_cislo="2",
            accident_date=date(2025, 6, 10),
            accident_time="09:00",
            dpn_od=date(2025, 6, 11),
            dpn_do=date(2025, 6, 20),
        )
        obdobi = SledovaneObdobi(date(2025, 1, 1), self.dnes)
        mesic = sestavit_analyzu_urazovosti(
            obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_MESIC,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        mesic_v_roce = sestavit_analyzu_urazovosti(
            obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_MESIC_V_ROCE,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE_SVISLE,
        )
        den = self._analyza(cleneni=CLENENI_DEN)
        hodina = self._analyza(cleneni=CLENENI_HODINA)
        self.assertEqual({radek[0] for radek in mesic.radky}, {"06/2025", "06/2026"})
        self.assertEqual([radek[0] for radek in mesic_v_roce.radky][:12], [
            "Leden",
            "Únor",
            "Březen",
            "Duben",
            "Květen",
            "Červen",
            "Červenec",
            "Srpen",
            "Září",
            "Říjen",
            "Listopad",
            "Prosinec",
        ])
        self.assertEqual(self._radek(mesic_v_roce, "Červen")[1], "2")
        self.assertEqual(self._radek(mesic_v_roce, "Leden")[1], "0")
        self.assertEqual([radek[0] for radek in den.radky][:7], [
            "Pondělí",
            "Úterý",
            "Středa",
            "Čtvrtek",
            "Pátek",
            "Sobota",
            "Neděle",
        ])
        self.assertEqual([radek[0] for radek in hodina.radky][:3], ["00", "01", "02"])
        self.assertEqual(self._radek(hodina, "08")[1], "1")
        self.assertEqual(self._radek(hodina, "00")[1], "0")
        pareto = self._analyza(cleneni=CLENENI_HODINA, zobrazeni=ZOBRAZENI_PARETO)
        self.assertTrue(all(int(radek[1]) > 0 for radek in pareto.skupiny))
        self.assertEqual(pareto.skupiny[0][1], max(pocet for _nazev, pocet in pareto.skupiny))
        self.assertEqual(vychozi_zobrazeni(CLENENI_HODINA), ZOBRAZENI_SLOUPCE_SVISLE)
        self.assertIn(ZOBRAZENI_SLOUPCE, povolena_zobrazeni(CLENENI_DEN))
        self.assertIn(ZOBRAZENI_KOLAC, povolena_zobrazeni(CLENENI_MESIC_V_ROCE))

    def test_kombinovana_analyza_radi_cas_chronologicky(self) -> None:
        self._create(doba_od_zacatku_smeny="12:00", pohlavi="Žena")
        self._create(osobni_cislo="2", doba_od_zacatku_smeny="00:30", pohlavi="Muž")
        analyza = self._analyza(
            zobrazeni=ZOBRAZENI_KOMBINACE,
            druhe_cleneni=CLENENI_POHLAVI,
        )
        self.assertEqual(analyza.radky[0][0], "1. hodina")
        self.assertEqual(analyza.radky[-1][0], "12 hodin a více")

    def test_historicky_import_s_polem_i_bez_nej(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        bez_pole = {
            "format": "manazer-bozp-historicke-urazy",
            "verze": "1.0",
            "davka": {"oznaceni": "bez doby"},
            "urazy": [
                {
                    "rok_vzniku": 2025,
                    "datum_vzniku": "2025-03-10",
                    "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
                    "dpn_stav": "Ano",
                    "dpn_od": "2025-03-11",
                    "dpn_do": "2025-03-20",
                }
            ],
        }
        s_polem = {
            "format": "manazer-bozp-historicke-urazy",
            "verze": "1.0",
            "davka": {"oznaceni": "s dobou"},
            "urazy": [
                {
                    "rok_vzniku": 2024,
                    "datum_vzniku": "2024-04-12",
                    "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
                    "dpn_stav": "Ano",
                    "dpn_od": "2024-04-13",
                    "dpn_do": "2024-04-20",
                    "doba_od_zacatku_smeny": "00:00",
                },
                {
                    "rok_vzniku": 2024,
                    "datum_vzniku": "2024-05-12",
                    "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
                    "dpn_stav": "Ano",
                    "dpn_od": "2024-05-13",
                    "dpn_do": "2024-05-20",
                    "doba_od_zacatku_smeny": None,
                },
            ],
        }
        self.historicky_import.importovat_historicka_data(bez_pole)
        self.historicky_import.importovat_historicka_data(s_polem)
        ulozeny = [
            uraz
            for uraz in self.historicka.nacti_historicke_urazy()
            if uraz.rok_vzniku == 2024
        ]
        self.assertEqual(
            sorted(uraz.doba_od_zacatku_smeny or "" for uraz in ulozeny),
            ["", "00:00"],
        )
        analyza = sestavit_analyzu_urazovosti(
            SledovaneObdobi(date(2024, 1, 1), date(2025, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_DOBA_SMENY,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE_SVISLE,
        )
        self.assertEqual(self._radek(analyza, "1. hodina")[1], "1")
        self.assertEqual(self._radek(analyza, NEZJISTENO)[1], "2")
        neplatny = dict(s_polem)
        neplatny["davka"] = {"oznaceni": "spatny format"}
        neplatny["urazy"] = [
            {
                "rok_vzniku": 2023,
                "doba_od_zacatku_smeny": "8:99",
            }
        ]
        vysledek = self.historicky_import.nahled_importu(neplatny)
        self.assertFalse(vysledek.platny)

    def test_export_vsech_formatu_a_svisly_graf(self) -> None:
        self._create(doba_od_zacatku_smeny="00:00")
        volby = MistniVolbyExportu(
            zobrazeni=ZOBRAZENI_SLOUPCE_SVISLE,
            ukazatel=UKAZATEL_CELKEM,
            cleneni=CLENENI_DOBA_SMENY,
        )
        snimek = self.export.sestavit_snimek_exportu(
            zacatek=date(2026, 1, 1),
            konec=self.dnes,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            den_struktury=self.dnes,
            vyber=(VyberPrehleduExportu(PREHLED_ANALYZY, volby=volby),),
        )
        prehled = snimek.prehledy[0]
        self.assertEqual(prehled.grafy[0].typ, TYP_GRAFU_SLOUPCE_SVISLE)
        self.assertEqual(prehled.grafy[0].rady[0].body[0].popisek, "1. hodina")
        csv_dir = self.home / "csv"
        xlsx = self.home / "analyza.xlsx"
        png_dir = self.home / "png"
        odt = self.home / "analyza.odt"
        csv_soubory = self.csv.exportovat_csv(snimek, csv_dir)
        self.xlsx.exportovat_xlsx(snimek, xlsx)
        png_soubory = self.png.exportovat_png(snimek, png_dir)
        self.odt.exportovat_odt(snimek, odt)
        csv_text = "\n".join(path.read_text(encoding="utf-8") for path in csv_soubory)
        self.assertIn("1. hodina", csv_text)
        self.assertIn("12 hodin a více", csv_text)
        from openpyxl import load_workbook

        sesit = load_workbook(xlsx)
        xlsx_text = "\n".join(
            str(bunka.value)
            for list_sesitu in sesit.worksheets
            for radek in list_sesitu.iter_rows()
            for bunka in radek
            if bunka.value is not None
        )
        self.assertIn("1. hodina", xlsx_text)
        self.assertTrue(png_soubory)
        self.assertGreater(png_soubory[0].stat().st_size, 0)
        with zipfile.ZipFile(odt) as archive:
            obsah = archive.read("content.xml").decode("utf-8")
        self.assertIn("1. hodina", obsah)
        panel = self.analyzy_ui.AnalyzyUrazovostiPanel()
        panel.refresh(
            zacatek=date(2026, 1, 1),
            konec=self.dnes,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        panel.cleneni.setCurrentIndex(panel.cleneni.findData(CLENENI_DOBA_SMENY))
        QApplication.processEvents()
        self.assertEqual(panel.zobrazeni.currentData(), ZOBRAZENI_SLOUPCE_SVISLE)
        self.assertIsInstance(panel.graf.chart().series()[0], QBarSeries)
        panel.zobrazeni.setCurrentIndex(panel.zobrazeni.findData(ZOBRAZENI_SLOUPCE))
        QApplication.processEvents()
        self.assertIsInstance(panel.graf.chart().series()[0], QHorizontalBarSeries)
        panel.deleteLater()

    def test_migrace_zachova_puvodni_uraz_a_nevyplni_novy_udaj(self) -> None:
        self.session.dispose_database_engine()
        if self.database.exists():
            self.database.unlink()
        connection = sqlite3.connect(str(self.database))
        try:
            connection.executescript(_SCHEMA_DUMP.read_text(encoding="utf-8"))
            info = connection.execute("PRAGMA table_info(accidents)").fetchall()
            names: list[str] = []
            params: list[object] = []
            overrides = {
                "number": "1/2026",
                "year": 2026,
                "jmeno_prijmeni": "Eva Malá",
                "accident_date": "2026-03-17",
                "popis_urazoveho_deje": "Pád ze žebříku",
                "accident_time": "08:30",
            }
            for _cid, name, coltype, notnull, _default, pk in info:
                if pk:
                    continue
                names.append(name)
                if name in overrides:
                    params.append(overrides[name])
                    continue
                if name in {"created_at", "updated_at"}:
                    params.append("2026-03-01 08:00:00")
                    continue
                kind = str(coltype or "").upper()
                if "INT" in kind or "BOOL" in kind:
                    params.append(0)
                elif notnull:
                    params.append("")
                else:
                    params.append(None)
            connection.execute(
                f"INSERT INTO accidents ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})",
                params,
            )
            connection.commit()
        finally:
            connection.close()
        self.assertTrue(needs_release_440_schema(self.database))
        self.session.reconfigure_database_engine(force=True)
        prepare_database_for_startup(
            workspace_root=self.workspace,
            database_path=self.database,
        )
        zalohy = list(
            (self.workspace / "zalohy").glob(
                f"pre-migration-{RELEASE_440_TRANSITION_ID}-*.mbbackup"
            )
        )
        self.assertEqual(len(zalohy), 1)
        connection = sqlite3.connect(str(self.database))
        try:
            sloupce = {
                row[1] for row in connection.execute("PRAGMA table_info(accidents)")
            }
            radek = connection.execute(
                "SELECT jmeno_prijmeni, popis_urazoveho_deje, doba_od_zacatku_smeny "
                "FROM accidents"
            ).fetchone()
        finally:
            connection.close()
        self.assertIn("doba_od_zacatku_smeny", sloupce)
        self.assertEqual(radek[0], "Eva Malá")
        self.assertEqual(radek[1], "Pád ze žebříku")
        self.assertIn(radek[2], (None, ""))
        with zipfile.ZipFile(zalohy[0]) as archive:
            zaloha = self.home / "zaloha.db"
            zaloha.write_bytes(archive.read("database/manager_bozp.db"))
        connection = sqlite3.connect(str(zaloha))
        try:
            sloupce_zalohy = {
                row[1] for row in connection.execute("PRAGMA table_info(accidents)")
            }
            puvodni = connection.execute(
                "SELECT jmeno_prijmeni, popis_urazoveho_deje FROM accidents"
            ).fetchone()
        finally:
            connection.close()
        self.assertNotIn("doba_od_zacatku_smeny", sloupce_zalohy)
        self.assertEqual(puvodni, ("Eva Malá", "Pád ze žebříku"))
