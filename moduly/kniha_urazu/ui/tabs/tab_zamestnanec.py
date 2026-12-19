from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCompleter,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.widgets.code_selector import CodeSelector
from core.widgets.nullable_date_edit import NullableDateEdit
from moduly.kniha_urazu.services.ciselnik_service import kniha_urazu_ciselnik_service


REQUIRED_STYLE = "border: 2px solid #d32f2f; background: #fff6f6;"
NORMAL_STYLE = ""


class TabZamestnanec(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.jmeno_prijmeni = QLineEdit()
        self._zamestnanci_podle_popisku: dict[str, object] = {}
        self._setup_employee_completer()

        self.pohlavi_muz = QRadioButton("Muž")
        self.pohlavi_zena = QRadioButton("Žena")
        self.pohlavi_group = QButtonGroup(self)
        self.pohlavi_group.addButton(self.pohlavi_muz)
        self.pohlavi_group.addButton(self.pohlavi_zena)

        pohlavi_layout = QHBoxLayout()
        pohlavi_layout.addWidget(self.pohlavi_muz)
        pohlavi_layout.addWidget(self.pohlavi_zena)
        pohlavi_layout.addStretch()

        self.datum_narozeni = NullableDateEdit()
        self.osobni_cislo = QLineEdit()

        self.statni_obcanstvi = CodeSelector(kniha_urazu_ciselnik_service.statni_obcanstvi())
        self.statni_obcanstvi.set_value("Česko")

        self.adresa_pobytu = QTextEdit()
        self.adresa_pobytu.setFixedHeight(72)

        self.adresa_dorucovani = QTextEdit()
        self.adresa_dorucovani.setFixedHeight(60)

        dorucovani_box = QFrame()
        dorucovani_box.setStyleSheet(
            "QFrame { background: #f4f4f4; border: 1px solid #d0d0d0; border-radius: 6px; }"
            "QLabel { color: #666; }"
        )
        dorucovani_layout = QVBoxLayout(dorucovani_box)
        dorucovani_layout.setContentsMargins(8, 6, 8, 8)
        dorucovani_info = QLabel("Jen pokud je odlišná od adresy místa pobytu.")
        dorucovani_layout.addWidget(dorucovani_info)
        dorucovani_layout.addWidget(self.adresa_dorucovani)

        self.telefon_email = QLineEdit()

        self.zdravotni_pojistovna = CodeSelector(kniha_urazu_ciselnik_service.zdravotni_pojistovny())

        self.vztah_k_zamestnavateli = CodeSelector(kniha_urazu_ciselnik_service.vztahy_k_zamestnavateli())

        self.den_vzniku_pravniho_vztahu = NullableDateEdit()

        self.druh_vykonavane_prace = CodeSelector(kniha_urazu_ciselnik_service.cz_isco())
        self.druh_vykonavane_prace.set_value("")

        self._required_widgets = {
            "Jméno a příjmení": self.jmeno_prijmeni,
            "Pohlaví": self.pohlavi_muz,
            "Datum narození": self.datum_narozeni,
            "Státní občanství": self.statni_obcanstvi,
            "Adresa místa pobytu": self.adresa_pobytu,
            "Zdravotní pojišťovna": self.zdravotni_pojistovna,
            "Vztah k zaměstnavateli": self.vztah_k_zamestnavateli,
            "Den vzniku právního vztahu": self.den_vzniku_pravniho_vztahu,
            "Druh vykonávané práce": self.druh_vykonavane_prace,
        }

        self._add_required_row(form, "Jméno a příjmení:", self.jmeno_prijmeni)
        self._add_required_row(form, "Pohlaví:", pohlavi_layout)
        self._add_required_row(form, "Datum narození:", self.datum_narozeni)
        form.addRow("Osobní číslo:", self.osobni_cislo)
        self._add_required_row(form, "Státní občanství:", self.statni_obcanstvi)
        self._add_required_row(form, "Adresa místa pobytu:", self.adresa_pobytu)
        form.addRow("Adresa pro doručování:", dorucovani_box)
        form.addRow("Telefon/email:", self.telefon_email)
        self._add_required_row(form, "Zdravotní pojišťovna:", self.zdravotni_pojistovna)
        self._add_required_row(form, "Vztah k zaměstnavateli:", self.vztah_k_zamestnavateli)
        self._add_required_row(form, "Den vzniku právního vztahu:", self.den_vzniku_pravniho_vztahu)
        self._add_required_row(form, "Druh vykonávané práce:", self.druh_vykonavane_prace)

        layout.addLayout(form)
        layout.addStretch()

    def _setup_employee_completer(self) -> None:
        """Nepovinný našeptávač aktivních zaměstnanců. Ruční zápis zůstává."""
        from core.utils.czech_sort import czech_sorted, worker_sort_key
        from moduly.nastaveni.sluzby.settings_service import settings_service

        workers = czech_sorted(
            settings_service.get_workers(include_inactive=False),
            key=worker_sort_key,
        )
        popisky, self._zamestnanci_podle_popisku = _nabidka_zamestnancu(workers)
        completer = QCompleter(popisky, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.jmeno_prijmeni.setCompleter(completer)
        completer.activated[str].connect(self._apply_selected_employee)

    def _apply_selected_employee(self, label: str) -> None:
        worker = self._zamestnanci_podle_popisku.get(str(label).strip().casefold())
        if worker is None:
            return
        self.jmeno_prijmeni.setText((getattr(worker, "full_name", "") or "").strip())
        self.osobni_cislo.setText((getattr(worker, "personal_number", "") or "").strip())
        self.telefon_email.setText(_telefon_email_zamestnance(worker))
        self.datum_narozeni.set_date_value(getattr(worker, "birth_date", None))
        self.den_vzniku_pravniho_vztahu.set_date_value(
            getattr(worker, "employment_start_date", None)
        )
        self._set_pohlavi(getattr(worker, "pohlavi", "") or "")
        self.druh_vykonavane_prace.set_value(
            getattr(worker, "cz_isco_display", "") or ""
        )

    def _add_required_row(self, form: QFormLayout, label_text: str, widget_or_layout):
        label = QLabel(f"<b>{label_text}</b>")
        form.addRow(label, widget_or_layout)

    def _pohlavi(self) -> str:
        if self.pohlavi_muz.isChecked():
            return "Muž"
        if self.pohlavi_zena.isChecked():
            return "Žena"
        return ""

    def _set_pohlavi(self, value: str):
        value = (value or "").strip().lower()
        muz = value in ["muž", "muz", "m"]
        zena = value in ["žena", "zena", "ž", "z"]
        self.pohlavi_group.setExclusive(False)
        self.pohlavi_muz.setChecked(muz)
        self.pohlavi_zena.setChecked(zena)
        self.pohlavi_group.setExclusive(True)

    def _is_empty(self, widget) -> bool:
        if isinstance(widget, QLineEdit):
            return not widget.text().strip()
        if isinstance(widget, QTextEdit):
            return not widget.toPlainText().strip()
        if isinstance(widget, NullableDateEdit):
            return not widget.has_date()
        if isinstance(widget, CodeSelector):
            return not widget.value().strip()
        if widget is self.pohlavi_muz:
            return not self._pohlavi()
        return False

    def _mark_error(self, widget, error: bool):
        style = REQUIRED_STYLE if error else NORMAL_STYLE

        if widget is self.pohlavi_muz:
            self.pohlavi_muz.setStyleSheet(style)
            self.pohlavi_zena.setStyleSheet(style)
            return

        widget.setStyleSheet(style)

    def validate(self) -> list[str]:
        errors = []

        for label, widget in self._required_widgets.items():
            error = self._is_empty(widget)
            self._mark_error(widget, error)
            if error:
                errors.append(label)

        return errors

    def focus_first_error(self):
        for widget in self._required_widgets.values():
            if self._is_empty(widget):
                if widget is self.pohlavi_muz:
                    self.pohlavi_muz.setFocus()
                else:
                    widget.setFocus()
                return

    def get_data(self) -> dict:
        return {
            "jmeno_prijmeni": self.jmeno_prijmeni.text().strip(),
            "pohlavi": self._pohlavi(),
            "datum_narozeni": self.datum_narozeni.get_date(),
            "osobni_cislo": self.osobni_cislo.text().strip(),
            "statni_obcanstvi": self.statni_obcanstvi.value(),
            "adresa_pobytu": self.adresa_pobytu.toPlainText().strip(),
            "adresa_dorucovani": self.adresa_dorucovani.toPlainText().strip(),
            "telefon_email": self.telefon_email.text().strip(),
            "zdravotni_pojistovna": self.zdravotni_pojistovna.value(),
            "vztah_k_zamestnavateli": self.vztah_k_zamestnavateli.value(),
            "vztah_k_zamestnavateli_detail": "",
            "den_vzniku_pravniho_vztahu": self.den_vzniku_pravniho_vztahu.get_date(),
            "druh_vykonavane_prace": self.druh_vykonavane_prace.value(),
            "cz_isco_kod": self._cz_isco_kod(),
            "cz_isco_nazev": self._cz_isco_nazev(),
        }

    def _cz_isco_kod(self) -> str:
        nalezena = kniha_urazu_ciselnik_service.najdi_cz_isco(
            self.druh_vykonavane_prace.value()
        )
        return "" if nalezena is None else nalezena["kod"]

    def _cz_isco_nazev(self) -> str:
        nalezena = kniha_urazu_ciselnik_service.najdi_cz_isco(
            self.druh_vykonavane_prace.value()
        )
        return "" if nalezena is None else nalezena["nazev"]

    def load_data(self, accident):
        self.jmeno_prijmeni.setText(accident.jmeno_prijmeni or "")
        self._set_pohlavi(accident.pohlavi)
        self.datum_narozeni.set_date_value(accident.datum_narozeni)
        self.osobni_cislo.setText(accident.osobni_cislo or "")
        self.statni_obcanstvi.set_value(accident.statni_obcanstvi or "Česko")
        self.adresa_pobytu.setPlainText(accident.adresa_pobytu or "")
        self.adresa_dorucovani.setPlainText(accident.adresa_dorucovani or "")
        self.telefon_email.setText(accident.telefon_email or "")
        self.zdravotni_pojistovna.set_value(accident.zdravotni_pojistovna or "")
        self.vztah_k_zamestnavateli.set_value(accident.vztah_k_zamestnavateli or "")
        self.den_vzniku_pravniho_vztahu.set_date_value(accident.den_vzniku_pravniho_vztahu)
        self.druh_vykonavane_prace.set_value(accident.druh_vykonavane_prace or "")


def _nabidka_zamestnancu(workers) -> tuple[list[str], dict[str, object]]:
    """Popisky našeptávače a mapa casefold popisku na zaměstnance."""
    popisky: list[str] = []
    podle_klice: dict[str, object] = {}
    for worker in workers:
        jmeno = (getattr(worker, "full_name", "") or "").strip()
        if not jmeno:
            continue
        popisek = jmeno
        klic = popisek.casefold()
        if klic in podle_klice:
            cislo = (getattr(worker, "personal_number", "") or "").strip()
            pripona = cislo or str(getattr(worker, "id", ""))
            poradi = 2
            popisek = f"{jmeno} ({pripona})"
            klic = popisek.casefold()
            while klic in podle_klice:
                popisek = f"{jmeno} ({pripona}-{poradi})"
                klic = popisek.casefold()
                poradi += 1
        popisky.append(popisek)
        podle_klice[klic] = worker
    return popisky, podle_klice


def _telefon_email_zamestnance(worker) -> str:
    telefon = (getattr(worker, "phone", "") or "").strip()
    email = (getattr(worker, "email", "") or "").strip()
    if telefon and email:
        return f"{telefon} / {email}"
    return telefon or email
