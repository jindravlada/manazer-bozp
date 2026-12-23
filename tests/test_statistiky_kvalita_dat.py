"""Kvalita dat.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
Záložka jen diagnostikuje. Evidenci, úkoly ani měsíční vstupy nemění.
"""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QApplication, QHeaderView, QLabel, QPushButton

from core.version import APP_VERSION
from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    STAV_HOSPITALIZACE_NEZJISTENO,
)
from moduly.nastaveni.constants.workplace_hierarchy_constants import (
    WORKPLACE_ITEM_TYPE_OPERATION,
    WORKPLACE_ITEM_TYPE_WORKPLACE,
)
from moduly.statistiky.jadro.dny_dpn import STAV_NEUPLNY as STAV_VYPOCTU_NEUPLNY
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3, DRUH_SMRTELNY
from moduly.statistiky.jadro.hospitalizace import (
    DUVOD_HOSPITALIZACE_BEZ_DELKY,
    DUVOD_NEZNAMA_HOSPITALIZACE,
    DUVOD_ROZPOR_HOSPITALIZACE,
    spocitat_hospitalizaci,
)
from moduly.statistiky.jadro.kvalita_dat import (
    OBLAST_HISTORIE,
    OBLAST_NEJEDNOZNACNE,
    OBLAST_NEMOCI,
    OBLAST_URAZY,
    OBLAST_VSTUPY,
    OBLAST_ZAMESTNANCI,
    STAV_NEUPLNY,
    STAV_ROZPORNY,
    STAV_UPLNY,
    NalezKvality,
    kratky_duvod,
    sestavit_oblast,
)
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nasledky_urazu import (
    DUVOD_NEZJISTENE_UMRTI_URAZU,
    DUVOD_NEZJISTENE_ZSU_URAZU,
    DUVOD_ROZPOR_UMRTI_SMRTELNY,
    DUVOD_UMRTI_URAZU_BEZ_DATA,
    DUVOD_ZSU_URAZU_BEZ_DATA,
    NasledkyPracovnihoUrazu,
    spocitat_nasledky_urazu,
)
from moduly.statistiky.jadro.nemoci import (
    DUVOD_NEZJISTENA_DPN,
    DUVOD_NEZJISTENE_UMRTI,
    DUVOD_NEZJISTENE_ZSU,
    DUVOD_UMRTI_BEZ_DATA,
    DUVOD_ZAZNAM_UMRTI_NEMOCI_NEZJISTENO,
    DUVOD_ZAZNAM_ZSU_NEMOCI_NEZJISTENO,
    DUVOD_ZSU_BEZ_DATA,
    STAV_ANO,
    STAV_NE,
    STAV_NEZJISTENO,
    ObdobiDpnNemoci,
)
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_HODINY,
    DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
)
from moduly.statistiky.jadro.souhrny import DUVOD_CHYBEJICI_UDAJ_SOUHRNU
from moduly.statistiky.sluzby.nemoci_souvisejici import spocitat_evidenci
from moduly.statistiky.sluzby.kvalita_dat import DUVOD_CHYBI_CAS, DUVOD_CHYBI_MISTO
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    DUVOD_NEURCENY_URAZ,
    DUVOD_PREKRYV_KNIHY,
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
)
from moduly.statistiky.sluzby.ziva_evidence import nacti_urazy
from moduly.statistiky.ui.statistiky_page import ZALOZKY

CZ_ISCO = "7223 – Seřizovači a obsluha obráběcích strojů (kromě dřevoobráběcích)"


class StatistikyKvalitaDatTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-kvalita-dat-"))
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
        import moduly.nastaveni.sluzby.settings_service as settings_module
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.kvalita_dat as sluzba
        import moduly.statistiky.sluzby.nemoci_souvisejici as nemoci
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.ui.grafy as grafy_module
        import moduly.statistiky.ui.kvalita_dat as ui_module
        import moduly.statistiky.ui.statistiky_page as page_module

        importlib.reload(accident_module)
        importlib.reload(settings_module)
        importlib.reload(historicka)
        importlib.reload(nemoci)
        importlib.reload(zazemi)
        importlib.reload(sluzba)
        importlib.reload(grafy_module)
        importlib.reload(ui_module)
        importlib.reload(page_module)
        self.accident_service = accident_module.accident_service
        self.settings = settings_module.settings_service
        self.historicka = historicka
        self.nemoci = nemoci
        self.zazemi = zazemi
        self.sluzba = sluzba
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)
        self.obdobi = SledovaneObdobi(date(2026, 6, 1), date(2026, 6, 30))

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _prehled(self, **kwargs):
        parametry = dict(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            dnes=self.dnes,
        )
        parametry.update(kwargs)
        obdobi = parametry.pop("obdobi", self.obdobi)
        return self.sluzba.sestavit_prehled_kvality_dat(obdobi, **parametry)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": "12345",
            "accident_date": date(2026, 6, 15),
            "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
            "dpn_od": date(2026, 6, 16),
            "dpn_do": date(2026, 6, 20),
            "workplace_name": "Hala A",
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=self.dnes,
        ):
            return self.accident_service.create_accident(**data)

    def _uplny_uraz(self, **kwargs):
        data = {
            "pohlavi": "Muž",
            "datum_narozeni": date(1990, 1, 1),
            "den_vzniku_pravniho_vztahu": date(2020, 1, 1),
            "druh_vykonavane_prace": CZ_ISCO,
            "druh_zraneni": "odřenina",
            "zranena_cast_tela": "Levé zápěstí",
            "cinnost_pri_urazu": "údržba",
            "zdroj_urazu": "žebřík",
            "pricina_urazu": "pád",
            "misto_urazu": "dílna",
            "accident_time": "08:30",
            "stav_hospitalizace": STAV_HOSPITALIZACE_NEZJISTENO,
            "zsu_stav": STAV_NEZJISTENO,
            "umrti_dusledek_stav": STAV_NEZJISTENO,
        }
        data.update(kwargs)
        return self._create(**data)

    def _hospitalizace(self, zacatek: date, konec: date) -> list[dict]:
        return [
            {
                "period_id": None,
                "zahajeni": zacatek,
                "ukonceni": konec,
                "odstranit": False,
            }
        ]

    def test_jadro_rozlisi_uplne_neuplne_a_rozporne(self) -> None:
        oblast = sestavit_oblast(
            "zkouska",
            "Zkouška",
            (
                NalezKvality("A", STAV_UPLNY, ()),
                NalezKvality("B", STAV_NEUPLNY, ("Chybí údaj.",)),
                NalezKvality("C", STAV_ROZPORNY, ("Rozpor.",)),
            ),
        )
        self.assertEqual(oblast.celkem, 3)
        self.assertEqual(oblast.uplne, 1)
        self.assertEqual(oblast.neuplne, 1)
        self.assertEqual(oblast.rozporne, 1)
        self.assertEqual(oblast.uplnost, 1 / 3)
        self.assertEqual(len(oblast.nalezy), 2)
        self.assertEqual(oblast.duvody[0][1], 1)

    def test_uraz_ukaze_chybejici_udaje_a_identifikaci(self) -> None:
        uraz = self._create()
        oblast = self._prehled().oblast(OBLAST_URAZY)
        self.assertEqual(oblast.celkem, 1)
        self.assertEqual(oblast.neuplne, 1)
        self.assertEqual(oblast.uplne, 0)
        self.assertLess(oblast.uplnost, 1)
        nalez = oblast.nalezy[0]
        self.assertIn(uraz.number, nalez.identifikace)
        self.assertIn("15.06.2026", nalez.identifikace)
        self.assertEqual(nalez.stav, STAV_NEUPLNY)
        self.assertIn("Chybí pohlaví.", nalez.duvody)
        self.assertIn("Chybí CZ-ISCO.", nalez.duvody)
        self.assertNotIn("Stav ztížení společenského uplatnění: nezjištěno.", nalez.duvody)
        self.assertNotIn("Stav úmrtí v důsledku pracovního úrazu: nezjištěno.", nalez.duvody)
        self.assertNotIn(DUVOD_NEZNAMA_HOSPITALIZACE, nalez.duvody)
        self.assertNotIn("U části úrazů", " ".join(nalez.duvody))
        mimo = self._prehled(
            obdobi=SledovaneObdobi(date(2026, 1, 1), date(2026, 1, 31))
        ).oblast(OBLAST_URAZY)
        self.assertEqual(mimo.celkem, 0)

    def test_nejednoznacna_klasifikace_je_rozporna(self) -> None:
        self._create(dpn_od=None, dpn_do=None)
        oblast = self._prehled().oblast(OBLAST_NEJEDNOZNACNE)
        self.assertEqual(oblast.celkem, 1)
        self.assertEqual(oblast.rozporne, 1)
        self.assertEqual(oblast.nalezy[0].stav, STAV_ROZPORNY)
        self.assertTrue(oblast.nalezy[0].duvody)

    def test_historie_najde_neurceny_zaznam_souhrn_a_prekryv(self) -> None:
        davka = self.historicka.zalozit_davku("archiv")
        neurceny = self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2026,
        )
        self.historicka.ulozit_souhrnny_udaj(
            davka_id=davka,
            rok=2025,
            mesic=5,
            pocet_celkem=2,
        )
        oblast = self._prehled().oblast(OBLAST_HISTORIE)
        identifikace = {nalez.identifikace: nalez for nalez in oblast.nalezy}
        self.assertIn(f"Historický úraz {neurceny}", identifikace)
        self.assertIn(
            DUVOD_NEURCENY_URAZ,
            identifikace[f"Historický úraz {neurceny}"].duvody,
        )
        souhrn = self._prehled(
            obdobi=SledovaneObdobi(date(2025, 5, 1), date(2025, 5, 31)),
            rozhodny_den=date(2025, 12, 31),
        ).oblast(OBLAST_HISTORIE)
        self.assertEqual(souhrn.neuplne, 1)
        self.assertIn(DUVOD_CHYBEJICI_UDAJ_SOUHRNU, souhrn.nalezy[0].duvody)
        prekryv = self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2026,
            datum_vzniku=date(2026, 6, 10),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
        )
        self._create(accident_date=date(2026, 6, 10), osobni_cislo="999")
        po_prekryvu = self._prehled().oblast(OBLAST_HISTORIE)
        nalezy = {nalez.identifikace: nalez for nalez in po_prekryvu.nalezy}
        self.assertEqual(nalezy[f"Historický úraz {prekryv}"].stav, STAV_ROZPORNY)
        self.assertIn(DUVOD_PREKRYV_KNIHY, nalezy[f"Historický úraz {prekryv}"].duvody)
        ziva = self._prehled(rezim=REZIM_ZIVA).oblast(OBLAST_HISTORIE)
        self.assertEqual(ziva.celkem, 0)

    def test_historicky_uraz_hlasi_chybejici_misto_a_cas(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("kvalita místa")
        s_charakteristikou = self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2025,
            datum_vzniku=date(2025, 6, 10),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            pracoviste="Hala A",
            charakteristika_pracoviste="výrobní hala",
            doba_od_zacatku_smeny="02:15",
        )
        bez_mista_i_charakteristiky = self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2025,
            datum_vzniku=date(2025, 6, 12),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            pracoviste="Hala C",
            cas_urazu="09:15",
        )
        s_udaji = self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2025,
            datum_vzniku=date(2025, 6, 11),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            pracoviste="Hala B",
            misto_urazu="rampa",
            cas_urazu="08:30",
        )
        oblast = self._prehled(
            obdobi=SledovaneObdobi(date(2025, 6, 1), date(2025, 6, 30)),
            rozhodny_den=date(2025, 12, 31),
            rezim=REZIM_HISTORICKA,
        ).oblast(OBLAST_URAZY)
        nalezy = {nalez.identifikace: nalez for nalez in oblast.nalezy}
        self.assertNotIn(
            DUVOD_CHYBI_MISTO,
            nalezy[f"Historický úraz {s_charakteristikou}"].duvody,
        )
        self.assertIn(
            DUVOD_CHYBI_CAS,
            nalezy[f"Historický úraz {s_charakteristikou}"].duvody,
        )
        self.assertIn(
            DUVOD_CHYBI_MISTO,
            nalezy[f"Historický úraz {bez_mista_i_charakteristiky}"].duvody,
        )
        self.assertNotIn(
            DUVOD_CHYBI_CAS,
            nalezy[f"Historický úraz {bez_mista_i_charakteristiky}"].duvody,
        )
        if f"Historický úraz {s_udaji}" in nalezy:
            self.assertNotIn(
                DUVOD_CHYBI_MISTO,
                nalezy[f"Historický úraz {s_udaji}"].duvody,
            )
            self.assertNotIn(
                DUVOD_CHYBI_CAS,
                nalezy[f"Historický úraz {s_udaji}"].duvody,
            )

    def test_vstupy_rozlisi_chybejici_udaj_a_nulu(self) -> None:
        self.settings.save_worker(first_name="Jan", last_name="Novák")
        prazdne = self._prehled().oblast(OBLAST_VSTUPY)
        self.assertEqual(prazdne.celkem, 1)
        self.assertEqual(prazdne.neuplne, 1)
        self.assertIn(DUVOD_CHYBEJICI_POCET_ZAMESTNANCU, prazdne.nalezy[0].duvody)
        self.assertIn(DUVOD_CHYBEJICI_HODINY, prazdne.nalezy[0].duvody)
        self.zazemi.ulozit_mesicni_vstup(
            2026,
            6,
            prumerny_pocet_zamestnancu=Decimal("0"),
            odpracovane_hodiny=0,
        )
        nula = self._prehled().oblast(OBLAST_VSTUPY)
        self.assertEqual(nula.uplne, 1)
        self.assertEqual(nula.neuplne, 0)
        self.assertEqual(nula.nalezy, ())

    def test_nemoc_s_nezjistenym_stavem_je_neuplna(self) -> None:
        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2026, 6, 15),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NEZJISTENO,
            zsu_stav=STAV_NEZJISTENO,
            umrti_stav=STAV_NEZJISTENO,
        )
        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2026, 6, 16),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NE,
            zsu_stav=STAV_NE,
            umrti_stav=STAV_NE,
        )
        oblast = self._prehled().oblast(OBLAST_NEMOCI)
        self.assertEqual(oblast.celkem, 2)
        self.assertEqual(oblast.uplne, 1)
        self.assertEqual(oblast.neuplne, 1)
        self.assertEqual(oblast.uplnost, 0.5)
        duvody = oblast.nalezy[0].duvody
        self.assertIn(DUVOD_NEZJISTENA_DPN, duvody)
        self.assertNotIn(DUVOD_ZAZNAM_ZSU_NEMOCI_NEZJISTENO, duvody)
        self.assertNotIn(DUVOD_ZAZNAM_UMRTI_NEMOCI_NEZJISTENO, duvody)
        self.assertNotIn(DUVOD_NEZJISTENE_ZSU, duvody)
        self.assertNotIn(DUVOD_NEZJISTENE_UMRTI, duvody)
        mimo = self._prehled(
            obdobi=SledovaneObdobi(date(2026, 1, 1), date(2026, 1, 31))
        ).oblast(OBLAST_NEMOCI)
        self.assertEqual(mimo.celkem, 1)
        self.assertEqual(mimo.neuplne, 1)

    def test_drive_uznana_nemoc_vstoupi_kdyz_nasledek_nebo_dpn_patri_do_obdobi(self) -> None:
        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2025, 11, 10),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NE,
            zsu_stav=STAV_NE,
            umrti_stav=STAV_NE,
        )
        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2025, 11, 11),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_ANO,
            obdobi_dpn=(ObdobiDpnNemoci(date(2026, 6, 10), date(2026, 6, 12)),),
            zsu_stav=STAV_ANO,
            zsu_datum=date(2026, 6, 20),
            umrti_stav=STAV_NE,
        )
        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2025, 11, 12),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NE,
            zsu_stav=STAV_NEZJISTENO,
            umrti_stav=STAV_NE,
        )
        oblast = self._prehled().oblast(OBLAST_NEMOCI)
        self.assertEqual(oblast.celkem, 1)
        self.assertEqual(oblast.uplne, 1)
        self.assertEqual(oblast.neuplne, 0)
        self.assertEqual(oblast.nalezy, ())
        leden = self._prehled(
            obdobi=SledovaneObdobi(date(2026, 1, 1), date(2026, 1, 31))
        ).oblast(OBLAST_NEMOCI)
        self.assertEqual(leden.celkem, 0)

    def test_zamestnanci_k_dnesku_bez_casovych_filtru(self) -> None:
        provoz = self.settings.save_workplace(
            name="Provoz",
            item_type=WORKPLACE_ITEM_TYPE_OPERATION,
        )
        hala = self.settings.save_workplace(
            name="Hala A",
            item_type=WORKPLACE_ITEM_TYPE_WORKPLACE,
            parent_id=provoz.id,
        )
        self.settings.save_worker(
            first_name="Jan",
            last_name="Úplný",
            pohlavi="Muž",
            birth_date=date(1986, 12, 19),
            employment_start_date=date(2016, 12, 19),
            cz_isco=CZ_ISCO,
            workplace_id=hala.id,
            active=True,
        )
        self.settings.save_worker(
            first_name="Eva",
            last_name="Neúplná",
            active=True,
        )
        self.settings.save_worker(
            first_name="Petr",
            last_name="Neaktivní",
            active=False,
        )
        pred = self.settings.get_workers(include_inactive=True)
        oblast = self._prehled().oblast(OBLAST_ZAMESTNANCI)
        po = self.settings.get_workers(include_inactive=True)
        self.assertEqual(len(pred), len(po))
        self.assertEqual(oblast.celkem, 2)
        self.assertEqual(oblast.uplne, 1)
        self.assertEqual(oblast.neuplne, 1)
        self.assertEqual(oblast.nalezy[0].identifikace, "Eva Neúplná")
        self.assertIn("Chybí pohlaví.", oblast.nalezy[0].duvody)
        self.assertIn("Chybí datum narození.", oblast.nalezy[0].duvody)
        self.assertIn("Chybí datum nástupu.", oblast.nalezy[0].duvody)
        self.assertIn("Chybí CZ-ISCO.", oblast.nalezy[0].duvody)
        self.assertIn("Chybí organizační zařazení.", oblast.nalezy[0].duvody)
        jine = self._prehled(
            obdobi=SledovaneObdobi(date(2020, 1, 1), date(2020, 1, 31)),
            rozhodny_den=date(2020, 1, 31),
        ).oblast(OBLAST_ZAMESTNANCI)
        self.assertEqual(jine.celkem, 2)
        self.assertNotIn("19.12.2026", oblast.poznamka)

    def test_zalozka_je_diagnosticka_a_respektuje_filtry(self) -> None:
        uraz = self._create()
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        page.resize(1200, 800)
        page.show()
        self._app.processEvents()
        page.tabs.setCurrentIndex(ZALOZKY.index("Kvalita dat"))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        panel = page.kvalita
        self.assertEqual(panel.oblast.count(), 7)
        self.assertIn("Kvalita dat", [label.text() for label in panel.findChildren(QLabel)])
        self.assertNotIn(
            "Tato část bude doplněna v další etapě.",
            panel.stav.text(),
        )
        self.assertIn("pouze diagnostická", panel.stav.text())
        self.assertIn("volitelný údaj", panel.stav.text())
        self.assertEqual(panel.karty[0].nazev.text(), "Záznamy")
        self.assertEqual(panel.karty[0].hodnota.text(), "1")
        self.assertEqual(panel.karty[0].stav.text(), "")
        self.assertEqual(panel.karty[4].nazev.text(), "Podíl úplných záznamů")
        self.assertTrue(panel.karty[4].nazev.wordWrap())
        self.assertTrue(panel.karty[4].stav.wordWrap())
        self.assertEqual(panel.tabulka.rowCount(), 1)
        self.assertIn(uraz.number, panel.tabulka.item(0, 0).text())
        self.assertEqual(
            panel.tabulka.item(0, 0).data(Qt.ItemDataRole.UserRole),
            uraz.id,
        )
        self.assertTrue(panel.tabulka.item(0, 2).toolTip())
        self.assertEqual(
            panel.tabulka.horizontalHeader().sectionResizeMode(2),
            QHeaderView.ResizeMode.Stretch,
        )
        self.assertEqual(kratky_duvod("Chybí pohlaví."), "Chybí pohlaví")
        skupiny = [popisek for popisek, _pocet in panel.graf._skupiny]
        self.assertIn("Chybí pohlaví", skupiny)
        self.assertNotIn("Nezjištěný stav hospitalizace", skupiny)
        self.assertNotIn(DUVOD_NEZNAMA_HOSPITALIZACE, skupiny)
        self.assertLessEqual(
            panel.oblast.width(),
            panel.oblast.sizeHint().width() + 12,
        )
        tlacitka = [tlacitko.text() for tlacitko in panel.findChildren(QPushButton)]
        self.assertFalse(any("Opravit" in text or "Doplnit" in text for text in tlacitka))
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 1, 31))
        page.refresh()
        self._app.processEvents()
        self.assertEqual(panel.karty[0].hodnota.text(), "0")
        self.assertEqual(panel.prazdna_tabulka.text(), "Pro vybrané období nejsou dostupné záznamy")
        page.od.setDate(QDate(2026, 6, 1))
        page.do.setDate(QDate(2026, 6, 30))
        page.refresh()
        panel.oblast.setCurrentIndex(panel.oblast.findData(OBLAST_NEJEDNOZNACNE))
        self._app.processEvents()
        self.assertEqual(panel.prazdna_tabulka.text(), "Nebyly zjištěny žádné nedostatky")
        panel.oblast.setCurrentIndex(panel.oblast.findData(OBLAST_ZAMESTNANCI))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        self.assertFalse(page.ovladani.isEnabled())
        self.assertFalse(page.prepocitat_btn.isEnabled())
        self.assertEqual(panel.stav.text().count("19.12.2026"), 1)
        self.assertEqual(panel.prazdna_tabulka.text(), "Nejsou evidováni žádní aktivní zaměstnanci")
        panel.oblast.setCurrentIndex(panel.oblast.findData(OBLAST_URAZY))
        self._app.processEvents()
        self.assertFalse(page.ovladani.isHidden())
        self.assertTrue(page.ovladani.isEnabled())
        self.assertTrue(page.prepocitat_btn.isEnabled())
        self.assertEqual(APP_VERSION, "4.4.0")
        page.deleteLater()

    def test_dvojklik_otevre_existujici_editor(self) -> None:
        uraz = self._create()
        worker = self.settings.save_worker(first_name="Eva", last_name="Neúplná")
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Kvalita dat"))
        panel = page.kvalita
        with patch(
            "moduly.statistiky.ui.kvalita_dat.AccidentDialog"
        ) as accident_dialog, patch(
            "moduly.statistiky.ui.kvalita_dat.exec_maximized"
        ) as execute:
            dialog = accident_dialog.return_value
            dialog.was_saved = True
            panel._otevrit_uraz(uraz.id)
            accident_dialog.assert_called_once()
            execute.assert_called_once()
        with patch(
            "moduly.statistiky.ui.kvalita_dat.ThpWorkerDialog"
        ) as worker_dialog:
            worker_dialog.return_value.exec.return_value = True
            panel._otevrit_zamestnance(worker.id)
            worker_dialog.assert_called_once()
        page.deleteLater()

    def test_nezjisteno_a_ne_u_nasledku_nejsou_nalez_kvality(self) -> None:
        self._uplny_uraz()
        self._uplny_uraz(
            osobni_cislo="2",
            stav_hospitalizace=STAV_HOSPITALIZACE_NE,
            zsu_stav=STAV_NE,
            umrti_dusledek_stav=STAV_NE,
        )
        oblast = self._prehled().oblast(OBLAST_URAZY)
        self.assertEqual(oblast.celkem, 2)
        self.assertEqual(oblast.uplne, 2)
        self.assertEqual(oblast.neuplne, 0)
        self.assertEqual(oblast.uplnost, 1)
        self.assertEqual(oblast.nalezy, ())

        nactene = nacti_urazy(self.obdobi, rozhodny_den=self.dnes)
        hospitalizace = spocitat_hospitalizaci(
            tuple(polozka.uraz for polozka in nactene),
            self.obdobi,
            rozhodny_den=self.dnes,
        )
        self.assertEqual(hospitalizace.pocet_urazu.stav, STAV_VYPOCTU_NEUPLNY)
        self.assertIn(DUVOD_NEZNAMA_HOSPITALIZACE, hospitalizace.pocet_urazu.duvod or "")
        nasledky = spocitat_nasledky_urazu(
            tuple(polozka.nasledky for polozka in nactene),
            self.obdobi,
            rozhodny_den=self.dnes,
        )
        self.assertEqual(nasledky.pocet_zsu.stav, STAV_VYPOCTU_NEUPLNY)
        self.assertEqual(nasledky.pocet_zsu.duvod, DUVOD_NEZJISTENE_ZSU_URAZU)
        self.assertEqual(nasledky.pocet_umrti.duvod, DUVOD_NEZJISTENE_UMRTI_URAZU)

        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2026, 6, 15),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NE,
            zsu_stav=STAV_NEZJISTENO,
            umrti_stav=STAV_NEZJISTENO,
        )
        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2026, 6, 16),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NE,
            zsu_stav=STAV_NE,
            umrti_stav=STAV_NE,
        )
        nemoci = self._prehled().oblast(OBLAST_NEMOCI)
        self.assertEqual(nemoci.celkem, 2)
        self.assertEqual(nemoci.uplne, 2)
        self.assertEqual(nemoci.nalezy, ())
        vypocet = spocitat_evidenci(self.obdobi, rozhodny_den=self.dnes)
        self.assertIn(DUVOD_NEZJISTENE_ZSU, vypocet.pocet_zsu.duvod or "")
        self.assertIn(DUVOD_NEZJISTENE_UMRTI, vypocet.pocet_umrti.duvod or "")

    def test_stav_ano_kontroluje_potrebne_udaje(self) -> None:
        bez_udaju = self._uplny_uraz(
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            zsu_stav=STAV_ANO,
            umrti_dusledek_stav=STAV_ANO,
        )
        oblast = self._prehled().oblast(OBLAST_URAZY)
        nalez = next(item for item in oblast.nalezy if bez_udaju.number in item.identifikace)
        self.assertEqual(nalez.stav, STAV_NEUPLNY)
        self.assertIn(DUVOD_HOSPITALIZACE_BEZ_DELKY, nalez.duvody)
        self.assertIn(DUVOD_ZSU_URAZU_BEZ_DATA, nalez.duvody)
        self.assertIn(DUVOD_UMRTI_URAZU_BEZ_DATA, nalez.duvody)

        uplny = self._uplny_uraz(
            osobni_cislo="2",
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=self._hospitalizace(date(2026, 6, 17), date(2026, 6, 18)),
            zsu_stav=STAV_ANO,
            zsu_datum=date(2026, 6, 21),
            umrti_dusledek_stav=STAV_NE,
        )
        po = self._prehled().oblast(OBLAST_URAZY)
        self.assertFalse(any(uplny.number in item.identifikace for item in po.nalezy))

        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2026, 6, 15),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NE,
            zsu_stav=STAV_ANO,
            umrti_stav=STAV_ANO,
        )
        nemoc = self._prehled().oblast(OBLAST_NEMOCI).nalezy[0]
        self.assertEqual(nemoc.stav, STAV_NEUPLNY)
        self.assertIn(DUVOD_ZSU_BEZ_DATA, nemoc.duvody)
        self.assertIn(DUVOD_UMRTI_BEZ_DATA, nemoc.duvody)

    def test_rozpory_nasledku_zustavaji_v_diagnostice(self) -> None:
        uraz = self._uplny_uraz(
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace=self._hospitalizace(date(2026, 6, 17), date(2026, 6, 18)),
            zsu_stav=STAV_NE,
            umrti_dusledek_stav=STAV_NE,
        )
        import sqlite3

        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accidents SET stav_hospitalizace = ? WHERE id = ?",
                (STAV_HOSPITALIZACE_NE, uraz.id),
            )
            connection.commit()
        finally:
            connection.close()
        hospitalizace = self._prehled().oblast(OBLAST_NEJEDNOZNACNE)
        nalez = next(item for item in hospitalizace.nalezy if uraz.number in item.identifikace)
        self.assertEqual(nalez.stav, STAV_ROZPORNY)
        self.assertIn(DUVOD_ROZPOR_HOSPITALIZACE, nalez.duvody)

        smrtelny = self._uplny_uraz(
            osobni_cislo="2",
            druh_urazu=DRUH_SMRTELNY,
            dpn_od=None,
            dpn_do=None,
            umrti_dusledek_stav=STAV_NE,
        )
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accidents SET umrti_dusledek_stav = ? WHERE id = ?",
                (STAV_NE, smrtelny.id),
            )
            connection.commit()
        finally:
            connection.close()
        rozpory = self._prehled().oblast(OBLAST_NEJEDNOZNACNE)
        nalez_umrti = next(
            item for item in rozpory.nalezy if smrtelny.number in item.identifikace
        )
        self.assertEqual(nalez_umrti.stav, STAV_ROZPORNY)
        self.assertIn(DUVOD_ROZPOR_UMRTI_SMRTELNY, nalez_umrti.duvody)
