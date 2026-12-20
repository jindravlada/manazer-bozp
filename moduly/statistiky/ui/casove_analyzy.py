"""Záložka Časové analýzy.

Ovládání zůstává nahoře. Graf a tabulka využívají zbývající prostor.
Výpočet čte existující společné vyhodnocení a globální filtry stránky.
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
from moduly.statistiky.sluzby.casove_analyzy import (
    CLENENI,
    CLENENI_MESICNI,
    UKAZATELE,
    UKAZATEL_CELKEM,
    ZOBRAZENI,
    ZOBRAZENI_MEZIROCNI,
    ZOBRAZENI_VYVOJ,
    body_grafu,
    povolena_zobrazeni,
    sestavit_casovou_analyzu,
)
from moduly.statistiky.ui.grafy import GrafPrehledu, _BARVY_RAD

_VYSKA_GRAFU_MIN = 160
_VYSKA_GRAFU_MAX = 480


class CasoveAnalyzyPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._zacatek: date | None = None
        self._konec: date | None = None
        self._rozhodny: date | None = None
        self._rezim = ""
        self._profil: StatistickyProfil | None = None

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Časové analýzy")
        nadpis.setObjectName("SectionTitle")
        nadpis.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(nadpis)

        ovladani = QHBoxLayout()
        self.cleneni = QComboBox()
        self.ukazatel = QComboBox()
        self.zobrazeni = QComboBox()
        for klic, nazev in CLENENI:
            self.cleneni.addItem(nazev, klic)
        for klic, nazev in UKAZATELE:
            self.ukazatel.addItem(nazev, klic)
        self._naplnit_zobrazeni()
        for popisek, widget in (
            ("Časové členění", self.cleneni),
            ("Ukazatel", self.ukazatel),
            ("Zobrazení", self.zobrazeni),
        ):
            ovladani.addWidget(QLabel(popisek))
            ovladani.addWidget(widget)
        ovladani.addStretch()
        layout.addLayout(ovladani)

        self.stav = QLabel()
        self.stav.setObjectName("InfoText")
        self.stav.setWordWrap(True)
        self.stav.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.stav)

        self.graf = GrafPrehledu("Časová analýza")
        self.graf._zkracovat_popisky = False
        self.graf.setMinimumHeight(_VYSKA_GRAFU_MIN)
        self.graf.setMaximumHeight(_VYSKA_GRAFU_MAX)
        self.graf.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.graf, 2)

        self.tabulka = QTableWidget(0, 6)
        self.tabulka.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabulka.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabulka.setMouseTracking(True)
        self.tabulka.verticalHeader().setVisible(False)
        self.tabulka.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.tabulka, 3)

        self.cleneni.currentIndexChanged.connect(self._zmena_cleneni)
        self.ukazatel.currentIndexChanged.connect(self._prekreslit)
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
        self._prekreslit()

    def zneplatnit(self) -> None:
        self._zacatek = None
        self._konec = None
        self._rozhodny = None
        self._profil = None
        self.stav.setText("")
        self.tabulka.setRowCount(0)
        self.graf.setVisible(False)

    def _zmena_cleneni(self) -> None:
        self._naplnit_zobrazeni()
        self._prekreslit()

    def _naplnit_zobrazeni(self) -> None:
        aktualni = self.zobrazeni.currentData() or ZOBRAZENI_VYVOJ
        povolene = povolena_zobrazeni(self.cleneni.currentData() or CLENENI_MESICNI)
        self.zobrazeni.blockSignals(True)
        self.zobrazeni.clear()
        for klic, nazev in ZOBRAZENI:
            if klic in povolene:
                self.zobrazeni.addItem(nazev, klic)
        index = self.zobrazeni.findData(aktualni)
        self.zobrazeni.setCurrentIndex(index if index >= 0 else 0)
        self.zobrazeni.blockSignals(False)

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
        analyza = sestavit_casovou_analyzu(
            SledovaneObdobi(self._zacatek, self._konec),
            rozhodny_den=self._rozhodny,
            rezim=self._rezim,
            profil=self._profil,
            cleneni=self.cleneni.currentData() or CLENENI_MESICNI,
            ukazatel=self.ukazatel.currentData() or UKAZATEL_CELKEM,
            zobrazeni=self.zobrazeni.currentData() or ZOBRAZENI_VYVOJ,
        )
        self.zobrazit_analyzu(analyza)

    def pouzit_vypocet(
        self,
        analyza,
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
        if zacatek > konec:
            self.stav.setText("Začátek sledovaného období nesmí být po jeho konci.")
            self.tabulka.setRowCount(0)
            return
        self.zobrazit_analyzu(analyza)

    def zobrazit_analyzu(self, analyza) -> None:
        self.stav.setText(analyza.informace)
        self.graf._nadpis = analyza.nazev_ukazatele
        self.graf.nastavit_kontext(
            zacatek=self._zacatek,
            konec=self._konec,
            rozhodny_den=self._rozhodny,
            profil=self._profil.nazev,
        )
        cil = None if analyza.cil_cary is None else float(analyza.cil_cary)
        ma_hodnoty = any(
            bod.hodnota is not None
            for rada in analyza.rady
            for bod in rada.body
        )
        self.graf.setVisible(ma_hodnoty)
        if not ma_hodnoty:
            self.graf.nastavit_caru((), nazev=analyza.nazev_ukazatele, cele=analyza.cele)
            self._naplnit_tabulku(analyza.sloupce, analyza.radky)
            return
        if analyza.zobrazeni == ZOBRAZENI_MEZIROCNI:
            rady = tuple(
                (
                    rada.nazev,
                    body_grafu(rada, analyza.osa),
                    _BARVY_RAD[index % len(_BARVY_RAD)],
                )
                for index, rada in enumerate(analyza.rady)
            )
            self.graf.nastavit_rady(
                rady,
                popisky_osy=analyza.popisky_osy,
                cil=cil,
                cele=analyza.cele,
            )
        elif analyza.rady:
            self.graf.nastavit_caru(
                body_grafu(analyza.rady[0], analyza.osa),
                nazev=analyza.rady[0].nazev,
                cil=cil,
                cele=analyza.cele,
                popisky_osy=analyza.popisky_osy,
                zkracovat_popisky=False,
            )
        else:
            self.graf.nastavit_caru((), nazev=analyza.nazev_ukazatele, cele=analyza.cele)
        self._naplnit_tabulku(analyza.sloupce, analyza.radky)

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
                if sloupec == sloupec_poznamky and hodnota:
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
