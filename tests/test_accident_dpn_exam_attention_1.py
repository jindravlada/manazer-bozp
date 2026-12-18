"""Upozornění na prohlídku z evidence po obdobích DPN. Pracovní plocha i Agenda."""

from __future__ import annotations

import importlib
import os
import sqlite3
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication, QScrollArea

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
        ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
        SOURCE_LABEL_KNIHA_URAZU,
    )
    from core.dashboard.attention_service import get_attention_items
    from core.windows.main_window import MainWindow
    from moduly.agenda.sluzby.agenda_service import get_agenda_items
    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.accident_dpn_evidence import (
        AccidentDpnCareReturn,
        AccidentDpnCareShared,
    )
    from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_dpn_care import (
        CARE_EXAM_DEADLINE,
        CARE_RETURN_DATE,
        CARE_RETURN_MODE,
        CARE_SEVERE_CONSEQUENCES,
        EXAM_REQUIRED_YES,
        RETURN_MODE_SAME,
        exam_deadline_from_return_date,
    )
    from moduly.kniha_urazu.sluzby.accident_dpn_care_periods import (
        MIGRACE_PECE_NAVRATU,
        migrovat_peci_a_navraty,
        ulozit_navrat,
        ulozit_spolecne_udaje,
    )
    from moduly.kniha_urazu.sluzby.accident_episode_service import accident_episode_service
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
    from moduly.kniha_urazu.ui.tabs.tab_po_ukonceni_dpn import TAB_PO_UKONCENI_DPN
    from moduly.ukoly.modely.task import Task


ROZHODNY = date(2026, 6, 1)
KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"


def _polozky():
    return [
        item
        for item in get_attention_items(today=ROZHODNY)
        if item.item_type == ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM
    ]


def _lhuta(navrat: date) -> date:
    return date.fromisoformat(exam_deadline_from_return_date(navrat))


def _den(value: date) -> str:
    return value.strftime("%d.%m.%Y")


class AccidentDpnExamAttentionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        from core.database.session import get_session

        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(AccidentDpnCareReturn))
            session.execute(delete(AccidentDpnCareShared))
            session.execute(delete(AccidentDpnPeriod))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()

    def _create(self, **overrides):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "pohlavi": "Muž",
            "datum_narozeni": date(1990, 1, 1),
            "druh_urazu": KIND_OVER_3,
            "accident_date": date(2026, 1, 1),
            "accident_time": "10:00",
            "popis_urazoveho_deje": "Pád",
            "dpn_od": date(2026, 1, 1),
            "dpn_do": date(2026, 1, 10),
            "vrchni_dozor": "OIP",
        }
        data.update(overrides)
        return accident_service.create_accident(**data)

    def _navrat(self, accident_id: int, period_id: int | None, navrat: date, prohlidka=None) -> None:
        ulozit_navrat(
            accident_id,
            period_id,
            datum_navratu=navrat,
            zpusob_navratu=RETURN_MODE_SAME,
            datum_prohlidky=prohlidka,
            vysledek_prohlidky=None,
            duvod_prohlidky=None,
            kategorie_prace=None,
            profesni_riziko=None,
        )

    def _tezke(self, accident_id: int) -> None:
        ulozit_spolecne_udaje(
            accident_id,
            kategorie_prace=None,
            profesni_riziko=None,
            tezke_nasledky=EXAM_REQUIRED_YES,
            bezvedomi_nebo_tezka_ujma=None,
            predpoklad_zmeny_zpusobilosti=None,
        )

    def _pridej(self, accident_id: int, zahajeni: date, ukonceni: date | None) -> int:
        prehled = accident_episode_service.pridat_opakovane_dpn(
            accident_id,
            zahajeni,
            ukonceni,
            rozhodny_den=ROZHODNY,
        )
        return int(prehled.obdobi[-1].period_id)

    def _pro_uraz(self, accident_id: int) -> list:
        return [item for item in _polozky() if item.source_id == accident_id]

    def test_separated_periods_have_separate_warnings(self) -> None:
        accident = self._create()
        self._tezke(accident.id)
        self._navrat(accident.id, None, date(2026, 1, 12))
        period_id = self._pridej(accident.id, date(2026, 1, 20), date(2026, 1, 28))
        self._navrat(accident.id, period_id, date(2026, 1, 30))

        items = self._pro_uraz(accident.id)
        self.assertEqual(len(items), 2)
        podle_identity = {item.identity_key: item for item in items}
        prvni = podle_identity[f"accident-extraordinary-exam:{accident.id}:prvotni"]
        druhy = podle_identity[
            f"accident-extraordinary-exam:{accident.id}:obdobi:{period_id}"
        ]
        self.assertEqual(prvni.date, _lhuta(date(2026, 1, 12)))
        self.assertEqual(druhy.date, _lhuta(date(2026, 1, 30)))
        self.assertIn(f"č. {accident.number}", prvni.title)
        self.assertIn(f"DPN {_den(date(2026, 1, 1))}–{_den(date(2026, 1, 10))}", prvni.title)
        self.assertIn(f"DPN {_den(date(2026, 1, 20))}–{_den(date(2026, 1, 28))}", druhy.title)
        self.assertEqual(prvni.subtitle, SOURCE_LABEL_KNIHA_URAZU)
        self.assertEqual(prvni.type_label, "Mimořádná prohlídka")
        self.assertEqual(prvni.open_metadata.get("focus_period_id"), None)
        self.assertEqual(druhy.open_metadata.get("focus_period_id"), period_id)
        agenda = {
            item.identity_key: item
            for item in get_agenda_items(today=ROZHODNY)
            if item.item_type == ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM
            and item.source_id == accident.id
        }
        self.assertEqual(set(agenda), set(podle_identity))
        self.assertEqual(agenda[druhy.identity_key].due_date, druhy.date)
        self.assertEqual(agenda[druhy.identity_key].title, druhy.title)

    def test_later_exam_clears_earlier_warnings_until_the_date_changes(self) -> None:
        accident = self._create()
        self._tezke(accident.id)
        self._navrat(accident.id, None, date(2026, 1, 12))
        period_id = self._pridej(accident.id, date(2026, 1, 20), date(2026, 1, 28))
        self._navrat(accident.id, period_id, date(2026, 1, 30), prohlidka=date(2026, 2, 2))

        self.assertEqual(self._pro_uraz(accident.id), [])
        agenda = [
            item
            for item in get_agenda_items(today=ROZHODNY)
            if item.item_type == ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM
            and item.source_id == accident.id
        ]
        self.assertEqual(agenda, [])

        self._navrat(accident.id, period_id, date(2026, 1, 30), prohlidka=date(2026, 1, 5))
        zbyva = self._pro_uraz(accident.id)
        self.assertEqual(len(zbyva), 1)
        self.assertTrue(zbyva[0].identity_key.endswith(":prvotni"))

        self._navrat(accident.id, period_id, date(2026, 1, 30), prohlidka=None)
        self.assertEqual(len(self._pro_uraz(accident.id)), 2)

        self._navrat(accident.id, period_id, date(2026, 1, 30), prohlidka=date(2026, 2, 2))
        pozdejsi = self._pridej(accident.id, date(2026, 4, 1), date(2026, 4, 10))
        self._navrat(accident.id, pozdejsi, date(2026, 4, 13))
        po_prohlidce = self._pro_uraz(accident.id)
        self.assertEqual(len(po_prohlidce), 1)
        self.assertEqual(
            po_prohlidce[0].identity_key,
            f"accident-extraordinary-exam:{accident.id}:obdobi:{pozdejsi}",
        )

    def test_consecutive_periods_make_one_warning(self) -> None:
        accident = self._create(dpn_do=date(2026, 1, 28))
        period_id = self._pridej(accident.id, date(2026, 1, 29), date(2026, 2, 26))
        self._navrat(accident.id, period_id, date(2026, 2, 27))

        items = self._pro_uraz(accident.id)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(
            item.identity_key,
            f"accident-extraordinary-exam:{accident.id}:obdobi:{period_id}",
        )
        self.assertIn(f"DPN {_den(date(2026, 1, 1))}–{_den(date(2026, 2, 26))}", item.title)
        self.assertEqual(item.date, _lhuta(date(2026, 2, 27)))
        self.assertNotIn(":prvotni", item.identity_key)

    def test_extension_removes_warning_until_the_block_ends(self) -> None:
        accident = self._create(dpn_do=date(2026, 3, 1))
        self._navrat(accident.id, None, date(2026, 3, 2))
        puvodni = self._pro_uraz(accident.id)
        self.assertEqual(len(puvodni), 1)
        self.assertTrue(puvodni[0].identity_key.endswith(":prvotni"))

        period_id = self._pridej(accident.id, date(2026, 3, 2), None)
        self.assertEqual(self._pro_uraz(accident.id), [])

        accident_episode_service.upravit_opakovane_dpn(
            accident.id,
            period_id,
            date(2026, 3, 2),
            date(2026, 3, 20),
            rozhodny_den=ROZHODNY,
        )
        self._navrat(accident.id, period_id, date(2026, 3, 21))
        items = self._pro_uraz(accident.id)
        self.assertEqual(len(items), 1)
        self.assertEqual(
            items[0].identity_key,
            f"accident-extraordinary-exam:{accident.id}:obdobi:{period_id}",
        )
        self.assertEqual(items[0].date, _lhuta(date(2026, 3, 21)))
        self.assertIn(f"DPN {_den(date(2026, 1, 1))}–{_den(date(2026, 3, 20))}", items[0].title)

    def test_fulfillment_removes_warning_and_history_does_not(self) -> None:
        accident = self._create(dpn_do=date(2026, 1, 28))
        self._navrat(accident.id, None, date(2026, 1, 29), prohlidka=date(2026, 2, 2))
        period_id = self._pridej(accident.id, date(2026, 1, 29), date(2026, 2, 26))
        self._navrat(accident.id, period_id, date(2026, 2, 27))
        self.assertEqual(len(self._pro_uraz(accident.id)), 1)

        self._navrat(accident.id, period_id, date(2026, 2, 27), prohlidka=date(2026, 3, 2))
        self.assertEqual(self._pro_uraz(accident.id), [])

    def test_return_change_updates_the_same_warning(self) -> None:
        accident = self._create(dpn_do=date(2026, 3, 1))
        self._navrat(accident.id, None, date(2026, 3, 2))
        prvni = self._pro_uraz(accident.id)[0]
        self._navrat(accident.id, None, date(2026, 3, 16))
        druhy = self._pro_uraz(accident.id)
        self.assertEqual(len(druhy), 1)
        self.assertEqual(druhy[0].identity_key, prvni.identity_key)
        self.assertEqual(druhy[0].date, _lhuta(date(2026, 3, 16)))
        self.assertNotEqual(druhy[0].date, prvni.date)

    def test_migration_replaces_json_without_showing_both(self) -> None:
        accident = self._create(dpn_do=date(2026, 1, 20))
        accident_service.update_accident(
            accident.id,
            dpn_care_return={
                CARE_SEVERE_CONSEQUENCES: EXAM_REQUIRED_YES,
                CARE_RETURN_DATE: date(2026, 1, 22),
                CARE_RETURN_MODE: RETURN_MODE_SAME,
                CARE_EXAM_DEADLINE: "1999-01-01",
            },
        )
        self._smazat_priznak()
        vysledek = migrovat_peci_a_navraty()
        self.assertTrue(vysledek.provedeno)

        starsi = self._create(
            jmeno_prijmeni="Eva Malá",
            dpn_od=date(2026, 2, 1),
            dpn_do=date(2026, 2, 10),
            accident_date=date(2026, 2, 1),
        )
        accident_service.update_accident(
            starsi.id,
            dpn_care_return={
                CARE_SEVERE_CONSEQUENCES: EXAM_REQUIRED_YES,
                CARE_RETURN_DATE: date(2026, 2, 12),
                CARE_RETURN_MODE: RETURN_MODE_SAME,
            },
        )

        nova = self._pro_uraz(accident.id)
        puvodni = self._pro_uraz(starsi.id)
        self.assertEqual(len(nova), 1)
        self.assertEqual(
            nova[0].identity_key,
            f"accident-extraordinary-exam:{accident.id}:prvotni",
        )
        self.assertEqual(nova[0].date, _lhuta(date(2026, 1, 22)))
        self.assertNotEqual(nova[0].date, date(1999, 1, 1))
        self.assertEqual(len(puvodni), 1)
        self.assertEqual(
            puvodni[0].identity_key,
            f"accident-extraordinary-exam:{starsi.id}",
        )
        self.assertNotIn("focus_period_id", puvodni[0].open_metadata)

    def test_open_lands_on_the_period_block(self) -> None:
        accident = self._create()
        self._tezke(accident.id)
        self._navrat(accident.id, None, date(2026, 1, 12))
        period_id = self._pridej(accident.id, date(2026, 1, 20), date(2026, 1, 28))
        self._navrat(accident.id, period_id, date(2026, 1, 30))
        druhy = next(
            item for item in self._pro_uraz(accident.id) if item.open_metadata.get("focus_period_id") == period_id
        )

        window = MagicMock()
        MainWindow._open_attention_item(window, druhy)
        window._open_accident_by_id.assert_called_once_with(
            accident.id,
            focus_tab=TAB_PO_UKONCENI_DPN,
            focus_period_id=period_id,
        )

        seen: list = []
        original = QScrollArea.ensureWidgetVisible

        def spy(scroll, widget, *args, **kwargs):
            seen.append(widget)
            return original(scroll, widget, *args, **kwargs)

        with patch.object(QScrollArea, "ensureWidgetVisible", spy):
            dialog = AccidentDialog(
                accident=accident,
                focus_tab=TAB_PO_UKONCENI_DPN,
                focus_period_id=period_id,
            )
            dialog.show()
            self.app.processEvents()
        tab = dialog.tab_po_ukonceni_dpn_widget
        self.assertEqual(dialog.tabs.tabText(dialog.tabs.currentIndex()), TAB_PO_UKONCENI_DPN)
        self.assertIs(tab.zvyrazneny_blok, tab._dalsi_bloky[0])
        self.assertEqual(tab.zvyrazneny_blok.period_id, period_id)
        self.assertTrue(tab.zvyrazneny_blok.je_rozbaleny())
        self.assertIn(tab.zvyrazneny_blok, seen)
        dialog.close()

        prvotni = AccidentDialog(
            accident=accident,
            focus_tab=TAB_PO_UKONCENI_DPN,
            focus_period_id=None,
        )
        self.assertIs(
            prvotni.tab_po_ukonceni_dpn_widget.zvyrazneny_blok,
            prvotni.tab_po_ukonceni_dpn_widget.blok_prvotni,
        )
        self.assertTrue(prvotni.tab_po_ukonceni_dpn_widget.blok_prvotni.je_rozbaleny())
        prvotni.close()

    def _smazat_priznak(self) -> None:
        database = storage_module.storage_service.database_path
        connection = sqlite3.connect(str(database))
        try:
            connection.execute(
                "DELETE FROM data_migration_flags WHERE name = ?",
                (MIGRACE_PECE_NAVRATU,),
            )
            connection.commit()
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
