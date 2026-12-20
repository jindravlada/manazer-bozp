"""Stránka modulu Statistiky a přehledy.

Společné filtry platí pro analytické záložky. Nastavení a struktura
zaměstnanců je nezobrazují. Souhrnný přehled zůstává z etapy 12.1.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from PySide6.QtCore import QDate
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from moduly.audity.ui.wrapping_toolbar import WrappingToolbar, follow_visible_width
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.prehled import (
    PREDNASTAVENI_AKTUALNI_MESIC,
    PREDNASTAVENI_AKTUALNI_ROK,
    PREDNASTAVENI_POSLEDNICH_12,
    PREDNASTAVENI_PREDCHOZI_MESIC,
    PREDNASTAVENI_PREDCHOZI_ROK,
    dostupne_profily,
    obdobi_prednastaveni,
    vychozi_obdobi,
)
from moduly.statistiky.sluzby.snimek_evidence import (
    drzet_snimek_evidence,
    drzeny_snimek_evidence,
    nacti_snimek_evidence,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
)
from moduly.statistiky.jadro.export_model import (
    PREHLED_ANALYZY,
    PREHLED_CASOVE,
    PREHLED_KVALITA,
    PREHLED_NEMOCI,
    PREHLED_SOUHRN,
    PREHLED_STRUKTURA,
    PREHLED_VYSETROVANI,
    MistniVolbyExportu,
)
from moduly.statistiky.sluzby.export_statistik import vychozi_volby
from moduly.statistiky.ui.analyzy_urazovosti import AnalyzyUrazovostiPanel
from moduly.statistiky.ui.casove_analyzy import CasoveAnalyzyPanel
from moduly.statistiky.ui.export_dialog import ZALOZKA_NA_PREHLED, ExportStatistikDialog
from moduly.statistiky.ui.kvalita_dat import KvalitaDatPanel
from moduly.statistiky.ui.nemoci_souvisejici import NemociSouvisejiciPanel
from moduly.statistiky.ui.vysetrovani_opatreni import VysetrovaniOpatreniPanel
from moduly.statistiky.ui.nastaveni_statistik import NastaveniStatistikPanel
from moduly.statistiky.ui.souhrnny_prehled import SouhrnnyPrehledPanel
from moduly.statistiky.ui.struktura_zamestnancu import StrukturaZamestnancuPanel
from moduly.statistiky.ui.zalozky_aktualni import ZalozkyAktualniStranky

ZALOZKY = (
    "Souhrnný přehled",
    "Nastavení",
    "Časové analýzy",
    "Analýzy úrazovosti",
    "Vyšetřování a opatření",
    "Nemoci související s prací",
    "Struktura zaměstnanců",
    "Kvalita dat",
)
_BEZ_FILTRU = frozenset({"Nastavení", "Struktura zaměstnanců"})
_VYPOCITANE_ZALOZKY = (
    "Souhrnný přehled",
    "Časové analýzy",
    "Analýzy úrazovosti",
    "Vyšetřování a opatření",
    "Nemoci související s prací",
    "Struktura zaměstnanců",
    "Kvalita dat",
)


def _qdate(den: date) -> QDate:
    return QDate(den.year, den.month, den.day)


def _z_qdate(hodnota: QDate) -> date:
    return date(hodnota.year(), hodnota.month(), hodnota.day())


class StatistikyPage(QWidget):
    def __init__(self, dnes: date | None = None) -> None:
        super().__init__()
        self._dnes = dnes or date.today()
        self._profily: tuple[StatistickyProfil, ...] = ()

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.nadpis = QLabel("Statistiky a přehledy")
        self.nadpis.setObjectName("PageTitle")
        self.nadpis.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.export_btn = QPushButton("Export")
        zahlavi = QHBoxLayout()
        zahlavi.addWidget(self.nadpis)
        zahlavi.addStretch()
        zahlavi.addWidget(self.export_btn)
        layout.addLayout(zahlavi)

        self.ovladani = WrappingToolbar()
        self.od = QDateEdit()
        self.do = QDateEdit()
        self.rozhodny = QDateEdit()
        for pole in (self.od, self.do, self.rozhodny):
            pole.setCalendarPopup(True)
            pole.setDisplayFormat("dd.MM.yyyy")
        vychozi = vychozi_obdobi(self._dnes)
        self.od.setDate(_qdate(vychozi.zacatek))
        self.do.setDate(_qdate(vychozi.konec))
        self.rozhodny.setDate(_qdate(self._dnes))

        self.predvolba = QComboBox()
        self.predvolba.addItem("Časová předvolba", "")
        self.predvolba.addItem("Aktuální rok", PREDNASTAVENI_AKTUALNI_ROK)
        self.predvolba.addItem("Předchozí rok", PREDNASTAVENI_PREDCHOZI_ROK)
        self.predvolba.addItem("Aktuální měsíc", PREDNASTAVENI_AKTUALNI_MESIC)
        self.predvolba.addItem("Předchozí měsíc", PREDNASTAVENI_PREDCHOZI_MESIC)
        self.predvolba.addItem("Posledních 12 měsíců", PREDNASTAVENI_POSLEDNICH_12)

        self.zdroj = QComboBox()
        self.zdroj.addItem("Společné vyhodnocení", REZIM_SPOLECNA)
        self.zdroj.addItem("Pouze živá evidence", REZIM_ZIVA)
        self.zdroj.addItem("Pouze historická evidence", REZIM_HISTORICKA)

        self.profil = QComboBox()
        self.prepocitat_btn = QPushButton("Přepočítat")
        self.prepocitat_btn.setObjectName("PrimaryButton")

        for popisek, widget in (
            ("Od", self.od),
            ("Do", self.do),
            ("Rozhodné datum", self.rozhodny),
            ("Předvolba", self.predvolba),
            ("Zdroj evidence", self.zdroj),
            ("Metodický profil", self.profil),
        ):
            obal = QWidget()
            radek = QHBoxLayout(obal)
            radek.setContentsMargins(0, 0, 0, 0)
            radek.addWidget(QLabel(popisek))
            radek.addWidget(widget)
            self.ovladani.add_widget(obal)
        self.ovladani.add_widget(self.prepocitat_btn)
        layout.addWidget(self.ovladani)

        self.tabs = ZalozkyAktualniStranky()
        self.tabs.setUsesScrollButtons(True)
        self.souhrn = SouhrnnyPrehledPanel(self._dnes)
        self.nastaveni = NastaveniStatistikPanel(self._dnes, po_ulozeni=self.refresh)
        self.casove = CasoveAnalyzyPanel()
        self.analyzy = AnalyzyUrazovostiPanel()
        self.vysetrovani = VysetrovaniOpatreniPanel()
        self.nemoci = NemociSouvisejiciPanel(po_ulozeni=self.refresh)
        self.struktura = StrukturaZamestnancuPanel(self._dnes)
        self.kvalita = KvalitaDatPanel(
            self._dnes,
            po_ulozeni=self.refresh,
            po_zmene_oblasti=self._prizpusobit_filtry,
        )
        self.tabs.addTab(self.souhrn, ZALOZKY[0])
        self.tabs.addTab(self.nastaveni, ZALOZKY[1])
        self.tabs.addTab(self.casove, ZALOZKY[2])
        self.tabs.addTab(self.analyzy, ZALOZKY[3])
        self.tabs.addTab(self.vysetrovani, ZALOZKY[4])
        self.tabs.addTab(self.nemoci, ZALOZKY[5])
        self.tabs.addTab(self.struktura, ZALOZKY[6])
        self.tabs.addTab(self.kvalita, ZALOZKY[7])
        layout.addWidget(self.tabs, 1)

        self.predvolba.currentIndexChanged.connect(self._pouzit_predvolbu)
        self.prepocitat_btn.clicked.connect(self.refresh)
        self.export_btn.clicked.connect(self.otevrit_export)
        self.tabs.currentChanged.connect(self._zmena_zalozky)
        self.nastaveni.tabs.currentChanged.connect(self._zmena_podzalozky_nastaveni)
        self._prijata_zalozka = self.tabs.currentIndex()
        self._snimek = None
        self._parametry: dict[str, object] | None = None
        self._aktualni_zalozky: set[str] = set()
        self._napojit_prekresleni()
        self._prizpusobit_rezim()
        self.refresh()

    @property
    def stav_prehledu(self) -> QLabel:
        return self.souhrn.stav_prehledu

    @property
    def _karty(self):
        return self.souhrn._karty

    @property
    def _dalsi(self):
        return self.souhrn._dalsi

    @property
    def graf_urazu(self):
        return self.souhrn.graf_urazu

    @property
    def graf_cetnosti(self):
        return self.souhrn.graf_cetnosti

    @property
    def graf_dnu(self):
        return self.souhrn.graf_dnu

    @property
    def graf_organizace(self):
        return self.souhrn.graf_organizace

    @property
    def _karty_mrizka(self):
        return self.souhrn._karty_mrizka

    def _rozmistnit(self) -> None:
        if self.souhrn.isVisible() and self.souhrn.width() > 1:
            sirka = self.souhrn.width()
        else:
            sirka = self.width()
        if sirka <= 1:
            return
        self.souhrn._rozmistnit(sirka)

    def _prizpusobit_rezim(self) -> None:
        tmavy = self.palette().window().color().lightness() < 128
        if tmavy:
            self.setStyleSheet(
                "QLabel#PageTitle, QLabel#SectionTitle { color: #f3f4f6; }"
                "QLabel#MutedText, QLabel#InfoText { color: #d1d5db; }"
            )
        else:
            self.setStyleSheet("")

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        follow_visible_width(self.ovladani, self)
        self._prizpusobit_rezim()
        self._upravit_vysku_nastaveni()
        self._rozmistnit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._upravit_vysku_nastaveni()
        self._rozmistnit()

    def _vyska_viewportu(self) -> int:
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                return parent.viewport().height()
            parent = parent.parentWidget()
        return self.height()

    def _upravit_vysku_nastaveni(self) -> None:
        if ZALOZKY[self.tabs.currentIndex()] != "Nastavení":
            if self.tabs.maximumHeight() != 16777215:
                self.tabs.setMaximumHeight(16777215)
            return
        zahlavi = max(self.nadpis.height(), self.export_btn.height()) + self.layout().contentsMargins().top()
        zahlavi += self.layout().contentsMargins().bottom() + self.layout().spacing()
        dostupna = max(1, self._vyska_viewportu() - zahlavi)
        panel = self.nastaveni.tabs.currentWidget()
        obsah = self.nastaveni.tabs.tabBar().sizeHint().height() + 8
        if panel is not None:
            obsah += max(panel.minimumSizeHint().height(), panel.sizeHint().height())
        cil = dostupna if obsah <= dostupna else obsah
        if self.tabs.maximumHeight() != cil:
            self.tabs.setMaximumHeight(cil)

    def has_unsaved_changes(self) -> bool:
        return self.nastaveni.has_unsaved_changes() or self.nemoci.has_unsaved_changes()

    def confirm_leave(self) -> bool:
        return self.nastaveni.confirm_leave() and self.nemoci.confirm_leave()

    def otevrit_export(self) -> None:
        self.refresh()
        nazev = ZALOZKY[self.tabs.currentIndex()]
        dialog = ExportStatistikDialog(
            zacatek=_z_qdate(self.od.date()),
            konec=_z_qdate(self.do.date()),
            rozhodny_den=_z_qdate(self.rozhodny.date()),
            rezim=self.zdroj.currentData(),
            profil=self._vybrany_profil(),
            den_struktury=self._dnes,
            den_kvality_zamestnancu=self._dnes,
            aktualni_prehled=ZALOZKA_NA_PREHLED.get(nazev, PREHLED_SOUHRN),
            volby_prehledu=self._volby_exportu(),
            parent=self,
        )
        dialog.exec()

    def _volby_exportu(self) -> dict[str, MistniVolbyExportu]:
        oblast = self.kvalita.oblast.currentData()
        return {
            PREHLED_SOUHRN: vychozi_volby(PREHLED_SOUHRN),
            PREHLED_CASOVE: MistniVolbyExportu(
                zobrazeni=self.casove.zobrazeni.currentData(),
                ukazatel=self.casove.ukazatel.currentData(),
                cleneni=self.casove.cleneni.currentData(),
            ),
            PREHLED_ANALYZY: MistniVolbyExportu(
                zobrazeni=self.analyzy.zobrazeni.currentData(),
                ukazatel=self.analyzy.ukazatel.currentData(),
                cleneni=self.analyzy.cleneni.currentData(),
                druhe_cleneni=self.analyzy.druhe_cleneni.currentData(),
            ),
            PREHLED_VYSETROVANI: MistniVolbyExportu(
                zobrazeni=self.vysetrovani.zobrazeni.currentData(),
            ),
            PREHLED_NEMOCI: MistniVolbyExportu(
                zobrazeni=self.nemoci.prehled.zobrazeni.currentData(),
                ukazatel=self.nemoci.prehled.ukazatel.currentData(),
            ),
            PREHLED_STRUKTURA: MistniVolbyExportu(
                zobrazeni=self.struktura.zobrazeni.currentData(),
            ),
            PREHLED_KVALITA: MistniVolbyExportu(oblast=oblast, zobrazeni=oblast),
        }

    def refresh(self) -> None:
        self._zneplatnit_vysledky()
        self._naplnit_profily()
        self.nastaveni.nacist()
        self._parametry = dict(
            zacatek=_z_qdate(self.od.date()),
            konec=_z_qdate(self.do.date()),
            rozhodny_den=_z_qdate(self.rozhodny.date()),
            rezim=self.zdroj.currentData(),
            profil=self._vybrany_profil(),
        )
        self._snimek = nacti_snimek_evidence()
        self._zajistit_zalozku(ZALOZKY[self.tabs.currentIndex()], vzdy=True)

    def _zneplatnit_vysledky(self) -> None:
        self._aktualni_zalozky.clear()
        self._uvolnit_snimek()
        aktivni = ZALOZKY[self.tabs.currentIndex()]
        panely = {
            "Souhrnný přehled": self.souhrn,
            "Časové analýzy": self.casove,
            "Analýzy úrazovosti": self.analyzy,
            "Vyšetřování a opatření": self.vysetrovani,
            "Nemoci související s prací": self.nemoci,
            "Struktura zaměstnanců": self.struktura,
            "Kvalita dat": self.kvalita,
        }
        for nazev, panel in panely.items():
            if nazev != aktivni:
                panel.zneplatnit()

    def _zajistit_zalozku(self, nazev: str, *, vzdy: bool = False) -> None:
        if nazev == "Nastavení":
            self.nastaveni.nacist()
            return
        if nazev not in _VYPOCITANE_ZALOZKY:
            return
        if not vzdy and nazev in self._aktualni_zalozky and nazev != "Struktura zaměstnanců":
            return
        if self._parametry is None:
            return
        if self._snimek is None:
            self._snimek = nacti_snimek_evidence()
        with self._pouzit_snimek():
            if nazev == "Souhrnný přehled":
                self.souhrn.refresh(**self._parametry)
            elif nazev == "Časové analýzy":
                self.casove.refresh(**self._parametry)
            elif nazev == "Analýzy úrazovosti":
                self.analyzy.refresh(**self._parametry)
            elif nazev == "Vyšetřování a opatření":
                self.vysetrovani.refresh(**self._parametry)
            elif nazev == "Nemoci související s prací":
                self.nemoci.refresh(**self._parametry)
            elif nazev == "Struktura zaměstnanců":
                self.struktura.refresh()
            elif nazev == "Kvalita dat":
                self.kvalita.refresh(**self._parametry)
        self._aktualni_zalozky.add(nazev)

    def _uvolnit_snimek(self) -> None:
        if drzeny_snimek_evidence() is self._snimek:
            drzet_snimek_evidence(None)
        self._snimek = None

    @contextmanager
    def _pouzit_snimek(self) -> Iterator[None]:
        if self._snimek is None:
            yield
            return
        predchozi = drzeny_snimek_evidence()
        drzet_snimek_evidence(self._snimek)
        try:
            yield
        finally:
            drzet_snimek_evidence(predchozi)

    def _napojit_prekresleni(self) -> None:
        for panel in (
            self.casove,
            self.analyzy,
            self.vysetrovani,
            self.nemoci.prehled,
            self.kvalita,
            self.struktura,
        ):
            puvodni = panel._prekreslit

            def _obal(*args, _puvodni=puvodni, **kwargs):
                with self._pouzit_snimek():
                    return _puvodni(*args, **kwargs)

            panel._prekreslit = _obal

    def _naplnit_profily(self) -> None:
        aktualni = self.profil.currentData()
        self._profily = dostupne_profily()
        self.profil.blockSignals(True)
        self.profil.clear()
        for profil in self._profily:
            self.profil.addItem(profil.nazev, profil.identifikator)
        if aktualni is not None:
            index = self.profil.findData(aktualni)
            if index >= 0:
                self.profil.setCurrentIndex(index)
        self.profil.blockSignals(False)

    def _vybrany_profil(self) -> StatistickyProfil:
        identifikator = self.profil.currentData()
        for profil in self._profily:
            if profil.identifikator == identifikator:
                return profil
        return self._profily[0]

    def _pouzit_predvolbu(self) -> None:
        klic = self.predvolba.currentData()
        if not klic:
            return
        obdobi = obdobi_prednastaveni(klic, self._dnes)
        self.od.setDate(_qdate(obdobi.zacatek))
        self.do.setDate(_qdate(obdobi.konec))
        self.refresh()

    def _zmena_zalozky(self, index: int) -> None:
        if (
            ZALOZKY[self._prijata_zalozka] == "Nastavení"
            and index != self._prijata_zalozka
            and not self.nastaveni.confirm_leave()
        ):
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(self._prijata_zalozka)
            self.tabs.blockSignals(False)
            return
        if (
            ZALOZKY[self._prijata_zalozka] == "Nemoci související s prací"
            and index != self._prijata_zalozka
            and not self.nemoci.confirm_leave()
        ):
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(self._prijata_zalozka)
            self.tabs.blockSignals(False)
            return
        self._prijata_zalozka = index
        self._prizpusobit_filtry()
        self._upravit_vysku_nastaveni()
        self._zajistit_zalozku(ZALOZKY[index])
        if ZALOZKY[index] == "Souhrnný přehled":
            self._rozmistnit()

    def _prizpusobit_filtry(self) -> None:
        nazev = ZALOZKY[self.tabs.currentIndex()]
        skryt = nazev in _BEZ_FILTRU or (
            nazev == "Kvalita dat" and self.kvalita.oblast_zamestnancu()
        )
        self.ovladani.setVisible(not skryt)

    def _zmena_podzalozky_nastaveni(self, _index: int) -> None:
        self._upravit_vysku_nastaveni()
