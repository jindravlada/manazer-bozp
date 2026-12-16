"""Servisní vrstva opakovaných DPN a hospitalizací.

Test pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from moduly.kniha_urazu.modely.accident import (
    STAV_HOSPITALIZACE_ANO,
    STAV_HOSPITALIZACE_NE,
    STAV_HOSPITALIZACE_NEZJISTENO,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    CHYBA_BEZ_ZAHAJENI,
    CHYBA_DPN_BEZ_PRVOTNI,
    CHYBA_DPN_HOSPITALIZACE,
    CHYBA_DPN_POSLEDNI,
    CHYBA_DPN_PRED_PRVOTNI,
    CHYBA_DPN_PRED_URAZEM,
    CHYBA_PRVOTNI_PRED_URAZEM,
    CHYBA_DPN_PREDCHOZI_NEUKONCENA,
    CHYBA_DPN_PREKRYV,
    CHYBA_EVIDENCE,
    CHYBA_HOSPITALIZACE_BEZ_DPN,
    CHYBA_HOSPITALIZACE_MIMO_DPN,
    CHYBA_HOSPITALIZACE_PRED_URAZEM,
    CHYBA_HOSPITALIZACE_PREKRYV,
    CHYBA_HOSPITALIZACE_STAV,
    CHYBA_STAV,
    CHYBA_UKONCENI_BEZ_ZAHAJENI,
    CHYBA_UKONCENI_PRED_ZAHAJENIM,
    STAV_OBDOBI_PROBIHAJICI,
    STAV_OBDOBI_UKONCENA,
    ZDROJ_OPAKOVANE,
    ZDROJ_PRVOTNI,
    ObdobiChyba,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import dpn_calendar_days


class AccidentEpisodeServiceTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-episode-service-"))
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
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            accident_episode_service,
        )

        self.service = accident_episode_service

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_sluzba_nepouziva_systemove_datum(self) -> None:
        source = Path(
            "moduly/kniha_urazu/sluzby/accident_episode_service.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn(".today(", source)
        self.assertNotIn(".now(", source)

    def test_prvotni_dpn_zustava_ve_sloupcich_a_pocita_se_s_ni(self) -> None:
        accident_id = self._accident(dpn_od=date(2026, 1, 1), dpn_do=date(2026, 1, 10))
        prehled = self.service.nacist_dpn(accident_id, rozhodny_den=date(2026, 1, 31))

        self.assertEqual(len(prehled.obdobi), 1)
        obdobi = prehled.obdobi[0]
        self.assertEqual(obdobi.zdroj, ZDROJ_PRVOTNI)
        self.assertIsNone(obdobi.period_id)
        self.assertTrue(obdobi.ukoncena)
        self.assertEqual(obdobi.delka, 10)
        self.assertEqual(obdobi.delka_k_rozhodnemu_dni, 10)
        self.assertEqual(prehled.celkova_delka_k_rozhodnemu_dni, 10)
        self.assertEqual(self._pocet("accident_dpn_periods"), 0)
        self.assertEqual(
            dpn_calendar_days(date(2026, 1, 1), date(2026, 1, 10)),
            10,
        )

    def test_vic_obdobi_se_radi_chronologicky_a_neslouci_zaznamy(self) -> None:
        accident_id = self._accident(dpn_od=date(2026, 1, 1), dpn_do=date(2026, 1, 10))
        rozhodny = date(2026, 3, 31)
        self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 3, 1),
            date(2026, 3, 5),
            rozhodny_den=rozhodny,
        )
        prehled = self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 2, 1),
            date(2026, 2, 5),
            rozhodny_den=rozhodny,
        )

        self.assertEqual(
            [obdobi.zahajeni for obdobi in prehled.obdobi],
            [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)],
        )
        self.assertEqual(
            [obdobi.poradi for obdobi in prehled.obdobi if obdobi.zdroj == ZDROJ_OPAKOVANE],
            [2, 1],
        )
        self.assertEqual(prehled.celkova_delka_k_rozhodnemu_dni, 20)
        self.assertEqual(len(prehled.souvisla_obdobi), 3)
        self.assertEqual(self._pocet("accident_dpn_periods"), 2)
        self.assertEqual(self._dpn_sloupce(accident_id), ("2026-01-01", "2026-01-10"))

    def test_navazujici_obdobi_se_pocitaji_jako_jedno_a_zustanou_dva_zaznamy(self) -> None:
        accident_id = self._accident(dpn_od=date(2026, 1, 1), dpn_do=date(2026, 1, 10))
        prehled = self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 1, 11),
            date(2026, 1, 13),
            rozhodny_den=date(2026, 1, 31),
        )

        self.assertEqual(len(prehled.obdobi), 2)
        self.assertEqual(len(prehled.souvisla_obdobi), 1)
        souvisle = prehled.souvisla_obdobi[0]
        self.assertEqual(souvisle.zahajeni, date(2026, 1, 1))
        self.assertEqual(souvisle.ukonceni, date(2026, 1, 13))
        self.assertEqual(souvisle.delka, 13)
        self.assertEqual(souvisle.odkazy[0][0], ZDROJ_PRVOTNI)
        self.assertEqual(souvisle.odkazy[1][0], ZDROJ_OPAKOVANE)
        self.assertEqual(prehled.celkova_delka_k_rozhodnemu_dni, 13)
        self.assertEqual(self._pocet("accident_dpn_periods"), 1)
        self.assertEqual(self._dpn_sloupce(accident_id), ("2026-01-01", "2026-01-10"))

    def test_prekryv_a_otevrena_predchozi_dpn_se_odmitnou(self) -> None:
        otevrene = self._accident(dpn_od=date(2026, 3, 1), dpn_do=None)
        with self.assertRaises(ObdobiChyba) as otevrene_chyba:
            self.service.pridat_opakovane_dpn(
                otevrene,
                date(2026, 4, 1),
                date(2026, 4, 2),
                rozhodny_den=date(2026, 4, 30),
            )
        self.assertEqual(str(otevrene_chyba.exception), CHYBA_DPN_PREDCHOZI_NEUKONCENA)
        self.assertEqual(self._pocet("accident_dpn_periods"), 0)

        accident_id = self._accident(dpn_od=date(2026, 1, 1), dpn_do=date(2026, 1, 10))
        self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 2, 1),
            date(2026, 2, 10),
            rozhodny_den=date(2026, 3, 31),
        )
        with self.assertRaises(ObdobiChyba) as prekryv:
            self.service.pridat_opakovane_dpn(
                accident_id,
                date(2026, 2, 10),
                date(2026, 2, 12),
                rozhodny_den=date(2026, 3, 31),
            )
        self.assertEqual(str(prekryv.exception), CHYBA_DPN_PREKRYV)
        self.assertEqual(self._pocet("accident_dpn_periods"), 1)

        with self.assertRaises(ObdobiChyba) as bez_prvotni:
            self.service.pridat_opakovane_dpn(
                self._accident(),
                date(2026, 2, 1),
                date(2026, 2, 2),
                rozhodny_den=date(2026, 3, 31),
            )
        self.assertEqual(str(bez_prvotni.exception), CHYBA_DPN_BEZ_PRVOTNI)

    def test_probihajici_dpn_a_prechod_roku(self) -> None:
        otevrene = self._accident(dpn_od=date(2026, 3, 1), dpn_do=None)
        prehled = self.service.nacist_dpn(otevrene, rozhodny_den=date(2026, 3, 3))
        self.assertTrue(prehled.probihajici)
        self.assertEqual(prehled.obdobi[0].stav, STAV_OBDOBI_PROBIHAJICI)
        self.assertIsNone(prehled.obdobi[0].delka)
        self.assertEqual(prehled.obdobi[0].delka_k_rozhodnemu_dni, 3)
        self.assertEqual(prehled.celkova_delka_k_rozhodnemu_dni, 3)

        accident_id = self._accident(
            dpn_od=date(2025, 12, 21),
            dpn_do=date(2025, 12, 31),
        )
        prehled = self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 1, 1),
            date(2026, 1, 15),
            rozhodny_den=date(2026, 1, 15),
        )
        self.assertEqual(prehled.celkova_delka_k_rozhodnemu_dni, 26)
        self.assertEqual(len(prehled.souvisla_obdobi), 1)
        self.assertEqual(prehled.souvisla_obdobi[0].delka, 26)
        self.assertEqual(prehled.obdobi[0].delka, 11)
        self.assertEqual(prehled.obdobi[1].delka, 15)
        self.assertTrue(prehled.obdobi[1].ukoncena)

        budouci = self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 2, 1),
            None,
            rozhodny_den=date(2026, 1, 15),
        )
        self.assertEqual(budouci.obdobi[-1].delka_k_rozhodnemu_dni, 0)
        self.assertFalse(budouci.obdobi[-1].probihajici)
        self.assertEqual(budouci.celkova_delka_k_rozhodnemu_dni, 26)

    def test_neplatna_data_a_uprava_dpn(self) -> None:
        accident_id = self._accident(dpn_od=date(2026, 1, 1), dpn_do=date(2026, 1, 10))
        rozhodny = date(2026, 3, 31)
        with self.assertRaises(ObdobiChyba) as bez_zacatku:
            self.service.pridat_opakovane_dpn(
                accident_id,
                None,
                date(2026, 2, 2),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(bez_zacatku.exception), CHYBA_UKONCENI_BEZ_ZAHAJENI)
        with self.assertRaises(ObdobiChyba) as prazdne:
            self.service.pridat_opakovane_dpn(
                accident_id,
                None,
                None,
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(prazdne.exception), CHYBA_BEZ_ZAHAJENI)
        with self.assertRaises(ObdobiChyba) as obracene:
            self.service.pridat_opakovane_dpn(
                accident_id,
                date(2026, 2, 10),
                date(2026, 2, 1),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(obracene.exception), CHYBA_UKONCENI_PRED_ZAHAJENIM)
        self.assertEqual(self._pocet("accident_dpn_periods"), 0)

        prehled = self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 2, 1),
            date(2026, 2, 4),
            rozhodny_den=rozhodny,
        )
        period_id = prehled.obdobi[1].period_id
        upravene = self.service.upravit_opakovane_dpn(
            accident_id,
            period_id,
            date(2026, 1, 11),
            date(2026, 1, 12),
            rozhodny_den=rozhodny,
        )
        self.assertEqual(upravene.celkova_delka_k_rozhodnemu_dni, 12)
        self.assertEqual(len(upravene.souvisla_obdobi), 1)
        self.assertEqual(self._dpn_sloupce(accident_id), ("2026-01-01", "2026-01-10"))
        dalsi = self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 2, 1),
            date(2026, 2, 2),
            rozhodny_den=rozhodny,
        )
        with self.assertRaises(ObdobiChyba) as posledni:
            self.service.upravit_opakovane_dpn(
                accident_id,
                period_id,
                date(2026, 1, 11),
                None,
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(posledni.exception), CHYBA_DPN_POSLEDNI)
        self.assertEqual(
            self.service.nacist_dpn(accident_id, rozhodny_den=rozhodny).obdobi[1].ukonceni,
            date(2026, 1, 12),
        )
        self.assertEqual(dalsi.celkova_delka_k_rozhodnemu_dni, 14)

    def test_odstraneni_chrani_navazanou_evidenci(self) -> None:
        accident_id = self._accident(dpn_od=date(2026, 1, 1), dpn_do=date(2026, 1, 10))
        self._json_setreni(accident_id)
        rozhodny = date(2026, 3, 31)
        prvni = self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 2, 1),
            date(2026, 2, 3),
            rozhodny_den=rozhodny,
        ).obdobi[1]
        druhy = self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 3, 1),
            date(2026, 3, 2),
            rozhodny_den=rozhodny,
        ).obdobi[2]
        self._evidence(accident_id, None, 1)
        self._evidence(accident_id, druhy.period_id, 1)
        self.service.upravit_opakovane_dpn(
            accident_id,
            druhy.period_id,
            date(2026, 3, 1),
            date(2026, 3, 4),
            rozhodny_den=rozhodny,
        )

        with self.assertRaises(ObdobiChyba) as chyba:
            self.service.odstranit_opakovane_dpn(
                accident_id,
                druhy.period_id,
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(chyba.exception), CHYBA_EVIDENCE)
        self.assertEqual(self._pocet("accident_dpn_periods"), 2)
        self.assertEqual(self._pocet("accident_dpn_record_updates"), 2)
        self.assertEqual(self._pocet("accident_dpn_care_returns"), 2)

        self.service.odstranit_opakovane_dpn(
            accident_id,
            prvni.period_id,
            rozhodny_den=rozhodny,
        )
        self.assertEqual(self._pocet("accident_dpn_periods"), 1)
        self.assertEqual(self._pocet("accident_dpn_record_updates"), 2)

        self.service.odstranit_opakovane_dpn(
            accident_id,
            druhy.period_id,
            rozhodny_den=rozhodny,
            potvrdit_odstraneni_evidence=True,
        )
        self.assertEqual(self._pocet("accident_dpn_periods"), 0)
        self.assertEqual(
            self._pocet_where(
                "accident_dpn_record_updates",
                "period_id IS NULL",
            ),
            1,
        )
        self.assertEqual(self._pocet("accident_dpn_care_returns"), 1)
        self.assertEqual(self._dpn_sloupce(accident_id), ("2026-01-01", "2026-01-10"))
        self.assertEqual(
            json.loads(self._json_setreni_text(accident_id)),
            {"dpn_care_return": {"return_mode": "návrat na dosavadní práci"}},
        )

    def test_hospitalizace_delky_prekryv_a_navaznost(self) -> None:
        accident_id = self._accident(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 31),
        )
        rozhodny = date(2026, 1, 31)
        self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 1),
            date(2026, 1, 2),
            rozhodny_den=rozhodny,
        )
        with self.assertRaises(ObdobiChyba) as prekryv:
            self.service.pridat_hospitalizaci(
                accident_id,
                date(2026, 1, 2),
                date(2026, 1, 4),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(prekryv.exception), CHYBA_HOSPITALIZACE_PREKRYV)

        prehled = self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 3),
            date(2026, 1, 5),
            rozhodny_den=rozhodny,
        )
        self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 10),
            date(2026, 1, 12),
            rozhodny_den=rozhodny,
        )
        prehled = self.service.nacist_hospitalizaci(accident_id, rozhodny_den=rozhodny)
        self.assertEqual(prehled.celkova_delka_k_rozhodnemu_dni, 8)
        self.assertEqual(prehled.nejdelsi_souvisla_delka_k_rozhodnemu_dni, 5)
        self.assertEqual(len(prehled.souvisla_obdobi), 2)
        self.assertEqual(prehled.obdobi[0].delka, 2)
        self.assertEqual(prehled.obdobi[1].delka, 3)
        self.assertTrue(prehled.obdobi[0].ukoncena)

        period_id = prehled.obdobi[1].period_id
        upravene = self.service.upravit_hospitalizaci(
            accident_id,
            period_id,
            date(2026, 1, 3),
            date(2026, 1, 6),
            rozhodny_den=rozhodny,
        )
        self.assertEqual(upravene.nejdelsi_souvisla_delka_k_rozhodnemu_dni, 6)
        self.service.odstranit_hospitalizaci(
            accident_id,
            prehled.obdobi[2].period_id,
            rozhodny_den=rozhodny,
        )
        zustatek = self.service.nacist_hospitalizaci(accident_id, rozhodny_den=rozhodny)
        self.assertEqual(len(zustatek.obdobi), 2)
        self.assertEqual(zustatek.celkova_delka_k_rozhodnemu_dni, 6)

    def test_probihajici_hospitalizace_a_prechod_roku(self) -> None:
        accident_id = self._accident(dpn_od=date(2025, 12, 21), dpn_do=None)
        prehled = self.service.pridat_hospitalizaci(
            accident_id,
            date(2025, 12, 21),
            date(2026, 1, 15),
            rozhodny_den=date(2026, 1, 15),
        )
        self.assertEqual(prehled.obdobi[0].delka, 26)
        self.assertEqual(prehled.obdobi[0].stav, STAV_OBDOBI_UKONCENA)
        self.assertEqual(prehled.celkova_delka_k_rozhodnemu_dni, 26)

        orez = self.service.upravit_hospitalizaci(
            accident_id,
            prehled.obdobi[0].period_id,
            date(2026, 3, 1),
            None,
            rozhodny_den=date(2026, 3, 3),
        )
        self.assertTrue(orez.probihajici)
        self.assertEqual(orez.obdobi[0].stav, STAV_OBDOBI_PROBIHAJICI)
        self.assertEqual(orez.obdobi[0].delka_k_rozhodnemu_dni, 3)
        self.assertEqual(orez.nejdelsi_souvisla_delka_k_rozhodnemu_dni, 3)
        self.assertEqual(
            (date(2026, 1, 15) - date(2025, 12, 21)).days + 1,
            26,
        )

    def test_stav_hospitalizace_nemaze_obdobi(self) -> None:
        accident_id = self._accident(dpn_od=date(2026, 1, 1), dpn_do=date(2026, 1, 31))
        rozhodny = date(2026, 1, 31)
        self.assertEqual(
            self.service.nacist_hospitalizaci(accident_id, rozhodny_den=rozhodny).stav,
            STAV_HOSPITALIZACE_NEZJISTENO,
        )
        self.service.nastavit_stav_hospitalizace(
            accident_id,
            STAV_HOSPITALIZACE_NE,
            rozhodny_den=rozhodny,
        )
        prehled = self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 1),
            date(2026, 1, 4),
            rozhodny_den=rozhodny,
        )
        self.assertEqual(prehled.stav, STAV_HOSPITALIZACE_ANO)
        self.assertEqual(len(prehled.obdobi), 1)
        for stav in (STAV_HOSPITALIZACE_NE, STAV_HOSPITALIZACE_NEZJISTENO):
            with self.assertRaises(ObdobiChyba) as chyba:
                self.service.nastavit_stav_hospitalizace(
                    accident_id,
                    stav,
                    rozhodny_den=rozhodny,
                )
            self.assertEqual(str(chyba.exception), CHYBA_HOSPITALIZACE_STAV)
        self.assertEqual(
            self.service.nastavit_stav_hospitalizace(
                accident_id,
                STAV_HOSPITALIZACE_ANO,
                rozhodny_den=rozhodny,
            ).stav,
            STAV_HOSPITALIZACE_ANO,
        )
        with self.assertRaises(ObdobiChyba) as neplatny:
            self.service.nastavit_stav_hospitalizace(
                accident_id,
                "možná",
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(neplatny.exception), CHYBA_STAV)
        self.service.odstranit_hospitalizaci(
            accident_id,
            prehled.obdobi[0].period_id,
            rozhodny_den=rozhodny,
        )
        po_smazani = self.service.nacist_hospitalizaci(
            accident_id,
            rozhodny_den=rozhodny,
        )
        self.assertEqual(po_smazani.stav, STAV_HOSPITALIZACE_ANO)
        self.assertEqual(po_smazani.obdobi, ())
        self.assertEqual(self._pocet("accident_hospitalizations"), 0)

    def test_opakovana_dpn_drzi_poradi_vuci_urazu_a_prvotni(self) -> None:
        accident_id = self._accident(
            accident_date=date(2026, 1, 10),
            dpn_od=date(2026, 1, 10),
            dpn_do=date(2026, 1, 20),
        )
        rozhodny = date(2026, 3, 31)
        with self.assertRaises(ObdobiChyba) as pred_urazem:
            self.service.pridat_opakovane_dpn(
                accident_id,
                date(2026, 1, 8),
                date(2026, 1, 9),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(pred_urazem.exception), CHYBA_DPN_PRED_URAZEM)

        drivejsi = self._accident(
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 10),
            dpn_do=date(2026, 1, 20),
        )
        with self.assertRaises(ObdobiChyba) as pred_prvotni:
            self.service.pridat_opakovane_dpn(
                drivejsi,
                date(2026, 1, 5),
                date(2026, 1, 8),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(pred_prvotni.exception), CHYBA_DPN_PRED_PRVOTNI)
        self.assertEqual(self._pocet("accident_dpn_periods"), 0)

        prehled = self.service.pridat_opakovane_dpn(
            drivejsi,
            date(2026, 2, 1),
            date(2026, 2, 4),
            rozhodny_den=rozhodny,
        )
        period_id = prehled.obdobi[1].period_id
        with self.assertRaises(ObdobiChyba) as uprava:
            self.service.upravit_opakovane_dpn(
                drivejsi,
                period_id,
                date(2026, 1, 2),
                date(2026, 1, 4),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(uprava.exception), CHYBA_DPN_PRED_PRVOTNI)
        self.assertEqual(
            self.service.nacist_dpn(drivejsi, rozhodny_den=rozhodny).obdobi[1].zahajeni,
            date(2026, 2, 1),
        )

    def test_hospitalizace_je_podmnozinou_dpn(self) -> None:
        accident_id = self._accident(
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
        )
        rozhodny = date(2026, 1, 31)
        self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 1, 20),
            date(2026, 1, 25),
            rozhodny_den=rozhodny,
        )
        with self.assertRaises(ObdobiChyba) as pred_urazem:
            self.service.pridat_hospitalizaci(
                accident_id,
                date(2025, 12, 31),
                date(2026, 1, 2),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(pred_urazem.exception), CHYBA_HOSPITALIZACE_PRED_URAZEM)
        with self.assertRaises(ObdobiChyba) as mezera:
            self.service.pridat_hospitalizaci(
                accident_id,
                date(2026, 1, 8),
                date(2026, 1, 22),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(mezera.exception), CHYBA_HOSPITALIZACE_MIMO_DPN)
        with self.assertRaises(ObdobiChyba) as bez_dpn:
            self.service.pridat_hospitalizaci(
                accident_id,
                date(2026, 1, 5),
                None,
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(bez_dpn.exception), CHYBA_HOSPITALIZACE_BEZ_DPN)
        with self.assertRaises(ObdobiChyba) as po_rozhodnem:
            self.service.pridat_hospitalizaci(
                accident_id,
                date(2026, 1, 5),
                date(2026, 2, 1),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(po_rozhodnem.exception), CHYBA_HOSPITALIZACE_BEZ_DPN)
        self.assertEqual(self._pocet("accident_hospitalizations"), 0)
        self.assertEqual(
            self.service.nacist_hospitalizaci(accident_id, rozhodny_den=rozhodny).stav,
            STAV_HOSPITALIZACE_NEZJISTENO,
        )
        self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 9),
            date(2026, 1, 10),
            rozhodny_den=rozhodny,
        )
        self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 21),
            date(2026, 1, 22),
            rozhodny_den=rozhodny,
        )

        navazujici = self._accident(
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
        )
        self.service.pridat_opakovane_dpn(
            navazujici,
            date(2026, 1, 11),
            date(2026, 1, 20),
            rozhodny_den=rozhodny,
        )
        hospitalizace = self.service.pridat_hospitalizaci(
            navazujici,
            date(2026, 1, 8),
            date(2026, 1, 15),
            rozhodny_den=rozhodny,
        )
        self.assertEqual(hospitalizace.celkova_delka_k_rozhodnemu_dni, 8)
        self.assertEqual(hospitalizace.stav, STAV_HOSPITALIZACE_ANO)
        opakovane = self.service.nacist_dpn(navazujici, rozhodny_den=rozhodny).obdobi[1]
        with self.assertRaises(ObdobiChyba) as zmena:
            self.service.upravit_opakovane_dpn(
                navazujici,
                opakovane.period_id,
                date(2026, 1, 16),
                date(2026, 1, 20),
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(zmena.exception), CHYBA_DPN_HOSPITALIZACE)
        self.assertEqual(opakovane.ukonceni, date(2026, 1, 20))
        self.assertEqual(
            self.service.nacist_dpn(navazujici, rozhodny_den=rozhodny).obdobi[1].zahajeni,
            date(2026, 1, 11),
        )
        with self.assertRaises(ObdobiChyba) as smazani:
            self.service.odstranit_opakovane_dpn(
                navazujici,
                opakovane.period_id,
                rozhodny_den=rozhodny,
            )
        self.assertEqual(str(smazani.exception), CHYBA_DPN_HOSPITALIZACE)
        self.assertEqual(self._pocet("accident_dpn_periods"), 2)
        self.assertEqual(self._pocet("accident_hospitalizations"), 3)

    def test_kontrolni_priklad_dpn_a_hospitalizace(self) -> None:
        accident_id = self._accident(
            accident_date=date(2026, 1, 12),
            dpn_od=date(2026, 1, 12),
            dpn_do=date(2026, 1, 25),
        )
        rozhodny = date(2026, 1, 31)
        dpn = self.service.nacist_dpn(accident_id, rozhodny_den=rozhodny)
        hospitalizace = self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 18),
            date(2026, 1, 23),
            rozhodny_den=rozhodny,
        )
        dpn_po = self.service.nacist_dpn(accident_id, rozhodny_den=rozhodny)

        self.assertEqual(dpn.celkova_delka_k_rozhodnemu_dni, 14)
        self.assertEqual(dpn.obdobi[0].delka, 14)
        self.assertEqual(hospitalizace.celkova_delka_k_rozhodnemu_dni, 6)
        self.assertEqual(hospitalizace.obdobi[0].delka, 6)
        self.assertEqual(dpn_po.celkova_delka_k_rozhodnemu_dni, 14)

    def test_platna_zmena_prvotni_dpn(self) -> None:
        accident_id = self._accident(
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 31),
        )
        rozhodny = date(2026, 3, 31)
        self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 2, 10),
            date(2026, 2, 12),
            rozhodny_den=rozhodny,
        )
        self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 18),
            date(2026, 1, 23),
            rozhodny_den=rozhodny,
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        saved = accident_service.update_accident(
            accident_id,
            dpn_do=date(2026, 1, 25),
        )
        self.assertEqual(saved.dpn_od, date(2026, 1, 1))
        self.assertEqual(saved.dpn_do, date(2026, 1, 25))
        self.assertEqual(self._pocet("accident_dpn_periods"), 1)
        self.assertEqual(self._pocet("accident_hospitalizations"), 1)
        self.assertEqual(
            self.service.nacist_dpn(accident_id, rozhodny_den=rozhodny)
            .celkova_delka_k_rozhodnemu_dni,
            25 + 3,
        )

    def test_prodlouzeni_prvotni_dpn_do_opakovane_se_odmitne(self) -> None:
        accident_id = self._obdobi_pro_zmenu()
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        with self.assertRaises(ObdobiChyba) as chyba:
            accident_service.update_accident(accident_id, dpn_do=date(2026, 1, 22))
        self.assertEqual(str(chyba.exception), CHYBA_DPN_PREKRYV)
        self.assertEqual(self._udaje_urazu(accident_id)[1:], ("2026-01-01", "2026-01-10"))

    def test_posun_prvotni_dpn_za_opakovanou_se_odmitne(self) -> None:
        accident_id = self._obdobi_pro_zmenu()
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        with self.assertRaises(ObdobiChyba) as chyba:
            accident_service.update_accident(
                accident_id,
                dpn_od=date(2026, 1, 27),
                dpn_do=date(2026, 1, 30),
            )
        self.assertEqual(str(chyba.exception), CHYBA_DPN_PRED_PRVOTNI)
        self.assertEqual(
            self._udaje_urazu(accident_id),
            ("2026-01-01", "2026-01-01", "2026-01-10"),
        )

    def test_zkraceni_dpn_nesmi_odkryt_hospitalizaci(self) -> None:
        accident_id = self._accident(
            accident_date=date(2026, 1, 12),
            dpn_od=date(2026, 1, 12),
            dpn_do=date(2026, 1, 25),
        )
        self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 18),
            date(2026, 1, 23),
            rozhodny_den=date(2026, 1, 31),
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        with self.assertRaises(ObdobiChyba) as chyba:
            accident_service.update_accident(accident_id, dpn_do=date(2026, 1, 20))
        self.assertEqual(str(chyba.exception), CHYBA_DPN_HOSPITALIZACE)
        self.assertEqual(self._udaje_urazu(accident_id)[2], "2026-01-25")
        self.assertEqual(self._pocet("accident_hospitalizations"), 1)

    def test_uzavreni_dpn_pri_probihajici_hospitalizaci(self) -> None:
        accident_id = self._accident(
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=None,
        )
        self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 2),
            None,
            rozhodny_den=date(2026, 1, 31),
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        with self.assertRaises(ObdobiChyba) as chyba:
            accident_service.update_accident(accident_id, dpn_do=date(2026, 1, 20))
        self.assertEqual(str(chyba.exception), CHYBA_DPN_HOSPITALIZACE)
        self.assertIsNone(self._udaje_urazu(accident_id)[2])

    def test_odstraneni_prvotni_dpn_pri_opakovane(self) -> None:
        accident_id = self._obdobi_pro_zmenu()
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        with self.assertRaises(ObdobiChyba) as chyba:
            accident_service.update_accident(accident_id, dpn_od=None, dpn_do=None)
        self.assertEqual(str(chyba.exception), CHYBA_DPN_BEZ_PRVOTNI)
        self.assertEqual(self._udaje_urazu(accident_id)[1], "2026-01-01")
        self.assertEqual(self._pocet("accident_dpn_periods"), 1)

    def test_otevreni_prvotni_dpn_pri_dalsi_dpn(self) -> None:
        accident_id = self._obdobi_pro_zmenu()
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        with self.assertRaises(ObdobiChyba) as chyba:
            accident_service.update_accident(accident_id, dpn_do=None)
        self.assertEqual(str(chyba.exception), CHYBA_DPN_POSLEDNI)
        self.assertEqual(self._udaje_urazu(accident_id)[2], "2026-01-10")

    def test_zmena_data_urazu_vuci_obdobim(self) -> None:
        accident_id = self._obdobi_pro_zmenu()
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        saved = accident_service.update_accident(
            accident_id,
            accident_date=date(2026, 1, 1),
        )
        self.assertEqual(saved.accident_date, date(2026, 1, 1))
        posun = accident_service.update_accident(
            accident_id,
            accident_date=date(2025, 12, 20),
        )
        self.assertEqual(posun.accident_date, date(2025, 12, 20))
        with self.assertRaises(ObdobiChyba) as prvotni:
            accident_service.update_accident(
                accident_id,
                accident_date=date(2026, 1, 6),
            )
        self.assertEqual(str(prvotni.exception), CHYBA_PRVOTNI_PRED_URAZEM)
        with self.assertRaises(ObdobiChyba) as opakovana:
            accident_service.update_accident(
                accident_id,
                accident_date=date(2026, 1, 21),
            )
        self.assertEqual(str(opakovana.exception), CHYBA_DPN_PRED_URAZEM)
        self.assertEqual(self._udaje_urazu(accident_id)[0], "2025-12-20")

    def test_soucasna_zmena_data_urazu_a_prvotni_dpn(self) -> None:
        accident_id = self._accident(
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 20),
        )
        rozhodny = date(2026, 3, 31)
        self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 1, 25),
            date(2026, 1, 28),
            rozhodny_den=rozhodny,
        )
        self.service.pridat_hospitalizaci(
            accident_id,
            date(2026, 1, 5),
            date(2026, 1, 8),
            rozhodny_den=rozhodny,
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        saved = accident_service.update_accident(
            accident_id,
            accident_date=date(2026, 1, 4),
            dpn_od=date(2026, 1, 4),
        )
        self.assertEqual(saved.accident_date, date(2026, 1, 4))
        self.assertEqual(saved.dpn_od, date(2026, 1, 4))
        self.assertEqual(saved.dpn_do, date(2026, 1, 20))
        with self.assertRaises(ObdobiChyba) as chyba:
            accident_service.update_accident(
                accident_id,
                accident_date=date(2026, 1, 6),
                dpn_od=date(2026, 1, 6),
            )
        self.assertEqual(str(chyba.exception), CHYBA_HOSPITALIZACE_PRED_URAZEM)
        self.assertEqual(
            self._udaje_urazu(accident_id),
            ("2026-01-04", "2026-01-04", "2026-01-20"),
        )
        self.assertEqual(self._pocet("accident_hospitalizations"), 1)

    def test_odmitnuty_zapis_zachova_navazne_udaje(self) -> None:
        accident_id = self._obdobi_pro_zmenu()
        self._evidence(accident_id, None, 1)
        self._json_setreni(accident_id)
        self._ukol(accident_id)
        puvodni_json = self._json_setreni_text(accident_id)
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        with self.assertRaises(ObdobiChyba):
            accident_service.update_accident(
                accident_id,
                dpn_do=date(2026, 1, 22),
                jmeno_prijmeni="Změna se nesmí uložit",
                dpn_record_update={"signed_record_done": True},
            )
        self.assertEqual(
            self._udaje_urazu(accident_id),
            ("2026-01-01", "2026-01-01", "2026-01-10"),
        )
        self.assertEqual(self._jmeno(accident_id), "Jan Novák")
        self.assertEqual(self._pocet("accident_dpn_periods"), 1)
        self.assertEqual(self._pocet("accident_dpn_record_updates"), 1)
        self.assertEqual(self._pocet("accident_dpn_care_returns"), 1)
        self.assertEqual(self._json_setreni_text(accident_id), puvodni_json)
        self.assertEqual(self._pocet("tasks"), 1)
        self.assertEqual(self._termin_ukolu(accident_id), "2026-02-01")

    def test_zpetna_kompatibilita_urazu_bez_obdobi(self) -> None:
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        accident_id = self._accident(
            accident_date=date(2026, 1, 10),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 5),
        )
        saved = accident_service.update_accident(
            accident_id,
            accident_date=date(2026, 3, 1),
            dpn_od=date(2026, 2, 1),
            dpn_do=None,
        )
        self.assertEqual(saved.accident_date, date(2026, 3, 1))
        self.assertEqual(saved.dpn_od, date(2026, 2, 1))
        self.assertIsNone(saved.dpn_do)
        neplatny = accident_service.update_accident(
            accident_id,
            dpn_od=date(2026, 4, 10),
            dpn_do=date(2026, 4, 1),
        )
        self.assertEqual(neplatny.dpn_do, date(2026, 4, 1))
        prazdna = accident_service.update_accident(
            accident_id,
            dpn_od=None,
            dpn_do=None,
        )
        self.assertIsNone(prazdna.dpn_od)
        self.assertIsNone(prazdna.dpn_do)
        vytvoreny = accident_service.create_accident(
            jmeno_prijmeni="Eva Nováková",
            year=2026,
            accident_date=date(2026, 5, 1),
            dpn_od=date(2026, 5, 2),
            dpn_do=date(2026, 5, 4),
        )
        self.assertEqual(vytvoreny.dpn_od, date(2026, 5, 2))
        self.assertEqual(vytvoreny.dpn_do, date(2026, 5, 4))

    def test_jina_zmena_u_urazu_s_obdobimi_zustava_povolena(self) -> None:
        accident_id = self._obdobi_pro_zmenu()
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        saved = accident_service.update_accident(
            accident_id,
            jmeno_prijmeni="Jiný Novák",
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
            accident_date=date(2026, 1, 1),
        )
        self.assertEqual(saved.jmeno_prijmeni, "Jiný Novák")
        self.assertEqual(self._pocet("accident_dpn_periods"), 1)

    def test_primy_zapis_repository_neobejde_validaci(self) -> None:
        accident_id = self._obdobi_pro_zmenu()
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        accident = accident_service.get_by_id(accident_id)
        accident.dpn_do = date(2026, 1, 22)
        with self.assertRaises(ObdobiChyba) as chyba:
            accident_service.repository.update(accident)
        self.assertEqual(str(chyba.exception), CHYBA_DPN_PREKRYV)
        self.assertEqual(self._udaje_urazu(accident_id)[2], "2026-01-10")

    def test_neplatna_prvotni_dpn_nema_vypocitanou_delku(self) -> None:
        accident_id = self._accident(dpn_od=date(2026, 1, 10), dpn_do=date(2026, 1, 1))
        prehled = self.service.nacist_dpn(accident_id, rozhodny_den=date(2026, 1, 31))
        self.assertEqual(prehled.obdobi, ())
        self.assertEqual(len(prehled.neplatna_obdobi), 1)
        self.assertIsNone(prehled.celkova_delka_k_rozhodnemu_dni)
        self.assertEqual(prehled.souvisla_obdobi, ())
        with self.assertRaises(ObdobiChyba):
            self.service.pridat_opakovane_dpn(
                accident_id,
                date(2026, 2, 1),
                date(2026, 2, 2),
                rozhodny_den=date(2026, 3, 31),
            )
        self.assertEqual(self._pocet("accident_dpn_periods"), 0)

    def _accident(self, **overrides) -> int:
        from moduly.kniha_urazu.modely.accident import Accident

        values = {
            "number": "1/2026",
            "year": 2026,
            "jmeno_prijmeni": "Jan Novák",
        }
        values.update(overrides)
        with self.session.transaction() as session:
            accident = Accident(**values)
            session.add(accident)
            session.flush()
            return int(accident.id)

    def _evidence(self, accident_id: int, period_id: int | None, poradi: int) -> None:
        from moduly.kniha_urazu.modely.accident_dpn_evidence import (
            AccidentDpnCareReturn,
            AccidentDpnRecordUpdate,
        )

        with self.session.transaction() as session:
            session.add(
                AccidentDpnRecordUpdate(
                    accident_id=accident_id,
                    period_id=period_id,
                    poradi=poradi,
                )
            )
            session.add(
                AccidentDpnCareReturn(
                    accident_id=accident_id,
                    period_id=period_id,
                    poradi=poradi,
                )
            )

    def _json_setreni(self, accident_id: int) -> None:
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        payload = json.dumps(
            {"dpn_care_return": {"return_mode": "návrat na dosavadní práci"}},
            ensure_ascii=False,
        )
        with self.session.transaction() as session:
            session.add(
                AccidentInvestigation(
                    accident_id=accident_id,
                    zajisteni_dukazu_json=payload,
                )
            )

    def _json_setreni_text(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT zajisteni_dukazu_json FROM accident_investigations "
                "WHERE accident_id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _obdobi_pro_zmenu(self) -> int:
        accident_id = self._accident(
            accident_date=date(2026, 1, 1),
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
        )
        self.service.pridat_opakovane_dpn(
            accident_id,
            date(2026, 1, 20),
            date(2026, 1, 25),
            rozhodny_den=date(2026, 3, 31),
        )
        return accident_id

    def _ukol(self, accident_id: int) -> None:
        from moduly.ukoly.modely.task import Task

        with self.session.transaction() as session:
            session.add(
                Task(
                    title="Původní úkol",
                    due_date=date(2026, 2, 1),
                    source_module="kniha_urazu",
                    source_record_id=accident_id,
                    created_at=datetime(2026, 1, 2, 8, 0),
                    updated_at=datetime(2026, 1, 2, 8, 0),
                )
            )

    def _jmeno(self, accident_id: int) -> str:
        connection = sqlite3.connect(str(self.database))
        try:
            return connection.execute(
                "SELECT jmeno_prijmeni FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()[0]
        finally:
            connection.close()

    def _udaje_urazu(self, accident_id: int) -> tuple[str | None, str | None, str | None]:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT accident_date, dpn_od, dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()
        return row[0], row[1], row[2]

    def _termin_ukolu(self, accident_id: int) -> str | None:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT due_date FROM tasks WHERE source_record_id = ?",
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()
        return None if row is None else row[0]

    def _dpn_sloupce(self, accident_id: int) -> tuple[str | None, str | None]:
        connection = sqlite3.connect(str(self.database))
        try:
            row = connection.execute(
                "SELECT dpn_od, dpn_do FROM accidents WHERE id = ?",
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()
        return row[0], row[1]

    def _pocet(self, table: str) -> int:
        return self._pocet_where(table, "1 = 1")

    def _pocet_where(self, table: str, condition: str) -> int:
        connection = sqlite3.connect(str(self.database))
        try:
            return int(
                connection.execute(
                    f'SELECT COUNT(*) FROM "{table}" WHERE {condition}'
                ).fetchone()[0]
            )
        finally:
            connection.close()
