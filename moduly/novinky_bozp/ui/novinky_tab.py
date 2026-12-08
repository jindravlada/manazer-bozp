"""Záložka se seznamem týdnů a úplným textem vybraného přehledu."""

from __future__ import annotations

import html
import json
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from moduly.novinky_bozp.constants import (
    ACTION_CHECK,
    AUTO_CHECK_LABEL,
    CATEGORY_LABELS,
    COL_ISSUED,
    COL_KIND,
    COL_PERIOD,
    COL_READ,
    COL_WEEK,
    COLUMN_HEADERS,
    DETAIL_EMPTY,
    FICTIONAL_BANNER,
    FICTIONAL_LABEL,
    ORDINARY_LABEL,
    READ_LABEL,
    STATUS_CHECKING,
    STATUS_EMPTY,
    STATUS_KEPT,
    STATUS_LABELS,
    STATUS_STORED,
    STATUS_UNCHANGED,
    UNREAD_LABEL,
)
from moduly.novinky_bozp.sluzby.plan import (
    PRAGUE,
    automaticka_kontrola_povolena,
    cekani_po_kontrole,
    nastav_automatickou_kontrolu,
    nyni,
    ocekavany_tyden,
    oznam_obsah,
    prestan_sledovat,
    rozhodni,
    sledovat_automatickou_kontrolu,
)
from moduly.novinky_bozp.sluzby.prijem import (
    STAV_BEZE_ZMENY,
    STAV_ULOZENO,
    STAV_ZACHOVAN,
    Prehled,
    Vysledek,
    je_fiktivni_prehled,
    nacti,
    nacti_prehledy,
    viditelne_prehledy,
    oznac_precteno,
    prectene_tydny,
    prijmi,
)

_ROLE_WEEK = Qt.ItemDataRole.UserRole
_LAYOUT_FORMAT = "manazer-bozp-novinky-rozlozeni"


def vychozi_uloziste() -> Path:
    from core.services.storage_service import storage_service

    return storage_service.base / "novinky"


class _Kontrola(QObject):
    hotovo = Signal(object)

    def __init__(self, uloziste: str, url: str | None, transport: str | None, timeout: float, today: str | None):
        super().__init__()
        self._uloziste = uloziste
        self._url = url
        self._transport = transport
        self._timeout = timeout
        self._today = today

    @Slot()
    def run(self) -> None:
        kwargs = {"timeout": self._timeout}
        if self._url is not None:
            kwargs["url"] = self._url
        if self._transport is not None:
            kwargs["transport"] = self._transport
        if self._today is not None:
            kwargs["today"] = date.fromisoformat(self._today)
        try:
            vysledek = prijmi(Path(self._uloziste), **kwargs)
        except Exception:
            vysledek = Vysledek(STAV_ZACHOVAN, nacti(Path(self._uloziste)).tydny)
        self.hotovo.emit(vysledek)


class NovinkyTab(QWidget):
    def __init__(
        self,
        parent=None,
        *,
        uloziste: Path | None = None,
        url: str | None = None,
        transport: str | None = None,
        timeout: float = 8.0,
        today: date | None = None,
    ):
        super().__init__(parent)
        self._uloziste = Path(uloziste) if uloziste is not None else vychozi_uloziste()
        self._url = url
        self._transport = transport
        self._timeout = timeout
        self._today = today
        self._prehledy: dict[str, Prehled] = {}
        self._obnovuji = False
        self._thread: QThread | None = None
        self._worker: _Kontrola | None = None
        self._plan_aktivni = False
        self._dalsi_kontrola = None
        self._cas = None
        self._opakovani = 0
        self._ohlasit = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tik)

        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        self.check_btn = QPushButton(ACTION_CHECK)
        self.check_btn.setObjectName("novinky-kontrola")
        self.auto_check = QCheckBox(AUTO_CHECK_LABEL)
        self.auto_check.setObjectName("novinky-automaticka-kontrola")
        self.auto_check.setChecked(automaticka_kontrola_povolena(self._uloziste))
        toolbar.addWidget(self.check_btn)
        toolbar.addWidget(self.auto_check)
        toolbar.addStretch()
        self.status = QLabel("")
        self.status.setObjectName("novinky-stav")
        self.status.setWordWrap(True)
        toolbar.addWidget(self.status, 1)
        layout.addLayout(toolbar)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setObjectName("novinky-splitter")
        self.splitter.setChildrenCollapsible(False)

        self.table = QTableWidget()
        self.table.setObjectName("novinky-prehledy")
        self.table.setColumnCount(len(COLUMN_HEADERS))
        self.table.setHorizontalHeaderLabels(COLUMN_HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(COL_WEEK, 150)
        self.table.setColumnWidth(COL_PERIOD, 210)
        self.table.setColumnWidth(COL_ISSUED, 110)
        self.table.setColumnWidth(COL_READ, 110)
        self.splitter.addWidget(self.table)

        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        self.banner = QLabel(FICTIONAL_BANNER)
        self.banner.setObjectName("novinky-fiktivni-upozorneni")
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet(
            "QLabel#novinky-fiktivni-upozorneni {"
            "background: #fff3cd; color: #5c4300; border: 1px solid #e0c36a;"
            "padding: 8px; font-weight: 600;"
            "}"
        )
        self.banner.hide()
        self.browser = QTextBrowser()
        self.browser.setObjectName("novinky-obsah")
        self.browser.setOpenExternalLinks(True)
        self.browser.setHtml(_odstavec(DETAIL_EMPTY))
        detail_layout.addWidget(self.banner)
        detail_layout.addWidget(self.browser, 1)
        self.splitter.addWidget(detail)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 2)
        layout.addWidget(self.splitter, 1)

        self.check_btn.clicked.connect(self.zkontrolovat)
        self.auto_check.toggled.connect(self._prepnout_automatiku)
        sledovat_automatickou_kontrolu(self._automatika_z_venku)
        self.table.itemSelectionChanged.connect(self._vyber)
        self.splitter.splitterMoved.connect(self._uloz_rozlozeni)
        self._obnov()
        self._obnov_rozlozeni()

    def spustit_plan(self, now=None) -> None:
        """Spustí tichou kontrolu mimo vlákno rozhraní. Samo se nespouští."""
        self._plan_aktivni = True
        self._cas = now or nyni
        self._tik()

    def zkontroluj_splatnost(self) -> None:
        """Lehká kontrola po probuzení. Bez sítě, dokud termín nenastal."""
        if not self._plan_aktivni:
            return
        if self._thread is not None and self._thread.isRunning():
            return
        if not (
            self.auto_check.isChecked()
            and automaticka_kontrola_povolena(self._uloziste)
        ):
            return
        deadline = self._dalsi_kontrola
        if deadline is None or self._cas() < deadline:
            return
        self._tik()

    def zkontrolovat(self, *, ohlasit: bool = True) -> None:
        if self._thread is not None and self._thread.isRunning():
            return
        self._dalsi_kontrola = None
        self._ohlasit = ohlasit
        self.check_btn.setEnabled(False)
        if ohlasit:
            self.status.setText(STATUS_CHECKING)
        den = self._den_kontroly()
        worker = _Kontrola(
            str(self._uloziste),
            self._url,
            self._transport,
            self._timeout,
            None if den is None else den.isoformat(),
        )
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.hotovo.connect(self._dokonceno)
        worker.hotovo.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        self._thread = thread
        self._worker = worker
        thread.start()

    def closeEvent(self, event) -> None:
        self._zastav()
        super().closeEvent(event)

    def _odloz_kontrolu(self, sekund: int) -> None:
        if sekund > 0:
            self._dalsi_kontrola = self._cas() + timedelta(seconds=sekund)
            self._timer.start(sekund * 1000)
        else:
            self._dalsi_kontrola = None
            self._timer.stop()

    def _zastav(self) -> None:
        self._plan_aktivni = False
        self._dalsi_kontrola = None
        self._timer.stop()
        prestan_sledovat(self._automatika_z_venku)
        thread = self._thread
        if thread is not None and thread.isRunning():
            thread.quit()
            thread.wait(3000)

    def _den_kontroly(self):
        if self._cas is not None:
            return self._cas().astimezone(PRAGUE).date()
        return self._today

    def _prepnout_automatiku(self, povoleno: bool) -> None:
        nastav_automatickou_kontrolu(self._uloziste, povoleno)
        if not self._plan_aktivni:
            return
        if povoleno:
            self._tik()
        else:
            self._odloz_kontrolu(0)

    def _automatika_z_venku(self, povoleno: bool) -> None:
        if self.auto_check.isChecked() == povoleno:
            return
        self.auto_check.blockSignals(True)
        self.auto_check.setChecked(povoleno)
        self.auto_check.blockSignals(False)
        if not self._plan_aktivni:
            return
        if povoleno:
            self._tik()
        else:
            self._odloz_kontrolu(0)

    def _tik(self) -> None:
        if not self._plan_aktivni:
            return
        if self._thread is not None and self._thread.isRunning():
            self._odloz_kontrolu(30)
            return
        povoleno = self.auto_check.isChecked() and automaticka_kontrola_povolena(self._uloziste)
        tydny = set(nacti(self._uloziste).tydny)
        rozhodnuti = rozhodni(self._cas(), povoleno=povoleno, ulozene_tydny=tydny)
        if rozhodnuti.kontrolovat:
            self.zkontrolovat(ohlasit=False)
            return
        self._odloz_kontrolu(rozhodnuti.cekat_sekund)

    def _naplanuj_po_kontrole(self, vysledek) -> None:
        if not self._plan_aktivni:
            return
        povoleno = self.auto_check.isChecked() and automaticka_kontrola_povolena(self._uloziste)
        tydny = set(getattr(vysledek, "tydny", ()) or ())
        stazeno = getattr(vysledek, "stav", "") in {STAV_ULOZENO, STAV_BEZE_ZMENY}
        chybi = ocekavany_tyden(self._cas()) not in tydny
        krok = self._opakovani
        if chybi:
            self._opakovani += 1
        else:
            self._opakovani = 0
        cekat = cekani_po_kontrole(
            self._cas(),
            povoleno=povoleno,
            ulozene_tydny=tydny,
            stazeno=stazeno,
            opakovani=krok,
        )
        if cekat > 0 and povoleno:
            self._odloz_kontrolu(cekat)
        else:
            self._odloz_kontrolu(0)

    @Slot(object)
    def _dokonceno(self, vysledek) -> None:
        self.check_btn.setEnabled(True)
        stav = getattr(vysledek, "stav", "")
        if self._ohlasit:
            if stav == STAV_ULOZENO:
                self.status.setText(STATUS_STORED)
            elif stav == STAV_BEZE_ZMENY:
                self.status.setText(STATUS_UNCHANGED)
            else:
                self.status.setText(STATUS_KEPT)
        elif stav == STAV_ULOZENO:
            self.status.setText(STATUS_STORED)
        self._obnov()
        self._naplanuj_po_kontrole(vysledek)
        oznam_obsah()

    def _obnov(self) -> None:
        vybrany = self._vybrany_tyden()
        try:
            prehledy = viditelne_prehledy(nacti_prehledy(self._uloziste))
            precteno = prectene_tydny(self._uloziste)
        except Exception:
            prehledy = ()
            precteno = frozenset()
        self._prehledy = {item.week_id: item for item in prehledy}
        self._obnovuji = True
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(len(prehledy))
            obnovit = -1
            bold = QFont()
            bold.setBold(True)
            normal = QFont()
            for row, prehled in enumerate(prehledy):
                precten = prehled.week_id in precteno
                font = normal if precten else bold
                hodnoty = (
                    _tyden_text(prehled.week_id),
                    f"{_datum(prehled.period_start)} – {_datum(prehled.period_end)}",
                    _datum(prehled.issued_at),
                    READ_LABEL if precten else UNREAD_LABEL,
                    FICTIONAL_LABEL if je_fiktivni_prehled(prehled) else ORDINARY_LABEL,
                )
                for column, text in enumerate(hodnoty):
                    cell = QTableWidgetItem(text)
                    cell.setFont(font)
                    if column == COL_WEEK:
                        cell.setData(_ROLE_WEEK, prehled.week_id)
                    self.table.setItem(row, column, cell)
                if prehled.week_id == vybrany:
                    obnovit = row
            if obnovit >= 0:
                self.table.selectRow(obnovit)
            elif self.table.rowCount() == 0:
                self._zobraz(None)
        finally:
            self.table.blockSignals(False)
            self._obnovuji = False
        if self.table.rowCount() == 0 and self.status.text() != STATUS_KEPT:
            self.status.setText(STATUS_EMPTY)
        elif obnovit >= 0:
            self._zobraz(self._prehledy.get(vybrany))

    def _vyber(self) -> None:
        if self._obnovuji:
            return
        week_id = self._vybrany_tyden()
        prehled = None if week_id is None else self._prehledy.get(week_id)
        if week_id is not None:
            try:
                oznac_precteno(self._uloziste, week_id)
            except OSError:
                pass
            self._oznac_radek_precteny(week_id)
            oznam_obsah()
        self._zobraz(prehled)

    def _oznac_radek_precteny(self, week_id: str) -> None:
        normal = QFont()
        for row in range(self.table.rowCount()):
            cell = self.table.item(row, COL_WEEK)
            if cell is None or cell.data(_ROLE_WEEK) != week_id:
                continue
            for column in range(self.table.columnCount()):
                item = self.table.item(row, column)
                if item is not None:
                    item.setFont(normal)
            stav = self.table.item(row, COL_READ)
            if stav is not None:
                stav.setText(READ_LABEL)
            return

    def _zobraz(self, prehled: Prehled | None) -> None:
        if prehled is None:
            self.banner.hide()
            self.browser.setHtml(_odstavec(DETAIL_EMPTY))
            return
        self.banner.setVisible(je_fiktivni_prehled(prehled))
        self.browser.setHtml(_html_prehledu(prehled))

    def _vybrany_tyden(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        cell = self.table.item(row, COL_WEEK)
        if cell is None:
            return None
        value = cell.data(_ROLE_WEEK)
        return value if isinstance(value, str) else None

    def _uloz_rozlozeni(self) -> None:
        sizes = self.splitter.sizes()
        if len(sizes) != 2 or min(sizes) <= 0:
            return
        try:
            if self._uloziste.is_symlink():
                return
            self._uloziste.mkdir(parents=True, exist_ok=True)
            path = self._uloziste / "rozlozeni.json"
            temporary = path.with_name(".rozlozeni.json.tmp")
            temporary.write_text(
                json.dumps({"format": _LAYOUT_FORMAT, "sizes": sizes}, sort_keys=True),
                encoding="utf-8",
            )
            temporary.replace(path)
        except OSError:
            return

    def _obnov_rozlozeni(self) -> None:
        path = self._uloziste / "rozlozeni.json"
        if not path.is_file() or path.is_symlink():
            return
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            sizes = payload.get("sizes")
            if payload.get("format") != _LAYOUT_FORMAT or type(sizes) is not list or len(sizes) != 2:
                return
            if not all(type(item) is int and item > 0 for item in sizes):
                return
            self.splitter.setSizes(sizes)
        except (OSError, json.JSONDecodeError, TypeError):
            return


def _tyden_text(week_id: str) -> str:
    year = week_id[:4]
    week = int(week_id[6:])
    return f"{week}. týden {year}"


def _datum(value: str) -> str:
    parsed = date.fromisoformat(value)
    return parsed.strftime("%d.%m.%Y")


def _odstavec(text: str) -> str:
    return f"<p>{html.escape(text)}</p>"


def _html_prehledu(prehled: Prehled) -> str:
    parts = [
        "<h2>",
        html.escape(_tyden_text(prehled.week_id)),
        "</h2>",
        _odstavec(
            f"Období {_datum(prehled.period_start)} – {_datum(prehled.period_end)}. "
            f"Vydáno {_datum(prehled.issued_at)}. "
            f"{STATUS_LABELS.get(prehled.status, prehled.status)}."
        ),
        "<h3>Upozornění</h3>",
        _odstavec(prehled.ai_notice),
    ]
    if prehled.status == "bez_podstatnych_novinek" and prehled.summary:
        parts.extend(["<h3>Shrnutí</h3>", _odstavec(prehled.summary)])
    for item in prehled.items:
        category = CATEGORY_LABELS.get(item.category, item.category)
        parts.extend(["<h3>", html.escape(item.title), "</h3>", _odstavec(category)])
        parts.append(_odstavec(item.text))
        parts.append("<p><b>Zdroj:</b> ")
        parts.append(html.escape(item.source_name))
        parts.append("<br>")
        parts.append(_odkaz(item.source_url))
        parts.append("<br>Zveřejněno ")
        parts.append(html.escape(_datum(item.published_at)))
        if item.effective_at:
            parts.append("<br>Účinnost ")
            parts.append(html.escape(_datum(item.effective_at)))
        parts.append("</p>")
        parts.extend(["<p><b>Praktický význam:</b> ", html.escape(item.practical_meaning), "</p>"])
        parts.extend(["<p><b>Doporučení:</b> ", html.escape(item.recommendation), "</p>"])
    return "".join(parts)


def _odkaz(url: str) -> str:
    safe = html.escape(url, quote=True)
    if url.startswith("https://") and " " not in url:
        return f'<a href="{safe}">{safe}</a>'
    return safe
