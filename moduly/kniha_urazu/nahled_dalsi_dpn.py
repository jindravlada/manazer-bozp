"""Náhled automatické aktualizace po změně dalšího období DPN.

Píše jen do databáze, kterou má proces právě otevřenou. Produkční uložení
úrazu tento zápis nevolá a druh pracovního úrazu se tu nemění.
"""

from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from moduly.kniha_urazu.modely.accident_record_version import DRUH_AKTUALIZACE
from moduly.kniha_urazu.nahled_prvotni_dpn import _dostupna_plocha


class NahledDalsiDpn(QWidget):
    """Prvotní DPN a další období v jednom uložení nad dočasnou databází."""

    def __init__(self, dialog) -> None:
        super().__init__()
        from core.widgets.nullable_date_edit import NullableDateEdit

        self._dialog = dialog
        self._accident_id = int(dialog.accident.id)
        self._radky: list[dict] = []
        self.setWindowTitle("Náhled změny další DPN")
        self.setObjectName("PreviewFurtherDpn")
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
        rozlozeni.setSpacing(10)
        uvod = QLabel(
            "Dočasná databáze. Důvod dalšího období uvádí jeho datum zahájení "
            "a případně ukončení. Jedno uložení zapíše prvotní DPN i všechna "
            "uvedená další období a pro každé změněné období založí samostatný důvod. "
            "Ostré uložení úrazu automatickou aktualizaci nezakládá."
        )
        uvod.setObjectName("PreviewFurtherDpnIntro")
        uvod.setWordWrap(True)
        rozlozeni.addWidget(uvod)
        self._uvod = uvod

        rozlozeni.addWidget(QLabel("Prvotní DPN"))
        prvotni = QHBoxLayout()
        self._prvotni_od = NullableDateEdit()
        self._prvotni_od.setObjectName("PreviewFurtherInitialFrom")
        self._prvotni_do = NullableDateEdit()
        self._prvotni_do.setObjectName("PreviewFurtherInitialTo")
        prvotni.addWidget(QLabel("od:"))
        prvotni.addWidget(self._prvotni_od, 1)
        prvotni.addWidget(QLabel("do:"))
        prvotni.addWidget(self._prvotni_do, 1)
        rozlozeni.addLayout(prvotni)

        rozlozeni.addWidget(QLabel("Další období"))
        self._seznam = QListWidget()
        self._seznam.setObjectName("PreviewFurtherDpnList")
        self._seznam.setMinimumHeight(140)
        self._seznam.currentRowChanged.connect(self._vyplnit_vybrane)
        rozlozeni.addWidget(self._seznam)

        obdobi = QHBoxLayout()
        self._od_obdobi = NullableDateEdit()
        self._od_obdobi.setObjectName("PreviewFurtherDpnFrom")
        self._do_obdobi = NullableDateEdit()
        self._do_obdobi.setObjectName("PreviewFurtherDpnTo")
        obdobi.addWidget(QLabel("od:"))
        obdobi.addWidget(self._od_obdobi, 1)
        obdobi.addWidget(QLabel("do:"))
        obdobi.addWidget(self._do_obdobi, 1)
        rozlozeni.addLayout(obdobi)

        akce = QHBoxLayout()
        pridat = QPushButton("Přidat období")
        pridat.setObjectName("PreviewFurtherDpnAdd")
        pridat.clicked.connect(self._pridat)
        upravit = QPushButton("Upravit vybrané")
        upravit.setObjectName("PreviewFurtherDpnEdit")
        upravit.clicked.connect(self._upravit)
        odstranit = QPushButton("Odstranit vybrané")
        odstranit.setObjectName("PreviewFurtherDpnRemove")
        odstranit.clicked.connect(self._odstranit)
        akce.addWidget(pridat)
        akce.addWidget(upravit)
        akce.addWidget(odstranit)
        rozlozeni.addLayout(akce)

        ulozit = QPushButton("Uložit změny DPN")
        ulozit.setObjectName("PreviewFurtherDpnSave")
        ulozit.clicked.connect(self._ulozit)
        rozlozeni.addWidget(ulozit)

        self._stav = QLabel("Zatím bez uložené změny.")
        self._stav.setObjectName("PreviewFurtherDpnStatus")
        self._stav.setWordWrap(True)
        rozlozeni.addWidget(self._stav)
        self._nacti_z_databaze()

    def pripravit_cteni(self) -> None:
        """Zvětší okno na celý úvodní text a položí ho do pravého dolního rohu."""
        oblast = _dostupna_plocha()
        sirka = 780
        if oblast is not None:
            sirka = min(sirka, max(520, oblast.width() - 32))
        self.setMinimumWidth(min(680, sirka))
        vyska = self._vyska_pro_sirku(sirka)
        if oblast is not None:
            vyska = min(vyska, max(360, oblast.height() - 32))
        self.resize(sirka, vyska)
        self.setMinimumHeight(min(vyska, 520) if oblast is None or oblast.height() >= 640 else vyska)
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
        return max(
            okraje.top()
            + okraje.bottom()
            + uvod
            + self._prvotni_od.sizeHint().height()
            + self._seznam.minimumHeight()
            + self._od_obdobi.sizeHint().height()
            + self._ulozit_vyska()
            + stav
            + rozlozeni.spacing() * 8
            + 36,
            560,
        )

    def _ulozit_vyska(self) -> int:
        return self.findChild(QPushButton, "PreviewFurtherDpnSave").sizeHint().height() * 2

    def _pridat(self) -> None:
        self._radky.append(
            {
                "period_id": None,
                "zahajeni": self._od_obdobi.get_date(),
                "ukonceni": self._do_obdobi.get_date(),
            }
        )
        self._vykresli()

    def _upravit(self) -> None:
        index = self._seznam.currentRow()
        if index < 0 or index >= len(self._radky):
            self._stav.setText("Vyberte období, které se má upravit.")
            return
        self._radky[index]["zahajeni"] = self._od_obdobi.get_date()
        self._radky[index]["ukonceni"] = self._do_obdobi.get_date()
        self._vykresli()
        self._seznam.setCurrentRow(index)

    def _odstranit(self) -> None:
        index = self._seznam.currentRow()
        if index < 0 or index >= len(self._radky):
            self._stav.setText("Vyberte období, které se má odstranit.")
            return
        del self._radky[index]
        self._vykresli()

    def _ulozit(self) -> None:
        from core.database.session import transaction
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            NavrhOpakovaneDpn,
            ObdobiChyba,
        )
        from moduly.kniha_urazu.sluzby.accident_record_auto_change import zapsat_obdobi_dpn
        from moduly.kniha_urazu.sluzby.accident_record_version_service import (
            VerzeZaznamuChyba,
        )

        navrh = [
            NavrhOpakovaneDpn(
                period_id=radek["period_id"],
                zahajeni=radek["zahajeni"],
                ukonceni=radek["ukonceni"],
            )
            for radek in self._radky
        ]
        try:
            with transaction() as session:
                accident = session.get(Accident, self._accident_id)
                if accident is None:
                    self._stav.setText("Pracovní úraz v dočasné databázi není.")
                    return
                zapsat_obdobi_dpn(
                    session,
                    accident,
                    self._prvotni_od.get_date(),
                    self._prvotni_do.get_date(),
                    navrh,
                )
        except (VerzeZaznamuChyba, ObdobiChyba) as exc:
            self._stav.setText(str(exc))
            return
        self._nacti_z_databaze()
        self._obnovit_povinnosti()

    def _nacti_z_databaze(self) -> None:
        from sqlalchemy import select

        from core.database.session import transaction
        from moduly.kniha_urazu.modely.accident import Accident
        from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod

        with transaction() as session:
            accident = session.get(Accident, self._accident_id)
            radky = session.scalars(
                select(AccidentDpnPeriod)
                .where(AccidentDpnPeriod.accident_id == self._accident_id)
                .order_by(AccidentDpnPeriod.poradi, AccidentDpnPeriod.id)
            ).all()
            self._prvotni_od.set_date_value(getattr(accident, "dpn_od", None))
            self._prvotni_do.set_date_value(getattr(accident, "dpn_do", None))
            self._radky = [
                {
                    "period_id": int(radek.id),
                    "zahajeni": radek.zahajeni,
                    "ukonceni": radek.ukonceni,
                }
                for radek in radky
            ]
        self._vykresli()

    def _vykresli(self) -> None:
        vybrany = self._seznam.currentRow()
        self._seznam.blockSignals(True)
        self._seznam.clear()
        for radek in self._radky:
            nazev = "Nové období" if radek["period_id"] is None else "Další období"
            self._seznam.addItem(
                f"{nazev}: {_datum_text(radek['zahajeni'])} – {_datum_text(radek['ukonceni'])}"
            )
        if 0 <= vybrany < self._seznam.count():
            self._seznam.setCurrentRow(vybrany)
        self._seznam.blockSignals(False)

    def _vyplnit_vybrane(self, index: int) -> None:
        if index < 0 or index >= len(self._radky):
            return
        radek = self._radky[index]
        self._od_obdobi.set_date_value(radek["zahajeni"])
        self._do_obdobi.set_date_value(radek["ukonceni"])

    def _obnovit_povinnosti(self) -> None:
        from moduly.kniha_urazu.sluzby.accident_record_version_service import (
            accident_record_version_service,
        )
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        self._dialog.accident = accident_service.get_by_id(self._accident_id)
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

    def _text_stavu(self, verze) -> str:
        from moduly.kniha_urazu.sluzby.accident_record_version_service import (
            accident_record_version_service,
        )

        if verze is None:
            return "Údaje jsou uložené. Automatická aktualizace nevznikla."
        if verze.stav == "zrusena":
            return f"Aktualizace č. {verze.poradi} je zrušená. {verze.duvod_zruseni}"
        aktivni = [
            duvod.duvod
            for duvod in accident_record_version_service.nacti_duvody(verze.id)
            if duvod.aktivni
        ]
        if not aktivni:
            return f"Aktualizace č. {verze.poradi} nemá platný důvod."
        return f"Aktualizace č. {verze.poradi}: " + " ".join(aktivni)


def sestavit_nahled():
    """Okno dalších období DPN a dialog ohlašovacích povinností."""
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import vytvor_nahled

    dialog = vytvor_nahled()
    return NahledDalsiDpn(dialog), dialog


def zobraz_nahled(panel: NahledDalsiDpn, dialog) -> None:
    """Maximalizuje administraci a nechá panel jako samostatné pohyblivé okno."""
    from core.widgets.dialog_utils import prepare_work_dialog_maximized

    prepare_work_dialog_maximized(dialog)
    panel.pripravit_cteni()
    panel.show()
    panel.raise_()


def _datum_text(value) -> str:
    if value is None:
        return "neuvedeno"
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return f"{value.day}. {value.month}. {value.year}"
    return str(value)
