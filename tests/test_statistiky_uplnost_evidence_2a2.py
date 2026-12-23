"""Úplnost historické evidence, metodické texty a migrace etapy 2A.2.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import hashlib
import importlib
import inspect
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

from core.backup import BACKUP_EXTENSION, create_instance_backup, restore_instance_backup
from core.version import APP_VERSION
from moduly.statistiky.jadro.druhy import (
    DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
    DRUH_S_DPN_DELSI_NEZ_3,
)
from moduly.statistiky.jadro.export_model import PREHLED_SOUHRN, VyberPrehleduExportu
from moduly.statistiky.jadro.kvalita_dat import (
    OBLAST_HISTORIE,
    OBLAST_UPLNOST_OBDOBI,
    OBLAST_URAZY,
    OBLAST_VSTUPY,
)
from moduly.statistiky.jadro.metodika_ukazatelu import text_metodiky_dnu_dpn
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nemoci import STAV_ANO
from moduly.statistiky.jadro.profil import (
    METODA_DNU_DPN_B,
    STANDARDNI_STATISTIKA,
    StatistickyProfil,
)
from moduly.statistiky.sluzby.casove_analyzy import (
    CLENENI_MESICNI,
    UKAZATEL_CELKEM,
    UKAZATEL_CETNOST_VSECH,
    ZOBRAZENI_KUMULATIVNI,
    ZOBRAZENI_MEZIROCNI,
    ZOBRAZENI_R12,
    ZOBRAZENI_VYVOJ,
    sestavit_casovou_analyzu,
)
from moduly.statistiky.sluzby.kvalita_dat import sestavit_prehled_kvality_dat
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    sestavit_souhrnny_prehled,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_HISTORICKA, REZIM_SPOLECNA
from moduly.statistiky.sluzby.uplnost_evidence import TEXT_POTVRZENI_UPLNOSTI
from moduly.statistiky.ui.historicka_evidence import HistorickaEvidencePanel


def _pocet(path: Path, table: str) -> int:
    connection = sqlite3.connect(str(path))
    try:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        connection.close()


def _tabulky(path: Path) -> set[str]:
    connection = sqlite3.connect(str(path))
    try:
        return {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    finally:
        connection.close()


class UplnostEvidence2A2Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="uplnost-evidence-2a2-"))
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
        self.storage = storage_module.storage_service
        self.database = self.storage.database_path
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.statistiky.sluzby.export_statistik as export_module
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.historicky_import as import_module
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.sluzby.uplnost_evidence as uplnost
        import moduly.statistiky.ui.historicka_evidence as historie_ui

        importlib.reload(historicka)
        importlib.reload(import_module)
        importlib.reload(zazemi)
        importlib.reload(uplnost)
        importlib.reload(export_module)
        importlib.reload(historie_ui)
        self.historicka = historicka
        self.import_module = import_module
        self.zazemi = zazemi
        self.uplnost = uplnost
        self.export = export_module
        self.historie_ui = historie_ui
        self.dnes = date(2026, 12, 22)
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _uraz(self, davka: int, den: date, **udaje) -> int:
        vychozi = {
            "davka_id": davka,
            "rok_vzniku": den.year,
            "mesic_vzniku": den.month,
            "datum_vzniku": den,
            "druh_urazu": DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
        }
        vychozi.update(udaje)
        return self.historicka.ulozit_historicky_uraz(**vychozi)

    def _prehled(self, zacatek: date, konec: date, profil=STANDARDNI_STATISTIKA):
        return sestavit_souhrnny_prehled(
            SledovaneObdobi(zacatek, konec),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=profil,
        )

    def test_01_importovana_historie_bez_potvrzeni_necha_prazdny_mesic_nedostupny(self) -> None:
        davka = self.historicka.zalozit_davku("2018")
        self._uraz(davka, date(2018, 1, 10))
        prehled = self._prehled(date(2018, 1, 1), date(2018, 3, 31))
        self.assertEqual(prehled.vyvoj_urazu[0].hodnota, 1)
        self.assertIsNone(prehled.vyvoj_urazu[1].hodnota)
        self.assertIsNone(prehled.vyvoj_urazu[2].hodnota)
        self.assertEqual(_pocet(self.database, "historicka_uplnost_evidence"), 0)
        self.assertEqual(_pocet(self.database, "historicke_souhrnne_udaje"), 0)

    def test_02_potvrzene_obdobi_vyhodnoti_prazdne_mesice_jako_nulu(self) -> None:
        davka = self.historicka.zalozit_davku("2018")
        self._uraz(davka, date(2018, 1, 10))
        self._uraz(davka, date(2018, 3, 5))
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 3, 31),
        )
        prehled = self._prehled(date(2018, 1, 1), date(2018, 3, 31))
        hodnoty = [bod.hodnota for bod in prehled.vyvoj_urazu]
        self.assertEqual(hodnoty, [1, 0, 1])
        self.assertEqual(sum(hodnoty), 2)
        self.assertEqual(len(prehled.vyvoj_urazu), 3)
        self.assertEqual(_pocet(self.database, "historicke_souhrnne_udaje"), 0)

    def test_03_zruseni_potvrzeni_vrati_mezery(self) -> None:
        davka = self.historicka.zalozit_davku("2018")
        self._uraz(davka, date(2018, 1, 10))
        potvrzeni = self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 2, 28),
        )
        self.assertEqual(self._prehled(date(2018, 2, 1), date(2018, 2, 28)).vyvoj_urazu[0].hodnota, 0)
        self.uplnost.zrusit_potvrzeni_uplnosti(potvrzeni)
        self.assertIsNone(self._prehled(date(2018, 2, 1), date(2018, 2, 28)).vyvoj_urazu[0].hodnota)

    def test_04_castecne_potvrzeni_mesice_nulu_nevytvori(self) -> None:
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 2, 1),
            obdobi_do=date(2018, 2, 15),
        )
        bod = self._prehled(date(2018, 2, 1), date(2018, 2, 28)).vyvoj_urazu[0]
        self.assertIsNone(bod.hodnota)
        self.assertNotEqual(bod.hodnota, 0)

    def test_05_prekryv_pokryje_mesic_jen_pri_vsech_dnech(self) -> None:
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 2, 1),
            obdobi_do=date(2018, 2, 15),
        )
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 2, 16),
            obdobi_do=date(2018, 2, 28),
        )
        self.assertEqual(self._prehled(date(2018, 2, 1), date(2018, 2, 28)).vyvoj_urazu[0].hodnota, 0)
        druhe = self.uplnost.nacti_potvrzeni_uplnosti()[1]
        self.uplnost.zrusit_potvrzeni_uplnosti(druhe.id)
        self.assertIsNone(self._prehled(date(2018, 2, 1), date(2018, 2, 28)).vyvoj_urazu[0].hodnota)

    def test_06_potvrzeni_pres_hranici_zive_evidence_se_odmitne(self) -> None:
        with self.assertRaises(self.historicka.HistorickaEvidenceChyba) as chyba:
            self.uplnost.ulozit_potvrzeni_uplnosti(
                obdobi_od=date(2025, 12, 1),
                obdobi_do=date(2026, 1, 1),
            )
        self.assertEqual(str(chyba.exception), self.uplnost.CHYBA_HRANICE)
        self.assertEqual(self.uplnost.nacti_potvrzeni_uplnosti(), ())

    def test_07_neurceny_uraz_nenecha_mesic_jako_potvrzenou_nulu(self) -> None:
        davka = self.historicka.zalozit_davku("neurceny")
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 3, 31),
        )
        self.historicka.ulozit_historicky_uraz(davka_id=davka, rok_vzniku=2018)
        self.assertEqual(self.uplnost.nacti_potvrzeni_uplnosti(), ())
        prehled = self._prehled(date(2018, 2, 1), date(2018, 2, 28))
        self.assertIsNone(prehled.vyvoj_urazu[0].hodnota)

    def test_08_odstraneni_davky_zrusi_jen_dotcena_potvrzeni(self) -> None:
        prvni = self.historicka.zalozit_davku("2018")
        druha = self.historicka.zalozit_davku("2019")
        self._uraz(prvni, date(2018, 4, 2))
        self._uraz(druha, date(2019, 4, 2))
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 12, 31),
        )
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2019, 1, 1),
            obdobi_do=date(2019, 12, 31),
        )
        self.historicka.odstranit_davku(prvni)
        zbyvajici = self.uplnost.nacti_potvrzeni_uplnosti()
        self.assertEqual(len(zbyvajici), 1)
        self.assertEqual(zbyvajici[0].obdobi_od, date(2019, 1, 1))

    def test_09_potvrzeni_nedoplni_cetnost_bez_vstupu(self) -> None:
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 2, 1),
            obdobi_do=date(2018, 2, 28),
        )
        prehled = self._prehled(date(2018, 2, 1), date(2018, 2, 28))
        self.assertEqual(prehled.vyvoj_urazu[0].hodnota, 0)
        self.assertEqual(prehled.dalsi[0].stav, STAV_NEDOSTUPNY_ZOBRAZENI)
        self.assertEqual(prehled.dalsi[0].hodnota, "Nedostupné")

    def test_10_kvalita_rozlisi_zaznamy_obdobi_a_vstupy(self) -> None:
        davka = self.historicka.zalozit_davku("kvalita")
        self._uraz(davka, date(2018, 1, 10))
        prehled = sestavit_prehled_kvality_dat(
            SledovaneObdobi(date(2018, 1, 1), date(2018, 2, 28)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            dnes=self.dnes,
        )
        obdobi = prehled.oblast(OBLAST_UPLNOST_OBDOBI)
        self.assertEqual(obdobi.neuplne, 2)
        self.assertTrue(
            all("potvrzena" in " ".join(nalez.duvody) or "zčásti" in " ".join(nalez.duvody) for nalez in obdobi.nalezy)
        )
        urazy = prehled.oblast(OBLAST_URAZY)
        self.assertFalse(
            any("úplnost historické evidence" in " ".join(nalez.duvody).lower() for nalez in urazy.nalezy)
        )
        historie = prehled.oblast(OBLAST_HISTORIE)
        self.assertFalse(
            any("období není potvrzena" in " ".join(nalez.duvody) for nalez in historie.nalezy)
        )
        self.assertGreater(prehled.oblast(OBLAST_VSTUPY).neuplne, 0)

    def test_11_zaloha_a_obnova_zachovaji_potvrzeni(self) -> None:
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 12, 31),
            poznamka="archiv",
        )
        settings = self.home / "settings.json"
        settings.write_text("{}", encoding="utf-8")
        balik = self.home / f"zaloha{BACKUP_EXTENSION}"
        create_instance_backup(
            balik,
            workspace_root=self.storage.base,
            database_path=self.database,
            settings_path=settings,
        )
        self.uplnost.zrusit_potvrzeni_uplnosti(self.uplnost.nacti_potvrzeni_uplnosti()[0].id)
        self.assertEqual(self.uplnost.nacti_potvrzeni_uplnosti(), ())
        self.session.dispose_database_engine()
        restore_instance_backup(
            balik,
            workspace_root=self.storage.base,
            settings_path=settings,
        )
        self.session.reconfigure_database_engine(force=True)
        obnovene = self.uplnost.nacti_potvrzeni_uplnosti_z_databaze()
        self.assertEqual(len(obnovene), 1)
        self.assertEqual(obnovene[0].poznamka, "archiv")

    def test_12_karty_odstupu_ukazou_datum_zdroj_a_ponechaji_vypocet(self) -> None:
        davka = self.historicka.zalozit_davku("odstup")
        self._uraz(
            davka,
            date(2025, 12, 15),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            dpn_stav=STAV_ANO,
            dpn_od=date(2025, 12, 15),
            dpn_do=date(2025, 12, 20),
        )
        prehled = sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        ocekavany = (self.dnes - date(2025, 12, 15)).days
        self.assertEqual(prehled.odstup.od_posledniho_urazu.hodnota, ocekavany)
        self.assertEqual(prehled.dalsi[7].hodnota, str(ocekavany))
        self.assertIn("15.12.2025", prehled.dalsi[7].duvod or "")
        self.assertIn("22.12.2026", prehled.dalsi[7].duvod or "")
        self.assertIn("dny", prehled.dalsi[7].duvod or "")
        self.assertIn("Společné vyhodnocení", prehled.dalsi[7].napoveda or "")
        self.assertIn("není omezen hodnoceným obdobím", prehled.dalsi[7].napoveda or "")
        prazdny = sestavit_souhrnny_prehled(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(prazdny.dalsi[7].hodnota, str(ocekavany))

    def test_13_napoveda_dnu_dpn_cte_parametry_profilu(self) -> None:
        vlastni = StatistickyProfil(
            "vlastni-metodika",
            "Libovolný název",
            zahrnout_den_vzniku_urazu=False,
            maximalni_delka_dpn=180,
            metoda_dnu_dpn=METODA_DNU_DPN_B,
        )
        text = text_metodiky_dnu_dpn(vlastni)
        self.assertIn("vyřadí", text)
        self.assertIn("180", text)
        self.assertIn("Metoda B", text)
        self.assertNotIn("Libovolný název", text)
        self.assertNotIn("Standardní statistika", text)
        prehled = self._prehled(date(2018, 1, 1), date(2018, 1, 31), profil=vlastni)
        self.assertEqual(prehled.dalsi[5].napoveda, text)
        self.assertIn("skutečné délky", prehled.dalsi[6].napoveda or "")

    def test_14_export_obsahuje_potvrzeni_a_metodiku(self) -> None:
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 1, 31),
        )
        snimek = self.export.sestavit_snimek_exportu(
            zacatek=date(2018, 1, 1),
            konec=date(2018, 1, 31),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            den_struktury=self.dnes,
            vyber=(VyberPrehleduExportu(PREHLED_SOUHRN),),
        )
        souhrn = snimek.prehledy[0]
        nazvy = [tabulka.nazev for tabulka in souhrn.tabulky]
        self.assertIn("Potvrzená úplnost historické evidence", nazvy)
        self.assertTrue(any("metodického profilu" in poznamka for poznamka in souhrn.poznamky))
        self.assertTrue(any("není omezen hodnoceným obdobím" in poznamka for poznamka in souhrn.poznamky))

    def test_atomicke_zruseni_pri_neuspesnem_importu_zachova_potvrzeni(self) -> None:
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 12, 31),
        )
        puvodni = self.uplnost.zrusit_potvrzeni_v_session

        def selhat(session, potvrzeni):
            puvodni(session, potvrzeni)
            raise RuntimeError("simulovaná chyba zápisu")

        zdroj = self.home / "atomicky.json"
        zdroj.write_text(
            '{"format":"manazer-bozp-historicke-urazy","verze":"1.0","davka":{"oznaceni":"vadna"},'
            '"urazy":[{"rok_vzniku":2018,"mesic_vzniku":6,"datum_vzniku":"2018-06-01",'
            '"druh_urazu":"Bez pracovní neschopnosti","dpn_stav":"Ne"}],'
            '"souhrny":[],"vstupy":[]}',
            encoding="utf-8",
        )
        with patch(
            "moduly.statistiky.sluzby.uplnost_evidence.zrusit_potvrzeni_v_session",
            side_effect=selhat,
        ):
            with self.assertRaises(RuntimeError):
                self.import_module.importovat_historicka_data(zdroj)
        self.assertEqual(len(self.uplnost.nacti_potvrzeni_uplnosti()), 1)
        self.assertEqual(_pocet(self.database, "historicke_importni_davky"), 0)

    def test_odmitnuty_import_v_ui_zachova_potvrzeni(self) -> None:
        davka = self.historicka.zalozit_davku("puvodni")
        self._uraz(davka, date(2018, 1, 10))
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 12, 31),
        )
        panel = HistorickaEvidencePanel(self.dnes)
        zdroj = self.home / "import.json"
        zdroj.write_text(
            '{"format":"manazer-bozp-historicke-urazy","verze":"1.0","davka":{"oznaceni":"nova"},'
            '"urazy":[{"rok_vzniku":2018,"mesic_vzniku":6,"datum_vzniku":"2018-06-01",'
            '"druh_urazu":"Bez pracovní neschopnosti","dpn_stav":"Ne"}],'
            '"souhrny":[],"vstupy":[]}',
            encoding="utf-8",
        )
        panel.zobrazit_nahled(str(zdroj))
        with patch(
            "moduly.statistiky.ui.historicka_evidence.QMessageBox.question",
            side_effect=[QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No],
        ):
            panel.importovat()
        self.assertEqual(len(self.uplnost.nacti_potvrzeni_uplnosti()), 1)
        self.assertEqual(len(self.historicka.nacti_davky()), 1)
        panel.deleteLater()

    def test_pokracujici_dpn_v_mesici_bez_noveho_urazu(self) -> None:
        davka = self.historicka.zalozit_davku("dpn")
        self._uraz(
            davka,
            date(2018, 1, 20),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            dpn_stav=STAV_ANO,
            dpn_od=date(2018, 1, 20),
            dpn_do=date(2018, 2, 10),
        )
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 1, 1),
            obdobi_do=date(2018, 2, 28),
        )
        unor = self._prehled(date(2018, 2, 1), date(2018, 2, 28))
        self.assertEqual(unor.vyvoj_urazu[0].hodnota, 0)
        self.assertIsNotNone(unor.vyvoj_dnu_dpn[0].hodnota)
        self.assertGreater(int(unor.vyvoj_dnu_dpn[0].hodnota), 0)

    def test_potvrzena_nula_s_uplnymi_vstupy_da_nulovou_cetnost(self) -> None:
        davka = self.historicka.zalozit_davku("vstupy")
        self.historicka.ulozit_historicky_vstup(
            davka_id=davka,
            rok=2018,
            mesic=2,
            prumerny_pocet_zamestnancu=100,
            odpracovane_hodiny=16000,
        )
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2018, 2, 1),
            obdobi_do=date(2018, 2, 28),
        )
        prehled = self._prehled(date(2018, 2, 1), date(2018, 2, 28))
        self.assertEqual(prehled.vyvoj_urazu[0].hodnota, 0)
        self.assertEqual(prehled.dalsi[0].hodnota, "0,00")

    def test_casove_analyzy_kumulace_meziroci_a_r12_pouziji_potvrzenou_nulu(self) -> None:
        davka = self.historicka.zalozit_davku("rada")
        self._uraz(davka, date(2018, 1, 10))
        self.uplnost.ulozit_potvrzeni_uplnosti(
            obdobi_od=date(2017, 1, 1),
            obdobi_do=date(2018, 12, 31),
        )
        obdobi = SledovaneObdobi(date(2018, 1, 1), date(2018, 3, 31))
        vyvoj = sestavit_casovou_analyzu(
            obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_MESICNI,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_VYVOJ,
        )
        self.assertEqual([bod.hodnota for bod in vyvoj.rady[0].body], [1, 0, 0])
        kumul = sestavit_casovou_analyzu(
            obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_MESICNI,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_KUMULATIVNI,
        )
        self.assertEqual([bod.hodnota for bod in kumul.rady[0].body], [1, 1, 1])
        r12 = sestavit_casovou_analyzu(
            SledovaneObdobi(date(2018, 12, 1), date(2018, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_MESICNI,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_R12,
        )
        self.assertEqual(r12.rady[0].body[0].hodnota, 1)
        meziroci = sestavit_casovou_analyzu(
            SledovaneObdobi(date(2017, 1, 1), date(2018, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_MESICNI,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_MEZIROCNI,
        )
        self.assertTrue(meziroci.rady)

    def test_ui_vyzaduje_vyslovne_potvrzeni_a_dodrzi_standard_tlacitek(self) -> None:
        panel = self.historie_ui.HistorickaEvidencePanel(self.dnes)
        self.assertTrue(panel.potvrdit_btn.isEnabled())
        self.assertFalse(panel.upravit_potvrzeni_btn.isEnabled())
        self.assertFalse(panel.zrusit_potvrzeni_btn.isEnabled())
        dialog = self.historie_ui.PotvrzeniUplnostiDialog(self.dnes, parent=panel)
        texty = [widget.text() for widget in dialog.findChildren(type(panel.stav))]
        self.assertIn(TEXT_POTVRZENI_UPLNOSTI, texty)
        self.assertFalse(dialog.ulozit_btn.isEnabled())
        dialog.vyslovne.setChecked(True)
        self.assertTrue(dialog.ulozit_btn.isEnabled())
        dialog.deleteLater()
        panel.deleteLater()

    def test_verze_aplikace_zustava(self) -> None:
        self.assertEqual(APP_VERSION, "4.4.0")
        zdroj = inspect.getsource(self.uplnost)
        self.assertNotIn("PySide", zdroj)


class MigraceUplnosti2A2Test(unittest.TestCase):
    def test_migrace_existujici_databaze_vytvori_prazdnou_tabulku(self) -> None:
        from moduly.statistiky.sluzby.historicka_uplnost_schema_migration import (
            apply_historicka_uplnost_schema_ddl,
            needs_historicka_uplnost_schema,
            prepare_historicka_uplnost_schema,
            schema_is_present,
        )

        workspace = Path(tempfile.mkdtemp(prefix="uplnost-migrace-"))
        try:
            database = workspace / "data.sqlite"
            connection = sqlite3.connect(str(database))
            try:
                connection.execute(
                    "CREATE TABLE historicke_importni_davky (id INTEGER PRIMARY KEY, oznaceni TEXT)"
                )
                connection.execute(
                    "INSERT INTO historicke_importni_davky(oznaceni) VALUES ('archiv')"
                )
                connection.execute(
                    "CREATE TABLE historicke_pracovni_urazy (id INTEGER PRIMARY KEY, rok_vzniku INTEGER)"
                )
                connection.execute(
                    "INSERT INTO historicke_pracovni_urazy(rok_vzniku) VALUES (2018)"
                )
                connection.commit()
            finally:
                connection.close()
            puvodni = hashlib.sha256(database.read_bytes()).hexdigest()
            self.assertTrue(needs_historicka_uplnost_schema(database))
            vysledek = prepare_historicka_uplnost_schema(
                workspace_root=workspace,
                database_path=database,
            )
            self.assertTrue(vysledek.migrated)
            self.assertIsNotNone(vysledek.pre_migration_backup_path)
            self.assertTrue(vysledek.pre_migration_backup_path.is_file())
            self.assertTrue(schema_is_present(database))
            self.assertIn("historicka_uplnost_evidence", _tabulky(database))
            self.assertEqual(_pocet(database, "historicka_uplnost_evidence"), 0)
            self.assertEqual(_pocet(database, "historicke_pracovni_urazy"), 1)
            self.assertNotEqual(hashlib.sha256(database.read_bytes()).hexdigest(), puvodni)
            druhy = prepare_historicka_uplnost_schema(
                workspace_root=workspace,
                database_path=database,
            )
            self.assertFalse(druhy.migrated)
            apply_historicka_uplnost_schema_ddl(database)
            self.assertEqual(_pocet(database, "historicka_uplnost_evidence"), 0)
            from core.database.upgrade_guard import prepare_database_for_startup

            startup = inspect.getsource(prepare_database_for_startup)
            self.assertGreaterEqual(startup.count("prepare_historicka_uplnost_schema("), 2)
            self.assertNotIn("historicka_uplnost_evidence", inspect.getsource(
                __import__("core.database.upgrade_guard", fromlist=["_RELEASE_440_TABLES"])
            ).split("_RELEASE_440_TABLES")[1].split(")")[0])
        finally:
            shutil.rmtree(workspace, ignore_errors=True)

    def test_obnovena_starsi_zaloha_se_znovu_migruje(self) -> None:
        from moduly.statistiky.sluzby.historicka_uplnost_schema_migration import (
            needs_historicka_uplnost_schema,
            prepare_historicka_uplnost_schema,
        )

        workspace = Path(tempfile.mkdtemp(prefix="uplnost-obnova-"))
        try:
            database = workspace / "databaze" / "manager_bozp.db"
            database.parent.mkdir(parents=True)
            connection = sqlite3.connect(str(database))
            try:
                connection.execute(
                    "CREATE TABLE historicke_importni_davky (id INTEGER PRIMARY KEY, oznaceni TEXT)"
                )
                connection.execute(
                    "INSERT INTO historicke_importni_davky(oznaceni) VALUES ('starsi')"
                )
                connection.commit()
            finally:
                connection.close()
            (workspace / "prilohy").mkdir()
            (workspace / "zalohy").mkdir()
            settings = workspace / "settings.json"
            settings.write_text("{}", encoding="utf-8")
            balik = workspace / f"starsi{BACKUP_EXTENSION}"
            create_instance_backup(
                balik,
                workspace_root=workspace,
                database_path=database,
                settings_path=settings,
            )
            prepare_historicka_uplnost_schema(
                workspace_root=workspace,
                database_path=database,
            )
            self.assertFalse(needs_historicka_uplnost_schema(database))
            restore_instance_backup(
                balik,
                workspace_root=workspace,
                settings_path=settings,
            )
            self.assertTrue(needs_historicka_uplnost_schema(database))
            vysledek = prepare_historicka_uplnost_schema(
                workspace_root=workspace,
                database_path=database,
            )
            self.assertTrue(vysledek.migrated)
            self.assertEqual(_pocet(database, "historicka_uplnost_evidence"), 0)
            self.assertEqual(_pocet(database, "historicke_importni_davky"), 1)
        finally:
            shutil.rmtree(workspace, ignore_errors=True)
