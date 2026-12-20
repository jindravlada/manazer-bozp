"""Záložka Analýzy úrazovosti.

Ovládání zůstává nahoře. Graf a tabulka využívají zbývající prostor.
Výpočet čte globální filtry stránky a existující evidenci.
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
from moduly.statistiky.sluzby.analyzy_urazovosti import (
    CLENENI,
    CLENENI_ORGANIZACE,
    UKAZATELE,
    UKAZATEL_CELKEM,
    ZOBRAZENI,
    ZOBRAZENI_KOLAC,
    ZOBRAZENI_KOMBINACE,
    ZOBRAZENI_PARETO,
    ZOBRAZENI_SLOUPCE,
    ZOBRAZENI_SLOUPCE_SVISLE,
    povolena_zobrazeni,
    sestavit_analyzu_urazovosti,
    vychozi_zobrazeni,
)
from moduly.statistiky.ui.grafy import GrafPrehledu

_VYSKA_GRAFU_MIN = 160
_VYSKA_GRAFU_MAX = 480


class AnalyzyUrazovostiPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._zacatek: date | None = None
        self._konec: date | None = None
        self._rozhodny: date | None = None
        self._rezim = ""
        self._profil: StatistickyProfil | None = None
        self._hotova_analyza = None

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Analýzy úrazovosti")
        nadpis.setObjectName("SectionTitle")
        nadpis.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(nadpis)

        ovladani = QHBoxLayout()
        self.cleneni = QComboBox()
        self.druhe_cleneni = QComboBox()
        self.ukazatel = QComboBox()
        self.zobrazeni = QComboBox()
        for klic, nazev in CLENENI:
            self.cleneni.addItem(nazev, klic)
            self.druhe_cleneni.addItem(nazev, klic)
        self.druhe_cleneni.setCurrentIndex(1)
        for klic, nazev in UKAZATELE:
            self.ukazatel.addItem(nazev, klic)
        self._popisek_druheho = QLabel("Druhé členění")
        self._naplnit_zobrazeni()
        for popisek, widget in (
            ("Členění", self.cleneni),
            ("Ukazatel", self.ukazatel),
            ("Zobrazení", self.zobrazeni),
        ):
            ovladani.addWidget(QLabel(popisek))
            ovladani.addWidget(widget)
        ovladani.addWidget(self._popisek_druheho)
        ovladani.addWidget(self.druhe_cleneni)
        ovladani.addStretch()
        layout.addLayout(ovladani)

        self.stav = QLabel()
        self.stav.setObjectName("InfoText")
        self.stav.setWordWrap(True)
        self.stav.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.stav)

        self.graf = GrafPrehledu("Analýza úrazovosti")
        self.graf.setMinimumHeight(_VYSKA_GRAFU_MIN)
        self.graf.setMaximumHeight(_VYSKA_GRAFU_MAX)
        self.graf.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.graf, 2)

        self.tabulka = QTableWidget(0, 5)
        self.tabulka.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabulka.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabulka.setMouseTracking(True)
        self.tabulka.verticalHeader().setVisible(False)
        self.tabulka.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.tabulka, 3)

        self.cleneni.currentIndexChanged.connect(self._zmena_cleneni)
        self.druhe_cleneni.currentIndexChanged.connect(self._prekreslit)
        self.ukazatel.currentIndexChanged.connect(self._prekreslit)
        self.zobrazeni.currentIndexChanged.connect(self._zmena_zobrazeni)
        self._ukazat_druhe_cleneni()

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
        self._hotova_analyza = None
        self._prekreslit()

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
        self._hotova_analyza = analyza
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
        self._naplnit_zobrazeni(preferovat_vychozi=True)
        self._prekreslit()

    def _zmena_zobrazeni(self) -> None:
        self._ukazat_druhe_cleneni()
        self._prekreslit()

    def _ukazat_druhe_cleneni(self) -> None:
        viditelne = (self.zobrazeni.currentData() or ZOBRAZENI_SLOUPCE) == ZOBRAZENI_KOMBINACE
        self.druhe_cleneni.setVisible(viditelne)
        self._popisek_druheho.setVisible(viditelne)

    def _naplnit_zobrazeni(self, *, preferovat_vychozi: bool = False) -> None:
        cleneni = self.cleneni.currentData() or CLENENI_ORGANIZACE
        aktualni = self.zobrazeni.currentData() or vychozi_zobrazeni(cleneni)
        if preferovat_vychozi:
            aktualni = vychozi_zobrazeni(cleneni)
        povolene = povolena_zobrazeni(cleneni)
        self.zobrazeni.blockSignals(True)
        self.zobrazeni.clear()
        for klic, nazev in ZOBRAZENI:
            if klic in povolene:
                self.zobrazeni.addItem(nazev, klic)
        index = self.zobrazeni.findData(aktualni)
        self.zobrazeni.setCurrentIndex(index if index >= 0 else 0)
        self.zobrazeni.blockSignals(False)
        self._ukazat_druhe_cleneni()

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
        analyza = self._hotova_analyza
        self._hotova_analyza = None
        if analyza is None:
            analyza = sestavit_analyzu_urazovosti(
                SledovaneObdobi(self._zacatek, self._konec),
                rozhodny_den=self._rozhodny,
                rezim=self._rezim,
                profil=self._profil,
                cleneni=self.cleneni.currentData() or CLENENI_ORGANIZACE,
                ukazatel=self.ukazatel.currentData() or UKAZATEL_CELKEM,
                zobrazeni=self.zobrazeni.currentData() or ZOBRAZENI_SLOUPCE,
                druhe_cleneni=self.druhe_cleneni.currentData(),
            )
        self.stav.setText(analyza.informace)
        self.graf._nadpis = analyza.nazev_grafu
        self.graf.nastavit_kontext(
            zacatek=self._zacatek,
            konec=self._konec,
            rozhodny_den=self._rozhodny,
            profil=self._profil.nazev,
        )
        ma_hodnoty = any(pocet > 0 for _nazev, pocet in analyza.skupiny)
        self.graf.setVisible(ma_hodnoty)
        if not ma_hodnoty:
            self.graf.nastavit_sloupce((), uplne=False)
            self._omezit_vysku_grafu()
            self._naplnit_tabulku(analyza.sloupce, analyza.radky)
            return
        if analyza.zobrazeni == ZOBRAZENI_KOLAC and analyza.kolac_povolen:
            self.graf.nastavit_kolac(analyza.skupiny, uplne=analyza.stav == "uplny")
        elif analyza.zobrazeni == ZOBRAZENI_PARETO:
            self.graf.nastavit_pareto(
                analyza.skupiny,
                tuple(float(hodnota) for hodnota in analyza.kumulativni),
            )
        elif analyza.zobrazeni == ZOBRAZENI_KOMBINACE:
            self.graf.nastavit_skupiny_rad(analyza.kombinace)
        elif analyza.zobrazeni == ZOBRAZENI_SLOUPCE_SVISLE:
            self.graf.nastavit_svisle_sloupce(
                analyza.skupiny,
                uplne=analyza.stav == "uplny",
            )
        else:
            self.graf.nastavit_sloupce(
                analyza.skupiny,
                uplne=analyza.stav == "uplny",
            )
        self._omezit_vysku_grafu()
        self._naplnit_tabulku(analyza.sloupce, analyza.radky)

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
        kombinace = len(sloupce) > 5
        for radek, hodnoty in enumerate(radky):
            for sloupec, hodnota in enumerate(hodnoty):
                polozka = QTableWidgetItem(hodnota)
                if hodnota and (
                    sloupec == 0
                    or sloupec == sloupec_poznamky
                    or (kombinace and sloupec == 1)
                ):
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
