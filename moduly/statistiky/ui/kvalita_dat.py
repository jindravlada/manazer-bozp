"""Záložka Kvalita dat.

Jen diagnostika. Data neopravuje a nevytváří úkoly ani povinnosti.
Časové filtry platí tam, kde mají význam. Zaměstnance vyhodnocuje k dnešku.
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
    QMessageBox,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.widgets.dialog_utils import exec_maximized
from moduly.kniha_urazu.sluzby.accident_service import accident_service
from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog
from moduly.nastaveni.sluzby.settings_service import settings_service
from moduly.nastaveni.ui.thp_worker_dialog import ThpWorkerDialog
from moduly.statistiky.jadro.kvalita_dat import (
    OBLAST_VSTUPY,
    OBLAST_ZAMESTNANCI,
    OBLASTI,
    POZNAMKA_DIAGNOSTIKA,
    OblastKvality,
    kratky_duvod,
    sloucene_mesicni_nalezy,
)
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.kvalita_dat import sestavit_prehled_kvality_dat
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    ZobrazenyUkazatel,
)
from moduly.statistiky.ui.grafy import GrafPrehledu
from moduly.statistiky.ui.souhrnny_prehled import _KartaUkazatele

_VYSKA_GRAFU_MIN = 160
_VYSKA_GRAFU_MAX = 480
_PRAZDNA_BEZ_ZAZNAMU = "Pro vybrané období nejsou dostupné záznamy"
_PRAZDNA_BEZ_ZAMESTNANCU = "Nejsou evidováni žádní aktivní zaměstnanci"
_PRAZDNA_BEZ_NEDOSTATKU = "Nebyly zjištěny žádné nedostatky"


def _procenta(hodnota: float | None) -> str:
    if hodnota is None:
        return "—"
    return f"{hodnota * 100:.1f} %".replace(".", ",")


class _KartaKvality(_KartaUkazatele):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.nazev.setWordWrap(True)
        self.hodnota.setWordWrap(True)
        self.stav.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def nastavit(self, ukazatel: ZobrazenyUkazatel, *, neutralni: bool = False) -> None:
        super().nastavit(ukazatel)
        self.nazev.setWordWrap(True)
        self.hodnota.setWordWrap(True)
        self.stav.setWordWrap(True)
        if not neutralni:
            return
        self.stav.setText("")
        self.setToolTip("")
        self.stav.setToolTip("")
        self.nazev.setToolTip("")
        self.hodnota.setToolTip("")
        tmavy = self.palette().window().color().lightness() < 128
        popredi, pozadi = ("#d1d5db", "#374151") if tmavy else ("#4b5563", "#f3f4f6")
        self.setStyleSheet(
            "QFrame#ContentCard {"
            f" border: 1px solid {popredi}; background-color: {pozadi};"
            " }"
            f" QLabel {{ color: {popredi}; }}"
        )
        self.style().unpolish(self)
        self.style().polish(self)


class KvalitaDatPanel(QWidget):
    def __init__(
        self,
        dnes: date,
        parent: QWidget | None = None,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        po_zmene_oblasti: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._dnes = dnes
        self._po_ulozeni = po_ulozeni
        self._po_zmene_oblasti = po_zmene_oblasti
        self._zacatek: date | None = None
        self._konec: date | None = None
        self._rozhodny: date | None = None
        self._rezim = ""
        self._prehled = None
        self._oblast: OblastKvality | None = None

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Kvalita dat")
        nadpis.setObjectName("SectionTitle")
        nadpis.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(nadpis)

        self.stav = QLabel()
        self.stav.setObjectName("InfoText")
        self.stav.setWordWrap(True)
        self.stav.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.stav)

        self._karty_mrizka = QGridLayout()
        self.karty = [_KartaKvality() for _ in range(5)]
        layout.addLayout(self._karty_mrizka)
        self._sloupce_karet = 0

        ovladani = QHBoxLayout()
        self.oblast = QComboBox()
        self.oblast.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        for klic, nazev in OBLASTI:
            self.oblast.addItem(nazev, klic)
        ovladani.addWidget(QLabel("Oblast"))
        ovladani.addWidget(self.oblast)
        ovladani.addStretch()
        layout.addLayout(ovladani)

        self.graf = GrafPrehledu("Kvalita dat")
        self.graf._zkracovat_popisky = False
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

        self.prazdna_tabulka = QLabel()
        self.prazdna_tabulka.setObjectName("InfoText")
        self.prazdna_tabulka.setWordWrap(True)
        self.prazdna_tabulka.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(self.prazdna_tabulka)

        self.oblast.currentIndexChanged.connect(self._zmena_oblasti)
        self.tabulka.itemDoubleClicked.connect(self._otevrit_zaznam)
        self._rozmistnit_karty()

    def oblast_zamestnancu(self) -> bool:
        return (self.oblast.currentData() or OBLASTI[0][0]) == OBLAST_ZAMESTNANCI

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
        self._prehled = None
        self.stav.setText("")
        self.tabulka.setRowCount(0)
        self.prazdna_tabulka.setText("")
        self.graf.setVisible(False)
        for karta in self.karty:
            karta.hodnota.setText("—")
            karta.stav.setText("")
            karta.setToolTip("")
            karta.stav.setToolTip("")

    def _zmena_oblasti(self) -> None:
        if (
            self._prehled is not None
            and self._zacatek is not None
            and self._konec is not None
            and self._zacatek <= self._konec
        ):
            self._zobrazit(self._prehled.oblast(self.oblast.currentData() or OBLASTI[0][0]))
        else:
            self._prekreslit()
        if self._po_zmene_oblasti is not None:
            self._po_zmene_oblasti()

    def _rozmistnit_karty(self) -> None:
        sirka = max(self.width(), 1)
        sloupce = 5 if sirka >= 1100 else 3 if sirka >= 720 else 1
        if sloupce == self._sloupce_karet:
            return
        self._sloupce_karet = sloupce
        while self._karty_mrizka.count():
            self._karty_mrizka.takeAt(0)
        for index, karta in enumerate(self.karty):
            self._karty_mrizka.addWidget(karta, index // sloupce, index % sloupce)

    def _prekreslit(self) -> None:
        if self._zacatek is None or self._konec is None or self._rozhodny is None:
            return
        if self._zacatek > self._konec:
            self.stav.setText("Začátek sledovaného období nesmí být po jeho konci.")
            self.graf.setVisible(False)
            self.tabulka.setRowCount(0)
            self.prazdna_tabulka.setVisible(False)
            return
        self._prehled = sestavit_prehled_kvality_dat(
            SledovaneObdobi(self._zacatek, self._konec),
            rozhodny_den=self._rozhodny,
            rezim=self._rezim,
            dnes=self._dnes,
        )
        oblast = self._prehled.oblast(self.oblast.currentData() or OBLASTI[0][0])
        self._zobrazit(oblast)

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
        self._prehled = prehled
        if zacatek > konec:
            self.stav.setText("Začátek sledovaného období nesmí být po jeho konci.")
            self.graf.setVisible(False)
            self.tabulka.setRowCount(0)
            self.prazdna_tabulka.setVisible(False)
            return
        oblast = prehled.oblast(self.oblast.currentData() or OBLASTI[0][0])
        self._zobrazit(oblast)

    def _zobrazit(self, oblast: OblastKvality) -> None:
        self._oblast = oblast
        obdobi = (
            f"{self._zacatek.strftime('%d.%m.%Y')}–{self._konec.strftime('%d.%m.%Y')}"
            if self._zacatek and self._konec
            else ""
        )
        rozhodny = self._rozhodny.strftime("%d.%m.%Y") if self._rozhodny else ""
        if oblast.klic == OBLAST_ZAMESTNANCI:
            uvod = f"{oblast.nazev}. Vyhodnoceno k {self._dnes.strftime('%d.%m.%Y')}."
        else:
            uvod = f"{oblast.nazev}. Období {obdobi}, rozhodné datum {rozhodny}."
        poznamka = " ".join(cast for cast in (oblast.poznamka, POZNAMKA_DIAGNOSTIKA) if cast)
        self.stav.setText(f"{uvod} {poznamka}")
        self._ukazat_karty(oblast)
        self.graf._nadpis = oblast.nazev
        self.graf.nastavit_kontext(
            zacatek=self._zacatek or self._dnes,
            konec=self._konec or self._dnes,
            rozhodny_den=self._rozhodny or self._dnes,
            profil="Diagnostika kvality dat",
        )
        hodnoty = tuple(
            (kratky_duvod(duvod), pocet) for duvod, pocet in oblast.duvody if pocet > 0
        )
        self.graf.setVisible(bool(hodnoty))
        if hodnoty:
            self.graf.nastavit_sloupce(
                hodnoty,
                uplne=oblast.neuplne == 0 and oblast.rozporne == 0,
                nazev_rady="Záznamy",
                sestupne=True,
            )
        else:
            self.graf.nastavit_sloupce((), uplne=True, nazev_rady="Záznamy")
        self._naplnit_tabulku(oblast)

    def _ukazat_karty(self, oblast: OblastKvality) -> None:
        stav_uplnosti = (
            STAV_NEDOSTUPNY_ZOBRAZENI
            if oblast.celkem <= 0
            else STAV_UPLNY_ZOBRAZENI
            if oblast.neuplne == 0 and oblast.rozporne == 0
            else STAV_NEUPLNY_ZOBRAZENI
        )
        karty = (
            (ZobrazenyUkazatel("Záznamy", str(oblast.celkem), stav_uplnosti, None), True),
            (ZobrazenyUkazatel("Úplné", str(oblast.uplne), STAV_UPLNY_ZOBRAZENI, None), False),
            (
                ZobrazenyUkazatel(
                    "Neúplné",
                    str(oblast.neuplne),
                    STAV_NEUPLNY_ZOBRAZENI if oblast.neuplne else STAV_UPLNY_ZOBRAZENI,
                    None,
                ),
                False,
            ),
            (
                ZobrazenyUkazatel(
                    "Rozporné",
                    str(oblast.rozporne),
                    STAV_NEUPLNY_ZOBRAZENI if oblast.rozporne else STAV_UPLNY_ZOBRAZENI,
                    None,
                ),
                False,
            ),
            (
                ZobrazenyUkazatel(
                    "Podíl úplných záznamů",
                    _procenta(oblast.uplnost),
                    stav_uplnosti,
                    None,
                ),
                False,
            ),
        )
        for karta, (ukazatel, neutralni) in zip(self.karty, karty, strict=True):
            karta.nastavit(ukazatel, neutralni=neutralni)
        self._sloupce_karet = 0
        self._rozmistnit_karty()

    def _naplnit_tabulku(self, oblast: OblastKvality) -> None:
        sloupce = ("Záznam", "Stav", "Důvody")
        self.tabulka.clear()
        self.tabulka.setColumnCount(len(sloupce))
        self.tabulka.setHorizontalHeaderLabels(list(sloupce))
        nalezy = (
            sloucene_mesicni_nalezy(oblast.nalezy)
            if oblast.klic == OBLAST_VSTUPY
            else oblast.nalezy
        )
        self.tabulka.setRowCount(len(nalezy))
        for radek, nalez in enumerate(nalezy):
            hodnoty = (nalez.identifikace, nalez.stav, "; ".join(nalez.duvody))
            for sloupec, hodnota in enumerate(hodnoty):
                polozka = QTableWidgetItem(hodnota)
                if hodnota:
                    polozka.setToolTip(hodnota)
                if sloupec == 0:
                    polozka.setData(Qt.ItemDataRole.UserRole, nalez.accident_id)
                    polozka.setData(Qt.ItemDataRole.UserRole + 1, nalez.worker_id)
                self.tabulka.setItem(radek, sloupec, polozka)
            duvody = self.tabulka.item(radek, 2)
            if duvody is not None and duvody.text():
                duvody.setToolTip(duvody.text())
        zahlavi = self.tabulka.horizontalHeader()
        zahlavi.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        zahlavi.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        zahlavi.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._ukazat_prazdnou_tabulku(oblast)

    def _ukazat_prazdnou_tabulku(self, oblast: OblastKvality) -> None:
        if oblast.nalezy:
            self.prazdna_tabulka.clear()
            self.prazdna_tabulka.setVisible(False)
            return
        if oblast.celkem <= 0:
            text = (
                _PRAZDNA_BEZ_ZAMESTNANCU
                if oblast.klic == OBLAST_ZAMESTNANCI
                else _PRAZDNA_BEZ_ZAZNAMU
            )
        else:
            text = _PRAZDNA_BEZ_NEDOSTATKU
        self.prazdna_tabulka.setText(text)
        self.prazdna_tabulka.setVisible(True)

    def _otevrit_zaznam(self, polozka: QTableWidgetItem) -> None:
        radek = polozka.row()
        zdroj = self.tabulka.item(radek, 0)
        if zdroj is None:
            return
        accident_id = zdroj.data(Qt.ItemDataRole.UserRole)
        worker_id = zdroj.data(Qt.ItemDataRole.UserRole + 1)
        if type(accident_id) is int:
            self._otevrit_uraz(accident_id)
            return
        if type(worker_id) is int:
            self._otevrit_zamestnance(worker_id)

    def _otevrit_uraz(self, accident_id: int) -> None:
        accident = accident_service.get_by_id(accident_id)
        if accident is None:
            QMessageBox.warning(self, "Kniha úrazů", "Úraz nebyl nalezen.")
            self._obnovit_po_ulozeni()
            return

        def persist(data: dict) -> bool:
            return accident_service.update_accident(accident_id, **data) is not None

        dialog = AccidentDialog(self, accident=accident, on_persist=persist)
        exec_maximized(dialog)
        if dialog.was_saved:
            self._obnovit_po_ulozeni()

    def _otevrit_zamestnance(self, worker_id: int) -> None:
        worker = settings_service.get_worker_by_id(worker_id)
        if worker is None:
            QMessageBox.warning(self, "Zaměstnanci", "Zaměstnanec nebyl nalezen.")
            self._obnovit_po_ulozeni()
            return
        dialog = ThpWorkerDialog(self, worker=worker)
        if dialog.exec():
            self._obnovit_po_ulozeni()

    def _obnovit_po_ulozeni(self) -> None:
        if self._po_ulozeni is not None:
            self._po_ulozeni()
            return
        self._prekreslit()
