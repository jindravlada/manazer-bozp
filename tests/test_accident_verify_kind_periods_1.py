"""Úkol ověření druhu úrazu podle celkové DPN a souvislé hospitalizace.

Test pracuje jen v dočasném domovském adresáři.
"""

from __future__ import annotations

import importlib
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from core.shared.working_days import add_czech_workdays
from moduly.kniha_urazu.modely.accident import STAV_HOSPITALIZACE_ANO
from moduly.kniha_urazu.sluzby.accident_service import TEXT_UKOLU_OVERENI_DRUHU
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    duvody_overeni_druhu,
)


KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
KIND_SERIOUS = "závažný pracovní úraz (hospitalizace více než 5 po sobě jdoucích dnů)"
KIND_FATAL = "smrtelný"


class UkolOvereniDruhuObdobiTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="verify-kind-periods-"))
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
        from moduly.kniha_urazu.sluzby.accident_service import accident_service
        from moduly.ukoly.sluzby.task_service import task_service

        self.accidents = accident_service
        self.tasks = task_service

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_duvody_rozlisuji_predpis_a_neuplne_udaje(self) -> None:
        starsi = duvody_overeni_druhu(
            druh_urazu=KIND_OVER_3,
            accident_date=date(2025, 12, 31),
            celkova_delka_dpn=10,
            ma_dpn=True,
            nejdelsi_hospitalizace=10,
            hospitalizace_ma_obdobi=True,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace_neplatna=False,
        )
        self.assertEqual(len(starsi.texty), 1)
        self.assertIn("201/2010", starsi.texty[0])
        novy = duvody_overeni_druhu(
            druh_urazu=KIND_OVER_3,
            accident_date=date(2026, 1, 1),
            celkova_delka_dpn=10,
            ma_dpn=True,
            nejdelsi_hospitalizace=6,
            hospitalizace_ma_obdobi=True,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace_neplatna=False,
        )
        self.assertIn("322/2025", novy.texty[0])
        self.assertFalse(
            duvody_overeni_druhu(
                druh_urazu=KIND_SERIOUS,
                accident_date=date(2026, 1, 1),
                celkova_delka_dpn=2,
                ma_dpn=True,
                nejdelsi_hospitalizace=10,
                hospitalizace_ma_obdobi=True,
                stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                hospitalizace_neplatna=False,
            ).nesoulad
        )
        neuplne = duvody_overeni_druhu(
            druh_urazu=KIND_OVER_3,
            accident_date=date(2026, 1, 1),
            celkova_delka_dpn=10,
            ma_dpn=True,
            nejdelsi_hospitalizace=0,
            hospitalizace_ma_obdobi=False,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            hospitalizace_neplatna=False,
        )
        self.assertFalse(neuplne.nesoulad)
        self.assertTrue(neuplne.neuplne_udaje)

    def test_opakovana_dpn_nedovolí_dokoncit_kratkou_prvotni(self) -> None:
        saved = self.accidents.create_accident(
            year=2025,
            jmeno_prijmeni="Starší úraz",
            accident_date=date(2025, 12, 1),
            dpn_od=date(2025, 12, 1),
            dpn_do=date(2025, 12, 3),
            druh_urazu=KIND_UP_TO_3,
            opakovane_dpn=[self._dpn(date(2026, 1, 5), date(2026, 1, 6))],
        )
        ukoly = self._ukoly(saved.id)
        self.assertEqual(len(ukoly), 1)
        self.assertFalse(ukoly[0].completed)
        self.assertIn("trvá 5 kalendářních dnů", ukoly[0].description)
        self.assertIn(TEXT_UKOLU_OVERENI_DRUHU, ukoly[0].description)
        self.assertEqual(ukoly[0].priority, "Vysoká")
        termin = ukoly[0].due_date
        self.assertFalse(self.accidents.get_by_id(saved.id).closed)
        self.accidents.synchronizovat_ukoly_overeni_druhu(rozhodny_den=date(2026, 6, 1))
        znovu = self._ukoly(saved.id)
        self.assertEqual(len(znovu), 1)
        self.assertEqual(znovu[0].id, ukoly[0].id)
        self.assertEqual(znovu[0].due_date, termin)
        self.assertEqual(znovu[0].priority, "Vysoká")

    def test_vic_duvodu_dokonceni_a_znovuaktivace(self) -> None:
        zjisteni = date(2026, 6, 10)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=zjisteni,
        ):
            saved = self.accidents.create_accident(
                year=2026,
                jmeno_prijmeni="Dva důvody",
                accident_date=date(2026, 2, 1),
                dpn_od=date(2026, 2, 1),
                dpn_do=date(2026, 2, 10),
                druh_urazu=KIND_UP_TO_3,
                stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                opakovane_dpn=[],
                hospitalizace=[self._hosp(date(2026, 2, 1), date(2026, 2, 6))],
            )
        ukoly = self._ukoly(saved.id)
        self.assertEqual(len(ukoly), 1)
        self.assertIn("trvá 10 kalendářních dnů", ukoly[0].description)
        self.assertIn("322/2025", ukoly[0].description)
        self.assertIn(TEXT_UKOLU_OVERENI_DRUHU, ukoly[0].description)
        self.assertEqual(ukoly[0].priority, "Vysoká")
        self.assertEqual(ukoly[0].due_date, date(2026, 6, 11))
        self.assertFalse(saved.closed)
        self.accidents.synchronizovat_ukoly_overeni_druhu(rozhodny_den=date(2026, 6, 15))
        self.assertEqual(self._ukoly(saved.id)[0].due_date, date(2026, 6, 11))

        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=zjisteni,
        ):
            hotovo = self.accidents.update_accident(
                saved.id,
                druh_urazu=KIND_OVER_3,
                stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                opakovane_dpn=[],
                hospitalizace=[
                    self._hosp(date(2026, 2, 1), date(2026, 2, 5), self._hosp_id(saved.id))
                ],
            )
        self.assertFalse(hotovo.closed)
        dokonceny = self._ukoly(saved.id)[0]
        self.assertTrue(dokonceny.completed)
        self.assertEqual(dokonceny.id, ukoly[0].id)
        self.assertEqual(dokonceny.due_date, date(2026, 6, 11))
        self.assertNotIn("Důvody ověření:", dokonceny.description)

        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=date(2026, 6, 12),
        ):
            self.accidents.update_accident(
                saved.id,
                druh_urazu=KIND_OVER_3,
                stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
                opakovane_dpn=[],
                hospitalizace=[
                    self._hosp(date(2026, 2, 1), date(2026, 2, 8), self._hosp_id(saved.id))
                ],
            )
        znovu = self._ukoly(saved.id)
        self.assertEqual(len(znovu), 1)
        self.assertEqual(znovu[0].id, ukoly[0].id)
        self.assertFalse(znovu[0].completed)
        self.assertIn("trvala 8 kalendářních dnů", znovu[0].description)
        self.assertEqual(znovu[0].priority, "Vysoká")
        self.assertEqual(znovu[0].due_date, date(2026, 6, 15))

    def test_plynuti_casu_a_uzavreny_uraz(self) -> None:
        dnes = date.today()
        zacatek = dnes - timedelta(days=4)
        saved = self.accidents.create_accident(
            year=dnes.year,
            jmeno_prijmeni="Probíhá",
            accident_date=zacatek,
            dpn_od=zacatek,
            druh_urazu=KIND_OVER_3,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[self._hosp(zacatek, None)],
        )
        self.assertEqual(self._ukoly(saved.id), [])
        self.accidents.synchronizovat_ukoly_overeni_druhu(rozhodny_den=dnes + timedelta(days=1))
        ukoly = self._ukoly(saved.id)
        self.assertEqual(len(ukoly), 1)
        self.assertFalse(ukoly[0].completed)
        self.assertIn("trvala 6 kalendářních dnů", ukoly[0].description)
        self.assertEqual(ukoly[0].priority, "Vysoká")
        termin = add_czech_workdays(dnes + timedelta(days=1), 1)
        self.assertEqual(ukoly[0].due_date, termin)
        self.accidents.synchronizovat_ukoly_overeni_druhu(
            rozhodny_den=dnes + timedelta(days=3)
        )
        self.assertEqual(self._ukoly(saved.id)[0].due_date, termin)

        ulozeny = self.accidents.get_by_id(saved.id)
        ulozeny.closed = True
        self.accidents.repository.update(ulozeny)
        self.accidents.synchronizovat_ukoly_overeni_druhu(rozhodny_den=dnes + timedelta(days=1))
        self.assertTrue(self.accidents.get_by_id(saved.id).closed)
        self.assertEqual(len(self._ukoly(saved.id)), 1)
        self.assertFalse(self._ukoly(saved.id)[0].completed)

    def test_starsi_uraz_pouzije_narizeni_201_2010(self) -> None:
        saved = self.accidents.create_accident(
            year=2025,
            jmeno_prijmeni="Starší hospitalizace",
            accident_date=date(2025, 6, 1),
            dpn_od=date(2025, 6, 1),
            dpn_do=date(2025, 6, 20),
            druh_urazu=KIND_OVER_3,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[self._hosp(date(2025, 6, 1), date(2025, 6, 6))],
        )
        popis = self._ukoly(saved.id)[0].description
        self.assertIn("201/2010", popis)
        self.assertNotIn("322/2025", popis)
        self.assertEqual(self.accidents.get_by_id(saved.id).druh_urazu, KIND_OVER_3)

    def test_neuplne_hospitalizace_ukol_nedokonci(self) -> None:
        saved = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Neúplné",
            accident_date=date(2026, 3, 1),
            dpn_od=date(2026, 3, 1),
            dpn_do=date(2026, 3, 10),
            druh_urazu=KIND_OVER_3,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[self._hosp(date(2026, 3, 1), date(2026, 3, 8))],
        )
        ukol_id = self._ukoly(saved.id)[0].id
        self.accidents.update_accident(
            saved.id,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[
                {
                    "period_id": self._hosp_id(saved.id),
                    "zahajeni": date(2026, 3, 1),
                    "ukonceni": date(2026, 3, 8),
                    "odstranit": True,
                }
            ],
        )
        ukoly = self._ukoly(saved.id)
        self.assertEqual(len(ukoly), 1)
        self.assertEqual(ukoly[0].id, ukol_id)
        self.assertFalse(ukoly[0].completed)
        self.assertEqual(
            self.accidents.get_by_id(saved.id).stav_hospitalizace,
            STAV_HOSPITALIZACE_ANO,
        )

    def test_jednoduchy_soulad_mimo_okno_ukol_nezalozi(self) -> None:
        dlouhy = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Pozdě zapsaný dlouhý",
            accident_date=date(2026, 5, 1),
            dpn_od=date(2026, 5, 1),
            dpn_do=date(2026, 5, 10),
            druh_urazu=KIND_OVER_3,
        )
        self.assertEqual(self._ukoly(dlouhy.id), [])
        kratky = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Pozdě zapsaný krátký",
            accident_date=date(2026, 5, 1),
            dpn_od=date(2026, 5, 1),
            dpn_do=date(2026, 5, 2),
            druh_urazu=KIND_UP_TO_3,
        )
        self.assertEqual(self._ukoly(kratky.id), [])
        self.accidents.synchronizovat_ukoly_overeni_druhu(rozhodny_den=date(2026, 5, 20))
        self.assertEqual(self._ukoly(dlouhy.id), [])
        self.assertEqual(self._ukoly(kratky.id), [])

    def test_zruseny_ukol_se_pri_nesouladu_znovu_aktivuje(self) -> None:
        saved = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Zrušený úkol",
            accident_date=date(2026, 5, 1),
            dpn_od=date(2026, 5, 1),
            dpn_do=date(2026, 5, 10),
            druh_urazu=KIND_UP_TO_3,
            opakovane_dpn=[self._dpn(date(2026, 5, 12), date(2026, 5, 12))],
        )
        ukol = self._ukoly(saved.id)[0]
        termin = ukol.due_date
        self.tasks.cancel_task(ukol.id)
        self.accidents.synchronizovat_ukoly_overeni_druhu(rozhodny_den=date(2026, 6, 20))
        ukoly = self._ukoly(saved.id)
        self.assertEqual(len(ukoly), 1)
        self.assertEqual(ukoly[0].id, ukol.id)
        self.assertFalse(ukoly[0].canceled)
        self.assertFalse(ukoly[0].completed)
        self.assertEqual(ukoly[0].due_date, termin)
        self.assertEqual(ukoly[0].priority, "Vysoká")
        self.assertIn("trvá 11 kalendářních dnů", ukoly[0].description)

    def test_prechody_preventiva_nesoulad_a_dokonceni(self) -> None:
        den = date(2026, 6, 10)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=den,
        ):
            saved = self.accidents.create_accident(
                year=2026,
                jmeno_prijmeni="Přechody",
                accident_date=date(2026, 6, 8),
                dpn_od=date(2026, 6, 8),
                druh_urazu=KIND_UP_TO_3,
            )
        ukol = self._ukoly(saved.id)[0]
        self.assertFalse(ukol.completed)
        self.assertEqual(ukol.priority, "Normální")
        self.assertEqual(ukol.due_date, date(2026, 6, 13))
        self.assertEqual(ukol.description, TEXT_UKOLU_OVERENI_DRUHU)

        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=den,
        ):
            self.accidents.update_accident(saved.id, druh_urazu=KIND_OVER_3)
        nesoulad = self._ukoly(saved.id)
        self.assertEqual(len(nesoulad), 1)
        self.assertEqual(nesoulad[0].id, ukol.id)
        self.assertFalse(nesoulad[0].completed)
        self.assertEqual(nesoulad[0].priority, "Vysoká")
        self.assertEqual(nesoulad[0].due_date, date(2026, 6, 11))
        self.assertIn("nepřesahuje hranici 3 kalendářních dnů", nesoulad[0].description)
        self.accidents.synchronizovat_ukoly_overeni_druhu(rozhodny_den=den)
        self.assertEqual(self._ukoly(saved.id)[0].due_date, date(2026, 6, 11))

        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=den,
        ):
            self.accidents.update_accident(saved.id, druh_urazu=KIND_UP_TO_3)
        zpet = self._ukoly(saved.id)
        self.assertEqual(len(zpet), 1)
        self.assertEqual(zpet[0].id, ukol.id)
        self.assertFalse(zpet[0].completed)
        self.assertEqual(zpet[0].priority, "Normální")
        self.assertEqual(zpet[0].due_date, date(2026, 6, 13))
        self.assertEqual(zpet[0].description, TEXT_UKOLU_OVERENI_DRUHU)

        znovu = self._k_dni(saved.id, date(2026, 6, 12))
        self.assertEqual(znovu.id, ukol.id)
        self.assertEqual(znovu.priority, "Vysoká")
        self.assertEqual(znovu.due_date, date(2026, 6, 15))
        self.assertIn("trvá 5 kalendářních dnů", znovu.description)
        self.assertEqual(self._k_dni(saved.id, date(2026, 6, 16)).due_date, date(2026, 6, 15))

        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=date(2026, 6, 16),
        ):
            self.accidents.update_accident(saved.id, druh_urazu=KIND_OVER_3)
        hotovo = self._ukoly(saved.id)
        self.assertEqual(len(hotovo), 1)
        self.assertEqual(hotovo[0].id, ukol.id)
        self.assertTrue(hotovo[0].completed)
        ulozeny = self.accidents.get_by_id(saved.id)
        self.assertIsNone(ulozeny.dpn_do)
        self.assertEqual(ulozeny.druh_urazu, KIND_OVER_3)

    def test_termin_pres_vikend(self) -> None:
        ukol, accident_id = self._zapis_prvotni(
            "Víkend",
            date(2026, 6, 8),
            date(2026, 6, 10),
        )
        self.assertEqual(ukol.priority, "Normální")
        self.assertEqual(ukol.due_date, date(2026, 6, 13))
        self.assertEqual(ukol.description, TEXT_UKOLU_OVERENI_DRUHU)
        nesoulad = self._k_dni(accident_id, date(2026, 6, 12))
        self.assertEqual(nesoulad.priority, "Vysoká")
        self.assertEqual(nesoulad.due_date, date(2026, 6, 15))
        self.assertIn("trvá 5 kalendářních dnů", nesoulad.description)
        dal = self._k_dni(accident_id, date(2026, 6, 15))
        self.assertEqual(dal.id, nesoulad.id)
        self.assertEqual(dal.due_date, date(2026, 6, 15))

    def test_termin_pres_velikonoce_a_vanoce(self) -> None:
        _, velikonocni = self._zapis_prvotni(
            "Velikonoce",
            date(2026, 3, 30),
            date(2026, 4, 1),
        )
        ukol = self._k_dni(velikonocni, date(2026, 4, 2))
        self.assertEqual(ukol.due_date, date(2026, 4, 7))
        self.assertEqual(ukol.priority, "Vysoká")

    def test_termin_pres_vanoce(self) -> None:
        _, vanoce = self._zapis_prvotni(
            "Vánoce",
            date(2026, 12, 20),
            date(2026, 12, 22),
        )
        ukol = self._k_dni(vanoce, date(2026, 12, 23))
        self.assertEqual(ukol.due_date, date(2026, 12, 28))
        self.assertEqual(ukol.priority, "Vysoká")

    def test_prvotni_dpn_po_rucnim_ukonceni_a_zruseni(self) -> None:
        preventivni, accident_id = self._zapis_prvotni(
            "Původní úkol",
            date(2026, 6, 8),
            date(2026, 6, 10),
        )
        self.tasks.mark_completed(preventivni.id)
        po_dokonceni = self._k_dni(accident_id, date(2026, 6, 11))
        self.assertFalse(po_dokonceni.completed)
        self.assertEqual(po_dokonceni.priority, "Vysoká")
        self.assertEqual(po_dokonceni.due_date, date(2026, 6, 12))
        self.assertIn(TEXT_UKOLU_OVERENI_DRUHU, po_dokonceni.description)
        self.tasks.mark_completed(po_dokonceni.id)
        po_trvajicim = self._k_dni(accident_id, date(2026, 6, 15))
        self.assertFalse(po_trvajicim.completed)
        self.assertEqual(po_trvajicim.due_date, date(2026, 6, 12))
        self.tasks.cancel_task(po_trvajicim.id)
        po_zruseni = self._k_dni(accident_id, date(2026, 6, 16))
        self.assertFalse(po_zruseni.canceled)
        self.assertFalse(po_zruseni.completed)
        self.assertEqual(po_zruseni.id, preventivni.id)
        self.assertEqual(po_zruseni.due_date, date(2026, 6, 12))
        self.assertEqual(po_zruseni.priority, "Vysoká")

    def test_prvotni_dpn_mimo_okno_prekroci_hranici(self) -> None:
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=date(2026, 6, 10),
        ):
            saved = self.accidents.create_accident(
                year=2026,
                jmeno_prijmeni="Jen prvotní DPN",
                accident_date=date(2026, 5, 1),
                dpn_od=date(2026, 6, 8),
                druh_urazu=KIND_UP_TO_3,
            )
        self.assertEqual(self._ukoly(saved.id), [])
        ukol = self._k_dni(saved.id, date(2026, 6, 11))
        self.assertEqual(ukol.priority, "Vysoká")
        self.assertEqual(ukol.due_date, date(2026, 6, 12))
        self.assertIn("trvá 4 kalendářních dnů", ukol.description)
        self.tasks.mark_completed(ukol.id)
        znovu = self._k_dni(saved.id, date(2026, 6, 16))
        self.assertEqual(znovu.id, ukol.id)
        self.assertFalse(znovu.completed)
        self.assertEqual(znovu.due_date, date(2026, 6, 12))

    def test_zavazny_druh_ukol_dokonci_a_druh_necha(self) -> None:
        saved = self.accidents.create_accident(
            year=2026,
            jmeno_prijmeni="Závažný",
            accident_date=date(2026, 4, 1),
            dpn_od=date(2026, 4, 1),
            dpn_do=date(2026, 4, 10),
            druh_urazu=KIND_OVER_3,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[self._hosp(date(2026, 4, 1), date(2026, 4, 8))],
        )
        self.assertFalse(self._ukoly(saved.id)[0].completed)
        self.accidents.update_accident(saved.id, druh_urazu=KIND_FATAL)
        self.assertTrue(self._ukoly(saved.id)[0].completed)
        self.assertEqual(self.accidents.get_by_id(saved.id).druh_urazu, KIND_FATAL)

    def _zapis_prvotni(
        self,
        jmeno: str,
        zacatek: date,
        dnes: date,
    ) -> tuple:
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=dnes,
        ):
            saved = self.accidents.create_accident(
                year=zacatek.year,
                jmeno_prijmeni=jmeno,
                accident_date=zacatek,
                dpn_od=zacatek,
                druh_urazu=KIND_UP_TO_3,
            )
        return self._ukoly(saved.id)[0], saved.id

    def _k_dni(self, accident_id: int, rozhodny: date):
        self.accidents.synchronizovat_ukoly_overeni_druhu(rozhodny_den=rozhodny)
        return self._ukoly(accident_id)[0]

    def _ukoly(self, accident_id: int) -> list:
        from core.shared.constants import ENTITY_ACCIDENT
        from moduly.kniha_urazu.sluzby.accident_service import (
            is_verify_accident_kind_task_title,
        )

        return [
            task
            for task in self.tasks.list_by_source(ENTITY_ACCIDENT, accident_id)
            if is_verify_accident_kind_task_title(task.title or "")
        ]

    def _hosp_id(self, accident_id: int) -> int:
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            accident_episode_service,
        )

        prehled = accident_episode_service.nacist_hospitalizaci(
            accident_id,
            rozhodny_den=date(2026, 12, 16),
        )
        return int(prehled.obdobi[0].period_id)

    def _dpn(self, zahajeni: date, ukonceni: date | None) -> dict:
        return {
            "period_id": None,
            "zahajeni": zahajeni,
            "ukonceni": ukonceni,
            "odstranit": False,
            "potvrdit_odstraneni_evidence": False,
        }

    def _hosp(self, zahajeni: date, ukonceni: date | None, period_id: int | None = None) -> dict:
        return {
            "period_id": period_id,
            "zahajeni": zahajeni,
            "ukonceni": ukonceni,
            "odstranit": False,
        }
