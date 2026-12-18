"""Původní sekce aktualizace záznamu ustoupí nové evidenci, historický JSON zůstane."""

from __future__ import annotations

import importlib
import json
import os
import unittest
from datetime import date

from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from unittest.mock import patch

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

    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
        MIGRACE_VERZI_ZAZNAMU,
        nove_rozhrani_aktualizaci_je_aktivni,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        BEZ_ZMENY_AKTUALIZACE_ZAZNAMU,
        DPN_RECORD_UPDATE_KEY,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
    from moduly.kniha_urazu.ui.tabs.tab_po_ukonceni_dpn import (
        SECTION_AKTUALIZACE_ZAZNAMU,
        SECTION_PECE_NAVRA,
        SECTION_ROZSAH_NAHRADY,
    )


KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
HISTORIE_AKTUALIZACE = {
    "portal_suip_done": True,
    "portal_suip_date": "2026-04-16",
    "signed_record_done": True,
    "signed_record_date": "2026-04-17",
    "poznamka": "puvodni karta",
}


class LegacyRecordSectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        from core.database.session import get_session

        with get_session() as session:
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()
        self._priznak(False)

    def _priznak(self, zapnout: bool) -> None:
        from sqlalchemy import text

        from core.database.database_initializer import (
            _db_engine,
            _mark_data_migration_applied,
        )

        _mark_data_migration_applied(MIGRACE_VERZI_ZAZNAMU)
        if zapnout:
            return
        with _db_engine().connect() as connection:
            connection.execute(
                text("DELETE FROM data_migration_flags WHERE name = :name"),
                {"name": MIGRACE_VERZI_ZAZNAMU},
            )
            connection.commit()

    def _create(self, *, accident_date: date, dpn_od: date, dpn_do: date):
        return accident_service.create_accident(
            jmeno_prijmeni="Jan Novák",
            pohlavi="Muž",
            datum_narozeni=date(1990, 1, 1),
            druh_urazu=KIND_OVER_3,
            accident_date=accident_date,
            dpn_od=dpn_od,
            dpn_do=dpn_do,
            opatreni="Kontrola",
            zranena_cast_tela="Ruka",
        )

    def _json(self, accident_id: int) -> dict:
        investigation = investigation_service.get_or_create(accident_id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        if not str(raw).strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}

    def _seed(self, accident_id: int) -> dict:
        current = self._json(accident_id)
        current[DPN_RECORD_UPDATE_KEY] = dict(HISTORIE_AKTUALIZACE)
        current["historicky_klic"] = "ponechat"
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(current, ensure_ascii=False),
        )
        return self._json(accident_id)

    def _verze(self, accident_id: int) -> int:
        from sqlalchemy import text

        from core.database.database_initializer import _db_engine

        with _db_engine().connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT COUNT(*) FROM accident_record_versions
                    WHERE accident_id = :accident_id
                    """
                ),
                {"accident_id": accident_id},
            ).fetchone()
        return int(row[0])

    def test_aktivni_evidence_skryje_sekci_a_ponecha_json(self) -> None:
        self._priznak(True)
        accident = self._create(
            accident_date=date(2026, 4, 1),
            dpn_od=date(2026, 4, 1),
            dpn_do=date(2026, 4, 10),
        )
        self._seed(accident.id)
        self.assertTrue(nove_rozhrani_aktualizaci_je_aktivni(accident))
        self.assertEqual(self._verze(accident.id), 0)

        dialog = AccidentDialog(accident=accident)
        tab = dialog.tab_po_ukonceni_dpn_widget
        try:
            self.assertEqual(tab.update_group.title(), SECTION_AKTUALIZACE_ZAZNAMU)
            self.assertFalse(tab.update_group.isVisibleTo(tab))
            self.assertFalse(tab.signed_record_done.isEnabled())
            self.assertFalse(tab.signed_record_date.isEnabled())
            self.assertFalse(tab.portal_suip_done.isEnabled())
            self.assertTrue(tab.signed_record_done.isChecked())
            self.assertEqual(tab.signed_record_date.get_date(), date(2026, 4, 17))
            self.assertTrue(tab.section_groups[1].isVisibleTo(tab))
            self.assertEqual(tab.section_groups[1].title(), SECTION_PECE_NAVRA)
            self.assertEqual(tab.section_groups[2].title(), SECTION_ROZSAH_NAHRADY)
            self.assertTrue(tab.blok_prvotni.isVisibleTo(tab))

            tab.signed_record_done.setChecked(False)
            tab.signed_record_date.set_date_value(date(2026, 5, 1))
            self.assertIs(
                dialog.get_data()["dpn_record_update"],
                BEZ_ZMENY_AKTUALIZACE_ZAZNAMU,
            )
            accident_service.update_accident(accident.id, **dialog.get_data())
        finally:
            dialog.close()

        stored = self._json(accident.id)
        self.assertEqual(stored[DPN_RECORD_UPDATE_KEY], HISTORIE_AKTUALIZACE)
        self.assertEqual(stored["historicky_klic"], "ponechat")
        self.assertEqual(self._verze(accident.id), 0)

    def test_puvodni_rezim_sekci_ponecha_a_zapise(self) -> None:
        self._priznak(True)
        accident = self._create(
            accident_date=date(2025, 6, 1),
            dpn_od=date(2025, 6, 1),
            dpn_do=date(2025, 6, 10),
        )
        self.assertFalse(nove_rozhrani_aktualizaci_je_aktivni(accident))
        dialog = AccidentDialog(accident=accident)
        tab = dialog.tab_po_ukonceni_dpn_widget
        try:
            self.assertTrue(tab.update_group.isVisibleTo(tab))
            self.assertTrue(tab.signed_record_done.isEnabled())
            self.assertTrue(tab.signed_record_date.isEnabled())
            tab.signed_record_done.setChecked(True)
            tab.signed_record_date.set_date_value(date(2025, 6, 12))
            stav = dialog.get_data()["dpn_record_update"]
            self.assertTrue(stav["signed_record_done"])
            accident_service.update_accident(accident.id, **dialog.get_data())
        finally:
            dialog.close()

        stored = self._json(accident.id)[DPN_RECORD_UPDATE_KEY]
        self.assertTrue(stored["signed_record_done"])
        self.assertEqual(stored["signed_record_date"], "2025-06-12")
        self.assertNotIn("portal_suip_done", stored)

    def test_bez_migrace_sekce_u_noveho_rezimu_zustava(self) -> None:
        accident = self._create(
            accident_date=date(2026, 4, 1),
            dpn_od=date(2026, 4, 1),
            dpn_do=date(2026, 4, 10),
        )
        self.assertFalse(nove_rozhrani_aktualizaci_je_aktivni(accident))
        dialog = AccidentDialog(accident=accident)
        tab = dialog.tab_po_ukonceni_dpn_widget
        try:
            self.assertTrue(tab.update_group.isVisibleTo(tab))
            self.assertTrue(tab.signed_record_done.isEnabled())
            tab.signed_record_done.setChecked(True)
            tab.signed_record_date.set_date_value(date(2026, 4, 12))
            accident_service.update_accident(accident.id, **dialog.get_data())
        finally:
            dialog.close()

        stored = self._json(accident.id)[DPN_RECORD_UPDATE_KEY]
        self.assertTrue(stored["signed_record_done"])
        self.assertEqual(stored["signed_record_date"], "2026-04-12")

    def test_po_prvnim_ulozeni_sekce_zmizi(self) -> None:
        self._priznak(True)
        accident = self._create(
            accident_date=date(2026, 4, 1),
            dpn_od=date(2026, 4, 1),
            dpn_do=date(2026, 4, 10),
        )
        dialog = AccidentDialog()
        tab = dialog.tab_po_ukonceni_dpn_widget
        try:
            dialog.tab_uraz_widget.dpn_do.set_date_value(date(2026, 4, 10))
            self.assertTrue(tab.is_content_active())
            self.assertTrue(tab.update_group.isVisibleTo(tab))
            dialog._adopt_saved(accident)
            self.assertFalse(tab.update_group.isVisibleTo(tab))
            self.assertFalse(tab.signed_record_done.isEnabled())
            self.assertIs(
                dialog.get_data()["dpn_record_update"],
                BEZ_ZMENY_AKTUALIZACE_ZAZNAMU,
            )
            self.assertTrue(tab.section_groups[1].isVisibleTo(tab))
        finally:
            dialog.close()

    def test_primy_zapis_sluzby_se_nemneni(self) -> None:
        self._priznak(True)
        accident = self._create(
            accident_date=date(2026, 4, 1),
            dpn_od=date(2026, 4, 1),
            dpn_do=date(2026, 4, 10),
        )
        accident_service.update_accident(
            accident.id,
            dpn_record_update={
                "signed_record_done": True,
                "signed_record_date": date(2026, 4, 17),
            },
        )
        stored = self._json(accident.id)[DPN_RECORD_UPDATE_KEY]
        self.assertTrue(stored["signed_record_done"])
        self.assertEqual(stored["signed_record_date"], "2026-04-17")
        self.assertEqual(self._verze(accident.id), 0)


if __name__ == "__main__":
    unittest.main()
