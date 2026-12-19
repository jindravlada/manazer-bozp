from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.widgets.code_selector import CodeSelector
from core.widgets.dialog_utils import (
    configure_form_combo,
    configure_resizable_form_dialog,
    create_save_cancel_box,
    wrap_in_scroll_area,
)
from core.widgets.info_tooltip import set_widget_tooltip
from moduly.kniha_urazu.services.ciselnik_service import kniha_urazu_ciselnik_service

CZ_ISCO_HINT = (
    "Volitelné CZ-ISCO této funkce nebo role. "
    "Funkce bez CZ-ISCO zůstává plnohodnotně použitelná. "
    "Změna se sama nepropíše k už uloženým zaměstnancům."
)


class ResponsibilityRoleDialog(QDialog):
    def __init__(self, parent=None, role=None):
        super().__init__(parent)

        self.setWindowTitle("Funkce / role")
        configure_resizable_form_dialog(self, width=640, height=460, min_width=440, min_height=320)

        layout = QVBoxLayout(self)
        form_host = QWidget()
        form = QFormLayout(form_host)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.name = QLineEdit()
        self.description = QTextEdit()
        self.description.setMinimumHeight(90)
        self.cz_isco = CodeSelector(kniha_urazu_ciselnik_service.cz_isco())
        self.cz_isco.setObjectName("RoleCzIsco")
        configure_form_combo(self.cz_isco, contents_length=24)
        self.cz_isco.set_value("")
        self.cz_isco_hint = QLabel(CZ_ISCO_HINT)
        self.cz_isco_hint.setObjectName("MutedText")
        self.cz_isco_hint.setWordWrap(True)
        self.cz_isco_hint.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        set_widget_tooltip(self.cz_isco, CZ_ISCO_HINT)
        set_widget_tooltip(self.cz_isco_hint, CZ_ISCO_HINT)
        self.active_checkbox = QCheckBox("Aktivní")
        self.active_checkbox.setChecked(True)

        form.addRow("Název:", self.name)
        form.addRow("Popis:", self.description)
        form.addRow("CZ-ISCO:", self.cz_isco)
        form.addRow(self.cz_isco_hint)
        form.addRow("", self.active_checkbox)

        layout.addWidget(wrap_in_scroll_area(form_host), 1)

        buttons = create_save_cancel_box(self, is_new=role is None)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if role is not None:
            self.name.setText(role.name)
            self.description.setPlainText(role.description or "")
            self.cz_isco.set_value(getattr(role, "cz_isco_display", "") or "")
            self.active_checkbox.setChecked(role.active)

    def accept(self) -> None:
        data = self.get_data()
        try:
            kniha_urazu_ciselnik_service.normalizuj_volitelne_cz_isco(
                {"cz_isco": data["cz_isco"]}
            )
        except ValueError as error:
            QMessageBox.warning(self, "Funkce / role", str(error))
            return
        super().accept()

    def get_data(self) -> dict:
        return {
            "name": self.name.text().strip(),
            "description": self.description.toPlainText().strip(),
            "cz_isco": self.cz_isco.value(),
            "active": self.active_checkbox.isChecked(),
        }
