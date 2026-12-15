"""Provedení aktualizace na Portálu SÚIP má jediný zdroj v ohlašovacích povinnostech."""

from __future__ import annotations

import importlib
import json
import os
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.temp_dir_helpers import create_tracked_temp_dir

_TMP = create_tracked_temp_dir()

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)
    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.dashboard.attention_item import (
        ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
        ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
        ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
    )
    from core.dashboard.attention_service import get_attention_items
    from core.theme.status_colors import STATUS_DONE_BG, STATUS_WARNING_BG
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        DPN_DISTRIBUTION_REMINDER_CALENDAR_DAYS,
        DPN_RECORD_UPDATE_KEY,
        DPN_SIGNED_RECORD_REMINDER_CALENDAR_DAYS,
        METHOD_PORTAL_SUIP,
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
        OBLIGATION_AKTUALIZACE_ZP,
        OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
        applicable_obligations,
        dpn_distribution_pending_keys,
        dpn_distribution_reminder_due,
        dpn_record_update_belongs_in_upcoming,
        dpn_record_update_overview_from_saved_data,
        dpn_signed_record_reminder_due,
        obligation_rows_for_summary,
        obligations_summary_state,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
    from moduly.kniha_urazu.ui.accident_table import AccidentTable
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.ukoly.modely.task import Task


KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
STALE_PORTAL_DATE = "2026-12-11"
PORTAL_DATE = date(2026, 4, 6)
SIGNED_DATE = date(2026, 4, 7)
TODAY = date(2026, 4, 20)
UNION = patch(
    "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
    return_value=True,
)


def _items(item_type, *, today=TODAY):
    with UNION:
        found = get_attention_items(today=today)
    return [item for item in found if item.item_type == item_type]


class PortalUpdateSourceTestCase(unittest.TestCase):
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

    def _create(self):
        with UNION:
            return accident_service.create_accident(
                jmeno_prijmeni="Jan Novák",
                pohlavi="Muž",
                datum_narozeni=date(1990, 1, 1),
                druh_urazu=KIND_OVER_3,
                accident_date=date(2026, 4, 1),
                accident_time="10:00",
                popis_urazoveho_deje="Pád",
                dpn_od=date(2026, 4, 1),
                dpn_do=date(2026, 4, 4),
                podezreni_trestny_cin="NE",
                vrchni_dozor="OIP",
            )

    def _saved(self, accident_id: int) -> dict:
        investigation = investigation_service.get_or_create(accident_id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        if not str(raw).strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}

    def _write(self, accident_id: int, payload: dict) -> dict:
        current = self._saved(accident_id)
        current.update(payload)
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(current, ensure_ascii=False),
        )
        return self._saved(accident_id)

    def _seed(self, accident, *, zp_update_datum: str = "2026-04-05", signed: bool = True) -> dict:
        saved = self._saved(accident.id)
        rows = []
        for item in applicable_obligations(
            accident,
            saved_data=saved,
            union_organization_active=True,
        ):
            if item.key == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL:
                rows.append(
                    {
                        "key": item.key,
                        "datum": "",
                        "zpusob": METHOD_PORTAL_SUIP,
                        "predano": False,
                        "kompletni": False,
                    }
                )
                continue
            datum = zp_update_datum if item.key == OBLIGATION_AKTUALIZACE_ZP else "2026-04-05"
            rows.append(
                {
                    "key": item.key,
                    "datum": datum,
                    "predano": False,
                    "kompletni": False,
                }
            )
        rows.append({"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE, "datum": "2026-04-05"})
        return self._write(
            accident.id,
            {
                "admin_ohlaseni": [],
                "admin_zaslani": rows,
                DPN_RECORD_UPDATE_KEY: {
                    "portal_suip_done": False,
                    "portal_suip_date": STALE_PORTAL_DATE,
                    "signed_record_done": signed,
                    "signed_record_date": SIGNED_DATE.isoformat() if signed else None,
                },
            },
        )

    def _row(self, saved: dict, key: str) -> dict:
        for row in (saved.get("admin_ohlaseni") or []) + (saved.get("admin_zaslani") or []):
            if row.get("key") == key:
                return row
        return {}

    def _summary(self, accident, saved: dict) -> str | None:
        rows = obligation_rows_for_summary(
            accident,
            saved,
            union_organization_active=True,
        )
        return obligations_summary_state(
            accident,
            rows,
            TODAY,
            saved_data=saved,
            union_organization_active=True,
        )

    def _portal_widget(self, dialog: SetreniDialog) -> dict:
        return next(
            row
            for row in dialog.admin_dpn_rows
            if row.get("key") == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL
        )

    def _set_portal_date(self, accident, portal_date: date | None) -> None:
        with UNION:
            dialog = SetreniDialog(accident=accident)
            self._portal_widget(dialog)["datum"].set_date_value(portal_date)
            self.assertTrue(dialog._persist())
            dialog.close()

    def test_card_ignores_stale_copy_and_does_not_save_it(self) -> None:
        accident = self._create()
        saved = self._seed(accident)
        overview = dpn_record_update_overview_from_saved_data(
            accident,
            saved,
            union_organization_active=True,
        )
        self.assertFalse(overview["portal_suip_done"])
        self.assertIsNone(overview["portal_suip_date"])
        self.assertTrue(overview["signed_record_done"])
        self.assertEqual(overview["signed_record_date"], SIGNED_DATE.isoformat())

        dialog = AccidentDialog(accident=accident)
        tab = dialog.tab_po_ukonceni_dpn_widget
        self.assertFalse(tab.portal_suip_done.isChecked())
        self.assertIsNone(tab.portal_suip_date.get_date())
        self.assertFalse(tab.portal_suip_done.isEnabled())
        self.assertFalse(tab.portal_suip_date.isEnabled())
        self.assertTrue(tab.signed_record_done.isChecked())
        self.assertEqual(tab.signed_record_date.get_date(), SIGNED_DATE)
        accident_service.update_accident(accident.id, **dialog.get_data())
        dialog.close()

        stored = self._saved(accident.id)
        record = stored[DPN_RECORD_UPDATE_KEY]
        self.assertNotIn("portal_suip_done", record)
        self.assertNotIn("portal_suip_date", record)
        self.assertTrue(record["signed_record_done"])
        self.assertEqual(record["signed_record_date"], SIGNED_DATE.isoformat())
        self.assertEqual(
            self._row(stored, OBLIGATION_AKTUALIZACE_ZAMESTNANEC).get("datum"),
            "2026-04-05",
        )
        self.assertEqual(self._row(stored, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL).get("datum"), "")

    def test_adding_and_removing_portal_date_updates_dashboard_zou_and_summary(self) -> None:
        self.assertEqual(DPN_SIGNED_RECORD_REMINDER_CALENDAR_DAYS, 2)
        accident = self._create()
        self._seed(accident)
        table = AccidentTable()

        def assert_waiting() -> None:
            saved = self._saved(accident.id)
            reloaded = accident_service.get_by_id(accident.id)
            self.assertEqual(self._summary(reloaded, saved), "waiting")
            rows = obligation_rows_for_summary(
                reloaded,
                saved,
                union_organization_active=True,
            )
            self.assertEqual(
                table._zou_color(reloaded, rows, TODAY, saved).name(),
                STATUS_WARNING_BG,
            )
            summary = table.compute_summary([reloaded])
            self.assertEqual(summary["zou_waiting"], 1)
            self.assertEqual(summary["zou_done"], 0)
            items = _items(ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].source_id, accident.id)
            self.assertEqual(items[0].date, date(2026, 4, 4))
            self.assertTrue(
                dpn_record_update_belongs_in_upcoming(
                    reloaded,
                    saved,
                    union_organization_active=True,
                )
            )

        assert_waiting()
        self._set_portal_date(accident, PORTAL_DATE)

        saved = self._saved(accident.id)
        reloaded = accident_service.get_by_id(accident.id)
        overview = dpn_record_update_overview_from_saved_data(
            reloaded,
            saved,
            union_organization_active=True,
        )
        self.assertTrue(overview["portal_suip_done"])
        self.assertEqual(overview["portal_suip_date"], PORTAL_DATE.isoformat())
        self.assertTrue(overview["signed_record_done"])
        self.assertEqual(self._summary(reloaded, saved), "done")
        rows = obligation_rows_for_summary(
            reloaded,
            saved,
            union_organization_active=True,
        )
        self.assertEqual(
            table._zou_color(reloaded, rows, TODAY, saved).name(),
            STATUS_DONE_BG,
        )
        summary = table.compute_summary([reloaded])
        self.assertEqual(summary["zou_done"], 1)
        self.assertEqual(summary["zou_waiting"], 0)
        self.assertEqual(_items(ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE), [])
        card = AccidentDialog(accident=reloaded)
        tab = card.tab_po_ukonceni_dpn_widget
        self.assertTrue(tab.portal_suip_done.isChecked())
        self.assertEqual(tab.portal_suip_date.get_date(), PORTAL_DATE)
        self.assertTrue(tab.signed_record_done.isChecked())
        card.close()

        self._set_portal_date(accident, None)
        assert_waiting()
        stored = self._saved(accident.id)
        self.assertTrue(stored[DPN_RECORD_UPDATE_KEY]["signed_record_done"])
        self.assertEqual(
            stored[DPN_RECORD_UPDATE_KEY]["signed_record_date"],
            SIGNED_DATE.isoformat(),
        )
        self.assertEqual(
            stored[DPN_RECORD_UPDATE_KEY]["portal_suip_date"],
            STALE_PORTAL_DATE,
        )
        self.assertEqual(
            self._row(stored, OBLIGATION_AKTUALIZACE_ZAMESTNANEC).get("datum"),
            "2026-04-05",
        )
        cleared = AccidentDialog(accident=accident_service.get_by_id(accident.id))
        self.assertFalse(cleared.tab_po_ukonceni_dpn_widget.portal_suip_done.isChecked())
        self.assertIsNone(cleared.tab_po_ukonceni_dpn_widget.portal_suip_date.get_date())
        cleared.close()

    def test_signature_and_distribution_follow_portal_row_only(self) -> None:
        self.assertEqual(DPN_DISTRIBUTION_REMINDER_CALENDAR_DAYS, 2)
        accident = self._create()
        saved = self._seed(accident, zp_update_datum="", signed=False)
        self.assertIsNone(
            dpn_signed_record_reminder_due(
                accident,
                saved,
                union_organization_active=True,
            )
        )
        self.assertIsNone(
            dpn_distribution_reminder_due(
                accident,
                saved,
                union_organization_active=True,
            )
        )
        self.assertEqual(saved[DPN_RECORD_UPDATE_KEY]["portal_suip_date"], STALE_PORTAL_DATE)

        self._set_portal_date(accident, PORTAL_DATE)
        saved = self._saved(accident.id)
        reloaded = accident_service.get_by_id(accident.id)
        self.assertEqual(
            dpn_signed_record_reminder_due(
                reloaded,
                saved,
                union_organization_active=True,
            ),
            date(2026, 4, 8),
        )
        sign_items = _items(ITEM_TYPE_ACCIDENT_SIGNED_RECORD)
        self.assertEqual(len(sign_items), 1)
        self.assertEqual(sign_items[0].date, date(2026, 4, 8))
        self.assertEqual(_items(ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION), [])
        self.assertEqual(saved[DPN_RECORD_UPDATE_KEY]["portal_suip_date"], STALE_PORTAL_DATE)

        card = AccidentDialog(accident=reloaded)
        card.tab_po_ukonceni_dpn_widget.signed_record_done.setChecked(True)
        card.tab_po_ukonceni_dpn_widget.signed_record_date.set_date_value(SIGNED_DATE)
        accident_service.update_accident(reloaded.id, **card.get_data())
        card.close()

        saved = self._saved(accident.id)
        reloaded = accident_service.get_by_id(accident.id)
        self.assertIsNone(
            dpn_signed_record_reminder_due(
                reloaded,
                saved,
                union_organization_active=True,
            )
        )
        self.assertEqual(
            dpn_distribution_reminder_due(
                reloaded,
                saved,
                union_organization_active=True,
            ),
            date(2026, 4, 9),
        )
        pending = dpn_distribution_pending_keys(
            reloaded,
            saved,
            union_organization_active=True,
        )
        self.assertIn(OBLIGATION_AKTUALIZACE_ZP, pending)
        self.assertNotIn(OBLIGATION_AKTUALIZACE_ZAMESTNANEC, pending)
        dist = _items(ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION)
        self.assertEqual(
            {item.open_metadata.get("obligation_key") for item in dist},
            {OBLIGATION_AKTUALIZACE_ZP},
        )
        self.assertNotIn("portal_suip_date", saved[DPN_RECORD_UPDATE_KEY])

        self._set_portal_date(reloaded, None)
        saved = self._saved(accident.id)
        reloaded = accident_service.get_by_id(accident.id)
        self.assertIsNone(
            dpn_signed_record_reminder_due(
                reloaded,
                saved,
                union_organization_active=True,
            )
        )
        self.assertIsNone(
            dpn_distribution_reminder_due(
                reloaded,
                saved,
                union_organization_active=True,
            )
        )
        self.assertEqual(_items(ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION), [])
        self.assertEqual(_items(ITEM_TYPE_ACCIDENT_SIGNED_RECORD), [])
        self.assertTrue(saved[DPN_RECORD_UPDATE_KEY]["signed_record_done"])
        self.assertEqual(
            saved[DPN_RECORD_UPDATE_KEY]["signed_record_date"],
            SIGNED_DATE.isoformat(),
        )
        self.assertEqual(self._row(saved, OBLIGATION_AKTUALIZACE_ZP).get("datum") or "", "")
        self.assertEqual(
            self._row(saved, OBLIGATION_AKTUALIZACE_ZAMESTNANEC).get("datum"),
            "2026-04-05",
        )


if __name__ == "__main__":
    unittest.main()
