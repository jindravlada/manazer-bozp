"""Údaje oblasti v editoru znalostí prověrek."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QFormLayout, QLabel, QLineEdit, QTextEdit, QVBoxLayout, QWidget


class ProverkyKnowledgeAreaPanel(QWidget):
    """Název, popis a aktivita oblasti. Identifikátor se nemění."""

    content_modified = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._area_id = ""
        self._modified = False
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        self._id_label = QLabel("—")
        self._nazev_edit = QLineEdit()
        self._popis_edit = QTextEdit()
        self._popis_edit.setMinimumHeight(100)
        self._aktivni_check = QCheckBox("Oblast je aktivní")
        form.addRow("Identifikátor:", self._id_label)
        form.addRow("Název oblasti:", self._nazev_edit)
        form.addRow("Popis:", self._popis_edit)
        form.addRow("", self._aktivni_check)
        layout.addLayout(form)
        layout.addStretch(1)

        self._nazev_edit.textChanged.connect(self._mark_modified)
        self._popis_edit.textChanged.connect(self._mark_modified)
        self._aktivni_check.toggled.connect(self._mark_modified)

    @property
    def area_id(self) -> str:
        return self._area_id

    @property
    def is_modified(self) -> bool:
        return self._modified

    def load(self, area, draft: dict | None = None) -> None:
        self._loading = True
        self._area_id = area.id
        source = draft or {}
        self._id_label.setText(area.id)
        self._nazev_edit.setText(str(source.get("nazev", area.nazev) or ""))
        self._popis_edit.setPlainText(str(source.get("popis", area.popis) or ""))
        self._aktivni_check.setChecked(bool(source.get("aktivni", area.aktivni)))
        self._modified = draft is not None
        self._loading = False

    def capture(self) -> dict:
        return {
            "nazev": self._nazev_edit.text().strip(),
            "popis": self._popis_edit.toPlainText().strip(),
            "aktivni": self._aktivni_check.isChecked(),
        }

    def mark_saved(self) -> None:
        self._modified = False

    def _mark_modified(self, *_args) -> None:
        if self._loading:
            return
        self._modified = True
        self.content_modified.emit()
