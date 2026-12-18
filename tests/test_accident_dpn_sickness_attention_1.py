"""Signalizace podkladů k nemocenskému po souvislých úsecích DPN.

Seznam, pracovní plocha a Agenda čtou novou evidenci až po migraci.
Bez lhůty, bez červeného stavu a bez samostatného úkolu.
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
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from moduly.agenda.constants import ROW_STATE_OVERDUE
from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
    migrovat_odeslani_nemocenskeho,
    ulozit_odeslani_useku,
    vymazat_odeslani_useku,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
    SITUACE_CIZI_ZAMESTNANEC_NA_NASEM,
    applicable_obligations,
    cssz_nemocenske_is_required,
    obligations_summary_state,
)

ROZHODNY = date(2026, 6, 15)
KIND = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"


class AccidentDpnSicknessAttentionTests(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-sickness-attention-"))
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
        from core.dashboard.attention_item import (
            ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS,
            attention_item_is_overdue,
        )
        from core.dashboard.attention_service import get_attention_items
        from moduly.agenda.sluzby.agenda_service import get_agenda_items
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            accident_episode_service,
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        self.item_type = ITEM_TYPE_ACCIDENT_SICKNESS_DOCUMENTS
        self.overdue = attention_item_is_overdue
        self.attention = get_attention_items
        self.agenda = get_agenda_items
        self.episode = accident_episode_service
        self.accidents = accident_service
        self._union = patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=False,
        )
        self._union.start()

    def tearDown(self) -> None:
        self._union.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_bez_migrace_zustava_puvodni_signalizace_bez_upozorneni(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 20))
        self.assertEqual(self._polozky(accident.id), [])
        self.assertEqual(self._agenda(accident.id), [])
        self.assertEqual(self._souhrn(accident), "waiting")
        self.assertEqual(
            self._souhrn(
                accident,
                extra=[{"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE, "datum": "2026-01-18"}],
            ),
            "done",
        )
        self.assertEqual(self._polozky(accident.id), [])

    def test_patnact_den_vytvori_upozorneni_bez_upravy_urazu(self) -> None:
        accident = self._create(date(2026, 6, 1), None)
        self._migruj()
        self.assertEqual(self._polozky(accident.id, today=date(2026, 6, 14)), [])
        self.assertIn(
            self._souhrn(accident, today=date(2026, 6, 14)),
            {None, "done"},
        )
        polozky = self._polozky(accident.id, today=date(2026, 6, 15))
        self.assertEqual(len(polozky), 1)
        self.assertEqual(
            polozky[0].identity_key,
            f"accident-sickness-documents:{accident.id}:prvotni",
        )
        self.assertEqual(polozky[0].type_label, "ČSSZ / ÚSSZ – nemocenské pojištění")
        self.assertTrue(
            polozky[0].title.startswith("ČSSZ / ÚSSZ – nemocenské pojištění – ")
        )
        self.assertIn(f"č. {accident.number}", polozky[0].title)
        self.assertIn("DPN 01.06.2026–dosud", polozky[0].title)
        self.assertIsNone(polozky[0].date)
        self.assertFalse(self.overdue(polozky[0], today=date(2026, 6, 15)))
        self.assertNotIn("Po termínu", polozky[0].title)
        self.assertEqual(self._souhrn(accident, today=date(2026, 6, 15)), "waiting")

    def test_oddelene_useky_a_historie_a_navazujici_identita(self) -> None:
        oddelene = self._create(date(2026, 1, 1), date(2026, 1, 20))
        druhy = self._period(oddelene.id, date(2026, 3, 1), date(2026, 3, 20))
        self._json(oddelene.id, predano=True, datum="2026-01-16")
        navazujici = self._create(date(2026, 2, 1), date(2026, 2, 10))
        pokracovani = self._period(navazujici.id, date(2026, 2, 11), date(2026, 2, 20))
        self._migruj()

        polozky = self._polozky(oddelene.id)
        self.assertEqual(
            {item.identity_key for item in polozky},
            {
                f"accident-sickness-documents:{oddelene.id}:prvotni",
                f"accident-sickness-documents:{oddelene.id}:opakovane:{druhy}",
            },
        )
        self.assertTrue(all(item.date is None for item in polozky))
        self.assertIn("DPN 01.01.2026–20.01.2026", polozky[0].title + polozky[1].title)
        self.assertIn("DPN 01.03.2026–20.03.2026", polozky[0].title + polozky[1].title)
        self.assertEqual(self._souhrn(oddelene), "waiting")
        self.assertFalse(
            cssz_nemocenske_is_required(
                self._nacteny(navazujici.id),
                today=date(2026, 2, 10),
            )
        )

        jeden = self._polozky(navazujici.id)
        self.assertEqual(len(jeden), 1)
        self.assertEqual(
            jeden[0].identity_key,
            f"accident-sickness-documents:{navazujici.id}:prvotni",
        )
        self.assertIn("DPN 01.02.2026–20.02.2026", jeden[0].title)
        self.episode.upravit_opakovane_dpn(
            navazujici.id,
            pokracovani,
            date(2026, 2, 11),
            date(2026, 2, 28),
            rozhodny_den=ROZHODNY,
        )
        po_prodlouzeni = self._polozky(navazujici.id)
        self.assertEqual(len(po_prodlouzeni), 1)
        self.assertEqual(po_prodlouzeni[0].identity_key, jeden[0].identity_key)
        self.assertIn("DPN 01.02.2026–28.02.2026", po_prodlouzeni[0].title)

    def test_odeslani_skryje_upozorneni_a_vymazani_ho_vrati(self) -> None:
        accident = self._create(date(2026, 1, 1), date(2026, 1, 10))
        period_id = self._period(accident.id, date(2026, 3, 1), date(2026, 3, 20))
        self._migruj()
        self.assertEqual(len(self._polozky(accident.id)), 1)
        ulozit_odeslani_useku(
            accident.id,
            period_id,
            predano=True,
            kompletni=None,
            datum=date(2026, 3, 5),
            cas=None,
            zpusob="E-mail",
            upresneni=None,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(self._polozky(accident.id), [])
        self.assertEqual(self._agenda(accident.id), [])
        self.assertEqual(self._souhrn(accident), "done")
        vymazat_odeslani_useku(accident.id, period_id)
        self.assertEqual(len(self._polozky(accident.id)), 1)
        self.assertEqual(len(self._agenda(accident.id)), 1)
        self.assertEqual(self._souhrn(accident), "waiting")

    def test_cizi_zamestnanec_a_jiny_duvod_barvy(self) -> None:
        cizi = self._create(date(2026, 1, 1), date(2026, 1, 20))
        self._cizi(cizi.id)
        accident = self._create(date(2026, 1, 1), date(2026, 1, 20))
        self._migruj()
        self.assertEqual(self._polozky(cizi.id), [])
        self.assertNotEqual(self._souhrn(cizi), "waiting")

        hotove = self._hotove_radky(accident)
        self.assertEqual(
            obligations_summary_state(
                accident,
                hotove,
                ROZHODNY,
                saved_data={"admin_zaslani": hotove},
            ),
            "waiting",
        )
        prosle = [dict(radek) for radek in hotove]
        prosle[0] = {"key": prosle[0]["key"], "lhuta": "2026-01-02"}
        self.assertEqual(
            obligations_summary_state(
                accident,
                prosle,
                ROZHODNY,
                saved_data={"admin_zaslani": prosle},
            ),
            "overdue",
        )
        ulozit_odeslani_useku(
            accident.id,
            None,
            predano=True,
            kompletni=None,
            datum=date(2026, 1, 16),
            cas=None,
            zpusob="Datová schránka",
            upresneni=None,
            rozhodny_den=ROZHODNY,
        )
        self.assertEqual(
            obligations_summary_state(
                accident,
                prosle,
                ROZHODNY,
                saved_data={"admin_zaslani": prosle},
            ),
            "overdue",
        )
        splnene = [dict(radek) for radek in hotove]
        self.assertEqual(
            obligations_summary_state(
                accident,
                splnene,
                ROZHODNY,
                saved_data={"admin_zaslani": splnene},
            ),
            "done",
        )

    def test_otevreni_vede_do_sekce_a_nevznika_ukol(self) -> None:
        from core.windows.main_window import MainWindow
        from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
        from moduly.ukoly.sluzby.task_service import task_service

        accident = self._create(date(2026, 1, 1), date(2026, 1, 20))
        self._migruj()
        polozka = self._polozky(accident.id)[0]
        self.assertEqual(
            polozka.open_metadata.get("obligation_key"),
            OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
        )
        okno = MagicMock()
        MainWindow._open_attention_item(okno, polozka)
        okno._open_accident_reporting_by_id.assert_called_once_with(
            accident.id,
            focus_obligation_key=OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
        )
        agenda = self._agenda(accident.id)[0]
        self.assertEqual(agenda.identity_key, polozka.identity_key)
        self.assertEqual(agenda.title, polozka.title)
        self.assertEqual(agenda.type_label, "ČSSZ / ÚSSZ – nemocenské pojištění")
        self.assertIsNone(agenda.due_date)
        self.assertNotEqual(agenda.row_state, ROW_STATE_OVERDUE)

        dialog = SetreniDialog(
            accident=self._nacteny(accident.id),
            focus_obligation_key=OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
        )
        dialog.show()
        dialog._zamirit_na_nemocenske()
        self.app.processEvents()
        self.assertIs(
            dialog.focusWidget(),
            dialog.sekce_nemocenskeho.bloky()[0].datum,
        )
        dialog.close()

        nazvy = [task.title or "" for task in task_service.get_all_tasks()]
        self.assertFalse(any("ČSSZ" in nazev or "nemocensk" in nazev.lower() for nazev in nazvy))
        self.attention(today=ROZHODNY)
        znovu = [task.title or "" for task in task_service.get_all_tasks()]
        self.assertEqual(znovu, nazvy)

    def _create(self, dpn_od: date, dpn_do: date | None):
        return self.accidents.create_accident(
            jmeno_prijmeni="Jan Novák",
            accident_date=dpn_od,
            druh_urazu=KIND,
            dpn_od=dpn_od,
            dpn_do=dpn_do,
        )

    def _nacteny(self, accident_id: int):
        return self.accidents.get_by_id(accident_id)

    def _period(self, accident_id: int, zahajeni: date, ukonceni: date) -> int:
        prehled = self.episode.pridat_opakovane_dpn(
            accident_id,
            zahajeni,
            ukonceni,
            rozhodny_den=ROZHODNY,
        )
        return int(prehled.obdobi[-1].period_id)

    def _cizi(self, accident_id: int) -> None:
        from moduly.kniha_urazu.modely.accident import Accident

        with self.session.transaction() as session:
            accident = session.get(Accident, accident_id)
            accident.dalsi_zamestnavatel_typ = SITUACE_CIZI_ZAMESTNANEC_NA_NASEM

    def _json(self, accident_id: int, **fields) -> None:
        from moduly.kniha_urazu.sluzby.investigation_service import investigation_service

        row = {"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE}
        row.update(fields)
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps({"admin_zaslani": [row]}, ensure_ascii=False),
        )

    def _migruj(self) -> None:
        vysledek = migrovat_odeslani_nemocenskeho()
        self.assertTrue(vysledek.provedeno or vysledek.jiz_dokonceno)

    def _polozky(self, accident_id: int, *, today: date = ROZHODNY):
        return [
            item
            for item in self.attention(today=today)
            if item.item_type == self.item_type and int(item.source_id) == accident_id
        ]

    def _agenda(self, accident_id: int, *, today: date = ROZHODNY):
        return [
            item
            for item in self.agenda(today=today)
            if item.item_type == self.item_type and int(item.source_id) == accident_id
        ]

    def _souhrn(self, accident, *, today: date = ROZHODNY, extra=None) -> str | None:
        radky = self._hotove_radky(accident) + list(extra or [])
        return obligations_summary_state(
            accident,
            radky,
            today,
            saved_data={"admin_zaslani": radky},
        )

    def _hotove_radky(self, accident) -> list[dict]:
        return [
            {"key": item.key, "datum": "2026-01-20"}
            for item in applicable_obligations(accident, saved_data={})
        ]


if __name__ == "__main__":
    unittest.main()
