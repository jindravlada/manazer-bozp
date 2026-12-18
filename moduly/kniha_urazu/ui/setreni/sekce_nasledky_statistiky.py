"""Oddíl statistických následků v Administraci úrazu."""

from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import QComboBox, QGroupBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core.widgets.nullable_date_edit import NullableDateEdit
from moduly.kniha_urazu.modely.accident import (
    STAV_NASLEDKU_ANO,
    STAV_NASLEDKU_NEZJISTENO,
    STAVY_NASLEDKU,
)

NADPIS_NASLEDKY = "Následky pracovního úrazu – statistické údaje"
TEXT_NASLEDKY = (
    "Tyto údaje slouží výhradně pro statistické vyhodnocování pracovní úrazovosti "
    "a neovlivňují automatické hlídání povinností. Smrtelný pracovní úraz nastaví "
    "úmrtí v důsledku pracovního úrazu na Ano. Evidované úmrtí druh pracovního úrazu nemění."
)


class SekceNasledkuStatistiky(QGroupBox):
    """Dva nezávislé údaje. Datum je vidět jen při volbě Ano."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NasledkyStatistiky")
        self.setTitle(NADPIS_NASLEDKY)

        layout = QVBoxLayout(self)
        info = QLabel(TEXT_NASLEDKY)
        info.setObjectName("InfoText")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.zsu_stav = self._combo("ZsuStav")
        self.zsu_datum = NullableDateEdit()
        self.zsu_datum.setObjectName("ZsuDatum")
        self.zsu_datum_radek = self._radek_data("Datum prokázání:", self.zsu_datum)
        layout.addLayout(self._radek_stavu("Ztížení společenského uplatnění:", self.zsu_stav))
        layout.addWidget(self.zsu_datum_radek)

        self.umrti_stav = self._combo("UmrtiStav")
        self.umrti_datum = NullableDateEdit()
        self.umrti_datum.setObjectName("UmrtiDatum")
        self.umrti_datum_radek = self._radek_data("Datum úmrtí:", self.umrti_datum)
        layout.addLayout(
            self._radek_stavu("Úmrtí v důsledku pracovního úrazu:", self.umrti_stav)
        )
        layout.addWidget(self.umrti_datum_radek)

        self._smrtelny = False
        self._aplikuji = False
        self.zsu_stav.currentIndexChanged.connect(self._prepnout_zsu)
        self.umrti_stav.currentIndexChanged.connect(self._prepnout_umrti)
        self._prepnout_zsu()
        self._prepnout_umrti()

    def nacti(self, accident) -> None:
        self._nastav(
            getattr(accident, "zsu_stav", "") or STAV_NASLEDKU_NEZJISTENO,
            getattr(accident, "zsu_datum", None),
            getattr(accident, "umrti_dusledek_stav", "") or STAV_NASLEDKU_NEZJISTENO,
            getattr(accident, "umrti_dusledek_datum", None),
        )

    def hodnoty(self) -> dict:
        return {
            "zsu_stav": self.zsu_stav.currentText(),
            "zsu_datum": self._datum(self.zsu_stav, self.zsu_datum),
            "umrti_stav": self.umrti_stav.currentText(),
            "umrti_datum": self._datum(self.umrti_stav, self.umrti_datum),
        }

    def snapshot(self) -> dict:
        data = self.hodnoty()
        return {
            "zsu_stav": data["zsu_stav"],
            "zsu_datum": self._text_data(data["zsu_datum"]),
            "umrti_stav": data["umrti_stav"],
            "umrti_datum": self._text_data(data["umrti_datum"]),
        }

    @staticmethod
    def _vyber(combo: QComboBox, stav: str) -> None:
        index = combo.findText(stav)
        combo.setCurrentIndex(index if index >= 0 else 0)

    def _nastav(self, zsu_stav: str, zsu_datum, umrti_stav: str, umrti_datum) -> None:
        self._vyber(self.zsu_stav, zsu_stav)
        self.zsu_datum.set_date_value(zsu_datum if zsu_stav == STAV_NASLEDKU_ANO else None)
        self._vyber(self.umrti_stav, umrti_stav)
        self.umrti_datum.set_date_value(
            umrti_datum if umrti_stav == STAV_NASLEDKU_ANO else None
        )
        self._prepnout_zsu()
        self._prepnout_umrti()

    def _prepnout_zsu(self) -> None:
        self._ukaz_datum(self.zsu_stav, self.zsu_datum, self.zsu_datum_radek)

    def nastav_smrtelny_druh(self, smrtelny: bool) -> None:
        """Smrtelný druh zamkne stav na Ano. Jiný druh ruční volbu vrátí."""
        self._smrtelny = smrtelny
        self.umrti_stav.setEnabled(not smrtelny)
        if smrtelny and self.umrti_stav.currentText() != STAV_NASLEDKU_ANO:
            self._vyber(self.umrti_stav, STAV_NASLEDKU_ANO)

    def aplikuj_umrti(self, stav: str, datum, smrtelny: bool) -> None:
        self._aplikuji = True
        try:
            self._smrtelny = smrtelny
            self.umrti_stav.setEnabled(not smrtelny)
            self._nastav(
                self.zsu_stav.currentText(),
                self._datum(self.zsu_stav, self.zsu_datum),
                STAV_NASLEDKU_ANO if smrtelny else stav,
                datum,
            )
        finally:
            self._aplikuji = False

    def _prepnout_umrti(self) -> None:
        if self._smrtelny and self.umrti_stav.currentText() != STAV_NASLEDKU_ANO:
            self._vyber(self.umrti_stav, STAV_NASLEDKU_ANO)
            return
        self._ukaz_datum(self.umrti_stav, self.umrti_datum, self.umrti_datum_radek)

    @staticmethod
    def _combo(object_name: str) -> QComboBox:
        combo = QComboBox()
        combo.setObjectName(object_name)
        combo.addItems(list(STAVY_NASLEDKU))
        combo.setCurrentText(STAV_NASLEDKU_NEZJISTENO)
        return combo

    @staticmethod
    def _radek_stavu(text: str, combo: QComboBox) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(QLabel(text))
        row.addWidget(combo, 1)
        return row

    @staticmethod
    def _radek_data(text: str, editor: NullableDateEdit) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(text))
        layout.addWidget(editor, 1)
        return row

    @staticmethod
    def _ukaz_datum(combo: QComboBox, editor: NullableDateEdit, row: QWidget) -> None:
        ano = combo.currentText() == STAV_NASLEDKU_ANO
        row.setVisible(ano)
        if not ano:
            editor.clear_date()

    @staticmethod
    def _datum(combo: QComboBox, editor: NullableDateEdit) -> date | None:
        if combo.currentText() != STAV_NASLEDKU_ANO:
            return None
        return editor.get_date()

    @staticmethod
    def _text_data(value: date | None) -> str:
        if value is None:
            return ""
        return value.isoformat()
