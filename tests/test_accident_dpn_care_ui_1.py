"""Rozhraní péče po jednotlivých obdobích DPN. Pracovní plochu a Agendu nemění."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication, QGroupBox, QLabel

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="dpn-care-ui-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.modely.accident import Accident
    from moduly.kniha_urazu.modely.accident_dpn_evidence import (
        AccidentDpnCareReturn,
        AccidentDpnCareShared,
    )
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation
    from moduly.kniha_urazu.sluzby.accident_dpn_care import (
        CARE_EXAM_DEADLINE,
        RETURN_MODE_SAME,
        exam_deadline_from_return_date,
    )
    from moduly.kniha_urazu.sluzby.accident_dpn_care_periods import PeceNavratChyba
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
    from moduly.kniha_urazu.ui.tabs.tab_po_ukonceni_dpn import (
        SECTION_EXAM_EVALUATION,
        SECTION_ROZSAH_NAHRADY,
        EXAM_DEADLINE_UNTIL_LABEL,
        SOUHRN_VSE_SPLNENO,
        TEXT_PROHLIDKA_PROVEDENA,
        TEXT_SPLNENO_NASLEDNOU,
        TEXT_SPLNENO_PO_TERMINU,
        TEXT_SPLNENO_V_TERMINU,
        TEXT_SPOLECNE_UDAJE,
        TEXT_ZADOST_NASLEDNE,
    )


class AccidentDpnCareUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        from core.database.session import get_session

        with get_session() as session:
            session.execute(delete(AccidentDpnCareReturn))
            session.execute(delete(AccidentDpnCareShared))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(Accident))
            session.commit()

    def _create(self, **overrides):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "pohlavi": "Muž",
            "datum_narozeni": date(1990, 1, 1),
            "druh_urazu": "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny",
            "accident_date": date(2026, 1, 1),
            "dpn_od": date(2026, 1, 1),
            "dpn_do": date(2026, 1, 28),
            "opatreni": "Kontrola",
            "zranena_cast_tela": "Ruka",
        }
        data.update(overrides)
        return accident_service.create_accident(**data)

    def _pridej(self, dialog: AccidentDialog, zahajeni: date, ukonceni: date) -> None:
        dialog.tab_opakovane_dpn.zahajit_pridavani()
        dialog.tab_opakovane_dpn.form_od.set_date_value(zahajeni)
        dialog.tab_opakovane_dpn.form_do.set_date_value(ukonceni)
        dialog.tab_opakovane_dpn.potvrdit_button.click()
        self.app.processEvents()

    def _bypass(self, dialog: AccidentDialog) -> None:
        for tab in (
            dialog.tab_podatel_widget,
            dialog.tab_zamestnanec_widget,
            dialog.tab_uraz_widget,
            dialog.tab_pracoviste_widget,
            dialog.tab_dalsi_widget,
            dialog.tab_svedci_widget,
        ):
            if hasattr(tab, "validate"):
                tab.validate = MagicMock(return_value=[])

    def _odznaky(self, dialog: AccidentDialog) -> list[str]:
        tab = dialog.tab_po_ukonceni_dpn_widget
        return [tab.blok_prvotni.odznak.text(), *(blok.odznak.text() for blok in tab._dalsi_bloky)]

    def test_separated_periods_stay_separate_and_chronological(self) -> None:
        accident = self._create()
        dialog = AccidentDialog(accident=accident)
        self._pridej(dialog, date(2026, 1, 30), date(2026, 2, 26))
        tab = dialog.tab_po_ukonceni_dpn_widget
        self.assertEqual(len(tab._dalsi_bloky), 1)
        self.assertIn("01.01.2026", tab.blok_prvotni.text_zahlavi())
        self.assertIn("30.01.2026", tab._dalsi_bloky[0].text_zahlavi())
        self.assertFalse(tab._dalsi_bloky[0].pokracovani.isVisible())
        self.assertEqual(self._odznaky(dialog), ["Není povinná", "Není povinná"])
        self.assertEqual(tab.shared_care_hint.text(), TEXT_SPOLECNE_UDAJE)
        titles = [group.title() for group in tab.findChildren(QGroupBox)]
        self.assertEqual(titles.count(SECTION_ROZSAH_NAHRADY), 1)
        dialog.close()

    def test_later_period_keeps_exam_duty_out_of_shared_section(self) -> None:
        accident = self._create()
        dialog = AccidentDialog(accident=accident)
        self._pridej(dialog, date(2026, 1, 29), date(2026, 2, 26))
        tab = dialog.tab_po_ukonceni_dpn_widget
        exam = next(
            group
            for group in tab.findChildren(QGroupBox)
            if group.title() == SECTION_EXAM_EVALUATION
        )
        texty = "\n".join(label.text() for label in exam.findChildren(QLabel))
        self.assertNotIn("DPN delší než 8 týdnů", texty)
        self.assertNotIn("VYŽADOVÁNA", texty)
        self.assertIn("individuálně", tab.shared_care_hint.text())
        self.assertEqual(tab.blok_prvotni.odznak.text(), "Součást přerušení")
        self.assertEqual(tab._dalsi_bloky[0].odznak.text(), "Povinná")
        self.assertIn("přesahuje 8 týdnů", tab._dalsi_bloky[0].duvod.text())
        self.assertIn("Nesplněné prohlídky: 1", tab.exam_summary_banner.text())
        self.assertIn("#fff3cd", tab.exam_summary_banner.styleSheet())
        self.assertNotIn("není vyžadována", tab.exam_summary_banner.text())
        poradi = tab.section_groups[1].layout()
        exam = next(
            group
            for group in tab.findChildren(QGroupBox)
            if group.title() == SECTION_EXAM_EVALUATION
        )
        self.assertLess(poradi.indexOf(exam), poradi.indexOf(tab.exam_summary_banner))
        self.assertLess(
            poradi.indexOf(tab.exam_summary_banner),
            poradi.indexOf(tab.blok_prvotni),
        )
        dialog.close()

    def test_summary_uses_every_period_and_the_most_severe_state(self) -> None:
        accident = self._create(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 2, 26),
        )
        dialog = AccidentDialog(accident=accident)
        self._pridej(dialog, date(2026, 4, 1), date(2026, 5, 31))
        tab = dialog.tab_po_ukonceni_dpn_widget
        self.assertEqual(self._odznaky(dialog), ["Povinná", "Povinná"])
        self.assertIn("Nesplněné prohlídky: 2", tab.exam_summary_banner.text())
        self.assertIn("#fff3cd", tab.exam_summary_banner.styleSheet())

        tab.return_mode.setCurrentIndex(tab.return_mode.findData(RETURN_MODE_SAME))
        tab.return_date.set_date_value(date(2026, 3, 2))
        self.assertEqual(tab.blok_prvotni.odznak.text(), "Po termínu")
        self.assertEqual(tab._dalsi_bloky[0].odznak.text(), "Povinná")
        self.assertIn("po termínu", tab.exam_summary_banner.text())
        self.assertIn("Nesplněné prohlídky: 2", tab.exam_summary_banner.text())
        self.assertIn("#f8d7da", tab.exam_summary_banner.styleSheet())

        tab.exam_date.set_date_value(date(2026, 3, 4))
        tab._dalsi_bloky[0].exam_date.set_date_value(date(2026, 6, 2))
        self.assertEqual(tab.exam_summary_banner.text(), SOUHRN_VSE_SPLNENO)
        self.assertIn("#d9f0dd", tab.exam_summary_banner.styleSheet())
        self.assertEqual(self._odznaky(dialog), ["Splněno", "Splněno"])
        dialog.close()

    def test_deadline_color_inside_blocks_updates_before_save(self) -> None:
        accident = self._create(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 2, 26),
        )
        dialog = AccidentDialog(accident=accident)
        self._pridej(dialog, date(2026, 6, 1), date(2026, 8, 10))
        tab = dialog.tab_po_ukonceni_dpn_widget
        navrat = date(2026, 4, 20)
        tab.return_mode.setCurrentIndex(tab.return_mode.findData(RETURN_MODE_SAME))
        tab.return_date.set_date_value(navrat)
        termin = date.fromisoformat(exam_deadline_from_return_date(navrat))
        self.assertEqual(termin, date(2026, 4, 27))

        tab._rozhodny_den = date(2026, 4, 26)
        tab._refresh_care_relevance()
        self.assertIn(EXAM_DEADLINE_UNTIL_LABEL, tab.exam_deadline_label.text())
        self.assertIn("#fff3cd", tab.exam_deadline_label.styleSheet())

        tab._rozhodny_den = termin
        tab._refresh_care_relevance()
        self.assertIn("#fff3cd", tab.exam_deadline_label.styleSheet())
        self.assertNotIn("#f8d7da", tab.exam_deadline_label.styleSheet())

        tab._rozhodny_den = date(2026, 4, 28)
        tab._refresh_care_relevance()
        self.assertIn("#f8d7da", tab.exam_deadline_label.styleSheet())
        self.assertIn(EXAM_DEADLINE_UNTIL_LABEL, tab.exam_deadline_label.text())

        tab.exam_date.set_date_value(termin)
        self.assertEqual(tab.exam_deadline_label.text(), "\n".join((
            TEXT_PROHLIDKA_PROVEDENA,
            "Termín: 27.04.2026 | Provedeno: 27.04.2026",
            TEXT_SPLNENO_V_TERMINU,
        )))
        self.assertIn("#d9f0dd", tab.exam_deadline_label.styleSheet())
        self.assertNotIn(EXAM_DEADLINE_UNTIL_LABEL, tab.exam_deadline_label.text())

        tab.exam_date.set_date_value(date(2026, 4, 28))
        self.assertIn(TEXT_SPLNENO_PO_TERMINU, tab.exam_deadline_label.text())
        self.assertIn("Termín: 27.04.2026", tab.exam_deadline_label.text())
        self.assertIn("Provedeno: 28.04.2026", tab.exam_deadline_label.text())
        self.assertIn("#d9f0dd", tab.exam_deadline_label.styleSheet())
        self.assertEqual(tab.get_dpn_care_return()[CARE_EXAM_DEADLINE], "2026-04-27")
        self.assertEqual(tab.blok_prvotni.odznak.text(), "Splněno")

        druhy = tab._dalsi_bloky[0]
        druhy_navrat = date(2026, 8, 11)
        druhy.return_mode.setCurrentIndex(druhy.return_mode.findData(RETURN_MODE_SAME))
        druhy.return_date.set_date_value(druhy_navrat)
        druhy_termin = date.fromisoformat(exam_deadline_from_return_date(druhy_navrat))
        tab._rozhodny_den = druhy_termin
        tab._refresh_care_relevance()
        self.assertIn(EXAM_DEADLINE_UNTIL_LABEL, druhy.lhuta.text())
        self.assertIn(druhy_termin.strftime("%d.%m.%Y"), druhy.lhuta.text())
        self.assertIn("#fff3cd", druhy.lhuta.styleSheet())

        tab._rozhodny_den = druhy_termin.fromordinal(druhy_termin.toordinal() + 1)
        tab._refresh_care_relevance()
        self.assertIn("#f8d7da", druhy.lhuta.styleSheet())

        druhy.exam_date.set_date_value(druhy_termin.fromordinal(druhy_termin.toordinal() + 1))
        self.assertIn(TEXT_PROHLIDKA_PROVEDENA, druhy.lhuta.text())
        self.assertIn(TEXT_SPLNENO_PO_TERMINU, druhy.lhuta.text())
        self.assertIn(druhy_termin.strftime("%d.%m.%Y"), druhy.lhuta.text())
        self.assertIn("#d9f0dd", druhy.lhuta.styleSheet())
        self.assertEqual(tab.get_dpn_care_return()[CARE_EXAM_DEADLINE], "2026-04-27")
        dialog.close()

    def test_later_exam_settles_earlier_block_before_save(self) -> None:
        accident = self._create(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 2, 26),
        )
        dialog = AccidentDialog(accident=accident)
        self._pridej(dialog, date(2026, 4, 1), date(2026, 5, 31))
        tab = dialog.tab_po_ukonceni_dpn_widget
        navrat = date(2026, 3, 2)
        tab.return_mode.setCurrentIndex(tab.return_mode.findData(RETURN_MODE_SAME))
        tab.return_date.set_date_value(navrat)
        termin = date.fromisoformat(exam_deadline_from_return_date(navrat))
        druhy = tab._dalsi_bloky[0]
        druhy.return_mode.setCurrentIndex(druhy.return_mode.findData(RETURN_MODE_SAME))
        druhy.return_date.set_date_value(date(2026, 6, 1))
        self.assertEqual(druhy.zadost.text(), TEXT_ZADOST_NASLEDNE)
        self.assertEqual(tab.primary_zadost.text(), "")

        prohlidka = date(2026, 6, 2)
        druhy.exam_date.set_date_value(prohlidka)
        self.assertIsNone(tab.exam_date.get_date())
        self.assertEqual(tab.blok_prvotni.odznak.text(), "Splněno následnou prohlídkou")
        self.assertIn("#d9f0dd", tab.blok_prvotni.odznak.styleSheet())
        self.assertEqual(tab.exam_deadline_label.text(), "\n".join((
            TEXT_SPLNENO_NASLEDNOU,
            f"Termín: {termin.strftime('%d.%m.%Y')} | Následná prohlídka: 02.06.2026",
            TEXT_SPLNENO_PO_TERMINU,
        )))
        self.assertIn("#d9f0dd", tab.exam_deadline_label.styleSheet())
        self.assertEqual(druhy.odznak.text(), "Splněno")
        self.assertEqual(tab.exam_summary_banner.text(), SOUHRN_VSE_SPLNENO)

        druhy.exam_date.set_date_value(termin)
        self.assertIn(TEXT_SPLNENO_V_TERMINU, tab.exam_deadline_label.text())
        self.assertIn(termin.strftime("%d.%m.%Y"), tab.exam_deadline_label.text())
        self.assertIn("#d9f0dd", tab.exam_deadline_label.styleSheet())

        tab.exam_date.set_date_value(date(2026, 3, 4))
        druhy.exam_date.clear_date()
        self.assertEqual(tab.blok_prvotni.odznak.text(), "Splněno")
        self.assertNotIn("následnou", tab.exam_deadline_label.text())
        self.assertIn(TEXT_PROHLIDKA_PROVEDENA, tab.exam_deadline_label.text())

        tab.exam_date.clear_date()
        self.assertEqual(tab.blok_prvotni.odznak.text(), "Po termínu")
        self.assertIn("#f8d7da", tab.exam_deadline_label.styleSheet())
        self.assertIn(EXAM_DEADLINE_UNTIL_LABEL, tab.exam_deadline_label.text())
        dialog.close()

    def test_consecutive_periods_show_one_interruption_and_history(self) -> None:
        accident = self._create()
        dialog = AccidentDialog(accident=accident)
        tab = dialog.tab_po_ukonceni_dpn_widget
        tab.exam_date.set_date_value(date(2026, 2, 2))
        self._pridej(dialog, date(2026, 1, 29), date(2026, 2, 26))
        druhy = tab._dalsi_bloky[0]
        druhy.return_date.set_date_value(date(2026, 2, 20))
        self.assertIn("Pokračování nepřetržitého přerušení", druhy.pokracovani.text())
        self.assertIn("57 kalendářních dnů", druhy.pokracovani.text())
        self.assertEqual(self._odznaky(dialog)[0], "Součást přerušení")
        self.assertEqual(druhy.odznak.text(), "Po termínu")
        self.assertIn("02.02.2026", druhy.historie.text())
        self.assertIn("27.02.2026", druhy.lhuta.text())
        self.assertIn("přesahuje 8 týdnů", druhy.duvod.text())
        dialog.close()

    def test_save_keeps_period_values_and_discard_does_not_write(self) -> None:
        accident = self._create()
        dialog = AccidentDialog(
            accident=accident,
            on_persist=lambda data: accident_service.update_accident(accident.id, **data),
        )
        self._pridej(dialog, date(2026, 1, 30), date(2026, 2, 10))
        tab = dialog.tab_po_ukonceni_dpn_widget
        tab.return_mode.setCurrentIndex(tab.return_mode.findData(RETURN_MODE_SAME))
        tab.return_date.set_date_value(date(2026, 2, 2))
        tab._dalsi_bloky[0].return_mode.setCurrentIndex(
            tab._dalsi_bloky[0].return_mode.findData(RETURN_MODE_SAME)
        )
        tab._dalsi_bloky[0].return_date.set_date_value(date(2026, 2, 16))
        self.assertTrue(dialog._is_dirty())
        with patch(
            "core.widgets.editor_dialog_controller.confirm_unsaved_editor_close",
            return_value="discard",
        ):
            dialog.close()

        untouched = AccidentDialog(accident=accident_service.get_by_id(accident.id))
        self.assertIsNone(untouched.tab_po_ukonceni_dpn_widget.return_date.get_date())
        untouched.close()

        dialog = AccidentDialog(
            accident=accident_service.get_by_id(accident.id),
            on_persist=lambda data: accident_service.update_accident(accident.id, **data),
        )
        self._pridej(dialog, date(2026, 1, 30), date(2026, 2, 10))
        tab = dialog.tab_po_ukonceni_dpn_widget
        tab.work_category.setCurrentIndex(tab.work_category.findData("3"))
        tab.return_mode.setCurrentIndex(tab.return_mode.findData(RETURN_MODE_SAME))
        tab.return_date.set_date_value(date(2026, 2, 2))
        tab._dalsi_bloky[0].return_mode.setCurrentIndex(
            tab._dalsi_bloky[0].return_mode.findData(RETURN_MODE_SAME)
        )
        tab._dalsi_bloky[0].return_date.set_date_value(date(2026, 2, 16))
        tab._dalsi_bloky[0].kategorie.setCurrentIndex(
            tab._dalsi_bloky[0].kategorie.findData("1")
        )
        tab._dalsi_bloky[0].riziko.setCurrentIndex(
            tab._dalsi_bloky[0].riziko.findData("NE")
        )
        self._bypass(dialog)
        warnings: list = []
        with (
            patch.object(dialog, "_show_save_confirmation"),
            patch(
                "moduly.kniha_urazu.ui.accident_dialog.QMessageBox.warning",
                side_effect=lambda *args, **kwargs: warnings.append(args),
            ),
        ):
            dialog._save_keep_open()
        if warnings:
            self.fail(str(warnings))
        dialog._save_and_close()

        reopened = AccidentDialog(accident=accident_service.get_by_id(accident.id))
        tab = reopened.tab_po_ukonceni_dpn_widget
        self.assertEqual(tab.work_category.currentData(), "3")
        self.assertEqual(tab.return_date.get_date(), date(2026, 2, 2))
        self.assertEqual(tab._dalsi_bloky[0].return_date.get_date(), date(2026, 2, 16))
        self.assertEqual(tab._dalsi_bloky[0].kategorie.currentData(), "1")
        self.assertEqual(reopened.tab_uraz_widget.druh_urazu.value(), accident.druh_urazu)
        reopened.close()

    def test_invalid_care_rolls_back_with_the_accident(self) -> None:
        accident = self._create()
        dialog = AccidentDialog(accident=accident)
        data = dialog.get_data()
        dialog.close()
        data["jmeno_prijmeni"] = "Petr Nový"
        data["pece_evidence"]["sdilene"]["kategorie_prace"] = "9"
        with self.assertRaises(PeceNavratChyba):
            accident_service.update_accident(accident.id, **data)
        self.assertEqual(
            accident_service.get_by_id(accident.id).jmeno_prijmeni,
            "Jan Novák",
        )


if __name__ == "__main__":
    unittest.main()
