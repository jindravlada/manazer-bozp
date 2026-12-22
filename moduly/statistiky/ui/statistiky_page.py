"""Stránka modulu Statistiky a přehledy.

Společné filtry platí pro analytické záložky. Na záložkách bez těchto
filtrů zůstane horní řádek viditelný a neaktivní. Souhrnný přehled
zůstává z etapy 12.1.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, QEventLoop, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.widgets.long_operation_dialog import DEFAULT_DELAY_MS, LongOperationDialog
from core.widgets.long_operation_runner import LongOperationRunner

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
)
from moduly.statistiky.sluzby.vypocet_zalozky import (
    PozadavekVypoctuZalozky,
    VysledekVypoctuZalozky,
    spocitat_zalozku_ve_vlakne,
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
_NAZEV_PREPOCTU = "Přepočet statistik"
_ZPRAVA_NEPLATNE_OBDOBI = "Začátek sledovaného období nesmí být po jeho konci."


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
        self._generace = 0
        self._zobrazuji_vysledek = False
        self._posledni_stav = ""
        self._runner = LongOperationRunner(self)
        self._dialog: LongOperationDialog | None = None
        self._runner.succeeded.connect(self._po_vypoctu)
        self._runner.cancelled.connect(self._po_zruseni)
        self._runner.failed.connect(self._po_chybe)
        self._napojit_prekresleni()
        self._prizpusobit_rezim()
        self._naplnit_profily()
        self.nastaveni.nacist()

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

    def hideEvent(self, event) -> None:  # noqa: N802
        self._zrusit_vypocet()
        super().hideEvent(event)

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

    def _vyska_filtru(self) -> int:
        sirka = max(1, self.ovladani.width())
        vyska = self.ovladani.heightForWidth(sirka)
        if vyska > 0:
            return vyska
        return max(self.ovladani.minimumHeight(), self.ovladani.sizeHint().height())

    def _upravit_vysku_nastaveni(self) -> None:
        if ZALOZKY[self.tabs.currentIndex()] != "Nastavení":
            if self.tabs.maximumHeight() != 16777215:
                self.tabs.setMaximumHeight(16777215)
            return
        zahlavi = max(self.nadpis.height(), self.export_btn.height()) + self.layout().contentsMargins().top()
        zahlavi += self.layout().contentsMargins().bottom() + self.layout().spacing()
        if self.ovladani.isVisible():
            zahlavi += self._vyska_filtru() + self.layout().spacing()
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
        if not (self.nastaveni.confirm_leave() and self.nemoci.confirm_leave()):
            return False
        self._zrusit_vypocet()
        return True

    def ukoncit_bezici_vypocet(self) -> None:
        """Zruší výpočet a počká na doběhnutí workeru. Vlákno se neukončuje násilně."""
        self._zastavit_vypocet()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self.ukoncit_bezici_vypocet()
        super().closeEvent(event)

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
        self._zastavit_vypocet()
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
        self._zajistit_zalozku(ZALOZKY[self.tabs.currentIndex()], vzdy=True)

    def _panely_vypoctu(self) -> dict[str, QWidget]:
        return {
            "Souhrnný přehled": self.souhrn,
            "Časové analýzy": self.casove,
            "Analýzy úrazovosti": self.analyzy,
            "Vyšetřování a opatření": self.vysetrovani,
            "Nemoci související s prací": self.nemoci,
            "Struktura zaměstnanců": self.struktura,
            "Kvalita dat": self.kvalita,
        }

    def _zneplatnit_vysledky(self) -> None:
        self._aktualni_zalozky.clear()
        self._uvolnit_snimek()
        aktivni = ZALOZKY[self.tabs.currentIndex()]
        for nazev, panel in self._panely_vypoctu().items():
            if nazev == "Nemoci související s prací" and nazev == aktivni:
                self.nemoci.prehled.zneplatnit()
            else:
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
        self._spustit_vypocet(nazev)
        self._cekat_na_dokonceni()
        aktualni = ZALOZKY[self.tabs.currentIndex()]
        if (
            self._posledni_stav == "succeeded"
            and aktualni != nazev
            and aktualni in _VYPOCITANE_ZALOZKY
        ):
            self._zajistit_zalozku(aktualni)

    def _spustit_vypocet(self, nazev: str) -> None:
        if self._parametry is None:
            return
        if self._runner.is_running():
            self._zastavit_vypocet()
        if nazev == "Nemoci související s prací":
            self.nemoci.prehled.zneplatnit()
        else:
            panel = self._panely_vypoctu().get(nazev)
            if panel is not None:
                panel.zneplatnit()
        self._aktualni_zalozky.discard(nazev)
        self._generace += 1
        self._posledni_stav = ""
        pozadavek = PozadavekVypoctuZalozky(
            generace=self._generace,
            zalozka=nazev,
            zacatek=self._parametry["zacatek"],
            konec=self._parametry["konec"],
            rozhodny_den=self._parametry["rozhodny_den"],
            rezim=str(self._parametry["rezim"]),
            profil=self._parametry["profil"],
            dnes=self._dnes,
            snimek=self._snimek,
            casove_cleneni=self.casove.cleneni.currentData() or "",
            casove_ukazatel=self.casove.ukazatel.currentData() or "",
            casove_zobrazeni=self.casove.zobrazeni.currentData() or "",
            analyzy_cleneni=self.analyzy.cleneni.currentData() or "",
            analyzy_ukazatel=self.analyzy.ukazatel.currentData() or "",
            analyzy_zobrazeni=self.analyzy.zobrazeni.currentData() or "",
            analyzy_druhe_cleneni=self.analyzy.druhe_cleneni.currentData(),
            vysetrovani_zobrazeni=self.vysetrovani.zobrazeni.currentData() or "",
            nemoci_zobrazeni=self.nemoci.prehled.zobrazeni.currentData() or "",
            nemoci_ukazatel=self.nemoci.prehled.ukazatel.currentData() or "",
            kvalita_oblast=self.kvalita.oblast.currentData() or "",
        )
        self._zajistit_dialog()
        self._runner.start(spocitat_zalozku_ve_vlakne, pozadavek)

    def _zajistit_dialog(self) -> LongOperationDialog:
        if self._dialog is None:
            self._dialog = LongOperationDialog(
                self,
                title=_NAZEV_PREPOCTU,
                runner=self._runner,
                delay_ms=DEFAULT_DELAY_MS,
                close_on_success=False,
            )
        return self._dialog

    def _cekat_na_dokonceni(self) -> None:
        if not self._runner.is_running():
            return
        loop = QEventLoop()
        self._runner.finished.connect(loop.quit)
        if self._runner.is_running():
            loop.exec()
        self._runner.finished.disconnect(loop.quit)

    def _zastavit_vypocet(self) -> None:
        self._generace += 1
        if self._runner.is_running():
            self._runner.request_cancel()
            self._cekat_na_dokonceni()
        self._dokoncit_dialog()

    def _zrusit_vypocet(self) -> None:
        self._generace += 1
        if self._runner.is_running():
            self._runner.request_cancel()
        self._dokoncit_dialog()

    def _dokoncit_dialog(self) -> None:
        if self._dialog is not None:
            self._dialog.complete()

    def _po_vypoctu(self, vysledek: object) -> None:
        if not isinstance(vysledek, VysledekVypoctuZalozky):
            self._posledni_stav = "failed"
            self._dokoncit_dialog()
            return
        if vysledek.generace != self._generace:
            self._posledni_stav = "stale"
            self._dokoncit_dialog()
            return
        if ZALOZKY[self.tabs.currentIndex()] != vysledek.zalozka:
            self._posledni_stav = "stale"
            self._dokoncit_dialog()
            return
        self._snimek = vysledek.snimek
        self._zobrazit_vysledek(vysledek)
        self._aktualni_zalozky.add(vysledek.zalozka)
        self._posledni_stav = "succeeded"
        self._dokoncit_dialog()
        if vysledek.zalozka == "Souhrnný přehled":
            self._rozmistnit()

    def _po_zruseni(self) -> None:
        self._posledni_stav = "cancelled"
        self._dokoncit_dialog()

    def _po_chybe(self, zprava: str) -> None:
        self._posledni_stav = "failed"
        self._dokoncit_dialog()
        QMessageBox.warning(self, _NAZEV_PREPOCTU, zprava)

    def _zobrazit_vysledek(self, vysledek: VysledekVypoctuZalozky) -> None:
        parametry = self._parametry or {}
        zacatek = parametry["zacatek"]
        konec = parametry["konec"]
        rozhodny_den = parametry["rozhodny_den"]
        rezim = parametry["rezim"]
        profil = parametry["profil"]
        self._zobrazuji_vysledek = True
        try:
            if vysledek.zalozka == "Souhrnný přehled":
                if zacatek > konec or vysledek.data is None:
                    self.souhrn.stav_prehledu.setText(_ZPRAVA_NEPLATNE_OBDOBI)
                    return
                self.souhrn.zobrazit_vysledek(
                    vysledek.data,
                    zacatek,
                    konec,
                    rozhodny_den,
                    profil,
                )
            elif vysledek.zalozka == "Časové analýzy":
                self.casove.pouzit_vypocet(
                    vysledek.data,
                    zacatek=zacatek,
                    konec=konec,
                    rozhodny_den=rozhodny_den,
                    rezim=rezim,
                    profil=profil,
                )
            elif vysledek.zalozka == "Analýzy úrazovosti":
                self.analyzy.pouzit_vypocet(
                    vysledek.data,
                    zacatek=zacatek,
                    konec=konec,
                    rozhodny_den=rozhodny_den,
                    rezim=rezim,
                    profil=profil,
                )
            elif vysledek.zalozka == "Vyšetřování a opatření":
                self.vysetrovani.pouzit_vypocet(
                    vysledek.data,
                    zacatek=zacatek,
                    konec=konec,
                    rozhodny_den=rozhodny_den,
                    rezim=rezim,
                    profil=profil,
                )
            elif vysledek.zalozka == "Nemoci související s prací":
                self.nemoci.pouzit_vypocet(
                    vysledek.data,
                    zacatek=zacatek,
                    konec=konec,
                    rozhodny_den=rozhodny_den,
                    rezim=rezim,
                    profil=profil,
                )
            elif vysledek.zalozka == "Struktura zaměstnanců":
                self.struktura.pouzit_vypocet(vysledek.data)
            elif vysledek.zalozka == "Kvalita dat":
                self.kvalita.pouzit_vypocet(
                    vysledek.data,
                    zacatek=zacatek,
                    konec=konec,
                    rozhodny_den=rozhodny_den,
                    rezim=rezim,
                    profil=profil,
                )
        finally:
            self._zobrazuji_vysledek = False

    def _uvolnit_snimek(self) -> None:
        if drzeny_snimek_evidence() is self._snimek:
            drzet_snimek_evidence(None)
        self._snimek = None

    def _napojit_prekresleni(self) -> None:
        napojeni = (
            (self.casove, "Časové analýzy"),
            (self.analyzy, "Analýzy úrazovosti"),
            (self.vysetrovani, "Vyšetřování a opatření"),
            (self.nemoci.prehled, "Nemoci související s prací"),
        )
        for panel, zalozka in napojeni:
            puvodni = panel._prekreslit

            def _obal(*args, _puvodni=puvodni, _panel=panel, _zalozka=zalozka, **kwargs):
                if self._zobrazuji_vysledek:
                    return _puvodni(*args, **kwargs)
                if getattr(_panel, "_hotova_analyza", None) is not None:
                    return _puvodni(*args, **kwargs)
                if getattr(_panel, "_hotovy_prehled", None) is not None:
                    return _puvodni(*args, **kwargs)
                if self._parametry is None:
                    return _puvodni(*args, **kwargs)
                self._zajistit_zalozku(_zalozka, vzdy=True)
                return None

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

    def _filtry_aktivni(self) -> bool:
        nazev = ZALOZKY[self.tabs.currentIndex()]
        if nazev in _BEZ_FILTRU:
            return False
        if nazev == "Kvalita dat" and self.kvalita.oblast_zamestnancu():
            return False
        return True

    def _prizpusobit_filtry(self) -> None:
        self.ovladani.setVisible(True)
        aktivni = self._filtry_aktivni()
        self.ovladani.setEnabled(aktivni)
        self.prepocitat_btn.setEnabled(aktivni)

    def _zmena_podzalozky_nastaveni(self, _index: int) -> None:
        self._upravit_vysku_nastaveni()
