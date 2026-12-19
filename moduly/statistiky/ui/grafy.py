"""Grafy souhrnného přehledu nad QtCharts."""

from __future__ import annotations

from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QCategoryAxis,
    QChart,
    QChartView,
    QLineSeries,
    QValueAxis,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
)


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


class GrafPrehledu(QChartView):
    def __init__(self, nadpis: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._nadpis = nadpis
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._prazdny()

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
        graf = self._pripravit()
        graf.setTitle(f"{self._nadpis} — údaje nejsou dostupné")
        self.setChart(graf)

    def nastavit_caru(
        self,
        body: tuple[BodGrafu, ...],
        *,
        nazev: str,
        cil: float | None = None,
    ) -> None:
        if not body or all(bod.hodnota is None for bod in body):
            self._prazdny()
            return
        graf = self._pripravit()
        rada = QLineSeries()
        rada.setName(nazev)
        osa_x = QCategoryAxis()
        maximum = 0.0
        stavy = {bod.stav for bod in body if bod.hodnota is not None}
        osa_x.setStartValue(-0.5)
        for index, bod in enumerate(body):
            osa_x.append(bod.popisek, float(index) + 0.5)
            if bod.hodnota is None:
                continue
            hodnota = float(bod.hodnota)
            rada.append(float(index), hodnota)
            maximum = max(maximum, hodnota)
        pero = QPen(_barva_stavu(next(iter(stavy), STAV_NEDOSTUPNY_ZOBRAZENI), _tmavy(self)))
        if STAV_NEUPLNY_ZOBRAZENI in stavy:
            pero.setStyle(Qt.PenStyle.DashLine)
        elif STAV_PRUBEZNY_ZOBRAZENI in stavy:
            pero.setStyle(Qt.PenStyle.DotLine)
        rada.setPen(pero)
        graf.addSeries(rada)
        if cil is not None:
            cilova = QLineSeries()
            cilova.setName("Stanovený cíl")
            cilova.append(0, cil)
            cilova.append(max(len(body) - 1, 0), cil)
            cilova.setPen(QPen(QColor("#16a34a"), 2, Qt.PenStyle.DashLine))
            graf.addSeries(cilova)
            maximum = max(maximum, cil)
        osa_y = QValueAxis()
        osa_y.setMin(0)
        osa_y.setMax(maximum * 1.15 if maximum > 0 else 1)
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        rada.attachAxis(osa_x)
        rada.attachAxis(osa_y)
        if cil is not None:
            cilova.attachAxis(osa_x)
            cilova.attachAxis(osa_y)
        self.setChart(graf)

    def nastavit_sloupce(self, skupiny: tuple[tuple[str, int], ...], *, uplne: bool) -> None:
        if not skupiny:
            self._prazdny()
            return
        graf = self._pripravit()
        sada = QBarSet("Pracovní úrazy")
        sada.setColor(_barva_stavu(STAV_UPLNY_ZOBRAZENI if uplne else STAV_NEUPLNY_ZOBRAZENI, _tmavy(self)))
        popisky = []
        maximum = 0
        for nazev, pocet in skupiny:
            popisky.append(nazev)
            sada.append(pocet)
            maximum = max(maximum, pocet)
        rada = QBarSeries()
        rada.append(sada)
        graf.addSeries(rada)
        osa_x = QBarCategoryAxis()
        osa_x.append(popisky)
        osa_y = QValueAxis()
        osa_y.setMin(0)
        osa_y.setMax(maximum * 1.15 if maximum > 0 else 1)
        osa_y.setLabelFormat("%d")
        graf.addAxis(osa_x, Qt.AlignmentFlag.AlignBottom)
        graf.addAxis(osa_y, Qt.AlignmentFlag.AlignLeft)
        rada.attachAxis(osa_x)
        rada.attachAxis(osa_y)
        self.setChart(graf)
