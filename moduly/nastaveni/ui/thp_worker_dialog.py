from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.widgets.code_selector import CodeSelector
from core.widgets.nullable_date_edit import NullableDateEdit
from core.widgets.dialog_utils import (
    configure_form_combo,
    configure_resizable_form_dialog,
    create_save_cancel_box,
    wrap_in_scroll_area,
)
from core.widgets.info_tooltip import set_widget_tooltip
from core.widgets.multi_responsibility_role_selector import (
    MultiResponsibilityRoleSelector,
)
from core.widgets.workplace_selector import WorkplaceSelector
from moduly.kniha_urazu.services.ciselnik_service import kniha_urazu_ciselnik_service
from moduly.nastaveni.sluzby.responsibility_role_service import (
    responsibility_role_service,
)
from moduly.nastaveni.sluzby.settings_service import (
    SettingsWorkerError,
    settings_service,
)

POSITION_HINT = (
    "Pracovní funkce zaměstnance. "
    "Tento údaj se používá také při automatickém vyplňování dokumentů, "
    "například v Koordinaci BOZP."
)
ROLES_HINT = (
    "Funkce a role zaměstnance podle číselníku. "
    "Používají se například při přípravě a evidenci zkoušek. "
    "Nemění údaj v poli Funkce. "
    "Volitelné CZ-ISCO funkce může předvyplnit CZ-ISCO zaměstnance."
)
POHLAVI_HINT = (
    "Volitelný údaj. Nevyplněné pohlaví se neodvozuje ze jména."
)
CZ_ISCO_HINT = (
    "Výsledné CZ-ISCO zaměstnance. Lze vybrat ručně, převzít z přiřazených funkcí, "
    "nebo ponechat prázdné. Zaměstnanec má vždy nejvýše jedno CZ-ISCO."
)
ROLE_LIST_MAX_HEIGHT = 120


def _vyska_prazdneho_seznamu_roli(list_widget: QListWidget) -> int:
    return max(28, list_widget.frameWidth() * 2 + 8)


def _aktualizovat_vysku_seznamu_roli(list_widget: QListWidget) -> None:
    """Prázdný seznam zůstane nízký, delší obsah naroste nejvýše na 120 px."""
    if list_widget.count() == 0:
        vyska = _vyska_prazdneho_seznamu_roli(list_widget)
    else:
        obsah = sum(
            max(list_widget.sizeHintForRow(index), 0)
            for index in range(list_widget.count())
        )
        vyska = min(
            ROLE_LIST_MAX_HEIGHT,
            obsah + list_widget.frameWidth() * 2 + 2,
        )
        vyska = max(vyska, _vyska_prazdneho_seznamu_roli(list_widget))
    list_widget.setMinimumHeight(vyska)
    list_widget.setMaximumHeight(vyska)


def _omezit_seznam_prirazenych_roli(list_widget: QListWidget) -> None:
    """Seznam přiřazených funkcí: nejvýše 120 px, vlastní posuvník, prázdný seznam kompaktní."""
    list_widget.setMaximumHeight(ROLE_LIST_MAX_HEIGHT)
    list_widget.setSizeAdjustPolicy(
        QAbstractScrollArea.SizeAdjustPolicy.AdjustToContents
    )
    list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    list_widget.setSizePolicy(
        QSizePolicy.Policy.Expanding,
        QSizePolicy.Policy.Fixed,
    )
    _aktualizovat_vysku_seznamu_roli(list_widget)


def _hint_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("MutedText")
    label.setWordWrap(True)
    politika = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    politika.setHeightForWidth(True)
    label.setSizePolicy(politika)
    set_widget_tooltip(label, text)
    return label


class ThpWorkerDialog(QDialog):
    def __init__(self, parent=None, worker=None):
        super().__init__(parent)
        self.worker_id = worker.id if worker is not None else None
        self.saved_worker_id: int | None = self.worker_id
        is_new = worker is None
        self._cz_isco_rucni = False
        self._nastavuji_cz_isco = False
        self._nacitani = False
        self._obnovuji_cz_isco = False

        self.setWindowTitle("Nový zaměstnanec" if is_new else "Upravit zaměstnance")
        configure_resizable_form_dialog(
            self,
            width=720,
            height=780,
            min_width=480,
            min_height=420,
        )

        layout = QVBoxLayout(self)
        form_host = QWidget()
        form_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        form = QFormLayout(form_host)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.title_before = QLineEdit()
        self.first_name = QLineEdit()
        self.last_name = QLineEdit()
        self.title_after = QLineEdit()
        self.position = QLineEdit()
        self.phone = QLineEdit()
        self.email = QLineEdit()
        self.performs_controls_checkbox = QCheckBox("Provádí kontroly")
        self.personal_number = QLineEdit()
        self.birth_date = NullableDateEdit()
        self.birth_date.setObjectName("BirthDate")
        self.pohlavi = QComboBox()
        self.pohlavi.setObjectName("Pohlavi")
        self.pohlavi.addItem("Nevyplněno", "")
        self.pohlavi.addItem("Muž", "Muž")
        self.pohlavi.addItem("Žena", "Žena")
        configure_form_combo(self.pohlavi, contents_length=12)
        self.cz_isco = CodeSelector(kniha_urazu_ciselnik_service.cz_isco())
        self.cz_isco.setObjectName("CzIsco")
        configure_form_combo(self.cz_isco, contents_length=24)
        self.cz_isco.set_value("")
        self.employment_start_date = NullableDateEdit()
        self.employment_start_date.setObjectName("EmploymentStartDate")
        self.workplace = WorkplaceSelector(
            include_empty=True,
            allow_custom_value=False,
        )
        configure_form_combo(self.workplace, contents_length=18)
        self.roles = MultiResponsibilityRoleSelector(self)
        _omezit_seznam_prirazenych_roli(self.roles.list_widget)
        self.is_thp_checkbox = QCheckBox("Vedoucí zaměstnanec / THP")
        self.may_examine = QCheckBox("Zkoušející / člen(ka) komise")
        self.active_checkbox = QCheckBox("Aktivní")

        self.cz_isco_navrh_host = QWidget()
        navrh_layout = QVBoxLayout(self.cz_isco_navrh_host)
        navrh_layout.setContentsMargins(0, 0, 0, 0)
        self.cz_isco_navrh_label = _hint_label("")
        self.cz_isco_navrh = QComboBox()
        self.cz_isco_navrh.setObjectName("CzIscoNavrh")
        configure_form_combo(self.cz_isco_navrh, contents_length=24)
        self.cz_isco_pouzit = QPushButton("Použít vybrané CZ-ISCO")
        self.cz_isco_pouzit.clicked.connect(self._pouzit_navrzene_cz_isco)
        navrh_radek = QHBoxLayout()
        navrh_radek.addWidget(self.cz_isco_navrh, 1)
        navrh_radek.addWidget(self.cz_isco_pouzit)
        navrh_layout.addWidget(self.cz_isco_navrh_label)
        navrh_layout.addLayout(navrh_radek)
        self.cz_isco_navrh_host.setVisible(False)
        self.cz_isco_navrh_host.setMaximumHeight(0)

        self.position_hint = _hint_label(POSITION_HINT)
        self.roles_hint = _hint_label(ROLES_HINT)
        self.pohlavi_hint = _hint_label(POHLAVI_HINT)
        self.cz_isco_hint = _hint_label(CZ_ISCO_HINT)
        set_widget_tooltip(self.position, POSITION_HINT)
        set_widget_tooltip(self.roles, ROLES_HINT)
        set_widget_tooltip(self.pohlavi, POHLAVI_HINT)
        set_widget_tooltip(self.cz_isco, CZ_ISCO_HINT)

        if is_new:
            self.active_checkbox.setChecked(True)
            self.is_thp_checkbox.setChecked(False)
            self.performs_controls_checkbox.setChecked(False)
            self.may_examine.setChecked(False)

        form.addRow("Titul před jménem:", self.title_before)
        form.addRow("Jméno:", self.first_name)
        form.addRow("Příjmení:", self.last_name)
        form.addRow("Titul za jménem:", self.title_after)
        form.addRow("Funkce:", self.position)
        form.addRow(self.position_hint)
        form.addRow("Telefon:", self.phone)
        form.addRow("E-mail:", self.email)
        form.addRow("", self.performs_controls_checkbox)
        form.addRow("Osobní číslo:", self.personal_number)
        form.addRow("Datum narození:", self.birth_date)
        form.addRow("Pohlaví:", self.pohlavi)
        form.addRow(self.pohlavi_hint)
        form.addRow("CZ-ISCO:", self.cz_isco)
        form.addRow(self.cz_isco_hint)
        form.addRow(self.cz_isco_navrh_host)
        form.addRow("Datum nástupu:", self.employment_start_date)
        form.addRow("Provoz (pracoviště):", self.workplace)
        form.addRow("Funkce / role:", self.roles)
        form.addRow(self.roles_hint)
        form.addRow("", self.is_thp_checkbox)
        form.addRow("", self.may_examine)
        form.addRow("", self.active_checkbox)

        self._form_host = form_host
        self._form = form
        self._scroll = wrap_in_scroll_area(form_host)
        layout.addWidget(self._scroll, 1)

        buttons = create_save_cancel_box(self, is_new=is_new)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.cz_isco.editTextChanged.connect(self._cz_isco_rucne_zmeneno)
        self.roles.selection_changed.connect(
            lambda: _aktualizovat_vysku_seznamu_roli(self.roles.list_widget)
        )
        self.roles.selection_changed.connect(self._role_zmeneny)

        if worker is not None:
            self._nacitani = True
            self.title_before.setText(worker.title_before or "")
            self.first_name.setText(worker.first_name or "")
            self.last_name.setText(worker.last_name or "")
            self.title_after.setText(worker.title_after or "")
            self.position.setText(worker.position or "")
            self.phone.setText(worker.phone or "")
            self.email.setText(worker.email or "")
            self.performs_controls_checkbox.setChecked(bool(worker.performs_controls))
            self.personal_number.setText(worker.personal_number or "")
            self.birth_date.set_date_value(getattr(worker, "birth_date", None))
            self._set_pohlavi(getattr(worker, "pohlavi", None))
            self._nastavit_cz_isco(getattr(worker, "cz_isco_display", "") or "")
            self.employment_start_date.set_date_value(
                getattr(worker, "employment_start_date", None)
            )
            self._set_workplace(worker.workplace_id)
            self.roles.set_role_ids(
                settings_service.list_worker_role_ids(worker.id)
            )
            self.is_thp_checkbox.setChecked(bool(worker.is_thp))
            self.may_examine.setChecked(bool(worker.may_examine))
            self.active_checkbox.setChecked(bool(worker.active))
            self._cz_isco_rucni = bool((getattr(worker, "cz_isco_kod", None) or "").strip())
            self._nacitani = False
            self._obnovit_navrh_cz_isco(automaticky=False)
        _aktualizovat_vysku_seznamu_roli(self.roles.list_widget)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        _aktualizovat_vysku_seznamu_roli(self.roles.list_widget)
        self._srovnat_vysku_posuvneho_obsahu()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._srovnat_vysku_posuvneho_obsahu()

    def _srovnat_vysku_posuvneho_obsahu(self) -> None:
        """Výška posuvného obsahu odpovídá skutečné výšce formuláře."""
        if not self.isVisible():
            return
        sirka = self._scroll.viewport().width()
        if sirka <= 1:
            return
        host = self._form_host
        host.setMinimumWidth(sirka)
        host.setMaximumWidth(sirka)
        if self.cz_isco_navrh_host.isHidden():
            self.cz_isco_navrh_host.setMaximumHeight(0)
        else:
            self.cz_isco_navrh_host.setMaximumHeight(16777215)
        self._form.activate()
        if self._form.hasHeightForWidth():
            vyska = self._form.heightForWidth(sirka)
        else:
            vyska = self._form.sizeHint().height()
        if vyska <= 0:
            vyska = host.sizeHint().height()
        host.setMinimumHeight(vyska)
        host.setMaximumHeight(vyska)

    def accept(self) -> None:
        if self.workplace.currentText().strip() and self._workplace_id() is None:
            QMessageBox.warning(
                self,
                "Zaměstnanci",
                "Zvolený provoz nebo pracoviště neexistuje.",
            )
            return
        data = self.get_data()
        try:
            payload = dict(data)
            if self.worker_id is not None:
                payload["id"] = self.worker_id
            saved = settings_service.save_worker(**payload)
        except SettingsWorkerError as error:
            QMessageBox.warning(self, "Zaměstnanci", str(error))
            return
        self.saved_worker_id = saved.id
        super().accept()

    def get_data(self) -> dict:
        return {
            "title_before": self.title_before.text().strip(),
            "first_name": self.first_name.text().strip(),
            "last_name": self.last_name.text().strip(),
            "title_after": self.title_after.text().strip(),
            "position": self.position.text().strip(),
            "phone": self.phone.text().strip(),
            "email": self.email.text().strip(),
            "performs_controls": self.performs_controls_checkbox.isChecked(),
            "personal_number": self.personal_number.text().strip(),
            "birth_date": self.birth_date.get_date(),
            "pohlavi": self.pohlavi.currentData() or "",
            "cz_isco": self.cz_isco.value(),
            "employment_start_date": self.employment_start_date.get_date(),
            "workplace_id": self._workplace_id(),
            "responsibility_role_ids": self.roles.selected_role_ids(),
            "is_thp": self.is_thp_checkbox.isChecked(),
            "may_examine": self.may_examine.isChecked(),
            "active": self.active_checkbox.isChecked(),
        }

    def _set_pohlavi(self, value: object) -> None:
        text = str(value or "").strip()
        index = self.pohlavi.findData(text)
        self.pohlavi.setCurrentIndex(index if index >= 0 else 0)

    def _nastavit_cz_isco(self, value: str) -> None:
        self._nastavuji_cz_isco = True
        try:
            self.cz_isco.set_value(value)
        finally:
            self._nastavuji_cz_isco = False

    def _cz_isco_rucne_zmeneno(self, _text: str = "") -> None:
        if self._nastavuji_cz_isco or self._nacitani:
            return
        self._cz_isco_rucni = True
        self._obnovit_navrh_cz_isco(automaticky=False)

    def _role_zmeneny(self) -> None:
        if self._nacitani or self._obnovuji_cz_isco:
            return
        self._obnovit_navrh_cz_isco(automaticky=True)

    def _obnovit_navrh_cz_isco(self, *, automaticky: bool) -> None:
        self._obnovuji_cz_isco = True
        try:
            self._obnovit_navrh_cz_isco_bez_zamku(automaticky=automaticky)
        finally:
            self._obnovuji_cz_isco = False

    def _obnovit_navrh_cz_isco_bez_zamku(self, *, automaticky: bool) -> None:
        navrhy = responsibility_role_service.cz_isco_z_roli(self.roles.selected_role_ids())
        aktualni = self.cz_isco.value()
        if not navrhy:
            self.cz_isco_navrh_host.setVisible(False)
            self.cz_isco_navrh_host.setMaximumHeight(0)
            self._srovnat_vysku_posuvneho_obsahu()
            return

        if len(navrhy) == 1:
            navrh = navrhy[0]["display"]
            if automaticky and not aktualni and not self._cz_isco_rucni:
                self._nastavit_cz_isco(navrh)
                self.cz_isco_navrh_host.setVisible(False)
                self.cz_isco_navrh_host.setMaximumHeight(0)
                self._srovnat_vysku_posuvneho_obsahu()
                return
            if aktualni == navrh:
                self.cz_isco_navrh_host.setVisible(False)
                self.cz_isco_navrh_host.setMaximumHeight(0)
                self._srovnat_vysku_posuvneho_obsahu()
                return
            self._ukaz_navrh(
                [navrh],
                "Přiřazené funkce navrhují jiné CZ-ISCO. Uloženou nebo ručně zvolenou hodnotu lze převzít jen výslovně.",
            )
            return

        self._ukaz_navrh(
            [item["display"] for item in navrhy],
            "Přiřazené funkce mají rozdílné CZ-ISCO. Vyberte jedno výsledné CZ-ISCO zaměstnance.",
        )

    def _ukaz_navrh(self, hodnoty: list[str], text: str) -> None:
        self.cz_isco_navrh_label.setText(text)
        self.cz_isco_navrh.blockSignals(True)
        self.cz_isco_navrh.clear()
        self.cz_isco_navrh.addItems(hodnoty)
        self.cz_isco_navrh.blockSignals(False)
        for index in range(self.cz_isco_navrh.count()):
            self.cz_isco_navrh.setItemData(
                index,
                self.cz_isco_navrh.itemText(index),
                Qt.ItemDataRole.ToolTipRole,
            )
        self.cz_isco_navrh_host.setMaximumHeight(16777215)
        self.cz_isco_navrh_host.setVisible(True)
        self._srovnat_vysku_posuvneho_obsahu()

    def _pouzit_navrzene_cz_isco(self) -> None:
        hodnota = self.cz_isco_navrh.currentText().strip()
        if not hodnota:
            return
        self._nastavit_cz_isco(hodnota)
        self._cz_isco_rucni = True
        self._obnovit_navrh_cz_isco(automaticky=False)

    def _workplace_id(self) -> int | None:
        index = self.workplace.currentIndex()
        text = self.workplace.currentText().strip()
        if index < 0 or self.workplace.itemText(index).strip() != text:
            return None
        data = self.workplace.itemData(index)
        if not isinstance(data, int):
            return None
        return int(data)

    def _set_workplace(self, workplace_id: int | None) -> None:
        if workplace_id is None:
            return
        workplace = settings_service.get_workplace_by_id(workplace_id)
        label = ""
        if workplace is not None and not workplace.active:
            label = f"{workplace.name} (neaktivní)"
        self.workplace.set_workplace_id(workplace_id, label)
