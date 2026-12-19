"""Záložka Metodické profily.

Vytváří, upravuje a odstraňuje vlastní profily existující službou.
Vestavěný standardní profil zůstává neměnný.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.widgets.editor_dialog_controller import confirm_unsaved_editor_close
from moduly.statistiky.jadro.dny_dpn import (
    ROZSAH_POUZE_PROBIHAJICI_DPN,
    ROZSAH_POUZE_UKONCENE_DPN,
    ROZSAH_VSECHNY_DPN,
)
from moduly.statistiky.jadro.hospitalizace import METODA_DNU_HOSPITALIZACE_A
from moduly.statistiky.jadro.profil import (
    METODA_DNU_DPN_A,
    NEOMEZENA_DELKA_DPN,
    STANDARDNI_STATISTIKA,
    NeomezenaDelkaDpn,
    StatistickyProfil,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    ZazemiChyba,
    nacti_profily,
    smazat_profil,
    ulozit_profil,
)

_NEULOZENE = "V metodických profilech jsou neuložené změny. Chcete je uložit?"
_METODY = (("A", "a"), ("B", "b"))
_ROZSAHY = (
    ("Všechny DPN", ROZSAH_VSECHNY_DPN),
    ("Pouze ukončené DPN", ROZSAH_POUZE_UKONCENE_DPN),
    ("Pouze probíhající DPN", ROZSAH_POUZE_PROBIHAJICI_DPN),
)


def _text_cisla(hodnota: Decimal | int) -> str:
    if type(hodnota) is int:
        return str(hodnota)
    text = format(hodnota, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _parsovat_koeficient(text: str, nazev: str) -> Decimal:
    hodnota = text.strip().replace(" ", "").replace(",", ".")
    try:
        cislo = Decimal(hodnota)
    except InvalidOperation as exc:
        raise ValueError(f"{nazev} musí být kladné číslo.") from exc
    if not cislo.is_finite() or cislo <= 0:
        raise ValueError(f"{nazev} musí být kladné číslo.")
    return cislo


def _identifikator(nazev: str, obsazene: set[str]) -> str:
    zaklad = re.sub(r"[^a-z0-9]+", "-", nazev.strip().lower()).strip("-") or "vlastni-profil"
    if zaklad == STANDARDNI_STATISTIKA.identifikator:
        zaklad = "vlastni-profil"
    kandidat = zaklad
    poradi = 2
    while kandidat in obsazene:
        kandidat = f"{zaklad}-{poradi}"
        poradi += 1
    return kandidat


class MetodickeProfilyPanel(QWidget):
    def __init__(
        self,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._po_ulozeni = po_ulozeni
        self._nacteny: StatistickyProfil | None = None
        self._novy = False
        self._baseline: tuple[object, ...] = ()
        self._blokovat = False

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QHBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.setContentsMargins(0, 0, 0, 0)
        levy = QVBoxLayout()
        levy.setAlignment(Qt.AlignmentFlag.AlignTop)
        levy.setContentsMargins(0, 0, 0, 0)
        levy.setSpacing(6)
        nadpis = QLabel("Metodické profily")
        nadpis.setObjectName("SectionTitle")
        levy.addWidget(nadpis)
        self.seznam = QListWidget()
        self.seznam.setMaximumHeight(132)
        self.seznam.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        levy.addWidget(self.seznam)
        tlacitka = QHBoxLayout()
        self.novy_btn = QPushButton("Nový")
        self.ulozit_btn = QPushButton("Uložit")
        self.ulozit_btn.setObjectName("PrimaryButton")
        self.smazat_btn = QPushButton("Odstranit")
        tlacitka.addWidget(self.novy_btn)
        tlacitka.addWidget(self.ulozit_btn)
        tlacitka.addWidget(self.smazat_btn)
        levy.addLayout(tlacitka)
        levy.addStretch()
        layout.addLayout(levy, 1)

        pravy = QVBoxLayout()
        pravy.setAlignment(Qt.AlignmentFlag.AlignTop)
        pravy.setContentsMargins(0, 0, 0, 0)
        pravy.setSpacing(4)
        self.rezim = QLabel()
        self.rezim.setObjectName("SectionTitle")
        self.rezim.setWordWrap(True)
        pravy.addWidget(self.rezim)
        self.info = QLabel()
        self.info.setObjectName("InfoText")
        self.info.setWordWrap(True)
        pravy.addWidget(self.info)
        formular = QGridLayout()
        formular.setContentsMargins(0, 0, 0, 0)
        formular.setHorizontalSpacing(8)
        formular.setVerticalSpacing(3)
        self.nazev = QLineEdit()
        self.popis = QLineEdit()
        self.koeficient_cetnosti = QLineEdit()
        self.koeficient_ltifr = QLineEdit()
        self.koeficient_ltisr = QLineEdit()
        self.minimalni_delka_dpn_ltifr = QSpinBox()
        self.minimalni_delka_dpn_soucet = QSpinBox()
        self.minimalni_delka_hospitalizace = QSpinBox()
        for pole in (
            self.minimalni_delka_dpn_ltifr,
            self.minimalni_delka_dpn_soucet,
            self.minimalni_delka_hospitalizace,
        ):
            pole.setRange(1, 9999)
        self.zahrnout_smrtelne_do_ltifr = QCheckBox("Zahrnout smrtelné úrazy do LTIFR")
        self.zahrnout_den_vzniku_urazu = QCheckBox("Zahrnout den vzniku úrazu")
        self.zahrnout_den_vzniku_hospitalizace = QCheckBox(
            "Zahrnout den vzniku hospitalizace"
        )
        self.maximalni_neomezena = QCheckBox("Neomezená délka DPN")
        self.maximalni_delka_dpn = QSpinBox()
        self.maximalni_delka_dpn.setRange(1, 9999)
        self.metoda_dnu_dpn = QComboBox()
        self.metoda_dnu_hospitalizace = QComboBox()
        for popisek, hodnota in _METODY:
            self.metoda_dnu_dpn.addItem(popisek, hodnota)
            self.metoda_dnu_hospitalizace.addItem(popisek, hodnota)
        self.rozsah_dpn = QComboBox()
        for popisek, hodnota in _ROZSAHY:
            self.rozsah_dpn.addItem(popisek, hodnota)
        pole = (
            ("Název", self.nazev),
            ("Popis", self.popis),
            ("Koeficient četnosti", self.koeficient_cetnosti),
            ("Koeficient LTIFR", self.koeficient_ltifr),
            ("Koeficient LTISR", self.koeficient_ltisr),
            ("Minimální délka DPN pro LTIFR", self.minimalni_delka_dpn_ltifr),
            ("Minimální délka DPN pro součet dnů", self.minimalni_delka_dpn_soucet),
            ("Maximální délka DPN", self.maximalni_delka_dpn),
            ("Metoda dnů DPN", self.metoda_dnu_dpn),
            ("Rozsah DPN", self.rozsah_dpn),
            ("Minimální délka hospitalizace", self.minimalni_delka_hospitalizace),
            ("Metoda dnů hospitalizace", self.metoda_dnu_hospitalizace),
        )
        for index, (popisek, widget) in enumerate(pole):
            radek = index % 6
            sloupec = 0 if index < 6 else 2
            formular.addWidget(QLabel(popisek), radek, sloupec)
            formular.addWidget(widget, radek, sloupec + 1)
        formular.addWidget(self.zahrnout_smrtelne_do_ltifr, 6, 0, 1, 2)
        formular.addWidget(self.zahrnout_den_vzniku_urazu, 6, 2, 1, 2)
        formular.addWidget(self.maximalni_neomezena, 7, 0, 1, 2)
        formular.addWidget(self.zahrnout_den_vzniku_hospitalizace, 7, 2, 1, 2)
        pravy.addLayout(formular)
        self.stav = QLabel()
        self.stav.setObjectName("MutedText")
        self.stav.setWordWrap(True)
        pravy.addWidget(self.stav)
        layout.addLayout(pravy, 2)

        self.seznam.currentItemChanged.connect(self._zmena_vyberu)
        self.novy_btn.clicked.connect(self.novy)
        self.ulozit_btn.clicked.connect(self.ulozit)
        self.smazat_btn.clicked.connect(self.smazat)
        self.maximalni_neomezena.toggled.connect(self._prepnout_strop)
        self.nacist()

    def has_unsaved_changes(self) -> bool:
        return self._aktualni() != self._baseline

    def confirm_leave(self) -> bool:
        if not self.has_unsaved_changes():
            return True
        decision = confirm_unsaved_editor_close(
            self,
            title="Metodické profily",
            text=_NEULOZENE,
        )
        if decision == "cancel":
            return False
        if decision == "save":
            return self.ulozit()
        self._obnovit_formular()
        return True

    def nacist(self) -> None:
        vybrany = None
        if self.seznam.currentItem() is not None:
            vybrany = self.seznam.currentItem().data(Qt.ItemDataRole.UserRole)
        self._blokovat = True
        self.seznam.clear()
        for profil in nacti_profily():
            polozka = QListWidgetItem(profil.nazev)
            polozka.setData(Qt.ItemDataRole.UserRole, profil.identifikator)
            self.seznam.addItem(polozka)
            if vybrany is not None and profil.identifikator == vybrany:
                self.seznam.setCurrentItem(polozka)
        if self.seznam.currentItem() is None and self.seznam.count():
            self.seznam.setCurrentRow(0)
        self._blokovat = False
        self._novy = False
        self._nacist_vybrany()

    def novy(self) -> None:
        if not self.confirm_leave():
            return
        self._novy = True
        self._nacteny = None
        self._blokovat = True
        self.seznam.clearSelection()
        self._blokovat = False
        self._vyplnit(STANDARDNI_STATISTIKA, nazev="Vlastní profil")
        self._nastavit_editaci(True)
        self._ukazat_rezim()
        self._baseline = self._aktualni()
        self._obnovit_tlacitka()
        self.stav.setText("")

    def ulozit(self) -> bool:
        if self._nacteny is not None and self._nacteny.nemenny:
            return True
        try:
            profil = self._sestavit_profil()
            ulozit_profil(profil)
        except (ValueError, TypeError, ZazemiChyba) as exc:
            QMessageBox.warning(self, "Metodické profily", str(exc))
            return False
        self.nacist()
        self._vybrat(profil.identifikator)
        self.stav.setText("Metodický profil byl uložen.")
        QMessageBox.information(
            self,
            "Metodické profily",
            "Metodický profil byl úspěšně uložen.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()
        return True

    def smazat(self) -> None:
        if self._nacteny is None or self._nacteny.nemenny:
            return
        if not self.confirm_leave():
            return
        odpoved = QMessageBox.question(
            self,
            "Metodické profily",
            f"Odstranit profil „{self._nacteny.nazev}“?",
        )
        if odpoved != QMessageBox.StandardButton.Yes:
            return
        try:
            smazat_profil(self._nacteny.identifikator)
        except ZazemiChyba as exc:
            QMessageBox.warning(self, "Metodické profily", str(exc))
            return
        self.nacist()
        self.stav.setText("Metodický profil byl odstraněn.")
        QMessageBox.information(
            self,
            "Metodické profily",
            "Metodický profil byl úspěšně odstraněn.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()

    def _zmena_vyberu(self, aktualni, _predchozi) -> None:
        if self._blokovat:
            return
        if not self.confirm_leave():
            self._blokovat = True
            self._vybrat(
                None if self._nacteny is None else self._nacteny.identifikator
            )
            self._blokovat = False
            return
        self._novy = False
        self._nacist_vybrany()

    def _nacist_vybrany(self) -> None:
        polozka = self.seznam.currentItem()
        if polozka is None:
            self._nacteny = None
            self._nastavit_editaci(False)
            self._ukazat_rezim()
            self._baseline = self._aktualni()
            self._obnovit_tlacitka()
            return
        identifikator = polozka.data(Qt.ItemDataRole.UserRole)
        profil = next(
            item for item in nacti_profily() if item.identifikator == identifikator
        )
        self._nacteny = profil
        self._vyplnit(profil)
        self._nastavit_editaci(not profil.nemenny)
        self._ukazat_rezim()
        self._baseline = self._aktualni()
        self._obnovit_tlacitka()
        self.stav.setText("")

    def _obnovit_formular(self) -> None:
        if self._novy:
            self.novy()
            return
        self._nacist_vybrany()

    def _vybrat(self, identifikator: str | None) -> None:
        if identifikator is None:
            self.seznam.clearSelection()
            return
        for radek in range(self.seznam.count()):
            polozka = self.seznam.item(radek)
            if polozka.data(Qt.ItemDataRole.UserRole) == identifikator:
                self.seznam.setCurrentItem(polozka)
                return

    def _vyplnit(self, profil: StatistickyProfil, *, nazev: str | None = None) -> None:
        self.nazev.setText(nazev or profil.nazev)
        self.popis.setText(profil.popis or "")
        self.koeficient_cetnosti.setText(_text_cisla(profil.koeficient_cetnosti))
        self.koeficient_ltifr.setText(_text_cisla(profil.koeficient_ltifr))
        self.koeficient_ltisr.setText(_text_cisla(profil.koeficient_ltisr))
        self.minimalni_delka_dpn_ltifr.setValue(profil.minimalni_delka_dpn_ltifr)
        self.zahrnout_smrtelne_do_ltifr.setChecked(profil.zahrnout_smrtelne_do_ltifr)
        self.minimalni_delka_dpn_soucet.setValue(profil.minimalni_delka_dpn_soucet)
        self.zahrnout_den_vzniku_urazu.setChecked(profil.zahrnout_den_vzniku_urazu)
        neomezena = type(profil.maximalni_delka_dpn) is NeomezenaDelkaDpn
        self.maximalni_neomezena.setChecked(neomezena)
        self.maximalni_delka_dpn.setValue(
            1 if neomezena else int(profil.maximalni_delka_dpn)
        )
        self.maximalni_delka_dpn.setEnabled(not neomezena and not profil.nemenny)
        self.metoda_dnu_dpn.setCurrentIndex(
            self.metoda_dnu_dpn.findData(profil.metoda_dnu_dpn)
        )
        self.rozsah_dpn.setCurrentIndex(self.rozsah_dpn.findData(profil.rozsah_dpn))
        self.minimalni_delka_hospitalizace.setValue(profil.minimalni_delka_hospitalizace)
        self.zahrnout_den_vzniku_hospitalizace.setChecked(
            profil.zahrnout_den_vzniku_hospitalizace
        )
        self.metoda_dnu_hospitalizace.setCurrentIndex(
            self.metoda_dnu_hospitalizace.findData(profil.metoda_dnu_hospitalizace)
        )

    def _nastavit_editaci(self, povoleno: bool) -> None:
        for widget in (
            self.nazev,
            self.popis,
            self.koeficient_cetnosti,
            self.koeficient_ltifr,
            self.koeficient_ltisr,
            self.minimalni_delka_dpn_ltifr,
            self.minimalni_delka_dpn_soucet,
            self.minimalni_delka_hospitalizace,
            self.zahrnout_smrtelne_do_ltifr,
            self.zahrnout_den_vzniku_urazu,
            self.zahrnout_den_vzniku_hospitalizace,
            self.maximalni_neomezena,
            self.metoda_dnu_dpn,
            self.rozsah_dpn,
            self.metoda_dnu_hospitalizace,
        ):
            widget.setEnabled(povoleno)
        self.maximalni_delka_dpn.setEnabled(
            povoleno and not self.maximalni_neomezena.isChecked()
        )

    def _prepnout_strop(self, neomezena: bool) -> None:
        self.maximalni_delka_dpn.setEnabled(
            not neomezena and self.nazev.isEnabled()
        )

    def _ukazat_rezim(self) -> None:
        if self._novy:
            self.rezim.setText("Založení nového profilu")
            self.info.setText(
                "Vyplňte parametry nového vlastního profilu a uložte ho. "
                "Vestavěný profil Standardní statistika zůstává beze změny."
            )
            return
        if self._nacteny is not None and self._nacteny.nemenny:
            self.rezim.setText("Prohlížení vestavěného profilu")
            self.info.setText(
                "Vestavěný profil Standardní statistika nelze měnit ani odstranit."
            )
            return
        self.rezim.setText("Úprava vlastního profilu")
        self.info.setText("Vlastní profil se použije až při dalším výpočtu.")

    def _obnovit_tlacitka(self) -> None:
        vlastni = self._novy or (
            self._nacteny is not None and not self._nacteny.nemenny
        )
        self.ulozit_btn.setEnabled(vlastni)
        self.smazat_btn.setEnabled(
            self._nacteny is not None and not self._nacteny.nemenny and not self._novy
        )

    def _aktualni(self) -> tuple[object, ...]:
        return (
            self.nazev.text(),
            self.popis.text(),
            self.koeficient_cetnosti.text(),
            self.koeficient_ltifr.text(),
            self.koeficient_ltisr.text(),
            self.minimalni_delka_dpn_ltifr.value(),
            self.zahrnout_smrtelne_do_ltifr.isChecked(),
            self.minimalni_delka_dpn_soucet.value(),
            self.zahrnout_den_vzniku_urazu.isChecked(),
            self.maximalni_neomezena.isChecked(),
            self.maximalni_delka_dpn.value(),
            self.metoda_dnu_dpn.currentData(),
            self.rozsah_dpn.currentData(),
            self.minimalni_delka_hospitalizace.value(),
            self.zahrnout_den_vzniku_hospitalizace.isChecked(),
            self.metoda_dnu_hospitalizace.currentData(),
        )

    def _sestavit_profil(self) -> StatistickyProfil:
        nazev = self.nazev.text().strip()
        if not nazev:
            raise ValueError("Název profilu musí být vyplněný.")
        popis = self.popis.text().strip() or None
        if self._novy or self._nacteny is None:
            identifikator = _identifikator(
                nazev,
                {profil.identifikator for profil in nacti_profily()},
            )
        else:
            identifikator = self._nacteny.identifikator
        maximalni = (
            NEOMEZENA_DELKA_DPN
            if self.maximalni_neomezena.isChecked()
            else self.maximalni_delka_dpn.value()
        )
        return StatistickyProfil(
            identifikator,
            nazev,
            popis=popis,
            koeficient_cetnosti=_parsovat_koeficient(
                self.koeficient_cetnosti.text(),
                "Koeficient četnosti",
            ),
            koeficient_ltifr=_parsovat_koeficient(
                self.koeficient_ltifr.text(),
                "Koeficient LTIFR",
            ),
            koeficient_ltisr=_parsovat_koeficient(
                self.koeficient_ltisr.text(),
                "Koeficient LTISR",
            ),
            minimalni_delka_dpn_ltifr=self.minimalni_delka_dpn_ltifr.value(),
            zahrnout_smrtelne_do_ltifr=self.zahrnout_smrtelne_do_ltifr.isChecked(),
            minimalni_delka_dpn_soucet=self.minimalni_delka_dpn_soucet.value(),
            zahrnout_den_vzniku_urazu=self.zahrnout_den_vzniku_urazu.isChecked(),
            maximalni_delka_dpn=maximalni,
            metoda_dnu_dpn=self.metoda_dnu_dpn.currentData() or METODA_DNU_DPN_A,
            rozsah_dpn=self.rozsah_dpn.currentData() or ROZSAH_VSECHNY_DPN,
            minimalni_delka_hospitalizace=self.minimalni_delka_hospitalizace.value(),
            zahrnout_den_vzniku_hospitalizace=(
                self.zahrnout_den_vzniku_hospitalizace.isChecked()
            ),
            metoda_dnu_hospitalizace=(
                self.metoda_dnu_hospitalizace.currentData() or METODA_DNU_HOSPITALIZACE_A
            ),
        )
