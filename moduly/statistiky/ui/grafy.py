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
from PySide6.QtWidgets import QGraphicsLineItem, QSizePolicy, QWidget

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
        self._rady: tuple[tuple[str, tuple[BodGrafu, ...], str], ...] = ()
        self._popisky_osy: tuple[str, ...] = ()
        self._rezim = "prazdny"
        self._zacatek: date | None = None
        self._konec: date | None = None
        self._rozhodny_den: date | None = None
        self._profil = ""
        self._otevirat_okno = True
        self._zkracovat_popisky = True
        self._mrizka_cary: list[QGraphicsLineItem] = []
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
        kopie._zkracovat_popisky = self._zkracovat_popisky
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
        elif self._rezim == "rady":
            self._vykreslit_rady()
        elif self._rezim == "sloupce":
            self._vykreslit_sloupce()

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
        for index in range(pocet):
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
        osa_x = QCategoryAxis()
        maximum = 0.0
        stavy = {bod.stav for bod in body if bod.hodnota is not None}
        viditelne = set(viditelne_popisky(len(body), max(self.width(), 1)))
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

    def _vykreslit_rady(self) -> None:
        rady = self._rady
        popisky = self._popisky_osy
        if not rady or not popisky or all(
            bod.hodnota is None for _nazev, body, _barva in rady for bod in body
        ):
            self._prazdny()
            return
        self._rezim = "rady"
        graf = self._pripravit()
        osa_x = QCategoryAxis()
        osa_x.setStartValue(-0.5)
        osa_x.setTruncateLabels(self._zkracovat_popisky)
        viditelne = set(viditelne_popisky(len(popisky), max(self.width(), 1)))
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
        nazev, pocet = self._skupiny[index]
        text = (
            f"{nazev}\n"
            f"Pracovní úrazy: {pocet}\n"
            f"Stav: {'Úplný' if self._skupiny_uplne else 'Neúplný'}"
        )
        show_persistent_tooltip(QCursor.pos(), wrap_tooltip_text(text), self)
