"""Záložka Roční cíle.

Cílové hodnoty roku se ukládají existující službou. Prázdné pole cíl ruší,
nula je platný cíl nula.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.widgets.editor_dialog_controller import confirm_unsaved_editor_close
from moduly.statistiky.sluzby.statisticke_zazemi import (
    ZazemiChyba,
    nacti_rocni_cile,
    ulozit_rocni_cil,
)

_POLE = (
    ("cetnost_vsech", "Četnost všech úrazů", False),
    ("cetnost_s_dpn", "Četnost úrazů s DPN", False),
    ("cetnost_dpn_delsi_nez_3", "Četnost úrazů s DPN delší než 3 dny", False),
    ("ltifr", "LTIFR", False),
    ("ltisr", "LTISR", False),
    ("pocet_celkem", "Počet pracovních úrazů", True),
    ("pocet_bez_dpn", "Počet úrazů bez DPN", True),
    ("pocet_s_dpn", "Počet úrazů s DPN", True),
    ("pocet_dpn_delsi_nez_3", "Počet úrazů s DPN delší než 3 dny", True),
    ("pocet_zavaznych", "Počet závažných úrazů", True),
    ("pocet_smrtelnych", "Počet smrtelných úrazů", True),
    ("prumerna_delka_ukoncene_dpn", "Průměrná délka ukončené DPN", False),
)
_NEULOZENE = "V ročních cílech jsou neuložené změny. Chcete je uložit?"


def _text_hodnoty(hodnota: Decimal | int | None) -> str:
    if hodnota is None:
        return ""
    if type(hodnota) is int:
        return str(hodnota)
    text = format(hodnota, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _parsovat(text: str, nazev: str, cele: bool) -> Decimal | int | None:
    hodnota = text.strip().replace(" ", "").replace(",", ".")
    if not hodnota:
        return None
    if cele:
        if not hodnota.isdigit():
            raise ValueError(f"{nazev} musí být celé nezáporné číslo, nebo prázdné.")
        return int(hodnota)
    try:
        cislo = Decimal(hodnota)
    except InvalidOperation as exc:
        raise ValueError(f"{nazev} musí být nezáporné číslo, nebo prázdné.") from exc
    if not cislo.is_finite() or cislo < 0:
        raise ValueError(f"{nazev} musí být nezáporné číslo, nebo prázdné.")
    return cislo


class RocniCilePanel(QWidget):
    def __init__(
        self,
        dnes: date,
        *,
        po_ulozeni: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._dnes = dnes
        self._po_ulozeni = po_ulozeni
        self._nacteny_rok = dnes.year
        self._baseline: tuple[str, ...] = ()
        self._blokovat_rok = False
        self._pole: dict[str, QLineEdit] = {}

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        nadpis = QLabel("Roční cíle")
        nadpis.setObjectName("SectionTitle")
        layout.addWidget(nadpis)
        info = QLabel(
            "Cíle jsou volitelné. Prázdné pole cíl nestanoví. Nula je platný cíl."
        )
        info.setObjectName("InfoText")
        info.setWordWrap(True)
        layout.addWidget(info)

        radek = QHBoxLayout()
        radek.addWidget(QLabel("Rok"))
        self.rok = QSpinBox()
        self.rok.setRange(1, 9999)
        self.rok.setValue(dnes.year)
        radek.addWidget(self.rok)
        radek.addStretch()
        self.ulozit_btn = QPushButton("Uložit")
        self.ulozit_btn.setObjectName("PrimaryButton")
        self.smazat_btn = QPushButton("Odstranit")
        radek.addWidget(self.ulozit_btn)
        radek.addWidget(self.smazat_btn)
        layout.addLayout(radek)

        formular = QFormLayout()
        for klic, popisek, _cele in _POLE:
            pole = QLineEdit()
            self._pole[klic] = pole
            formular.addRow(popisek, pole)
        layout.addLayout(formular)
        self.stav = QLabel()
        self.stav.setObjectName("MutedText")
        self.stav.setWordWrap(True)
        layout.addWidget(self.stav)
        layout.addStretch()

        self.rok.valueChanged.connect(self._zmenit_rok)
        self.ulozit_btn.clicked.connect(self.ulozit)
        self.smazat_btn.clicked.connect(self.smazat)
        self.nacist()

    def has_unsaved_changes(self) -> bool:
        return self._aktualni() != self._baseline

    def confirm_leave(self) -> bool:
        if not self.has_unsaved_changes():
            return True
        decision = confirm_unsaved_editor_close(
            self,
            title="Roční cíle",
            text=_NEULOZENE,
        )
        if decision == "cancel":
            return False
        if decision == "save":
            return self.ulozit()
        self.nacist()
        return True

    def nacist(self) -> None:
        rok = self._nacteny_rok
        cile = nacti_rocni_cile(rok)
        cil = cile[0] if cile else None
        for klic, _popisek, _cele in _POLE:
            hodnota = None if cil is None else getattr(cil, klic)
            self._pole[klic].setText(_text_hodnoty(hodnota))
        self._baseline = self._aktualni()
        self.smazat_btn.setEnabled(cil is not None)
        self.stav.setText("")

    def ulozit(self) -> bool:
        try:
            hodnoty = {
                klic: _parsovat(self._pole[klic].text(), popisek, cele)
                for klic, popisek, cele in _POLE
            }
            ulozit_rocni_cil(self._nacteny_rok, **hodnoty)
        except (ValueError, ZazemiChyba) as exc:
            QMessageBox.warning(self, "Roční cíle", str(exc))
            return False
        self.nacist()
        self.stav.setText("Roční cíle byly uloženy.")
        QMessageBox.information(
            self,
            "Roční cíle",
            "Roční cíle byly úspěšně uloženy.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()
        return True

    def smazat(self) -> None:
        if not self.confirm_leave():
            return
        if not nacti_rocni_cile(self._nacteny_rok):
            return
        odpoved = QMessageBox.question(
            self,
            "Roční cíle",
            f"Odstranit všechny cíle roku {self._nacteny_rok}?",
        )
        if odpoved != QMessageBox.StandardButton.Yes:
            return
        try:
            ulozit_rocni_cil(
                self._nacteny_rok,
                **{klic: None for klic, _popisek, _cele in _POLE},
            )
        except ZazemiChyba as exc:
            QMessageBox.warning(self, "Roční cíle", str(exc))
            return
        self.nacist()
        self.stav.setText("Roční cíle byly odstraněny.")
        QMessageBox.information(
            self,
            "Roční cíle",
            "Roční cíle byly úspěšně odstraněny.",
        )
        if self._po_ulozeni is not None:
            self._po_ulozeni()

    def _aktualni(self) -> tuple[str, ...]:
        return tuple(self._pole[klic].text() for klic, _popisek, _cele in _POLE)

    def _zmenit_rok(self, novy: int) -> None:
        if self._blokovat_rok:
            return
        if novy == self._nacteny_rok:
            return
        if not self.confirm_leave():
            self._blokovat_rok = True
            self.rok.setValue(self._nacteny_rok)
            self._blokovat_rok = False
            return
        self._nacteny_rok = novy
        self.nacist()
