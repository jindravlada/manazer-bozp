"""Náhled automatické aktualizace po změně prvotní DPN.

Píše jen do databáze, kterou má proces právě otevřenou. Produkční uložení
úrazu tento zápis nevolá a druh pracovního úrazu se tu nemění.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from moduly.kniha_urazu.modely.accident_record_version import DRUH_AKTUALIZACE


class NahledPrvotniDpn(QWidget):
    """Dvě data prvotní DPN a uložení, po kterém se obnoví ohlašovací povinnosti."""

    def __init__(self, dialog) -> None:
        super().__init__()
        from core.widgets.nullable_date_edit import NullableDateEdit

        self._dialog = dialog
        self._accident_id = int(dialog.accident.id)
        self.setWindowTitle("Náhled změny prvotní DPN")
        self.setObjectName("PreviewInitialDpn")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinMaxButtonsHint
            | Qt.WindowType.WindowCloseButtonHint
            | Qt.WindowType.WindowStaysOnTopHint
        )

        rozlozeni = QVBoxLayout(self)
        rozlozeni.setContentsMargins(16, 16, 16, 16)
        rozlozeni.setSpacing(12)
        uvod = QLabel(
            "Dočasná databáze. Změna data zahájení nebo ukončení prvotní DPN "
            "se po uložení projeví v ohlašovacích povinnostech. Další úprava "
            "před odesláním přepíše důvod rozdílem mezi původními a aktuálními daty. "
            "Ostré uložení úrazu automatickou aktualizaci nezakládá."
        )
        uvod.setObjectName("PreviewDpnIntro")
        uvod.setWordWrap(True)
        rozlozeni.addWidget(uvod)
        self._uvod = uvod

        rada_od = QHBoxLayout()
        rada_od.addWidget(QLabel("DPN od:"))
        self._od = NullableDateEdit()
        self._od.setObjectName("PreviewDpnFrom")
        rada_od.addWidget(self._od, 1)
        rozlozeni.addLayout(rada_od)

        rada_do = QHBoxLayout()
        rada_do.addWidget(QLabel("DPN do:"))
        self._do = NullableDateEdit()
        self._do.setObjectName("PreviewDpnTo")
        rada_do.addWidget(self._do, 1)
        rozlozeni.addLayout(rada_do)

        self._ulozit_tlacitko = QPushButton("Uložit změnu prvotní DPN")
        self._ulozit_tlacitko.setObjectName("PreviewDpnSave")
        self._ulozit_tlacitko.clicked.connect(self._ulozit)
        rozlozeni.addWidget(self._ulozit_tlacitko)

        self._stav = QLabel("Zatím bez uložené změny.")
        self._stav.setObjectName("PreviewDpnStatus")
        self._stav.setWordWrap(True)
        rozlozeni.addWidget(self._stav)
        self._doplnit_data_z_urazu()

    def pripravit_cteni(self) -> None:
        """Zvětší okno na celý úvodní text a položí ho do pravého dolního rohu."""
        oblast = _dostupna_plocha()
        sirka = 780
        if oblast is not None:
            sirka = min(sirka, max(520, oblast.width() - 32))
        self.setMinimumWidth(min(680, sirka))
        vyska = self._vyska_pro_sirku(sirka)
        if oblast is not None:
            vyska = min(vyska, max(280, oblast.height() - 32))
        self.resize(sirka, vyska)
        self.setMinimumHeight(min(vyska, 360) if oblast is None or oblast.height() >= 420 else vyska)
        if oblast is None:
            return
        ramec = self.frameGeometry()
        okraj = 16
        self.move(
            max(oblast.left(), oblast.right() - ramec.width() - okraj + 1),
            max(oblast.top(), oblast.bottom() - ramec.height() - okraj + 1),
        )

    def _vyska_pro_sirku(self, sirka: int) -> int:
        rozlozeni = self.layout()
        okraje = rozlozeni.contentsMargins()
        vnitrni = max(200, sirka - okraje.left() - okraje.right())
        uvod = self._uvod.heightForWidth(vnitrni)
        if uvod < 1:
            uvod = self._uvod.sizeHint().height()
        self._uvod.setMinimumHeight(uvod)
        stav = max(self.fontMetrics().lineSpacing() * 4, self._stav.sizeHint().height())
        self._stav.setMinimumHeight(stav)
        vyska = (
            okraje.top()
            + okraje.bottom()
            + uvod
            + self._od.sizeHint().height()
            + self._do.sizeHint().height()
            + self._ulozit_tlacitko.sizeHint().height()
            + stav
            + rozlozeni.spacing() * 4
            + 8
        )
        return max(vyska, 380)

    def _ulozit(self) -> None:
        from core.database.session import transaction
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.sluzby.accident_record_auto_change import zapsat_prvotni_dpn
        from moduly.kniha_urazu.sluzby.accident_record_version_service import (
            VerzeZaznamuChyba,
        )

        try:
            with transaction() as session:
                accident = session.get(Accident, self._accident_id)
                if accident is None:
                    self._stav.setText("Pracovní úraz v dočasné databázi není.")
                    return
                zapsat_prvotni_dpn(
                    session,
                    accident,
                    self._od.get_date(),
                    self._do.get_date(),
                )
        except VerzeZaznamuChyba as exc:
            self._stav.setText(str(exc))
            return
        self._obnovit_povinnosti()

    def _obnovit_povinnosti(self) -> None:
        from moduly.kniha_urazu.sluzby.accident_record_version_service import (
            accident_record_version_service,
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        self._dialog.accident = accident_service.get_by_id(self._accident_id)
        self._doplnit_data_z_urazu()
        aktualizace = [
            verze
            for verze in accident_record_version_service.nacti_verze(self._accident_id)
            if verze.druh == DRUH_AKTUALIZACE
        ]
        posledni = aktualizace[-1] if aktualizace else None
        self._dialog._obnov_bloky_aktualizaci(
            rozbalit_id=None if posledni is None else int(posledni.id)
        )
        self._stav.setText(self._text_stavu(posledni))

    def _doplnit_data_z_urazu(self) -> None:
        accident = self._dialog.accident
        self._od.set_date_value(getattr(accident, "dpn_od", None))
        self._do.set_date_value(getattr(accident, "dpn_do", None))

    def _text_stavu(self, verze) -> str:
        from moduly.kniha_urazu.sluzby.accident_record_version_service import (
            accident_record_version_service,
        )

        if verze is None:
            return "Údaje jsou uložené. Automatická aktualizace nevznikla."
        if verze.stav == "zrusena":
            return (
                f"Aktualizace č. {verze.poradi} je zrušená. {verze.duvod_zruseni}"
            )
        aktivni = [
            duvod.duvod
            for duvod in accident_record_version_service.nacti_duvody(verze.id)
            if duvod.aktivni
        ]
        if not aktivni:
            return f"Aktualizace č. {verze.poradi} nemá platný důvod."
        return f"Aktualizace č. {verze.poradi}: " + " ".join(aktivni)


def sestavit_nahled():
    """Okno dat DPN a dialog ohlašovacích povinností nad ukázkovým úrazem."""
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import vytvor_nahled

    dialog = vytvor_nahled()
    return NahledPrvotniDpn(dialog), dialog


def zobraz_nahled(panel: NahledPrvotniDpn, dialog) -> None:
    """Maximalizuje administraci a nechá panel DPN jako samostatné pohyblivé okno."""
    from core.widgets.dialog_utils import prepare_work_dialog_maximized

    prepare_work_dialog_maximized(dialog)
    panel.pripravit_cteni()
    panel.show()
    panel.raise_()


def _dostupna_plocha():
    screen = QApplication.primaryScreen()
    if screen is None:
        return None
    oblast = screen.availableGeometry()
    if not oblast.isValid():
        return None
    return oblast
