"""Rozložení evidence aktualizací na záložce Ohlašovací povinnosti.

Vývojový náhled skládá stejné formuláře nad ukázkovými daty v dočasné
databázi. Po aktivaci migrace toto rozložení používá běžná administrace
úrazu vzniklého od 1. 1. 2026 a ukládá do evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.dashboard.attention_item import NAZEV_NEMOCENSKEHO_POJISTENI
from core.theme.status_colors import STATUS_WARNING_BG, STATUS_WARNING_TEXT
from moduly.kniha_urazu.modely.accident_record_version import (
    DRUH_PRVOTNI,
    PORADI_PRVOTNIHO_ZAZNAMU,
    STAV_PRESUNUTA,
    STAV_SPLNENA,
    STAV_ZRUSENA,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    PORTAL_SUIP_OIP_NOTICE_FROM,
)

UPOZORNENI_STARSI_PRAVNI_REZIM = (
    "Na tento pracovní úraz se vztahuje nařízení vlády č. 201/2010 Sb. "
    "Rozšířená automatická evidence aktualizací záznamu je dostupná pouze "
    "pro pracovní úrazy vzniklé od 1. 1. 2026. Ohlašovací povinnosti a "
    "povinnosti související s hlášením změn ověřte individuálně podle "
    "příslušného právního předpisu."
)

NAHLED_BEZPECNOSTNI_VETA = (
    "Náhled používá pouze ukázková data. Ostrá evidence se neotevírá a nic se neukládá."
)

SKUPINA_OHLASENI = "OHLÁŠENÍ"
SKUPINA_POJISTOVNA = "ZÁKONNÁ POJIŠŤOVNA"
SKUPINA_NEMOCENSKE = NAZEV_NEMOCENSKEHO_POJISTENI
SKUPINY_NAD_VERZEMI = (
    SKUPINA_OHLASENI,
    SKUPINA_POJISTOVNA,
    SKUPINA_NEMOCENSKE,
)
SEKCE_ZAZNAMY = "ZÁZNAMY O PRACOVNÍM ÚRAZU"

STYL_STAVU = {
    "done": (
        "font-weight: bold; color: #0b5d1e; background: #d9f0dd; "
        "border: 1px solid #91c79c; border-radius: 3px; padding: 2px 8px;"
    ),
    "pending": (
        "font-weight: bold; color: #7a4b00; background: #fff3cd; "
        "border: 1px solid #d6b656; border-radius: 3px; padding: 2px 8px;"
    ),
    "overdue": (
        "font-weight: bold; color: #842029; background: #f8d7da; "
        "border: 1px solid #d39a9f; border-radius: 3px; padding: 2px 8px;"
    ),
    "progress": (
        "font-weight: bold; color: #ef6c00; background: #ffe0b2; "
        "border: 1px solid #f0b27a; border-radius: 3px; padding: 2px 8px;"
    ),
    "neutral": (
        "font-weight: bold; color: #334155; background: #eef2f6; "
        "border: 1px solid #c5d0dc; border-radius: 3px; padding: 2px 8px;"
    ),
}

DRUH_PRO_STAV_VERZE = {
    "neodeslana": "pending",
    "odeslana": "progress",
    "splnena": "done",
    "zrusena": "neutral",
    "presunuta": "neutral",
}

NAZVY_STAVU = {
    "neodeslana": "Neodesláno",
    "odeslana": "Odesláno",
    "splnena": "Splněno",
    "zrusena": "Zrušeno",
    "presunuta": "Přesunuto",
}

_STAVY_SBALENE = {STAV_SPLNENA, STAV_ZRUSENA, STAV_PRESUNUTA}


@dataclass(frozen=True)
class PrijemceNahled:
    nazev: str
    splneno: bool
    datum: date | None = None


@dataclass(frozen=True)
class PovinnostNahled:
    nazev: str
    splneno: bool
    lhuta: date | None = None
    datum: date | None = None
    prijemci: tuple[PrijemceNahled, ...] = ()


@dataclass(frozen=True)
class BlokVerze:
    poradi: int
    stav: str
    zalozeno: date | datetime | None
    splnene: int
    relevantni: int
    druh: str = "aktualizace"
    datum_zjisteni: date | None = None
    poznamka_zjisteni: str = ""
    duvody: tuple[str, ...] = ()
    povinnosti: tuple[PovinnostNahled, ...] = ()
    datum_zruseni: date | None = None
    cas_zruseni: str = ""
    duvod_zruseni: str = ""


def text_upozorneni_starsiho_rezimu(accident_date: date | None) -> str:
    """Trvalé upozornění jen u úrazu se známým datem před 1. 1. 2026."""
    if accident_date is not None and accident_date < PORTAL_SUIP_OIP_NOTICE_FROM:
        return UPOZORNENI_STARSI_PRAVNI_REZIM
    return ""


def nastav_upozorneni_starsiho_rezimu(label: QLabel, accident_date: date | None) -> None:
    text = text_upozorneni_starsiho_rezimu(accident_date)
    label.setObjectName("OlderRegimeNotice")
    label.setWordWrap(True)
    label.setText(text)
    label.setVisible(bool(text))
    if text:
        label.setStyleSheet(
            "QLabel {"
            f"color: {STATUS_WARNING_TEXT};"
            f"background: {STATUS_WARNING_BG};"
            "border: 1px solid #f0d48a;"
            "border-radius: 4px;"
            "padding: 8px;"
            "}"
        )
    else:
        label.setStyleSheet("")


def format_datum(value: date | datetime | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        value = value.date()
    return f"{value.day}. {value.month}. {value.year}"


def nazev_bloku(blok: BlokVerze) -> str:
    if blok.poradi == PORADI_PRVOTNIHO_ZAZNAMU or blok.druh == DRUH_PRVOTNI:
        return "Prvotní záznam"
    return f"Aktualizace č. {blok.poradi}"


def zahlavi_bloku(blok: BlokVerze) -> str:
    stav = NAZVY_STAVU.get(blok.stav, blok.stav)
    return (
        f"{nazev_bloku(blok)}"
        f" · Založeno {format_datum(blok.zalozeno)}"
        f" · {stav}"
        f" · {blok.splnene}/{blok.relevantni}"
    )


def blok_je_rozbaleny(blok: BlokVerze) -> bool:
    """Splněné, zrušené a přesunuté bloky začínají sbalené."""
    if blok.stav in _STAVY_SBALENE:
        return False
    if blok.relevantni > 0 and blok.splnene >= blok.relevantni:
        return False
    return True


def druh_stavu_verze(stav: str) -> str:
    return DRUH_PRO_STAV_VERZE.get(stav, "pending")


def souhrn_z_textu(texty: list[str]) -> tuple[str, str]:
    """Souhrnný stav skupiny ze stávajících stavových pruhů."""
    ciste = [text.strip() for text in texty if text.strip()]
    if not ciste:
        return "Bez povinného termínu", "neutral"
    if any(text == "Po termínu" for text in ciste):
        return "Po termínu", "overdue"
    if ciste and all(
        text.startswith("✔") or text == "Podklady odeslány." for text in ciste
    ):
        return "Splněno", "done"
    if ciste and all(
        "zatím není povinné" in text
        or text
        in {
            "Povinnost dosud nevznikla.",
            "Povinnost se nevztahuje.",
            "Úseky DPN nelze spočítat. Povinnost podkladů se neodvozuje.",
        }
        for text in ciste
    ):
        return "Bez povinného termínu", "neutral"
    return "Nevyřízeno", "pending"


def podrobnosti_bloku(blok: BlokVerze) -> str:
    return f"Založeno {format_datum(blok.zalozeno)} · {blok.splnene}/{blok.relevantni}"


class _ZahlaviBloku(QFrame):
    kliknuto = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("RecordBlockHeader")
        self.setProperty("recordHeader", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._neutralni = False
        self._navazuje_dolu = False
        self._kresli()

    def nastav_navaznost(self, navazuje_dolu: bool) -> None:
        self._navazuje_dolu = navazuje_dolu
        self._kresli()

    def nastav_neutralni(self, neutralni: bool) -> None:
        self._neutralni = neutralni
        self._kresli()

    def _kresli(self) -> None:
        spodni = "0" if self._navazuje_dolu else "4px"
        if self._neutralni:
            pozadi = "#f3f4f6"
            okraj = "#d1d5db"
            hover = "#e5e7eb"
        else:
            pozadi = "#e8eef5"
            okraj = "#b7c3d0"
            hover = "#d9e3ef"
        self.setStyleSheet(
            "QFrame[recordHeader=\"true\"] {"
            f"background: {pozadi};"
            f"border: 1px solid {okraj};"
            f"border-radius: 4px 4px {spodni} {spodni};"
            "}"
            f"QFrame[recordHeader=\"true\"]:hover {{ background: {hover}; }}"
        )

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.kliknuto.emit()
        super().mouseReleaseEvent(event)


class _TeloBloku(QWidget):
    """Ohraničení obsahu bez stylu, který by změnil vzhled formulářů."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("RecordBlockBody")
        self.setProperty("recordBlockBody", True)
        self._barva_okraje = QColor("#b7c3d0")

    def nastav_barvu_okraje(self, barva: str) -> None:
        self._barva_okraje = QColor(barva)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.maximumHeight() == 0 or not self.isVisible():
            return
        painter = QPainter(self)
        pen = QPen(self._barva_okraje)
        pen.setWidth(2)
        painter.setPen(pen)
        pravy = self.width() - 2
        dolni = self.height() - 2
        painter.drawLine(1, 0, 1, dolni)
        painter.drawLine(pravy, 0, pravy, dolni)
        painter.drawLine(0, dolni, self.width() - 1, dolni)


class RozbalovaciBlok(QWidget):
    """Rozbalovací blok se šipkou. Sbalený obsah nezabírá místo."""

    zmena_rozbaleni = Signal(bool)

    def __init__(
        self,
        *,
        oznaceni: str,
        stav: str,
        druh: str,
        rozbaleny: bool,
        podrobnosti: str = "",
        zobrazit_odznak: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("RecordBlock")
        self._oznaceni = oznaceni
        self._rozbaleny = rozbaleny

        self.zahlavi = _ZahlaviBloku()
        radek = QHBoxLayout(self.zahlavi)
        radek.setContentsMargins(10, 8, 10, 8)
        radek.setSpacing(8)

        self._sipka = QLabel("▼" if rozbaleny else "▶")
        self._sipka.setStyleSheet("font-weight: bold; color: #1f2937;")
        nadpis = f"{oznaceni} · {podrobnosti}" if podrobnosti else oznaceni
        self._nadpis = QLabel(nadpis)
        self._nadpis.setWordWrap(True)
        self._nadpis.setStyleSheet("font-weight: bold; color: #1f2937;")
        self.odznak = QLabel(stav)
        self.odznak.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.odznak.setMinimumHeight(26)
        self.odznak.setStyleSheet(STYL_STAVU[druh])
        for widget in (self._sipka, self._nadpis, self.odznak):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        radek.addWidget(self._sipka)
        radek.addWidget(self._nadpis, 1)
        if zobrazit_odznak:
            radek.addWidget(self.odznak)
        else:
            self.odznak.hide()

        self.obsah = _TeloBloku()
        self._obsah_layout = QVBoxLayout(self.obsah)
        self._obsah_layout.setContentsMargins(8, 8, 8, 8)
        self._obsah_layout.setSpacing(8)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.zahlavi)
        layout.addWidget(self.obsah)
        self.zahlavi.kliknuto.connect(self.prepnout)
        self._aplikuj_rozbaleni(rozbaleny)

    def pridej(self, widget: QWidget) -> None:
        self._obsah_layout.addWidget(widget)

    def nastav_neutralni_zobrazeni(self) -> None:
        """Šedé záhlaví a okraj. Stavový odznak si ponechá vlastní styl."""
        self.zahlavi.nastav_neutralni(True)
        self.obsah.nastav_barvu_okraje("#d1d5db")
        self.obsah.setStyleSheet("QWidget#RecordBlockBody { background: #f8f9fa; }")
        self._sipka.setStyleSheet("font-weight: bold; color: #334155;")
        self._nadpis.setStyleSheet("font-weight: bold; color: #1f2937;")

    def oznaceni(self) -> str:
        return self._oznaceni

    def text_zahlavi(self) -> str:
        return self._nadpis.text()

    def je_rozbaleny(self) -> bool:
        return self._rozbaleny

    def nastav_rozbaleni(self, rozbaleny: bool) -> None:
        if self._rozbaleny == bool(rozbaleny):
            return
        self._aplikuj_rozbaleni(bool(rozbaleny))

    def prepnout(self) -> None:
        self._aplikuj_rozbaleni(not self._rozbaleny)

    def _aplikuj_rozbaleni(self, rozbaleny: bool) -> None:
        self._rozbaleny = rozbaleny
        self._sipka.setText("▼" if rozbaleny else "▶")
        self.zahlavi.nastav_navaznost(rozbaleny)
        self.obsah.setVisible(rozbaleny)
        self.obsah.setMaximumHeight(16777215 if rozbaleny else 0)
        self.zmena_rozbaleni.emit(rozbaleny)


class ObtekajiciVolby(QWidget):
    """Řada přepínačů, která se při úzkém okně zalamuje na další řádky."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._polozky: list[QWidget] = []
        self._mezera = 8
        self._mezera_radku = 4
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setMinimumWidth(0)

    def pridej(self, widget: QWidget) -> None:
        widget.setParent(self)
        self._polozky.append(widget)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._rozmisti(max(width, 1), kresli=False)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        if not self._polozky:
            return QSize(0, 0)
        return QSize(
            max(polozka.sizeHint().width() for polozka in self._polozky),
            max(polozka.sizeHint().height() for polozka in self._polozky),
        )

    def sizeHint(self) -> QSize:  # noqa: N802
        if not self._polozky:
            return QSize(0, 0)
        sirka = sum(polozka.sizeHint().width() for polozka in self._polozky)
        sirka += self._mezera * max(len(self._polozky) - 1, 0)
        return QSize(sirka, self._rozmisti(max(sirka, 1), kresli=False))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rozmisti(max(self.width(), 1), kresli=True)

    def _rozmisti(self, width: int, *, kresli: bool) -> int:
        x = y = 0
        vyska_radku = 0
        for polozka in self._polozky:
            hint = polozka.sizeHint()
            if x > 0 and x + hint.width() > width:
                x = 0
                y += vyska_radku + self._mezera_radku
                vyska_radku = 0
            if kresli:
                polozka.setGeometry(x, y, hint.width(), hint.height())
            x += hint.width() + self._mezera
            vyska_radku = max(vyska_radku, hint.height())
        return y + vyska_radku


class DvaSloupce(QWidget):
    """Dva sloupce formulářů. Při úzkém okně se seřadí pod sebe."""

    def __init__(
        self,
        levy: list[QWidget],
        pravy: list[QWidget],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._levy = list(levy)
        self._pravy = list(pravy)
        self._dva: bool | None = None
        self._mrizka = QGridLayout(self)
        self._mrizka.setContentsMargins(0, 0, 0, 0)
        self._mrizka.setSpacing(8)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._preloz(True)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._vyska(width)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._preloz(self.width() >= self._prah())

    def prepocitat(self) -> None:
        rozlozeni = self.layout()
        if rozlozeni is not None:
            rozlozeni.invalidate()
        self.updateGeometry()

    def _prah(self) -> int:
        levy = max((widget.minimumSizeHint().width() for widget in self._levy), default=0)
        pravy = max((widget.minimumSizeHint().width() for widget in self._pravy), default=0)
        return levy + pravy + self._mrizka.spacing() + 8

    def _preloz(self, dva: bool) -> None:
        if dva == self._dva:
            return
        while self._mrizka.count():
            self._mrizka.takeAt(0)
        if dva:
            for index, widget in enumerate(self._levy):
                self._mrizka.addWidget(widget, index, 0)
            for index, widget in enumerate(self._pravy):
                self._mrizka.addWidget(widget, index, 1)
        else:
            for index, widget in enumerate(self._levy + self._pravy):
                self._mrizka.addWidget(widget, index, 0, 1, 2)
        self._dva = dva
        self.updateGeometry()

    def _vyska(self, width: int) -> int:
        if width >= self._prah() and self._levy and self._pravy:
            sloupec = max(width // 2 - self._mrizka.spacing(), 1)
            return max(self._vyska_sloupce(self._levy, sloupec), self._vyska_sloupce(self._pravy, sloupec))
        return self._vyska_sloupce(self._levy + self._pravy, width)

    def _vyska_sloupce(self, widgety: list[QWidget], width: int) -> int:
        vyska = 0
        for widget in widgety:
            if widget.hasHeightForWidth():
                vyska += widget.heightForWidth(width)
            else:
                vyska += widget.sizeHint().height()
        if len(widgety) > 1:
            vyska += self._mrizka.spacing() * (len(widgety) - 1)
        return vyska


class PrilepeneZahlavi(_ZahlaviBloku):
    """Záhlaví bloku, které při rolování zůstává na horním okraji."""

    def __init__(self, scroll: QScrollArea, bloky: list[RozbalovaciBlok]) -> None:
        super().__init__(scroll.viewport())
        self.setProperty("stickyRecordHeader", True)
        self._scroll = scroll
        self._bloky = list(bloky)
        self._aktivni: RozbalovaciBlok | None = None
        radek = QHBoxLayout(self)
        radek.setContentsMargins(10, 8, 10, 8)
        radek.setSpacing(8)
        self._sipka = QLabel("▼")
        self._sipka.setStyleSheet("font-weight: bold; color: #1f2937;")
        self._nadpis = QLabel()
        self._nadpis.setWordWrap(True)
        self._nadpis.setStyleSheet("font-weight: bold; color: #1f2937;")
        self._odznak = QLabel()
        self._odznak.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._odznak.setMinimumHeight(26)
        for widget in (self._sipka, self._nadpis, self._odznak):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        radek.addWidget(self._sipka)
        radek.addWidget(self._nadpis, 1)
        radek.addWidget(self._odznak)
        self.kliknuto.connect(self._prepnout_aktivni)
        scroll.verticalScrollBar().valueChanged.connect(self.obnov)
        scroll.verticalScrollBar().rangeChanged.connect(self.obnov)
        scroll.viewport().installEventFilter(self)
        for blok in self._bloky:
            blok.zmena_rozbaleni.connect(self.obnov)
        self.hide()

    def nastav_bloky(self, bloky: list[RozbalovaciBlok]) -> None:
        for blok in self._bloky:
            try:
                blok.zmena_rozbaleni.disconnect(self.obnov)
            except (RuntimeError, TypeError):
                pass
        self._bloky = list(bloky)
        for blok in self._bloky:
            blok.zmena_rozbaleni.connect(self.obnov)
        self.obnov()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self._scroll.viewport() and event.type() in {
            QEvent.Type.Resize,
            QEvent.Type.Show,
        }:
            self.obnov()
        return False

    def _prepnout_aktivni(self) -> None:
        if self._aktivni is not None:
            self._aktivni.prepnout()

    def obnov(self, *_args) -> None:
        viewport = self._scroll.viewport()
        obsah = self._scroll.widget()
        if obsah is None or not viewport.isVisible():
            self.hide()
            return
        scroll_y = self._scroll.verticalScrollBar().value()
        kandidat: RozbalovaciBlok | None = None
        for blok in self._bloky:
            if blok.isHidden() or not blok.je_rozbaleny() or blok.height() <= blok.zahlavi.height():
                continue
            top = blok.mapTo(obsah, QPoint(0, 0)).y()
            bottom = top + blok.height()
            if top + blok.zahlavi.height() <= scroll_y < bottom:
                kandidat = blok
        if kandidat is None:
            self.hide()
            self._aktivni = None
            return
        self._aktivni = kandidat
        self.nastav_neutralni(kandidat.zahlavi._neutralni)
        self._sipka.setText(kandidat._sipka.text())
        self._nadpis.setText(kandidat.text_zahlavi())
        self._odznak.setText(kandidat.odznak.text())
        self._odznak.setStyleSheet(kandidat.odznak.styleSheet())
        self.adjustSize()
        vyska = max(self.sizeHint().height(), kandidat.zahlavi.height())
        top = kandidat.mapTo(obsah, QPoint(0, 0)).y()
        bottom = top + kandidat.height()
        y = 0
        if bottom < scroll_y + vyska:
            y = bottom - scroll_y - vyska
        okraj = 10
        self.setGeometry(okraj, y, max(0, viewport.width() - 2 * okraj), vyska)
        self.show()
        self.raise_()


def vytvor_nahled():
    """Celý dialog Administrace úrazu s ukázkovými údaji v dočasné databázi."""
    import json
    from unittest.mock import patch

    from core.database.database_initializer import initialize_database
    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_OIP_OBU_OHLASENI,
        OBLIGATION_OIP_OBU_ZASLANI,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog

    initialize_database()
    with patch.multiple(
        "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
        employer_union_organization_active=lambda: True,
        employer_bozp_representative_active=lambda: False,
    ):
        accident = accident_service.create_accident(
            jmeno_prijmeni="Jan Novák",
            accident_date=date(2026, 3, 2),
            druh_urazu="závažný pracovní úraz",
            dpn_od=date(2026, 3, 2),
            dpn_do=date(2026, 3, 20),
            podezreni_trestny_cin="ANO",
        )
        investigation_service.save_zajisteni_dukazu(
            accident.id,
            json.dumps(
                {
                    "admin_setreni_jmeno": "Eva Malá",
                    "admin_setreni_funkce": "technik BOZP",
                    "admin_zahajeni": "2026-03-02",
                    "admin_ohlaseni": [
                        {
                            "key": OBLIGATION_OIP_OBU_OHLASENI,
                            "datum": "2026-03-03",
                            "cas": "08:40",
                            "zpusob": "Portál SÚIP",
                            "upresneni": "podání 4581",
                        }
                    ],
                    "admin_zaslani": [
                        {
                            "key": OBLIGATION_OIP_OBU_ZASLANI,
                            "datum": "2026-03-04",
                            "cas": "09:10",
                            "zpusob": "Portál SÚIP",
                            "upresneni": "podání 4590",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
        )
        dialog = SetreniDialog(accident=accident, nahled_rozlozeni=True)
    dialog.setObjectName("RecordVersionPreview")
    dialog.resize(1100, 820)
    return dialog
