"""Grafy souhrnného přehledu nad QtCharts."""

from __future__ import annotations

import math
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QCategoryAxis,
    QChart,
    QChartView,
    QHorizontalBarSeries,
    QLineSeries,
    QPieSeries,
    QValueAxis,
)
from PySide6.QtCore import QMargins, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QCursor, QFont, QFontMetrics, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QGraphicsLineItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
    QGraphicsTextItem,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.widgets.info_tooltip import wrap_tooltip_text
from core.widgets.persistent_tooltips import (
    hide_persistent_tooltip,
    show_persistent_tooltip,
)
from moduly.statistiky.sluzby.analyzy_urazovosti import kratke_popisky_pareto
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
)

_STAV_TEXT = {
    STAV_UPLNY_ZOBRAZENI: "Úplný",
    STAV_NEUPLNY_ZOBRAZENI: "Neúplný",
    STAV_PRUBEZNY_ZOBRAZENI: "Průběžný",
    STAV_NEDOSTUPNY_ZOBRAZENI: "Nedostupný",
}
_SIRKA_POPISKU = 72
_TLUSTKA_CARY = 3
_VELIKOST_PISMA_HODNOT = 11
_VELIKOST_PISMA_KATEGORII = 9
_MAX_SIRKA_POPISKU_KATEGORIE = 320
_MIN_VYSKA_RADKU_KATEGORIE = 26
_PRAH_MALE_VYSECE = 8.0
_POZNAMKA_NEUPLNY_KOLAC = (
    "Procenta vyjadřují podíl ze známých údajů, nikoli ze všech evidovaných případů."
)
_BARVY_RAD = (
    "#1d4ed8",
    "#b45309",
    "#047857",
    "#7c3aed",
    "#be123c",
    "#0f766e",
    "#a16207",
    "#4338ca",
)
_BARVA_NEZJISTENO = "#9ca3af"
_NEZJISTENO = "Nezjištěno"


def _tmavy(widget: QWidget) -> bool:
    return widget.palette().window().color().lightness() < 128


def _krok_poctu(maximum: int) -> int:
    if maximum <= 12:
        return 1
    if maximum <= 30:
        return 2
    if maximum <= 60:
        return 5
    if maximum <= 120:
        return 10
    return 10 ** max(1, len(str(maximum)) - 2)


def _osa_poctu(maximum: int) -> QValueAxis:
    """Celočíselná osa, jejíž dílky odpovídají skutečným hodnotám sloupců."""
    osa = QValueAxis()
    hodnota = max(0, int(maximum))
    krok = _krok_poctu(max(hodnota, 1))
    if hodnota <= 0:
        horni = 1
    else:
        horni = ((hodnota + krok - 1) // krok) * krok
        if horni == hodnota:
            horni += krok
    osa.setMin(0)
    osa.setMax(horni)
    osa.setTickType(QValueAxis.TickType.TicksDynamic)
    osa.setTickAnchor(0)
    osa.setTickInterval(krok)
    osa.setLabelFormat("%d")
    osa.setMinorTickCount(0)
    return osa


def _od_nejvyssi_nahore(
    polozky: tuple[tuple[str, int], ...] | tuple[tuple[str, tuple[tuple[str, int], ...]], ...],
):
    """Qt kreslí první kategorii vodorovného grafu dole, tabulka začíná nahoře."""
    return tuple(reversed(polozky))


def _barva_stavu(stav: str, tmavy: bool) -> QColor:
    if stav == STAV_NEDOSTUPNY_ZOBRAZENI:
        return QColor("#9ca3af")
    if stav == STAV_NEUPLNY_ZOBRAZENI:
        return QColor("#d97706")
    if stav == STAV_PRUBEZNY_ZOBRAZENI:
        return QColor("#2563eb")
    if tmavy:
        return QColor("#93c5fd")
    return QColor("#1d4ed8")


def viditelne_popisky(pocet: int, sirka: int) -> tuple[int, ...]:
    """Vrátí indexy popisků, které se vejdou do šířky grafu."""
    if pocet <= 0:
        return ()
    maximum = max(2, sirka // _SIRKA_POPISKU)
    if pocet <= maximum:
        return tuple(range(pocet))
    krok = max(1, math.ceil((pocet - 1) / (maximum - 1)))
    indexy = list(range(0, pocet, krok))
    if indexy[-1] != pocet - 1:
        indexy.append(pocet - 1)
    return tuple(indexy)


def _popisek_kategorie(popisek: str, index: int, viditelne: set[int]) -> str:
    """Vrátí popisek kategorie. Skrytý popisek musí zůstat jedinečný.

    QCategoryAxis slučuje stejné popisky, takže opakovaná mezera by z osy
    odstranila kalendářní období a posunula další body.
    """
    if index in viditelne:
        return popisek
    return "\u200b" * (index + 1)


def _nastavit_rozsah_kategorii(osa: QCategoryAxis, pocet: int) -> None:
    """Udrží osu přes všechna období. Prázdná řada nesmí rozsah zúžit."""
    if pocet <= 0:
        return
    osa.setMin(-0.5)
    osa.setMax(float(pocet) - 0.5)


def _useky_dostupnych_bodu(
    body: tuple[BodGrafu, ...],
) -> tuple[tuple[tuple[int, BodGrafu], ...], ...]:
    """Rozdělí řadu v místech bez hodnoty. Chybějící bod čáru nepřeklene."""
    useky: list[tuple[tuple[int, BodGrafu], ...]] = []
    aktualni: list[tuple[int, BodGrafu]] = []
    for index, bod in enumerate(body):
        if bod.hodnota is None:
            if aktualni:
                useky.append(tuple(aktualni))
                aktualni = []
            continue
        aktualni.append((index, bod))
    if aktualni:
        useky.append(tuple(aktualni))
    return tuple(useky)


def _text_hodnoty(hodnota: object, cele: bool) -> str:
    if hodnota is None:
        return "údaj není dostupný"
    if cele or type(hodnota) is int:
        return str(int(hodnota))
    cislo = hodnota if isinstance(hodnota, Decimal) else Decimal(str(hodnota))
    zaokrouhlene = cislo.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = format(zaokrouhlene, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _text_popisku_hodnoty(
    hodnota: object,
    *,
    cele: bool,
    dolni_hranice: bool = False,
) -> str:
    text = _text_hodnoty(hodnota, cele)
    if dolni_hranice and hodnota is not None:
        return f"≥ {text}"
    return text


def _text_podilu(podil: float) -> str:
    if abs(podil - round(podil)) < 0.05:
        return f"{round(podil):.0f} %"
    return f"{podil:.1f} %".replace(".", ",")


def _obdelniky_koliduji(prvni: QRectF, druhy: QRectF) -> bool:
    return prvni.adjusted(-2, -2, 2, 2).intersects(druhy)


def _pismo_kategorii(zaklad: QFont, velikost: int = _VELIKOST_PISMA_KATEGORII) -> QFont:
    pismo = QFont(zaklad)
    pismo.setPointSize(max(_VELIKOST_PISMA_KATEGORII, int(velikost)))
    return pismo


def _zalomit_popisek(text: str, metriky: QFontMetrics, max_sirka: int) -> tuple[str, ...]:
    if not text:
        return ("",)
    if metriky.horizontalAdvance(text) <= max_sirka:
        return (text,)
    slova = text.split()
    if not slova:
        return (text,)
    radky: list[str] = []
    aktualni = slova[0]
    for slovo in slova[1:]:
        kandidat = f"{aktualni} {slovo}"
        if metriky.horizontalAdvance(kandidat) <= max_sirka:
            aktualni = kandidat
            continue
        radky.append(aktualni)
        aktualni = slovo
    radky.append(aktualni)
    upravene: list[str] = []
    for radek in radky:
        if metriky.horizontalAdvance(radek) <= max_sirka:
            upravene.append(radek)
            continue
        zbytek = radek
        while zbytek:
            rez = len(zbytek)
            while rez > 1 and metriky.horizontalAdvance(zbytek[:rez]) > max_sirka:
                rez -= 1
            upravene.append(zbytek[:rez])
            zbytek = zbytek[rez:]
    return tuple(upravene) or (text,)


def _pismo_hodnot(zaklad: QFont, velikost: int = _VELIKOST_PISMA_HODNOT) -> QFont:
    pismo = QFont(zaklad)
    pismo.setPointSize(max(_VELIKOST_PISMA_HODNOT, int(velikost)))
    pismo.setBold(True)
    return pismo


def _usecka_protina_obdelnik(zacatek: QPointF, konec: QPointF, rect: QRectF) -> bool:
    oblast = rect.adjusted(-3, -3, 3, 3)
    if oblast.contains(zacatek) or oblast.contains(konec):
        return True
    kroku = max(8, int(math.hypot(konec.x() - zacatek.x(), konec.y() - zacatek.y()) / 4))
    for krok in range(kroku + 1):
        podil = krok / kroku
        bod = QPointF(
            zacatek.x() + (konec.x() - zacatek.x()) * podil,
            zacatek.y() + (konec.y() - zacatek.y()) * podil,
        )
        if oblast.contains(bod):
            return True
    return False


class _PohledGrafuPrehledu(QChartView):
    def __init__(self, nadpis: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._nadpis = nadpis
        self._body: tuple[BodGrafu, ...] = ()
        self._nazev_rady = ""
        self._cil: float | None = None
        self._cele = False
        self._skupiny: tuple[tuple[str, float], ...] = ()
        self._skupiny_uplne = True
        self._nazev_sloupcu = "Pracovní úrazy"
        self._barvy_sloupcu: tuple[str, ...] = ()
        self._sloupce_sestupne = False
        self._sloupce_svisle = False
        self._sloupce_cele = True
        self._kolac: tuple[tuple[str, int], ...] = ()
        self._barvy_kolace: tuple[str, ...] = ()
        self._pareto: tuple[tuple[str, int], ...] = ()
        self._pareto_kumulace: tuple[float, ...] = ()
        self._skupiny_rad: tuple[tuple[str, tuple[tuple[str, int], ...]], ...] = ()
        self._rady: tuple[tuple[str, tuple[BodGrafu, ...], str], ...] = ()
        self._popisky_osy: tuple[str, ...] = ()
        self._rezim = "prazdny"
        self._zacatek: date | None = None
        self._konec: date | None = None
        self._rozhodny_den: date | None = None
        self._profil = ""
        self._otevirat_okno = True
        self._zkracovat_popisky = True
        self._vsechny_popisky = False
        self._zobrazit_hodnoty = True
        self._velikost_pisma_hodnot = _VELIKOST_PISMA_HODNOT
        self._velikost_pisma_kategorii = _VELIKOST_PISMA_KATEGORII
        self._kolac_uplne = True
        self._mrizka_cary: list[QGraphicsLineItem] = []
        self._popisky_hodnot: list[QGraphicsSimpleTextItem] = []
        self._odkazove_cary: list[QGraphicsLineItem] = []
        self._poznamka_kolace: QGraphicsTextItem | None = None
        self._popisky_kategorii: list[QGraphicsTextItem] = []
        self._legenda_kolace: list[QGraphicsRectItem | QGraphicsSimpleTextItem] = []
        self._vlastni_legenda_kolace = False
        self._svisle_popisky_vodorovne = False
        self._usazuji_kolac = False
        self._zadost_rozmeru = False
        self._prekresleni = False
        self._obnova_kategorii = False
        self._hodnoty_prepinac = QCheckBox("Hodnoty", self)
        self._hodnoty_prepinac.setChecked(True)
        self._hodnoty_prepinac.setToolTip("Zobrazit hodnoty v grafu")
        self._hodnoty_prepinac.toggled.connect(self._prepnout_hodnoty)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._prazdny()
        self._umistit_prepinac_hodnot()

    def nastavit_kontext(
        self,
        *,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        profil: str,
    ) -> None:
        self._zacatek = zacatek
        self._konec = konec
        self._rozhodny_den = rozhodny_den
        self._profil = profil

    def pripravit_pro_export(self) -> None:
        """Připraví graf pro vykreslení mimo záložku. Vzhled záložek nemění."""
        self._otevirat_okno = False
        self._zkracovat_popisky = False
        self._vsechny_popisky = True
        self._hodnoty_prepinac.setVisible(False)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def vytvorit_kopii(self, parent: QWidget | None = None) -> _PohledGrafuPrehledu:
        kopie = _PohledGrafuPrehledu(self._nadpis, parent)
        kopie._otevirat_okno = False
        kopie.setCursor(Qt.CursorShape.ArrowCursor)
        kopie._zacatek = self._zacatek
        kopie._konec = self._konec
        kopie._rozhodny_den = self._rozhodny_den
        kopie._profil = self._profil
        kopie._zkracovat_popisky = self._zkracovat_popisky
        kopie._vsechny_popisky = self._vsechny_popisky
        kopie._zobrazit_hodnoty = self._zobrazit_hodnoty
        kopie._velikost_pisma_hodnot = self._velikost_pisma_hodnot
        kopie._velikost_pisma_kategorii = self._velikost_pisma_kategorii
        kopie._hodnoty_prepinac.blockSignals(True)
        kopie._hodnoty_prepinac.setChecked(self._zobrazit_hodnoty)
        kopie._hodnoty_prepinac.blockSignals(False)
        kopie._kolac_uplne = self._kolac_uplne
        if self._rezim == "rady" and self._rady:
            kopie.nastavit_rady(
                self._rady,
                popisky_osy=self._popisky_osy,
                cil=self._cil,
                cele=self._cele,
            )
        elif self._body:
            kopie.nastavit_caru(
                self._body,
                nazev=self._nazev_rady,
                cil=self._cil,
                cele=self._cele,
                popisky_osy=self._popisky_osy or None,
                zkracovat_popisky=self._zkracovat_popisky,
            )
        elif self._rezim == "kolac" and self._kolac:
            kopie.nastavit_kolac(
                self._kolac,
                barvy=self._barvy_kolace or None,
                uplne=self._kolac_uplne,
            )
        elif self._rezim == "pareto" and self._pareto:
            kopie.nastavit_pareto(self._pareto, self._pareto_kumulace)
        elif self._rezim == "skupiny_rad" and self._skupiny_rad:
            kopie.nastavit_skupiny_rad(self._skupiny_rad)
        elif self._skupiny and self._sloupce_svisle:
            kopie.nastavit_svisle_sloupce(
                self._skupiny,
                uplne=self._skupiny_uplne,
                nazev_rady=self._nazev_sloupcu,
                cele=self._sloupce_cele,
            )
        elif self._skupiny:
            kopie.nastavit_sloupce(
                self._skupiny,
                uplne=self._skupiny_uplne,
                nazev_rady=self._nazev_sloupcu,
                barvy=self._barvy_sloupcu or None,
                sestupne=self._sloupce_sestupne,
                cele=self._sloupce_cele,
            )
        return kopie

    def leaveEvent(self, event) -> None:  # noqa: N802
        hide_persistent_tooltip()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._hodnoty_prepinac.isVisible() and self._hodnoty_prepinac.geometry().contains(
            event.position().toPoint()
        ):
            super().mousePressEvent(event)
            return
        if self._otevirat_okno and event.button() == Qt.MouseButton.LeftButton:
            from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

            self._okno = otevrit_maximalizovany_graf(self._zdroj_maximalizace())
            event.accept()
            return
        super().mousePressEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._rezim == "sloupce":
            self._obarvit_vodorovne_sloupce()
            self._obarvit_nezjisteno_ve_sloupcich()
        elif self._rezim == "sloupce_svisle":
            self._obarvit_nezjisteno_ve_svislych_sloupcich()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._umistit_prepinac_hodnot()
        if self.height() < self.minimumHeight() or self.width() < max(self.minimumWidth(), 1):
            return
        if self._prekresleni:
            return
        self._prekresleni = True
        try:
            self._prekreslit_podle_rezimu()
            self._obnovit_popisky_hodnot()
            self._obnovit_popisky_kategorii()
        finally:
            self._prekresleni = False

    def _prekreslit_podle_rezimu(self) -> None:
        if self._rezim == "cara":
            self._vykreslit_caru()
        elif self._rezim == "rady":
            self._vykreslit_rady()
        elif self._rezim == "sloupce":
            self._vykreslit_sloupce()
        elif self._rezim == "sloupce_svisle":
            self._vykreslit_svisle_sloupce()
        elif self._rezim == "kolac":
            self._vykreslit_kolac()
        elif self._rezim == "pareto":
            self._vykreslit_pareto()
        elif self._rezim == "skupiny_rad":
            self._vykreslit_skupiny_rad()
        else:
            self._obnovit_popisky_hodnot()

    def _pripojit_svislou_mrizku(self) -> None:
        """Svislá mřížka má procházet datovými body, ne hranicemi kategorií."""
        chart = self.chart()
        self._mrizka_cary = []
        if chart is None or self._rezim not in {"cara", "rady"}:
            return
        osy = chart.axes(Qt.Orientation.Horizontal)
        if osy and isinstance(osy[0], QCategoryAxis):
            osy[0].setGridLineVisible(False)
        chart.plotAreaChanged.connect(self._obnovit_svislou_mrizku)
        self._obnovit_svislou_mrizku()

    def _obnovit_svislou_mrizku(self, *_args) -> None:
        chart = self.chart()
        if chart is None or self._rezim not in {"cara", "rady"}:
            return
        for cara in self._mrizka_cary:
            if cara.scene() is not None:
                cara.scene().removeItem(cara)
        self._mrizka_cary = []
        pocet = len(self._popisky_osy) if self._rezim == "rady" else len(self._body)
        if pocet <= 0:
            return
        osy_x = chart.axes(Qt.Orientation.Horizontal)
        osy_y = chart.axes(Qt.Orientation.Vertical)
        if not osy_x or not osy_y or not isinstance(osy_x[0], QCategoryAxis):
            return
        osa = osy_x[0]
        plot = chart.plotArea()
        if plot.width() <= 0 or plot.height() <= 0 or osa.max() == osa.min():
            return
        pero = QPen(osy_y[0].gridLinePen())
        pero.setWidth(1)
        rada = next(
            (
                series
                for series in chart.series()
                if isinstance(series, QLineSeries)
            ),
            None,
        )
        for index in range(pocet):
            if rada is not None:
                x = chart.mapToPosition(QPointF(float(index), 0.0), rada).x()
            else:
                x = plot.left() + (float(index) - osa.min()) / (osa.max() - osa.min()) * plot.width()
            cara = QGraphicsLineItem(x, plot.top(), x, plot.bottom(), chart)
            cara.setPen(pero)
            cara.setZValue(0)
            self._mrizka_cary.append(cara)

    def _pripravit(self) -> QChart:
        graf = QChart()
        graf.setTitle(self._nadpis)
        graf.setAnimationOptions(QChart.AnimationOption.NoAnimation)
        graf.legend().setVisible(True)
        graf.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        if _tmavy(self):
            graf.setTheme(QChart.ChartTheme.ChartThemeDark)
        else:
            graf.setTheme(QChart.ChartTheme.ChartThemeLight)
        return graf

    def _prazdny(self) -> None:
        self._rezim = "prazdny"
        self._mrizka_cary = []
        self._popisky_hodnot = []
        self._odkazove_cary = []
        self._poznamka_kolace = None
        self._popisky_kategorii = []
        self._legenda_kolace = []
        self._vlastni_legenda_kolace = False
        self._svisle_popisky_vodorovne = False
        self.setMinimumHeight(240)
        self.setMinimumWidth(0)
        graf = self._pripravit()
        graf.setTitle(f"{self._nadpis} — údaje nejsou dostupné")
        self.setChart(graf)

    def nastavit_caru(
        self,
        body: tuple[BodGrafu, ...],
        *,
        nazev: str,
        cil: float | None = None,
        cele: bool = False,
        popisky_osy: tuple[str, ...] | None = None,
        zkracovat_popisky: bool | None = None,
    ) -> None:
        self._body = body
        self._nazev_rady = nazev
        self._cil = cil
        self._cele = cele
        self._rady = ()
        self._popisky_osy = popisky_osy or ()
        if zkracovat_popisky is not None:
            self._zkracovat_popisky = zkracovat_popisky
        self._vykreslit_caru()

    def nastavit_rady(
        self,
        rady: tuple[tuple[str, tuple[BodGrafu, ...], str], ...],
        *,
        popisky_osy: tuple[str, ...],
        cil: float | None = None,
        cele: bool = False,
    ) -> None:
        self._rady = rady
        self._popisky_osy = popisky_osy
        self._cil = cil
        self._cele = cele
        self._body = rady[0][1] if rady else ()
        self._nazev_rady = rady[0][0] if rady else ""
        self._vykreslit_rady()

    def nastavit_sloupce(
        self,
        skupiny: tuple[tuple[str, float], ...],
        *,
        uplne: bool,
        nazev_rady: str = "Pracovní úrazy",
        barvy: tuple[str, ...] | None = None,
        sestupne: bool = False,
        cele: bool = True,
    ) -> None:
        polozky = list(skupiny)
        barvy_polozek = list(barvy or ())
        if barvy_polozek and len(barvy_polozek) != len(polozky):
            barvy_polozek = []
        if sestupne:
            poradi = sorted(
                range(len(polozky)),
                key=lambda index: (-polozky[index][1], index),
            )
            polozky = [polozky[index] for index in poradi]
            if barvy_polozek:
                barvy_polozek = [barvy_polozek[index] for index in poradi]
        self._skupiny = tuple(polozky)
        self._skupiny_uplne = uplne
        self._nazev_sloupcu = nazev_rady
        self._barvy_sloupcu = tuple(barvy_polozek)
        self._sloupce_sestupne = sestupne
        self._sloupce_svisle = False
        self._sloupce_cele = cele
        self._vykreslit_sloupce()

    def nastavit_svisle_sloupce(
        self,
        skupiny: tuple[tuple[str, float], ...],
        *,
        uplne: bool,
        nazev_rady: str = "Pracovní úrazy",
        cele: bool = True,
    ) -> None:
        self._skupiny = tuple(skupiny)
        self._skupiny_uplne = uplne
        self._nazev_sloupcu = nazev_rady
        self._barvy_sloupcu = ()
        self._sloupce_sestupne = False
        self._sloupce_svisle = True
        self._sloupce_cele = cele
        self._vykreslit_svisle_sloupce()

    def nastavit_kolac(
        self,
        skupiny: tuple[tuple[str, int], ...],
        *,
        barvy: tuple[str, ...] | None = None,
        uplne: bool = True,
    ) -> None:
        self._kolac = skupiny
        barvy_polozek = tuple(barvy or ())
        if barvy_polozek and len(barvy_polozek) != len(skupiny):
            barvy_polozek = ()
        self._barvy_kolace = barvy_polozek
        self._kolac_uplne = bool(uplne)
        self._vykreslit_kolac()

    def nastavit_pareto(
        self,
        skupiny: tuple[tuple[str, int], ...],
        kumulativni: tuple[float, ...],
    ) -> None:
        self._pareto = skupiny
        self._pareto_kumulace = kumulativni
        self._vykreslit_pareto()

    def nastavit_skupiny_rad(
        self,
        skupiny: tuple[tuple[str, tuple[tuple[str, int], ...]], ...],
    ) -> None:
        self._skupiny_rad = skupiny
        self._vykreslit_skupiny_rad()

    def _vykreslit_caru(self) -> None:
        body = self._body
        if not body or all(bod.hodnota is None for bod in body):
            self._prazdny()
            return
        self._rezim = "cara"
        self._nastavit_minimum_pohledu(0, 240)
        graf = self._pripravit()
        osa_x = QCategoryAxis()
        maximum = 0.0
        stavy = {bod.stav for bod in body if bod.hodnota is not None}
        viditelne = (
            set(range(len(body)))
            if self._vsechny_popisky
            else set(viditelne_popisky(len(body), max(self.width(), 1)))
        )
        osa_x.setStartValue(-0.5)
        osa_x.setTruncateLabels(self._zkracovat_popisky)
        for index, bod in enumerate(body):
            popisek = (
                self._popisky_osy[index]
                if index < len(self._popisky_osy)
                else bod.popisek
            )
            osa_x.append(
                _popisek_kategorie(popisek, index, viditelne),
                float(index) + 0.5,
            )
        pero = QPen(_barva_stavu(next(iter(stavy), STAV_NEDOSTUPNY_ZOBRAZENI), _tmavy(self)))
        pero.setWidth(_TLUSTKA_CARY)
        if STAV_NEUPLNY_ZOBRAZENI in stavy:
            pero.setStyle(Qt.PenStyle.DashLine)
        elif STAV_PRUBEZNY_ZOBRAZENI in stavy:
            pero.setStyle(Qt.PenStyle.DotLine)
        rady = []
        for poradi, usek in enumerate(_useky_dostupnych_bodu(body)):
            rada = QLineSeries()
            rada.setName(self._nazev_rady if poradi == 0 else "")
            rada.setPointsVisible(True)
            for index, bod in usek:
                hodnota = float(bod.hodnota)
                rada.append(float(index), hodnota)
                maximum = max(maximum, hodnota)
            rada.setPen(pero)
            rada.hovered.connect(self._tooltip_bodu)
            graf.addSeries(rada)
            rady.append(rada)
        cilova = None
        if self._cil is not None:
            cilova = QLineSeries()
            cilova.setName("Stanovený cíl")
            cilova.append(0, self._cil)
            cilova.append(max(len(body) - 1, 0), self._cil)
            cilova_pero = QPen(QColor("#16a34a"), _TLUSTKA_CARY, Qt.PenStyle.DashLine)
            cilova.setPen(cilova_pero)
            cilova.hovered.connect(self._tooltip_cile)
            graf.addSeries(cilova)
            maximum = max(maximum, self._cil)
        osa_y = QValueAxis()
        osa_y.setMin(0)
        if self._cele:
            horni = max(1, math.ceil(maximum * 1.15) if maximum > 0 else 1)
            osa_y.setMax(horni)
            osa_y.setLabelFormat("%d")
            osa_y.setTickCount(min(horni + 1, 6))
        else:
            osa_y.setMax(maximum * 1.15 if maximum > 0 else 1)
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        for rada in rady:
            rada.attachAxis(osa_x)
            rada.attachAxis(osa_y)
            if rada.name() == "":
                for marker in graf.legend().markers(rada):
                    marker.setVisible(False)
        if cilova is not None:
            cilova.attachAxis(osa_x)
            cilova.attachAxis(osa_y)
        self.setChart(graf)
        _nastavit_rozsah_kategorii(osa_x, len(body))
        self._pripojit_svislou_mrizku()
        self._pripojit_popisky_hodnot()

    def _vykreslit_rady(self) -> None:
        rady = self._rady
        popisky = self._popisky_osy
        if not rady or not popisky or all(
            bod.hodnota is None for _nazev, body, _barva in rady for bod in body
        ):
            self._prazdny()
            return
        self._rezim = "rady"
        self._nastavit_minimum_pohledu(0, 240)
        graf = self._pripravit()
        osa_x = QCategoryAxis()
        osa_x.setStartValue(-0.5)
        osa_x.setTruncateLabels(self._zkracovat_popisky)
        viditelne = (
            set(range(len(popisky)))
            if self._vsechny_popisky
            else set(viditelne_popisky(len(popisky), max(self.width(), 1)))
        )
        for index, popisek in enumerate(popisky):
            osa_x.append(
                _popisek_kategorie(popisek, index, viditelne),
                float(index) + 0.5,
            )
        maximum = 0.0
        pripojene = []
        for poradi, (nazev, body, barva) in enumerate(rady):
            pero = QPen(QColor(barva or _BARVY_RAD[poradi % len(_BARVY_RAD)]))
            pero.setWidth(_TLUSTKA_CARY)
            for usek_poradi, usek in enumerate(_useky_dostupnych_bodu(body)):
                rada = QLineSeries()
                rada.setName(nazev if usek_poradi == 0 else "")
                rada.setPointsVisible(True)
                for index, bod in usek:
                    hodnota = float(bod.hodnota)
                    rada.append(float(index), hodnota)
                    maximum = max(maximum, hodnota)
                rada.setPen(pero)
                rada.hovered.connect(self._tooltip_rady(nazev, body))
                graf.addSeries(rada)
                pripojene.append(rada)
        cilova = None
        if self._cil is not None:
            cilova = QLineSeries()
            cilova.setName("Stanovený cíl")
            cilova.append(0, self._cil)
            cilova.append(max(len(popisky) - 1, 0), self._cil)
            cilova.setPen(QPen(QColor("#16a34a"), _TLUSTKA_CARY, Qt.PenStyle.DashLine))
            cilova.hovered.connect(self._tooltip_cile)
            graf.addSeries(cilova)
            pripojene.append(cilova)
            maximum = max(maximum, self._cil)
        osa_y = QValueAxis()
        osa_y.setMin(0)
        if self._cele:
            horni = max(1, math.ceil(maximum * 1.15) if maximum > 0 else 1)
            osa_y.setMax(horni)
            osa_y.setLabelFormat("%d")
            osa_y.setTickCount(min(horni + 1, 6))
        else:
            osa_y.setMax(maximum * 1.15 if maximum > 0 else 1)
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        for rada in pripojene:
            rada.attachAxis(osa_x)
            rada.attachAxis(osa_y)
            if rada.name() == "":
                for marker in graf.legend().markers(rada):
                    marker.setVisible(False)
        self.setChart(graf)
        _nastavit_rozsah_kategorii(osa_x, len(popisky))
        self._pripojit_svislou_mrizku()
        self._pripojit_popisky_hodnot()

    def _tooltip_rady(self, nazev: str, body: tuple[BodGrafu, ...]):
        def ukazat(bod: QPointF, stav: bool) -> None:
            if not stav:
                hide_persistent_tooltip()
                return
            index = int(round(bod.x()))
            if index < 0 or index >= len(body):
                hide_persistent_tooltip()
                return
            polozka = body[index]
            text = (
                f"{polozka.popisek}\n"
                f"{nazev}: {_text_hodnoty(polozka.hodnota, self._cele)}\n"
                f"Stav: {_STAV_TEXT.get(polozka.stav, polozka.stav)}"
            )
            if polozka.hodnota is None:
                text += "\nChybějící údaj není nula."
            if polozka.doplnek:
                text += "\n" + polozka.doplnek
            show_persistent_tooltip(QCursor.pos(), wrap_tooltip_text(text), self)

        return ukazat

    def _vykreslit_sloupce(self) -> None:
        skupiny = self._skupiny
        if not skupiny:
            self._prazdny()
            return
        self._rezim = "sloupce"
        graf = self._pripravit()
        sada = QBarSet(self._nazev_sloupcu)
        sada.setColor(
            _barva_stavu(
                STAV_UPLNY_ZOBRAZENI if self._skupiny_uplne else STAV_NEUPLNY_ZOBRAZENI,
                _tmavy(self),
            )
        )
        popisky = []
        maximum = 0.0
        for nazev, pocet in _od_nejvyssi_nahore(skupiny):
            popisky.append(nazev)
            sada.append(float(pocet))
            maximum = max(maximum, float(pocet))
        rada = QHorizontalBarSeries()
        rada.append(sada)
        rada.hovered.connect(self._tooltip_sloupce)
        graf.addSeries(rada)
        osa_y = QBarCategoryAxis()
        osa_y.append(popisky)
        osa_y.setLabelsVisible(False)
        if self._sloupce_cele:
            osa_x = _osa_poctu(int(maximum))
        else:
            osa_x = QValueAxis()
            osa_x.setMin(0)
            osa_x.setMax(maximum * 1.15 if maximum > 0 else 1)
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        rada.attachAxis(osa_y)
        rada.attachAxis(osa_x)
        self._pripravit_rozmer_vodorovnych_kategorii(graf, popisky)
        self.setChart(graf)
        self._obarvit_vodorovne_sloupce()
        self._obarvit_nezjisteno_ve_sloupcich()
        self._pripojit_popisky_hodnot()
        self._pripojit_popisky_kategorii()

    def _vykreslit_svisle_sloupce(self) -> None:
        skupiny = self._skupiny
        if not skupiny:
            self._prazdny()
            return
        self._rezim = "sloupce_svisle"
        graf = self._pripravit()
        sada = QBarSet(self._nazev_sloupcu)
        sada.setColor(
            _barva_stavu(
                STAV_UPLNY_ZOBRAZENI if self._skupiny_uplne else STAV_NEUPLNY_ZOBRAZENI,
                _tmavy(self),
            )
        )
        popisky = []
        maximum = 0.0
        for nazev, pocet in skupiny:
            popisky.append(nazev)
            sada.append(float(pocet))
            maximum = max(maximum, float(pocet))
        rada = QBarSeries()
        rada.append(sada)
        rada.hovered.connect(self._tooltip_sloupce)
        graf.addSeries(rada)
        osa_x = QBarCategoryAxis()
        osa_x.append(popisky)
        osa_x.setLabelsVisible(False)
        if self._sloupce_cele:
            osa_y = _osa_poctu(int(maximum))
        else:
            osa_y = QValueAxis()
            osa_y.setMin(0)
            osa_y.setMax(maximum * 1.15 if maximum > 0 else 1)
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        rada.attachAxis(osa_x)
        rada.attachAxis(osa_y)
        self._pripravit_rozmer_svislych_kategorii(graf, popisky)
        self.setChart(graf)
        self._obarvit_nezjisteno_ve_svislych_sloupcich()
        self._pripojit_popisky_hodnot()
        self._pripojit_popisky_kategorii()

    def _obarvit_vodorovne_sloupce(self) -> None:
        if not self._barvy_sloupcu or len(self._barvy_sloupcu) != len(self._skupiny):
            return
        chart = self.chart()
        if chart is None:
            return
        sloupce = []
        for item in chart.childItems():
            self._najit_obdelniky_sloupcu(item, sloupce)
        if len(sloupce) < len(self._skupiny):
            return
        sloupce.sort(key=lambda item: item.rect().y(), reverse=True)
        barvy = tuple(reversed(self._barvy_sloupcu))
        for item, barva in zip(sloupce[: len(barvy)], barvy):
            item.setBrush(QBrush(QColor(barva)))

    def _najit_obdelniky_sloupcu(self, item, nalezene: list) -> None:
        deti = [
            dite
            for dite in item.childItems()
            if type(dite).__name__ == "QGraphicsRectItem" and dite.rect().height() > 8
        ]
        if len(deti) == len(self._skupiny):
            nalezene.extend(deti)
            return
        for dite in item.childItems():
            self._najit_obdelniky_sloupcu(dite, nalezene)

    def _obarvit_nezjisteno_ve_sloupcich(self) -> None:
        if not any(nazev == _NEZJISTENO for nazev, _pocet in self._skupiny):
            return
        chart = self.chart()
        if chart is None:
            return
        sloupce = []
        for item in chart.childItems():
            self._najit_obdelniky_sloupcu(item, sloupce)
        if len(sloupce) < len(self._skupiny):
            return
        sloupce.sort(key=lambda item: item.rect().y(), reverse=True)
        poradi = tuple(reversed(self._skupiny))
        for item, (nazev, _pocet) in zip(sloupce[: len(poradi)], poradi):
            if nazev == _NEZJISTENO:
                item.setBrush(QBrush(QColor(_BARVA_NEZJISTENO)))

    def _obarvit_nezjisteno_ve_svislych_sloupcich(self) -> None:
        if not any(nazev == _NEZJISTENO for nazev, _pocet in self._skupiny):
            return
        chart = self.chart()
        if chart is None:
            return
        sloupce = []
        for item in chart.childItems():
            self._najit_obdelniky_sloupcu(item, sloupce)
        if len(sloupce) < len(self._skupiny):
            return
        sloupce.sort(key=lambda item: item.rect().x())
        for item, (nazev, _pocet) in zip(sloupce[: len(self._skupiny)], self._skupiny):
            if nazev == _NEZJISTENO:
                item.setBrush(QBrush(QColor(_BARVA_NEZJISTENO)))

    def _vykreslit_kolac(self) -> None:
        skupiny = tuple((nazev, pocet) for nazev, pocet in self._kolac if pocet > 0)
        if not skupiny:
            self._prazdny()
            return
        self._rezim = "kolac"
        graf = self._pripravit()
        rada = QPieSeries()
        rada.setPieSize(0.75)
        rada.setHorizontalPosition(0.50)
        rada.setVerticalPosition(0.50)
        rada.setLabelsVisible(False)
        barva_poradi = 0
        vlastni_barvy = (
            self._barvy_kolace
            if self._barvy_kolace and len(self._barvy_kolace) == len(self._kolac)
            else ()
        )
        filtrovane_barvy = []
        if vlastni_barvy:
            filtrovane_barvy = [
                barva
                for (nazev, pocet), barva in zip(self._kolac, vlastni_barvy)
                if pocet > 0
            ]
        for index, (nazev, pocet) in enumerate(skupiny):
            vysec = rada.append(nazev, float(pocet))
            if filtrovane_barvy:
                vysec.setColor(QColor(filtrovane_barvy[index]))
            elif nazev == _NEZJISTENO:
                vysec.setColor(QColor(_BARVA_NEZJISTENO))
            else:
                vysec.setColor(QColor(_BARVY_RAD[barva_poradi % len(_BARVY_RAD)]))
                barva_poradi += 1
            vysec.hovered.connect(self._tooltip_kolace(nazev, pocet))
        graf.addSeries(rada)
        for vysec in rada.slices():
            vysec.setLabelVisible(False)
        self._pripravit_rozmer_kolace(graf, skupiny)
        self.setChart(graf)
        self._nastavit_legendu_kolace(rada, skupiny)
        self._pripojit_popisky_hodnot()

    def _nastavit_legendu_kolace(
        self,
        rada: QPieSeries,
        skupiny: tuple[tuple[str, int], ...],
    ) -> None:
        graf = self.chart()
        if graf is None:
            return
        for marker, (nazev, _pocet) in zip(graf.legend().markers(rada), skupiny):
            marker.setLabel(nazev)

    def _vykreslit_pareto(self) -> None:
        skupiny = self._pareto
        if not skupiny:
            self._prazdny()
            return
        self._rezim = "pareto"
        graf = self._pripravit()
        sada = QBarSet("Počet")
        sada.setColor(_barva_stavu(STAV_UPLNY_ZOBRAZENI, _tmavy(self)))
        popisky = list(kratke_popisky_pareto(tuple(nazev for nazev, _pocet in skupiny)))
        maximum = 0
        for _nazev, pocet in skupiny:
            sada.append(pocet)
            maximum = max(maximum, pocet)
        sloupce = QBarSeries()
        sloupce.append(sada)
        sloupce.hovered.connect(self._tooltip_pareto)
        graf.addSeries(sloupce)
        cara = QLineSeries()
        cara.setName("Kumulativní podíl")
        pero = QPen(QColor("#b45309"), _TLUSTKA_CARY)
        cara.setPen(pero)
        for index, hodnota in enumerate(self._pareto_kumulace):
            cara.append(float(index), float(hodnota))
        cara.hovered.connect(self._tooltip_kumulace)
        graf.addSeries(cara)
        osa_x = QBarCategoryAxis()
        osa_x.append(popisky)
        osa_x.setLabelsVisible(False)
        osa_y = _osa_poctu(maximum)
        osa_y.setTitleText("Počet")
        osa_podilu = QValueAxis()
        osa_podilu.setMin(0)
        osa_podilu.setMax(100)
        osa_podilu.setLabelFormat("%d")
        osa_podilu.setTitleText("%")
        osa_podilu.setTickCount(6)
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        graf.addAxis(osa_podilu, Qt.AlignmentFlag.AlignRight)
        sloupce.attachAxis(osa_x)
        sloupce.attachAxis(osa_y)
        cara.attachAxis(osa_x)
        cara.attachAxis(osa_podilu)
        self._pripravit_rozmer_svislych_kategorii(graf, popisky)
        self.setChart(graf)
        self._pripojit_popisky_hodnot()
        self._pripojit_popisky_kategorii()

    def _vykreslit_skupiny_rad(self) -> None:
        skupiny = self._skupiny_rad
        if not skupiny:
            self._prazdny()
            return
        self._rezim = "skupiny_rad"
        graf = self._pripravit()
        skupiny_grafu = _od_nejvyssi_nahore(skupiny)
        kategorie = [nazev for nazev, _rady in skupiny_grafu]
        soucty: dict[str, int] = {}
        for _nazev, rady in skupiny:
            for druha, pocet in rady:
                soucty[druha] = soucty.get(druha, 0) + pocet
        rady_nazvy = sorted(soucty, key=lambda nazev: (-soucty[nazev], nazev))
        maximum = 0
        rada = QHorizontalBarSeries()
        # Qt kreslí první řadu dole; nejvýznamnější má být nahoře a stejně v legendě.
        for druha in reversed(rady_nazvy):
            sada = QBarSet(druha)
            sada.setColor(QColor(_BARVY_RAD[rady_nazvy.index(druha) % len(_BARVY_RAD)]))
            for _nazev, rady in skupiny_grafu:
                pocet = next((hodnota for popisek, hodnota in rady if popisek == druha), 0)
                sada.append(pocet)
                maximum = max(maximum, pocet)
            rada.append(sada)
        rada.hovered.connect(self._tooltip_skupin)
        graf.addSeries(rada)
        graf.legend().setReverseMarkers(True)
        osa_y = QBarCategoryAxis()
        osa_y.append(kategorie)
        osa_y.setLabelsVisible(False)
        osa_x = _osa_poctu(maximum)
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        rada.attachAxis(osa_y)
        rada.attachAxis(osa_x)
        self._pripravit_rozmer_vodorovnych_kategorii(graf, kategorie)
        self.setChart(graf)
        self._pripojit_popisky_hodnot()
        self._pripojit_popisky_kategorii()

    def _tooltip_kolace(self, nazev: str, pocet: int):
        def ukazat(stav: bool) -> None:
            if not stav:
                hide_persistent_tooltip()
                return
            soucet = sum(hodnota for _popisek, hodnota in self._kolac if hodnota > 0)
            podil = (pocet * 100 / soucet) if soucet else 0
            show_persistent_tooltip(
                QCursor.pos(),
                wrap_tooltip_text(
                    f"{nazev}\nPracovní úrazy: {pocet}\nPodíl: {podil:.1f} %".replace(".", ",")
                ),
                self,
            )

        return ukazat

    def _tooltip_pareto(self, stav: bool, index: int, _sada: QBarSet) -> None:
        if not stav or index < 0 or index >= len(self._pareto):
            hide_persistent_tooltip()
            return
        nazev, pocet = self._pareto[index]
        kumulace = (
            _text_hodnoty(self._pareto_kumulace[index], False)
            if index < len(self._pareto_kumulace)
            else "údaj není dostupný"
        )
        show_persistent_tooltip(
            QCursor.pos(),
            wrap_tooltip_text(
                f"{nazev}\nPočet: {pocet}\nKumulativní podíl: {kumulace} %"
                + (
                    "\nKumulativní podíl vychází z celkového počtu zařazení."
                    if "počtu zařazení" in self._nadpis
                    else ""
                )
            ),
            self,
        )

    def _tooltip_kumulace(self, bod: QPointF, stav: bool) -> None:
        if not stav:
            hide_persistent_tooltip()
            return
        index = int(round(bod.x()))
        if index < 0 or index >= len(self._pareto):
            hide_persistent_tooltip()
            return
        nazev, _pocet = self._pareto[index]
        show_persistent_tooltip(
            QCursor.pos(),
            wrap_tooltip_text(
                f"{nazev}\nKumulativní podíl: {_text_hodnoty(bod.y(), False)} %"
                + (
                    "\nKumulativní podíl vychází z celkového počtu zařazení."
                    if "počtu zařazení" in self._nadpis
                    else ""
                )
            ),
            self,
        )

    def _tooltip_skupin(self, stav: bool, index: int, sada: QBarSet) -> None:
        if not stav or index < 0 or index >= len(self._skupiny_rad):
            hide_persistent_tooltip()
            return
        nazev, rady = _od_nejvyssi_nahore(self._skupiny_rad)[index]
        pocet = next((hodnota for popisek, hodnota in rady if popisek == sada.label()), 0)
        show_persistent_tooltip(
            QCursor.pos(),
            wrap_tooltip_text(f"{nazev}\n{sada.label()}: {pocet}"),
            self,
        )

    def _tooltip_bodu(self, bod: QPointF, stav: bool) -> None:
        if not stav:
            hide_persistent_tooltip()
            return
        index = int(round(bod.x()))
        if index < 0 or index >= len(self._body):
            hide_persistent_tooltip()
            return
        polozka = self._body[index]
        text = (
            f"{polozka.popisek}\n"
            f"{self._nazev_rady}: {_text_hodnoty(polozka.hodnota, self._cele)}\n"
            f"Stav: {_STAV_TEXT.get(polozka.stav, polozka.stav)}"
        )
        if polozka.hodnota is None:
            text += "\nChybějící údaj není nula."
        if polozka.doplnek:
            text += "\n" + polozka.doplnek
        show_persistent_tooltip(QCursor.pos(), wrap_tooltip_text(text), self)

    def _tooltip_cile(self, bod: QPointF, stav: bool) -> None:
        if not stav:
            hide_persistent_tooltip()
            return
        show_persistent_tooltip(
            QCursor.pos(),
            wrap_tooltip_text(f"Stanovený cíl: {_text_hodnoty(self._cil, False)}"),
            self,
        )

    def _tooltip_sloupce(self, stav: bool, index: int, _sada: QBarSet) -> None:
        if not stav or index < 0 or index >= len(self._skupiny):
            hide_persistent_tooltip()
            return
        poradi = self._skupiny if self._sloupce_svisle else _od_nejvyssi_nahore(self._skupiny)
        nazev, pocet = poradi[index]
        text = (
            f"{nazev}\n"
            f"{self._nazev_sloupcu}: {_text_hodnoty(pocet, self._sloupce_cele)}\n"
            f"Stav: {'Úplný' if self._skupiny_uplne else 'Neúplný'}"
        )
        show_persistent_tooltip(QCursor.pos(), wrap_tooltip_text(text), self)

    def _prepnout_hodnoty(self, zapnuto: bool) -> None:
        self._zobrazit_hodnoty = bool(zapnuto)
        if self._rezim == "cara":
            self._vykreslit_caru()
        elif self._rezim == "rady":
            self._vykreslit_rady()
        elif self._rezim == "sloupce":
            self._vykreslit_sloupce()
        elif self._rezim == "sloupce_svisle":
            self._vykreslit_svisle_sloupce()
        elif self._rezim == "kolac":
            self._vykreslit_kolac()
        elif self._rezim == "pareto":
            self._vykreslit_pareto()
        elif self._rezim == "skupiny_rad":
            self._vykreslit_skupiny_rad()
        else:
            self._obnovit_popisky_hodnot()

    def _umistit_prepinac_hodnot(self) -> None:
        if not hasattr(self, "_hodnoty_prepinac"):
            return
        self._hodnoty_prepinac.adjustSize()
        self._hodnoty_prepinac.move(
            max(4, self.width() - self._hodnoty_prepinac.width() - 8),
            4,
        )
        self._hodnoty_prepinac.raise_()

    def _pripojit_popisky_hodnot(self) -> None:
        chart = self.chart()
        self._popisky_hodnot = []
        self._odkazove_cary = []
        self._poznamka_kolace = None
        if chart is None:
            return
        self._obnovit_popisky_hodnot()
        self._obnovit_popisky_kategorii()

    def _barva_popisku_hodnot(self) -> QColor:
        if _tmavy(self):
            return QColor("#f3f4f6")
        return QColor("#111827")

    def _obnovit_popisky_hodnot(self, *_args) -> None:
        chart = self.chart()
        if chart is None:
            return
        for popisek in self._popisky_hodnot:
            if popisek.scene() is not None:
                popisek.scene().removeItem(popisek)
        self._popisky_hodnot = []
        for cara in self._odkazove_cary:
            if cara.scene() is not None:
                cara.scene().removeItem(cara)
        self._odkazove_cary = []
        if self._poznamka_kolace is not None and self._poznamka_kolace.scene() is not None:
            self._poznamka_kolace.scene().removeItem(self._poznamka_kolace)
        self._poznamka_kolace = None
        self._obnovit_poznamku_kolace()
        if self._rezim == "kolac":
            self._usadit_kolac()
            self._obnovit_legendu_kolace()
        if not self._zobrazit_hodnoty or self._rezim == "prazdny":
            return
        if self._rezim == "kolac":
            self._obnovit_popisky_kolace()
            return
        plot = chart.plotArea()
        if plot.width() <= 0 or plot.height() <= 0:
            return
        hranice = QRectF(chart.rect()).adjusted(4, 4, -4, -4)
        obsazene: list[QRectF] = []
        for text, kotva, posuny in self._kandidati_popisku_hodnot():
            umisteni = self._umistit_popisek(
                text,
                kotva,
                posuny,
                obsazene,
                hranice,
                posouvat=self._rezim != "pareto",
            )
            if umisteni is None:
                continue
            polozka = QGraphicsSimpleTextItem(text, chart)
            polozka.setFont(self._pismo_hodnot_grafu())
            polozka.setBrush(QBrush(self._barva_popisku_hodnot()))
            polozka.setPos(umisteni.topLeft())
            polozka.setZValue(10)
            self._popisky_hodnot.append(polozka)
            obsazene.append(umisteni)

    def _kandidati_popisku_hodnot(
        self,
    ) -> tuple[tuple[str, QPointF, tuple[tuple[float, float], ...]], ...]:
        chart = self.chart()
        if chart is None:
            return ()
        kandidati: list[tuple[str, QPointF, tuple[tuple[float, float], ...]]] = []
        if self._rezim == "cara":
            rada = next((series for series in chart.series() if isinstance(series, QLineSeries)), None)
            if rada is None:
                return ()
            for index, bod in enumerate(self._body):
                if bod.hodnota is None:
                    continue
                kotva = chart.mapToPosition(QPointF(float(index), float(bod.hodnota)), rada)
                kandidati.append(
                    (
                        _text_popisku_hodnoty(
                            bod.hodnota,
                            cele=self._cele,
                            dolni_hranice=bod.dolni_hranice,
                        ),
                        kotva,
                        self._posuny_popisku_spojnice(
                            _text_popisku_hodnoty(
                                bod.hodnota,
                                cele=self._cele,
                                dolni_hranice=bod.dolni_hranice,
                            )
                        ),
                    )
                )
            return tuple(kandidati)
        if self._rezim == "rady":
            rady = [series for series in chart.series() if isinstance(series, QLineSeries)]
            pouzite = 0
            for _nazev, body, _barva in self._rady:
                useky = _useky_dostupnych_bodu(body)
                for usek in useky:
                    if pouzite >= len(rady):
                        break
                    rada = rady[pouzite]
                    pouzite += 1
                    for index, bod in usek:
                        if bod.hodnota is None:
                            continue
                        kotva = chart.mapToPosition(
                            QPointF(float(index), float(bod.hodnota)),
                            rada,
                        )
                        kandidati.append(
                            (
                                _text_popisku_hodnoty(
                                    bod.hodnota,
                                    cele=self._cele,
                                    dolni_hranice=bod.dolni_hranice,
                                ),
                                kotva,
                                self._posuny_popisku_spojnice(
                                    _text_popisku_hodnoty(
                                        bod.hodnota,
                                        cele=self._cele,
                                        dolni_hranice=bod.dolni_hranice,
                                    )
                                ),
                            )
                        )
            return tuple(kandidati)
        if self._rezim in {"sloupce", "sloupce_svisle"}:
            rada = next(
                (
                    series
                    for series in chart.series()
                    if isinstance(series, (QHorizontalBarSeries, QBarSeries))
                ),
                None,
            )
            if rada is None:
                return ()
            poradi = self._skupiny if self._sloupce_svisle else _od_nejvyssi_nahore(self._skupiny)
            for index, (_nazev, pocet) in enumerate(poradi):
                if self._sloupce_svisle:
                    kotva = chart.mapToPosition(QPointF(float(index), float(pocet)), rada)
                    posuny = ((-12, -22), (-12, 6), (6, -22))
                else:
                    kotva = chart.mapToPosition(QPointF(float(pocet), float(index)), rada)
                    posuny = ((8, -10), (-42, -10), (8, 8))
                kandidati.append(
                    (
                        _text_popisku_hodnoty(
                            pocet,
                            cele=self._sloupce_cele,
                            dolni_hranice=not self._skupiny_uplne,
                        ),
                        kotva,
                        posuny,
                    )
                )
            return tuple(kandidati)
        if self._rezim == "pareto":
            sloupce = next((series for series in chart.series() if isinstance(series, QBarSeries)), None)
            cara = next((series for series in chart.series() if isinstance(series, QLineSeries)), None)
            if sloupce is not None:
                for index, (_nazev, pocet) in enumerate(self._pareto):
                    kotva = chart.mapToPosition(QPointF(float(index), float(pocet)), sloupce)
                    kandidati.append(
                        (
                            _text_popisku_hodnoty(pocet, cele=True),
                            kotva,
                            ((-12, -22), (-28, -22), (4, -22), (-12, -36), (-12, 8)),
                        )
                    )
            if cara is not None:
                for index, hodnota in enumerate(self._pareto_kumulace):
                    text = f"{_text_hodnoty(hodnota, False)} %"
                    kotva = chart.mapToPosition(QPointF(float(index), float(hodnota)), cara)
                    kandidati.append(
                        (
                            text,
                            kotva,
                            self._posuny_popisku_spojnice(text),
                        )
                    )
            return tuple(kandidati)
        if self._rezim == "skupiny_rad":
            rada = next(
                (series for series in chart.series() if isinstance(series, QHorizontalBarSeries)),
                None,
            )
            if rada is None:
                return ()
            skupiny_grafu = _od_nejvyssi_nahore(self._skupiny_rad)
            for sada in rada.barSets():
                for index, (_nazev, rady) in enumerate(skupiny_grafu):
                    pocet = next((hodnota for popisek, hodnota in rady if popisek == sada.label()), 0)
                    kotva = chart.mapToPosition(QPointF(float(pocet), float(index)), rada)
                    kandidati.append(
                        (
                            _text_popisku_hodnoty(pocet, cele=True),
                            kotva,
                            ((6, -8), (-28, -8)),
                        )
                    )
            return tuple(kandidati)
        return ()

    def _umistit_popisek(
        self,
        text: str,
        kotva: QPointF,
        posuny: tuple[tuple[float, float], ...],
        obsazene: list[QRectF],
        hranice: QRectF,
        *,
        posouvat: bool = True,
    ) -> QRectF | None:
        metriky = QFontMetrics(self._pismo_hodnot_grafu())
        sirka = max(12, metriky.horizontalAdvance(text) + 2)
        vyska = max(12, metriky.height())
        usecky = self._usecky_spojnic() if self._rezim in {"cara", "rady", "pareto"} else ()
        osy = self._oblasti_popisku_os()
        for dx, dy in posuny:
            rect = QRectF(kotva.x() + dx, kotva.y() + dy, sirka, vyska)
            if not hranice.contains(rect):
                if not posouvat:
                    continue
                posunuty = QRectF(rect)
                if posunuty.left() < hranice.left():
                    posunuty.moveLeft(hranice.left())
                if posunuty.right() > hranice.right():
                    posunuty.moveRight(hranice.right())
                if posunuty.top() < hranice.top():
                    posunuty.moveTop(hranice.top())
                if posunuty.bottom() > hranice.bottom():
                    posunuty.moveBottom(hranice.bottom())
                rect = posunuty
            if not hranice.contains(rect):
                continue
            if any(_obdelniky_koliduji(rect, jiny) for jiny in obsazene):
                continue
            if any(_obdelniky_koliduji(rect, osa) for osa in osy):
                continue
            if any(_usecka_protina_obdelnik(a, b, rect) for a, b in usecky):
                continue
            return rect
        return None

    def _posuny_popisku_spojnice(self, text: str) -> tuple[tuple[float, float], ...]:
        metriky = QFontMetrics(self._pismo_hodnot_grafu())
        sirka = max(12, metriky.horizontalAdvance(text) + 2)
        vyska = max(12, metriky.height())
        return (
            (-sirka / 2, -vyska - 10),
            (-sirka / 2, -vyska - 24),
            (-sirka / 2, -vyska - 38),
            (12, -vyska - 10),
            (-sirka - 12, -vyska - 10),
            (12, -vyska / 2),
            (-sirka - 12, -vyska / 2),
            (12, -vyska - 24),
            (-sirka - 12, -vyska - 24),
            (-sirka / 2, 10),
            (12, 10),
            (-sirka - 12, 10),
        )

    def _pismo_hodnot_grafu(self) -> QFont:
        return _pismo_hodnot(self.font(), self._velikost_pisma_hodnot)

    def nastavit_velikost_pisma_hodnot(self, velikost: int) -> None:
        self._velikost_pisma_hodnot = max(_VELIKOST_PISMA_HODNOT, int(velikost))

    def _oblasti_popisku_os(self) -> tuple[QRectF, ...]:
        chart = self.chart()
        if chart is None:
            return ()
        plot = chart.plotArea()
        rect = QRectF(chart.rect())
        oblasti: list[QRectF] = []
        if plot.left() - rect.left() > 2:
            oblasti.append(QRectF(rect.left(), rect.top(), plot.left() - rect.left(), rect.height()))
        if rect.right() - plot.right() > 2:
            oblasti.append(QRectF(plot.right(), rect.top(), rect.right() - plot.right(), rect.height()))
        if rect.bottom() - plot.bottom() > 2:
            oblasti.append(
                QRectF(rect.left(), plot.bottom(), rect.width(), rect.bottom() - plot.bottom())
            )
        if plot.top() - rect.top() > 2:
            oblasti.append(QRectF(rect.left(), rect.top(), rect.width(), plot.top() - rect.top()))
        return tuple(oblasti)

    def _usecky_spojnic(self) -> tuple[tuple[QPointF, QPointF], ...]:
        chart = self.chart()
        if chart is None:
            return ()
        usecky: list[tuple[QPointF, QPointF]] = []
        for rada in chart.series():
            if not isinstance(rada, QLineSeries) or rada.count() < 2:
                continue
            body = [
                chart.mapToPosition(QPointF(rada.at(index).x(), rada.at(index).y()), rada)
                for index in range(rada.count())
            ]
            usecky.extend(zip(body, body[1:]))
        return tuple(usecky)

    def pixmap_bez_ovladani(self):
        """Snímek grafu bez přepínače Hodnoty. Určeno pro export a schránku."""
        viditelny = self._hodnoty_prepinac.isVisible()
        self._hodnoty_prepinac.hide()
        try:
            QApplication.processEvents()
            return self.grab()
        finally:
            if viditelny:
                self._hodnoty_prepinac.show()
                self._umistit_prepinac_hodnot()

    def _obnovit_poznamku_kolace(self) -> None:
        if self._rezim != "kolac" or self._kolac_uplne:
            return
        chart = self.chart()
        if chart is None:
            return
        polozka = QGraphicsTextItem(_POZNAMKA_NEUPLNY_KOLAC, chart)
        pismo = QFont(self.font())
        pismo.setPointSize(9)
        polozka.setFont(pismo)
        polozka.setDefaultTextColor(self._barva_popisku_hodnot())
        polozka.setTextWidth(max(80, chart.rect().width() - 16))
        polozka.setPos(8, 22 if chart.title() else 4)
        polozka.setZValue(11)
        self._poznamka_kolace = polozka

    def _obnovit_popisky_kolace(self) -> None:
        chart = self.chart()
        if chart is None:
            return
        rada = next((series for series in chart.series() if isinstance(series, QPieSeries)), None)
        if rada is None:
            return
        plot = chart.plotArea()
        if plot.width() <= 0 or plot.height() <= 0:
            return
        skupiny = tuple((nazev, pocet) for nazev, pocet in self._kolac if pocet > 0)
        if len(skupiny) != len(rada.slices()):
            return
        stred, polomer = self._stred_a_polomer_kolace(chart, rada)
        hranice = self._hranice_popisku_kolace(chart)
        obsazene: list[QRectF] = []
        metriky = QFontMetrics(self._pismo_hodnot_grafu())
        polozky = []
        for vysec, (_nazev, pocet) in zip(rada.slices(), skupiny):
            podil = vysec.percentage() * 100
            text = (
                f"{_text_popisku_hodnoty(pocet, cele=True, dolni_hranice=not self._kolac_uplne)}"
                f" ({_text_podilu(podil)})"
            )
            sirka = max(12, metriky.horizontalAdvance(text) + 2)
            vyska = max(12, metriky.height())
            uhel = math.radians(vysec.startAngle() + vysec.angleSpan() / 2 - 90)
            rozpeti = math.radians(max(vysec.angleSpan(), 0.1))
            tetiva = 2 * polomer * math.sin(min(rozpeti, math.pi) / 2)
            mala = podil < _PRAH_MALE_VYSECE or sirka > tetiva * 0.72
            polozky.append((mala, text, sirka, vyska, uhel, podil, vysec.color()))
        for mala, text, sirka, vyska, uhel, _podil, barva_vysece in sorted(
            polozky, key=lambda item: (not item[0], item[5])
        ):
            if mala:
                umisteni = self._umistit_popisek_male_vysece(
                    stred, polomer, uhel, sirka, vyska, obsazene, hranice
                )
                if umisteni is None:
                    continue
                rect, vnitrni = umisteni
                cil = self._nejblizsi_bod_obdelniku(vnitrni, rect)
                cara = QGraphicsLineItem(vnitrni.x(), vnitrni.y(), cil.x(), cil.y(), chart)
                cara.setPen(QPen(self._barva_popisku_hodnot(), 1))
                cara.setZValue(9)
                self._odkazove_cary.append(cara)
            else:
                kotva = QPointF(
                    stred.x() + math.cos(uhel) * polomer * 0.55,
                    stred.y() + math.sin(uhel) * polomer * 0.55,
                )
                rect = QRectF(kotva.x() - sirka / 2, kotva.y() - vyska / 2, sirka, vyska)
                if any(_obdelniky_koliduji(rect, jiny) for jiny in obsazene):
                    umisteni = self._umistit_popisek_male_vysece(
                        stred, polomer, uhel, sirka, vyska, obsazene, hranice
                    )
                    if umisteni is None:
                        continue
                    rect, vnitrni = umisteni
                    cil = self._nejblizsi_bod_obdelniku(vnitrni, rect)
                    cara = QGraphicsLineItem(
                        vnitrni.x(), vnitrni.y(), cil.x(), cil.y(), chart
                    )
                    cara.setPen(QPen(self._barva_popisku_hodnot(), 1))
                    cara.setZValue(9)
                    self._odkazove_cary.append(cara)
                    mala = True
            polozka = QGraphicsSimpleTextItem(text, chart)
            polozka.setFont(self._pismo_hodnot_grafu())
            polozka.setBrush(QBrush(self._barva_popisku_vysece(barva_vysece, mala)))
            polozka.setPos(rect.topLeft())
            polozka.setZValue(10)
            self._popisky_hodnot.append(polozka)
            obsazene.append(rect)

    def _umistit_popisek_male_vysece(
        self,
        stred: QPointF,
        polomer: float,
        uhel: float,
        sirka: float,
        vyska: float,
        obsazene: list[QRectF],
        hranice: QRectF,
    ) -> tuple[QRectF, QPointF] | None:
        vnitrni = QPointF(
            stred.x() + math.cos(uhel) * polomer,
            stred.y() + math.sin(uhel) * polomer,
        )
        for vzdalenost in (16, 26, 38, 50):
            for posun in (0.0, -0.18, 0.18, -0.32, 0.32):
                smer = uhel + posun
                kotva = QPointF(
                    stred.x() + math.cos(smer) * (polomer + vzdalenost),
                    stred.y() + math.sin(smer) * (polomer + vzdalenost),
                )
                dx = 4 if math.cos(smer) >= 0 else -sirka - 4
                rect = QRectF(kotva.x() + dx, kotva.y() - vyska / 2, sirka, vyska)
                if rect.left() < hranice.left():
                    rect.moveLeft(hranice.left())
                if rect.right() > hranice.right():
                    rect.moveRight(hranice.right())
                if rect.top() < hranice.top():
                    rect.moveTop(hranice.top())
                if rect.bottom() > hranice.bottom():
                    rect.moveBottom(hranice.bottom())
                if not hranice.contains(rect):
                    continue
                if any(_obdelniky_koliduji(rect, jiny) for jiny in obsazene):
                    continue
                if rect.intersects(
                    QRectF(
                        stred.x() - polomer,
                        stred.y() - polomer,
                        polomer * 2,
                        polomer * 2,
                    ).adjusted(4, 4, -4, -4)
                ):
                    continue
                return rect, vnitrni
        return None

    @staticmethod
    def _nejblizsi_bod_obdelniku(bod: QPointF, rect: QRectF) -> QPointF:
        return QPointF(
            min(max(bod.x(), rect.left()), rect.right()),
            min(max(bod.y(), rect.top()), rect.bottom()),
        )

    def _barva_popisku_vysece(self, barva: QColor, mala: bool) -> QColor:
        if mala:
            return self._barva_popisku_hodnot()
        if barva.lightness() < 160:
            return QColor("#ffffff")
        return QColor("#111827")

    def _zdroj_maximalizace(self) -> QWidget:
        rodic = self.parentWidget()
        while rodic is not None:
            if isinstance(rodic, GrafPrehledu):
                return rodic
            rodic = rodic.parentWidget()
        return self

    def _rozvrh_vodorovnych_kategorii(
        self,
        popisky: list[str] | tuple[str, ...],
    ) -> tuple[int, int, tuple[tuple[str, ...], ...]]:
        metriky = QFontMetrics(self._pismo_popisku_kategorii())
        max_sirka = self._max_sirka_popisku_kategorie()
        zalomene = tuple(
            _zalomit_popisek(text, metriky, max_sirka) for text in popisky
        )
        sirka = 48
        vyska_radku = _MIN_VYSKA_RADKU_KATEGORIE
        for radky in zalomene:
            sirka = max(sirka, max(metriky.horizontalAdvance(radek) for radek in radky) + 16)
            vyska_radku = max(vyska_radku, len(radky) * metriky.height() + 8)
        return sirka, vyska_radku, zalomene

    def _pripravit_rozmer_vodorovnych_kategorii(
        self,
        graf: QChart,
        popisky: list[str] | tuple[str, ...],
    ) -> None:
        sirka, vyska_radku, _zalomene = self._rozvrh_vodorovnych_kategorii(popisky)
        graf.setMargins(QMargins(sirka + 8, 12, 16, 28))
        graf.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        self._nastavit_minimum_pohledu(0, max(180, 78 + vyska_radku * max(len(popisky), 1)))

    def _pripravit_rozmer_svislych_kategorii(
        self,
        graf: QChart,
        popisky: list[str] | tuple[str, ...],
    ) -> None:
        # Legenda je nahoře, aby spodní pás zůstal jen popiskům osy X.
        graf.legend().setAlignment(Qt.AlignmentFlag.AlignTop)
        metriky = QFontMetrics(self._pismo_popisku_kategorii())
        nejdelsi = max((metriky.horizontalAdvance(text) for text in popisky), default=40)
        slot = self._sirka_pro_svisle_popisky() / max(len(popisky), 1)
        vodorovne = bool(popisky) and (
            self._rezim == "pareto" or nejdelsi + 12 <= slot
        )
        self._svisle_popisky_vodorovne = vodorovne
        if vodorovne:
            dole = metriky.height() + 18
            self._nastavit_minimum_pohledu(0, 0)
        else:
            dole = max(metriky.height() + 18, nejdelsi + 16)
            krok = max(36, metriky.height() + 12)
            self._nastavit_minimum_pohledu(
                max(320, 72 + krok * max(len(popisky), 1)),
                max(260, dole + 210),
            )
        vlevo = 52 if self._rezim == "pareto" else 16
        vpravo = 64 if self._rezim == "pareto" else 36
        nahore = 22 if self._rezim == "pareto" else 8
        graf.setMargins(QMargins(vlevo, nahore, vpravo, dole))

    def _pismo_popisku_kategorii(self) -> QFont:
        return _pismo_kategorii(self.font(), self._velikost_pisma_kategorii)

    def _max_sirka_popisku_kategorie(self) -> int:
        return max(
            _MAX_SIRKA_POPISKU_KATEGORIE,
            int(_MAX_SIRKA_POPISKU_KATEGORIE * self._velikost_pisma_kategorii / _VELIKOST_PISMA_KATEGORII),
        )

    def nastavit_velikost_pisma_kategorii(self, velikost: int) -> None:
        self._velikost_pisma_kategorii = max(_VELIKOST_PISMA_KATEGORII, int(velikost))
        self._obnovit_kategorie_po_exportu()

    def _obnovit_kategorie_po_exportu(self) -> None:
        chart = self.chart()
        if chart is None:
            return
        if self._rezim == "kolac":
            self._pripravit_rozmer_kolace(chart, self._skupiny_kolace())
            self._obnovit_popisky_hodnot()
            return
        if self._rezim not in {"sloupce", "sloupce_svisle", "pareto", "skupiny_rad"}:
            return
        for osa in chart.axes():
            if isinstance(osa, QBarCategoryAxis):
                osa.setLabelsVisible(False)
        if self._rezim in {"sloupce", "skupiny_rad"}:
            if self._rezim == "skupiny_rad":
                popisky = [nazev for nazev, _rady in _od_nejvyssi_nahore(self._skupiny_rad)]
            else:
                popisky = [nazev for nazev, _hodnota in _od_nejvyssi_nahore(self._skupiny)]
            self._pripravit_rozmer_vodorovnych_kategorii(chart, popisky)
        else:
            popisky = (
                list(kratke_popisky_pareto(tuple(nazev for nazev, _hodnota in self._pareto)))
                if self._rezim == "pareto"
                else [nazev for nazev, _hodnota in self._skupiny]
            )
            self._pripravit_rozmer_svislych_kategorii(chart, popisky)
        self._obnovit_popisky_kategorii()

    def _pripojit_popisky_kategorii(self) -> None:
        chart = self.chart()
        self._popisky_kategorii = []
        if chart is None:
            return
        self._obnovit_popisky_kategorii()

    def _obnovit_popisky_kategorii(self, *_args) -> None:
        if self._obnova_kategorii:
            return
        chart = self.chart()
        if chart is None:
            return
        self._obnova_kategorii = True
        try:
            for popisek in self._popisky_kategorii:
                try:
                    if popisek.scene() is not None:
                        popisek.scene().removeItem(popisek)
                except RuntimeError:
                    pass
            self._popisky_kategorii = []
            if self._rezim not in {"sloupce", "sloupce_svisle", "pareto", "skupiny_rad"}:
                return
            plot = chart.plotArea()
            if plot.width() <= 0 or plot.height() <= 0:
                return
            if self._rezim in {"sloupce", "skupiny_rad"}:
                self._nakreslit_vodorovne_popisky_kategorii(chart, plot)
                return
            self._nakreslit_svisle_popisky_kategorii(chart, plot)
        finally:
            self._obnova_kategorii = False

    def _nakreslit_vodorovne_popisky_kategorii(self, chart: QChart, plot: QRectF) -> None:
        rada = next(
            (
                series
                for series in chart.series()
                if isinstance(series, QHorizontalBarSeries)
            ),
            None,
        )
        osa = next(
            (osa for osa in chart.axes() if isinstance(osa, QBarCategoryAxis)),
            None,
        )
        if rada is None or osa is None:
            return
        popisky = list(osa.categories())
        sirka, _vyska_radku, zalomene = self._rozvrh_vodorovnych_kategorii(popisky)
        pismo = self._pismo_popisku_kategorii()
        for index, radky in enumerate(zalomene):
            kotva = chart.mapToPosition(QPointF(0.0, float(index)), rada)
            polozka = QGraphicsTextItem("\n".join(radky), chart)
            polozka.setFont(pismo)
            polozka.setDefaultTextColor(self._barva_popisku_hodnot())
            polozka.setTextWidth(sirka)
            vyska = polozka.boundingRect().height()
            polozka.setPos(max(4.0, plot.left() - sirka - 6), kotva.y() - vyska / 2)
            polozka.setZValue(8)
            self._popisky_kategorii.append(polozka)

    def _nakreslit_svisle_popisky_kategorii(self, chart: QChart, plot: QRectF) -> None:
        rada = next(
            (
                series
                for series in chart.series()
                if isinstance(series, QBarSeries)
            ),
            None,
        )
        osa = next(
            (
                osa
                for osa in chart.axes()
                if isinstance(osa, QBarCategoryAxis)
                and osa.orientation() == Qt.Orientation.Horizontal
            ),
            None,
        )
        if rada is None or osa is None:
            return
        pismo = self._pismo_popisku_kategorii()
        for index, text in enumerate(osa.categories()):
            kotva = chart.mapToPosition(QPointF(float(index), 0.0), rada)
            polozka = QGraphicsTextItem(text, chart)
            polozka.setFont(pismo)
            polozka.setDefaultTextColor(self._barva_popisku_hodnot())
            polozka.setTextWidth(-1)
            sirka_textu = polozka.boundingRect().width()
            vyska_textu = polozka.boundingRect().height()
            polozka.setTransformOriginPoint(0, 0)
            if self._svisle_popisky_vodorovne or self._rezim == "pareto":
                polozka.setRotation(0)
                polozka.setPos(kotva.x() - sirka_textu / 2, plot.bottom() + 4)
            else:
                polozka.setRotation(-90)
                polozka.setPos(kotva.x() + vyska_textu / 2, plot.bottom() + sirka_textu + 6)
            polozka.setZValue(8)
            self._popisky_kategorii.append(polozka)

    def _sirka_viewportu_grafu(self) -> int:
        rodic = self._zdroj_maximalizace()
        if isinstance(rodic, GrafPrehledu) and rodic is not self:
            if rodic._export:
                return max(rodic.width(), self.width(), 1)
            sirka = rodic._scroll.viewport().width()
            if sirka > 40:
                return sirka
        return max(self.width(), 320)

    def _vyska_viewportu_grafu(self) -> int:
        rodic = self._zdroj_maximalizace()
        if isinstance(rodic, GrafPrehledu) and rodic is not self:
            if rodic._export:
                return max(rodic.height(), self.height(), 1)
            vyska = rodic._scroll.viewport().height()
            if vyska > 40:
                return vyska
        return max(self.height(), 240)

    def _sirka_pro_svisle_popisky(self) -> float:
        """Šířka plochy, do které se mají vejít celé vodorovné popisky."""
        return max(40.0, float(self._sirka_viewportu_grafu() - 96))

    def _nastavit_minimum_pohledu(self, sirka: int, vyska: int) -> None:
        sirka = max(0, int(sirka))
        vyska = max(0, int(vyska))
        if self.minimumWidth() == sirka and self.minimumHeight() == vyska:
            return
        self.setMinimumWidth(sirka)
        self.setMinimumHeight(vyska)
        self._pozadat_o_novy_rozmer()

    def _pozadat_o_novy_rozmer(self) -> None:
        rodic = self._zdroj_maximalizace()
        if not isinstance(rodic, GrafPrehledu) or rodic is self or self._zadost_rozmeru:
            return
        self._zadost_rozmeru = True
        QTimer.singleShot(0, self, self._dokoncit_zadost_rozmeru)

    def _dokoncit_zadost_rozmeru(self) -> None:
        self._zadost_rozmeru = False
        rodic = self._zdroj_maximalizace()
        if isinstance(rodic, GrafPrehledu) and rodic is not self:
            rodic._synchronizovat_pohled()

    def _skupiny_kolace(self) -> tuple[tuple[str, int], ...]:
        return tuple((nazev, pocet) for nazev, pocet in self._kolac if pocet > 0)

    def _rozvrh_legendy_kolace(
        self,
        skupiny: tuple[tuple[str, int], ...],
        sirka: int,
        pismo: QFont,
    ) -> tuple[int, int]:
        metriky = QFontMetrics(pismo)
        vyska = max(16, metriky.height())
        dostupna = max(80, sirka - 16)
        radky = 1
        x = 0
        for nazev, _pocet in skupiny:
            polozka = metriky.horizontalAdvance(nazev) + 36
            if x > 0 and x + polozka > dostupna:
                radky += 1
                x = polozka + 8
            else:
                x += polozka + 8
        return radky, vyska

    def _pripravit_rozmer_kolace(
        self,
        graf: QChart,
        skupiny: tuple[tuple[str, int], ...],
    ) -> None:
        sirka = max(self._sirka_viewportu_grafu(), 280)
        radky, vyska_radku = self._rozvrh_legendy_kolace(skupiny, sirka, graf.legend().font())
        self._vlastni_legenda_kolace = radky > 1
        graf.legend().setVisible(not self._vlastni_legenda_kolace)
        graf.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        if self._vlastni_legenda_kolace:
            vyska_legendy = radky * (vyska_radku + 6) + 10
        else:
            vyska_legendy = vyska_radku + 14
        nahore = 40 if not self._kolac_uplne else 10
        halo = 28
        dole = vyska_legendy if self._vlastni_legenda_kolace else 8
        graf.setMargins(QMargins(halo, nahore, halo, dole))
        potreba = 48 + nahore + 150 + halo + vyska_legendy
        if self._vlastni_legenda_kolace and potreba > self._vyska_viewportu_grafu():
            nejdelsi = max(
                (QFontMetrics(graf.legend().font()).horizontalAdvance(nazev) + 48 for nazev, _pocet in skupiny),
                default=0,
            )
            min_sirka = nejdelsi if nejdelsi > sirka - 8 else 0
            self._nastavit_minimum_pohledu(min_sirka, potreba)
        else:
            self._nastavit_minimum_pohledu(0, 0)

    def _usadit_kolac(self) -> None:
        """Přizpůsobí průměr koláče ploše a posune ho nahoru, je-li plocha vysoká."""
        if self._rezim != "kolac" or self._usazuji_kolac:
            return
        chart = self.chart()
        if chart is None:
            return
        rada = next((series for series in chart.series() if isinstance(series, QPieSeries)), None)
        if rada is None:
            return
        plot = chart.plotArea()
        if plot.width() <= 1 or plot.height() <= 1:
            return
        self._usazuji_kolac = True
        try:
            halo = 32.0
            mensi = min(plot.width(), plot.height())
            pie = (mensi - 2 * halo) / mensi
            pie = max(0.62, min(0.94, pie))
            prumer = mensi * pie
            polomer = prumer / 2
            if plot.height() > plot.width() + 24:
                stred = min(plot.height() - polomer, polomer + 8)
                vert = stred / plot.height()
            else:
                vert = 0.5
            if abs(rada.pieSize() - pie) > 0.01:
                rada.setPieSize(pie)
            if abs(rada.verticalPosition() - vert) > 0.01:
                rada.setVerticalPosition(vert)
            if abs(rada.horizontalPosition() - 0.5) > 0.01:
                rada.setHorizontalPosition(0.5)
        finally:
            self._usazuji_kolac = False

    def _stred_a_polomer_kolace(self, chart: QChart, rada: QPieSeries) -> tuple[QPointF, float]:
        plot = chart.plotArea()
        stred = QPointF(
            plot.left() + plot.width() * rada.horizontalPosition(),
            plot.top() + plot.height() * rada.verticalPosition(),
        )
        polomer = min(plot.width(), plot.height()) * rada.pieSize() / 2
        return stred, polomer

    def _hranice_popisku_kolace(self, chart: QChart) -> QRectF:
        hranice = QRectF(chart.rect()).adjusted(6, 6, -6, -6)
        plot = chart.plotArea()
        legenda = chart.legend()
        if legenda.isVisible() and legenda.geometry().height() > 0:
            geo = legenda.geometry()
            if geo.top() >= plot.center().y():
                hranice.setBottom(min(hranice.bottom(), geo.top() - 4))
        elif self._vlastni_legenda_kolace and plot.height() > 0:
            hranice.setBottom(min(hranice.bottom(), plot.bottom() - 2))
        return hranice

    def _obnovit_legendu_kolace(self) -> None:
        for polozka in self._legenda_kolace:
            try:
                if polozka.scene() is not None:
                    polozka.scene().removeItem(polozka)
            except RuntimeError:
                pass
        self._legenda_kolace = []
        if self._rezim != "kolac" or not self._vlastni_legenda_kolace:
            return
        chart = self.chart()
        if chart is None:
            return
        rada = next((series for series in chart.series() if isinstance(series, QPieSeries)), None)
        skupiny = self._skupiny_kolace()
        if rada is None or len(skupiny) != len(rada.slices()):
            return
        plot = chart.plotArea()
        if plot.width() <= 0:
            return
        pismo = chart.legend().font()
        metriky = QFontMetrics(pismo)
        vyska = max(16, metriky.height())
        x = 12.0
        y = plot.bottom() + 8
        prava = chart.rect().right() - 8
        for (nazev, _pocet), vysec in zip(skupiny, rada.slices()):
            sirka = metriky.horizontalAdvance(nazev) + 36
            if x > 12 and x + sirka > prava:
                x = 12.0
                y += vyska + 6
            ctverecek = QGraphicsRectItem(0, 0, 10, 10, chart)
            ctverecek.setBrush(QBrush(vysec.color()))
            ctverecek.setPen(QPen(Qt.PenStyle.NoPen))
            ctverecek.setPos(x, y + max(0, (vyska - 10) / 2))
            ctverecek.setZValue(8)
            text = QGraphicsSimpleTextItem(nazev, chart)
            text.setFont(pismo)
            text.setBrush(QBrush(self._barva_popisku_hodnot()))
            text.setPos(x + 16, y)
            text.setZValue(8)
            self._legenda_kolace.extend((ctverecek, text))
            x += sirka + 8


class GrafPrehledu(QWidget):
    """Společný graf s posuvem při velkém počtu kategorií."""

    def __init__(self, nadpis: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pohled = _PohledGrafuPrehledu(nadpis)
        self._pohled._hodnoty_prepinac.hide()
        self._hodnoty_prepinac = QCheckBox("Hodnoty", self)
        self._hodnoty_prepinac.setChecked(True)
        self._hodnoty_prepinac.setToolTip("Zobrazit hodnoty v grafu")
        self._hodnoty_prepinac.toggled.connect(
            lambda zapnuto, graf=self: graf._prepnout_hodnoty(zapnuto)
        )
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(False)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setWidget(self._pohled)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._scroll)
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._export = False
        self._maximalizace = False
        self._sync_pohledu = False

    def __getattr__(self, name: str):
        pohled = self.__dict__.get("_pohled")
        if pohled is not None and (
            name.startswith("_") or name in {"mapFromScene", "mapToScene"}
        ):
            return getattr(pohled, name)
        raise AttributeError(name)

    def __setattr__(self, name: str, value) -> None:
        pohled = self.__dict__.get("_pohled")
        if (
            pohled is not None
            and name.startswith("_")
            and name not in {"_pohled", "_hodnoty_prepinac", "_scroll", "_export"}
            and hasattr(pohled, name)
        ):
            setattr(pohled, name, value)
            return
        super().__setattr__(name, value)

    def chart(self):
        return self._pohled.chart()

    def scene(self):
        return self._pohled.scene()

    def nastavit_kontext(self, **kwargs) -> None:
        self._pohled.nastavit_kontext(**kwargs)

    def nastavit_caru(self, *args, **kwargs) -> None:
        self._pohled.nastavit_caru(*args, **kwargs)
        self._obnovit_rozmer()

    def nastavit_rady(self, *args, **kwargs) -> None:
        self._pohled.nastavit_rady(*args, **kwargs)
        self._obnovit_rozmer()

    def nastavit_sloupce(self, *args, **kwargs) -> None:
        self._pohled.nastavit_sloupce(*args, **kwargs)
        self._obnovit_rozmer()

    def nastavit_svisle_sloupce(self, *args, **kwargs) -> None:
        self._pohled.nastavit_svisle_sloupce(*args, **kwargs)
        self._obnovit_rozmer()

    def nastavit_kolac(self, *args, **kwargs) -> None:
        self._pohled.nastavit_kolac(*args, **kwargs)
        self._obnovit_rozmer()

    def nastavit_pareto(self, *args, **kwargs) -> None:
        self._pohled.nastavit_pareto(*args, **kwargs)
        self._obnovit_rozmer()

    def nastavit_skupiny_rad(self, *args, **kwargs) -> None:
        self._pohled.nastavit_skupiny_rad(*args, **kwargs)
        self._obnovit_rozmer()

    def nastavit_velikost_pisma_hodnot(self, velikost: int) -> None:
        self._pohled.nastavit_velikost_pisma_hodnot(velikost)

    def nastavit_velikost_pisma_kategorii(self, velikost: int) -> None:
        self._pohled.nastavit_velikost_pisma_kategorii(velikost)

    def pripravit_pro_maximalizaci(self) -> None:
        """Vyplní maximalizované okno a posouvá obsah grafu uvnitř plochy."""
        self._maximalizace = True
        self.setMinimumSize(0, 180)
        self.setMaximumSize(16777215, 16777215)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._obnovit_rozmer()

    def pripravit_pro_export(self) -> None:
        self._export = True
        self._pohled.pripravit_pro_export()
        self._hodnoty_prepinac.hide()
        self._scroll.setWidgetResizable(False)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def pripravit_rozmer_exportu(self, sirka: int, vyska: int) -> None:
        """Nastaví celý graf na rozměr exportu bez ořezu posuvem."""
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.resize(sirka, vyska)
        self._scroll.setWidgetResizable(False)
        self._pohled.setMinimumSize(0, 0)
        self._pohled._obnovit_kategorie_po_exportu()
        sirka = max(sirka, self._pohled.minimumWidth(), 1)
        vyska = max(vyska, self._pohled.minimumHeight(), 1)
        self.resize(sirka, vyska)
        self._pohled.resize(sirka, vyska)
        self._pohled._obnovit_kategorie_po_exportu()
        QApplication.processEvents()

    def vytvorit_kopii(self, parent: QWidget | None = None) -> GrafPrehledu:
        kopie = GrafPrehledu(self._pohled._nadpis, parent)
        kopie._pohled._otevirat_okno = False
        kopie._pohled.setCursor(Qt.CursorShape.ArrowCursor)
        kopie.nastavit_kontext(
            zacatek=self._pohled._zacatek,
            konec=self._pohled._konec,
            rozhodny_den=self._pohled._rozhodny_den,
            profil=self._pohled._profil,
        ) if self._pohled._zacatek is not None else None
        kopie._pohled._zacatek = self._pohled._zacatek
        kopie._pohled._konec = self._pohled._konec
        kopie._pohled._rozhodny_den = self._pohled._rozhodny_den
        kopie._pohled._profil = self._pohled._profil
        kopie._pohled._zkracovat_popisky = self._pohled._zkracovat_popisky
        kopie._pohled._vsechny_popisky = self._pohled._vsechny_popisky
        kopie._pohled._zobrazit_hodnoty = self._pohled._zobrazit_hodnoty
        kopie._pohled._velikost_pisma_hodnot = self._pohled._velikost_pisma_hodnot
        kopie._pohled._velikost_pisma_kategorii = self._pohled._velikost_pisma_kategorii
        kopie._hodnoty_prepinac.blockSignals(True)
        kopie._hodnoty_prepinac.setChecked(self._pohled._zobrazit_hodnoty)
        kopie._hodnoty_prepinac.blockSignals(False)
        kopie._pohled._hodnoty_prepinac.blockSignals(True)
        kopie._pohled._hodnoty_prepinac.setChecked(self._pohled._zobrazit_hodnoty)
        kopie._pohled._hodnoty_prepinac.blockSignals(False)
        kopie._pohled._kolac_uplne = self._pohled._kolac_uplne
        zdroj = self._pohled
        if zdroj._rezim == "rady" and zdroj._rady:
            kopie.nastavit_rady(
                zdroj._rady,
                popisky_osy=zdroj._popisky_osy,
                cil=zdroj._cil,
                cele=zdroj._cele,
            )
        elif zdroj._body:
            kopie.nastavit_caru(
                zdroj._body,
                nazev=zdroj._nazev_rady,
                cil=zdroj._cil,
                cele=zdroj._cele,
                popisky_osy=zdroj._popisky_osy or None,
                zkracovat_popisky=zdroj._zkracovat_popisky,
            )
        elif zdroj._rezim == "kolac" and zdroj._kolac:
            kopie.nastavit_kolac(
                zdroj._kolac,
                barvy=zdroj._barvy_kolace or None,
                uplne=zdroj._kolac_uplne,
            )
        elif zdroj._rezim == "pareto" and zdroj._pareto:
            kopie.nastavit_pareto(zdroj._pareto, zdroj._pareto_kumulace)
        elif zdroj._rezim == "skupiny_rad" and zdroj._skupiny_rad:
            kopie.nastavit_skupiny_rad(zdroj._skupiny_rad)
        elif zdroj._skupiny and zdroj._sloupce_svisle:
            kopie.nastavit_svisle_sloupce(
                zdroj._skupiny,
                uplne=zdroj._skupiny_uplne,
                nazev_rady=zdroj._nazev_sloupcu,
                cele=zdroj._sloupce_cele,
            )
        elif zdroj._skupiny:
            kopie.nastavit_sloupce(
                zdroj._skupiny,
                uplne=zdroj._skupiny_uplne,
                nazev_rady=zdroj._nazev_sloupcu,
                barvy=zdroj._barvy_sloupcu or None,
                sestupne=zdroj._sloupce_sestupne,
                cele=zdroj._sloupce_cele,
            )
        return kopie

    def pixmap_bez_ovladani(self):
        """Snímek celého grafu bez přepínače Hodnoty a bez ořezu posuvem."""
        viditelny = self._hodnoty_prepinac.isVisible()
        self._hodnoty_prepinac.hide()
        self._synchronizovat_pohled()
        QApplication.processEvents()
        try:
            pohled = self._scroll.viewport()
            if (
                self._pohled.width() <= pohled.width() + 1
                and self._pohled.height() <= pohled.height() + 1
            ):
                return QWidget.grab(self)
            return self._pohled.grab()
        finally:
            if viditelny and not self._export:
                self._hodnoty_prepinac.show()
                self._umistit_prepinac_hodnot()

    def grab(self, rectangle=None):  # noqa: N802
        if rectangle is None:
            return QWidget.grab(self)
        return QWidget.grab(self, rectangle)

    def leaveEvent(self, event) -> None:  # noqa: N802
        hide_persistent_tooltip()
        super().leaveEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._umistit_prepinac_hodnot()
        self._synchronizovat_pohled()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._umistit_prepinac_hodnot()
        self._synchronizovat_pohled()

    def sizeHint(self):  # noqa: N802
        hint = self._pohled.sizeHint()
        if self._maximalizace:
            return type(hint)(max(hint.width(), 320), max(self.height(), 240))
        vyska = max(self._pohled.minimumHeight(), 240)
        if self.maximumHeight() < 16777215:
            vyska = min(vyska, self.maximumHeight())
        return hint.expandedTo(self._pohled.minimumSize()).expandedTo(
            type(hint)(max(hint.width(), 320), vyska)
        )

    def _prepnout_hodnoty(self, zapnuto: bool) -> None:
        self._pohled._hodnoty_prepinac.blockSignals(True)
        self._pohled._hodnoty_prepinac.setChecked(zapnuto)
        self._pohled._hodnoty_prepinac.blockSignals(False)
        self._pohled._prepnout_hodnoty(zapnuto)

    def _umistit_prepinac_hodnot(self) -> None:
        self._hodnoty_prepinac.adjustSize()
        self._hodnoty_prepinac.move(
            max(4, self.width() - self._hodnoty_prepinac.width() - 8),
            4,
        )
        self._hodnoty_prepinac.raise_()

    def _obnovit_rozmer(self) -> None:
        if self._maximalizace:
            self.setMinimumHeight(180)
        elif not self._export:
            obsah = max(180, self._pohled.minimumHeight())
            strop = self.maximumHeight()
            self.setMinimumHeight(min(obsah, strop if strop < 16777215 else obsah))
        self._synchronizovat_pohled()
        self.updateGeometry()

    def _synchronizovat_pohled(self) -> None:
        if self._sync_pohledu:
            return
        self._sync_pohledu = True
        try:
            self._nastavit_rozmer_pohledu()
        finally:
            self._sync_pohledu = False

    def _nastavit_rozmer_pohledu(self) -> None:
        sirka_vp = self._scroll.viewport().width()
        vyska_vp = self._scroll.viewport().height()
        if not self._export and (sirka_vp < 40 or vyska_vp < 40):
            return
        sirka = max(sirka_vp, self._pohled.minimumWidth(), 1)
        vyska = max(vyska_vp, self._pohled.minimumHeight(), 1)
        if self._export:
            sirka = max(self.width(), self._pohled.minimumWidth(), 1)
            vyska = max(self.height(), self._pohled.minimumHeight(), 1)
            if self.width() != sirka or self.height() != vyska:
                self.resize(sirka, vyska)
        if self._pohled.width() != sirka or self._pohled.height() != vyska:
            self._pohled.resize(sirka, vyska)
