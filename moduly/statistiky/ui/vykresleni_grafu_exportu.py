"""Vykreslení statistického grafu ze společného exportního snímku.

Používá stejný GrafPrehledu jako záložky. Výstup má pevnou velikost
nezávislou na okně aplikace a je připravený i pro pozdější export do ODT.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMargins, QRect, QRectF, Qt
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
    GrafExportu,
    PrehledExportu,
    SnimekExportuStatistik,
)
from moduly.statistiky.jadro.struktura_zamestnancu import (
    NEZJISTENO,
    POHLAVI_MUZ,
    POHLAVI_ZENA,
)
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
)
from moduly.statistiky.ui.grafy import _BARVA_NEZJISTENO, _BARVY_RAD, GrafPrehledu

_SIRKA = 1600
_VYSKA = 900
_MERITKO = 2
_OKRAJ = 28
_HLAVICKA = 132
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
_STAVY = {
    STAV_UPLNY_ZOBRAZENI: "Úplný",
    STAV_NEUPLNY_ZOBRAZENI: "Neúplný",
    STAV_PRUBEZNY_ZOBRAZENI: "Průběžný",
    STAV_NEDOSTUPNY_ZOBRAZENI: "Nedostupný",
}
_STRUKTURA_SESTUPNE = frozenset({"profese", "organizace", "vek_profese"})
_POHLAVI_ZOBRAZENI = frozenset({"pohlavi", "vek_pohlavi"})


def vykreslit_graf_exportu(
    graf: GrafExportu,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
) -> QImage:
    """Vrátí obrázek grafu s názvem a kontextem. Vhodné pro PNG i ODT."""
    _zajistit_aplikaci()
    sirka, vyska = _rozmer_grafu(graf)
    widget = _sestavit_widget(graf, prehled, snimek, sirka, vyska)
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
        obrazek = QImage(
            sirka * _MERITKO,
            (vyska + _HLAVICKA) * _MERITKO,
            QImage.Format.Format_ARGB32,
        )
        obrazek.fill(QColor("#ffffff"))
        painter = QPainter(obrazek)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        _nakreslit_hlavicku(painter, graf, prehled, snimek, sirka * _MERITKO)
        painter.drawImage(0, _HLAVICKA * _MERITKO, graf_obrazek)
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
) -> bytes:
    """Vrátí PNG bajty stejného vykreslení, jaké použije dávkový export."""
    obrazek = vykreslit_graf_exportu(graf, prehled, snimek)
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
    _upravit_osy_pro_export(widget, graf)
    widget.resize(sirka, vyska)
    QApplication.processEvents()
    if graf.typ == TYP_GRAFU_SLOUPCE:
        widget._obarvit_vodorovne_sloupce()
        widget._obarvit_nezjisteno_ve_sloupcich()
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
        widget.nastavit_kolac(skupiny, barvy=_barvy(prehled, tuple(nazev for nazev, _ in skupiny)))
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
    widget.nastavit_sloupce(
        skupiny,
        uplne=_sloupce_uplne(graf),
        nazev_rady=graf.rady[0].nazev if graf.rady else graf.nazev,
        barvy=_barvy(prehled, tuple(nazev for nazev, _ in skupiny)),
        sestupne=_sestupne(prehled),
        cele=cele,
    )


def _body(body) -> tuple[BodGrafu, ...]:
    return tuple(BodGrafu(bod.popisek, bod.hodnota, bod.stav, bod.doplnek) for bod in body)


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


def _rozmer_grafu(graf: GrafExportu) -> tuple[int, int]:
    popisky = [bod.popisek for rada in graf.rady for bod in rada.body]
    nejdelsi = max((len(text) for text in popisky), default=0)
    pocet = max((len(rada.body) for rada in graf.rady), default=0)
    sirka = max(_SIRKA, 240 + 72 * max(pocet, 1), 48 * min(nejdelsi, 40))
    if graf.typ in {TYP_GRAFU_SLOUPCE, TYP_GRAFU_KOMBINACE}:
        vyska = max(_VYSKA, 120 + 36 * max(pocet, 1))
        sirka = max(sirka, 720 + 9 * min(nejdelsi, 48))
        return sirka, vyska
    if graf.typ in {TYP_GRAFU_PARETO, TYP_GRAFU_CARA, TYP_GRAFU_RADY}:
        sirka = max(sirka, 280 + 80 * max(pocet, 1))
    return sirka, _VYSKA


def _upravit_osy_pro_export(widget: GrafPrehledu, graf: GrafExportu) -> None:
    chart = widget.chart()
    if chart is None:
        return
    if widget._rezim == "prazdny":
        chart.setTitle(f"{graf.nazev} — údaje nejsou dostupné")
    else:
        chart.setTitle(graf.nazev)
    chart.setTitleFont(QFont("Calibri", 14, QFont.Weight.Bold))
    chart.legend().setFont(QFont("Calibri", 11))
    leva = 16
    dole = 16
    for osa in chart.axes():
        osa.setLabelsFont(QFont("Calibri", 11))
        osa.setTitleFont(QFont("Calibri", 11))
        if hasattr(osa, "setTruncateLabels"):
            osa.setTruncateLabels(False)
        if hasattr(osa, "setTitleText") and graf.jednotka:
            orientace = osa.orientation()
            if graf.typ == TYP_GRAFU_SLOUPCE and orientace == Qt.Orientation.Horizontal:
                osa.setTitleText(graf.jednotka)
            elif (
                graf.typ not in {TYP_GRAFU_SLOUPCE, TYP_GRAFU_PARETO, TYP_GRAFU_KOLAC}
                and orientace == Qt.Orientation.Vertical
            ):
                osa.setTitleText(graf.jednotka)
        popisky = []
        if hasattr(osa, "categories"):
            popisky = list(osa.categories())
        metriky = QFontMetrics(osa.labelsFont())
        if popisky:
            sirka_popisku = max(metriky.horizontalAdvance(text) for text in popisky)
            if osa.orientation() == Qt.Orientation.Vertical:
                leva = max(leva, sirka_popisku + 24)
            else:
                dole = max(dole, metriky.height() + 18)
                if any(len(text) > 12 for text in popisky) or len(popisky) > 8:
                    if hasattr(osa, "setLabelsAngle"):
                        osa.setLabelsAngle(-45)
                        dole = max(dole, min(160, 28 + sirka_popisku // 2))
    if graf.typ == TYP_GRAFU_PARETO:
        osy_vpravo = chart.axes(Qt.Orientation.Vertical)
        for osa in osy_vpravo:
            if osa.alignment() == Qt.AlignmentFlag.AlignRight:
                osa.setTitleText("%")
            elif osa.alignment() == Qt.AlignmentFlag.AlignLeft:
                osa.setTitleText(graf.jednotka)
    chart.setMargins(QMargins(leva, 12, 24 if graf.typ != TYP_GRAFU_PARETO else 48, dole))
    chart.legend().setVisible(True)


def _nakreslit_hlavicku(
    painter: QPainter,
    graf: GrafExportu,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
    sirka: int,
) -> None:
    painter.fillRect(0, 0, sirka, _HLAVICKA * _MERITKO, QColor("#ffffff"))
    painter.setPen(QColor("#1F4E79"))
    painter.setFont(QFont("Calibri", 16 * _MERITKO, QFont.Weight.Bold))
    painter.drawText(
        QRect(_OKRAJ * _MERITKO, 12 * _MERITKO, sirka - 2 * _OKRAJ * _MERITKO, 32 * _MERITKO),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        graf.nazev,
    )
    painter.setPen(QColor("#334155"))
    painter.setFont(QFont("Calibri", 11 * _MERITKO))
    painter.drawText(
        QRect(
            _OKRAJ * _MERITKO,
            48 * _MERITKO,
            sirka - 2 * _OKRAJ * _MERITKO,
            76 * _MERITKO,
        ),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
        _text_kontextu(graf, prehled, snimek),
    )


def _text_kontextu(
    graf: GrafExportu,
    prehled: PrehledExportu,
    snimek: SnimekExportuStatistik,
) -> str:
    radky = [
        f"{prehled.nazev} · {prehled.nazev_zobrazeni}",
        _radek_obdobi(prehled, snimek),
        (
            f"Zdroj evidence: {_REZIMY.get(snimek.filtry.rezim, snimek.filtry.rezim)}. "
            f"Metodický profil: {snimek.filtry.metodika.nazev}."
        ),
        (
            f"Jednotka: {graf.jednotka}. "
            f"Stav: {_STAVY.get(prehled.stav, prehled.stav)}."
        ),
    ]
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
