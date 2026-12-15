"""ZoÚ zahrnuje povinné neodeslané nemocenské. Výchozí Portál SÚIP není úkon."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QGroupBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="zou-cssz-portal-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.theme.status_colors import STATUS_DONE_BG, STATUS_MISSING_BG, STATUS_WARNING_BG
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        METHOD_PORTAL_SUIP,
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
        OBLIGATION_OO_OHLASENI,
        OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI,
        applicable_obligations,
        is_obligation_relevant,
        is_obligation_visible,
        obligation_default_deadline,
        obligation_rows_for_summary,
        obligations_summary_state,
        post_dpn_portal_default_method_only,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
        accident_reporting_task_service,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.accident_table import AccidentTable
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.ukoly.modely.task import Task
    from moduly.ukoly.sluzby.task_service import task_service


KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
TODAY = date(2026, 4, 20)


class _Stub:
    def __init__(self, **kwargs):
        self.druh_urazu = kwargs.get("druh_urazu", "")
        self.podezreni_trestny_cin = kwargs.get("podezreni_trestny_cin", "NE")
        self.dpn_od = kwargs.get("dpn_od")
        self.dpn_do = kwargs.get("dpn_do")
        self.accident_date = kwargs.get("accident_date")


class ZouCsszSummaryTestCase(unittest.TestCase):
    def test_required_unsent_cssz_is_orange_without_deadline_or_task_key(self) -> None:
        accident = _Stub(
            druh_urazu=KIND_OVER_3,
            dpn_od=date(2026, 4, 1),
            dpn_do=date(2026, 4, 20),
            accident_date=date(2026, 4, 1),
        )
        done = [
            {"key": item.key, "datum": "2026-04-10"}
            for item in applicable_obligations(accident, union_organization_active=True)
        ]
        self.assertEqual(
            obligations_summary_state(
                accident,
                done,
                TODAY,
                union_organization_active=True,
            ),
            "waiting",
        )
        self.assertIsNone(
            obligation_default_deadline(
                date(2026, 4, 1),
                obligation_key=OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
            )
        )
        self.assertNotIn(
            OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
            {item.key for item in applicable_obligations(accident)},
        )
        self.assertFalse(
            is_obligation_relevant(accident, OBLIGATION_CSSZ_USSZ_NEMOCENSKE)
        )

    def test_sent_cssz_and_insurer_do_not_change_done_or_overdue(self) -> None:
        accident = _Stub(
            druh_urazu=KIND_OVER_3,
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 2, 1),
            accident_date=date(2026, 1, 1),
        )
        done = [
            {"key": item.key, "datum": "2026-01-10"}
            for item in applicable_obligations(accident, union_organization_active=True)
        ]
        saved = {
            "admin_zaslani": done
            + [
                {"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE, "datum": "2026-02-02"},
                {"key": OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI},
            ]
        }
        self.assertEqual(
            obligations_summary_state(
                accident,
                done,
                TODAY,
                saved_data=saved,
                union_organization_active=True,
            ),
            "done",
        )
        overdue_rows = []
        for index, item in enumerate(
            applicable_obligations(accident, union_organization_active=True)
        ):
            if index == 0:
                overdue_rows.append({"key": item.key, "lhuta": "2026-01-02"})
            else:
                overdue_rows.append({"key": item.key, "datum": "2026-01-10"})
        self.assertEqual(
            obligations_summary_state(
                accident,
                overdue_rows,
                TODAY,
                saved_data={
                    "admin_zaslani": overdue_rows
                    + [{"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE}]
                },
                union_organization_active=True,
            ),
            "overdue",
        )

    def test_no_tracked_duty_stays_without_state(self) -> None:
        accident = _Stub(druh_urazu=KIND_UP_TO_3, dpn_od=date(2026, 4, 1), dpn_do=date(2026, 4, 2))
        self.assertIsNone(
            obligations_summary_state(
                accident,
                [],
                TODAY,
                union_organization_active=False,
            )
        )

    def test_optional_cssz_does_not_color_finished_notice(self) -> None:
        accident = _Stub(druh_urazu=KIND_UP_TO_3, dpn_od=date(2026, 4, 18), dpn_do=date(2026, 4, 20))
        rows = [{"key": OBLIGATION_OO_OHLASENI, "datum": "2026-04-19"}]
        self.assertEqual(
            obligations_summary_state(accident, rows, TODAY, union_organization_active=True),
            "done",
        )


class PortalDefaultVisibilityTestCase(unittest.TestCase):
    def test_default_portal_method_is_not_a_recorded_act(self) -> None:
        accident = _Stub(
            druh_urazu=KIND_UP_TO_3,
            dpn_od=date(2026, 2, 12),
            dpn_do=date(2026, 2, 13),
        )
        row = {
            "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
            "zpusob": METHOD_PORTAL_SUIP,
        }
        self.assertTrue(post_dpn_portal_default_method_only(row))
        self.assertFalse(
            is_obligation_visible(
                accident,
                OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                saved_data={"admin_zaslani": [row]},
                union_organization_active=True,
            )
        )
        historical = {
            "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
            "datum": "2026-04-16",
            "zpusob": METHOD_PORTAL_SUIP,
            "upresneni": "podání 123",
        }
        self.assertFalse(post_dpn_portal_default_method_only(historical))
        self.assertTrue(
            is_obligation_visible(
                accident,
                OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                saved_data={"admin_zaslani": [historical]},
                union_organization_active=True,
            )
        )

    def test_update_stays_hidden_when_dpn_never_started(self) -> None:
        accident = _Stub(druh_urazu=KIND_OVER_3, dpn_od=None, dpn_do=None)
        row = {
            "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
            "datum": "2026-04-16",
            "zpusob": METHOD_PORTAL_SUIP,
        }
        self.assertFalse(
            is_obligation_visible(
                accident,
                OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                saved_data={"admin_zaslani": [row]},
            )
        )


class PortalDefaultSaveTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        from core.database.session import get_session

        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()

    def _create(self, **overrides):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "pohlavi": "Muž",
            "datum_narozeni": date(1990, 1, 1),
            "druh_urazu": KIND_UP_TO_3,
            "accident_date": date(2026, 4, 1),
            "accident_time": "10:00",
            "popis_urazoveho_deje": "Pád",
            "dpn_od": date(2026, 4, 1),
            "dpn_do": date(2026, 4, 2),
            "vrchni_dozor": "OIP",
        }
        data.update(overrides)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        ):
            return accident_service.create_accident(**data)

    def _saved(self, accident_id: int) -> dict:
        raw = investigation_service.get_or_create(accident_id).zajisteni_dukazu_json or ""
        data = json.loads(raw) if str(raw).strip() else {}
        return data if isinstance(data, dict) else {}

    def _write(self, accident_id: int, payload: dict) -> None:
        current = self._saved(accident_id)
        current.update(payload)
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(current, ensure_ascii=False),
        )

    def _portal_row(self, accident_id: int) -> dict:
        for row in self._saved(accident_id).get("admin_zaslani") or []:
            if row.get("key") == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL:
                return row
        return {}

    def _section_visible(self, dialog: SetreniDialog) -> bool:
        return any(
            box.title() == "AKTUALIZACE ZÁZNAMU PO UKONČENÍ DPN"
            for box in dialog.findChildren(QGroupBox)
        )

    def test_save_does_not_store_default_portal_method(self) -> None:
        accident = self._create()
        dialog = SetreniDialog(accident=accident)
        self.assertFalse(self._section_visible(dialog))
        dialog.accept()
        stored = self._portal_row(accident.id)
        self.assertNotEqual(stored.get("zpusob"), METHOD_PORTAL_SUIP)
        self.assertFalse(stored.get("datum"))
        again = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        self.assertFalse(self._section_visible(again))
        again.close()

    def test_stored_default_method_stays_in_data_but_is_hidden(self) -> None:
        accident = self._create()
        self._write(
            accident.id,
            {
                "admin_zaslani": [
                    {
                        "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                        "zpusob": METHOD_PORTAL_SUIP,
                        "nazev": "OIP / OBÚ – aktualizace záznamu přes Portál SÚIP",
                    }
                ]
            },
        )
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        self.assertFalse(self._section_visible(dialog))
        dialog.close()
        self.assertEqual(self._portal_row(accident.id).get("zpusob"), METHOD_PORTAL_SUIP)

    def test_historical_portal_update_is_kept(self) -> None:
        accident = self._create()
        self._write(
            accident.id,
            {
                "admin_zaslani": [
                    {
                        "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                        "datum": "2026-04-16",
                        "zpusob": METHOD_PORTAL_SUIP,
                        "upresneni": "podání 123",
                    }
                ]
            },
        )
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        self.assertTrue(self._section_visible(dialog))
        dialog.accept()
        stored = self._portal_row(accident.id)
        self.assertEqual(stored.get("datum"), "2026-04-16")
        self.assertEqual(stored.get("upresneni"), "podání 123")
        self.assertEqual(stored.get("zpusob"), METHOD_PORTAL_SUIP)

    def test_real_update_duty_still_saves_portal_method(self) -> None:
        accident = self._create(druh_urazu=KIND_OVER_3, dpn_do=date(2026, 4, 15))
        dialog = SetreniDialog(accident=accident)
        self.assertTrue(self._section_visible(dialog))
        dialog.accept()
        self.assertEqual(self._portal_row(accident.id).get("zpusob"), METHOD_PORTAL_SUIP)
        titles = [task.title for task in task_service.get_all_tasks()]
        self.assertFalse(any("ČSSZ" in title or "nemocensk" in title.lower() for title in titles))

    def test_table_uses_orange_for_required_unsent_cssz(self) -> None:
        accident = self._create(druh_urazu=KIND_OVER_3, dpn_od=date(2026, 3, 1), dpn_do=date(2026, 4, 15))
        saved = self._saved(accident.id)
        rows = [
            {"key": item.key, "datum": "2026-04-10"}
            for item in applicable_obligations(accident, saved_data=saved)
        ]
        table = AccidentTable()
        self.assertEqual(
            obligations_summary_state(accident, rows, TODAY, saved_data=saved),
            "waiting",
        )
        self.assertEqual(table._zou_color(accident, rows, TODAY, saved).name(), STATUS_WARNING_BG)
        sent = dict(saved)
        sent_rows = list(sent.get("admin_zaslani") or [])
        sent_rows.append({"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE, "datum": "2026-04-16"})
        sent["admin_zaslani"] = sent_rows
        self.assertEqual(
            obligations_summary_state(accident, rows, TODAY, saved_data=sent),
            "done",
        )
        self.assertEqual(table._zou_color(accident, rows, TODAY, sent).name(), STATUS_DONE_BG)
        self.assertNotEqual(
            table._zou_color(accident, [{"key": OBLIGATION_OO_OHLASENI, "lhuta": "2026-03-02"}], TODAY, saved).name(),
            STATUS_DONE_BG,
        )
        self.assertEqual(
            table._zou_color(
                accident,
                [{"key": OBLIGATION_OO_OHLASENI, "lhuta": "2026-03-02"}],
                TODAY,
                saved,
            ).name(),
            STATUS_MISSING_BG,
        )
        accident_reporting_task_service.sync_for_accident(accident, saved)
        titles = [task.title for task in task_service.get_all_tasks()]
        self.assertFalse(any("ČSSZ" in title or "ÚSSZ" in title for title in titles))
        self.assertNotIn(
            OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
            {row.get("key") for row in obligation_rows_for_summary(accident, saved)},
        )


if __name__ == "__main__":
    unittest.main()
