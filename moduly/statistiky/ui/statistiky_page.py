"""Stránka modulu Statistiky a přehledy.

Zatím obsahuje jen Souhrnný přehled. Výsledky čte z existujícího jádra
a skutečných dat. Chybějící hodnotu nezobrazí jako nulu.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from moduly.audity.ui.wrapping_toolbar import WrappingToolbar, follow_visible_width
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.prehled import (
    PREDNASTAVENI_AKTUALNI_MESIC,
    PREDNASTAVENI_AKTUALNI_ROK,
    PREDNASTAVENI_POSLEDNICH_12,
    PREDNASTAVENI_PREDCHOZI_MESIC,
    PREDNASTAVENI_PREDCHOZI_ROK,
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    SouhrnnyPrehled,
    ZobrazenyUkazatel,
    dostupne_profily,
    obdobi_prednastaveni,
    sestavit_souhrnny_prehled,
    vychozi_obdobi,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
)
from moduly.statistiky.ui.grafy import GrafPrehledu

_STAV_TEXT = {
    STAV_UPLNY_ZOBRAZENI: "Úplný",
    STAV_NEUPLNY_ZOBRAZENI: "Neúplný",
    STAV_PRUBEZNY_ZOBRAZENI: "Průběžný",
    STAV_NEDOSTUPNY_ZOBRAZENI: "Nedostupný",
}


def _qdate(den: date) -> QDate:
    return QDate(den.year, den.month, den.day)


def _z_qdate(hodnota: QDate) -> date:
    return date(hodnota.year(), hodnota.month(), hodnota.day())


class _KartaUkazatele(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ContentCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout = QVBoxLayout(self)
        self.nazev = QLabel()
        self.nazev.setObjectName("MutedText")
        self.nazev.setWordWrap(True)
        self.hodnota = QLabel("—")
        self.hodnota.setObjectName("PageTitle")
        self.stav = QLabel()
        self.stav.setObjectName("MutedText")
        layout.addWidget(self.nazev)
        layout.addWidget(self.hodnota)
        layout.addWidget(self.stav)

    def nastavit(self, ukazatel: ZobrazenyUkazatel) -> None:
        self.nazev.setText(ukazatel.nazev)
        self.hodnota.setText(ukazatel.hodnota)
        text = _STAV_TEXT.get(ukazatel.stav, ukazatel.stav)
        if ukazatel.duvod:
            text = f"{text}. {ukazatel.duvod}"
        self.stav.setText(text)
        self.stav.setWordWrap(True)
        self.setProperty("stav", ukazatel.stav)
        tmavy = self.palette().window().color().lightness() < 128
        barvy = {
            STAV_UPLNY_ZOBRAZENI: ("#166534", "#dcfce7") if not tmavy else ("#86efac", "#14532d"),
            STAV_NEUPLNY_ZOBRAZENI: ("#9a3412", "#ffedd5") if not tmavy else ("#fdba74", "#7c2d12"),
            STAV_PRUBEZNY_ZOBRAZENI: ("#1d4ed8", "#dbeafe") if not tmavy else ("#93c5fd", "#1e3a8a"),
            STAV_NEDOSTUPNY_ZOBRAZENI: ("#4b5563", "#f3f4f6") if not tmavy else ("#d1d5db", "#374151"),
        }
        popredi, pozadi = barvy.get(ukazatel.stav, barvy[STAV_NEDOSTUPNY_ZOBRAZENI])
        self.setStyleSheet(
            "QFrame#ContentCard {"
            f" border: 1px solid {popredi}; background-color: {pozadi};"
            " }"
            f" QLabel {{ color: {popredi}; }}"
        )
        self.style().unpolish(self)
        self.style().polish(self)


class StatistikyPage(QWidget):
    def __init__(self, dnes: date | None = None) -> None:
        super().__init__()
        self._dnes = dnes or date.today()
        self._profily: tuple[StatistickyProfil, ...] = ()

        layout = QVBoxLayout(self)
        nadpis = QLabel("Statistiky a přehledy")
        nadpis.setObjectName("PageTitle")
        podnadpis = QLabel("Souhrnný přehled")
        podnadpis.setObjectName("SectionTitle")
        layout.addWidget(nadpis)
        layout.addWidget(podnadpis)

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

        self.stav_prehledu = QLabel()
        self.stav_prehledu.setObjectName("InfoText")
        self.stav_prehledu.setWordWrap(True)
        layout.addWidget(self.stav_prehledu)

        self._karty_mrizka = QGridLayout()
        self._karty = [_KartaUkazatele() for _ in range(6)]
        for karta in self._karty:
            self._karty_mrizka.addWidget(karta, 0, 0)
        layout.addLayout(self._karty_mrizka)

        dalsi_nadpis = QLabel("Další hlavní ukazatele")
        dalsi_nadpis.setObjectName("SectionTitle")
        layout.addWidget(dalsi_nadpis)
        self._dalsi_mrizka = QGridLayout()
        self._dalsi = [_KartaUkazatele() for _ in range(9)]
        layout.addLayout(self._dalsi_mrizka)

        grafy_nadpis = QLabel("Grafy")
        grafy_nadpis.setObjectName("SectionTitle")
        layout.addWidget(grafy_nadpis)
        self._grafy_mrizka = QGridLayout()
        self.graf_urazu = GrafPrehledu("Vývoj pracovní úrazovosti v čase")
        self.graf_cetnosti = GrafPrehledu("Kumulativní četnost a stanovený cíl")
        self.graf_dnu = GrafPrehledu("Vývoj počtu dnů DPN")
        self.graf_organizace = GrafPrehledu("Pracovní úrazy podle organizačního zařazení")
        layout.addLayout(self._grafy_mrizka)
        layout.addStretch()

        self.predvolba.currentIndexChanged.connect(self._pouzit_predvolbu)
        self.prepocitat_btn.clicked.connect(self.refresh)
        self._rozmistnit()
        self._prizpusobit_rezim()
        self.refresh()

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
        self._rozmistnit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rozmistnit()

    def refresh(self) -> None:
        self._naplnit_profily()
        zacatek = _z_qdate(self.od.date())
        konec = _z_qdate(self.do.date())
        if zacatek > konec:
            self.stav_prehledu.setText("Začátek sledovaného období nesmí být po jeho konci.")
            return
        profil = self._vybrany_profil()
        prehled = sestavit_souhrnny_prehled(
            SledovaneObdobi(zacatek, konec),
            rozhodny_den=_z_qdate(self.rozhodny.date()),
            rezim=self.zdroj.currentData(),
            profil=profil,
        )
        self._zobrazit(prehled)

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

    def _zobrazit(self, prehled: SouhrnnyPrehled) -> None:
        informace = prehled.vyhodnoceni.informace
        prubezne = _z_qdate(self.do.date()) >= self._dnes and _z_qdate(self.od.date()) <= self._dnes
        if informace.uplne and not prubezne:
            self.stav_prehledu.setText("Výsledky jsou dostupné a úplné.")
        elif informace.uplne:
            self.stav_prehledu.setText("Výsledky jsou dostupné. Sledované období je průběžné.")
        else:
            duvody = " ".join(informace.duvody) if informace.duvody else "Některé údaje nejsou úplné."
            if prubezne:
                self.stav_prehledu.setText(
                    f"Výsledky jsou dostupné, ale nejsou úplné. Sledované období je průběžné. {duvody}"
                )
            else:
                self.stav_prehledu.setText(f"Výsledky jsou dostupné, ale nejsou úplné. {duvody}")
        for karta, ukazatel in zip(self._karty, prehled.karty, strict=True):
            karta.nastavit(ukazatel)
        for karta, ukazatel in zip(self._dalsi, prehled.dalsi, strict=True):
            karta.nastavit(ukazatel)
        self.graf_urazu.nastavit_caru(prehled.vyvoj_urazu, nazev="Počet úrazů")
        cil = None if prehled.cil_cetnosti is None else float(prehled.cil_cetnosti)
        self.graf_cetnosti.nastavit_caru(
            prehled.kumulativni_cetnost,
            nazev="Kumulativní četnost",
            cil=cil,
        )
        self.graf_dnu.nastavit_caru(prehled.vyvoj_dnu_dpn, nazev="Dny DPN")
        self.graf_organizace.nastavit_sloupce(
            prehled.organizace,
            uplne=prehled.organizace_uplna,
        )

    def _rozmistnit(self) -> None:
        sirka = max(self.width(), 1)
        sloupce_karet = 3 if sirka >= 980 else 2 if sirka >= 640 else 1
        sloupce_grafu = 2 if sirka >= 900 else 1
        self._prelozit(self._karty_mrizka, self._karty, sloupce_karet)
        self._prelozit(self._dalsi_mrizka, self._dalsi, sloupce_karet)
        self._prelozit(
            self._grafy_mrizka,
            [self.graf_urazu, self.graf_cetnosti, self.graf_dnu, self.graf_organizace],
            sloupce_grafu,
        )

    def _prelozit(self, mrizka: QGridLayout, widgety: list[QWidget], sloupce: int) -> None:
        while mrizka.count():
            mrizka.takeAt(0)
        for index, widget in enumerate(widgety):
            mrizka.addWidget(widget, index // sloupce, index % sloupce)
