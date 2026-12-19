"""Společný dialog exportu statistik.

Dialog jen skládá výběr a volá existující exportní služby.
Nové statistické výpočty nevznikají.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.export.open_export import open_export_file, open_local_file
from core.services.storage_service import storage_service
from core.ui.native_folder_dialog import choose_existing_directory
from moduly.statistiky.jadro.export_model import (
    EXPORTNI_PREHLEDY,
    PREHLED_ANALYZY,
    PREHLED_CASOVE,
    PREHLED_KVALITA,
    PREHLED_NEMOCI,
    PREHLED_SOUHRN,
    PREHLED_STRUKTURA,
    PREHLED_VYSETROVANI,
    ROZSAH_AKTUALNI,
    ROZSAH_VSECHNA,
    MistniVolbyExportu,
    VyberPrehleduExportu,
)
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.sluzby.export_provedeni import (
    FORMAT_CSV,
    FORMAT_ODT,
    FORMAT_PNG,
    FORMAT_XLSX,
    FORMATY_SLOZKA,
    ExportStatistikChyba,
    VysledekExportuStatistik,
    provest_export_statistik,
    vychozi_nazev_souboru,
)
from moduly.statistiky.sluzby.export_statistik import (
    sestavit_snimek_exportu,
    vychozi_volby,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
)

_REZIMY = {
    REZIM_SPOLECNA: "Společné vyhodnocení",
    REZIM_ZIVA: "Pouze živá evidence",
    REZIM_HISTORICKA: "Pouze historická evidence",
}
_FORMATY = (
    (FORMAT_ODT, "ODT – statistická zpráva"),
    (FORMAT_XLSX, "XLSX – sešit"),
    (FORMAT_CSV, "CSV – tabulky"),
    (FORMAT_PNG, "PNG – grafy"),
)
PREHLEDY_S_GRAFY = frozenset(klic for klic, _nazev in EXPORTNI_PREHLEDY)
PREHLEDY_VICE_ZOBRAZENI = frozenset(
    {
        PREHLED_CASOVE,
        PREHLED_ANALYZY,
        PREHLED_VYSETROVANI,
        PREHLED_NEMOCI,
        PREHLED_STRUKTURA,
        PREHLED_KVALITA,
    }
)
ZALOZKA_NA_PREHLED = {
    "Souhrnný přehled": PREHLED_SOUHRN,
    "Časové analýzy": PREHLED_CASOVE,
    "Analýzy úrazovosti": PREHLED_ANALYZY,
    "Vyšetřování a opatření": PREHLED_VYSETROVANI,
    "Nemoci související s prací": PREHLED_NEMOCI,
    "Struktura zaměstnanců": PREHLED_STRUKTURA,
    "Kvalita dat": PREHLED_KVALITA,
}


def _datum(den: date) -> str:
    return f"{den.day:02d}.{den.month:02d}.{den.year}"


class ExportStatistikDialog(QDialog):
    def __init__(
        self,
        *,
        zacatek: date,
        konec: date,
        rozhodny_den: date,
        rezim: str,
        profil: StatistickyProfil,
        den_struktury: date,
        den_kvality_zamestnancu: date,
        aktualni_prehled: str,
        volby_prehledu: dict[str, MistniVolbyExportu],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export statistik")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(520, 420)
        self.resize(720, 600)
        self._zacatek = zacatek
        self._konec = konec
        self._rozhodny_den = rozhodny_den
        self._rezim = rezim
        self._profil = profil
        self._den_struktury = den_struktury
        self._den_kvality_zamestnancu = den_kvality_zamestnancu
        self._volby = {
            klic: volby_prehledu.get(klic) or vychozi_volby(klic)
            for klic, _nazev in EXPORTNI_PREHLEDY
        }
        self._aktualni_prehled = (
            aktualni_prehled if aktualni_prehled in dict(EXPORTNI_PREHLEDY) else PREHLED_SOUHRN
        )
        self._zvoleny_cil = ""
        self.vysledek: VysledekExportuStatistik | None = None

        koren = QVBoxLayout(self)
        obsah = QWidget()
        layout = QVBoxLayout(obsah)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        nadpis = QLabel("Export statistik")
        nadpis.setObjectName("SectionTitle")
        layout.addWidget(nadpis)

        self.souhrn = QLabel(self._text_souhrnu())
        self.souhrn.setObjectName("InfoText")
        self.souhrn.setWordWrap(True)
        layout.addWidget(self.souhrn)

        format_box = QGroupBox("Formát")
        format_layout = QVBoxLayout(format_box)
        self._formaty = QButtonGroup(self)
        self.format_tlacitka: dict[str, QRadioButton] = {}
        for klic, nazev in _FORMATY:
            tlacitko = QRadioButton(nazev)
            self._formaty.addButton(tlacitko)
            self.format_tlacitka[klic] = tlacitko
            format_layout.addWidget(tlacitko)
        self.format_tlacitka[FORMAT_ODT].setChecked(True)
        self.grafy_odt = QCheckBox("Zahrnout grafy do zprávy")
        self.grafy_odt.setChecked(True)
        format_layout.addWidget(self.grafy_odt)
        layout.addWidget(format_box)

        prehledy_box = QGroupBox("Přehledy")
        prehledy_layout = QVBoxLayout(prehledy_box)
        self.vsechny = QCheckBox("Vybrat všechny")
        prehledy_layout.addWidget(self.vsechny)
        self.prehled_volby: dict[str, QCheckBox] = {}
        self.rozsah_volby: dict[str, QComboBox] = {}
        self._radky_prehledu: dict[str, QWidget] = {}
        for klic, nazev in EXPORTNI_PREHLEDY:
            radek = QWidget()
            radek_layout = QHBoxLayout(radek)
            radek_layout.setContentsMargins(0, 0, 0, 0)
            volba = QCheckBox(nazev)
            radek_layout.addWidget(volba, 1)
            if klic in PREHLEDY_VICE_ZOBRAZENI:
                rozsah = QComboBox()
                rozsah.addItem("Aktuální zobrazení", ROZSAH_AKTUALNI)
                rozsah.addItem("Všechna dostupná zobrazení", ROZSAH_VSECHNA)
                radek_layout.addWidget(rozsah)
                self.rozsah_volby[klic] = rozsah
            prehledy_layout.addWidget(radek)
            self.prehled_volby[klic] = volba
            self._radky_prehledu[klic] = radek
        layout.addWidget(prehledy_box)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(obsah)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        koren.addWidget(scroll, 1)

        tlacitka = QHBoxLayout()
        tlacitka.addStretch()
        self.exportovat_btn = QPushButton("Exportovat")
        self.exportovat_btn.setObjectName("PrimaryButton")
        self.zrusit_btn = QPushButton("Zrušit")
        tlacitka.addWidget(self.exportovat_btn)
        tlacitka.addWidget(self.zrusit_btn)
        koren.addLayout(tlacitka)

        self.vsechny.toggled.connect(self._prepnout_vsechny)
        for volba in self.prehled_volby.values():
            volba.toggled.connect(self._obnovit_stav)
        for tlacitko in self.format_tlacitka.values():
            tlacitko.toggled.connect(self._zmena_formatu)
        self.exportovat_btn.clicked.connect(self.exportovat)
        self.zrusit_btn.clicked.connect(self.reject)

        self._nastavit_vychozi_vyber()
        self._zmena_formatu()

    def aktualni_format(self) -> str:
        for klic, tlacitko in self.format_tlacitka.items():
            if tlacitko.isChecked():
                return klic
        return FORMAT_ODT

    def vybrane_prehledy(self) -> tuple[VyberPrehleduExportu, ...]:
        vyber = []
        for klic, _nazev in EXPORTNI_PREHLEDY:
            if not self._radek_viditelny(klic):
                continue
            if not self.prehled_volby[klic].isChecked():
                continue
            rozsah = ROZSAH_AKTUALNI
            if klic in self.rozsah_volby:
                rozsah = self.rozsah_volby[klic].currentData() or ROZSAH_AKTUALNI
            vyber.append(VyberPrehleduExportu(klic, rozsah, self._volby[klic]))
        return tuple(vyber)

    def vybrat_cil(self) -> bool:
        storage_service.ensure_structure()
        vychozi = str(storage_service.exports_dir)
        format = self.aktualni_format()
        if format in FORMATY_SLOZKA:
            zvolene = choose_existing_directory(
                self,
                "Vybrat cílovou složku exportu",
                vychozi,
            )
            if not zvolene:
                return False
            self._zvoleny_cil = zvolene
            return True
        filtr = "Dokument ODT (*.odt)" if format == FORMAT_ODT else "Sešit Excel (*.xlsx)"
        nazev = vychozi_nazev_souboru(format, self._zacatek, self._konec)
        start = str(Path(vychozi) / nazev)
        zvolene, _filtr = QFileDialog.getSaveFileName(
            self,
            "Uložit export statistik",
            start,
            filtr,
        )
        if not zvolene:
            return False
        self._zvoleny_cil = zvolene
        return True

    def exportovat(self) -> bool:
        vyber = self.vybrane_prehledy()
        if not vyber:
            self.exportovat_btn.setEnabled(False)
            return False
        if not self.vybrat_cil():
            return False
        cil = self._zvoleny_cil.strip()
        if not cil:
            return False
        try:
            snimek = sestavit_snimek_exportu(
                zacatek=self._zacatek,
                konec=self._konec,
                rozhodny_den=self._rozhodny_den,
                rezim=self._rezim,
                profil=self._profil,
                den_struktury=self._den_struktury,
                den_kvality_zamestnancu=self._den_kvality_zamestnancu,
                vyber=vyber,
            )
            self.vysledek = provest_export_statistik(
                snimek,
                self.aktualni_format(),
                cil,
                zahrnout_grafy=self.grafy_odt.isChecked(),
            )
        except ExportStatistikChyba as chyba:
            QMessageBox.warning(self, "Export statistik", str(chyba))
            return False
        except Exception as chyba:
            QMessageBox.warning(
                self,
                "Export statistik",
                f"Export se nepodařilo dokončit.\n\n{chyba}",
            )
            return False
        self._nabidnout_otevreni(self.vysledek)
        self.accept()
        return True

    def _nabidnout_otevreni(self, vysledek: VysledekExportuStatistik) -> None:
        if vysledek.slozka:
            text = (
                "Export byl dokončen.\n\n"
                f"Složka:\n{vysledek.cil}\n\n"
                "Otevřít cílovou složku?"
            )
        else:
            text = (
                "Export byl dokončen.\n\n"
                f"Soubor:\n{vysledek.cil}\n\n"
                "Otevřít dokument?"
            )
        odpoved = QMessageBox.question(
            self,
            "Export statistik",
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if odpoved != QMessageBox.StandardButton.Yes:
            return
        if vysledek.slozka:
            open_local_file(vysledek.cil, parent=self, title="Export statistik")
        else:
            open_export_file(vysledek.cil, parent=self, title="Export statistik")

    def _text_souhrnu(self) -> str:
        return (
            f"Sledované období: {_datum(self._zacatek)} – {_datum(self._konec)}\n"
            f"Rozhodné datum: {_datum(self._rozhodny_den)}\n"
            f"Zdroj evidence: {_REZIMY.get(self._rezim, self._rezim)}\n"
            f"Metodický profil: {self._profil.nazev}\n"
            f"Den vyhodnocení zaměstnanců: {_datum(self._den_struktury)}\n"
            f"Den kvality evidence zaměstnanců: {_datum(self._den_kvality_zamestnancu)}"
        )

    def _nastavit_vychozi_vyber(self) -> None:
        for klic, volba in self.prehled_volby.items():
            volba.setChecked(klic == self._aktualni_prehled)
        self.vsechny.setChecked(False)

    def _prepnout_vsechny(self, zapnuto: bool) -> None:
        for klic, volba in self.prehled_volby.items():
            if self._radek_viditelny(klic):
                volba.blockSignals(True)
                volba.setChecked(zapnuto)
                volba.blockSignals(False)
        self._obnovit_stav()

    def _zmena_formatu(self, _zapnuto: bool = False) -> None:
        format = self.aktualni_format()
        self.grafy_odt.setVisible(format == FORMAT_ODT)
        png = format == FORMAT_PNG
        for klic, radek in self._radky_prehledu.items():
            viditelny = (not png) or klic in PREHLEDY_S_GRAFY
            radek.setVisible(viditelny)
            if png and not viditelny:
                self.prehled_volby[klic].setChecked(False)
        if png and not any(
            self.prehled_volby[klic].isChecked()
            for klic in self.prehled_volby
            if self._radek_viditelny(klic)
        ):
            prvni = next(
                (klic for klic, _nazev in EXPORTNI_PREHLEDY if klic in PREHLEDY_S_GRAFY),
                PREHLED_SOUHRN,
            )
            self.prehled_volby[prvni].setChecked(True)
        self._obnovit_stav()

    def _radek_viditelny(self, klic: str) -> bool:
        return not self._radky_prehledu[klic].isHidden()

    def _obnovit_stav(self) -> None:
        viditelne = [
            self.prehled_volby[klic]
            for klic in self.prehled_volby
            if self._radek_viditelny(klic)
        ]
        vse = bool(viditelne) and all(volba.isChecked() for volba in viditelne)
        self.vsechny.blockSignals(True)
        self.vsechny.setChecked(vse)
        self.vsechny.blockSignals(False)
        self.exportovat_btn.setEnabled(any(volba.isChecked() for volba in viditelne))
        for klic, rozsah in self.rozsah_volby.items():
            rozsah.setEnabled(self.prehled_volby[klic].isChecked())
