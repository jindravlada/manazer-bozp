"""Cizí zaměstnanec na našem pracovišti: jen oznámení jeho zaměstnavateli."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QGroupBox, QLabel, QRadioButton

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="cizi-zamestnanec-oznameni-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.theme.status_colors import STATUS_DONE_BG, STATUS_WARNING_BG
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_case_closure import (
        evaluate_accident_case_closure,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        METHOD_PORTAL_SUIP,
        OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
        OBLIGATION_CSSZ_USSZ_NEMOCENSKE,
        OBLIGATION_LABELS,
        OBLIGATION_OIP_OBU_OHLASENI,
        OBLIGATION_OO_OHLASENI,
        OBLIGATION_OZNAMENI_ZAMESTNAVATELI_POSTIZENEHO,
        OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
        OBLIGATION_VYHOTOVENI_ZAZNAMU,
        OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI,
        SITUACE_CIZI_ZAMESTNANEC_NA_NASEM,
        applicable_obligations,
        cssz_nemocenske_is_required,
        is_dpn_record_update_relevant,
        is_obligation_relevant,
        is_obligation_visible,
        obligation_default_deadline,
        obligation_key_from_row,
        obligation_rows_for_summary,
        obligations_summary_state,
    )
    from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
        is_accident_reporting_task_title,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.accident_table import AccidentTable
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.kniha_urazu.ui.tabs.tab_zapisovatel_zamestnavatel import SITUACE_OPTIONS
    from moduly.ukoly.modely.task import Task
    from moduly.ukoly.sluzby.task_service import task_service


NOTICE = OBLIGATION_OZNAMENI_ZAMESTNAVATELI_POSTIZENEHO
NOTICE_LABEL = OBLIGATION_LABELS[NOTICE]
CIZI = SITUACE_CIZI_ZAMESTNANEC_NA_NASEM
NAS_NA_CIZIM = "Úraz našeho zaměstnance na cizím pracovišti"
KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
KIND_SERIOUS = "závažný pracovní úraz"
KIND_OTHER = "drobné poranění bez další kategorie"
TODAY = date(2026, 12, 11)


class _Stub:
    def __init__(self, **kwargs):
        self.druh_urazu = kwargs.get("druh_urazu", "")
        self.podezreni_trestny_cin = kwargs.get("podezreni_trestny_cin", "NE")
        self.dpn_od = kwargs.get("dpn_od")
        self.dpn_do = kwargs.get("dpn_do")
        self.accident_date = kwargs.get("accident_date", date(2026, 4, 1))
        self.dalsi_zamestnavatel_typ = kwargs.get("dalsi_zamestnavatel_typ", "")


def _keys(accident, **kwargs) -> list[str]:
    return [
        item.key
        for item in applicable_obligations(accident, union_organization_active=True, **kwargs)
    ]


class CiziZamestnanecMatrixTestCase(unittest.TestCase):
    def test_situace_matches_card_options(self) -> None:
        self.assertEqual(SITUACE_OPTIONS[1], CIZI)
        self.assertEqual(SITUACE_OPTIONS[2], NAS_NA_CIZIM)
        self.assertEqual(obligation_key_from_row({"nazev": NOTICE_LABEL}), NOTICE)

    def test_only_employer_notice_is_required(self) -> None:
        accident = _Stub(
            dalsi_zamestnavatel_typ=CIZI,
            druh_urazu=KIND_SERIOUS,
            podezreni_trestny_cin="ANO",
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 3, 1),
        )
        for union_active in (True, False):
            keys = [
                item.key
                for item in applicable_obligations(
                    accident,
                    union_organization_active=union_active,
                )
            ]
            self.assertEqual(keys, [NOTICE])
        self.assertTrue(is_obligation_relevant(accident, NOTICE))
        self.assertFalse(is_obligation_relevant(accident, OBLIGATION_OO_OHLASENI))
        self.assertFalse(is_obligation_relevant(accident, OBLIGATION_OIP_OBU_OHLASENI))
        self.assertFalse(is_obligation_relevant(accident, OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU))
        self.assertFalse(is_obligation_relevant(accident, OBLIGATION_CSSZ_USSZ_NEMOCENSKE))
        self.assertFalse(is_obligation_relevant(accident, OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI))
        self.assertFalse(cssz_nemocenske_is_required(accident, today=TODAY))
        self.assertFalse(is_dpn_record_update_relevant(accident))
        self.assertIsNone(
            obligation_default_deadline(
                date(2026, 4, 1),
                obligation_key=NOTICE,
                section="ohlaseni",
            )
        )

    def test_other_situations_keep_existing_duties(self) -> None:
        common = dict(
            druh_urazu=KIND_OVER_3,
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 3, 1),
        )
        plain = _Stub(**common)
        nas = _Stub(dalsi_zamestnavatel_typ=NAS_NA_CIZIM, **common)
        self.assertEqual(_keys(plain), _keys(nas))
        self.assertNotIn(NOTICE, _keys(plain))
        self.assertIn(OBLIGATION_OO_OHLASENI, _keys(plain))
        self.assertIn(OBLIGATION_VYHOTOVENI_ZAZNAMU, _keys(plain))
        self.assertTrue(cssz_nemocenske_is_required(plain, today=TODAY))
        self.assertTrue(cssz_nemocenske_is_required(nas, today=TODAY))
        self.assertTrue(is_dpn_record_update_relevant(plain))
        self.assertTrue(is_dpn_record_update_relevant(nas))
        short = _Stub(druh_urazu=KIND_UP_TO_3, dpn_od=date(2026, 4, 1), dpn_do=date(2026, 4, 2))
        self.assertIn(OBLIGATION_OO_OHLASENI, _keys(short))
        self.assertNotIn(NOTICE, _keys(short))
        without_union = [
            item.key
            for item in applicable_obligations(short, union_organization_active=False)
        ]
        self.assertNotIn(OBLIGATION_OO_OHLASENI, without_union)

    def test_zou_is_orange_before_notice_and_green_after(self) -> None:
        accident = _Stub(
            dalsi_zamestnavatel_typ=CIZI,
            druh_urazu=KIND_OVER_3,
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 3, 1),
        )
        waiting_rows = obligation_rows_for_summary(accident, {})
        self.assertEqual(
            obligations_summary_state(accident, waiting_rows, TODAY, saved_data={}),
            "waiting",
        )
        self.assertFalse(waiting_rows[0].get("lhuta"))
        saved = {
            "admin_ohlaseni": [
                {
                    "key": NOTICE,
                    "datum": "2026-04-03",
                    "cas": "08:10",
                    "zpusob": "E-mail",
                    "upresneni": "telefonicky potvrzeno",
                }
            ],
            "admin_zaslani": [
                {"key": OBLIGATION_CSSZ_USSZ_NEMOCENSKE},
                {"key": OBLIGATION_ZAKONNA_POJISTOVNA_HLASENI},
                {
                    "key": OBLIGATION_OO_OHLASENI,
                    "lhuta": "2020-01-01",
                    "upresneni": "starý záznam",
                },
            ],
        }
        done_rows = obligation_rows_for_summary(accident, saved)
        self.assertEqual(
            obligations_summary_state(accident, done_rows, TODAY, saved_data=saved),
            "done",
        )
        notice = next(row for row in done_rows if row.get("key") == NOTICE)
        self.assertEqual(notice.get("datum"), "2026-04-03")
        self.assertFalse(notice.get("lhuta"))

    def test_historical_entries_stay_visible_and_do_not_change_other_rules(self) -> None:
        foreign = _Stub(dalsi_zamestnavatel_typ=CIZI, druh_urazu=KIND_UP_TO_3)
        historical_oo = {
            "key": OBLIGATION_OO_OHLASENI,
            "datum": "2026-04-02",
            "cas": "09:15",
            "zpusob": "E-mail",
            "upresneni": "vedoucí odborů",
        }
        self.assertTrue(
            is_obligation_visible(
                foreign,
                OBLIGATION_OO_OHLASENI,
                saved_data={"admin_ohlaseni": [historical_oo]},
            )
        )
        self.assertFalse(is_obligation_visible(foreign, OBLIGATION_OO_OHLASENI, saved_data={}))
        self.assertFalse(
            is_obligation_visible(
                foreign,
                OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                saved_data={
                    "admin_zaslani": [
                        {
                            "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                            "zpusob": METHOD_PORTAL_SUIP,
                        }
                    ]
                },
            )
        )
        dated_portal = {
            "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
            "datum": "2026-04-16",
            "zpusob": METHOD_PORTAL_SUIP,
            "upresneni": "podání 123",
        }
        self.assertTrue(
            is_obligation_visible(
                foreign,
                OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                saved_data={"admin_zaslani": [dated_portal]},
            )
        )
        plain_without_dpn = _Stub(druh_urazu=KIND_OVER_3)
        self.assertFalse(
            is_obligation_visible(
                plain_without_dpn,
                OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                saved_data={"admin_zaslani": [dated_portal]},
            )
        )
        self.assertFalse(is_obligation_visible(plain_without_dpn, NOTICE, saved_data={}))
        self.assertTrue(
            is_obligation_visible(
                plain_without_dpn,
                NOTICE,
                saved_data={
                    "admin_ohlaseni": [
                        {"key": NOTICE, "datum": "2026-04-03", "zpusob": "E-mail"}
                    ]
                },
            )
        )

    def test_notice_does_not_block_case_closure(self) -> None:
        foreign = _Stub(dalsi_zamestnavatel_typ=CIZI, druh_urazu=KIND_OTHER)
        plain = _Stub(druh_urazu=KIND_OTHER)
        foreign_check = evaluate_accident_case_closure(foreign, saved_data={})
        plain_check = evaluate_accident_case_closure(
            plain,
            saved_data={},
            union_organization_active=True,
        )
        self.assertTrue(foreign_check.allowed)
        self.assertNotIn(NOTICE_LABEL, foreign_check.unfinished_labels)
        self.assertFalse(plain_check.allowed)
        self.assertIn(
            OBLIGATION_LABELS[OBLIGATION_OO_OHLASENI],
            plain_check.unfinished_labels,
        )
        serious = _Stub(dalsi_zamestnavatel_typ=CIZI, druh_urazu=KIND_SERIOUS)
        serious_plain = _Stub(druh_urazu=KIND_SERIOUS)
        self.assertTrue(evaluate_accident_case_closure(serious, saved_data={}).allowed)
        serious_check = evaluate_accident_case_closure(
            serious_plain,
            saved_data={},
            union_organization_active=False,
        )
        self.assertIn(
            OBLIGATION_LABELS[OBLIGATION_OIP_OBU_OHLASENI],
            serious_check.unfinished_labels,
        )


class CiziZamestnanecDialogTestCase(unittest.TestCase):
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
            "jmeno_prijmeni": "Eva Malá",
            "pohlavi": "Žena",
            "datum_narozeni": date(1992, 5, 5),
            "druh_urazu": KIND_OVER_3,
            "accident_date": date(2026, 1, 6),
            "accident_time": "10:00",
            "popis_urazoveho_deje": "Pád",
            "dpn_od": date(2026, 1, 6),
            "dpn_do": date(2026, 2, 18),
            "vrchni_dozor": "OIP",
            "dalsi_zamestnavatel_typ": CIZI,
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

    def _titles(self, dialog: SetreniDialog) -> set[str]:
        return {box.title() for box in dialog.findChildren(QGroupBox)}

    def _notice_row(self, dialog: SetreniDialog) -> dict:
        for row in dialog.admin_ohlaseni_rows:
            if row.get("key") == NOTICE:
                return row
        self.fail("řádek oznámení chybí")
        return {}

    def test_dialog_shows_notice_fields_without_other_duties(self) -> None:
        accident = self._create()
        dialog = SetreniDialog(accident=accident)
        titles = self._titles(dialog)
        self.assertIn(NOTICE_LABEL, titles)
        self.assertIn("OHLÁŠENÍ", titles)
        self.assertNotIn(OBLIGATION_LABELS[OBLIGATION_OO_OHLASENI], titles)
        self.assertNotIn("ZÁZNAM O PRACOVNÍM ÚRAZU", titles)
        self.assertNotIn("NEMOCENSKÉ POJIŠTĚNÍ", titles)
        self.assertNotIn("ZÁKONNÁ POJIŠŤOVNA", titles)
        self.assertNotIn("AKTUALIZACE ZÁZNAMU PO UKONČENÍ DPN", titles)
        group = next(box for box in dialog.findChildren(QGroupBox) if box.title() == NOTICE_LABEL)
        labels = [label.text() for label in group.findChildren(QLabel)]
        self.assertIn("Datum ohlášení:", labels)
        self.assertIn("Čas ohlášení:", labels)
        self.assertIn("Způsob ohlášení:", labels)
        self.assertIn("Upřesnění:", labels)
        self.assertNotIn("Lhůta do:", labels)
        methods = [button.text() for button in group.findChildren(QRadioButton)]
        self.assertEqual(
            methods,
            ["Datová schránka", "E-mail", "Listinná podoba", "Jiný způsob"],
        )
        self.assertFalse(any(button.isChecked() for button in group.findChildren(QRadioButton)))
        titles_tasks = [task.title for task in task_service.get_all_tasks()]
        self.assertFalse(any(is_accident_reporting_task_title(title) for title in titles_tasks))
        self.assertFalse(any(NOTICE_LABEL in title for title in titles_tasks))
        dialog.close()

    def test_save_keeps_notice_and_historical_rows(self) -> None:
        accident = self._create()
        self._write(
            accident.id,
            {
                "admin_ohlaseni": [
                    {
                        "key": OBLIGATION_OO_OHLASENI,
                        "nazev": OBLIGATION_LABELS[OBLIGATION_OO_OHLASENI],
                        "datum": "2026-01-07",
                        "cas": "09:15",
                        "zpusob": "E-mail",
                        "upresneni": "vedoucí odborů",
                    }
                ],
                "admin_zaslani": [
                    {
                        "key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
                        "datum": "2026-02-20",
                        "zpusob": METHOD_PORTAL_SUIP,
                        "upresneni": "podání 123",
                    }
                ],
            },
        )
        dialog = SetreniDialog(accident=accident_service.get_by_id(accident.id))
        self.assertIn(OBLIGATION_LABELS[OBLIGATION_OO_OHLASENI], self._titles(dialog))
        self.assertIn("AKTUALIZACE ZÁZNAMU PO UKONČENÍ DPN", self._titles(dialog))
        row = self._notice_row(dialog)
        dialog._set_date_widget(row["datum"], date(2026, 1, 8))
        row["cas"].setText("11:40")
        row["upresneni"].setText("osobně předáno")
        dialog._set_radio_choice(row["zpusob"], "E-mail")
        dialog.accept()
        saved = self._saved(accident.id)
        notice = next(item for item in saved["admin_ohlaseni"] if item.get("key") == NOTICE)
        self.assertEqual(notice.get("datum"), "2026-01-08")
        self.assertEqual(notice.get("cas"), "11:40")
        self.assertEqual(notice.get("zpusob"), "E-mail")
        self.assertEqual(notice.get("upresneni"), "osobně předáno")
        self.assertFalse(notice.get("lhuta"))
        historical = next(
            item for item in saved["admin_ohlaseni"] if item.get("key") == OBLIGATION_OO_OHLASENI
        )
        self.assertEqual(historical.get("datum"), "2026-01-07")
        self.assertEqual(historical.get("cas"), "09:15")
        self.assertEqual(historical.get("zpusob"), "E-mail")
        self.assertEqual(historical.get("upresneni"), "vedoucí odborů")
        portal = next(
            item
            for item in saved["admin_zaslani"]
            if item.get("key") == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL
        )
        self.assertEqual(portal.get("datum"), "2026-02-20")
        self.assertEqual(portal.get("upresneni"), "podání 123")
        self.assertEqual(portal.get("zpusob"), METHOD_PORTAL_SUIP)
        reloaded = accident_service.get_by_id(accident.id)
        rows = obligation_rows_for_summary(reloaded, saved)
        table = AccidentTable()
        self.assertEqual(
            table._zou_color(reloaded, rows, TODAY, saved).name(),
            STATUS_DONE_BG,
        )
        self.assertFalse(any(is_accident_reporting_task_title(task.title) for task in task_service.get_all_tasks()))

    def test_other_situation_dialog_has_no_notice_and_keeps_union_task(self) -> None:
        accident = self._create(
            dalsi_zamestnavatel_typ=NAS_NA_CIZIM,
            druh_urazu=KIND_UP_TO_3,
            dpn_od=date(2026, 4, 1),
            dpn_do=date(2026, 4, 2),
        )
        dialog = SetreniDialog(accident=accident)
        titles = self._titles(dialog)
        self.assertNotIn(NOTICE_LABEL, titles)
        self.assertIn(OBLIGATION_LABELS[OBLIGATION_OO_OHLASENI], titles)
        self.assertNotIn("ZÁZNAM O PRACOVNÍM ÚRAZU", titles)
        self.assertTrue(
            any(is_accident_reporting_task_title(task.title) for task in task_service.get_all_tasks())
        )
        dialog.close()

    def test_table_color_before_notice(self) -> None:
        accident = self._create(druh_urazu=KIND_OTHER, dpn_od=None, dpn_do=None)
        saved = self._saved(accident.id)
        rows = obligation_rows_for_summary(accident, saved)
        table = AccidentTable()
        self.assertEqual(
            obligations_summary_state(accident, rows, TODAY, saved_data=saved),
            "waiting",
        )
        self.assertEqual(table._zou_color(accident, rows, TODAY, saved).name(), STATUS_WARNING_BG)


if __name__ == "__main__":
    unittest.main()
