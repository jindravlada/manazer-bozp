"""Záložka Struktura zaměstnanců.

Jen čte aktuální stav centrální evidence k dnešnímu dni.
Společné statistické filtry se na této záložce nepoužívají.
"""

from __future__ import annotations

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

from moduly.statistiky.jadro.struktura_zamestnancu import (
    NEZJISTENO,
    POHLAVI_MUZ,
    POHLAVI_ZENA,
    SkupinaPoctu,
    SkupinaPrumeru,
    StrukturaZamestnancu,
)
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    ZobrazenyUkazatel,
)
from moduly.statistiky.sluzby.struktura_zamestnancu import sestavit_strukturu_zamestnancu
from moduly.statistiky.ui.grafy import GrafPrehledu, _BARVA_NEZJISTENO, _BARVY_RAD
from moduly.statistiky.ui.souhrnny_prehled import _KartaUkazatele

_VYSKA_GRAFU_MIN = 160
_VYSKA_GRAFU_MAX = 480
_BARVA_MUZ = "#1d4ed8"
_BARVA_ZENA = "#DB2777"
_BARVY_POHLAVI = {
    POHLAVI_MUZ: _BARVA_MUZ,
    POHLAVI_ZENA: _BARVA_ZENA,
    NEZJISTENO: _BARVA_NEZJISTENO,
}

ZOBRAZENI_POHLAVI = "pohlavi"
ZOBRAZENI_VEK = "vek"
ZOBRAZENI_DELKA = "delka"
ZOBRAZENI_PROFESE = "profese"
ZOBRAZENI_ORGANIZACE = "organizace"
ZOBRAZENI_VEK_POHLAVI = "vek_pohlavi"
ZOBRAZENI_VEK_PROFESE = "vek_profese"

ZOBRAZENI = (
    (ZOBRAZENI_POHLAVI, "Zastoupení mužů a žen"),
    (ZOBRAZENI_VEK, "Věková struktura"),
    (ZOBRAZENI_DELKA, "Struktura podle délky zaměstnání"),
    (ZOBRAZENI_PROFESE, "Struktura podle profesí (CZ-ISCO)"),
    (ZOBRAZENI_ORGANIZACE, "Struktura podle organizačního zařazení"),
    (ZOBRAZENI_VEK_POHLAVI, "Průměrný věk podle pohlaví"),
    (ZOBRAZENI_VEK_PROFESE, "Průměrný věk podle profesí"),
)


def _cislo(hodnota: float, desetinna: bool = False) -> str:
    if not desetinna and float(hodnota).is_integer():
        return str(int(hodnota))
    return f"{hodnota:.1f}".replace(".", ",")


def _procenta(cast: int, celek: int) -> str:
    if celek <= 0:
        return "—"
    return f"{(cast / celek) * 100:.1f} %".replace(".", ",")


def _uplnost_text(zapocteno: int, celkem: int) -> str:
    if celkem <= 0:
        return "Úplnost údajů nelze určit."
    return (
        f"Zahrnuto {zapocteno} z {celkem} zaměstnanců, "
        f"úplnost {_procenta(zapocteno, celkem)}."
    )


class StrukturaZamestnancuPanel(QWidget):
    def __init__(self, dnes: date, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dnes = dnes
        self._prehled: StrukturaZamestnancu | None = None

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Struktura zaměstnanců")
        nadpis.setObjectName("SectionTitle")
        nadpis.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(nadpis)

        self.stav = QLabel()
        self.stav.setObjectName("InfoText")
        self.stav.setWordWrap(True)
        self.stav.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.stav)

        self._karty_mrizka = QGridLayout()
        self.karty = [_KartaUkazatele() for _ in range(5)]
        layout.addLayout(self._karty_mrizka)
        self._sloupce_karet = 0

        ovladani = QHBoxLayout()
        self.zobrazeni = QComboBox()
        for klic, nazev in ZOBRAZENI:
            self.zobrazeni.addItem(nazev, klic)
        ovladani.addWidget(QLabel("Zobrazení"))
        ovladani.addWidget(self.zobrazeni)
        ovladani.addStretch()
        layout.addLayout(ovladani)

        self.graf = GrafPrehledu("Struktura zaměstnanců")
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
        self._rozmistnit_karty()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sloupce_karet = 0
        self._rozmistnit_karty()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rozmistnit_karty()

    def refresh(self) -> None:
        self._prehled = sestavit_strukturu_zamestnancu(self._dnes)
        self._prekreslit()

    def pouzit_vypocet(self, prehled) -> None:
        self._prehled = prehled
        self._prekreslit()

    def zneplatnit(self) -> None:
        self._prehled = None
        self.stav.setText("")
        self.tabulka.setRowCount(0)
        self.graf.setVisible(False)
        for karta in self.karty:
            karta.hodnota.setText("—")
            karta.stav.setText("")
            karta.setToolTip("")
            karta.stav.setToolTip("")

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
        prehled = self._prehled
        if prehled is None:
            return
        den = prehled.rozhodny_den.strftime("%d.%m.%Y")
        self.stav.setText(
            f"Vyhodnoceno k {den}. Započítáni jsou pouze aktivní zaměstnanci "
            "z centrální evidence. Záložka je pouze ke čtení."
        )
        self._ukazat_karty(prehled)
        klic = self.zobrazeni.currentData() or ZOBRAZENI_POHLAVI
        self.graf._nadpis = dict(ZOBRAZENI).get(klic, "Struktura zaměstnanců")
        self.graf.nastavit_kontext(
            zacatek=prehled.rozhodny_den,
            konec=prehled.rozhodny_den,
            rozhodny_den=prehled.rozhodny_den,
            profil="Aktuální stav evidence",
        )
        if klic == ZOBRAZENI_POHLAVI:
            self._ukazat_pocty(
                prehled.pohlavi,
                kolac=True,
                sestupne=False,
                nazev="Zaměstnanci",
                barvy_pohlavi=True,
            )
        elif klic == ZOBRAZENI_VEK:
            self._ukazat_pocty(prehled.vek, kolac=False, sestupne=False, nazev="Zaměstnanci")
        elif klic == ZOBRAZENI_DELKA:
            self._ukazat_pocty(prehled.delka, kolac=False, sestupne=False, nazev="Zaměstnanci")
        elif klic == ZOBRAZENI_PROFESE:
            self._ukazat_pocty(prehled.profese, kolac=False, sestupne=True, nazev="Zaměstnanci")
        elif klic == ZOBRAZENI_ORGANIZACE:
            self._ukazat_pocty(prehled.organizace, kolac=False, sestupne=True, nazev="Zaměstnanci")
        elif klic == ZOBRAZENI_VEK_POHLAVI:
            self._ukazat_prumery(prehled.vek_podle_pohlavi, sestupne=False, barvy_pohlavi=True)
        else:
            self._ukazat_prumery(prehled.vek_podle_profese, sestupne=True)

    def _ukazat_karty(self, prehled: StrukturaZamestnancu) -> None:
        karty = (
            ZobrazenyUkazatel(
                "Aktivní zaměstnanci",
                str(prehled.celkem),
                STAV_UPLNY_ZOBRAZENI,
                "Pouze aktivní záznamy centrální evidence.",
            ),
            self._karta_pohlavi("Muži", prehled.muzi, prehled),
            self._karta_pohlavi("Ženy", prehled.zeny, prehled),
            self._karta_prumeru("Průměrný věk", prehled.prumerny_vek, "let"),
            self._karta_delky(prehled.prumerna_delka),
        )
        for karta, ukazatel in zip(self.karty, karty, strict=True):
            karta.nastavit(ukazatel)
        self._rozmistnit_karty()

    def _karta_pohlavi(
        self,
        nazev: str,
        pocet: int,
        prehled: StrukturaZamestnancu,
    ) -> ZobrazenyUkazatel:
        if prehled.celkem <= 0:
            return ZobrazenyUkazatel(nazev, str(pocet), STAV_NEDOSTUPNY_ZOBRAZENI, None)
        zjisteno = prehled.muzi + prehled.zeny
        stav = (
            STAV_UPLNY_ZOBRAZENI
            if zjisteno == prehled.celkem
            else STAV_NEUPLNY_ZOBRAZENI
        )
        return ZobrazenyUkazatel(
            nazev,
            str(pocet),
            stav,
            _uplnost_text(zjisteno, prehled.celkem),
        )

    def _karta_delky(self, prumer) -> ZobrazenyUkazatel:
        if prumer.hodnota is None:
            return self._karta_prumeru("Průměrná délka zaměstnání", prumer, "let")
        leta = prumer.hodnota / 12
        stav = (
            STAV_UPLNY_ZOBRAZENI
            if prumer.zapocteno == prumer.celkem
            else STAV_NEUPLNY_ZOBRAZENI
        )
        return ZobrazenyUkazatel(
            "Průměrná délka zaměstnání",
            f"{_cislo(leta, desetinna=True)} let",
            stav,
            _uplnost_text(prumer.zapocteno, prumer.celkem),
        )

    def _karta_prumeru(self, nazev: str, prumer, jednotka: str) -> ZobrazenyUkazatel:
        if prumer.hodnota is None:
            return ZobrazenyUkazatel(
                nazev,
                "—",
                STAV_NEDOSTUPNY_ZOBRAZENI,
                _uplnost_text(prumer.zapocteno, prumer.celkem),
            )
        stav = (
            STAV_UPLNY_ZOBRAZENI
            if prumer.zapocteno == prumer.celkem
            else STAV_NEUPLNY_ZOBRAZENI
        )
        return ZobrazenyUkazatel(
            nazev,
            f"{_cislo(prumer.hodnota, desetinna=True)} {jednotka}",
            stav,
            _uplnost_text(prumer.zapocteno, prumer.celkem),
        )

    def _ukazat_pocty(
        self,
        skupiny: tuple[SkupinaPoctu, ...],
        *,
        kolac: bool,
        sestupne: bool,
        nazev: str,
        barvy_pohlavi: bool = False,
    ) -> None:
        hodnoty = tuple((item.nazev, item.pocet) for item in skupiny if item.pocet > 0)
        nazvy = tuple(item.nazev for item in skupiny if item.pocet > 0)
        barvy = self._barvy_pohlavi(nazvy) if barvy_pohlavi else self._barvy_skupin(nazvy)
        self.graf.setVisible(bool(hodnoty))
        if hodnoty:
            if kolac:
                self.graf.nastavit_kolac(hodnoty, barvy=barvy)
            else:
                self.graf.nastavit_sloupce(
                    hodnoty,
                    uplne=all(item.nazev != NEZJISTENO for item in skupiny),
                    nazev_rady=nazev,
                    barvy=barvy,
                    sestupne=sestupne,
                )
        else:
            self.graf.nastavit_sloupce((), uplne=False, nazev_rady=nazev)
        celkem = sum(item.pocet for item in skupiny)
        self._naplnit_tabulku(
            ("Skupina", "Počet", "Podíl", "Poznámka"),
            tuple(
                (
                    item.nazev,
                    str(item.pocet),
                    _procenta(item.pocet, celkem),
                    "Chybějící údaj." if item.nazev == NEZJISTENO else "",
                )
                for item in skupiny
            ),
        )

    def _ukazat_prumery(
        self,
        skupiny: tuple[SkupinaPrumeru, ...],
        *,
        sestupne: bool,
        barvy_pohlavi: bool = False,
    ) -> None:
        hodnoty = tuple(
            (item.nazev, item.prumer)
            for item in skupiny
            if item.prumer is not None
        )
        nazvy = tuple(item.nazev for item in skupiny if item.prumer is not None)
        barvy = self._barvy_pohlavi(nazvy) if barvy_pohlavi else self._barvy_skupin(nazvy)
        self.graf.setVisible(bool(hodnoty))
        if hodnoty:
            self.graf.nastavit_sloupce(
                hodnoty,
                uplne=all(item.zapocteno == item.celkem for item in skupiny),
                nazev_rady="Průměrný věk",
                barvy=barvy,
                sestupne=sestupne,
                cele=False,
            )
        else:
            self.graf.nastavit_sloupce((), uplne=False, nazev_rady="Průměrný věk", cele=False)
        self._naplnit_tabulku(
            ("Skupina", "Průměrný věk", "Zahrnuto", "Úplnost"),
            tuple(
                (
                    item.nazev,
                    "—" if item.prumer is None else f"{_cislo(item.prumer, desetinna=True)} let",
                    f"{item.zapocteno} z {item.celkem}",
                    _procenta(item.zapocteno, item.celkem),
                )
                for item in skupiny
            ),
        )

    def _naplnit_tabulku(
        self,
        sloupce: tuple[str, ...],
        radky: tuple[tuple[str, ...], ...],
    ) -> None:
        self.tabulka.clear()
        self.tabulka.setColumnCount(len(sloupce))
        self.tabulka.setHorizontalHeaderLabels(list(sloupce))
        self.tabulka.setRowCount(len(radky))
        for radek, hodnoty in enumerate(radky):
            for sloupec, hodnota in enumerate(hodnoty):
                polozka = QTableWidgetItem(hodnota)
                if sloupec == 0 and hodnota:
                    polozka.setToolTip(hodnota)
                self.tabulka.setItem(radek, sloupec, polozka)
        self.tabulka.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

    def _barvy_skupin(self, nazvy: tuple[str, ...]) -> tuple[str, ...]:
        barvy = []
        poradi = 0
        for nazev in nazvy:
            if nazev == NEZJISTENO:
                barvy.append(_BARVA_NEZJISTENO)
            else:
                barvy.append(_BARVY_RAD[poradi % len(_BARVY_RAD)])
                poradi += 1
        return tuple(barvy)

    def _barvy_pohlavi(self, nazvy: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_BARVY_POHLAVI.get(nazev, _BARVA_NEZJISTENO) for nazev in nazvy)
