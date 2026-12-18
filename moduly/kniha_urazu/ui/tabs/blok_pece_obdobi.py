"""Rozbalovací blok jednoho období DPN na záložce péče."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QWidget

from core.widgets.nullable_date_edit import NullableDateEdit
from moduly.kniha_urazu.sluzby.accident_dpn_care import EXAM_RESULTS, RETURN_MODES
from moduly.kniha_urazu.sluzby.accident_dpn_care_periods import KATEGORIE_PRACE, RIZIKO_JE, RIZIKO_NENI
from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import STYL_STAVU, RozbalovaciBlok

VOLBA_ZE_SPOLECNE = "ze společných údajů"
TEXT_POKRACOVANI = (
    "Pokračování nepřetržitého přerušení práce od {zacatek}. "
    "Navazující období se nesčítají jako oddělené úseky."
)
TEXT_NAVZUJE_DALSI = (
    "Na toto období bezprostředně navazuje další DPN. "
    "Společně tvoří jedno nepřetržité přerušení práce"
)
TEXT_HISTORIE = "Historická prohlídka dne {datum} zůstává uložená a pozdější návrat nesplňuje."
TEXT_NELZE = "Délku přerušení nelze spočítat. Povinnost prohlídky se neodvozuje."
TEXT_PROBIHA = "DPN probíhá. Povinnost mimořádné prohlídky zatím nevzniká."
TEXT_SOUCAST = "Povinnost prohlídky se posuzuje až na konci tohoto nepřetržitého přerušení."


def ceske_datum(value: date | None) -> str:
    if value is None:
        return ""
    return value.strftime("%d.%m.%Y")


class BlokPeceObdobi(RozbalovaciBlok):
    """Jedno období. Prázdná kategorie a riziko dědí společné údaje úrazu."""

    zmena = Signal()

    def __init__(self, *, prvotni: bool, parent: QWidget | None = None) -> None:
        super().__init__(
            oznaceni="Období DPN",
            stav="—",
            druh="neutral",
            rozbaleny=True,
            parent=parent,
        )
        self.prvotni = prvotni
        self.klic: tuple = ("prvotni",) if prvotni else ("obdobi", None, None)
        self.period_id: int | None = None
        self.zahajeni: date | None = None
        self._duvod_prohlidky = ""

        self.pokracovani = self._poznamka()
        self.historie = self._poznamka()
        self.duvod = self._poznamka()
        self.zadost = self._poznamka()
        self.lhuta = self._poznamka()
        self.lhuta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lhuta.setMinimumHeight(36)

        self.kategorie = self._volby_kategorie()
        self.riziko = self._volby_rizika()
        self.return_mode = self._volby_textu(RETURN_MODES)
        self.return_date = NullableDateEdit()
        self.exam_date = NullableDateEdit()
        self.exam_result = self._volby_textu(EXAM_RESULTS)

        form = QWidget()
        self._form = QFormLayout(form)
        self._form.setContentsMargins(0, 0, 0, 0)
        self._form.addRow("Kategorie práce pro toto období:", self.kategorie)
        self._form.addRow("Profesní riziko pro toto období:", self.riziko)
        self._form.addRow("Datum skutečného návratu do práce:", self.return_date)
        self._form.addRow("Způsob návratu:", self.return_mode)
        self._form.addRow(self.lhuta)
        self._form.addRow("Prohlídka provedena dne:", self.exam_date)
        self._form.addRow("Výsledek prohlídky:", self.exam_result)

        self.pridej(self.pokracovani)
        self.pridej(self.historie)
        self.pridej(self.duvod)
        self.pridej(self.zadost)
        self.pridej(form)

        for widget in (
            self.kategorie,
            self.riziko,
            self.return_mode,
            self.exam_result,
        ):
            widget.currentIndexChanged.connect(lambda *_args: self.zmena.emit())
        self.return_date.dateChanged.connect(lambda *_args: self.zmena.emit())
        self.exam_date.dateChanged.connect(lambda *_args: self.zmena.emit())

    def _poznamka(self) -> QLabel:
        label = QLabel()
        label.setWordWrap(True)
        label.setObjectName("MutedText")
        label.hide()
        return label

    def _volby_kategorie(self) -> QComboBox:
        combo = QComboBox()
        combo.addItem(VOLBA_ZE_SPOLECNE, "")
        for kategorie in KATEGORIE_PRACE:
            combo.addItem(kategorie, kategorie)
        return combo

    def _volby_rizika(self) -> QComboBox:
        combo = QComboBox()
        combo.addItem(VOLBA_ZE_SPOLECNE, "")
        combo.addItem("Ano", RIZIKO_JE)
        combo.addItem("Ne", RIZIKO_NENI)
        return combo

    def _volby_textu(self, values: tuple[str, ...]) -> QComboBox:
        combo = QComboBox()
        combo.addItem("", "")
        for value in values:
            combo.addItem(value, value)
        return combo

    def nastav_klic(self, *, period_id: int | None, zahajeni: date | None) -> None:
        self.period_id = period_id
        self.zahajeni = zahajeni
        self.klic = ("prvotni",) if self.prvotni else ("obdobi", period_id, zahajeni)

    def nastav_zahlavi(self, oznaceni: str, podrobnosti: str, stav: str, druh: str) -> None:
        self._oznaceni = oznaceni
        self._nadpis.setText(f"{oznaceni} · {podrobnosti}" if podrobnosti else oznaceni)
        self.odznak.setText(stav)
        self.odznak.setStyleSheet(STYL_STAVU[druh])

    def nastav_texty(
        self,
        *,
        pokracovani: str,
        historie: str,
        duvod: str,
        zadost: str,
        lhuta: str,
        styl_lhuty: str,
    ) -> None:
        self._nastav_label(self.pokracovani, pokracovani)
        self._nastav_label(self.historie, historie)
        self._nastav_label(self.duvod, duvod)
        self._nastav_label(self.zadost, zadost)
        self._nastav_label(self.lhuta, lhuta)
        if lhuta:
            self.lhuta.setStyleSheet(styl_lhuty)

    def _nastav_label(self, label: QLabel, text: str) -> None:
        label.setText(text)
        label.setVisible(bool(text))

    def nacti(self, data: dict) -> None:
        self._duvod_prohlidky = str(data.get("duvod_prohlidky") or "")
        self._nastav_combo(self.kategorie, data.get("kategorie_prace") or "")
        self._nastav_combo(self.riziko, data.get("profesni_riziko") or "")
        self._nastav_combo(self.return_mode, data.get("zpusob_navratu") or "")
        self._nastav_combo(self.exam_result, data.get("vysledek_prohlidky") or "")
        self.return_date.set_date_value(data.get("datum_navratu"))
        self.exam_date.set_date_value(data.get("datum_prohlidky"))

    def export(self) -> dict:
        return {
            "prvotni": self.prvotni,
            "period_id": self.period_id,
            "zahajeni": self.zahajeni,
            "datum_navratu": self.return_date.get_date(),
            "zpusob_navratu": self._hodnota(self.return_mode),
            "datum_prohlidky": self.exam_date.get_date(),
            "vysledek_prohlidky": self._hodnota(self.exam_result),
            "duvod_prohlidky": self._duvod_prohlidky,
            "kategorie_prace": self._hodnota(self.kategorie),
            "profesni_riziko": self._hodnota(self.riziko),
        }

    def _hodnota(self, combo: QComboBox) -> str:
        data = combo.currentData()
        if isinstance(data, str):
            return data
        return (combo.currentText() or "").strip()

    def _nastav_combo(self, combo: QComboBox, value: str) -> None:
        text = (value or "").strip()
        combo.blockSignals(True)
        for index in range(combo.count()):
            if combo.itemData(index) == text or combo.itemText(index) == text:
                combo.setCurrentIndex(index)
                combo.blockSignals(False)
                return
        combo.setCurrentIndex(0)
        combo.blockSignals(False)
