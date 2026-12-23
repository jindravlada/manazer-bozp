"""Vykreslení statistického grafu ze společného exportního snímku.

Používá stejný GrafPrehledu jako záložky. Výstup má pevnou velikost
nezávislou na okně aplikace a je připravený i pro pozdější export do ODT.
"""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

from PySide6.QtCharts import QBarCategoryAxis, QCategoryAxis, QValueAxis
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QLocale, QMargins, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPalette
from PySide6.QtWidgets import QApplication

from moduly.statistiky.jadro.export_model import (
    JEDNOTKA_DNY,
    JEDNOTKA_POCET,
    PREHLED_KVALITA,
    PREHLED_STRUKTURA,
    PREHLED_VYSETROVANI,
    TYP_GRAFU_CARA,
    TYP_GRAFU_KOLAC,
    TYP_GRAFU_KOMBINACE,
    TYP_GRAFU_PARETO,
    TYP_GRAFU_RADY,
    TYP_GRAFU_SLOUPCE,
    TYP_GRAFU_SLOUPCE_SVISLE,
    GrafExportu,
    PrehledExportu,
    SnimekExportuStatistik,
)
from moduly.statistiky.sluzby.export_popisky import jednotka_grafu, popisek_stavu
from moduly.statistiky.jadro.struktura_zamestnancu import (
    NEZJISTENO,
    POHLAVI_MUZ,
    POHLAVI_ZENA,
)
from moduly.statistiky.sluzby.prehled import (
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
)
from moduly.statistiky.ui.grafy import (
    _BARVA_NEZJISTENO,
    _BARVY_RAD,
    _krok_poctu,
    GrafPrehledu,
)

_SIRKA = 1600
_VYSKA = 1100
_MERITKO = 2
_OKRAJ = 28
_HLAVICKA = 148
_CESKA_LOKALIZACE = QLocale(QLocale.Language.Czech, QLocale.Country.CzechRepublic)
_BARVA_MUZ = "#1d4ed8"
_BARVA_ZENA = "#DB2777"
_BARVY_POHLAVI = {
    POHLAVI_MUZ: _BARVA_MUZ,
    POHLAVI_ZENA: _BARVA_ZENA,
    NEZJISTENO: _BARVA_NEZJISTENO,
}
_BARVA_HOTOVO = "#047857"
_BARVA_OTEVRENE = "#d97706"
_BARVA_PO_TERMINU = "#be123c"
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
_REZIMY = {
    "spolecna": "Společné vyhodnocení",
    "ziva": "Pouze živá evidence",
    "historicka": "Pouze historická evidence",
}
_STRUKTURA_SESTUPNE = frozenset({"profese", "organizace", "vek_profese"})
_POHLAVI_ZOBRAZENI = frozenset({"pohlavi", "vek_pohlavi"})


def vykreslit_graf_exportu(
    graf: GrafExportu,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
    *,
    pro_odt: bool = False,
) -> QImage:
    """Vrátí obrázek grafu. PNG má jeden název a kontext, ODT jen samotný graf."""
    _zajistit_aplikaci()
    sirka, vyska = _rozmer_grafu(graf, pro_odt=pro_odt)
    widget = _sestavit_widget(graf, prehled, snimek, sirka, vyska, pro_odt=pro_odt)
    sirka = max(sirka, widget.width(), widget._pohled.width())
    vyska = max(vyska, widget.height(), widget._pohled.height())
    try:
        graf_obrazek = QImage(
            sirka * _MERITKO,
            vyska * _MERITKO,
            QImage.Format.Format_ARGB32,
        )
        graf_obrazek.fill(QColor("#ffffff"))
        graf_painter = QPainter(graf_obrazek)
        graf_painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        graf_painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        graf_painter.scale(_MERITKO, _MERITKO)
        scena = widget.scene()
        if scena is None:
            raise OSError("Graf se nepodařilo vykreslit.")
        scena.render(
            graf_painter,
            QRectF(0, 0, sirka, vyska),
            QRectF(0, 0, sirka, vyska),
        )
        graf_painter.end()
        if pro_odt:
            return graf_obrazek
        hlavicka = _vyska_hlavicky(graf)
        obrazek = QImage(
            sirka * _MERITKO,
            (vyska + hlavicka) * _MERITKO,
            QImage.Format.Format_ARGB32,
        )
        obrazek.fill(QColor("#ffffff"))
        painter = QPainter(obrazek)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        _nakreslit_hlavicku(painter, graf, prehled, snimek, sirka * _MERITKO, hlavicka)
        painter.drawImage(0, hlavicka * _MERITKO, graf_obrazek)
        painter.end()
        return obrazek
    finally:
        widget.close()
        widget.deleteLater()
        QApplication.processEvents()


def png_bajty_grafu(
    graf: GrafExportu,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
    *,
    pro_odt: bool = False,
) -> bytes:
    """Vrátí PNG bajty stejného vykreslení, jaké použije dávkový export."""
    obrazek = vykreslit_graf_exportu(graf, prehled, snimek, pro_odt=pro_odt)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not obrazek.save(buffer, "PNG"):
        raise OSError("Graf se nepodařilo převést do PNG.")
    return bytes(data)


def _sestavit_widget(
    graf: GrafExportu,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
    sirka: int,
    vyska: int,
    *,
    pro_odt: bool = False,
) -> GrafPrehledu:
    widget = GrafPrehledu(graf.nazev)
    widget.pripravit_pro_export()
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    paleta = QPalette(widget.palette())
    paleta.setColor(QPalette.ColorRole.Window, QColor("#ffffff"))
    paleta.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    widget.setPalette(paleta)
    widget.setAutoFillBackground(True)
    widget.nastavit_kontext(
        zacatek=snimek.filtry.zacatek if prehled.pouziva_obdobi else (
            prehled.den_vyhodnoceni or snimek.filtry.den_struktury
        ),
        konec=snimek.filtry.konec if prehled.pouziva_obdobi else (
            prehled.den_vyhodnoceni or snimek.filtry.den_struktury
        ),
        rozhodny_den=prehled.den_vyhodnoceni or snimek.filtry.rozhodny_den,
        profil=(
            "Aktuální stav evidence"
            if prehled.klic == PREHLED_STRUKTURA
            else "Diagnostika kvality dat"
            if prehled.klic == PREHLED_KVALITA
            else snimek.filtry.metodika.nazev
        ),
    )
    widget.resize(sirka, vyska)
    widget.show()
    QApplication.processEvents()
    _naplnit_graf(widget, graf, prehled)
    widget.resize(sirka, vyska)
    QApplication.processEvents()
    _zajistit_popisky_casove_osy(widget, graf)
    _upravit_osy_pro_export(widget, graf, snimek, prehled, pro_odt=pro_odt)
    widget.resize(sirka, vyska)
    QApplication.processEvents()
    _obnovit_rozsah_casove_osy(widget, graf)
    QApplication.processEvents()
    widget._obnovit_svislou_mrizku()
    QApplication.processEvents()
    if graf.typ == TYP_GRAFU_SLOUPCE:
        widget._obarvit_vodorovne_sloupce()
        widget._obarvit_nezjisteno_ve_sloupcich()
        QApplication.processEvents()
    if graf.typ == TYP_GRAFU_SLOUPCE_SVISLE:
        widget._obarvit_nezjisteno_ve_svislych_sloupcich()
        QApplication.processEvents()
    widget.nastavit_velikost_pisma_hodnot(28 if pro_odt else 13)
    widget._obnovit_popisky_hodnot()
    widget.nastavit_velikost_pisma_kategorii(28 if pro_odt else 13)
    widget.pripravit_rozmer_exportu(sirka, vyska)
    QApplication.processEvents()
    widget._obnovit_popisky_hodnot()
    widget._obnovit_popisky_kategorii()
    QApplication.processEvents()
    return widget


def _naplnit_graf(widget: GrafPrehledu, graf: GrafExportu, prehled: PrehledExportu) -> None:
    cele = _cele_hodnoty(graf)
    cil = None if graf.cil is None else float(graf.cil)
    if graf.typ == TYP_GRAFU_CARA:
        body = _body(graf.rady[0].body) if graf.rady else ()
        widget.nastavit_caru(
            body,
            nazev=graf.rady[0].nazev if graf.rady else graf.nazev,
            cil=cil,
            cele=cele,
            popisky_osy=tuple(bod.popisek for bod in body) or None,
            zkracovat_popisky=False,
        )
        return
    if graf.typ == TYP_GRAFU_RADY:
        rady = tuple(
            (
                rada.nazev,
                _body(rada.body),
                _BARVY_RAD[index % len(_BARVY_RAD)],
            )
            for index, rada in enumerate(graf.rady)
        )
        popisky = tuple(bod.popisek for bod in graf.rady[0].body) if graf.rady else ()
        widget.nastavit_rady(rady, popisky_osy=popisky, cil=cil, cele=cele)
        return
    if graf.typ == TYP_GRAFU_KOLAC:
        skupiny = _skupiny_poctu(graf, prehled)
        widget.nastavit_kolac(
            skupiny,
            barvy=_barvy(prehled, tuple(nazev for nazev, _ in skupiny)),
            uplne=_sloupce_uplne(graf),
        )
        return
    if graf.typ == TYP_GRAFU_PARETO:
        skupiny = tuple(
            (bod.popisek, int(bod.hodnota or 0))
            for bod in (graf.rady[0].body if graf.rady else ())
        )
        widget.nastavit_pareto(skupiny, tuple(float(hodnota) for hodnota in graf.kumulativni))
        return
    if graf.typ == TYP_GRAFU_KOMBINACE:
        widget.nastavit_skupiny_rad(
            tuple(
                (
                    rada.nazev,
                    tuple((bod.popisek, int(bod.hodnota or 0)) for bod in rada.body),
                )
                for rada in graf.rady
            )
        )
        return
    skupiny = _skupiny_sloupcu(graf, prehled)
    if graf.typ == TYP_GRAFU_SLOUPCE_SVISLE:
        widget.nastavit_svisle_sloupce(
            skupiny,
            uplne=_sloupce_uplne(graf),
            nazev_rady=graf.rady[0].nazev if graf.rady else graf.nazev,
            cele=cele,
        )
        return
    widget.nastavit_sloupce(
        skupiny,
        uplne=_sloupce_uplne(graf),
        nazev_rady=graf.rady[0].nazev if graf.rady else graf.nazev,
        barvy=_barvy(prehled, tuple(nazev for nazev, _ in skupiny)),
        sestupne=_sestupne(prehled),
        cele=cele,
    )


def _body(body) -> tuple[BodGrafu, ...]:
    return tuple(
        BodGrafu(
            bod.popisek,
            bod.hodnota,
            bod.stav,
            bod.doplnek,
            bod.dolni_hranice,
        )
        for bod in body
    )


def _skupiny_poctu(graf: GrafExportu, prehled: PrehledExportu) -> tuple[tuple[str, int], ...]:
    body = graf.rady[0].body if graf.rady else ()
    polozky = tuple((bod.popisek, int(bod.hodnota or 0)) for bod in body if bod.hodnota is not None)
    if prehled.klic == PREHLED_STRUKTURA:
        return tuple((nazev, pocet) for nazev, pocet in polozky if pocet > 0)
    return polozky


def _skupiny_sloupcu(
    graf: GrafExportu,
    prehled: PrehledExportu,
) -> tuple[tuple[str, float], ...]:
    body = graf.rady[0].body if graf.rady else ()
    polozky = []
    for bod in body:
        if bod.hodnota is None:
            continue
        hodnota = float(bod.hodnota)
        if prehled.klic == PREHLED_STRUKTURA and graf.jednotka == JEDNOTKA_POCET and hodnota <= 0:
            continue
        polozky.append((bod.popisek, hodnota))
    return tuple(polozky)


def _sloupce_uplne(graf: GrafExportu) -> bool:
    body = graf.rady[0].body if graf.rady else ()
    stavy = {bod.stav for bod in body if bod.hodnota is not None}
    return bool(stavy) and stavy <= {STAV_UPLNY_ZOBRAZENI}


def _sestupne(prehled: PrehledExportu) -> bool:
    if prehled.klic in {PREHLED_VYSETROVANI, PREHLED_KVALITA} and prehled.zobrazeni != "vyvoj":
        return True
    return prehled.klic == PREHLED_STRUKTURA and prehled.zobrazeni in _STRUKTURA_SESTUPNE


def _barvy(prehled: PrehledExportu, nazvy: tuple[str, ...]) -> tuple[str, ...] | None:
    if not nazvy:
        return None
    if prehled.klic == PREHLED_STRUKTURA and prehled.zobrazeni in _POHLAVI_ZOBRAZENI:
        return tuple(_BARVY_POHLAVI.get(nazev, _BARVA_NEZJISTENO) for nazev in nazvy)
    if prehled.klic == PREHLED_STRUKTURA:
        barvy = []
        poradi = 0
        for nazev in nazvy:
            if nazev == NEZJISTENO:
                barvy.append(_BARVA_NEZJISTENO)
            else:
                barvy.append(_BARVY_RAD[poradi % len(_BARVY_RAD)])
                poradi += 1
        return tuple(barvy)
    if prehled.klic == PREHLED_VYSETROVANI and prehled.zobrazeni != "vyvoj":
        return tuple(_BARVY_STAVU.get(nazev, _BARVA_NEZJISTENO) for nazev in nazvy)
    return None


def _cele_hodnoty(graf: GrafExportu) -> bool:
    hodnoty = [
        bod.hodnota
        for rada in graf.rady
        for bod in rada.body
        if bod.hodnota is not None
    ]
    if graf.cil is not None:
        hodnoty.append(graf.cil)
    if any(not _je_cele(hodnota) for hodnota in hodnoty):
        return False
    return graf.jednotka in {JEDNOTKA_POCET, JEDNOTKA_DNY}


def _je_cele(hodnota: object) -> bool:
    if type(hodnota) is int:
        return True
    if type(hodnota) is Decimal:
        return hodnota == hodnota.to_integral_value()
    if type(hodnota) is float:
        return hodnota.is_integer()
    return False


def _rozmer_grafu(graf: GrafExportu, *, pro_odt: bool = False) -> tuple[int, int]:
    popisky = [bod.popisek for rada in graf.rady for bod in rada.body]
    nejdelsi = max((len(text) for text in popisky), default=0)
    pocet = max((len(rada.body) for rada in graf.rady), default=0)
    meritko = 28 / 13 if pro_odt else 1
    sirka = max(_SIRKA, int(18 * meritko) * max(nejdelsi, 1))
    if graf.typ in {TYP_GRAFU_SLOUPCE, TYP_GRAFU_KOMBINACE}:
        radek = int(56 * meritko)
        vyska = max(int(360 * meritko), int(120 * meritko) + radek * max(pocet, 1))
        sirka = max(_SIRKA, int(860 * meritko) + int(8 * meritko) * min(max(nejdelsi, 1), 48))
        return sirka, vyska
    if graf.typ in {TYP_GRAFU_PARETO, TYP_GRAFU_CARA, TYP_GRAFU_RADY, TYP_GRAFU_SLOUPCE_SVISLE}:
        sirka = max(_SIRKA, 280 + int(80 * meritko) * max(pocet, 1))
        if graf.typ == TYP_GRAFU_PARETO:
            return sirka, max(_VYSKA, int(420 * meritko))
        if graf.typ == TYP_GRAFU_SLOUPCE_SVISLE:
            return sirka, max(_VYSKA, int(340 * meritko) + int(10 * meritko) * max(nejdelsi, 1))
    return max(sirka, _SIRKA), _VYSKA


def _zajistit_popisky_casove_osy(widget: GrafPrehledu, graf: GrafExportu) -> None:
    chart = widget.chart()
    if chart is None or not graf.rady:
        return
    popisky = tuple(bod.popisek for bod in graf.rady[0].body)
    if not popisky:
        return
    if graf.typ == TYP_GRAFU_PARETO:
        from moduly.statistiky.sluzby.analyzy_urazovosti import kratke_popisky_pareto

        popisky = kratke_popisky_pareto(popisky)
    for osa in chart.axes(Qt.Orientation.Horizontal):
        if isinstance(osa, QBarCategoryAxis):
            aktualni = list(osa.categories())
            if aktualni and set(aktualni) == set(popisky) and aktualni != list(popisky):
                continue
            if aktualni != list(popisky) and len(aktualni) == len(popisky):
                osa.clear()
                osa.append(list(popisky))
        elif isinstance(osa, QCategoryAxis):
            aktualni = list(osa.categoriesLabels())
            if len(aktualni) != len(popisky):
                continue
            for stary, novy in zip(aktualni, popisky, strict=True):
                if stary != novy:
                    osa.replaceLabel(stary, novy)
            osa.setLabelsVisible(True)
            osa.setTruncateLabels(False)
    _obnovit_rozsah_casove_osy(widget, graf)


def _obnovit_rozsah_casove_osy(widget: GrafPrehledu, graf: GrafExportu) -> None:
    chart = widget.chart()
    if chart is None or not graf.rady:
        return
    pocet = len(graf.rady[0].body)
    if pocet <= 0:
        return
    for osa in chart.axes(Qt.Orientation.Horizontal):
        if isinstance(osa, QCategoryAxis):
            # Qt skryje krajní popisek, pokud leží na hraně kreslicí plochy.
            osa.setMin(-1.2)
            osa.setMax(float(pocet) + 0.2)


def _upravit_osy_pro_export(
    widget: GrafPrehledu,
    graf: GrafExportu,
    snimek: SnimekExportuStatistik,
    prehled: PrehledExportu,
    *,
    pro_odt: bool = False,
) -> None:
    chart = widget.chart()
    if chart is None:
        return
    chart.setLocale(_CESKA_LOKALIZACE)
    velikost_popisku = 28 if pro_odt else 13
    velikost_nazvu = 30 if pro_odt else 15
    if widget._rezim == "prazdny":
        chart.setTitle(
            f"{graf.nazev} — údaje nejsou dostupné" if pro_odt else "Údaje nejsou dostupné"
        )
    else:
        chart.setTitle("")
    chart.setTitleFont(QFont("Calibri", velikost_nazvu, QFont.Weight.Bold))
    chart.legend().setFont(QFont("Calibri", velikost_popisku))
    jednotka = jednotka_grafu(graf, snimek, ukazatel=prehled.volby.ukazatel or "")
    leva = 36 if pro_odt else 24
    dole = 36 if pro_odt else 24
    vpravo = 48 if pro_odt else 32
    sirka_svislych_popisku = 0
    for osa in chart.axes():
        osa.setLabelsFont(QFont("Calibri", velikost_popisku))
        osa.setTitleFont(QFont("Calibri", velikost_popisku))
        if hasattr(osa, "setTruncateLabels"):
            osa.setTruncateLabels(False)
        if isinstance(osa, QBarCategoryAxis):
            osa.setLabelsVisible(False)
        elif hasattr(osa, "setLabelsVisible"):
            osa.setLabelsVisible(True)
        if isinstance(osa, QValueAxis):
            _upravit_cislovou_osu(osa, cele=_osa_je_cela(osa, graf, widget))
        if hasattr(osa, "setTitleText") and jednotka:
            orientace = osa.orientation()
            if graf.typ == TYP_GRAFU_SLOUPCE and orientace == Qt.Orientation.Horizontal:
                osa.setTitleText(jednotka)
            elif (
                graf.typ
                not in {
                    TYP_GRAFU_SLOUPCE,
                    TYP_GRAFU_SLOUPCE_SVISLE,
                    TYP_GRAFU_PARETO,
                    TYP_GRAFU_KOLAC,
                }
                and orientace == Qt.Orientation.Vertical
            ):
                osa.setTitleText(jednotka)
        popisky = []
        if isinstance(osa, QBarCategoryAxis):
            popisky = []
        elif hasattr(osa, "categories"):
            popisky = list(osa.categories())
        elif hasattr(osa, "categoriesLabels"):
            popisky = [text for text in osa.categoriesLabels() if text and not _skryty_popisek(text)]
        metriky = QFontMetrics(osa.labelsFont())
        if popisky:
            sirka_popisku = max(metriky.horizontalAdvance(text) for text in popisky)
            if osa.orientation() == Qt.Orientation.Vertical:
                sirka_svislych_popisku = max(sirka_svislych_popisku, sirka_popisku)
                leva = max(leva, sirka_popisku + (40 if pro_odt else 28))
            else:
                dole = max(dole, metriky.height() + (30 if pro_odt else 22))
                prah_poctu = 6 if pro_odt else 8
                prah_delky = 8 if pro_odt else 12
                if any(len(text) > prah_delky for text in popisky) or len(popisky) > prah_poctu:
                    if hasattr(osa, "setLabelsAngle"):
                        osa.setLabelsAngle(-45)
                        dole = max(dole, min(300 if pro_odt else 200, 56 + sirka_popisku // 2))
                        leva = max(leva, sirka_popisku // 2 + 16)
                        vpravo = max(vpravo, sirka_popisku // 2 + 16)
        elif isinstance(osa, QValueAxis):
            metriky_osy = QFontMetrics(osa.labelsFont())
            ukazka = "00,00"
            sirka_cisla = metriky_osy.horizontalAdvance(ukazka)
            if osa.orientation() == Qt.Orientation.Vertical:
                sirka_svislych_popisku = max(sirka_svislych_popisku, sirka_cisla)
                leva = max(leva, sirka_cisla + (52 if pro_odt else 36))
            else:
                dole = max(dole, metriky_osy.height() + (30 if pro_odt else 22))
        if osa.titleText():
            metriky_nazvu = QFontMetrics(osa.titleFont())
            if osa.orientation() == Qt.Orientation.Vertical:
                leva = max(
                    leva,
                    sirka_svislych_popisku + metriky_nazvu.height() + (36 if pro_odt else 24),
                )
            else:
                dole = max(dole, metriky_nazvu.height() + 20)
    if graf.typ == TYP_GRAFU_PARETO:
        osy_vpravo = chart.axes(Qt.Orientation.Vertical)
        for osa in osy_vpravo:
            if osa.alignment() == Qt.AlignmentFlag.AlignRight:
                osa.setTitleText("%")
            elif osa.alignment() == Qt.AlignmentFlag.AlignLeft:
                osa.setTitleText(jednotka)
        if jednotka:
            metriky_nazvu = QFontMetrics(QFont("Calibri", velikost_popisku))
            leva = max(
                leva,
                sirka_svislych_popisku + metriky_nazvu.height() + (36 if pro_odt else 24),
            )
    chart.setMargins(
        QMargins(
            leva,
            20 if pro_odt else 16,
            vpravo if graf.typ != TYP_GRAFU_PARETO else (72 if pro_odt else 56),
            dole,
        )
    )
    chart.legend().setVisible(True)
    widget.nastavit_velikost_pisma_kategorii(velikost_popisku)


def _skryty_popisek(text: str) -> bool:
    return bool(text) and all(znak == "\u200b" for znak in text)


def _osa_je_cela(osa: QValueAxis, graf: GrafExportu, widget: GrafPrehledu) -> bool:
    if osa.labelFormat() == "%d":
        return True
    if graf.typ == TYP_GRAFU_PARETO and osa.alignment() == Qt.AlignmentFlag.AlignRight:
        return True
    return _cele_hodnoty(graf) or bool(getattr(widget, "_cele", False))


def _upravit_cislovou_osu(osa: QValueAxis, *, cele: bool) -> None:
    maximum = float(osa.max())
    if cele:
        hodnota = max(0, int(math.ceil(maximum)))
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
        return
    krok, horni = _krok_desetinny(maximum)
    osa.setMin(0)
    osa.setMax(horni)
    osa.setTickType(QValueAxis.TickType.TicksDynamic)
    osa.setTickAnchor(0)
    osa.setTickInterval(krok)
    osa.setMinorTickCount(0)
    if krok >= 1 and abs(krok - round(krok)) < 1e-9:
        osa.setLabelFormat("%d")
    elif krok >= 0.1:
        osa.setLabelFormat("%.1f")
    else:
        osa.setLabelFormat("%.2f")


def _krok_desetinny(maximum: float) -> tuple[float, float]:
    if maximum <= 0:
        return 0.2, 1.0
    raw = maximum / 5.0
    exponent = math.floor(math.log10(raw)) if raw > 0 else 0
    zaklad = 10 ** exponent
    krok = zaklad * 10
    for nasobek in (1.0, 2.0, 2.5, 5.0, 10.0):
        kandidat = nasobek * zaklad
        if kandidat + 1e-12 >= raw:
            krok = kandidat
            break
    horni = math.ceil((maximum - 1e-12) / krok) * krok
    if horni <= maximum:
        horni += krok
    return krok, horni


def _vyska_hlavicky(graf: GrafExportu) -> int:
    if graf.typ != TYP_GRAFU_PARETO or not graf.rady:
        return _HLAVICKA
    pocet = len(graf.rady[0].body)
    return _HLAVICKA + 18 * max(1, (pocet + 1) // 2)


def _nakreslit_hlavicku(
    painter: QPainter,
    graf: GrafExportu,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
    sirka: int,
    hlavicka: int = _HLAVICKA,
) -> None:
    painter.fillRect(0, 0, sirka, hlavicka * _MERITKO, QColor("#ffffff"))
    painter.setPen(QColor("#1F4E79"))
    painter.setFont(QFont("Calibri", 18 * _MERITKO, QFont.Weight.Bold))
    painter.drawText(
        QRect(_OKRAJ * _MERITKO, 12 * _MERITKO, sirka - 2 * _OKRAJ * _MERITKO, 36 * _MERITKO),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        graf.nazev,
    )
    painter.setPen(QColor("#334155"))
    painter.setFont(QFont("Calibri", 13 * _MERITKO))
    painter.drawText(
        QRect(
            _OKRAJ * _MERITKO,
            52 * _MERITKO,
            sirka - 2 * _OKRAJ * _MERITKO,
            (hlavicka - 60) * _MERITKO,
        ),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
        _text_kontextu(graf, prehled, snimek),
    )


def _text_kontextu(
    graf: GrafExportu,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
) -> str:
    if prehled.nazev_zobrazeni and prehled.nazev_zobrazeni != prehled.nazev:
        nazev_prehledu = f"{prehled.nazev} · {prehled.nazev_zobrazeni}"
    else:
        nazev_prehledu = prehled.nazev
    radky = [
        nazev_prehledu,
        _radek_obdobi(prehled, snimek),
        (
            f"Zdroj evidence: {_REZIMY.get(snimek.filtry.rezim, snimek.filtry.rezim)}. "
            f"Metodický profil: {snimek.filtry.metodika.nazev}."
        ),
        (
            f"Jednotka: {jednotka_grafu(graf, snimek, ukazatel=prehled.volby.ukazatel or '')}. "
            f"Stav: {popisek_stavu(prehled.stav)}."
        ),
    ]
    if graf.typ == TYP_GRAFU_PARETO and graf.rady:
        from moduly.statistiky.sluzby.analyzy_urazovosti import mapa_popisku_pareto

        nazvy = tuple(bod.popisek for bod in graf.rady[0].body)
        mapa = mapa_popisku_pareto(nazvy)
        radky.append(
            "Kódy: "
            + "; ".join(f"{mapa[nazev]} = {nazev}" for nazev in nazvy)
        )
    return "\n".join(radky)


def _radek_obdobi(prehled: PrehledExportu, snimek: SnimekExportuStatistik) -> str:
    if not prehled.pouziva_obdobi:
        den = prehled.den_vyhodnoceni or snimek.filtry.den_struktury
        return f"Vyhodnoceno k {_datum(den)}. Společné filtry období se nepoužívají."
    return (
        f"Sledované období: {_datum(snimek.filtry.zacatek)} – {_datum(snimek.filtry.konec)}. "
        f"Rozhodné datum: {_datum(snimek.filtry.rozhodny_den)}."
    )


def _datum(den: date) -> str:
    return f"{den.day:02d}.{den.month:02d}.{den.year}"


def _zajistit_aplikaci() -> None:
    if QApplication.instance() is None:
        QApplication([])
