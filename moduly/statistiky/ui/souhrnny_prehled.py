"""Obsah záložky Souhrnný přehled.

Vzhled zůstává z etapy 12.1. Výsledky čte z existujícího jádra
a skutečných dat. Chybějící hodnotu nezobrazí jako nulu.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from moduly.statistiky.jadro.kvalita_dat import strucny_duvod
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.prehled import (
    NAZEV_GRAFU_KUMULATIVNI_CETNOSTI,
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_PRUBEZNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    SouhrnnyPrehled,
    ZobrazenyUkazatel,
    sestavit_souhrnny_prehled,
)
from moduly.statistiky.ui.grafy import GrafPrehledu

_STAV_TEXT = {
    STAV_UPLNY_ZOBRAZENI: "Úplný",
    STAV_NEUPLNY_ZOBRAZENI: "Neúplný",
    STAV_PRUBEZNY_ZOBRAZENI: "Průběžný",
    STAV_NEDOSTUPNY_ZOBRAZENI: "Nedostupný",
}


class _KartaUkazatele(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ContentCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(self)
        self.nazev = QLabel()
        self.nazev.setObjectName("MutedText")
        self.nazev.setWordWrap(True)
        self.hodnota = QLabel("—")
        self.hodnota.setObjectName("PageTitle")
        self.stav = QLabel()
        self.stav.setObjectName("MutedText")
        self.stav.setWordWrap(True)
        self.stav.setMinimumHeight(36)
        layout.addWidget(self.nazev)
        layout.addWidget(self.hodnota)
        layout.addWidget(self.stav)

    def nastavit(self, ukazatel: ZobrazenyUkazatel) -> None:
        self.nazev.setText(ukazatel.nazev)
        self.hodnota.setText(ukazatel.hodnota)
        text = _STAV_TEXT.get(ukazatel.stav, ukazatel.stav)
        strucny = strucny_duvod(ukazatel.duvod)
        if strucny:
            text = f"{text}. {strucny}"
        self.stav.setText(text)
        self.stav.setWordWrap(True)
        podrobne = "\n".join(
            text
            for text in ((ukazatel.duvod or "").strip(), (ukazatel.napoveda or "").strip())
            if text
        )
        self.setToolTip(podrobne)
        self.stav.setToolTip(podrobne)
        self.nazev.setToolTip(podrobne)
        self.hodnota.setToolTip(podrobne)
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


class SouhrnnyPrehledPanel(QWidget):
    def __init__(self, dnes: date, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dnes = dnes
        layout = QVBoxLayout(self)
        podnadpis = QLabel("Souhrnný přehled")
        podnadpis.setObjectName("SectionTitle")
        layout.addWidget(podnadpis)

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
        self.graf_cetnosti = GrafPrehledu(NAZEV_GRAFU_KUMULATIVNI_CETNOSTI)
        self.graf_dnu = GrafPrehledu("Vývoj počtu dnů DPN")
        self.graf_organizace = GrafPrehledu("Pracovní úrazy podle organizačního zařazení")
        layout.addLayout(self._grafy_mrizka)
        layout.addStretch()
        self._sloupce_karet = 0
        self._sloupce_grafu = 0
        self._rozmistnit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.isVisible() and self.width() > 1:
            self._rozmistnit()

    def refresh(
        self,
        *,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        rezim: str,
        profil: StatistickyProfil,
    ) -> None:
        if zacatek > konec:
            self.stav_prehledu.setText("Začátek sledovaného období nesmí být po jeho konci.")
            self.stav_prehledu.setToolTip("")
            return
        prehled = sestavit_souhrnny_prehled(
            SledovaneObdobi(zacatek, konec),
            rozhodny_den=rozhodny_den,
            rezim=rezim,
            profil=profil,
        )
        self.zobrazit_vysledek(prehled, zacatek, konec, rozhodny_den, profil)

    def zobrazit_vysledek(
        self,
        prehled: SouhrnnyPrehled,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        profil: StatistickyProfil,
    ) -> None:
        self._zobrazit(prehled, zacatek, konec, rozhodny_den, profil)

    def zneplatnit(self) -> None:
        self.stav_prehledu.setText("")
        self.stav_prehledu.setToolTip("")
        for karta in (*self._karty, *self._dalsi):
            karta.hodnota.setText("—")
            karta.stav.setText("")
            karta.setToolTip("")
            karta.stav.setToolTip("")
        for graf in (
            self.graf_urazu,
            self.graf_cetnosti,
            self.graf_dnu,
            self.graf_organizace,
        ):
            graf.nastavit_caru((), nazev=graf._nadpis, cele=True)

    def _zobrazit(
        self,
        prehled: SouhrnnyPrehled,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        profil: StatistickyProfil,
    ) -> None:
        informace = prehled.vyhodnoceni.informace
        prubezne = konec >= self._dnes and zacatek <= self._dnes
        duvody_casti = list(informace.duvody)
        for duvod in prehled.duvody_vstupu:
            if duvod not in duvody_casti:
                duvody_casti.append(duvod)
        uplne = informace.uplne and not prehled.duvody_vstupu
        if uplne and not prubezne:
            self.stav_prehledu.setText("Výsledky jsou dostupné a úplné.")
        elif uplne:
            self.stav_prehledu.setText("Výsledky jsou dostupné. Sledované období je průběžné.")
        elif prubezne:
            self.stav_prehledu.setText(
                "Výsledky jsou dostupné, ale nejsou úplné. Sledované období je průběžné."
            )
        else:
            self.stav_prehledu.setText("Výsledky jsou dostupné, ale nejsou úplné.")
        podrobnosti = " ".join(duvody_casti)
        self.stav_prehledu.setToolTip(podrobnosti)
        for karta, ukazatel in zip(self._karty, prehled.karty, strict=True):
            karta.nastavit(ukazatel)
        for karta, ukazatel in zip(self._dalsi, prehled.dalsi, strict=True):
            karta.nastavit(ukazatel)
        for graf in (
            self.graf_urazu,
            self.graf_cetnosti,
            self.graf_dnu,
            self.graf_organizace,
        ):
            graf.nastavit_kontext(
                zacatek=zacatek,
                konec=konec,
                rozhodny_den=rozhodny_den,
                profil=profil.nazev,
            )
        self.graf_urazu.nastavit_caru(
            prehled.vyvoj_urazu,
            nazev="Počet úrazů",
            cele=True,
        )
        cil = None if prehled.cil_cetnosti is None else float(prehled.cil_cetnosti)
        self.graf_cetnosti.nastavit_caru(
            prehled.kumulativni_cetnost,
            nazev="Kumulativní četnost",
            cil=cil,
        )
        self.graf_dnu.nastavit_caru(
            prehled.vyvoj_dnu_dpn,
            nazev="Dny DPN",
            cele=True,
        )
        self.graf_organizace.nastavit_sloupce(
            prehled.organizace,
            uplne=prehled.organizace_uplna,
        )

    def _rozmistnit(self, sirka: int | None = None) -> None:
        if sirka is None:
            sirka = self.width()
        if sirka <= 1:
            return
        sloupce_karet = 3 if sirka >= 980 else 2 if sirka >= 640 else 1
        sloupce_grafu = 2 if sirka >= 900 else 1
        if sloupce_karet == self._sloupce_karet and sloupce_grafu == self._sloupce_grafu:
            return
        self._sloupce_karet = sloupce_karet
        self._sloupce_grafu = sloupce_grafu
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
