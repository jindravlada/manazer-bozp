"""Výška řádků tabulkových panelů pracovní plochy při prvním zobrazení."""

from __future__ import annotations

import os
import unittest
from datetime import date
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.dashboard.attention_item import (
    ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION,
    ITEM_TYPE_MEETING,
    AttentionItem,
)
from core.dashboard.widget_accident_duties import COL_TITLE as COL_POVINNOST
from core.dashboard.widget_accident_duties import AccidentDutiesWidget
from core.dashboard.widget_upcoming_tasks import COL_TITLE as COL_NADCHZEJICI
from core.dashboard.widget_upcoming_tasks import UpcomingTasksWidget

KRATKY = "Krátký název"
DLOUHY = (
    "Dlouhý název povinnosti, který se v užším sloupci zalomí na více řádků "
    "a po roztažení panelu musí zůstat celý čitelný v nižším řádku."
)


def _polozka(typ: str, zdroj: int, nazev: str, den: date) -> AttentionItem:
    return AttentionItem(
        item_type=typ,
        source_id=zdroj,
        title=nazev,
        date=den,
        subtitle="Zdroj",
        status="",
        type_label_override="Úraz",
    )


class VyskaRadkuPlochyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_nadchazejici_a_povinnosti_se_prizpusobi_hned_pri_prvnim_zobrazeni(self) -> None:
        polozky = [
            _polozka(ITEM_TYPE_MEETING, 1, KRATKY, date(2026, 12, 22)),
            _polozka(ITEM_TYPE_MEETING, 2, DLOUHY, date(2026, 12, 23)),
        ]
        povinnosti = [
            _polozka(ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION, 3, KRATKY, date(2026, 12, 22)),
            _polozka(ITEM_TYPE_ACCIDENT_RECORD_OBLIGATION, 4, DLOUHY, date(2026, 12, 23)),
        ]
        with (
            patch(
                "core.dashboard.widget_upcoming_tasks.get_attention_items",
                return_value=polozky,
            ),
            patch(
                "core.dashboard.widget_accident_duties.get_attention_items",
                return_value=povinnosti,
            ),
        ):
            nadchazejici = UpcomingTasksWidget()
            povinnosti_panel = AccidentDutiesWidget()
            for tabulka, sloupec in (
                (nadchazejici.table, COL_NADCHZEJICI),
                (povinnosti_panel.table, COL_POVINNOST),
            ):
                tabulka.resizeRowsToContents()
            predcasne = {
                "nadchazejici": self._vyska(nadchazejici.table, COL_NADCHZEJICI, DLOUHY),
                "povinnosti": self._vyska(povinnosti_panel.table, COL_POVINNOST, DLOUHY),
            }
            host = QWidget()
            layout = QVBoxLayout(host)
            layout.addWidget(nadchazejici)
            layout.addWidget(povinnosti_panel)
            host.resize(1100, 700)
            host.show()
            self._app.processEvents()
            self.assertLess(
                self._vyska(nadchazejici.table, COL_NADCHZEJICI, DLOUHY),
                predcasne["nadchazejici"],
            )
            self.assertLess(
                self._vyska(povinnosti_panel.table, COL_POVINNOST, DLOUHY),
                predcasne["povinnosti"],
            )

            self._over_vysku(nadchazejici.table, COL_NADCHZEJICI)
            self._over_vysku(povinnosti_panel.table, COL_POVINNOST)

            host.resize(640, 700)
            self._app.processEvents()
            uzky_nadchazejici = self._vyska(nadchazejici.table, COL_NADCHZEJICI, DLOUHY)
            uzky_povinnosti = self._vyska(povinnosti_panel.table, COL_POVINNOST, DLOUHY)
            self.assertGreater(uzky_nadchazejici, self._vyska(nadchazejici.table, COL_NADCHZEJICI, KRATKY))
            self.assertGreater(uzky_povinnosti, self._vyska(povinnosti_panel.table, COL_POVINNOST, KRATKY))

            host.resize(1100, 700)
            self._app.processEvents()
            self.assertLess(
                self._vyska(nadchazejici.table, COL_NADCHZEJICI, DLOUHY),
                uzky_nadchazejici,
            )
            self.assertLess(
                self._vyska(povinnosti_panel.table, COL_POVINNOST, DLOUHY),
                uzky_povinnosti,
            )
            self._over_vysku(nadchazejici.table, COL_NADCHZEJICI)
            self._over_vysku(povinnosti_panel.table, COL_POVINNOST)
            host.close()
            host.deleteLater()
            self._app.processEvents()

    def _over_vysku(self, table, sloupec: int) -> None:
        self.assertTrue(table.wordWrap())
        self.assertFalse(table.isHidden())
        kratky = self._vyska(table, sloupec, KRATKY)
        dlouhy = self._vyska(table, sloupec, DLOUHY)
        self.assertGreaterEqual(kratky, table.fontMetrics().height())
        self.assertGreater(dlouhy, kratky)
        self.assertEqual(self._text(table, sloupec, DLOUHY), DLOUHY)
        ulozene = [table.rowHeight(radek) for radek in range(table.rowCount())]
        table.resizeRowsToContents()
        self._app.processEvents()
        self.assertEqual(
            ulozene,
            [table.rowHeight(radek) for radek in range(table.rowCount())],
        )

    def _radek(self, table, sloupec: int, text: str) -> int:
        for radek in range(table.rowCount()):
            bunka = table.item(radek, sloupec)
            if bunka is not None and bunka.text() == text:
                return radek
        self.fail(f"Chybí řádek {text!r}")

    def _vyska(self, table, sloupec: int, text: str) -> int:
        return table.rowHeight(self._radek(table, sloupec, text))

    def _text(self, table, sloupec: int, text: str) -> str:
        bunka = table.item(self._radek(table, sloupec, text), sloupec)
        assert bunka is not None
        return bunka.text()
