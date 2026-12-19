"""Vyšetřování a opatření.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCharts import QBarCategoryAxis
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QScrollArea

from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_HISTORICKA, REZIM_SPOLECNA
from moduly.statistiky.sluzby.vysetrovani_opatreni import (
    ZOBRAZENI_OPATRENI,
    ZOBRAZENI_VYVOJ,
    sestavit_prehled_vysetrovani_opatreni,
)
from moduly.statistiky.ui.statistiky_page import ZALOZKY
from moduly.ukoly.constants import TASK_TYPE_CORRECTIVE
from moduly.vysetrovani_mu.constants import (
    MU_STATUS_ODLOZENO,
    SOURCE_TYPE_ACCIDENT,
)


class StatistikyUi126Test(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="statistiky-ui-126-"))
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
        import moduly.statistiky.sluzby.historicka_evidence as historicka
        import moduly.statistiky.sluzby.statisticke_zazemi as zazemi
        import moduly.statistiky.sluzby.vysetrovani_opatreni as prehled_module
        import moduly.statistiky.sluzby.ziva_evidence as ziva_module
        import moduly.statistiky.ui.grafy as grafy_module
        import moduly.statistiky.ui.statistiky_page as page_module
        import moduly.statistiky.ui.vysetrovani_opatreni as prehled_ui
        import moduly.ukoly.sluzby.task_service as task_module

        mu_module = importlib.import_module(
            "moduly.vysetrovani_mu.sluzby.mu_investigation_service"
        )

        importlib.reload(accident_module)
        importlib.reload(historicka)
        importlib.reload(zazemi)
        importlib.reload(ziva_module)
        importlib.reload(task_module)
        importlib.reload(mu_module)
        importlib.reload(prehled_module)
        importlib.reload(grafy_module)
        importlib.reload(prehled_ui)
        importlib.reload(page_module)
        self.accident_service = accident_module.accident_service
        self.historicka = historicka
        self.zazemi = zazemi
        self.task_service = task_module.task_service
        self.mu = mu_module.mu_investigation_service
        self.page_module = page_module
        self.dnes = date(2026, 12, 19)

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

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

    def _prehled(self, **kwargs):
        parametry = dict(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
        )
        parametry.update(kwargs)
        return sestavit_prehled_vysetrovani_opatreni(
            SledovaneObdobi(date(2026, 1, 1), self.dnes),
            **parametry,
        )

    def _vysetrovani(self, accident_id, **kwargs):
        data = dict(
            title="Vyšetřování úrazu",
            event_character="Úraz",
            source_type=SOURCE_TYPE_ACCIDENT,
            source_id=accident_id,
            started_at=date(2026, 6, 16),
        )
        data.update(kwargs)
        return self.mu.create_investigation(**data)

    def _uzavrit(self, investigation_id, datum: str) -> None:
        self.mu.close_investigation(
            investigation_id,
            conclusion="Vyšetřování uzavřeno.",
            zaver_json=json.dumps(
                {"uzavreni_datum": datum, "uzavreni_vedouci": "Eva Nováková"}
            ),
        )

    def test_spis_knihy_neni_evidovane_vysetrovani(self) -> None:
        uraz = self._create()
        from moduly.kniha_urazu.sluzby.investigation_service import investigation_service

        investigation_service.get_or_create(uraz.id)
        prehled = self._prehled()
        self.assertEqual(prehled.pocet_urazu, 1)
        self.assertEqual(prehled.urazy_bez_vysetrovani, 1)
        self.assertEqual(prehled.urazy_s_vysetrovanim, 0)
        self.assertIn("není automaticky nesplnění právní povinnosti", prehled.informace)

    def test_odlozene_je_rozpracovane_a_uvedene_zvlast(self) -> None:
        uraz = self._create()
        self._vysetrovani(uraz.id, status=MU_STATUS_ODLOZENO)
        prehled = self._prehled()
        self.assertEqual(prehled.urazy_s_vysetrovanim, 1)
        self.assertEqual(prehled.vysetrovani_rozpracovana, 1)
        self.assertEqual(prehled.vysetrovani_odlozena, 1)
        self.assertEqual(prehled.urazy_s_dokoncenym, 0)

    def test_vice_vysetrovani_zapocte_uraz_jednou(self) -> None:
        uraz = self._create()
        prvni = self._vysetrovani(uraz.id)
        self._uzavrit(prvni.id, "2026-06-20")
        self._vysetrovani(uraz.id, title="Druhé vyšetřování")
        prehled = self._prehled()
        self.assertEqual(prehled.urazy_s_vysetrovanim, 1)
        self.assertEqual(prehled.urazy_s_dokoncenym, 0)
        self.assertEqual(prehled.vysetrovani_dokoncena, 1)
        self.assertEqual(prehled.vysetrovani_rozpracovana, 1)

    def test_dokonceni_po_rozhodnem_dni_jeste_neni_dokoncene(self) -> None:
        uraz = self._create()
        vysetrovani = self._vysetrovani(uraz.id)
        self._uzavrit(vysetrovani.id, "2026-12-10")
        prehled = self._prehled(rozhodny_den=date(2026, 12, 1))
        self.assertEqual(prehled.vysetrovani_dokoncena, 0)
        self.assertEqual(prehled.vysetrovani_rozpracovana, 1)
        self.assertEqual(prehled.urazy_s_dokoncenym, 0)

    def test_historicky_uraz_bez_udaju_je_nezjisteny(self) -> None:
        self.zazemi.ulozit_hranici_zive_evidence(date(2026, 1, 1))
        davka = self.historicka.zalozit_davku("bez vysetrovani")
        self.historicka.ulozit_historicky_uraz(
            davka_id=davka,
            rok_vzniku=2025,
            datum_vzniku=date(2025, 3, 10),
            druh_urazu=DRUH_S_DPN_DELSI_NEZ_3,
            dpn_stav="Ano",
            dpn_od=date(2025, 3, 11),
            dpn_do=date(2025, 3, 20),
        )
        prehled = sestavit_prehled_vysetrovani_opatreni(
            SledovaneObdobi(date(2025, 1, 1), date(2025, 12, 31)),
            rozhodny_den=self.dnes,
            rezim=REZIM_HISTORICKA,
            profil=STANDARDNI_STATISTIKA,
        )
        self.assertEqual(prehled.pocet_urazu, 1)
        self.assertEqual(prehled.urazy_nezjistene, 1)
        self.assertEqual(prehled.urazy_bez_vysetrovani, 0)
        self.assertIsNone(prehled.pocet_opatreni)
        self.assertEqual(prehled.podil_splnenych, "Nedostupné")
        self.assertNotEqual(prehled.podil_splnenych, "0")

    def test_opatreni_termin_kontrola_a_duplicita(self) -> None:
        uraz = self._create()
        self.task_service.create_task(
            "Splněné v termínu",
            due_date=date(2026, 7, 1),
            completed=True,
            completed_date=date(2026, 6, 28),
            source_module="kniha_urazu_opatreni",
            source_record_id=uraz.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        self.task_service.create_task(
            "Po termínu",
            due_date=date(2026, 7, 1),
            source_module="kniha_urazu_opatreni",
            source_record_id=uraz.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        self.task_service.create_task(
            "Čeká na kontrolu",
            due_date=date(2026, 12, 31),
            completed=True,
            completed_date=date(2026, 12, 1),
            source_module="kniha_urazu_opatreni",
            source_record_id=uraz.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=True,
        )
        self.task_service.create_task(
            "Bez termínu",
            source_module="kniha_urazu_opatreni",
            source_record_id=uraz.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        self.task_service.create_task(
            "Zrušené",
            due_date=date(2026, 7, 1),
            canceled=True,
            source_module="kniha_urazu_opatreni",
            source_record_id=uraz.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        prehled = self._prehled(zobrazeni=ZOBRAZENI_OPATRENI)
        self.assertEqual(prehled.pocet_opatreni, 4)
        self.assertEqual(prehled.opatreni_splnena, 1)
        self.assertEqual(prehled.opatreni_nesplnena_po_terminu, 1)
        self.assertEqual(prehled.opatreni_nesplnena_v_terminu, 1)
        self.assertEqual(prehled.opatreni_ceka_kontrola, 1)
        self.assertEqual(prehled.podil_splnenych, "25,00 %")
        self.assertEqual(prehled.podil_v_terminu, "50,00 %")
        vyvoj = self._prehled(zobrazeni=ZOBRAZENI_VYVOJ)
        self.assertTrue(vyvoj.body)
        self.assertEqual(vyvoj.body[-1].hodnota, 1)

    def test_duplicitni_vazba_opatreni_se_zapocte_jednou(self) -> None:
        from core.database.session import transaction
        from core.shared.constants import ENTITY_FINDING, ENTITY_MU_INVESTIGATION
        from core.shared.modely.finding import Finding

        uraz = self._create()
        vysetrovani = self._vysetrovani(uraz.id)
        with transaction() as session:
            finding = Finding(
                entity_type=ENTITY_MU_INVESTIGATION,
                entity_id=vysetrovani.id,
                description="Zjištění",
            )
            session.add(finding)
            session.flush()
            finding_id = finding.id
        ukol = self.task_service.create_task(
            "Opatření ze zjištění",
            due_date=date(2026, 12, 31),
            source_module=ENTITY_FINDING,
            source_record_id=finding_id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        with transaction() as session:
            zaznam = session.get(Finding, finding_id)
            zaznam.task_id = ukol.id
        prehled = self._prehled()
        self.assertEqual(prehled.pocet_opatreni, 1)

    def test_chybejici_datum_splneni_neni_nula(self) -> None:
        from core.database.session import transaction
        from moduly.ukoly.modely.task import Task

        uraz = self._create()
        ukol = self.task_service.create_task(
            "Splněné bez data",
            due_date=date(2026, 7, 1),
            completed=True,
            completed_date=date(2026, 6, 28),
            source_module="kniha_urazu_opatreni",
            source_record_id=uraz.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        with transaction() as session:
            zaznam = session.get(Task, ukol.id)
            zaznam.completed_date = None
        vyvoj = self._prehled(zobrazeni=ZOBRAZENI_VYVOJ)
        self.assertEqual(vyvoj.body, ())
        self.assertEqual(vyvoj.radky[0][1], "Nedostupné")
        self.assertNotEqual(vyvoj.radky[0][1], "0")

    def test_zalozka_graf_a_maximalizace(self) -> None:
        uraz = self._create()
        vysetrovani = self._vysetrovani(uraz.id)
        self._uzavrit(vysetrovani.id, "2026-06-20")
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 12, 19))
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Vyšetřování a opatření"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        panel = page.vysetrovani
        self.assertTrue(panel.graf.isVisible())
        self.assertGreater(panel.tabulka.rowCount(), 0)
        self.assertLessEqual(panel.graf.maximumHeight(), 480)
        self.assertEqual(panel.graf._nadpis, "Stav vyšetřování pracovních úrazů")
        self.assertEqual(panel.tabulka.item(0, 0).toolTip(), panel.tabulka.item(0, 0).text())
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(panel.graf)
        QApplication.processEvents()
        self.assertIsNot(okno.graf, panel.graf)
        okno.close()
        scroll.deleteLater()
        page.deleteLater()

    def _barvy_sloupcu(self, graf):
        nalezene = []

        def projit(item):
            deti = [
                dite
                for dite in item.childItems()
                if type(dite).__name__ == "QGraphicsRectItem" and dite.rect().height() > 8
            ]
            if len(deti) == len(graf._skupiny):
                nalezene.extend(deti)
                return
            for dite in item.childItems():
                projit(dite)

        projit(graf.chart())
        nalezene.sort(key=lambda item: item.rect().y(), reverse=True)
        return [item.brush().color().name() for item in nalezene]

    def test_grafy_razeni_barvy_legenda_a_kumulace(self) -> None:
        prvni = self._create()
        druhe = self._create(osobni_cislo="2")
        treti = self._create(osobni_cislo="3")
        dokoncene = self._vysetrovani(prvni.id)
        self._uzavrit(dokoncene.id, "2026-06-20")
        self._vysetrovani(druhe.id)
        self.task_service.create_task(
            "Splněné",
            due_date=date(2026, 7, 1),
            completed=True,
            completed_date=date(2026, 6, 28),
            source_module="kniha_urazu_opatreni",
            source_record_id=prvni.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        self.task_service.create_task(
            "V termínu",
            due_date=date(2026, 12, 31),
            source_module="kniha_urazu_opatreni",
            source_record_id=druhe.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        self.task_service.create_task(
            "Po termínu",
            due_date=date(2026, 7, 1),
            source_module="kniha_urazu_opatreni",
            source_record_id=treti.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        self.task_service.create_task(
            "Splněné po rozhodném dni",
            due_date=date(2026, 12, 31),
            completed=True,
            completed_date=date(2026, 12, 20),
            source_module="kniha_urazu_opatreni",
            source_record_id=prvni.id,
            task_type=TASK_TYPE_CORRECTIVE,
            requires_verification=False,
        )
        page = self.page_module.StatistikyPage(dnes=self.dnes)
        page.od.setDate(QDate(2026, 1, 1))
        page.do.setDate(QDate(2026, 12, 31))
        page.rozhodny.setDate(QDate(2026, 12, 19))
        page.refresh()
        page.tabs.setCurrentIndex(ZALOZKY.index("Vyšetřování a opatření"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.resize(1280, 800)
        scroll.setWidget(page)
        scroll.show()
        QApplication.processEvents()
        panel = page.vysetrovani
        osa = next(
            osa
            for osa in panel.graf.chart().axes()
            if isinstance(osa, QBarCategoryAxis)
        )
        kategorie = list(osa.categories())
        pocty = {nazev: pocet for nazev, pocet in panel.graf._skupiny}
        self.assertEqual(kategorie[-1], max(pocty, key=pocty.get))
        self.assertEqual(
            [pocty[nazev] for nazev in reversed(kategorie)],
            sorted(pocty.values(), reverse=True),
        )
        self.assertEqual(panel.graf.chart().series()[0].barSets()[0].label(), "Pracovní úrazy")
        barvy = dict(zip(kategorie, self._barvy_sloupcu(panel.graf)))
        self.assertEqual(barvy["S dokončeným vyšetřováním"], "#047857")
        self.assertEqual(barvy["S rozpracovaným vyšetřováním"], "#d97706")
        self.assertEqual(barvy["Bez evidovaného vyšetřování"], "#9ca3af")
        from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

        okno = otevrit_maximalizovany_graf(panel.graf)
        QApplication.processEvents()
        self.assertEqual(
            okno.graf.chart().series()[0].barSets()[0].label(),
            "Pracovní úrazy",
        )
        self.assertEqual(
            dict(zip(kategorie, self._barvy_sloupcu(okno.graf))),
            barvy,
        )
        okno.close()

        panel.zobrazeni.setCurrentIndex(panel.zobrazeni.findData(ZOBRAZENI_OPATRENI))
        QApplication.processEvents()
        self.assertEqual(
            panel.graf.chart().series()[0].barSets()[0].label(),
            "Nápravná opatření",
        )
        osa_opatreni = next(
            osa
            for osa in panel.graf.chart().axes()
            if isinstance(osa, QBarCategoryAxis)
        )
        kategorie_opatreni = list(osa_opatreni.categories())
        barvy_opatreni = dict(zip(kategorie_opatreni, self._barvy_sloupcu(panel.graf)))
        self.assertEqual(barvy_opatreni["Splněná"], "#047857")
        self.assertEqual(barvy_opatreni["Nesplněná v termínu"], "#d97706")
        self.assertEqual(barvy_opatreni["Nesplněná po termínu"], "#be123c")
        okno = otevrit_maximalizovany_graf(panel.graf)
        QApplication.processEvents()
        self.assertEqual(
            okno.graf.chart().series()[0].barSets()[0].label(),
            "Nápravná opatření",
        )
        self.assertEqual(
            dict(
                zip(
                    kategorie_opatreni,
                    self._barvy_sloupcu(okno.graf),
                )
            ),
            barvy_opatreni,
        )
        self.assertFalse(okno.pixmap_grafu().isNull())
        okno.close()

        panel.zobrazeni.setCurrentIndex(panel.zobrazeni.findData(ZOBRAZENI_VYVOJ))
        QApplication.processEvents()
        self.assertEqual(
            panel.graf._nadpis,
            "Kumulativní vývoj plnění nápravných opatření",
        )
        self.assertEqual(panel.tabulka.item(panel.tabulka.rowCount() - 1, 0).text(), "Prosinec")
        self.assertEqual(panel.tabulka.item(panel.tabulka.rowCount() - 1, 1).text(), "1")
        self.assertEqual(
            panel.tabulka.item(panel.tabulka.rowCount() - 1, 2).text(),
            "Opatření splněná do 19.12.2026.",
        )
        vyvoj = sestavit_prehled_vysetrovani_opatreni(
            SledovaneObdobi(date(2026, 1, 1), date(2026, 12, 31)),
            rozhodny_den=date(2026, 12, 19),
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            zobrazeni=ZOBRAZENI_VYVOJ,
        )
        self.assertEqual(vyvoj.nazev_grafu, "Kumulativní vývoj plnění nápravných opatření")
        self.assertEqual(vyvoj.body[-1].hodnota, 1)
        self.assertIn("19.12.2026", vyvoj.body[-1].doplnek)
        scroll.deleteLater()
        page.deleteLater()
