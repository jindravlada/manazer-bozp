"""Záložka Nemoci související s prací.

Statistický přehled a správa evidence jsou oddělené vnitřními záložkami.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGridLayout,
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
from moduly.statistiky.sluzby.nemoci_prehled import (
    UKAZATELE_CASOVE,
    UKAZATEL_UZNANE,
    ZOBRAZENI,
    ZOBRAZENI_MEZIROCNI,
    ZOBRAZENI_PREHLED,
    ZOBRAZENI_VYVOJ,
    sestavit_prehled_nemoci,
)
from moduly.statistiky.ui.grafy import GrafPrehledu, _BARVY_RAD
from moduly.statistiky.ui.nemoci_evidence import NemociEvidencePanel
from moduly.statistiky.ui.souhrnny_prehled import _KartaUkazatele
from moduly.statistiky.ui.zalozky_aktualni import ZalozkyAktualniStranky

_VYSKA_GRAFU_MIN = 160
_VYSKA_GRAFU_MAX = 480


class NemociPrehledPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._zacatek: date | None = None
        self._konec: date | None = None
        self._rozhodny: date | None = None
        self._profil: StatistickyProfil | None = None
        self._hotovy_prehled = None

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        ovladani = QHBoxLayout()
        self.zobrazeni = QComboBox()
        self.ukazatel = QComboBox()
        for klic, nazev in ZOBRAZENI:
            self.zobrazeni.addItem(nazev, klic)
        for klic, nazev in UKAZATELE_CASOVE:
            self.ukazatel.addItem(nazev, klic)
        self._popisek_ukazatele = QLabel("Ukazatel")
        ovladani.addWidget(QLabel("Zobrazení"))
        ovladani.addWidget(self.zobrazeni)
        ovladani.addWidget(self._popisek_ukazatele)
        ovladani.addWidget(self.ukazatel)
        ovladani.addStretch()
        layout.addLayout(ovladani)

        self.stav = QLabel()
        self.stav.setObjectName("InfoText")
        self.stav.setWordWrap(True)
        self.stav.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.stav)

        self._karty_mrizka = QGridLayout()
        self.karty = [_KartaUkazatele() for _ in range(4)]
        for karta in self.karty:
            self._karty_mrizka.addWidget(karta, 0, 0)
        layout.addLayout(self._karty_mrizka)
        self._sloupce_karet = 0

        self.graf = GrafPrehledu("Nemoci související s prací")
        self.graf._zkracovat_popisky = False
        self.graf.setMinimumHeight(_VYSKA_GRAFU_MIN)
        self.graf.setMaximumHeight(_VYSKA_GRAFU_MAX)
        self.graf.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.graf, 2)

        self.tabulka = QTableWidget(0, 4)
        self.tabulka.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabulka.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabulka.setMouseTracking(True)
        self.tabulka.verticalHeader().setVisible(False)
        self.tabulka.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.tabulka, 3)

        self.zobrazeni.currentIndexChanged.connect(self._prekreslit)
        self.ukazatel.currentIndexChanged.connect(self._prekreslit)
        self._ukazat_ukazatel()
        self._rozmistnit_karty()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sloupce_karet = 0
        self._rozmistnit_karty()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rozmistnit_karty()

    def refresh(
        self,
        *,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        profil: StatistickyProfil,
    ) -> None:
        self._zacatek = zacatek
        self._konec = konec
        self._rozhodny = rozhodny_den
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
        profil: StatistickyProfil,
    ) -> None:
        self._zacatek = zacatek
        self._konec = konec
        self._rozhodny = rozhodny_den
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
        for karta in self.karty:
            karta.hodnota.setText("—")
            karta.stav.setText("")

    def _ukazat_ukazatel(self) -> None:
        viditelne = (self.zobrazeni.currentData() or ZOBRAZENI_PREHLED) != ZOBRAZENI_PREHLED
        self.ukazatel.setVisible(viditelne)
        self._popisek_ukazatele.setVisible(viditelne)

    def _prekreslit(self) -> None:
        self._ukazat_ukazatel()
        if (
            self._zacatek is None
            or self._konec is None
            or self._rozhodny is None
            or self._profil is None
        ):
            return
        if self._zacatek > self._konec:
            self.stav.setText("Začátek sledovaného období nesmí být po jeho konci.")
            self._ukazat_karty(False)
            self.graf.setVisible(False)
            self.tabulka.setRowCount(0)
            return
        prehled = self._hotovy_prehled
        self._hotovy_prehled = None
        if prehled is None:
            prehled = sestavit_prehled_nemoci(
                SledovaneObdobi(self._zacatek, self._konec),
                rozhodny_den=self._rozhodny,
                profil=self._profil,
                zobrazeni=self.zobrazeni.currentData() or ZOBRAZENI_PREHLED,
                ukazatel=self.ukazatel.currentData() or UKAZATEL_UZNANE,
            )
        self.stav.setText(prehled.informace)
        self.graf._nadpis = prehled.nazev_grafu
        self.graf.nastavit_kontext(
            zacatek=self._zacatek,
            konec=self._konec,
            rozhodny_den=self._rozhodny,
            profil=self._profil.nazev,
        )
        if prehled.zobrazeni == ZOBRAZENI_PREHLED:
            self.graf.setVisible(False)
            self._ukazat_karty(True)
            for karta, ukazatel in zip(self.karty, prehled.karty, strict=True):
                karta.nastavit(ukazatel)
                karta.setToolTip(self._tooltip_karty(ukazatel, prehled.informace))
            self._rozmistnit_karty()
        elif prehled.zobrazeni == ZOBRAZENI_MEZIROCNI:
            self._ukazat_karty(False)
            ma_hodnoty = any(
                bod.hodnota is not None for _nazev, body in prehled.rady for bod in body
            )
            self.graf.setVisible(ma_hodnoty)
            if ma_hodnoty:
                rady = tuple(
                    (
                        nazev,
                        body,
                        _BARVY_RAD[index % len(_BARVY_RAD)],
                    )
                    for index, (nazev, body) in enumerate(prehled.rady)
                )
                self.graf.nastavit_rady(
                    rady,
                    popisky_osy=prehled.popisky_osy,
                    cele=True,
                )
            else:
                self.graf.nastavit_rady((), popisky_osy=(), cele=True)
        else:
            self._ukazat_karty(False)
            ma_hodnoty = any(bod.hodnota is not None for bod in prehled.body)
            self.graf.setVisible(ma_hodnoty)
            if ma_hodnoty:
                self.graf.nastavit_caru(
                    prehled.body,
                    nazev=prehled.nazev_grafu,
                    cele=True,
                    popisky_osy=prehled.popisky_osy,
                    zkracovat_popisky=False,
                )
            else:
                self.graf.nastavit_caru((), nazev=prehled.nazev_grafu, cele=True)
        if self.graf.isVisible():
            self.graf.setMinimumHeight(_VYSKA_GRAFU_MIN)
            self.graf.setMaximumHeight(_VYSKA_GRAFU_MAX)
        self._naplnit_tabulku(prehled.sloupce, prehled.radky)

    def _ukazat_karty(self, viditelne: bool) -> None:
        for karta in self.karty:
            karta.setVisible(viditelne)

    def _rozmistnit_karty(self) -> None:
        sirka = self.width()
        if sirka <= 1:
            return
        sloupce = 4 if sirka >= 980 else 2 if sirka >= 640 else 1
        if sloupce == self._sloupce_karet:
            return
        self._sloupce_karet = sloupce
        while self._karty_mrizka.count():
            self._karty_mrizka.takeAt(0)
        for index, karta in enumerate(self.karty):
            self._karty_mrizka.addWidget(karta, index // sloupce, index % sloupce)

    def _tooltip_karty(self, ukazatel, informace: str) -> str:
        stav = {
            "uplny": "Úplný",
            "neuplny": "Neúplný",
            "prubezny": "Průběžný",
            "nedostupny": "Nedostupný",
        }.get(ukazatel.stav, ukazatel.stav)
        casti = [ukazatel.nazev, f"Hodnota: {ukazatel.hodnota}", f"Stav: {stav}"]
        if ukazatel.duvod:
            casti.append(ukazatel.duvod)
        casti.append(informace)
        return "\n".join(casti)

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


class NemociSouvisejiciPanel(QWidget):
    def __init__(
        self,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        nadpis = QLabel("Nemoci související s prací")
        nadpis.setObjectName("SectionTitle")
        layout.addWidget(nadpis)
        self.tabs = ZalozkyAktualniStranky(omezovat_vysku=False)
        self.prehled = NemociPrehledPanel()
        self.evidence = NemociEvidencePanel(po_ulozeni=po_ulozeni)
        self.tabs.addTab(self.prehled, "Statistický přehled")
        self.tabs.addTab(self.evidence, "Evidence případů")
        layout.addWidget(self.tabs, 1)
        self._prijata = 0
        self.tabs.currentChanged.connect(self._zmena_zalozky)

    def refresh(
        self,
        *,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        rezim: str,
        profil: StatistickyProfil,
    ) -> None:
        del rezim
        self.evidence.nastavit_rozhodny_den(rozhodny_den)
        if not self.evidence.has_unsaved_changes():
            self.evidence.nacist()
        self.prehled.refresh(
            zacatek=zacatek,
            konec=konec,
            rozhodny_den=rozhodny_den,
            profil=profil,
        )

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
        del rezim
        self.evidence.nastavit_rozhodny_den(rozhodny_den)
        if not self.evidence.has_unsaved_changes():
            self.evidence.nacist()
        self.prehled.pouzit_vypocet(
            prehled,
            zacatek=zacatek,
            konec=konec,
            rozhodny_den=rozhodny_den,
            profil=profil,
        )

    def zneplatnit(self) -> None:
        self.prehled.zneplatnit()
        if not self.evidence.has_unsaved_changes():
            self.evidence.tabulka.setRowCount(0)

    def has_unsaved_changes(self) -> bool:
        return self.evidence.has_unsaved_changes()

    def confirm_leave(self) -> bool:
        return self.evidence.confirm_leave()

    def _zmena_zalozky(self, index: int) -> None:
        if index != self._prijata and not self.evidence.confirm_leave():
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(self._prijata)
            self.tabs.blockSignals(False)
            return
        self._prijata = index
