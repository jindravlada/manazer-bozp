from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy

from core.dashboard.widget_base import DashboardPanel
from moduly.statistiky.sluzby.odstup_urazu import (
    spocitat_odstup_pro_evidenci,
    text_odstupu,
)


class DaysWithoutAccidentWidget(DashboardPanel):
    def __init__(self, compact=False):
        super().__init__("" if compact else "Dny bez pracovního úrazu")
        self.compact = compact
        self.content = QLabel()
        self.content.setWordWrap(True)
        self.content.setTextFormat(Qt.RichText)
        self.content.setMinimumWidth(0)
        self.layout.addWidget(self.content)
        if compact:
            self.title_label.hide()
            self.setFixedHeight(100)
            self.setMinimumWidth(0)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.layout.setContentsMargins(12, 8, 12, 8)
            self.content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.refresh()

    def minimumSizeHint(self):  # noqa: N802
        hint = super().minimumSizeHint()
        if self.compact:
            hint.setWidth(0)
        return hint

    def _odstup(self):
        return spocitat_odstup_pro_evidenci(rozhodny_den=date.today())

    def refresh(self):
        odstup = self._odstup()
        vysledek = odstup.od_posledniho_urazu
        if vysledek.hodnota is None:
            self.content.setText(vysledek.duvod or "Není evidován žádný pracovní úraz.")
            return

        days = text_odstupu(int(vysledek.hodnota), stav=vysledek.stav)
        last_date = odstup.datum_posledniho_urazu
        datum = "" if last_date is None else last_date.strftime("%d.%m.%Y")
        if self.compact:
            text = (
                f"<b>{days} dnů</b> bez pracovního úrazu<br>"
                f"Poslední úraz: <b>{datum}</b>"
            )
        else:
            text = (
                f"Počet dnů bez pracovního úrazu: <b>{days}</b><br>"
                f"Datum posledního pracovního úrazu: <b>{datum}</b>"
            )
        if vysledek.duvod:
            text += f"<br>{vysledek.duvod}"
        self.content.setText(text)
