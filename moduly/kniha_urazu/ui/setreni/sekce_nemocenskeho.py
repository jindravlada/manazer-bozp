"""Sekce podkladů k nemocenskému po souvislých úsecích DPN.

Výpočet bere návrh období, takže se mění ještě před uložením úrazu.
Odeslání se zapisuje až při uložení administrace. Vlastní lhůta se nezobrazuje.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QGroupBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from core.widgets.nullable_date_edit import NullableDateEdit
from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske import useky_podkladu_nemocenskeho
from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
    PRIRAZENI_USEK,
    ZPUSOBY_ODESLANI,
    NemocenskeChyba,
    OdeslaniPodkladuNemocenskeho,
    duvod_data_odeslani,
    nacist_evidenci_odeslani,
    ulozit_odeslani_useku,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    NavrhOpakovaneDpn,
    ZDROJ_OPAKOVANE,
    ZDROJ_PRVOTNI,
    accident_episode_service,
)

STAV_NEVZNIKLA = "Povinnost dosud nevznikla."
STAV_ODESLAT = "Podklady je nutné odeslat."
STAV_ODESLANO = "Podklady odeslány."
STAV_NEVZTAHUJE = "Povinnost se nevztahuje."
TEXT_NELZE = "Úseky DPN nelze spočítat. Povinnost podkladů se neodvozuje."
TEXT_USEKY = (
    "Oddělená období se nesčítají. Období, které začíná hned následující "
    "kalendářní den, je jeden souvislý úsek. Výpočet předpokládá stejnou "
    "pojištěnou činnost."
)
TEXT_HISTORIE = (
    "Historický údaj z původní evidence nelze jednoznačně přiřadit "
    "k souvislému úseku DPN. Automaticky nesplňuje žádnou současnou povinnost."
)

_STYL = {
    "done": (
        "font-weight: bold; color: #0b5d1e; background: #d9f0dd; "
        "border: 1px solid #91c79c; border-radius: 3px; padding: 8px;"
    ),
    "pending": (
        "font-weight: bold; color: #7a4b00; background: #fff3cd; "
        "border: 1px solid #d6b656; border-radius: 3px; padding: 8px;"
    ),
    "neutral": (
        "font-weight: bold; color: #334155; background: #eef2f6; "
        "border: 1px solid #c5d0dc; border-radius: 3px; padding: 8px;"
    ),
}


def text_stavu(*, odeslano: bool, vyzadovana: bool, vyjimka: bool) -> tuple[str, str]:
    """Text a druh barvy. Odeslání má přednost, červený stav po termínu není."""
    if odeslano:
        return STAV_ODESLANO, "done"
    if vyjimka:
        return STAV_NEVZTAHUJE, "neutral"
    if vyzadovana:
        return STAV_ODESLAT, "pending"
    return STAV_NEVZNIKLA, "neutral"


def ceske_datum(value: date | None) -> str:
    if value is None:
        return "dosud"
    return value.strftime("%d.%m.%Y")


def _dnu(pocet: int) -> str:
    if pocet == 1:
        return "1 kalendářní den"
    if 2 <= pocet <= 4:
        return f"{pocet} kalendářní dny"
    return f"{pocet} kalendářních dnů"


class _BlokUseku(QGroupBox):
    zmena = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("UsekNemocenskeho")
        self.zdroj = ZDROJ_PRVOTNI
        self.period_id: int | None = None
        self.zahajeni: date | None = None
        self.rozhodny_den: date | None = None
        self.vyzadovana = False
        self.vyjimka = False
        self._predano_puvodni: bool | None = None
        self._kompletni_puvodni: bool | None = None
        self._datum_text = ""
        self.vymazano = False
        self._nacitani = False

        self.stav = QLabel()
        self.stav.setObjectName("StavNemocenskeho")
        self.stav.setWordWrap(True)
        self.delka = QLabel()
        self.delka.setObjectName("DelkaNemocenskeho")
        self.puvodni_datum = QLabel()
        self.puvodni_datum.setObjectName("PuvodniDatumNemocenskeho")
        self.puvodni_datum.setWordWrap(True)
        self.puvodni_datum.hide()
        self.datum = NullableDateEdit()
        self.datum.setObjectName("DatumOdeslaniNemocenskeho")
        self.upozorneni = QLabel()
        self.upozorneni.setObjectName("UpozorneniDataNemocenskeho")
        self.upozorneni.setWordWrap(True)
        self.upozorneni.setStyleSheet("color: #b45309;")
        self.upozorneni.hide()
        self.cas = QLineEdit()
        self.cas.setPlaceholderText("např. 14:35")
        self.zpusob = QComboBox()
        self.zpusob.setObjectName("ZpusobOdeslaniNemocenskeho")
        self.zpusob.addItem("", "")
        for nazev in ZPUSOBY_ODESLANI:
            self.zpusob.addItem(nazev, nazev)
        self.upresneni = QLineEdit()
        self.upresneni.setPlaceholderText("Upřesnit způsob odeslání")

        form = QFormLayout(self)
        form.addRow(self.stav)
        form.addRow("Délka:", self.delka)
        form.addRow("Datum odeslání:", self.datum)
        form.addRow(self.upozorneni)
        form.addRow(self.puvodni_datum)
        form.addRow("Čas odeslání:", self.cas)
        form.addRow("Způsob odeslání:", self.zpusob)
        form.addRow("Upřesnění:", self.upresneni)

        self.datum.dateChanged.connect(self._po_datu)
        self.cas.textChanged.connect(self._ohlasit)
        self.zpusob.currentIndexChanged.connect(self._ohlasit)
        self.upresneni.textChanged.connect(self._ohlasit)

    def lze_ulozit(self) -> bool:
        return self.zdroj == ZDROJ_PRVOTNI or self.period_id is not None

    def nastav_usek(
        self,
        *,
        zdroj: str,
        period_id: int | None,
        zahajeni: date,
        ukonceni: date | None,
        delka_dnu: int,
        vyzadovana: bool,
        vyjimka: bool,
        probiha: bool = False,
        rozhodny_den: date | None = None,
    ) -> None:
        self.zdroj = zdroj
        self.period_id = period_id
        self.zahajeni = zahajeni
        self.rozhodny_den = rozhodny_den
        self.vyzadovana = vyzadovana
        self.vyjimka = vyjimka
        konec = None if probiha and ukonceni is None else ukonceni
        self.setTitle(f"{ceske_datum(zahajeni)} – {ceske_datum(konec)}")
        text = _dnu(delka_dnu)
        if probiha:
            text += " k rozhodnému dni"
        self.delka.setText(text)
        lze = self.lze_ulozit()
        for widget in (self.datum, self.cas, self.zpusob, self.upresneni):
            widget.setEnabled(lze)
        self.datum.setToolTip(
            ""
            if lze
            else "Odeslání lze zapsat až po uložení tohoto období DPN."
        )
        self._obnov_stav()

    def nacti_odeslani(self, odeslani: OdeslaniPodkladuNemocenskeho | None) -> None:
        self._nacitani = True
        self.vymazano = False
        self._predano_puvodni = None if odeslani is None else odeslani.predano
        self._kompletni_puvodni = None if odeslani is None else odeslani.kompletni
        self._datum_text = "" if odeslani is None or not odeslani.datum_text else odeslani.datum_text
        self.datum.set_date_value(None if odeslani is None else odeslani.datum)
        self.cas.setText("" if odeslani is None or not odeslani.cas else odeslani.cas)
        self.upresneni.setText(
            "" if odeslani is None or not odeslani.upresneni else odeslani.upresneni
        )
        zpusob = "" if odeslani is None or not odeslani.zpusob else odeslani.zpusob
        self._nastav_zpusob(zpusob)
        self._ukaz_puvodni_datum()
        self._nacitani = False
        self._obnov_stav()

    def prevezmi(self, zdroj: "_BlokUseku") -> None:
        self._nacitani = True
        self.vymazano = zdroj.vymazano
        self._predano_puvodni = zdroj._predano_puvodni
        self._kompletni_puvodni = zdroj._kompletni_puvodni
        self._datum_text = zdroj._datum_text
        self.datum.set_date_value(zdroj.datum.get_date())
        self.cas.setText(zdroj.cas.text())
        self.upresneni.setText(zdroj.upresneni.text())
        self._nastav_zpusob(str(zdroj.zpusob.currentData() or ""))
        self._ukaz_puvodni_datum()
        self._nacitani = False
        self._obnov_stav()

    def duvod_data(self) -> str | None:
        if self.zahajeni is None or self.rozhodny_den is None:
            return None
        return duvod_data_odeslani(
            self.datum.get_date(),
            self.zahajeni,
            self.rozhodny_den,
        )

    def odeslano(self) -> bool:
        datum = self.datum.get_date()
        if datum is not None:
            return self.duvod_data() is None
        if self.vymazano:
            return False
        return bool(
            self._predano_puvodni or self._kompletni_puvodni or self._datum_text.strip()
        )

    def snapshot(self) -> tuple:
        datum = self.datum.get_date()
        return (
            self.zdroj,
            self.period_id,
            "" if datum is None else datum.isoformat(),
            self.cas.text().strip(),
            str(self.zpusob.currentData() or ""),
            self.upresneni.text().strip(),
            self.vymazano,
            self.odeslano(),
        )

    def uloz(self, accident_id: int) -> None:
        if not self.lze_ulozit():
            return
        period_id = None if self.zdroj == ZDROJ_PRVOTNI else self.period_id
        datum = self.datum.get_date()
        if datum is not None:
            predano: bool | None = True
            kompletni = self._kompletni_puvodni if self._kompletni_puvodni else None
            datum_text = None
        elif self.vymazano:
            predano = False
            kompletni = None
            datum_text = None
        else:
            predano = self._predano_puvodni if isinstance(self._predano_puvodni, bool) else None
            kompletni = (
                self._kompletni_puvodni if isinstance(self._kompletni_puvodni, bool) else None
            )
            datum_text = self._datum_text or None
        ulozit_odeslani_useku(
            accident_id,
            period_id,
            predano=predano,
            kompletni=kompletni,
            datum=datum,
            cas=self.cas.text(),
            zpusob=str(self.zpusob.currentData() or ""),
            upresneni=self.upresneni.text(),
            datum_text=datum_text,
            rozhodny_den=self.rozhodny_den,
        )
        if datum is not None:
            self._predano_puvodni = True
            self._datum_text = ""
        elif self.vymazano:
            self._predano_puvodni = False
            self._kompletni_puvodni = None
            self._datum_text = ""
        self.vymazano = False
        self._ukaz_puvodni_datum()

    def _nastav_zpusob(self, zpusob: str) -> None:
        if zpusob and self.zpusob.findData(zpusob) < 0:
            self.zpusob.addItem(zpusob, zpusob)
        index = self.zpusob.findData(zpusob)
        self.zpusob.setCurrentIndex(index if index >= 0 else 0)

    def _ukaz_puvodni_datum(self) -> None:
        text = self._datum_text.strip()
        if text and self.datum.get_date() is None and not self.vymazano:
            self.puvodni_datum.setText(f"Původní datum z evidence: {text}")
            self.puvodni_datum.show()
        else:
            self.puvodni_datum.clear()
            self.puvodni_datum.hide()

    def _po_datu(self) -> None:
        if self._nacitani:
            return
        self.vymazano = self.datum.get_date() is None
        if self.datum.get_date() is not None or self.vymazano:
            self._datum_text = ""
        self._ukaz_puvodni_datum()
        self._ohlasit()

    def _ohlasit(self, *_args) -> None:
        if self._nacitani:
            return
        self._obnov_stav()
        self.zmena.emit()

    def _obnov_stav(self) -> None:
        text, druh = text_stavu(
            odeslano=self.odeslano(),
            vyzadovana=self.vyzadovana,
            vyjimka=self.vyjimka,
        )
        self.stav.setText(text)
        self.stav.setStyleSheet(_STYL[druh])
        duvod = self.duvod_data()
        if duvod:
            self.upozorneni.setText(duvod)
            self.upozorneni.show()
        else:
            self.upozorneni.clear()
            self.upozorneni.hide()


class SekceNemocenskeho(QWidget):
    """Bloky úseků a oddělená historická evidence. Sama úraz neukládá."""

    zmena = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SekceNemocenskeho")
        self._accident_id: int | None = None
        self._bloky: list[_BlokUseku] = []
        self._historie: QGroupBox | None = None
        self._nelze: QLabel | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._layout = layout
        napoveda = QLabel(TEXT_USEKY)
        napoveda.setWordWrap(True)
        napoveda.setObjectName("InfoText")
        napoveda.setStyleSheet("color: #64748b;")
        layout.addWidget(napoveda)

    def ma_obsah(self) -> bool:
        return bool(self._bloky or self._historie or self._nelze)

    def bloky(self) -> tuple[_BlokUseku, ...]:
        return tuple(self._bloky)

    def snapshot(self) -> tuple:
        return tuple(blok.snapshot() for blok in self._bloky if blok.lze_ulozit())

    def uloz(self) -> None:
        if self._accident_id is None:
            return
        for blok in self._bloky:
            if not blok.lze_ulozit():
                continue
            duvod = blok.duvod_data()
            if duvod:
                raise NemocenskeChyba(duvod)
        for blok in self._bloky:
            blok.uloz(self._accident_id)

    def obnov_z_navrhu(
        self,
        *,
        accident_id: int | None,
        accident_date: date | None,
        dpn_od: date | None,
        dpn_do: date | None,
        opakovane: list[dict],
        rozhodny_den: date,
        cizi_zamestnanec: bool,
    ) -> None:
        """Přestaví úseky z návrhu. Rozepsané odeslání stejné identity zachová."""
        self._accident_id = accident_id
        rozpracovane = {
            (blok.zdroj, blok.period_id): blok for blok in self._bloky
        }
        self._vymazat_obsah()
        if accident_id is None:
            self.zmena.emit()
            return
        prehled = accident_episode_service.prehled_navrhu_dpn(
            accident_id=accident_id,
            accident_date=accident_date,
            dpn_od=dpn_od,
            dpn_do=dpn_do,
            opakovane=[
                NavrhOpakovaneDpn(
                    period_id=polozka.get("period_id"),
                    zahajeni=polozka.get("zahajeni"),
                    ukonceni=polozka.get("ukonceni"),
                    odstranit=bool(polozka.get("odstranit")),
                )
                for polozka in opakovane
            ],
            rozhodny_den=rozhodny_den,
        )
        vysledek = useky_podkladu_nemocenskeho(
            prehled,
            cizi_zamestnanec=cizi_zamestnanec,
        )
        evidence = nacist_evidenci_odeslani(accident_id)
        if not vysledek.lze_vypocitat:
            self._nelze = QLabel(TEXT_NELZE)
            self._nelze.setWordWrap(True)
            self._nelze.setObjectName("StavNemocenskeho")
            self._nelze.setStyleSheet(_STYL["neutral"])
            self._layout.addWidget(self._nelze)
        else:
            ulozene = {
                _klic_odeslani(zaznam): zaznam
                for zaznam in evidence.useky
                if zaznam.prirazeni == PRIRAZENI_USEK
            }
            for usek in vysledek.useky:
                blok = _BlokUseku()
                blok.nastav_usek(
                    zdroj=usek.identita_zdroj,
                    period_id=usek.identita_obdobi,
                    zahajeni=usek.zahajeni,
                    ukonceni=usek.ukonceni,
                    delka_dnu=usek.delka_dnu,
                    vyzadovana=usek.vyzadovana,
                    vyjimka=vysledek.vyjimka_cizi_zamestnanec,
                    probiha=usek.probiha,
                    rozhodny_den=rozhodny_den,
                )
                klic = (usek.identita_zdroj, usek.identita_obdobi)
                if klic in rozpracovane:
                    blok.prevezmi(rozpracovane[klic])
                else:
                    blok.nacti_odeslani(ulozene.get(klic))
                blok.zmena.connect(self.zmena.emit)
                self._bloky.append(blok)
                self._layout.addWidget(blok)
        self._zobraz_historii(evidence.historicka)
        self.zmena.emit()

    def _zobraz_historii(self, historie: OdeslaniPodkladuNemocenskeho | None) -> None:
        if historie is None:
            self._historie = None
            return
        box = QGroupBox("Historický údaj")
        box.setObjectName("HistorieNemocenskeho")
        form = QFormLayout(box)
        text = QLabel(TEXT_HISTORIE)
        text.setWordWrap(True)
        text.setObjectName("InfoText")
        form.addRow(text)
        if historie.datum is not None:
            form.addRow("Datum odeslání:", QLabel(ceske_datum(historie.datum)))
        elif historie.datum_text:
            form.addRow("Datum odeslání:", QLabel(historie.datum_text))
        if historie.zpusob:
            form.addRow("Způsob odeslání:", QLabel(historie.zpusob))
        if historie.upresneni:
            form.addRow("Upřesnění:", QLabel(historie.upresneni))
        self._historie = box
        self._layout.addWidget(box)

    def _vymazat_obsah(self) -> None:
        for blok in self._bloky:
            blok.setParent(None)
            blok.deleteLater()
        self._bloky.clear()
        if self._historie is not None:
            self._historie.setParent(None)
            self._historie.deleteLater()
            self._historie = None
        if self._nelze is not None:
            self._nelze.setParent(None)
            self._nelze.deleteLater()
            self._nelze = None


def _klic_odeslani(
    zaznam: OdeslaniPodkladuNemocenskeho,
) -> tuple[str, int | None]:
    if zaznam.period_id is None:
        return (ZDROJ_PRVOTNI, None)
    return (ZDROJ_OPAKOVANE, zaznam.period_id)
