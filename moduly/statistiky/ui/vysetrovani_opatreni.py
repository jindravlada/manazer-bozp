"""Záložka Vyšetřování a opatření.

Přehled jen čte evidenci. Ovládání zůstává nahoře, graf a tabulka pod ním.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.vysetrovani_opatreni import (
    NEZJISTENO,
    ZOBRAZENI,
    ZOBRAZENI_OPATRENI,
    ZOBRAZENI_VYSETROVANI,
    ZOBRAZENI_VYVOJ,
    sestavit_prehled_vysetrovani_opatreni,
)
from moduly.statistiky.ui.grafy import GrafPrehledu

_VYSKA_GRAFU_MIN = 160
_VYSKA_GRAFU_MAX = 480
_BARVA_HOTOVO = "#047857"
_BARVA_OTEVRENE = "#d97706"
_BARVA_PO_TERMINU = "#be123c"
_BARVA_NEZJISTENO = "#9ca3af"
_BARVY_STAVU = {
    "S dokončeným vyšetřováním": _BARVA_HOTOVO,
    "S rozpracovaným vyšetřováním": _BARVA_OTEVRENE,
    "Bez evidovaného vyšetřování": _BARVA_NEZJISTENO,
    NEZJISTENO: _BARVA_NEZJISTENO,
    "Splněná": _BARVA_HOTOVO,
    "Čeká na kontrolu": _BARVA_OTEVRENE,
    "Nesplněná v termínu": _BARVA_OTEVRENE,
    "Nesplněná po termínu": _BARVA_PO_TERMINU,
    "Nesplněná bez termínu": _BARVA_NEZJISTENO,
}


class VysetrovaniOpatreniPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._zacatek: date | None = None
        self._konec: date | None = None
        self._rozhodny: date | None = None
        self._rezim = ""
        self._profil: StatistickyProfil | None = None
        self._hotovy_prehled = None

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Vyšetřování a opatření")
        nadpis.setObjectName("SectionTitle")
        nadpis.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(nadpis)

        ovladani = QHBoxLayout()
        self.zobrazeni = QComboBox()
        for klic, nazev in ZOBRAZENI:
            self.zobrazeni.addItem(nazev, klic)
        ovladani.addWidget(QLabel("Zobrazení"))
        ovladani.addWidget(self.zobrazeni)
        ovladani.addStretch()
        layout.addLayout(ovladani)

        self.stav = QLabel()
        self.stav.setObjectName("InfoText")
        self.stav.setWordWrap(True)
        self.stav.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.stav)

        self.graf = GrafPrehledu("Vyšetřování a opatření")
        self.graf.setMinimumHeight(_VYSKA_GRAFU_MIN)
        self.graf.setMaximumHeight(_VYSKA_GRAFU_MAX)
        self.graf.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.graf, 2)

        self.tabulka = QTableWidget(0, 3)
        self.tabulka.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabulka.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabulka.setMouseTracking(True)
        self.tabulka.verticalHeader().setVisible(False)
        self.tabulka.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.tabulka, 3)

        self.zobrazeni.currentIndexChanged.connect(self._prekreslit)

    def refresh(
        self,
        *,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        rezim: str,
        profil: StatistickyProfil,
    ) -> None:
        self._zacatek = zacatek
        self._konec = konec
        self._rozhodny = rozhodny_den
        self._rezim = rezim
        self._profil = profil
        self._hotovy_prehled = None
        self._prekreslit()

    def pouzit_vypocet(
        self,
        prehled,
        *,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        rezim: str,
        profil: StatistickyProfil,
    ) -> None:
        self._zacatek = zacatek
        self._konec = konec
        self._rozhodny = rozhodny_den
        self._rezim = rezim
        self._profil = profil
        self._hotovy_prehled = prehled
        self._prekreslit()

    def zneplatnit(self) -> None:
        self._zacatek = None
        self._konec = None
        self._rozhodny = None
        self._profil = None
        self.stav.setText("")
        self.tabulka.setRowCount(0)
        self.graf.setVisible(False)

    def _prekreslit(self) -> None:
        if (
            self._zacatek is None
            or self._konec is None
            or self._rozhodny is None
            or self._profil is None
        ):
            return
        if self._zacatek > self._konec:
            self.stav.setText("Začátek sledovaného období nesmí být po jeho konci.")
            self.tabulka.setRowCount(0)
            return
        prehled = self._hotovy_prehled
        self._hotovy_prehled = None
        if prehled is None:
            prehled = sestavit_prehled_vysetrovani_opatreni(
                SledovaneObdobi(self._zacatek, self._konec),
                rozhodny_den=self._rozhodny,
                rezim=self._rezim,
                profil=self._profil,
                zobrazeni=self.zobrazeni.currentData() or ZOBRAZENI_VYSETROVANI,
            )
        self.stav.setText(prehled.informace)
        self.graf._nadpis = prehled.nazev_grafu
        self.graf.nastavit_kontext(
            zacatek=self._zacatek,
            konec=self._konec,
            rozhodny_den=self._rozhodny,
            profil=self._profil.nazev,
        )
        if prehled.zobrazeni == ZOBRAZENI_VYVOJ:
            ma_hodnoty = any(bod.hodnota is not None for bod in prehled.body)
            self.graf.setVisible(ma_hodnoty)
            if ma_hodnoty:
                self.graf.nastavit_caru(
                    prehled.body,
                    nazev="Splněná opatření",
                    cele=True,
                )
            else:
                self.graf.nastavit_caru((), nazev="Splněná opatření", cele=True)
        else:
            ma_hodnoty = any(pocet > 0 for _nazev, pocet in prehled.skupiny)
            self.graf.setVisible(ma_hodnoty)
            nazev_rady = (
                "Nápravná opatření"
                if prehled.zobrazeni == ZOBRAZENI_OPATRENI
                else "Pracovní úrazy"
            )
            barvy = tuple(_BARVY_STAVU.get(nazev, _BARVA_NEZJISTENO) for nazev, _pocet in prehled.skupiny)
            if ma_hodnoty:
                self.graf.nastavit_sloupce(
                    prehled.skupiny,
                    uplne=prehled.stav == "uplny",
                    nazev_rady=nazev_rady,
                    barvy=barvy,
                    sestupne=True,
                )
            else:
                self.graf.nastavit_sloupce((), uplne=False, nazev_rady=nazev_rady)
        self._omezit_vysku_grafu()
        self._naplnit_tabulku(prehled.sloupce, prehled.radky)

    def _omezit_vysku_grafu(self) -> None:
        self.graf.setMinimumHeight(_VYSKA_GRAFU_MIN)
        self.graf.setMaximumHeight(_VYSKA_GRAFU_MAX)

    def _naplnit_tabulku(
        self,
        sloupce: tuple[str, ...],
        radky: tuple[tuple[str, ...], ...],
    ) -> None:
        self.tabulka.clear()
        self.tabulka.setColumnCount(len(sloupce))
        self.tabulka.setHorizontalHeaderLabels(list(sloupce))
        self.tabulka.setRowCount(len(radky))
        sloupec_poznamky = len(sloupce) - 1
        for radek, hodnoty in enumerate(radky):
            for sloupec, hodnota in enumerate(hodnoty):
                polozka = QTableWidgetItem(hodnota)
                if hodnota and sloupec in {0, sloupec_poznamky}:
                    polozka.setToolTip(hodnota)
                self.tabulka.setItem(radek, sloupec, polozka)
        zahlavi = self.tabulka.horizontalHeader()
        for sloupec in range(len(sloupce)):
            rezim = (
                QHeaderView.ResizeMode.Stretch
                if sloupec == sloupec_poznamky
                else QHeaderView.ResizeMode.ResizeToContents
            )
            zahlavi.setSectionResizeMode(sloupec, rezim)
