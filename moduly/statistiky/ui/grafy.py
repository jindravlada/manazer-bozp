"""Grafy souhrnného přehledu nad QtCharts."""

from __future__ import annotations

import math
from datetime import date

from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSet,
    QCategoryAxis,
    QChart,
    QChartView,
    QHorizontalBarSeries,
    QLineSeries,
    QValueAxis,
)
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QCursor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from core.widgets.info_tooltip import wrap_tooltip_text
from core.widgets.persistent_tooltips import (
    hide_persistent_tooltip,
    show_persistent_tooltip,
)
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


def _tmavy(widget: QWidget) -> bool:
    return widget.palette().window().color().lightness() < 128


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


def _text_hodnoty(hodnota: object, cele: bool) -> str:
    if hodnota is None:
        return "údaj není dostupný"
    if cele or type(hodnota) is int:
        return str(int(hodnota))
    text = format(hodnota, "f") if not isinstance(hodnota, float) else f"{hodnota:.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


class GrafPrehledu(QChartView):
    def __init__(self, nadpis: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._nadpis = nadpis
        self._body: tuple[BodGrafu, ...] = ()
        self._nazev_rady = ""
        self._cil: float | None = None
        self._cele = False
        self._skupiny: tuple[tuple[str, int], ...] = ()
        self._skupiny_uplne = True
        self._rezim = "prazdny"
        self._zacatek: date | None = None
        self._konec: date | None = None
        self._rozhodny_den: date | None = None
        self._profil = ""
        self._otevirat_okno = True
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._prazdny()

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

    def vytvorit_kopii(self, parent: QWidget | None = None) -> GrafPrehledu:
        kopie = GrafPrehledu(self._nadpis, parent)
        kopie._otevirat_okno = False
        kopie.setCursor(Qt.CursorShape.ArrowCursor)
        kopie._zacatek = self._zacatek
        kopie._konec = self._konec
        kopie._rozhodny_den = self._rozhodny_den
        kopie._profil = self._profil
        if self._body:
            kopie.nastavit_caru(
                self._body,
                nazev=self._nazev_rady,
                cil=self._cil,
                cele=self._cele,
            )
        elif self._skupiny:
            kopie.nastavit_sloupce(self._skupiny, uplne=self._skupiny_uplne)
        return kopie

    def leaveEvent(self, event) -> None:  # noqa: N802
        hide_persistent_tooltip()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._otevirat_okno and event.button() == Qt.MouseButton.LeftButton:
            from moduly.statistiky.ui.okno_grafu import otevrit_maximalizovany_graf

            self._okno = otevrit_maximalizovany_graf(self)
            event.accept()
            return
        super().mousePressEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._rezim == "cara":
            self._vykreslit_caru()
        elif self._rezim == "sloupce":
            self._vykreslit_sloupce()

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
    ) -> None:
        self._body = body
        self._nazev_rady = nazev
        self._cil = cil
        self._cele = cele
        self._vykreslit_caru()

    def nastavit_sloupce(self, skupiny: tuple[tuple[str, int], ...], *, uplne: bool) -> None:
        self._skupiny = skupiny
        self._skupiny_uplne = uplne
        self._vykreslit_sloupce()

    def _vykreslit_caru(self) -> None:
        body = self._body
        if not body or all(bod.hodnota is None for bod in body):
            self._prazdny()
            return
        self._rezim = "cara"
        graf = self._pripravit()
        rada = QLineSeries()
        rada.setName(self._nazev_rady)
        rada.setPointsVisible(True)
        osa_x = QCategoryAxis()
        maximum = 0.0
        stavy = {bod.stav for bod in body if bod.hodnota is not None}
        viditelne = set(viditelne_popisky(len(body), max(self.width(), 1)))
        osa_x.setStartValue(-0.5)
        for index, bod in enumerate(body):
            osa_x.append(bod.popisek if index in viditelne else " ", float(index) + 0.5)
            if bod.hodnota is None:
                continue
            hodnota = float(bod.hodnota)
            rada.append(float(index), hodnota)
            maximum = max(maximum, hodnota)
        pero = QPen(_barva_stavu(next(iter(stavy), STAV_NEDOSTUPNY_ZOBRAZENI), _tmavy(self)))
        pero.setWidth(_TLUSTKA_CARY)
        if STAV_NEUPLNY_ZOBRAZENI in stavy:
            pero.setStyle(Qt.PenStyle.DashLine)
        elif STAV_PRUBEZNY_ZOBRAZENI in stavy:
            pero.setStyle(Qt.PenStyle.DotLine)
        rada.setPen(pero)
        rada.hovered.connect(self._tooltip_bodu)
        graf.addSeries(rada)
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
        rada.attachAxis(osa_x)
        rada.attachAxis(osa_y)
        if cilova is not None:
            cilova.attachAxis(osa_x)
            cilova.attachAxis(osa_y)
        self.setChart(graf)

    def _vykreslit_sloupce(self) -> None:
        skupiny = self._skupiny
        if not skupiny:
            self._prazdny()
            return
        self._rezim = "sloupce"
        graf = self._pripravit()
        sada = QBarSet("Pracovní úrazy")
        sada.setColor(
            _barva_stavu(
                STAV_UPLNY_ZOBRAZENI if self._skupiny_uplne else STAV_NEUPLNY_ZOBRAZENI,
                _tmavy(self),
            )
        )
        popisky = []
        maximum = 0
        for nazev, pocet in skupiny:
            popisky.append(nazev)
            sada.append(pocet)
            maximum = max(maximum, pocet)
        rada = QHorizontalBarSeries()
        rada.append(sada)
        rada.hovered.connect(self._tooltip_sloupce)
        graf.addSeries(rada)
        osa_y = QBarCategoryAxis()
        osa_y.append(popisky)
        osa_x = QValueAxis()
        osa_x.setMin(0)
        horni = max(1, math.ceil(maximum * 1.15) if maximum > 0 else 1)
        osa_x.setMax(horni)
        osa_x.setLabelFormat("%d")
        osa_x.setTickCount(min(horni + 1, 6))
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        rada.attachAxis(osa_y)
        rada.attachAxis(osa_x)
        self.setMinimumHeight(max(240, 48 + 28 * len(skupiny)))
        self.setChart(graf)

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
        nazev, pocet = self._skupiny[index]
        text = (
            f"{nazev}\n"
            f"Pracovní úrazy: {pocet}\n"
            f"Stav: {'Úplný' if self._skupiny_uplne else 'Neúplný'}"
        )
        show_persistent_tooltip(QCursor.pos(), wrap_tooltip_text(text), self)
